"""Backfill Postgres from the existing Google Sheets (Sheets → Postgres cutover).

Usage:
    python scripts/backfill_postgres.py [--dry-run] [--site SLUG] [--only-missing]

Content worksheets (the pipeline's own rows):
    research_data, content_briefs, generated_posts, published_posts,
    ContentSpark_Keywords (separate spreadsheet)
each upserted through `lib/store.py` — the same mappers the live dual-write
uses — so a backfill and a live run converge to identical rows.

`--only-missing` makes the import additive: keywords, briefs, article titles
and published URLs already in the database are skipped instead of overwritten,
so console edits and statuses (for example approved articles) are never reset
by a sheet re-import. `--dry-run` reports how many rows `--only-missing` would
add. Historical worksheets are already insert-only (deduped by `sheet_ref`).

Historical worksheets (the operator's logs, imported once as history):
    usage logs    -> audit_log action=usage.model   (model performance)
    image_logs    -> cost_ledger kind=image (+ audit usage.image when no
                     article matches the Subject title)
    review        -> audit_log action=article.review
    performance   -> audit_log action=search.performance
    audit         -> audit_log action=article.claims_audit
                     ('claims_audit' is an alias of this same tab — fetched
                     once, never twice)
    freshness_sweep -> audit_log action=article.freshness

Idempotency: keyword/article upserts are keyed on site+keyword / site+title;
historical rows carry a deterministic `sheet_ref` in their payload/detail and
existing refs are preloaded once per action, so a re-run inserts nothing
twice. `approved_unpublished` is a FILTER view of generated_posts —
deliberately not backfilled (it would just re-upsert the same articles).
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from typing import Any, Callable, Dict, List, Optional

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

from dotenv import load_dotenv

# Load .env BEFORE lib.db can build an engine — without this a direct run
# silently falls back to the legacy sqlite file instead of Postgres.
load_dotenv(os.path.join(REPO_ROOT, ".env"))

from sqlalchemy import select

from lib.db import Article, KeywordLedger, get_session, init_db
from lib.store import (
    MAX_KEYWORD_LEN,
    existing_cost_refs,
    existing_sheet_refs,
    get_or_create_site,
    map_brief_row,
    map_claims_audit_row,
    map_freshness_row,
    map_generated_post_row,
    map_image_log_row,
    map_performance_row,
    map_research_row,
    map_review_row,
    map_usage_log_row,
    mirror_article,
    mirror_brief,
    mirror_keyword,
    mirror_keyword_queue,
    mirror_published_post,
    mirror_sheet_audit,
    mirror_sheet_cost,
    title_article_index,
    verify_cutover,
)

logger = logging.getLogger(__name__)

# Content first (so published_posts matches real articles, not stubs), the
# keyword queue next (additive merge — order-safe either way), then history.
BACKFILL_ORDER = [
    ("research_data", "keyword"),
    ("content_briefs", "brief"),
    ("generated_posts", "article"),
    ("published_posts", "published"),
    ("ContentSpark_Keywords", "keyword_queue"),
    ("usage logs", "usage"),
    ("image_logs", "image"),
    ("review", "review"),
    ("performance", "performance"),
    ("audit", "claims"),
    ("freshness_sweep", "freshness"),
]

# action for each historical-audit worksheet
AUDIT_ACTIONS = {
    "usage": "usage.model",
    "review": "article.review",
    "performance": "search.performance",
    "claims": "article.claims_audit",
    "freshness": "article.freshness",
}

COUNT_KINDS = ["keyword", "brief", "article", "published", "keyword_queue",
               "usage", "image", "review", "performance", "claims",
               "freshness"]


def _default_fetch(worksheet_name: str) -> List[Dict[str, Any]]:
    """Reads a worksheet as records (dict keyed by header). Lazy import so
    tests and dry tooling don't need Sheets creds. ContentSpark_Keywords
    lives in its own spreadsheet, not a tab of ContentSpark."""
    if worksheet_name == "ContentSpark_Keywords":
        try:
            from tools.sheet_tool import get_gspread_client

            return get_gspread_client().open("ContentSpark_Keywords").sheet1 \
                .get_all_records()
        except Exception as e:
            logger.warning(f"fetch 'ContentSpark_Keywords' failed: {e}")
            return []

    from tools.sheet_tool import manage_sheet_data

    res = manage_sheet_data(worksheet_name=worksheet_name, action="get_all_records")
    if res.get("status") != "success":
        logger.warning(f"fetch '{worksheet_name}' failed: {res.get('message')}")
        return []
    return res.get("data") or []


class _HistoryState:
    """Preloaded idempotency sets + the title -> article_id index shared by
    every historical worksheet (one read, not one per row)."""

    def __init__(self, session, site_id: int):
        self.session = session
        self.site_id = site_id
        self.audit_refs: Dict[str, set] = {}
        self.cost_refs: Optional[set] = None
        self.titles = title_article_index(session, site_id)

    def refs_for(self, action: str) -> set:
        if action not in self.audit_refs:
            self.audit_refs[action] = existing_sheet_refs(self.session, action)
        return self.audit_refs[action]

    def image_cost_refs(self) -> set:
        if self.cost_refs is None:
            self.cost_refs = existing_cost_refs(self.session, "image")
        return self.cost_refs


class _MissingState:
    """What the target site already has, for `--only-missing`.

    Preloaded once for the whole run: keywords and briefed keywords, article
    titles (title -> id), and every published URL already recorded on an
    article. A row whose key is present is skipped before any mirror runs, so
    console edits (content, status, URL, snapshot) are never overwritten.
    """

    def __init__(self, session, site):
        self.session = session
        self.keywords: set = set()
        self.briefed: set = set()
        self.titles: Dict[str, int] = {}
        self.published_urls: set = set()
        # Titles that must not receive a published_posts update: those already
        # in the database before this run (console status wins) plus rows
        # already handled in this run. Articles imported in this run from
        # generated_posts are NOT blocked here, so their published URL/status
        # still comes across with the same import.
        self.published_blocked_titles: set = set()
        if site is None:
            return
        for keyword, snap in session.execute(
            select(KeywordLedger.keyword, KeywordLedger.research_snapshot)
            .where(KeywordLedger.site_id == site.id)
        ).all():
            self.keywords.add(keyword)
            # mirror_brief always writes a "brief" key; any existing key means
            # the brief was already imported (or created in the console).
            if isinstance(snap, dict) and "brief" in snap:
                self.briefed.add(keyword)
        for art_id, title, meta in session.execute(
            select(Article.id, Article.title, Article.meta)
            .where(Article.site_id == site.id)
        ).all():
            clean_title = (title or "").strip()
            self.titles[clean_title] = art_id
            self.published_blocked_titles.add(clean_title)
            if isinstance(meta, dict) and meta.get("published_url"):
                self.published_urls.add(str(meta["published_url"]))


def _handle_audit(kind: str, records: List[Dict[str, Any]], state: _HistoryState,
                  counts: Dict[str, int], dry_run: bool,
                  mapper: Callable[[Dict[str, Any]], Dict[str, Any]],
                  only_missing: bool = False) -> None:
    """One historical worksheet -> audit_log rows (idempotent on sheet_ref)."""
    action = AUDIT_ACTIONS[kind]
    if dry_run:
        if not only_missing:
            counts[kind] += len(records)
            return
        # --only-missing dry run: count only rows whose sheet_ref is new.
        seen = set(state.refs_for(action)) if state is not None else set()
        for rec in records:
            ref = str((mapper(rec) or {}).get("sheet_ref") or "")
            if ref and ref not in seen:
                seen.add(ref)
                counts[kind] += 1
        return
    seen = state.refs_for(action)
    for rec in records:
        payload = mapper(rec)
        article_id = state.titles.get(str(payload.get("title") or "").strip())
        if mirror_sheet_audit(state.session, action=action, payload=payload,
                              ts_raw=rec.get("Timestamp"), seen=seen,
                              article_id=article_id, site_id=state.site_id):
            counts[kind] += 1
    state.session.commit()


def _handle_image(records: List[Dict[str, Any]], state: _HistoryState,
                  counts: Dict[str, int], dry_run: bool,
                  only_missing: bool = False) -> None:
    """image_logs -> cost_ledger rows attached to the matching article; rows
    whose Subject matches no article keep their history as audit rows."""
    if dry_run:
        if not only_missing:
            counts["image"] += len(records)
            return
        # Count only new refs (cost rows vs audit fallback), matching the write path.
        cost_seen = set(state.image_cost_refs()) if state is not None else set()
        audit_seen = set(state.refs_for("usage.image")) if state is not None else set()
        titles = state.titles if state is not None else {}
        for rec in records:
            detail = map_image_log_row(rec)
            subject = str(detail.get("subject") or "").strip()
            ref = str(detail.get("sheet_ref") or "")
            if not ref:
                continue
            if titles.get(subject) is not None:
                if ref not in cost_seen:
                    cost_seen.add(ref)
                    counts["image"] += 1
            elif ref not in audit_seen:
                audit_seen.add(ref)
                counts["image"] += 1
        return
    cost_seen = state.image_cost_refs()
    audit_seen = state.refs_for("usage.image")
    for rec in records:
        detail = map_image_log_row(rec)
        subject = str(detail.get("subject") or "").strip()
        article_id = state.titles.get(subject)
        if article_id is not None:
            if mirror_sheet_cost(state.session, kind="image",
                                 amount_usd=float(rec.get("Cost (USD)") or 0),
                                 detail=detail, article_id=article_id,
                                 ts_raw=rec.get("Timestamp"), seen=cost_seen):
                counts["image"] += 1
        elif mirror_sheet_audit(state.session, action="usage.image",
                                payload=detail, ts_raw=rec.get("Timestamp"),
                                seen=audit_seen, site_id=state.site_id):
            counts["image"] += 1
    state.session.commit()


def _handle_published(records: List[Dict[str, Any]], state: _HistoryState,
                      counts: Dict[str, int], dry_run: bool,
                      site_slug: str, only_missing: bool = False,
                      missing: Optional[_MissingState] = None) -> None:
    """published_posts -> article published URL/slug/status; unknown titles
    become stub published articles (URL inventory for sitemap/decay).

    With only_missing, rows whose title or URL is already recorded are skipped
    entirely: mirror_published_post would otherwise force status=published on
    an existing article the console may have edited."""
    for rec in records:
        title = str(rec.get("Keyword/Topic") or "").strip()
        url = str(rec.get("Post URL") or "").strip()
        if only_missing:
            if not title or not url:
                continue
            if title in missing.published_blocked_titles or url in missing.published_urls:
                continue
        if dry_run:
            counts["published"] += 1
            if only_missing:
                missing.titles[title] = 0
                missing.published_urls.add(url)
                missing.published_blocked_titles.add(title)
                if state is not None:
                    state.titles.setdefault(title, 0)
            continue
        art, changed = mirror_published_post(
            state.session, title=title, url=url, site_slug=site_slug)
        if changed:
            counts["published"] += 1
        if art is not None:
            # keep the shared title index warm for later worksheets
            state.titles.setdefault(title, art.id)
            if only_missing:
                missing.titles.setdefault(title, art.id)
                missing.published_urls.add(url)
                missing.published_blocked_titles.add(title)
    if not dry_run:
        state.session.commit()


def backfill(fetch_records: Callable[[str], List[Dict[str, Any]]] = _default_fetch,
             dry_run: bool = False, site_slug: str = "",
             only_missing: bool = False) -> Dict[str, Any]:
    init_db()
    session = get_session()
    counts: Dict[str, int] = {k: 0 for k in COUNT_KINDS}
    try:
        site_id: Optional[int] = None
        state: Optional[_HistoryState] = None
        missing: Optional[_MissingState] = None
        if not dry_run:
            site_id = get_or_create_site(session, site_slug).id
        if only_missing:
            # Dry-run must not create the site just to inspect it.
            missing = _MissingState(
                session, get_or_create_site(session, site_slug, create=False))

        for worksheet, kind in BACKFILL_ORDER:
            records = fetch_records(worksheet) or []
            if kind in ("keyword", "brief", "article"):
                for rec in records:
                    headers = list(rec.keys())
                    row = [rec[h] for h in headers]
                    if kind == "keyword":
                        data = map_research_row(row, headers)
                        key = str(data.get("keyword") or "").strip()
                        valid = bool(key) and len(key) <= MAX_KEYWORD_LEN
                        if only_missing and (not valid or key in missing.keywords):
                            continue
                        if dry_run:
                            counts[kind] += 1
                            if only_missing:
                                missing.keywords.add(key)
                            continue
                        res = mirror_keyword(session, site_slug=site_slug, **data)
                        if only_missing:
                            if res is not None:
                                counts[kind] += 1
                                missing.keywords.add(key)
                        else:
                            counts[kind] += 1
                    elif kind == "brief":
                        data = map_brief_row(row, headers)
                        key = str(data.get("keyword") or "").strip()
                        valid = bool(key) and len(key) <= MAX_KEYWORD_LEN
                        if only_missing and (not valid or key in missing.briefed):
                            continue
                        if dry_run:
                            counts[kind] += 1
                            if only_missing:
                                missing.briefed.add(key)
                                missing.keywords.add(key)
                            continue
                        res = mirror_brief(session, site_slug=site_slug, **data)
                        if only_missing:
                            if res is not None:
                                counts[kind] += 1
                                missing.briefed.add(key)
                                missing.keywords.add(key)
                        else:
                            counts[kind] += 1
                    else:
                        data = map_generated_post_row(row, headers)
                        title = str(data.get("title") or "").strip()
                        if only_missing and (not title or title in missing.titles):
                            continue
                        if dry_run:
                            counts[kind] += 1
                            if only_missing:
                                missing.titles[title] = 0
                            continue
                        res = mirror_article(session, site_slug=site_slug, **data)
                        if only_missing:
                            if res is not None:
                                counts[kind] += 1
                                missing.titles[title] = res.id
                        else:
                            counts[kind] += 1
                if not dry_run:
                    session.commit()
                if kind == "article" and (not dry_run or (only_missing and dry_run)):
                    # build the shared title index AFTER generated_posts so
                    # articles created this run are findable by the
                    # historical worksheets' title lookups
                    state = _HistoryState(session, site_id or 0)
            elif kind == "published":
                _handle_published(records, state, counts, dry_run, site_slug,
                                  only_missing, missing)
            elif kind == "keyword_queue":
                for rec in records:
                    key = str(rec.get("Keyword") or "").strip()
                    if only_missing and (not key or len(key) > MAX_KEYWORD_LEN
                                         or key in missing.keywords):
                        continue
                    if dry_run:
                        counts[kind] += 1
                        if only_missing:
                            missing.keywords.add(key)
                        continue
                    _row, changed = mirror_keyword_queue(
                        session, keyword=key,
                        primary=str(rec.get("Primary Keyword") or ""),
                        secondary=str(rec.get("Secondary Keywords") or ""),
                        status=str(rec.get("Status") or ""),
                        site_slug=site_slug)
                    if changed:
                        counts[kind] += 1
                        if only_missing:
                            missing.keywords.add(key)
                if not dry_run:
                    session.commit()
            elif kind == "image":
                _handle_image(records, state, counts, dry_run, only_missing)
            else:
                _handle_audit(kind, records, state, counts, dry_run,
                              {"usage": map_usage_log_row,
                               "review": map_review_row,
                               "performance": map_performance_row,
                               "claims": map_claims_audit_row,
                               "freshness": map_freshness_row}[kind],
                              only_missing=only_missing)

        verify = None
        if not dry_run:
            verify = verify_cutover(session, site_slug)
        return {"status": "ok", "counts": counts, "verify": verify,
                "dry_run": dry_run, "only_missing": only_missing}
    finally:
        session.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description="Backfill Postgres from Google Sheets")
    ap.add_argument("--dry-run", action="store_true", help="count rows only; write nothing")
    ap.add_argument("--only-missing", action="store_true",
                    help="insert only rows not in the database yet; never overwrite existing titles, keywords, briefs or published links")
    ap.add_argument("--site", default="", help="site slug to attribute rows to")
    args = ap.parse_args()

    res = backfill(dry_run=args.dry_run, site_slug=args.site,
                   only_missing=args.only_missing)
    print(f"[backfill] dry_run={res['dry_run']} only_missing={res['only_missing']} "
          f"counts={res['counts']} verify={res['verify']}")


if __name__ == "__main__":
    main()
