"""Per-site image settings overlay (plan CON-05).

The console saves `Site.settings["image"]` (preference, stock threshold, VLM
model, max revision attempts) but the engine used to ignore all of it and run
on process-wide env defaults, so two sites could not be tuned differently.

The group is threaded with a `contextvars.ContextVar` rather than global
mutation: concurrent runs (async tasks or threads) each see their own site's
values, and a missing/blank field falls back to the env default. Only the
non-secret values live here; credentials stay in the existing secret paths.
"""
from __future__ import annotations

import functools
from contextlib import contextmanager
from typing import Any, Callable, Dict, Iterator, Optional

_ALLOWED_PREFERENCES = ("stock_first", "ai_first", "stock_only")
_DEFAULT_PREFERENCE = "stock_first"

_OVERRIDE: "Any" = None


def _contextvar():
    global _OVERRIDE
    if _OVERRIDE is None:
        from contextvars import ContextVar

        _OVERRIDE = ContextVar("site_image_settings", default=None)
    return _OVERRIDE


def current() -> Dict[str, Any]:
    """The active site's image group, or an empty dict outside a decorated run."""
    group = _contextvar().get()
    return group if isinstance(group, dict) else {}


@contextmanager
def using(group: Optional[dict]) -> Iterator[None]:
    """Run the block with `group` as the active image settings."""
    token = _contextvar().set(group if isinstance(group, dict) else {})
    try:
        yield
    finally:
        _contextvar().reset(token)


def site_scoped(get_settings: Callable[[Any], Any]) -> Callable:
    """Decorator for a stage function whose first argument carries a site.

    `get_settings(obj)` returns the raw site settings dict (or the image group
    itself). Anything unexpected is treated as "no override", never an error:
    image settings must not be able to break generation."""

    def decorator(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def wrapper(obj: Any, *args: Any, **kwargs: Any) -> Any:
            try:
                raw = get_settings(obj)
            except Exception:  # noqa: BLE001 - settings are best-effort
                raw = None
            group = raw.get("image") if isinstance(raw, dict) else None
            if isinstance(group, dict):
                with using(group):
                    return fn(obj, *args, **kwargs)
            return fn(obj, *args, **kwargs)

        return wrapper

    return decorator


def preference() -> str:
    """One of stock_first (default), ai_first, stock_only."""
    value = str(current().get("image_preference") or "").strip().lower()
    return value if value in _ALLOWED_PREFERENCES else _DEFAULT_PREFERENCE


def stock_threshold(default: float) -> float:
    """Console stores 10-90 percent; the engine compares 0.0-1.0 Noul values."""
    raw = current().get("stock_relevancy_threshold")
    try:
        pct = float(raw)
    except (TypeError, ValueError):
        return default
    if pct <= 0:
        return default
    return max(0.01, min(1.0, pct / 100.0))


def vlm_model(default: str) -> str:
    raw = current().get("vlm_model")
    value = str(raw or "").strip()
    return value[:200] if value else default


def max_revisions(default: int) -> int:
    raw = current().get("max_revisions")
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    return max(1, min(10, value))


def featured_ai_allowed() -> bool:
    """stock_only means the site never wants an AI-generated featured image."""
    return preference() != "stock_only"
