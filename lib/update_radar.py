"""Weekly update radar (seo-pack update-radar): watch Google's own pages and feeds, report what changed.

Each source is fetched, reduced to a fingerprint of its text (feeds: the newest item titles), and compared with the
fingerprint stored last time. A changed source goes in the digest with its URL and the date seen. The first run only
records a baseline. Nothing here edits the skill: the operator reads the digest, then follows
`docs/seo-pack-monthly-review.md` to approve and record a change. Fingerprints are kept in `seo_cache`
(provider "update_radar"). Fetching goes through `lib.safe_fetch`.
"""
from __future__ import annotations

import hashlib
import logging
import re
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

log = logging.getLogger("contentfte.radar")
PROVIDER = "update_radar"

# (label, url, kind). Official first. Pages the pack's facts rely on, plus the update feeds.
WATCH: List[tuple] = [
    ("Search Central blog", "https://developers.google.com/search/blog/rss.xml", "feed"),
    ("Search Status Dashboard", "https://status.search.google.com/summary", "page"),
    ("Spam policies", "https://developers.google.com/search/docs/essentials/spam-policies", "page"),
    ("AI features and your website", "https://developers.google.com/search/docs/appearance/ai-features", "page"),
    ("Title links", "https://developers.google.com/search/docs/appearance/title-link", "page"),
    ("FAQ structured data", "https://developers.google.com/search/docs/appearance/structured-data/faqpage", "page"),
    ("Core Web Vitals", "https://developers.google.com/search/docs/appearance/core-web-vitals", "page"),
    ("Creating helpful content", "https://developers.google.com/search/docs/fundamentals/creating-helpful-content",
     "page"),
    ("Search Engine Roundtable", "https://www.seroundtable.com/index.xml", "feed"),
    ("schema.org releases", "https://schema.org/docs/releases.html", "page"),
]


def _text(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", html or "")
    html = re.sub(r"(?s)<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", html).strip()


def _feed_titles(xml: str, n: int = 8) -> List[str]:
    titles = re.findall(r"(?is)<(?:item|entry)\b.*?<title[^>]*>(.*?)</title>", xml or "")
    return [re.sub(r"(?s)<!\[CDATA\[|\]\]>|<[^>]+>", "", t).strip() for t in titles[:n]]


def fingerprint(kind: str, body: str) -> Dict:
    if kind == "feed":
        titles = _feed_titles(body)
        basis = "\n".join(titles)
        return {"hash": hashlib.sha256(basis.encode()).hexdigest()[:24], "items": titles}
    text = _text(body)
    return {"hash": hashlib.sha256(text.encode()).hexdigest()[:24], "chars": len(text)}


def _default_fetch(url: str) -> str:
    from lib import safe_fetch
    resp = safe_fetch.safe_get(url, timeout=20, max_bytes=3_000_000,
                               headers={"User-Agent": "ContentFTE-update-radar/1.0"})
    resp.raise_for_status()
    return resp.text


def compare(previous: Optional[Dict], current: Dict, kind: str) -> Optional[Dict]:
    """None when unchanged or first seen; else a short description of the change."""
    if not previous or previous.get("hash") == current.get("hash"):
        return None
    if kind == "feed":
        old = set(previous.get("items") or [])
        return {"new_items": [t for t in current.get("items") or [] if t not in old][:8]}
    return {"chars_before": previous.get("chars"), "chars_after": current.get("chars")}


def scan(*, fetch: Optional[Callable[[str], str]] = None, watch: Optional[List[tuple]] = None,
         store: bool = True) -> Dict:
    """Fetch every source; return {"checked_at", "changed": [...], "baseline": [...], "errors": [...]}."""
    from sqlalchemy import select
    from lib.db import SeoCache, get_session, init_db
    fetch = fetch or _default_fetch
    out: Dict = {"checked_at": datetime.now(timezone.utc).isoformat(), "changed": [], "baseline": [], "errors": []}
    init_db()
    s = get_session()
    try:
        for label, url, kind in (watch if watch is not None else WATCH):
            key = hashlib.sha256(url.encode()).hexdigest()[:40]
            try:
                current = fingerprint(kind, fetch(url))
            except Exception as exc:  # noqa: BLE001 - one dead source must not stop the scan
                out["errors"].append({"source": label, "url": url, "error": type(exc).__name__})
                continue
            row = s.execute(select(SeoCache).where(SeoCache.provider == PROVIDER,
                                                   SeoCache.keyword == key)).scalar_one_or_none()
            previous = dict(row.data or {}) if row is not None else None
            diff = compare(previous, current, kind)
            if previous is None:
                out["baseline"].append(label)
            elif diff is not None:
                out["changed"].append({"source": label, "url": url, "seen": out["checked_at"], **diff})
            if store:
                if row is None:
                    s.add(SeoCache(provider=PROVIDER, keyword=key, data={**current, "url": url, "label": label}))
                elif diff is not None:
                    row.data = {**current, "url": url, "label": label}
                    row.fetched_at = datetime.now(timezone.utc)
        if store:
            s.commit()
    finally:
        s.close()
    return out


def digest_text(result: Dict) -> str:
    """Plain-text digest for a notification; empty when nothing changed."""
    lines = []
    for c in result.get("changed") or []:
        extra = ("; new: " + " | ".join(c["new_items"])) if c.get("new_items") else ""
        lines.append(f"- {c['source']} changed ({c['url']}){extra}")
    if not lines:
        return ""
    return ("SEO update radar: " + str(len(lines)) + " source(s) changed. Review them, then follow "
            "docs/seo-pack-monthly-review.md before editing the skill.\n" + "\n".join(lines))
