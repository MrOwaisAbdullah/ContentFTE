"""Monthly AI share-of-voice run (SEO-18).

Usage:
    python scripts/share_of_voice_job.py [--dry-run] [--site SLUG] [--samples N] [--prompts N]

Prompts come from the site's real Search Console queries (question-form first, `prompts_from_queries`), falling back
to the scripted category prompts (site settings.seo.category, else the Brand DNA category/niche, else the site
name). Each prompt is asked SOV_SAMPLES (default 3) times on every engine whose key is set (lib/sov_fanout.py);
the runs are stored as `share_of_voice` rows for the month and summarized with a 95% interval.
No engine key configured -> the job skips deterministically.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select
from sqlalchemy.orm import Session

from lib.db import Site, explain_missing_site, get_session, init_db
from lib.share_of_voice import monthly_share_of_voice, prompts_from_queries, record_share_of_voice
from lib.sov_fanout import Engine, available_engines, fan_out

logger = logging.getLogger(__name__)


def _int_env(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name) or default))
    except ValueError:
        return default


def _gsc_queries(site: Site) -> List[str]:
    """The site's top Search Console queries over the last 28 days ([] when GSC is not configured)."""
    try:
        from lib import tenant
        from lib.search_console import query_search_analytics
        with tenant.use_site(site.slug) as ctx:
            end = date.today() - timedelta(days=2)
            rows = query_search_analytics(end - timedelta(days=28), end, dimensions=["query"], row_limit=50,
                                          site_url=ctx.search_console_property)
        return [str((r.get("keys") or [""])[0]) for r in rows if r.get("keys")]
    except Exception as exc:  # noqa: BLE001
        logger.info("share_of_voice: no Search Console queries for %s (%s)", site.slug, exc)
        return []


def _brand(site: Site) -> Dict[str, Any]:
    profile: Dict[str, Any] = {}
    try:
        from lib import tenant
        profile = tenant.brand_profile(tenant.for_site(site.slug)) or {}
    except Exception:  # noqa: BLE001
        profile = {}
    names = [n for n in (profile.get("brand_name"), profile.get("name"), site.name) if isinstance(n, str) and n.strip()]
    seo = (site.settings or {}).get("seo") if isinstance(site.settings, dict) else None
    category = ((seo or {}).get("category") if isinstance(seo, dict) else None) \
        or profile.get("category") or profile.get("niche") or site.name
    return {"names": list(dict.fromkeys(n.strip() for n in names)), "category": str(category or "")}


def run(dry_run: bool = False, site_slug: str = "", samples: Optional[int] = None, prompt_limit: Optional[int] = None,
        engines: Optional[Dict[str, Engine]] = None,
        queries_fn: Optional[Callable[[Site], List[str]]] = None,
        session: Optional[Session] = None) -> Dict[str, Any]:
    engines = engines if engines is not None else available_engines()
    if not engines:
        return {"status": "skipped",
                "message": "no answer-engine key set (PERPLEXITY_API_KEY / GEMINI_API_KEY) - nothing to sample"}
    samples = samples or _int_env("SOV_SAMPLES", 3)
    prompt_limit = prompt_limit or _int_env("SOV_PROMPTS", 5)
    own = session is None
    if own:
        init_db()
        session = get_session()
    try:
        if site_slug:
            site = session.execute(select(Site).where(Site.slug == site_slug)).scalar_one_or_none()
        else:
            site = session.execute(select(Site).order_by(Site.id.asc())).scalars().first()
        if site is None:
            return {"status": "error", "message": explain_missing_site(session, site_slug)}
        if not (site.base_url or "").strip():
            return {"status": "error", "message": f"site {site.slug} has no base_url - cannot tell its citations"}

        brand = _brand(site)
        queries = (queries_fn or _gsc_queries)(site)
        prompts = prompts_from_queries(queries, category=brand["category"], limit=prompt_limit)
        results, errors = fan_out(prompts, engines, [site.base_url], brand["names"], samples=samples)
        month = datetime.now(timezone.utc).strftime("%Y-%m")
        if results and not dry_run:
            record_share_of_voice(session, site.id, month, results)
        return {
            "status": "ok",
            "site": site.slug,
            "month": month,
            "engines": sorted(engines),
            "prompts": prompts,
            "prompt_source": "search_console" if queries else "category",
            "samples": samples,
            "recorded": 0 if dry_run else len(results),
            "summary": monthly_share_of_voice(month, results),
            "errors": errors[:20],
            "errors_count": len(errors),
        }
    finally:
        if own:
            session.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--site", default="")
    ap.add_argument("--samples", type=int, default=None)
    ap.add_argument("--prompts", type=int, default=None)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO)
    res = run(dry_run=args.dry_run, site_slug=args.site, samples=args.samples, prompt_limit=args.prompts)
    print(json.dumps(res, indent=2, default=str))
    sys.exit(0 if res.get("status") in ("ok", "skipped") else 1)


if __name__ == "__main__":
    main()
