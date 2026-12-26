"""A saved copy of what Search Console says about a site, for whoever picks topics.

Topic research starts with searches where the site already appears. Reading them needs the Google login, which only the
engine has, so the engine reads and keeps one copy per site here, and everybody else uses the copy.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import delete, select

from lib.db import SeoCache, Site, get_session, init_db

PROVIDER = "search_snapshot"
DAYS = 90
FRESH, RETRY = timedelta(hours=24), timedelta(minutes=30)
MAX_ROWS = 1000
MIN_IMPRESSIONS = 10
# A search this long is written like a question to an assistant; answering it on the ranking page is cheap.
LONG_QUERY_WORDS = 8


def build(rows: List[Dict[str, Any]], totals: Optional[Dict[str, Any]], start: date, end: date) -> Dict[str, Any]:
    """`rows`: Search Console rows with keys [query, page]. Pure."""
    clean = []
    for r in rows:
        keys = r.get("keys") or []
        if len(keys) < 2:
            continue
        clean.append({"query": str(keys[0]), "page": str(keys[1]), "clicks": int(r.get("clicks") or 0),
                      "impressions": int(r.get("impressions") or 0), "position": round(float(r.get("position") or 0), 1)})
    clean.sort(key=lambda r: -r["impressions"])
    seen = [r for r in clean if r["impressions"] >= MIN_IMPRESSIONS]
    pages: Dict[str, Dict[str, Any]] = {}
    for r in clean:
        p = pages.setdefault(r["page"], {"page": r["page"], "clicks": 0, "impressions": 0, "queries": 0})
        p["clicks"] += r["clicks"]
        p["impressions"] += r["impressions"]
        p["queries"] += 1
    queries: Dict[str, Dict[str, int]] = {}
    for r in clean:
        q = queries.setdefault(r["query"].lower(), {"impressions": 0, "clicks": 0})
        q["impressions"] += r["impressions"]
        q["clicks"] += r["clicks"]
    return {
        "from": start.isoformat(), "to": end.isoformat(),
        "totals": {k: round(float(v), 3) for k, v in (totals or {}).items()} or None,
        # Below the top two, down to the end of page two: a better page can move these.
        "within_reach": [r for r in seen if 3 <= r["position"] <= 20][:40],
        # Long, question-shaped searches that almost nobody clicks: the demand is there and the answer is not.
        "long_questions": [r for r in seen if len(r["query"].split()) >= LONG_QUERY_WORDS
                           and r["clicks"] / r["impressions"] < 0.02][:20],
        # Seen by many and far away: the site has no real answer yet.
        "far_away": [r for r in seen if r["position"] > 20][:30],
        # Shown often, hardly clicked: title or answer is weak.
        "seen_not_clicked": sorted((p for p in pages.values() if p["impressions"] >= 200 and p["clicks"] / p["impressions"] < 0.01),
                                   key=lambda p: -p["impressions"])[:15],
        "best_pages": sorted(pages.values(), key=lambda p: -p["clicks"])[:15],
        "queries": {q: v["impressions"] for q, v in sorted(queries.items(), key=lambda kv: -kv[1]["impressions"])[:500]},
    }


def _site(s, slug: str) -> Optional[Site]:
    return s.execute(select(Site).where(Site.slug == slug)).scalar_one_or_none()


def refresh(site_slug: str) -> Dict[str, Any]:
    """Ask Search Console and keep the answer. A failure is kept too, so the reader learns why there is nothing."""
    from lib import search_console, tenant
    init_db()
    s = get_session()
    try:
        site = _site(s, site_slug)
        if site is None:
            return {"error": f"site '{site_slug}' not found"}
        settings, base = dict(site.settings or {}), site.base_url or ""
    finally:
        s.close()
    end = date.today() - timedelta(days=3)
    start, tried = end - timedelta(days=DAYS), datetime.now(timezone.utc).isoformat()
    data: Dict[str, Any] = {}
    error = ""
    with tenant.use_site(site_slug) as ctx:
        prop = ctx.search_console_site_url or search_console.resolve_site_property(base, settings)
        if not has_login():
            error = "Search Console is not connected: no Google login is saved"
        elif not prop:
            error = "the site has no address or Search Console property"
        else:
            try:
                rows = search_console.query_search_analytics(start, end, ["query", "page"], MAX_ROWS, site_url=prop, raise_on_error=True)
                data = build(rows, search_console.get_site_totals(DAYS, prop), start, end)
            except Exception as exc:  # noqa: BLE001
                status = getattr(getattr(exc, "response", None), "status_code", None)
                error = ("Google refused: share the Search Console property with the engine's Google address" if status == 403
                         else f"Search Console did not answer ({type(exc).__name__})")
    s = get_session()
    try:
        if error and (kept := _row(s, site_slug)) is not None and kept.data.get("from"):
            kept.data = {**kept.data, "tried_at": tried, "error": error}          # an old copy is worth more than an error
            data = kept.data
        else:
            data = {**data, "tried_at": tried, **({"error": error} if error else {})}
            s.execute(delete(SeoCache).where(SeoCache.provider == PROVIDER, SeoCache.keyword == site_slug))
            s.add(SeoCache(provider=PROVIDER, keyword=site_slug, data=data))
        s.commit()
    finally:
        s.close()
    return data


def _row(s, site_slug: str) -> Optional[SeoCache]:
    return s.execute(select(SeoCache).where(SeoCache.provider == PROVIDER, SeoCache.keyword == site_slug)
                     .order_by(SeoCache.id.desc())).scalars().first()


def read(site_slug: str) -> Optional[Dict[str, Any]]:
    """The saved copy with `fetched_at` and `fresh`, or None when there never was one."""
    init_db()
    s = get_session()
    try:
        row = _row(s, site_slug)
        if row is None:
            return None
        data = dict(row.data or {})
        tried = datetime.fromisoformat(data["tried_at"]) if data.get("tried_at") else row.fetched_at
        return {**data, "fetched_at": row.fetched_at.isoformat(),
                "fresh": datetime.now(timezone.utc) - tried < (RETRY if data.get("error") else FRESH)}
    finally:
        s.close()


def has_login() -> bool:
    from lib import search_console
    return bool(search_console.credentials_json())
