"""What really happened to a published article: the public address, the delivery state, and noticing that a WordPress
draft went live later (sdk/service_delivery.py)."""
from datetime import datetime, timedelta, timezone

import pytest

from lib import own_links

CMS, PUBLIC = "https://cms.shop.test", "https://shop.test"


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'delivery.db'}")
    for name in ("SDK_MASTER_KEY", "WP_BASE_URL", "WP_USERNAME", "WP_APP_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    import lib.db as mod
    if mod._engine is not None:
        mod._engine.dispose()
    mod._engine = mod._SessionLocal = None
    mod.init_db()
    yield mod
    mod._engine.dispose()
    mod._engine = mod._SessionLocal = None


@pytest.fixture()
def submitted(monkeypatch):
    urls = []
    monkeypatch.setattr("lib.indexing.submit_published", lambda url, **k: urls.append(url) or {"url": url})
    return urls


@pytest.fixture()
def wordpress(monkeypatch):
    """WordPress's answer for a post; set `.post` or `.error`."""
    class Conn:
        post, error, asked = {}, None, []

        def __init__(self, cfg):
            self.cfg = cfg

        def get_post(self, post_id, context="edit"):
            Conn.asked.append(post_id)
            if Conn.error:
                raise Conn.error
            return {"id": post_id, **Conn.post}
    Conn.asked = []
    monkeypatch.setattr("lib.wordpress.WordPressConnector", Conn)
    return Conn


def _site(db, slug="shop", base=PUBLIC, site_type="wordpress", **settings):
    s = db.get_session()
    row = db.Site(slug=slug, name=slug.title(), site_type=site_type, base_url=base,
                  settings={"wp": {"base_url": CMS, "username": "u", "app_password": "p"}, **settings})
    s.add(row)
    s.commit()
    site_id = row.id
    s.close()
    return site_id


def _article(db, site_id, status="published", published_at=None, title="My post", **meta):
    s = db.get_session()
    row = db.Article(site_id=site_id, title=title, status=status, content_md="text", published_at=published_at, meta=meta)
    s.add(row)
    s.commit()
    aid = row.id
    s.close()
    return aid


def _row(db, aid):
    s = db.get_session()
    try:
        a = s.get(db.Article, aid)
        return a.published_at, dict(a.meta or {})
    finally:
        s.close()


# ---- the address visitors use
def test_a_wordpress_address_becomes_the_public_one(monkeypatch):
    opened = []

    def statuses(urls):
        urls = list(urls)
        opened.extend(urls)
        return {u: (u == f"{PUBLIC}/blog/my-post", 200) for u in urls}
    monkeypatch.setattr(own_links, "statuses", statuses)
    assert own_links.public_url(f"{CMS}/my-post/", PUBLIC) == f"{PUBLIC}/blog/my-post"          # the one that opens
    assert own_links.public_url(f"{PUBLIC}/my-post/", PUBLIC + "/") == f"{PUBLIC}/my-post/"     # same site: untouched
    opened.clear()
    assert own_links.public_url(f"{CMS}/?p=9", PUBLIC, "my-post", check=False) == f"{PUBLIC}/my-post/"
    assert own_links.public_url(f"{CMS}/?p=9", PUBLIC) == f"{CMS}/?p=9"                          # nothing to go by
    assert own_links.public_url(f"{CMS}/a/", "") == f"{CMS}/a/" and own_links.public_url("", PUBLIC) == ""
    assert opened == []


def test_when_no_address_opens_yet_the_posts_own_path_is_used(monkeypatch):
    monkeypatch.setattr(own_links, "statuses", lambda urls: {u: (False, 404) for u in urls})
    assert own_links.public_url(f"{CMS}/my-post/", PUBLIC) == f"{PUBLIC}/my-post/"


@pytest.mark.parametrize("on", [True, False])
def test_publishing_live_submits_the_public_address_unless_the_site_turned_that_off(db, monkeypatch, submitted, on):
    from sdk import service
    aid = _article(db, _site(db, indexing={"auto_index_on_publish": on}), status="approved")
    monkeypatch.setattr(service, "_stage_images_for", lambda *a, **k: {})
    monkeypatch.setattr(service, "_wp_push", lambda *a, **k: {"ok": True, "post_id": 9, "url": f"{CMS}/my-post/",
                                                              "slug": "my-post", "status": "publish"})
    out = service.publish_article(aid, mode="auto")
    assert out["live"] is True
    assert submitted == ([f"{PUBLIC}/my-post/"] if on else [])
    got = service.get_article(aid, include_content=True)["delivery"]
    assert got["state"] == "live" and got["url"] == f"{PUBLIC}/my-post/"
    assert got["edit_url"] == f"{CMS}/wp-admin/post.php?post=9&action=edit"


# ---- the state in lists and counts
def test_lists_and_counts_say_what_happened_to_a_published_article(db):
    from sdk import service
    site = _site(db)
    now = datetime.now(timezone.utc)
    live = _article(db, site, published_at=now, wp_post_id=1, title="A")
    draft = _article(db, site, wp_post_id=2, title="B")
    failed = _article(db, site, wp_error="wrong password", title="C")
    unpublished = _article(db, site, published_at=now, wp_post_id=4, wp_status="draft", title="D")
    waiting = _article(db, site, status="approved", wp_error="old", title="E")
    states = {a["id"]: a["delivery"] for a in service.list_articles("shop")["articles"]}
    assert states == {live: "live", draft: "draft", failed: "failed", unpublished: "draft", waiting: ""}
    assert [a["id"] for a in service.list_articles("shop", delivery="failed")["articles"]] == [failed]
    assert service.list_articles("shop", delivery="draft")["total"] == 2
    stats = service.article_stats("shop")
    assert stats["by_delivery"] == {"live": 1, "draft": 2, "failed": 1} and stats["by_status"]["published"] == 4
    assert stats["in_range"]["published"] == 1
    row = stats["sites"][0]
    assert (row["published"], row["wp_drafts"], row["not_sent"]) == (1, 2, 1)
    assert service.get_article(failed, include_content=True)["delivery"]["error"] == "wrong password"


def test_a_custom_site_article_is_live_at_its_own_address(db):
    from sdk import service
    aid = _article(db, _site(db, site_type="custom"), published_at=datetime.now(timezone.utc))
    got = service.get_article(aid, include_content=True)["delivery"]
    assert (got["state"], got["url"], got["edit_url"]) == ("live", f"{PUBLIC}/my-post", "")


# ---- a draft that somebody published in WordPress
def test_a_draft_published_in_wordpress_is_noticed_once(db, wordpress, submitted):
    from sdk import service
    aid = _article(db, _site(db), wp_post_id=9, wp_url=f"{CMS}/?p=9", wp_status="draft")
    wordpress.post = {"status": "draft", "url": f"{CMS}/?p=9"}
    assert service.check_delivery(aid)["changed"] is False and submitted == []
    wordpress.post = {"status": "publish", "url": f"{CMS}/my-post/", "slug": "my-post", "date_gmt": "2026-12-01T10:00:00"}
    out = service.check_drafts()
    assert out == {"waiting": 1, "went_live": [aid], "failed": 0}
    when, meta = _row(db, aid)
    assert when.replace(tzinfo=timezone.utc) == datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
    assert meta["public_url"] == f"{PUBLIC}/my-post/" and meta["wp_status"] == "publish"
    assert submitted == [f"{PUBLIC}/my-post/"]
    asked = len(wordpress.asked)
    assert service.check_drafts()["waiting"] == 0 and len(wordpress.asked) == asked     # nothing left to ask about


def test_a_publish_date_in_the_future_or_missing_becomes_now(db, wordpress, submitted):
    from sdk import service
    site = _site(db)
    later = (datetime.now(timezone.utc) + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%S")
    for stamp in (later, "", "nonsense"):
        aid = _article(db, site, wp_post_id=9)
        wordpress.post = {"status": "publish", "url": f"{CMS}/a/", "date_gmt": stamp}
        service.check_delivery(aid)
        when = _row(db, aid)[0].replace(tzinfo=timezone.utc)
        assert abs((datetime.now(timezone.utc) - when).total_seconds()) < 60


class _Http(Exception):
    def __init__(self, status, code):
        self.response = type("R", (), {"status_code": status, "json": lambda _s: {"code": code}})()


def test_only_wordpress_saying_so_counts_as_deleted(db, wordpress, submitted):
    from sdk import service
    aid = _article(db, _site(db), wp_post_id=9, wp_url=f"{CMS}/?p=9")
    for error in (_Http(404, "rest_no_route"), _Http(500, "x"), ConnectionError("down")):
        wordpress.error = error
        out = service.check_delivery(aid)
        assert out["ok"] is False and out["delivery"]["state"] == "draft" and "did not answer" in out["error"]
    wordpress.error = _Http(404, "rest_post_invalid_id")
    out = service.check_delivery(aid)
    assert out["changed"] and out["delivery"]["state"] == "failed" and "deleted" in out["delivery"]["error"]
    assert "wp_post_id" not in _row(db, aid)[1]                      # so publishing again sends a new post


def test_one_unreachable_wordpress_does_not_hold_up_the_rest(db, wordpress, submitted, monkeypatch):
    from sdk import service
    good, bad = _site(db, "good"), _site(db, "bad")
    ids = [_article(db, good, wp_post_id=1, title="g"), _article(db, bad, wp_post_id=2, title="b1"),
           _article(db, bad, wp_post_id=3, title="b2")]
    seen = []

    def check(aid, via=""):
        seen.append(aid)
        return {"ok": aid == ids[0], "changed": True, "delivery": {"state": "live"}}
    monkeypatch.setattr(service, "check_delivery", check)
    assert service.check_drafts() == {"waiting": 3, "went_live": [ids[0]], "failed": 1}
    assert seen == [ids[2], ids[0]]                                   # the second post of the dead site is not tried


def test_the_check_waits_for_a_publish_that_is_running(db, wordpress):
    from sdk import service
    aid = _article(db, _site(db), wp_post_id=9)
    assert service._claim("publish", aid)
    try:
        assert service.check_delivery(aid)["code"] == "publish_in_progress" and wordpress.asked == []
    finally:
        service._release("publish", aid)


def test_the_check_route(db, wordpress, submitted, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sdk.server import router
    monkeypatch.setenv("SDK_MASTER_KEY", "master")
    app = FastAPI()
    app.include_router(router)
    aid = _article(db, _site(db), wp_post_id=9)
    wordpress.post = {"status": "publish", "url": f"{CMS}/my-post/"}
    client = TestClient(app, headers={"X-Site-Key": "master"})
    assert client.post(f"/sdk/v1/articles/{aid}/check-delivery").json()["delivery"]["state"] == "live"
    assert client.post("/sdk/v1/articles/999/check-delivery").status_code == 404
    listed = client.get("/sdk/v1/articles", params={"delivery": "live"}).json()
    assert [a["id"] for a in listed["articles"]] == [aid]


# ---- the Briefs page
def test_briefs_typed_under_new_article_are_listed(db):
    from sdk import service
    _site(db)
    made = service.submit_article("shop", keyword="tie a tie", brief={"operator_brief": "Topic: ties",
                                                                      "secondary_keywords": ["knot", "bow"]})
    got = service.list_briefs("shop")
    assert got["count"] == 1
    row = got["briefs"][0]
    assert (row["article_id"], row["keyword"], row["status"]) == (made["id"], "tie a tie", "briefed")
    assert "ties" in row["brief"] and row["secondary_keywords"] == "knot, bow"
    s = db.get_session()
    s.get(db.Article, made["id"]).status = "generated"                 # written: it is an article now, not a waiting brief
    s.commit()
    s.close()
    assert service.list_briefs("shop")["count"] == 0
