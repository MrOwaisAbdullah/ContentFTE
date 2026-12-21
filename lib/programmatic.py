"""Programmatic / scaled page guards (seo-pack alignment C3).

Two deterministic safeguards for programmatic (location, service-area, template-generated)
pages:
  * unique-data test: every programmatic page must carry its own data/evidence, not a
    reworded template;
  * per-site publishing-rate cap: limits how many pages (especially programmatic ones)
    a site may publish in a trailing 24-hour window.

Pure helpers, no I/O and no LLM. The service layer supplies the site settings and the
actual published-page counts.
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, Iterable, List, Optional

MIN_UNIQUE_DATA_CHARS = 20
DEFAULT_PROGRAMMATIC_MAX_PER_DAY = 3

_PROGRAMMATIC_TYPES = {
    "programmatic", "programmatic-page", "programmatic_page",
    "location", "local", "local-page", "local_page",
    "service-area", "service_area", "service-area-page", "service_area_page",
    "area-page", "area_page", "city", "city-page", "city_page",
    "neighborhood", "neighborhood-page", "neighborhood_page",
}
_UNIQUE_DATA_KEYS = ("unique_data", "unique_data_evidence", "original_data")


def _sources(meta: Any) -> List[dict]:
    if not isinstance(meta, dict):
        return []
    out: List[dict] = [meta]
    brief = meta.get("brief")
    if isinstance(brief, dict):
        out.append(brief)
    return out


def _value_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (list, tuple)):
        return " ".join(_value_text(v) for v in value).strip()
    if isinstance(value, dict):
        try:
            return json.dumps(value, ensure_ascii=False, sort_keys=True)
        except (TypeError, ValueError):
            return str(value)
    return str(value).strip()


def is_programmatic(meta: Any) -> bool:
    """True when the article's meta/brief declares a programmatic or location-template page."""
    for src in _sources(meta):
        for key in ("page_type", "template", "content_type", "format"):
            val = str(src.get(key) or "").strip().lower().replace(" ", "-")
            if val in _PROGRAMMATIC_TYPES:
                return True
        if src.get("programmatic") is True:
            return True
        if str(src.get("programmatic") or "").strip().lower() in ("1", "true", "yes", "on"):
            return True
    return False


def unique_data_for(meta: Any) -> str:
    """The page's own unique-data / original-evidence text, or "" when absent."""
    for src in _sources(meta):
        for key in _UNIQUE_DATA_KEYS:
            text = _value_text(src.get(key))
            if text:
                return text
    return ""


def has_unique_data(meta: Any) -> bool:
    return len(unique_data_for(meta)) >= MIN_UNIQUE_DATA_CHARS


def _int_or_none(raw: Any) -> Optional[int]:
    if raw in (None, ""):
        return None
    try:
        n = int(float(str(raw).strip()))
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def publishing_rate_limits(settings: Any = None, env: Optional[dict] = None,
                           *, programmatic: bool = False) -> int:
    """Pages-per-24h cap for this site. 0 means no cap.

    Generic cap: `settings["publishing_rate"]["max_per_day"]`, else env
    `PUBLISHING_MAX_PER_DAY`, else 0 (no cap).
    Programmatic cap: `settings["publishing_rate"]["programmatic_max_per_day"]`, else env
    `PROGRAMMATIC_MAX_PER_DAY`, else DEFAULT_PROGRAMMATIC_MAX_PER_DAY (3/day).
    """
    env_map = os.environ if env is None else env
    group = (settings or {}).get("publishing_rate") if isinstance(settings, dict) else None
    group = group if isinstance(group, dict) else {}
    if programmatic:
        for raw in (group.get("programmatic_max_per_day"),
                    group.get("max_programmatic_per_day"),
                    env_map.get("PROGRAMMATIC_MAX_PER_DAY"),
                    env_map.get("PROGRAMMATIC_PUBLISHING_MAX_PER_DAY")):
            n = _int_or_none(raw)
            if n is not None:
                return n
        return DEFAULT_PROGRAMMATIC_MAX_PER_DAY
    for raw in (group.get("max_per_day"),
                env_map.get("PUBLISHING_MAX_PER_DAY")):
        n = _int_or_none(raw)
        if n is not None:
            return n
    return 0


def rate_violation(meta: Any, rate_status: Any) -> Optional[str]:
    """Return a human-readable reason when publishing this article would exceed a cap."""
    if not isinstance(rate_status, dict):
        return None
    programmatic = is_programmatic(meta)
    if programmatic:
        cap = _int_or_none(rate_status.get("programmatic_max_per_day"))
        if cap is None:
            cap = DEFAULT_PROGRAMMATIC_MAX_PER_DAY
        used = int(rate_status.get("programmatic_24h") or 0)
        if cap > 0 and used >= cap:
            return (f"programmatic publishing cap reached for this site: {used} of {cap} "
                    f"programmatic page(s) already published in the last 24 hours")
    cap = _int_or_none(rate_status.get("max_per_day")) or 0
    used = int(rate_status.get("published_24h") or 0)
    if cap > 0 and used >= cap:
        return (f"publishing rate cap reached for this site: {used} of {cap} page(s) already "
                f"published in the last 24 hours")
    return None
