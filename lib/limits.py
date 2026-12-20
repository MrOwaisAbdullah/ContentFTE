"""Per-site plan limits, for an engine that serves several sites ("SaaS" mode).

    Site.settings["limits"] = {"articles_per_month": 30,       # new articles written per calendar month
                               "requests_per_minute": 120}     # API calls per minute, per site API key

Unset = the engine default; an explicit 0 = unlimited. The defaults are env, so an operator sets the plan once:

    SITE_DEFAULT_ARTICLES_PER_MONTH   default 0 (unlimited)
    SDK_KEY_RATE_LIMIT_PER_MIN        default 0 (off)

The monthly spend cap (`budget.monthly_usd`, sdk/service_core.py) is separate: it bounds what a site costs, these
bound what it may do. The platform (master) key is never rate limited.

The rate limiter is in memory, per worker process: with `uvicorn --workers 2` a key can make up to twice its limit.
That is the right trade for an abuse guard that must not add a database write to every request.
"""
from __future__ import annotations

import os
import threading
import time
from collections import deque
from typing import Any, Deque, Dict, Mapping, Optional, Tuple


def _int(value: Any, default: int, lo: int = 0, hi: int = 1_000_000) -> int:
    try:
        n = int(float(str(value).strip()))
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


def _setting(settings: Optional[Mapping[str, Any]], key: str) -> Any:
    group = (settings or {}).get("limits")
    return group.get(key) if isinstance(group, Mapping) else None


def _resolve(settings: Optional[Mapping[str, Any]], key: str, env: str) -> int:
    raw = _setting(settings, key)
    if raw in (None, ""):
        return _int(os.environ.get(env), 0)
    return _int(raw, 0)


def articles_per_month(settings: Optional[Mapping[str, Any]]) -> int:
    """Articles the site may start writing per month; 0 = unlimited."""
    return _resolve(settings, "articles_per_month", "SITE_DEFAULT_ARTICLES_PER_MONTH")


def requests_per_minute(settings: Optional[Mapping[str, Any]]) -> int:
    """API calls per minute for each of the site's keys; 0 = unlimited."""
    return _resolve(settings, "requests_per_minute", "SDK_KEY_RATE_LIMIT_PER_MIN")


# --- the rate limiter ------------------------------------------------------------------------------------------
_WINDOW_S = 60.0
_lock = threading.Lock()
_hits: Dict[Any, Deque[float]] = {}


def check_rate(bucket: Any, limit: int, now: Optional[float] = None) -> int:
    """Record one call for `bucket`. Returns 0 when allowed, else the seconds until the oldest counted call ages
    out (the Retry-After). A refused call is not counted, so a client that backs off recovers on time."""
    if limit <= 0:
        return 0
    now = time.monotonic() if now is None else now
    with _lock:
        q = _hits.setdefault(bucket, deque())
        while q and now - q[0] >= _WINDOW_S:
            q.popleft()
        if len(q) >= limit:
            return max(1, int(_WINDOW_S - (now - q[0])) + 1)
        q.append(now)
        if len(_hits) > 5000:                     # keys that went quiet must not pile up forever
            for k in [k for k, v in _hits.items() if not v or now - v[-1] >= _WINDOW_S]:
                _hits.pop(k, None)
        return 0


def reset() -> None:
    """Forget every window (tests)."""
    with _lock:
        _hits.clear()


# --- site settings, cached ---------------------------------------------------------------------------------------
_TTL_S = 30.0
_settings_cache: Dict[Tuple[str, int], Tuple[float, dict]] = {}


def site_settings(site_id: int) -> dict:
    """The site's settings for a limit lookup, cached for 30 s so the limiter adds no query to most requests."""
    key = (os.environ.get("DATABASE_URL") or "", int(site_id))
    hit = _settings_cache.get(key)
    now = time.monotonic()
    if hit and now - hit[0] < _TTL_S:
        return hit[1]
    settings: dict = {}
    try:
        from lib.db import Site, get_session, init_db
        init_db()
        s = get_session()
        try:
            site = s.get(Site, int(site_id))
            from lib import engines
            settings = engines.layered(dict(site.settings or {})) if site is not None else {}
        finally:
            s.close()
    except Exception:  # noqa: BLE001 - a database blip must not turn into 429s or 500s
        settings = {}
    _settings_cache[key] = (now, settings)
    return settings


def forget_site(site_id: int) -> None:
    """Drop the cached settings (called when a site's settings are saved, so a new limit applies at once)."""
    for k in [k for k in _settings_cache if k[1] == int(site_id)]:
        _settings_cache.pop(k, None)


def forget_all() -> None:
    """Drop every cached site's settings (an engine's limits changed, which can affect any of its sites)."""
    _settings_cache.clear()
