"""Weekly SEO update radar + Core Web Vitals check (seo-pack update-radar, technical-foundations).

    python scripts/update_radar.py              # scan the watch list, measure each site's home page, print, post
    python scripts/update_radar.py --dry-run    # print only, store nothing, post nothing
    python scripts/update_radar.py --no-vitals  # skip the PageSpeed measurements

Prints a digest of Google pages / feeds that changed since the last run (the first run only records a baseline) and any
Core Web Vitals that are not "good". Posts it to DISCORD_WEBHOOK_URL when set (the URL is never printed).
Silent when there is nothing to report. Nothing edits the skill: follow docs/seo-pack-monthly-review.md to approve a change.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import pagespeed, update_radar  # noqa: E402


def vitals_for_sites(fetch=None) -> list:
    from sqlalchemy import select
    from lib.db import Site, get_session, init_db
    init_db()
    s = get_session()
    try:
        urls = [r.base_url for r in s.execute(select(Site)).scalars() if (r.base_url or "").startswith("http")]
    finally:
        s.close()
    out = []
    for url in urls:
        res = pagespeed.measure(url, fetch=fetch)
        if res.get("ok"):
            out.extend(pagespeed.warnings_for(res))
    return out


def run(dry_run: bool = False, vitals: bool = True, fetch_page=None, fetch_psi=None, post=None) -> dict:
    scan = update_radar.scan(fetch=fetch_page, store=not dry_run)
    text = update_radar.digest_text(scan)
    cwv = vitals_for_sites(fetch_psi) if vitals else []
    if cwv:
        text = (text + "\n" if text else "") + "Core Web Vitals not good:\n" + "\n".join(f"- {w}" for w in cwv)
    posted = False
    hook = (os.environ.get("DISCORD_WEBHOOK_URL") or "").strip()
    if text and hook and not dry_run:
        if post is None:
            import requests

            def post(url, body):  # noqa: ANN001
                return requests.post(url, json={"content": body[:1900]}, timeout=15)
        try:
            posted = bool(getattr(post(hook, text), "ok", True))
        except Exception:  # noqa: BLE001 - never leak the URL via an exception message
            posted = False
    return {"scan": scan, "vitals": cwv, "text": text, "posted": posted}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-vitals", action="store_true")
    args = ap.parse_args()
    result = run(dry_run=args.dry_run, vitals=not args.no_vitals)
    if result["text"]:
        print(result["text"])
    if result["scan"]["errors"]:
        print(f"({len(result['scan']['errors'])} source(s) could not be fetched)", file=sys.stderr)
