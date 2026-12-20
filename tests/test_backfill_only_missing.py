"""`backfill_postgres.py --only-missing`: additive sheet import that never
overwrites existing articles, keywords, briefs or published links."""
from __future__ import annotations

import importlib.util
import os
import sys

import pytest
from sqlalchemy import func, select

from lib import store

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "t"

USAGE_OLD = {
    "Timestamp": "2026-10-18 07:54:33 UTC", "Model": "m-old", "Agent": "Output Agent",
    "Stage": "output", "Status": "success", "Latency (s)": "1.0",
}
USAGE_NEW = {
    "Timestamp": "2026-10-18 08:00:00 UTC", "Model": "m-new", "Agent": "Output Agent",
    "Stage": "output", "Status": "success", "Latency (s)": "2.0",
}

RECORDS = {
    "research_data": [
        # exists already: must not clobber the console-edited snapshot/status
        {"Keyword/Topic": "existing kw", "Search Volume": "999",
         "Difficulty": "50", "User Intent": "commercial",
         "Content Summary": "sheet overwrite", "Generated": "No"},
        {"Keyword/Topic": "new research kw", "Search Volume": "100",
         "Difficulty": "5", "User Intent": "informational",
         "Content Summary": "fresh research", "Generated": "No"},
        # longer than keyword_ledger.keyword (300): skipped, not imported
        {"Keyword/Topic": "x" * 301, "Content Summary": "too long"},
    ],
    "content_briefs": [
        {"Keyword/Topic": "existing kw", "Brief Content": "sheet brief overwrite",
         "Content Summary": "sheet overwrite", "Generated": "Yes"},
        # keyword exists but has no brief yet: the missing brief is imported
        {"Keyword/Topic": "no brief kw", "Brief Content": "filled brief",
         "Content Summary": "research only", "Generated": "Yes"},
        {"Keyword/Topic": "brief only kw", "Brief Content": "brand new brief",
         "Content Summary": "brief summary", "Generated": "Yes"},
    ],
    "generated_posts": [
        # exists already: console content and approved status must stay
        {"Title": "Approved Post", "Generated Content": "sheet stale body",
         "Approve/Disapprove": "", "Published": "No", "Quality Score": "10"},
        {"Title": "New Post", "Generated Content": "fresh body",
         "Approve/Disapprove": "Approved", "Published": "No", "Quality Score": "90"},
        {"Title": "New Published Post", "Generated Content": "fresh published body",
         "Approve/Disapprove": "Approved", "Published": "Yes", "Quality Score": "88"},
    ],
    "published_posts": [
        # existing title (even with a different URL): skipped, status/URL untouched
        {"Keyword/Topic": "Approved Post",
         "Post URL": "https://owaisabdullah.dev/blog/approved-post/"},
        {"Keyword/Topic": "Live Post",
         "Post URL": "https://owaisabdullah.dev/blog/live-post-new-url/"},
        # imported earlier in this same run from generated_posts: URL applies
        {"Keyword/Topic": "New Post",
         "Post URL": "https://owaisabdullah.dev/blog/new-post/"},
        # unknown title: stub published article for the URL inventory
        {"Keyword/Topic": "Stub Post",
         "Post URL": "https://owaisabdullah.dev/blog/stub-post/"},
        # failed publish (no URL): ignored
        {"Keyword/Topic": "Broken Row", "Post URL": ""},
    ],
    "ContentSpark_Keywords": [
        {"Keyword": "existing kw", "Primary Keyword": "p", "Status": "claimed"},
        {"Keyword": "new research kw", "Primary Keyword": "p2", "Status": "available"},
        {"Keyword": "queue only kw", "Primary Keyword": "p3", "Status": "available"},
        {"Keyword": "", "Primary Keyword": "", "Status": "available"},
    ],
    "usage logs": [USAGE_OLD, USAGE_NEW],
    "image_logs": [
        {"Timestamp": "2026-10-18 11:59:42 UTC", "Model": "flux",
         "Stage": "result", "Subject": "Approved Post", "Status": "passed",
         "Cost (USD)": "0.002", "Slot": "featured"},
    ],
    "review": [
        {"Timestamp": "2026-10-13 11:01 UTC", "Status": "APPROVED",
         "Title": "Approved Post", "Quality Score": "91", "Summary": "ok",
         "Reason": ""},
    ],
    "performance": [
        {"Timestamp": "2026-10-12 09:00 UTC", "Title": "Approved Post",
         "URL": "https://owaisabdullah.dev/blog/approved-post/",
         "Impressions": "120", "Clicks": "4", "CTR": "3.3%",
         "Average Position": "8.2", "Finding": "f", "Suggested Edit": "e",
         "Status": "open"},
    ],
    "audit": [
        {"Title": "Approved Post", "Keyword/Topic": "existing kw",
         "Quality Score": "70", "Claims Notes": "checked",
         "Timestamp": "2026-10-11 10:00 UTC"},
    ],
    "freshness_sweep": [
        {"Timestamp": "2026-10-10 10:00 UTC", "Title": "Approved Post",
         "Status": "fresh", "Reason": "current",
         "Suggested Edit": "none"},
    ],
}

EXPECTED_MISSING = {
    "keyword": 1,           # new research kw (long cell skipped)
    "brief": 2,             # no brief kw + brief only kw
    "article": 2,           # New Post + New Published Post
    "published": 2,         # New Post (URL) + Stub Post; existing titles skipped
    "keyword_queue": 1,     # queue only kw
    "usage": 1,             # USAGE_OLD already has its sheet_ref; USAGE_NEW is new
    "image": 1,
    "review": 1,
    "performance": 1,
    "claims": 1,
    "freshness": 1,
}


def _load_backfill():
    path = os.path.join(REPO_ROOT, "scripts", "backfill_postgres.py")
    spec = importlib.util.spec_from_file_location("backfill_only_missing_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def temp_db(tmp_path):
    import lib.db as db

    old_url = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp_path / 'only_missing_test.db'}"
    db._engine = None
    db._SessionLocal = None
    db.init_db()
    yield db
    if db._engine is not None:
        db._engine.dispose()
    db._engine = None
    db._SessionLocal = None
    if old_url is None:
        os.environ.pop("DATABASE_URL", None)
    else:
        os.environ["DATABASE_URL"] = old_url


def _seed(temp_db):
    from lib.db import Article, AuditLog, get_session
    from lib.ledger import upsert_keyword

    s = get_session()
    try:
        site = store.get_or_create_site(s, SITE)
        approved = Article(
            site_id=site.id, title="Approved Post", slug="approved-post",
            status="approved", content_md="console edit",
            meta={"edited": True, "scores": {"quality": 95}},
        )
        live = Article(
            site_id=site.id, title="Live Post", slug="live-post",
            status="published", content_md="live body",
            meta={"published_url": "https://owaisabdullah.dev/blog/live-post/"},
        )
        s.add_all([approved, live])
        upsert_keyword(s, site.id, "existing kw", research_snapshot={
            "brief": "console brief", "summary": "console summary"})
        upsert_keyword(s, site.id, "no brief kw", research_snapshot={
            "summary": "research only"})
        # USAGE_OLD was already imported in an earlier run.
        s.add(AuditLog(action="usage.model", payload=store.map_usage_log_row(USAGE_OLD),
                       site_id=site.id))
        s.commit()
        return site.id
    finally:
        s.close()


def _fetch(worksheet):
    return RECORDS.get(worksheet, [])


def test_only_missing_skips_existing_and_inserts_missing(temp_db):
    site_id = _seed(temp_db)
    job = _load_backfill()

    # Dry run counts only what would be added and creates/writes nothing.
    dry = job.backfill(fetch_records=_fetch, dry_run=True, site_slug=SITE,
                       only_missing=True)
    assert dry["only_missing"] is True
    assert dry["counts"] == EXPECTED_MISSING
    assert dry["verify"] is None
    s = temp_db.get_session()
    try:
        assert s.execute(select(func.count()).select_from(temp_db.Article)).scalar_one() == 2
        assert s.execute(select(func.count()).select_from(temp_db.KeywordLedger)).scalar_one() == 2
        assert s.execute(select(func.count()).select_from(temp_db.AuditLog)).scalar_one() == 1
        assert s.execute(select(func.count()).select_from(temp_db.CostLedger)).scalar_one() == 0
    finally:
        s.close()

    res = job.backfill(fetch_records=_fetch, site_slug=SITE, only_missing=True)
    assert res["status"] == "ok"
    assert res["only_missing"] is True
    assert res["counts"] == EXPECTED_MISSING
    # 2 existing + 3 new keywords (new research, brief only, queue only);
    # 2 existing articles + New Post + New Published Post + Stub Post.
    assert res["verify"] == {"site": SITE, "keywords": 5, "articles": 5}

    s = temp_db.get_session()
    try:
        # Existing article kept its console content, approved status and meta.
        approved = s.execute(select(temp_db.Article).where(
            temp_db.Article.title == "Approved Post")).scalars().one()
        assert approved.content_md == "console edit"
        assert approved.status == "approved"
        assert approved.meta["edited"] is True
        assert "published_url" not in approved.meta
        assert approved.meta["scores"]["quality"] == 95

        # Existing published article keeps its original URL/status (row skipped).
        live = s.execute(select(temp_db.Article).where(
            temp_db.Article.title == "Live Post")).scalars().one()
        assert live.status == "published"
        assert live.meta["published_url"] == "https://owaisabdullah.dev/blog/live-post/"

        # Existing keyword keeps its console brief/snapshot; queue row skipped.
        existing = s.execute(select(temp_db.KeywordLedger).where(
            temp_db.KeywordLedger.keyword == "existing kw")).scalars().one()
        assert existing.research_snapshot["brief"] == "console brief"
        assert existing.research_snapshot["summary"] == "console summary"
        assert "primary_keyword" not in existing.research_snapshot

        # Missing brief filled on an existing keyword without clobbering summary.
        no_brief = s.execute(select(temp_db.KeywordLedger).where(
            temp_db.KeywordLedger.keyword == "no brief kw")).scalars().one()
        assert no_brief.research_snapshot["brief"] == "filled brief"
        assert no_brief.research_snapshot["summary"] == "research only"

        # Missing keywords created; the 301-char cell was not inserted.
        keywords = {k.keyword: k for k in s.execute(
            select(temp_db.KeywordLedger)).scalars()}
        assert "x" * 301 not in keywords
        assert keywords["new research kw"].research_snapshot["summary"] == "fresh research"
        assert keywords["brief only kw"].research_snapshot["brief"] == "brand new brief"
        assert keywords["queue only kw"].status == "queued"

        # Imported article gets both its generated content and its published URL.
        new_post = s.execute(select(temp_db.Article).where(
            temp_db.Article.title == "New Post")).scalars().one()
        assert new_post.content_md == "fresh body"
        assert new_post.status == "published"
        assert new_post.meta["published_url"] == "https://owaisabdullah.dev/blog/new-post/"
        stub = s.execute(select(temp_db.Article).where(
            temp_db.Article.title == "Stub Post")).scalars().one()
        assert stub.status == "published"
        assert stub.slug == "stub-post"
        assert s.execute(select(temp_db.Article).where(
            temp_db.Article.title == "Broken Row")).scalars().first() is None

        # History: the seeded usage row was not duplicated; the new one was added.
        refs = store.existing_sheet_refs(s, "usage.model")
        assert store.map_usage_log_row(USAGE_OLD)["sheet_ref"] in refs
        assert store.map_usage_log_row(USAGE_NEW)["sheet_ref"] in refs
        assert s.execute(select(func.count()).select_from(temp_db.AuditLog).where(
            temp_db.AuditLog.action == "usage.model")).scalar_one() == 2
        costs = list(s.execute(select(temp_db.CostLedger)).scalars())
        assert len(costs) == 1 and costs[0].article_id == approved.id
    finally:
        s.close()

    # Re-running --only-missing is a complete no-op.
    again = job.backfill(fetch_records=_fetch, site_slug=SITE, only_missing=True)
    assert all(v == 0 for v in again["counts"].values()), again["counts"]
    assert again["verify"] == {"site": SITE, "keywords": 5, "articles": 5}
    s = temp_db.get_session()
    try:
        assert s.execute(select(func.count()).select_from(temp_db.Article)).scalar_one() == 5
        assert s.execute(select(func.count()).select_from(temp_db.KeywordLedger)).scalar_one() == 5
        assert s.execute(select(func.count()).select_from(temp_db.AuditLog)).scalar_one() == 6
        assert s.execute(select(func.count()).select_from(temp_db.CostLedger)).scalar_one() == 1
    finally:
        s.close()


def test_only_missing_dry_run_does_not_create_the_site(temp_db):
    job = _load_backfill()
    res = job.backfill(fetch_records=_fetch, dry_run=True, site_slug=SITE,
                       only_missing=True)
    assert res["counts"]["article"] == 3  # all three generated_posts rows (site is empty)
    assert res["counts"]["keyword"] == 2  # existing kw + new research kw; long cell skipped
    s = temp_db.get_session()
    try:
        assert store.get_or_create_site(s, SITE, create=False) is None
        assert s.execute(select(func.count()).select_from(temp_db.Article)).scalar_one() == 0
        assert s.execute(select(func.count()).select_from(temp_db.KeywordLedger)).scalar_one() == 0
        assert s.execute(select(func.count()).select_from(temp_db.Site)).scalar_one() == 0
    finally:
        s.close()


def test_cli_wires_only_missing(monkeypatch):
    job = _load_backfill()
    captured = {}

    def fake_backfill(**kwargs):
        captured.update(kwargs)
        return {"dry_run": kwargs.get("dry_run"), "only_missing": kwargs.get("only_missing"),
                "counts": {}, "verify": None}

    monkeypatch.setattr(job, "backfill", fake_backfill)
    monkeypatch.setattr(sys, "argv", ["backfill_postgres.py", "--only-missing",
                                      "--dry-run", "--site", SITE])
    job.main()
    assert captured == {"dry_run": True, "site_slug": SITE, "only_missing": True}
