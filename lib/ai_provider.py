"""Which Gemini connection a run uses: the site's own, or the engine's pooled one.

Two ways to run several sites on one engine:

  * own keys   each site brings its own Gemini key (or its own gemini-free-router, which holds that key), set in the
               site's settings under `ai`. Each site then spends its own quota and has its own circuit breaker.
  * pooled     no `ai` settings: every site uses the engine's GEMINI_API_KEY / GFR_BASE_URL and the caps in
               lib/limits.py keep one site from eating the pool.

    Site.settings["ai"] = {"gemini_base_url": "http://router-1:8787/v1",   # a gemini-free-router for THIS site's key
                           "router_token":    "...",                       # only if that router sets GFR_TOKEN
                           "gemini_api_key":  "AIza..."}                    # direct to Google, no router

`gemini_api_key` and `router_token` are encrypted at rest and never returned by the API (lib/secrets_redact.py).
Everything reads the CURRENT tenant (lib/tenant.py), so one engine process can serve sites with different keys at
the same time. Outside a site run (the unscoped env default) nothing here changes behaviour: it is the env.
"""
from __future__ import annotations

import os
from typing import Dict

from lib import secretbox, tenant


def site_ai() -> Dict[str, str]:
    """The current site's own AI connection, decrypted ({} for the env default or a site that has none)."""
    if not tenant.is_scoped():
        return {}
    settings = tenant.current().settings or {}
    group = settings.get("ai")
    if not isinstance(group, dict):
        return {}
    out = {
        "gemini_base_url": str(group.get("gemini_base_url") or "").strip().rstrip("/"),
        "router_token": secretbox.secret_value(settings, "ai", "router_token").strip(),
        "gemini_api_key": secretbox.secret_value(settings, "ai", "gemini_api_key").strip(),
    }
    return {k: v for k, v in out.items() if v}


def has_own() -> bool:
    """True when the current site brings its own Gemini connection."""
    ai = site_ai()
    return bool(ai.get("gemini_base_url") or ai.get("gemini_api_key"))


def scope() -> str:
    """The bucket that shares one Gemini quota: the site's slug when it has its own connection, "engine:<slug>" when it
    uses its engine's, else "" (the process pool).
    The runner keys its circuit breaker on this, so one site's 429s never pause the others."""
    if not has_own():
        return ""
    eng = (tenant.current().settings or {}).get("engine")
    if isinstance(eng, dict) and eng.get("pooled"):      # the key belongs to the site's engine: its sites share one quota
        return f"engine:{eng.get('slug')}"
    return tenant.current().slug


def gemini_base_url() -> str:
    """The router the current site talks to: its own, else the engine's GFR_BASE_URL, else "" (direct to Google)."""
    own = site_ai().get("gemini_base_url", "")
    if own:
        return own
    if has_own():                       # its own direct key: never route it through the pool's router
        return ""
    return (os.environ.get("GFR_BASE_URL") or "").strip().rstrip("/")


def router_token() -> str:
    own = site_ai()
    if own.get("gemini_base_url"):
        return own.get("router_token", "")
    return os.environ.get("GFR_TOKEN") or ""


def gemini_api_key() -> str:
    """The Gemini key for direct calls (the image check, AI-visibility checks, a router-less site)."""
    return site_ai().get("gemini_api_key") or (os.environ.get("GEMINI_API_KEY") or "").strip()
