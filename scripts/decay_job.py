"""Monthly GSC decay job — §5.10-1 (refresh briefs) + §5.16 (ranking write-back).

Usage:
    python scripts/decay_job.py [--dry-run] [--site SLUG]

For every published/ranking article, pull Google Search Console clicks for the
current and prior DECAY_WINDOW_DAYS window; pages with >30% click decay get an
auto-generated refresh brief (major = republish+301 / minor = in-place). The
keyword's ledger status moves to `lost` (rank tracking feedback loop) and an
audit row records the brief so the operator only reviews and runs it.

Pure decision logic lives in `lib/decay.py`; this file is the thin I/O shell
(GSC + DB), with injectable `clicks_fn`/`session` so it is testable offline.
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import date, timedelta
from typing import Any, Callable, Dict, Optional
from urllib.parse import urlsplit, urlunsplit

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select
from sqlalchemy.orm import Session

from lib.db import (Article, AuditLog, KeywordLedger, Site, explain_missing_site,
                    get_session, init_db)
from lib.decay import plan_refresh_briefs, window_days

logger = logging.getLogger(__name__)

# GSC data lags ~2-3 days; end the window there, not today.
_GSC_LAG_DAYS = 3

# A page needs a meaningful prior baseline before a drop counts as "decay":
# 3 -> 2 clicks is a 33% "decay" but pure noise. Pages below the floor are
# reported as skipped, not refreshed.
MIN_PRIOR_CLICKS = int(os.environ.get("DECAY_MIN_PRIOR_CLICKS") or "10")


def _page_variants(page_url: str) -> list[str]:
    """URL variants Search Console may have recorded the same page under
    (trailing slash, www/non-www). GSC page filters are exact, so a page
    published as `.../slug/` can have its clicks split across the no-slash
    form (SEO-16)."""
    variants: list[str] = []
    seen: set[str] = set()
    parts = urlsplit(page_url)
    hosts = [parts.netloc]
    if parts.netloc.startswith("www."):
        hosts.append(parts.netloc[4:])
    else:
        hosts.append("www." + parts.netloc)
    paths = [parts.path]
    if parts.path.endswith("/"):
        paths.append(parts.path.rstrip("/"))
    else:
        paths.append(parts.path + "/")
    for host in hosts:
        for path in paths:
            candidate = urlunsplit((parts.scheme, host, path, parts.query, parts.fragment))
            if candidate not in seen:
                seen.add(candidate)
                variants.append(candidate)
    return variants


def _clicks_between(page_url: str, start: date, end: date,
                    site_url: Optional[str] = None) -> int:
    """Live GSC click total for one page in [start, end], summed across the
    URL variants GSC may have recorded it under. Imports the client lazily so
    importing this module (and its tests) needs no GSC creds.

    A *failed* query raises (it must never be read as "0 clicks", which would
    score the page as 100% decayed and flip its keyword to `lost`); a
    successful query with no rows is a genuine 0. `site_url` is the site's own
    Search Console property (multi-site) -- the process-wide SITE_URL default
    would score every site against the first site's property."""
    from lib.search_console import SITE_URL, query_search_analytics

    total = 0
    saw_success = False
    last_error: Exception | None = None
    for variant in _page_variants(page_url):
        try:
            rows = query_search_analytics(
                start_date=start,
                end_date=end,
                row_limit=1,
                dimension_filter_groups=[{
                    "filters": [{"dimension": "page", "operator": "equals",
                                 "expression": variant}]
                }],
                site_url=site_url or SITE_URL,
                raise_on_error=True,
            )
            total += int(rows[0].get("clicks", 0)) if rows else 0
            saw_success = True
        except Exception as exc:  # noqa: BLE001 - per-variant failure is not fatal if another variant answered
            last_error = exc
    if not saw_success and last_error is not None:
        raise last_error
    return total


# DECAY_USE_YOY=1 compares each window with the same one a year earlier and skips drops that repeat (seasonality,
# SEO-16). Off by default: it doubles the Search Console queries per page.
USE_YOY = (os.environ.get("DECAY_USE_YOY") or "").strip().lower() in ("1", "true", "yes", "on")


def _windows():
    """(cur_start, cur_end, prior_start, prior_end) — two adjacent equal windows."""
    cur_end = date.today() - timedelta(days=_GSC_LAG_DAYS)
    cur_start = cur_end - timedelta(days=window_days())
    prior_end = cur_start
    prior_start = prior_end - timedelta(days=window_days())
    return cur_start, cur_end, prior_start, prior_end


def _published_url(article: Article, base: str) -> str:
    """The URL the article is actually live at. Prefer what the publisher
    recorded; only fall back to the Sanity-style `{base}/blog/{slug}` guess."""
    meta = article.meta or {}
    for key in ("wp_url", "url", "published_url"):
        v = str(meta.get(key) or "").strip()
        if v:
            return v
    return f"{base}/blog/{article.slug}" if (base and article.slug) else ""


def collect_pages(session: Session, site: Site,
                  clicks_fn: Callable[[str, date, date], int] = _clicks_between,
                  skipped: Optional[list] = None):
    """Per-article decay metrics for a site's published/ranking posts.

    Pages whose Search Console query fails, or whose prior window is below
    MIN_PRIOR_CLICKS, are left out of the result and (when `skipped` is given)
    recorded there with a reason."""
    base = (site.base_url or "").rstrip("/")
    cs, ce, ps, pe = _windows()
    pages = []
    rows = session.execute(
        select(Article).where(
            Article.site_id == site.id,
            Article.status.in_(["published", "ranking"]),
        )
    ).scalars()
    for a in rows:
        url = _published_url(a, base)
        if not url:
            continue
        keyword = ""
        if a.keyword_id:
            kr = session.get(KeywordLedger, a.keyword_id)
            keyword = kr.keyword if kr else ""
        try:
            # Order matters (tests and GSC call budgeting): current window first.
            current_clicks = clicks_fn(url, cs, ce)
            prior_clicks = clicks_fn(url, ps, pe)
        except Exception as exc:  # GSC unavailable for this page -> not "0 clicks"
            logger.warning("decay: Search Console query failed for %s: %s", url, exc)
            if skipped is not None:
                skipped.append({"url": url, "reason": f"search console error: {exc}"})
            continue
        if prior_clicks < MIN_PRIOR_CLICKS:
            if skipped is not None:
                skipped.append({
                    "url": url,
                    "reason": f"prior window has {prior_clicks} clicks "
                              f"(< {MIN_PRIOR_CLICKS}); too little data to call decay",
                })
            continue
        seasonal = False
        if USE_YOY:
            try:
                year = timedelta(days=365)
                ly_cur = clicks_fn(url, cs - year, ce - year)
                ly_prior = clicks_fn(url, ps - year, pe - year)
                from lib.decay import is_seasonal
                seasonal = is_seasonal(current_clicks, prior_clicks, ly_cur, ly_prior)
            except Exception as exc:  # noqa: BLE001 - no history is "unknown", not "seasonal"
                logger.info("decay: no year-over-year data for %s: %s", url, exc)
        if seasonal:
            if skipped is not None:
                skipped.append({"url": url, "reason": "seasonal: the same drop happened in the same period last year"})
            continue
        pages.append({
            "url": url,
            "title": a.title,
            "keyword": keyword,
            "current_clicks": current_clicks,
            "prior_clicks": prior_clicks,
            "article_id": a.id,
            "keyword_id": a.keyword_id,
        })
    return pages


def run(dry_run: bool = False, site_slug: str = "",
        clicks_fn: Optional[Callable[[str, date, date], int]] = None,
        session: Optional[Session] = None) -> Dict[str, Any]:
    """Run the decay scan. Injectable for tests (clicks_fn + session)."""
    own_session = session is None
    if own_session:
        init_db()
        session = get_session()
    try:
        if site_slug:
            site = session.execute(
                select(Site).where(Site.slug == site_slug)
            ).scalar_one_or_none()
        else:
            site = session.execute(
                select(Site).order_by(Site.id.asc())
            ).scalars().first()
        if site is None:
            return {"status": "error", "message": explain_missing_site(session, site_slug)}

        if clicks_fn is None:
            from lib.search_console import resolve_site_property
            prop = resolve_site_property(site.base_url or "", site.settings or {})
            if not prop:
                return {"status": "error",
                        "message": f"site '{site.slug}' has no Search Console property "
                                   "(set base_url or settings.search_console_site_url)"}

            def clicks_fn(url: str, start: date, end: date, _prop: str = prop) -> int:
                return _clicks_between(url, start, end, site_url=_prop)

        skipped: list = []
        pages = collect_pages(session, site, clicks_fn, skipped)
        briefs = plan_refresh_briefs(pages)
        by_url = {p["url"]: p for p in pages}

        for brief in briefs:
            meta = by_url.get(brief["page_url"], {})
            if dry_run:
                continue
            # §5.16 ranking feedback: decayed keyword → lost (refresh frees it).
            kw_id = meta.get("keyword_id")
            if kw_id:
                row = session.get(KeywordLedger, kw_id)
                if row is not None:
                    row.status = "lost"
            session.add(AuditLog(
                site_id=site.id,
                article_id=meta.get("article_id"),
                action="refresh_brief",
                payload=brief,
            ))
        if briefs and not dry_run:
            session.commit()

        return {
            "status": "ok",
            "site": site.slug,
            "pages_scanned": len(pages),
            "refresh_count": len(briefs),
            "refresh_briefs": briefs,
            "skipped": skipped,
            "dry_run": dry_run,
        }
    finally:
        if own_session:
            session.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description="Monthly GSC decay -> refresh briefs job")
    ap.add_argument("--dry-run", action="store_true", help="scan and report only; write nothing")
    ap.add_argument("--site", default="", help="site slug (default: first site)")
    args = ap.parse_args()

    res = run(dry_run=args.dry_run, site_slug=args.site)
    if res.get("status") != "ok":
        print(f"ERROR: {res.get('message')}")
        raise SystemExit(1)
    print(f"[decay_job] site={res['site']} scanned={res['pages_scanned']} "
          f"refresh_briefs={res['refresh_count']} skipped={len(res.get('skipped', []))} "
          f"dry_run={res['dry_run']}")
    for sk in res.get("skipped", []):
        print(f"  ~ skipped {sk['url']}: {sk['reason']}")
    for b in res["refresh_briefs"]:
        print(f"  - {b['mode']:5} {b['page_url']} (decay={b['decay_pct']}) "
              f"-> {b['actions'][0]}")


if __name__ == "__main__":
    main()
