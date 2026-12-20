"""One implementation of "run a pipeline stage now" for the REST route and the MCP tool (ENG-05, ENG-22).

Both surfaces used to carry their own copy of the lock/lease/run logic, and the site they were asked to run for was
ignored (a warning said so). Now:

  * the run executes inside that site's TenantContext (`scripts.run_stage.run_for_site`), so the stage really is
    site-scoped: identity, spreadsheet names, Search Console property, Brand DNA and mirror writes follow the site;
  * the single-flight key is (stage, site): site A's research no longer blocks site B's, and the same stage for the
    same site still cannot run twice in this process (set below) or across workers (database lease);
  * the instance's own site keeps the bare stage name as its key, so existing callers and the console's
    "running now" badges are unchanged.
"""
from __future__ import annotations

import threading
from typing import Iterable, Optional, Tuple

_running: set[str] = set()
_lock = threading.Lock()


class StageRunError(Exception):
    def __init__(self, status: int, message: str, **extra):
        super().__init__(message)
        self.status, self.message, self.extra = status, message, extra


def _normalize_site(site_slug: Optional[str]) -> str:
    """'' for the instance's own site (also when it is named explicitly), else the slug."""
    from lib.tenant import default_slug
    slug = (site_slug or "").strip()
    return "" if not slug or slug == default_slug() else slug


def run_key(stage: str, site_slug: Optional[str] = "") -> str:
    site = _normalize_site(site_slug)
    return f"{stage}@{site}" if site else stage


def handlers() -> dict:
    try:
        from scripts import run_stage as run_stage_mod
    except Exception as e:  # pragma: no cover - env-dependent import
        raise StageRunError(503, f"run_stage engine not importable: {e}")
    return getattr(run_stage_mod, "STAGE_HANDLERS", {})


def begin(stage: str, site_slug: Optional[str] = "") -> Tuple[str, str]:
    """Validate and claim a run. Returns (key, normalized site). Raises StageRunError(404/409)."""
    hs = handlers()
    if stage not in hs:
        raise StageRunError(404, f"unknown stage '{stage}' — valid: {sorted(hs)}", valid=sorted(hs))
    site = _normalize_site(site_slug)
    if site:
        from lib import tenant
        try:
            tenant.for_site(site)
        except tenant.UnknownSite:
            raise StageRunError(404, f"site '{site}' not found")
    key = run_key(stage, site)
    with _lock:
        if key in _running:
            raise StageRunError(409, f"stage '{stage}' is already running"
                                + (f" for site '{site}'" if site else ""))
        _running.add(key)
    from lib import lease as _lease
    if _lease.claim(f"stage:{key}", ttl=3600) is False:
        with _lock:
            _running.discard(key)
        raise StageRunError(409, f"stage '{stage}' is already running on another worker")
    return key, site


def end(key: str) -> None:
    with _lock:
        _running.discard(key)
    from lib import lease as _lease
    _lease.release(f"stage:{key}")


async def execute(stage: str, site: str) -> None:
    from scripts import run_stage as run_stage_mod
    await run_stage_mod.run_for_site(stage, site)


def running(site_slug: Optional[str] = None) -> list[str]:
    """Stage names running in this process: all of them (site_slug None), or the given site's."""
    with _lock:
        keys: Iterable[str] = list(_running)
    if site_slug is None:
        return sorted(keys)
    site = _normalize_site(site_slug)
    out = []
    for k in keys:
        stage, _, ksite = k.partition("@")
        if ksite == site:
            out.append(stage)
    return sorted(out)
