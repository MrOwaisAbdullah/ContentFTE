"""§5.14 SEO data engine — provider abstraction.

SEO_DATA_PROVIDER env: `openseo` | `dataforseo` | `off` (default: off).

- `off`: manual keyword/SEO data entry, zero data cost (bootstrap mode).
- `openseo`: hosted $10/mo API (default when provider is on).
- `dataforseo`: direct API, Sandbox mock for build/test.

Cached 30 days per keyword in Postgres (lib.db.SeoCache).
No LLM calls — safe to use without touching the model router.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone

import requests
from sqlalchemy import select
from sqlalchemy.orm import Session

from lib.db import SeoCache

CACHE_DAYS = 30


def provider_name() -> str:
    return (os.environ.get("SEO_DATA_PROVIDER") or "off").strip().lower()


_SITE_KEY = re.compile(r"^s(\d+):(.*)$", re.S)


def cache_key(keyword: str, site_id: int | None = None) -> str:
    """The `seo_cache.keyword` value for a keyword on a site (TEN-07).

    The cache row also holds the SERP snapshot the monthly drift job compares against, so two tenants sharing
    a keyword shared ONE baseline - tenant B's refresh silently replaced tenant A's, and each saw the other's
    drift. The site goes into the key itself (no schema change: a new column would not reach an existing
    database without a migration). Rows written before this, and calls with no site, keep the bare keyword."""
    return f"s{int(site_id)}:{keyword}" if site_id else keyword


def split_cache_key(key: str) -> tuple[int | None, str]:
    """Inverse of `cache_key`: (site_id | None, keyword)."""
    m = _SITE_KEY.match(key or "")
    return (int(m.group(1)), m.group(2)) if m else (None, key or "")


BASELINE_PREFIX = "base:"


def baseline_key(ckey: str) -> str:
    """The cache row that holds a keyword's SERP BASELINE (SEO-17).

    The 30-day cache row is overwritten every time it expires, and the drift job compared "fresh" against whatever
    that row held - so after an expiry the baseline had silently moved forward and a real change in the results was
    never seen. The baseline now lives in its own row, written once (the first SERP seen for the keyword) and moved
    only deliberately, by `set_baseline`."""
    return BASELINE_PREFIX + ckey


def get_baseline(session: Session, provider: str, ckey: str) -> dict | None:
    row = session.execute(
        select(SeoCache).where(SeoCache.provider == provider, SeoCache.keyword == baseline_key(ckey))
    ).scalar_one_or_none()
    return dict(row.data or {}) if row is not None else None


def set_baseline(session: Session, provider: str, ckey: str, data: dict) -> None:
    """Write (or deliberately replace) the baseline snapshot for a keyword."""
    key = baseline_key(ckey)
    row = session.execute(
        select(SeoCache).where(SeoCache.provider == provider, SeoCache.keyword == key)
    ).scalar_one_or_none()
    snapshot = {k: data.get(k) for k in ("serp", "serp_gaps", "serp_features", "volume", "difficulty", "intent")
                if k in data}
    if row is None:
        session.add(SeoCache(provider=provider, keyword=key, data=snapshot))
    else:
        row.data = snapshot
        row.fetched_at = datetime.now(timezone.utc)
    session.commit()


def _cache_get(session: Session, provider: str, keyword: str) -> dict | None:
    row = session.execute(
        select(SeoCache).where(SeoCache.provider == provider, SeoCache.keyword == keyword)
    ).scalar_one_or_none()
    if row is None:
        return None
    age = datetime.now(timezone.utc) - row.fetched_at.replace(tzinfo=timezone.utc)
    if age > timedelta(days=CACHE_DAYS):
        return None
    return dict(row.data or {})


def _cache_set(session: Session, provider: str, keyword: str, data: dict) -> None:
    row = session.execute(
        select(SeoCache).where(SeoCache.provider == provider, SeoCache.keyword == keyword)
    ).scalar_one_or_none()
    if row is None:
        row = SeoCache(provider=provider, keyword=keyword, data=data)
        session.add(row)
    else:
        row.data = data
        row.fetched_at = datetime.now(timezone.utc)
    session.commit()


def manual_keyword_data(
    keyword: str,
    volume: int = 0,
    difficulty: float = 0.0,
    intent: str = "informational",
    serp_notes: str = "",
) -> dict:
    """`off` mode — operator-entered fields per brief. Zero data cost."""
    return {
        "provider": "off",
        "keyword": keyword,
        "volume": volume,
        "difficulty": difficulty,
        "intent": intent,
        "serp": [],
        "serp_gaps": [],
        "manual_notes": serp_notes,
    }


def normalize_difficulty(value, *, scale: int = 100) -> float:
    """A difficulty on the 0-100 scale the ledger's priority score expects (SEO-15).

    Providers disagree: OpenSEO already answers 0-100, DataForSEO's `competition` is 0-1. Mixing them made a
    DataForSEO keyword look ~100x easier than the same keyword from OpenSEO and skewed `priority_score`.
    `scale=1` means "the provider speaks 0-1"; the result is clamped to 0-100 either way."""
    try:
        v = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    if scale == 1:
        v *= 100.0
    return round(max(0.0, min(100.0, v)), 2)


def _openseo_fetch(keyword: str) -> dict:
    base = (os.environ.get("OPENSEO_API_BASE") or "https://api.openseo.so/v1").rstrip("/")
    key = os.environ.get("OPENSEO_API_KEY", "")
    resp = requests.post(
        f"{base}/keyword_research",
        headers={"Authorization": f"Bearer {key}"} if key else {},
        json={"keyword": keyword},
        timeout=20,
    )
    resp.raise_for_status()
    payload = resp.json()
    return {
        "provider": "openseo",
        "keyword": keyword,
        "volume": int(payload.get("volume", 0) or 0),
        "difficulty": normalize_difficulty(payload.get("difficulty")),
        "intent": str(payload.get("intent", "informational")),
        "serp": payload.get("serp", [])[:10],
        "serp_gaps": payload.get("serp_gaps", [])[:3],
        "raw": payload,
    }


_DFS_BASE = "https://api.dataforseo.com"
_INTENT_LABELS = ("informational", "navigational", "commercial", "transactional")


def _dfs_auth() -> tuple:
    return (os.environ.get("DATAFORSEO_LOGIN", ""), os.environ.get("DATAFORSEO_PASSWORD", ""))


def _dfs_market() -> tuple[int, str]:
    """(location_code, language_code): the current site's settings.seo.{location_code, language_code}, else
    DATAFORSEO_LOCATION_CODE / DATAFORSEO_LANGUAGE_CODE, else the United States / English."""
    seo: dict = {}
    try:
        from lib.tenant import current
        group = (current().settings or {}).get("seo")
        seo = group if isinstance(group, dict) else {}
    except Exception:  # noqa: BLE001
        seo = {}
    try:
        loc = int(seo.get("location_code") or os.environ.get("DATAFORSEO_LOCATION_CODE") or 2840)
    except (TypeError, ValueError):
        loc = 2840
    lang = str(seo.get("language_code") or os.environ.get("DATAFORSEO_LANGUAGE_CODE") or "en").strip() or "en"
    return loc, lang


def _dfs_result(payload: dict) -> list:
    """The first task's `result` list, or raise when DataForSEO reports a task error (status_code != 20000)."""
    task = (payload.get("tasks") or [{}])[0] or {}
    code = task.get("status_code")
    if code is not None and int(code) != 20000:
        raise RuntimeError(f"DataForSEO task error {code}: {task.get('status_message', '')}")
    return task.get("result") or []


def _switch_on(name: str) -> bool:
    return (os.environ.get(name) or "1").strip().lower() not in ("0", "off", "false", "no")


def parse_dataforseo_serp(result: list, limit: int = 10) -> dict:
    """Organic top-N, the SERP feature types present, and People-Also-Ask questions out of a
    /v3/serp/google/organic/live/advanced `result` list (pure, for tests)."""
    first = (result or [{}])[0] or {}
    items = first.get("items") or []
    organic, features, paa = [], [], []
    for it in items:
        if not isinstance(it, dict):
            continue
        kind = str(it.get("type") or "")
        if kind == "organic":
            if len(organic) < limit and it.get("url"):
                organic.append({"url": it.get("url"), "title": it.get("title") or "",
                                "domain": it.get("domain") or "", "rank": it.get("rank_group")})
        elif kind:
            if kind not in features:
                features.append(kind)
            if kind == "people_also_ask":
                for q in it.get("items") or []:
                    if isinstance(q, dict) and q.get("title"):
                        paa.append(str(q["title"]))
    return {"serp": organic, "serp_features": features, "paa": paa[:8]}


def parse_dataforseo_intent(result: list, keyword: str) -> tuple[str, float]:
    """(label, probability) for `keyword` out of a /v3/dataforseo_labs/google/search_intent/live `result`."""
    for block in result or []:
        for item in (block or {}).get("items") or []:
            if str(item.get("keyword") or "").strip().lower() != keyword.strip().lower():
                continue
            intent = item.get("keyword_intent") or {}
            label = str(intent.get("label") or "").strip().lower()
            if label in _INTENT_LABELS:
                try:
                    return label, float(intent.get("probability") or 0.0)
                except (TypeError, ValueError):
                    return label, 0.0
    return "", 0.0


def parse_dataforseo_difficulty(result: list, keyword: str) -> float | None:
    """How hard the organic top ten is, 0-100, out of a /v3/dataforseo_labs/google/bulk_keyword_difficulty/live `result`."""
    for block in result or []:
        for item in (block or {}).get("items") or []:
            if (str((item or {}).get("keyword") or "").strip().lower() == keyword.strip().lower()
                    and item.get("keyword_difficulty") is not None):
                return normalize_difficulty(item["keyword_difficulty"])
    return None


_COUNTRY = {2840: "US", 2826: "UK", 2586: "PK", 2356: "IN", 2036: "AU", 2124: "CA", 2784: "AE", 2682: "SA", 2276: "DE",
            2250: "FR", 2372: "IE", 2702: "SG", 2554: "NZ", 2710: "ZA",
            2566: "NG", 2404: "KE"}


def market_label() -> str:
    """The country the provider is asked about, in words an owner recognises."""
    code = _dfs_market()[0]
    return _COUNTRY.get(code, f"location {code}")


def _dataforseo_fetch(keyword: str) -> dict:
    """Volume (Google Ads data) + organic difficulty (Labs), and - SEO-15 - the live organic SERP with its feature types and
    People-Also-Ask questions, and a classifier intent from DataForSEO Labs instead of a hard-coded
    "informational". DATAFORSEO_DIFFICULTY=0 / DATAFORSEO_SERP=0 / DATAFORSEO_INTENT=0 skip those paid calls; a failure
    of one is recorded in `errors` and never loses the volume data. `unknown` names the figures it had no data for.

    `competition_index` is how many ADVERTISERS bid on the keyword. It used to be saved as the difficulty of ranking,
    which it is not; it is kept apart as `ads_competition`."""
    if (os.environ.get("DATAFORSEO_SANDBOX") or "").lower() in {"1", "true", "yes"}:
        return {
            "provider": "dataforseo",
            "keyword": keyword,
            "volume": 1000,
            "difficulty": 25.0,
            "intent": "informational",
            "serp": [],
            "serp_gaps": ["sandbox: gap analysis unavailable"],
            "sandbox": True,
        }
    loc, lang = _dfs_market()
    resp = requests.post(
        f"{_DFS_BASE}/v3/keywords_data/google_ads/search_volume/live",
        auth=_dfs_auth(),
        json=[{"keywords": [keyword], "location_code": loc, "language_code": lang}],
        timeout=30,
    )
    resp.raise_for_status()
    tasks = _dfs_result(resp.json())
    first = tasks[0] if tasks else {}
    out = {
        "provider": "dataforseo",
        "keyword": keyword,
        "volume": int(first.get("search_volume", 0) or 0),
        "difficulty": 0.0,
        "ads_competition": first.get("competition_index"),
        "unknown": [] if first.get("search_volume") is not None else ["volume"],
        "intent": "informational",
        "intent_source": "default",
        "serp": [],
        "serp_features": [],
        "serp_gaps": [],
        "raw_tasks": len(tasks),
        "market": {"location_code": loc, "language_code": lang},
    }
    errors: list[str] = []
    difficulty = None
    if _switch_on("DATAFORSEO_DIFFICULTY"):
        try:
            r = requests.post(f"{_DFS_BASE}/v3/dataforseo_labs/google/bulk_keyword_difficulty/live", auth=_dfs_auth(),
                              json=[{"keywords": [keyword], "location_code": loc, "language_code": lang}], timeout=30)
            r.raise_for_status()
            difficulty = parse_dataforseo_difficulty(_dfs_result(r.json()), keyword)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"difficulty: {exc}")
    if difficulty is None:
        out["unknown"].append("difficulty")
    else:
        out["difficulty"] = difficulty
    if _switch_on("DATAFORSEO_SERP"):
        try:
            r = requests.post(f"{_DFS_BASE}/v3/serp/google/organic/live/advanced", auth=_dfs_auth(),
                              json=[{"keyword": keyword, "location_code": loc, "language_code": lang, "depth": 10}],
                              timeout=60)
            r.raise_for_status()
            parsed = parse_dataforseo_serp(_dfs_result(r.json()))
            out.update(serp=parsed["serp"], serp_features=parsed["serp_features"])
            if parsed["paa"]:
                out["paa"] = parsed["paa"]
        except Exception as exc:  # noqa: BLE001
            errors.append(f"serp: {exc}")
    if _switch_on("DATAFORSEO_INTENT"):
        try:
            r = requests.post(f"{_DFS_BASE}/v3/dataforseo_labs/google/search_intent/live", auth=_dfs_auth(),
                              json=[{"keywords": [keyword], "language_code": lang}], timeout=30)
            r.raise_for_status()
            label, prob = parse_dataforseo_intent(_dfs_result(r.json()), keyword)
            if label:
                out.update(intent=label, intent_probability=round(prob, 4), intent_source="dataforseo_labs")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"intent: {exc}")
    if errors:
        out["errors"] = errors
    return out


def get_keyword_data(session: Session, keyword: str, manual: dict | None = None,
                     force_refresh: bool = False, site_id: int | None = None) -> dict:
    """Main entry. `manual` supplies the off-mode fields when provider=off.

    `force_refresh=True` (§5.16 SERP drift job) bypasses the read cache but
    still writes the fresh payload back — the new data becomes the baseline
    the next drift comparison runs against."""
    provider = provider_name()
    keyword = keyword.strip()
    if provider == "off":
        m = manual or {}
        return manual_keyword_data(
            keyword,
            volume=int(m.get("volume", 0) or 0),
            difficulty=float(m.get("difficulty", 0) or 0),
            intent=str(m.get("intent", "informational")),
            serp_notes=str(m.get("serp_notes", "")),
        )
    ckey = cache_key(keyword, site_id)
    cached = None if force_refresh else _cache_get(session, provider, ckey)
    if cached is not None:
        return {**cached, "cache_hit": True}
    if provider == "openseo":
        data = _openseo_fetch(keyword)
    elif provider == "dataforseo":
        data = _dataforseo_fetch(keyword)
    else:
        raise ValueError(f"unknown SEO_DATA_PROVIDER: {provider}")
    data["cache_hit"] = False
    _cache_set(session, provider, ckey, data)
    if data.get("serp") and get_baseline(session, provider, ckey) is None:
        set_baseline(session, provider, ckey, data)        # first SERP we ever saw for this keyword = the baseline
    return data
