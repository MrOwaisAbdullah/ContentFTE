"""Weekly after-publishing review from Search Console (see lib/post_publish.py).

    python scripts/post_publish_review.py                  # per site: pages to improve / retitle / merge
    python scripts/post_publish_review.py --monthly --site slug [--enquiries 12] [--whatsapp 30]

Posts to DISCORD_WEBHOOK_URL when set. Recommendations only; nothing is edited. Sites without Search Console access
produce nothing (never treated as zero traffic).
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import content_rules, post_publish  # noqa: E402


def _query(site_url, start, end, dimensions, limit):
    from lib.search_console import query_search_analytics
    return query_search_analytics(start_date=start, end_date=end, dimensions=dimensions, row_limit=limit,
                                  site_url=site_url, raise_on_error=True)


def _sites(slug: str = ""):
    """[(slug, property, [published articles])] read from the database."""
    from sqlalchemy import select
    from lib.db import Article, Site, get_session, init_db
    from lib.search_console import resolve_site_property
    init_db()
    s = get_session()
    out = []
    try:
        for site in s.execute(select(Site)).scalars():
            if slug and site.slug != slug:
                continue
            arts = []
            for a in s.execute(select(Article).where(Article.site_id == site.id,
                                                     Article.status == "published")).scalars():
                meta = a.meta or {}
                url = str(meta.get("published_url") or "")
                if url and a.published_at:
                    arts.append({"id": a.id, "title": a.title, "url": url, "published_at": a.published_at,
                                 "type": content_rules.topic_type(a.title, meta.get("topic_type"))})
            prop = resolve_site_property(site.base_url or "")
            prop = prop.get("property") if isinstance(prop, dict) else prop
            out.append((site.slug, str(prop or ""), arts))
    finally:
        s.close()
    return out


def review(sites=None, query=_query, today=None) -> list:
    today = today or date.today()
    end = today - timedelta(days=3)
    start = end - timedelta(days=28)
    lines: list = []
    for slug, prop, arts in (sites if sites is not None else _sites()):
        if not prop or not arts:
            continue
        try:
            totals = post_publish.page_totals(query(prop, start, end, ["page"], 1000))
            pairs = query(prop, start, end, ["page", "query"], 5000)
        except Exception as exc:  # noqa: BLE001 - no data is not zero traffic
            print(f"{slug}: Search Console unavailable ({type(exc).__name__})", file=sys.stderr)
            continue
        for a in arts:
            perf = totals.get(a["url"])
            published = a["published_at"]
            age = (today - (published.date() if isinstance(published, datetime) else published)).days
            got = post_publish.review_page(topic_type=a["type"], age_days=age,
                                           clicks=(perf or {}).get("clicks", 0),
                                           impressions=(perf or {}).get("impressions", 0),
                                           position=(perf or {}).get("position", 0.0))
            # a NEWS reminder alone is sent once, in its third week, not every week forever
            actions = [x for x in got["actions"]
                       if x != post_publish.CHECK_PRODUCT or age < post_publish.WAIT_DAYS[content_rules.NEWS] + 7]
            if actions:
                lines.append(f"- {slug}: '{a['title']}' -> {', '.join(actions)} ({a['url']})")
        for c in post_publish.competing(pairs)[:10]:
            lines.append(f"- {slug}: '{c['query']}' has competing pages -> merge and redirect: {', '.join(c['pages'][:3])}")
    return lines


def monthly(slug: str, enquiries=None, whatsapp=None, query=_query, sites=None) -> str:
    end = datetime.now(timezone.utc).date() - timedelta(days=3)
    found = sites if sites is not None else _sites(slug)
    prop = found[0][1] if found else ""

    def totals(stop):
        if not prop:
            return None
        try:
            rows = query(prop, stop - timedelta(days=28), stop, None, 1)
        except Exception:  # noqa: BLE001
            return None
        return rows[0] if rows else None

    return post_publish.monthly_report(site=slug, current=totals(end), previous=totals(end - timedelta(days=28)),
                                       enquiries=enquiries, whatsapp_taps=whatsapp)


def _post(text: str) -> None:
    hook = (os.environ.get("DISCORD_WEBHOOK_URL") or "").strip()
    if text and hook:
        try:
            import requests
            requests.post(hook, json={"content": text[:1900]}, timeout=15)
        except Exception:  # noqa: BLE001 - never leak the URL
            print("could not post to Discord", file=sys.stderr)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--monthly", action="store_true")
    ap.add_argument("--site", default="")
    ap.add_argument("--enquiries", type=int)
    ap.add_argument("--whatsapp", type=int)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if args.monthly:
        if not args.site:
            ap.error("--monthly needs --site")
        text = monthly(args.site, args.enquiries, args.whatsapp)
    else:
        found = review()
        text = "After-publishing review:\n" + "\n".join(found) if found else ""
    if text:
        print(text)
        if not args.dry_run:
            _post(text)
