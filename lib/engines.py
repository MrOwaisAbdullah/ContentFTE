"""Named engines, created in the console and all running inside this one engine process.

An engine is a kind plus its own keys and limits:

  own-keys   every site assigned to it brings its own Gemini key (Sites -> the site -> AI & Limits). The engine holds
             no AI key and no default limits.
  saas       the engine holds ONE shared Gemini key (optionally behind a router) and default limits, and every site
             assigned to it uses them. A site may still set a limit of its own.

A site is assigned with `Site.settings["engine"] = {"slug": "..."}`. The engine's `ai`, `limits` and `budget` groups
sit UNDER the site's own: a value the site sets wins, a blank one falls through to the engine, then to the process
defaults (lib/platform_settings.py). `layered()` does that merge once, where the tenant context is built, so the code
that reads a site's settings needs no change.

    Engine.settings = {"ai": {"gemini_api_key": "...", "gemini_base_url": "..."},
                       "limits": {"articles_per_month": 30, "requests_per_minute": 120},
                       "budget": {"monthly_usd": 20}}
"""
from __future__ import annotations

import re
import threading
import time
from typing import Any, Dict, List, Mapping, Optional

from sqlalchemy import select

from lib import secretbox
from lib.db import AuditLog, EngineProfile, Site, get_session, init_db
from lib.secrets_redact import merge_settings, redact_settings

KINDS = ("own-keys", "saas")
GROUPS = ("ai", "limits", "budget", "services")
# What each kind starts with. An empty value means "no default".
PRESETS: Dict[str, Dict[str, Any]] = {
    "own-keys": {},
    "saas": {"limits": {"articles_per_month": 30, "requests_per_minute": 120}, "budget": {"monthly_usd": 20}},
}
_TTL_S = 15.0
_lock = threading.Lock()
_cache: Dict[str, Any] = {"at": 0.0, "rows": {}}


def _blank(v: Any) -> bool:
    return v is None or (isinstance(v, str) and v.strip() == "")


def _slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").strip().lower()).strip("-")
    return s[:40]


def _load() -> Dict[str, dict]:
    """slug -> {"name","kind","settings"}, cached for a few seconds so a site lookup costs no query."""
    with _lock:
        if time.monotonic() - _cache["at"] < _TTL_S:
            return _cache["rows"]
    rows: Dict[str, dict] = {}
    try:
        init_db()
        s = get_session()
        try:
            for r in s.execute(select(EngineProfile)).scalars():
                rows[r.slug] = {"name": r.name, "kind": r.kind, "settings": dict(r.settings or {})}
        finally:
            s.close()
    except Exception:  # noqa: BLE001 - a database blip must not break a site's run; keep the last known engines
        with _lock:
            return _cache["rows"]
    with _lock:
        _cache["rows"], _cache["at"] = rows, time.monotonic()
    return rows


def forget() -> None:
    with _lock:
        _cache["at"] = 0.0


def layered(settings: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """The site's settings with its engine's ai/limits/budget underneath. A site with no (or an unknown) engine is
    returned as it is. `engine.pooled` says the AI connection comes from the engine rather than from the site."""
    src: Dict[str, Any] = dict(settings) if isinstance(settings, Mapping) else {}
    eng = src.get("engine")
    slug = str(eng.get("slug") or "").strip() if isinstance(eng, Mapping) else ""
    if not slug:
        return src
    profile = _load().get(slug)
    if profile is None:
        return src
    out = dict(src)
    site_ai = src.get("ai") if isinstance(src.get("ai"), Mapping) else {}
    site_has_conn = bool(site_ai.get("gemini_api_key") or site_ai.get("gemini_base_url"))
    for g in GROUPS:
        base = dict(profile["settings"].get(g) or {})
        own = src.get(g) if isinstance(src.get(g), Mapping) else {}
        base.update({k: v for k, v in own.items() if not _blank(v)})
        if base:
            out[g] = base
    prof_ai = profile["settings"].get("ai") or {}
    out["engine"] = {"slug": slug, "name": profile["name"], "kind": profile["kind"],
                     "pooled": bool((prof_ai.get("gemini_api_key") or prof_ai.get("gemini_base_url"))
                                    and not site_has_conn)}
    return out


# --- management (platform key only) ----------------------------------------------------------------------------
def _audit(s, action: str, **payload: Any) -> None:
    s.add(AuditLog(action=action, payload=payload))


def _public(s, r: EngineProfile) -> Dict[str, Any]:
    clean, flags = redact_settings(r.settings)
    sites = [{"slug": x.slug, "name": x.name} for x in s.execute(select(Site)).scalars()
             if isinstance(x.settings, dict) and (x.settings.get("engine") or {}).get("slug") == r.slug]
    return {"slug": r.slug, "name": r.name, "kind": r.kind,
            "settings": {g: clean.get(g) or {} for g in GROUPS}, "secrets_set": flags, "sites": sites}


def list_engines() -> Dict[str, Any]:
    init_db()
    s = get_session()
    try:
        rows = s.execute(select(EngineProfile).order_by(EngineProfile.id)).scalars().all()
        return {"engines": [_public(s, r) for r in rows], "encrypted": secretbox.enabled()}
    finally:
        s.close()


def create(name: str, kind: str, actor: str = "") -> Dict[str, Any]:
    name = (name or "").strip()
    if not name or len(name) > 120:
        return {"error": "Give the engine a name (up to 120 characters)."}
    if kind not in KINDS:
        return {"error": f"kind must be one of: {', '.join(KINDS)}"}
    slug = _slugify(name)
    if not slug:
        return {"error": "The name needs at least one letter or digit."}
    init_db()
    s = get_session()
    try:
        if s.execute(select(EngineProfile).where(EngineProfile.slug == slug)).scalar_one_or_none() is not None:
            return {"error": f"An engine called '{name}' already exists."}
        preset = {g: dict(v) for g, v in PRESETS[kind].items()}
        s.add(EngineProfile(slug=slug, name=name, kind=kind, settings=preset))
        _audit(s, "engine.create", slug=slug, kind=kind, **({"actor": actor} if actor else {}))
        s.commit()
    finally:
        s.close()
    forget()
    _share_the_engine()
    return list_engines()


def _share_the_engine() -> None:
    """Several named engines mean several sites on one process, so each site must use its own credentials."""
    try:
        from lib import platform_settings
        platform_settings.save({"TENANCY_MODE": "shared"})
    except Exception:  # noqa: BLE001 - best effort; the console also sets it on save
        pass


def update(slug: str, patch: Mapping[str, Any], name: Optional[str] = None, actor: str = "") -> Dict[str, Any]:
    """Merge `patch` ({"ai": {...}, "limits": {...}, "budget": {...}}) into the engine. A blank secret keeps the
    stored one; None removes a value."""
    bad = [g for g in (patch or {}) if g not in GROUPS]
    if bad:
        return {"error": f"unknown setting group: {bad[0]}"}
    ai = (patch or {}).get("ai")
    if isinstance(ai, Mapping) and ai.get("gemini_base_url") and not re.match(r"^https?://", str(ai["gemini_base_url"]), re.I):
        return {"error": "The router address must start with http:// or https://"}
    for g in ("limits", "budget"):
        for k, v in ((patch or {}).get(g) or {}).items():
            if v in (None, ""):
                continue
            try:
                if float(v) < 0:
                    raise ValueError
            except (TypeError, ValueError):
                return {"error": f"{k.replace('_', ' ')} must be a number, 0 or more"}
    init_db()
    s = get_session()
    try:
        r = s.execute(select(EngineProfile).where(EngineProfile.slug == slug)).scalar_one_or_none()
        if r is None:
            return {"error": f"No engine '{slug}'.", "status": 404}
        if name is not None and name.strip():
            r.name = name.strip()[:120]
        merged = merge_settings(r.settings, patch or {})
        r.settings = secretbox.encrypt_settings(merged)
        _audit(s, "engine.update", slug=slug, groups=sorted((patch or {}).keys()),
               **({"actor": actor} if actor else {}))
        s.commit()
    finally:
        s.close()
    forget()
    from lib import limits
    limits.forget_all()
    return list_engines()


def delete(slug: str, actor: str = "") -> Dict[str, Any]:
    init_db()
    s = get_session()
    try:
        r = s.execute(select(EngineProfile).where(EngineProfile.slug == slug)).scalar_one_or_none()
        if r is None:
            return {"error": f"No engine '{slug}'.", "status": 404}
        assigned = _public(s, r)["sites"]
        if assigned:
            names = ", ".join(x["name"] or x["slug"] for x in assigned[:5])
            return {"error": f"Move these sites to another engine first: {names}."}
        s.delete(r)
        _audit(s, "engine.delete", slug=slug, **({"actor": actor} if actor else {}))
        s.commit()
    finally:
        s.close()
    forget()
    return list_engines()


def exists(slug: str) -> bool:
    return slug in _load() or _fresh_exists(slug)


def _fresh_exists(slug: str) -> bool:
    forget()
    return slug in _load()
