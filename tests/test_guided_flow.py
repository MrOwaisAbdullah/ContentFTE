"""Pasted briefs, background runs with saved progress, clear AI-key errors, setup status, autopilot approval."""
import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest

from lib import brief_parser, generation

BRIEF = """Topic: How to reduce cash on delivery returns in Pakistan
Main keyword: reduce COD returns in Pakistan
Related: fake COD orders, WhatsApp order confirmation, RTO rate, Shopify COD Pakistan
Reader: owner of a Pakistani online store losing money on refused parcels
Goal: reader sends us an enquiry
Slug: reduce-cod-returns-pakistan

Cover: why parcels come back, fake orders, WhatsApp confirmation, address
checks, advance payment, courier follow-up, what to measure each week.

Include: short summary, H2/H3/H4 headings, one comparison table of
confirmation methods (call, SMS, WhatsApp), one quote, 10 FAQs, a featured
image, an excerpt and 3 to 5 tags.

Internal links:
/ai-solutions-and-automation-services/
/website-design-development-services/
/blog/whatsapp-chatbot-for-business/

Rules: simple English. No prices. No invented numbers, clients or
results. Link a source for every statistic and say when it comes from a
vendor. Present the fixes as work we set up, not as do-it-yourself steps.
"""


# ---- parser
def test_parses_a_real_brief():
    b = brief_parser.parse(BRIEF)
    assert b["title"] == "How to reduce cash on delivery returns in Pakistan"
    assert b["keyword"] == "reduce COD returns in Pakistan"
    assert b["slug"] == "reduce-cod-returns-pakistan"
    assert b["related"] == ["fake COD orders", "WhatsApp order confirmation", "RTO rate", "Shopify COD Pakistan"]
    assert b["internal_links"] == ["/ai-solutions-and-automation-services/", "/website-design-development-services/",
                                   "/blog/whatsapp-chatbot-for-business/"]
    assert b["faq_count"] == 10
    assert "secondary_keywords" not in b          # "Related" is guidance, never the hard keyword gate
    assert b["operator_brief"] == BRIEF.strip()


@pytest.mark.parametrize("text,key,want", [
    ("**Main Keyword:** best crm", "keyword", "best crm"),
    ("- Keyword: best crm\r\n- Slug: https://x.test/blog/Best CRM/", "slug", "best-crm"),
    ("Secondary keywords: a one, b two", "secondary_keywords", "a one, b two"),
    ("Real details: We confirmed 40 orders by WhatsApp last week.", "owner_evidence",
     "We confirmed 40 orders by WhatsApp last week."),
])
def test_label_variants(text, key, want):
    assert brief_parser.parse(text)[key] == want


def test_unlabelled_text_is_kept_whole_and_nothing_is_guessed():
    b = brief_parser.parse("Write about winter jackets. Note: keep it short.")
    assert set(b) == {"operator_brief", "found"} and b["found"] == []
    assert brief_parser.parse("  ") == {}


def test_every_instruction_reaches_the_writer():
    meta = brief_parser.parse(BRIEF)
    payload = generation.build_brief_payload(keyword=meta["keyword"], brief_meta=meta)
    prompt = generation.render_prompt(payload)
    for part in ("one comparison table", "No invented numbers", "Reader: owner of a Pakistani", "10>"):
        assert part in prompt, part
    assert prompt.count("one comparison table") == 1
    assert payload["faq_min"] == 10


def test_an_old_transcript_reaches_the_writer_too():
    payload = generation.build_brief_payload(keyword="k", brief_meta={"source_transcript": "the spoken words"})
    assert "the spoken words" in generation.render_prompt(payload)


# ---- database flows
@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'flow.db'}")
    for key in ("GEMINI_API_KEY", "GFR_BASE_URL", "OPENROUTER_API_KEY", "GEMINI_BASE_URL"):
        monkeypatch.delenv(key, raising=False)
    import lib.db as d

    def reset():
        if d._engine is not None:
            d._engine.dispose()
        d._engine = None
        d._SessionLocal = None
    reset()
    d.init_db()
    yield d
    reset()


def _site(d, **settings):
    s = d.get_session()
    s.add(d.Site(slug="shop", name="Shop", site_type="custom", base_url="https://shop.test", settings=settings))
    s.commit()
    s.close()


def _article(d, aid):
    s = d.get_session()
    try:
        a = s.get(d.Article, aid)
        return {"title": a.title, "slug": a.slug, "status": a.status, "meta": dict(a.meta or {}), "md": a.content_md}
    finally:
        s.close()


def _client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sdk import errors
    from sdk.server import router
    app = FastAPI()
    errors.install(app)
    app.include_router(router)
    return TestClient(app)


def _envelope(**extra):
    return json.dumps({"status": "success", "Title": "Reduce COD returns", "Summary": "s", "FAQs": [],
                       "Generated Content": "Confirm every order before it ships. " * 20, **extra})


def test_submit_reads_keyword_title_and_slug_from_the_brief(db):
    from sdk import service
    _site(db)
    res = service.submit_article("shop", brief={"operator_brief": BRIEF}, create_site=False)
    art = _article(db, res["id"])
    assert art["title"].startswith("How to reduce cash") and art["slug"] == "reduce-cod-returns-pakistan"
    assert art["meta"]["keyword"] == "reduce COD returns in Pakistan"
    typed = service.submit_article("shop", keyword="other keyword", create_site=False,
                                   brief={"operator_brief": BRIEF, "title": "My title"})
    assert _article(db, typed["id"])["title"] == "My title"


def test_a_brief_without_any_topic_is_refused_with_help(db):
    _site(db)
    r = _client().post("/sdk/v1/articles", json={"site_slug": "shop", "brief": {"operator_brief": "Write something."}})
    assert r.status_code == 400 and "keyword" in r.json()["detail"] and r.json()["next"]


def test_resubmitting_replaces_the_brief_until_something_is_written(db):
    from sdk import service
    _site(db)
    first = service.submit_article("shop", keyword="reduce COD returns in Pakistan", create_site=False)
    again = service.submit_article("shop", brief={"operator_brief": BRIEF}, create_site=False)
    assert again["id"] == first["id"] and again["brief_updated"]
    assert _article(db, first["id"])["slug"] == "reduce-cod-returns-pakistan"
    s = db.get_session()
    s.get(db.Article, first["id"]).content_md = "written"
    s.commit()
    s.close()
    third = service.submit_article("shop", create_site=False,
                                   brief={"operator_brief": BRIEF.replace("10 FAQs", "4 FAQs")})
    assert "brief_updated" not in third and _article(db, first["id"])["meta"]["brief"]["faq_count"] == 10


def test_run_without_an_ai_key_says_so_and_is_saved(db):
    _site(db)
    c = _client()
    r = c.post("/sdk/v1/articles", json={"site_slug": "shop", "brief": {"operator_brief": BRIEF}, "instant": True})
    body = r.json()
    assert r.status_code == 200 and body["instant_triggered"] is False
    assert body["instant_error"]["code"] == "ai_not_configured"
    run = c.get(f"/sdk/v1/articles/{body['id']}/run").json()["run"]
    assert run["state"] == "failed" and "No AI key" in run["error"] and "Setup" in run["next"]
    assert c.post(f"/sdk/v1/articles/{body['id']}/run").status_code == 424
    assert c.post(f"/sdk/v1/articles/{body['id']}/generate").status_code == 424


def test_run_writes_then_stages_images_and_reports_done(db, monkeypatch):
    from sdk import service
    _site(db, ai={"gemini_api_key": "k"})
    seen = []

    async def fake(brief):
        seen.append(brief)
        return _envelope(Tags=["cod", "returns"])
    monkeypatch.setattr(service, "_default_generate", fake)
    monkeypatch.setattr(service, "stage_images", lambda aid: {"error": "no image key"})
    c = _client()
    aid = c.post("/sdk/v1/articles", json={"site_slug": "shop", "instant": True,
                                           "brief": {"operator_brief": BRIEF}}).json()["id"]
    got = c.get(f"/sdk/v1/articles/{aid}/run").json()
    assert got["run"]["state"] == "done" and got["has_content"] and got["run"]["image_error"] == "no image key"
    art = _article(db, aid)
    assert art["status"] == "drafted" and art["slug"] == "reduce-cod-returns-pakistan"
    assert art["meta"]["tags"] == ["cod", "returns"]
    # the brief's relative links arrive as this site's own full addresses
    assert seen[0]["internal_links"][0]["url"] == "https://shop.test/ai-solutions-and-automation-services/"
    assert seen[0]["site_base_url"] == "https://shop.test"
    # a second start needs an explicit rewrite
    assert c.post(f"/sdk/v1/articles/{aid}/run").status_code == 409
    assert c.post(f"/sdk/v1/articles/{aid}/run", json={"regenerate": True}).status_code == 200
    assert len(seen) == 2


def test_a_provider_refusal_is_saved_in_plain_words(db, monkeypatch):
    from sdk import service
    _site(db, ai={"gemini_api_key": "bad"})

    async def refuse(brief):
        raise RuntimeError("Error code: 401 - {'error': {'message': 'Missing Authentication header', 'code': 401}}")
    monkeypatch.setattr(service, "_default_generate", refuse)
    aid = service.submit_article("shop", keyword="k", create_site=False)["id"]
    asyncio.run(service.run_instant_pipeline(aid))
    run = service.get_run(aid)["run"]
    assert run["state"] == "failed" and run["code"] == "ai_key_rejected" and "refused" in run["error"]


def test_an_interrupted_run_is_not_shown_as_writing_for_ever():
    from sdk.service_runs import run_view
    old = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    new = datetime.now(timezone.utc).isoformat()
    assert run_view({"run": {"state": "writing", "updated_at": old}})["state"] == "failed"
    assert run_view({"run": {"state": "writing", "updated_at": new}})["state"] == "writing"
    assert run_view({}) is None


def test_brief_can_be_replaced_and_evidence_added(db):
    from sdk import service
    _site(db)
    aid = service.submit_article("shop", brief={"operator_brief": BRIEF}, create_site=False)["id"]
    c = _client()
    r = c.put(f"/sdk/v1/articles/{aid}/brief", json={"text": "Topic: New title", "owner_evidence": "We saw 12 refusals."})
    assert r.status_code == 200
    brief = _article(db, aid)["meta"]["brief"]
    assert brief["owner_evidence"] == "We saw 12 refusals." and "internal_links" not in brief
    assert _article(db, aid)["title"] == "New title"
    s = db.get_session()
    a = s.get(db.Article, aid)
    a.meta = {**a.meta, "run": {"state": "writing", "updated_at": datetime.now(timezone.utc).isoformat()}}
    s.commit()
    s.close()
    assert c.put(f"/sdk/v1/articles/{aid}/brief", json={"text": "Topic: X"}).status_code == 409


# ---- setup and AI test
def test_setup_lists_what_is_missing_then_ready(db):
    from sdk import service
    s = db.get_session()
    s.add(db.Site(slug="wp", name="WP", site_type="wordpress", base_url="https://wp.test", settings={}))
    s.commit()
    done = lambda: {x["key"]: x["done"] for x in service.site_setup("wp")["steps"]}   # noqa: E731
    assert done() == {"connect": False, "ai": False, "search": False, "voice": False, "images": False, "automation": False, "first_article": False}
    s.query(db.Site).filter_by(slug="wp").one().settings = {
        "wp": {"base_url": "https://wp.test", "username": "u", "app_password": "p"}, "ai": {"gemini_api_key": "k"},
        "content": {"brand_voice_prompt": "plain"}, "scheduler": {"enabled": True}}
    s.commit()
    s.close()
    out = service.site_setup("wp")
    assert out["ready"] and out["ai"]["gemini"] == "site" and not done()["first_article"]
    assert "error" in service.site_setup("nope")


def test_ai_probe_reports_each_provider_and_never_the_key(db, monkeypatch):
    import requests

    from sdk import service
    _site(db, ai={"gemini_api_key": "saved-secret"})
    calls = []

    class R:
        def __init__(self, code):
            self.status_code = code

    def fake_get(url, headers=None, **kw):
        calls.append((url, headers))
        return R(400)
    monkeypatch.setattr(requests, "get", fake_get)
    out = service.test_site_ai("shop")
    assert out["ok"] is False and "refused" in out["message"] and "saved-secret" not in json.dumps(out)
    assert "saved-secret" not in calls[0][0] and calls[0][1]["x-goog-api-key"] == "saved-secret"
    monkeypatch.setattr(requests, "get", lambda url, headers=None, **kw: calls.append((url, headers)) or R(200))
    assert service.test_site_ai("shop", "typed")["ok"] and calls[-1][1]["x-goog-api-key"] == "typed"


# ---- edits and refused posts
def test_editing_measures_the_saved_checks_again(db):
    from sdk import service
    _site(db)
    checks = {"words": {"pass": False, "value": 3, "need": 20}, "tldr": {"pass": False},
              "faqs": {"pass": True, "value": 1, "need": 1}, "summary": {"pass": False, "value": 0, "need": 160},
              "internal_links": {"pass": False, "value": 0, "need": 1}, "external_links": {"pass": True, "value": 1,
                                                                                            "need": 1}}
    s = db.get_session()
    s.add(db.Article(site_id=1, title="Title", status="drafted", content_md="too short text",
                     meta={"generation": {"checks": checks, "quality_score": 88},
                           "faqs": [{"question": "q", "answer": "a"}]}))
    s.commit()
    s.close()
    service.update_content(1, "TL;DR: good. [guide](https://shop.test/guide) " + "word " * 30)
    service.patch_article_meta(1, {"summary": "A short summary."})
    s = db.get_session()
    gen = s.get(db.Article, 1).meta["generation"]
    s.close()
    assert {k: v["pass"] for k, v in gen["checks"].items()} == {
        "words": True, "tldr": True, "faqs": True, "summary": True, "internal_links": True,
        "external_links": False}                       # the edit removed the only outside link
    assert gen["checks"]["words"]["need"] == 20 and gen["quality_score"] == 88


def test_a_refused_wordpress_post_is_remembered_until_it_arrives(db, monkeypatch):
    from sdk import service
    s = db.get_session()
    s.add(db.Site(slug="wp", name="W", site_type="wordpress", base_url="https://wp.test", settings={}))
    s.commit()
    s.add(db.Article(site_id=1, title="Title", status="approved", content_md="text"))
    s.commit()
    s.close()
    monkeypatch.setattr(service, "_stage_images_for", lambda *a, **k: {})
    answers = [{"ok": False, "error": "wrong password"}, {"ok": True, "post_id": 9, "url": "u", "status": "draft"}]
    monkeypatch.setattr(service, "_wp_push", lambda *a, **k: answers.pop(0))
    for want in ("wrong password", None):
        service.publish_article(1)
        s = db.get_session()
        assert s.get(db.Article, 1).meta.get("wp_error") == want
        s.close()


# ---- autopilot
@pytest.mark.parametrize("person,expected", [(True, []), (False, ["approve", "publish"])])
def test_owner_can_let_autopilot_approve(db, monkeypatch, person, expected):
    from lib.scheduler import tick
    from sdk import service
    monkeypatch.setenv("CONTENT_RULES_MODE", "block")
    _site(db, scheduler={"enabled": True, "buffer": 1}, posting_frequency="daily", auto_publish=True,
          require_approval=False, content_rules={"person_approves": person})
    s = db.get_session()
    s.add(db.Article(site_id=1, title="t", status="drafted", content_md="x"))
    s.commit()
    s.close()
    called = []
    monkeypatch.setattr(service, "approve_article", lambda *a, **k: called.append(("approve", k.get("force"))) or {})
    monkeypatch.setattr(service, "publish_article", lambda *a, **k: called.append(("publish", k.get("force"))) or {})
    asyncio.run(tick())
    assert [c[0] for c in called] == expected and not any(c[1] for c in called)   # the gate is never forced
