"""After publishing: a gone page is reported and never linked to; a link is added only where the words already are."""
from datetime import datetime, timezone

from test_review_and_research import db  # noqa: F401


def _post(db, title, text, keyword, path):
    s = db.get_session()
    site = s.get(db.Site, 1)
    site.base_url = "https://mine.test"
    a = db.Article(site_id=1, title=title, status="published", content_md=text, slug=path,
                   published_at=datetime.now(timezone.utc),
                   meta={"keyword": keyword, "wp_url": f"https://mine.test/{path}/", "wp_post_id": 7})
    s.add(a)
    s.commit()
    aid = a.id
    s.close()
    return aid


def test_report_suggestions_and_adding_a_link(db, monkeypatch):  # noqa: F811
    from lib import own_links
    from sdk import service
    monkeypatch.setattr(own_links, "statuses", lambda urls: {u: ((False, 404) if "gone" in u else (True, 200)) for u in urls})
    pushed = []
    monkeypatch.setattr(service, "refresh_article", lambda aid, via="": pushed.append(aid) or {"ok": True})
    older = _post(db, "Kitchen guide", "## Steel bin prices\n\nWe compared steel bin prices last year.", "kitchen guide", "guide")
    target = _post(db, "Steel bin prices", "What one costs.", "steel bin prices", "prices")
    _post(db, "Old offer", "Gone now. Steel bin prices.", "old offer", "gone")
    s = db.get_session()
    slug = s.get(db.Site, 1).slug
    s.close()
    assert service.check_site(slug)["missing"] == 1
    view = service.after_view(slug)
    assert [m["title"] for m in view["missing"]] == ["Old offer"] and view["author"] is None
    assert [(x["source_id"], x["target_id"]) for x in view["links"]] == [(older, target)]
    assert service.add_links(slug, [{"source_id": older, "target_id": target}])["added"] == 1 and pushed == [older]
    s = db.get_session()
    text = s.get(db.Article, older).content_md
    s.close()
    assert text.startswith("## Steel bin prices\n") and "compared [steel bin prices](https://mine.test/prices/) last" in text
    assert service.after_view(slug)["links"] == []
    assert service.save_author(slug, "Sam Writer", "https://mine.test/about")["author"] == "Sam Writer"
    assert service.after_view(slug)["author"]["name"] == "Sam Writer"
