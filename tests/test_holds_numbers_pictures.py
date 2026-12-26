"""A refused draft does not block the site, DataForSEO's difficulty is the organic one, and pictures go up at page size."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from lib import image_look, keyword_evidence, seo_provider

NOW = datetime(2026, 12, 25, 9, tzinfo=timezone.utc)


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'holds.db'}")
    import lib.db as d
    if d._engine is not None:
        d._engine.dispose()
    d._engine = d._SessionLocal = None
    d.init_db()
    s = d.get_session()
    s.add(d.Site(slug="blog", name="Blog", settings={"scheduler": {"enabled": True, "buffer": 1}, "posting_frequency": "daily",
                                                     "auto_publish": True, "require_approval": False,
                                                     "content_rules": {"person_approves": False}}))
    s.commit()
    s.close()
    yield d
    if d._engine is not None:
        d._engine.dispose()
    d._engine = d._SessionLocal = None


def add(d, *titles, status="drafted", **meta):
    s = d.get_session()
    for t in titles:
        s.add(d.Article(site_id=1, title=t, status=status, content_md=f"Text of {t}", meta=meta))
    s.commit()
    s.close()


def service_double(monkeypatch, refuse=()):
    from sdk import service
    log = []

    def approve(aid, **kw):
        log.append(("approve", aid))
        return {"error": "quality gate failed", "code": "gate_failed", "gate": {"blocking": ["words"]}} if aid in refuse else {"id": aid}

    async def generate(aid):
        log.append(("write", aid))
        return {"ok": True}
    monkeypatch.setattr(service, "approve_article", approve)
    monkeypatch.setattr(service, "publish_article", lambda aid, **kw: log.append(("publish", aid)) or {"live": True})
    monkeypatch.setattr(service, "generate_content", generate)
    return log


def tick(when=NOW):
    from lib.scheduler import tick as run
    return asyncio.run(run(now=when))


def test_the_next_draft_moves_up_and_the_refused_one_rests(site, monkeypatch):
    add(site, "bad", "good")
    log = service_double(monkeypatch, refuse={1})
    acts = tick()
    assert log == [("approve", 1), ("approve", 2), ("publish", 2)] and any(a["action"] == "held_by_gate" for a in acts)
    log.clear()
    tick(NOW + timedelta(minutes=10))
    assert ("approve", 1) not in log                           # the same text is not tried every ten minutes
    log.clear()
    tick(NOW + timedelta(hours=25))
    assert ("approve", 1) in log                               # an answer or a setting may have fixed it
    s = site.get_session()
    s.get(site.Article, 1).content_md = "A corrected text"
    s.commit()
    s.close()
    log.clear()
    tick(NOW + timedelta(hours=26))
    assert ("approve", 1) in log                               # a new text is tried at once


def test_three_refused_drafts_stop_the_writing(site, monkeypatch):
    add(site, "a", "b", "c")
    add(site, "next", status="briefed")
    log = service_double(monkeypatch, refuse={1, 2, 3})
    tick()
    log.clear()
    acts = tick(NOW + timedelta(minutes=10))
    assert log == [] and any(a["action"] == "held_drafts" and a["count"] == 3 for a in acts)


def test_an_assistants_article_is_left_alone_until_it_goes_quiet(site, monkeypatch):
    add(site, "theirs", editor={"active": True, "at": NOW.isoformat()})
    add(site, "theirs too", status="briefed", editor={"active": True, "at": NOW.isoformat()})
    log = service_double(monkeypatch)
    tick(NOW + timedelta(hours=1))
    assert log == []
    acts = tick(NOW + timedelta(hours=100))
    assert log == [("write", 2)]                               # the engine goes on writing, and only the owner approves
    assert any(a["action"] == "waiting_for_approval" and a["count"] == 1 for a in acts)
    add(site, "third", "fourth", editor={"active": False, "at": NOW.isoformat()})
    log.clear()
    tick(NOW + timedelta(hours=101))
    assert log == []                                           # three wait for the owner: enough for now


def test_an_approved_post_is_published_without_another_draft_waiting(site, monkeypatch):
    s = site.get_session()
    row = s.get(site.Site, 1)
    row.settings = {**row.settings, "content_rules": {"mode": "block", "person_approves": True}}
    s.commit()
    s.close()
    monkeypatch.setenv("CONTENT_RULES_MODE", "block")
    add(site, "yes", status="approved")
    log = service_double(monkeypatch)
    tick()
    assert log == [("publish", 1)]


# ---- DataForSEO
class Resp:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return {"tasks": [{"status_code": 20000, "result": self.payload}]}


def provider(monkeypatch, difficulty):
    calls = []

    def post(url, **kw):
        calls.append(url)
        if "bulk_keyword_difficulty" in url:
            if difficulty is None:
                raise RuntimeError("no Labs access")
            return Resp([{"items": [{"keyword": "Best Bin", "keyword_difficulty": difficulty}]}])
        if "serp/google" in url or "search_intent" in url:
            return Resp([{"items": []}])
        return Resp([{"search_volume": 900, "competition_index": 97}])
    monkeypatch.delenv("DATAFORSEO_SANDBOX", raising=False)
    monkeypatch.setattr(seo_provider.requests, "post", post)
    return seo_provider._dataforseo_fetch("best bin"), calls


def test_difficulty_is_the_organic_one_not_the_advertisers(monkeypatch):
    data, calls = provider(monkeypatch, 23)
    assert data["difficulty"] == 23 and data["ads_competition"] == 97 and data["unknown"] == []
    assert any("google_ads/search_volume/live" in u for u in calls)


def test_a_failed_difficulty_call_is_unknown_and_never_easy(monkeypatch):
    data, _ = provider(monkeypatch, None)
    assert data["volume"] == 900 and data["unknown"] == ["difficulty"] and any(e.startswith("difficulty") for e in data["errors"])
    numbers, _ = keyword_evidence.from_provider({**data, "provider": "dataforseo"}, "US")
    assert [n["metric"] for n in numbers] == ["volume"]
    assert keyword_evidence.from_provider({**data, "provider": "dataforseo", "sandbox": True}, "US") == ([], [])


# ---- pictures
@pytest.mark.parametrize("kind, ext", [("JPEG", "jpg"), ("PNG", "png"), ("WEBP", "webp")])
def test_a_camera_size_picture_is_scaled_down_in_place(tmp_path, kind, ext):
    from PIL import Image
    path = tmp_path / f"p.{ext}"
    Image.effect_noise((3000, 2000), 60).convert("RGB").save(path, kind)
    before = path.stat().st_size
    assert image_look.shrink(str(path)) and path.stat().st_size < before
    with Image.open(path) as img:
        assert img.format == kind and img.size == (1920, 1280)
    assert not image_look.shrink(str(path)) and [p.name for p in tmp_path.iterdir()] == [path.name]


def test_the_ai_label_survives_and_a_broken_file_is_left_alone(tmp_path):
    from PIL import Image
    from lib import image_provenance
    path = tmp_path / "ai.jpg"
    Image.new("RGB", (2600, 1400), "navy").save(path, "JPEG")
    image_provenance.tag_trained_algorithmic_media(str(path))
    assert image_look.shrink(str(path)) and image_provenance.has_trained_algorithmic_media(path.read_bytes())
    broken = tmp_path / "x.jpg"
    broken.write_bytes(b"not a picture")
    assert not image_look.shrink(str(broken)) and broken.read_bytes() == b"not a picture"
