"""Operator content rules (skills/seo-pack/references/content-rules.md)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from lib import content_rules as cr, post_publish, quality_gate
from scripts import post_publish_review

EVIDENCE = "We installed the panel in a Gulshan clinic in two days and charged Rs 45,000 for it."
GOOD = ("Solar panel installation in Karachi takes two days for a small clinic.\n\n## What it costs\n"
        "We installed the panel in a Gulshan clinic in two days and charged Rs 45,000. "
        "See [our installation service](https://shop.test/services/solar).\n")


def _ctx(**over):
    base = {"mode": "block", "client_site": True, "allowed_domains": [], "base_url": "https://shop.test",
            "offer_urls": ["https://shop.test/services/solar"], "evidence": [EVIDENCE], "sources": []}
    return {**base, **over}


def _blocking(content, ctx, keyword="solar panel installation Karachi"):
    return cr.assess(content_md=content, keyword=keyword, ctx=ctx)["blocking"]


def test_good_draft_passes():
    assert _blocking(GOOD, _ctx()) == []


def test_each_gate_rule_blocks():
    assert any(b.startswith("answer:") for b in _blocking("Welcome to our blog. " * 40 + GOOD, _ctx()))
    assert any(b.startswith("unique:") for b in _blocking(GOOD, _ctx(evidence=[])))
    assert any(b.startswith("source:") for b in _blocking(GOOD + "\nA rival charges $999.", _ctx()))
    assert any(b.startswith("links:") for b in _blocking(GOOD + "\n[x](https://spam.example/a)", _ctx()))
    assert any(b.startswith("offer:") for b in _blocking(GOOD, _ctx(offer_urls=["https://shop.test/other"])))
    assert not _blocking(GOOD + "\n[x](https://ok.example/a)", _ctx(allowed_domains=["ok.example"]))
    assert cr.assess(content_md="x", keyword="k", ctx=_ctx(mode="warn"))["blocking"] == []


def test_gate_applies_rules_only_when_given():
    res = quality_gate.assess(content_md=GOOD, meta={}, keyword="solar panel installation Karachi",
                              rules=_ctx(evidence=[]))
    assert not res["pass"] and any(b.startswith("unique:") for b in res["blocking"])


def test_block_is_the_default(monkeypatch):
    monkeypatch.delenv("CONTENT_RULES_MODE", raising=False)
    assert cr.settings_for({})["mode"] == "block"
    assert cr.settings_for({"content_rules": {"mode": "warn"}})["mode"] == "warn"


def test_topic_tags_and_mix():
    assert cr.topic_type("Shopify launches new checkout") == cr.NEWS
    assert cr.topic_type("how to choose solar panels") == cr.LASTING
    assert cr.topic_type("anything", "news") == cr.NEWS
    items = ["n", "l"]
    kind = lambda i: cr.NEWS if i == "n" else cr.LASTING                    # noqa: E731
    assert cr.order_by_mix(items, [cr.LASTING, cr.LASTING], kind) == ["n", "l"]
    assert cr.order_by_mix(items, [cr.LASTING, cr.NEWS], kind) == ["l", "n"]
    assert cr.order_by_mix(["n"], [cr.NEWS], kind) == ["n"]


def test_after_publishing_rules():
    def review(**kw):
        args = {"topic_type": cr.LASTING, "age_days": 40, "clicks": 0, "impressions": 500, "position": 5}
        return post_publish.review_page(**{**args, **kw})
    assert review(age_days=27)["status"] == "waiting"
    assert review()["actions"] == [post_publish.RETITLE]
    assert review(position=15)["actions"] == [post_publish.IMPROVE]
    assert review(clicks=50)["actions"] == []
    assert review(impressions=3)["actions"] == []
    assert post_publish.CHECK_PRODUCT in review(topic_type=cr.NEWS, age_days=15)["actions"]


def test_competing_pages_and_weekly_review():
    def query(prop, start, end, dims, limit):
        if dims == ["page"]:
            return [{"keys": ["https://s.test/a"], "clicks": 0, "impressions": 300, "position": 12}]
        return [{"keys": ["https://s.test/a", "solar cost"], "impressions": 50},
                {"keys": ["https://s.test/b", "solar cost"], "impressions": 40}]
    arts = [{"id": 1, "title": "A", "url": "https://s.test/a", "type": cr.LASTING,
             "published_at": datetime.now(timezone.utc) - timedelta(days=60)}]
    lines = post_publish_review.review(sites=[("s", "sc-domain:s.test", arts)], query=query, today=date.today())
    assert any("improve_content" in l for l in lines) and any("merge and redirect" in l for l in lines)


def test_monthly_report_order_and_missing_numbers():
    text = post_publish.monthly_report(site="s", current={"clicks": 10, "impressions": 900}, previous=None,
                                       enquiries=4)
    order = [text.index(k) for k in ("Clicks", "Enquiries", "WhatsApp taps", "Impressions")]
    assert order == sorted(order) and "WhatsApp taps: not tracked" in text


# ---- wiring: the scheduler, the writer and the keyword queue
import asyncio

import pytest


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'rules.db'}")
    monkeypatch.setenv("CONTENT_RULES_MODE", "block")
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
    site = d.Site(slug="blog", name="Blog", settings=settings)
    s.add(site)
    s.commit()
    return s, site


def test_scheduler_never_approves_by_itself(db, monkeypatch):
    from lib.scheduler import tick
    from sdk import service
    s, site = _site(db, scheduler={"enabled": True, "buffer": 1}, posting_frequency="daily",
                    auto_publish=True, require_approval=False)
    s.add(db.Article(site_id=site.id, title="t", status="drafted", content_md="x"))
    s.commit()
    s.close()
    called = []
    monkeypatch.setattr(service, "approve_article", lambda *a, **k: called.append("approve") or {})
    monkeypatch.setattr(service, "publish_article", lambda *a, **k: called.append("publish") or {})
    acts = asyncio.run(tick())
    assert called == [] and any(a["action"] == "waiting_for_approval" for a in acts)


def test_existing_published_page_stops_a_second_one(db):
    from sdk import service
    s, site = _site(db)
    s.add(db.Article(site_id=site.id, title="Solar panel installation cost", status="published", content_md="x"))
    new = db.Article(site_id=site.id, title="solar panel installation cost Karachi", status="briefed")
    s.add(new)
    s.commit()
    new_id = new.id
    s.close()
    res = asyncio.run(service.generate_content(new_id))
    assert res.get("code") == "existing_page" and res["existing_article_id"]


def test_next_keyword_keeps_the_mix(db):
    from lib.ledger import next_keyword
    s, site = _site(db)
    s.add(db.Article(site_id=site.id, title="Acme launches new feature", status="published"))
    s.add(db.KeywordLedger(site_id=site.id, keyword="Acme announces update", status="approved", priority_score=9))
    s.add(db.KeywordLedger(site_id=site.id, keyword="how to choose a crm", status="approved", priority_score=1))
    s.commit()
    assert next_keyword(s, site.id).keyword == "how to choose a crm"
    s.close()
