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
    out = {k: v for k, v in out.items() if v}
    if _on(group.get("use_router")):
        out["use_router"] = "on"
    return out


def _on(value) -> bool:
    return str(value).strip().lower() in ("1", "on", "true", "yes")


def key_router_url() -> str:
    """The router service that paces any key sent to it (deploy/router-host.mjs), or "" when none runs here."""
    return (os.environ.get("GEMINI_ROUTER_URL") or "").strip().rstrip("/")


def uses_key_router() -> bool:
    """The current key goes through the router service: the site's own key when the site chose that, else the shared
    key when that choice was made for it. Off by default: the router paces free-tier limits, which would slow a
    paid key."""
    if not key_router_url() or not gemini_api_key():
        return False
    own = site_ai()
    if own.get("gemini_base_url"):
        return False
    if own.get("gemini_api_key"):
        return own.get("use_router") == "on"
    return _on(os.environ.get("GEMINI_USE_ROUTER") or "")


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
    if uses_key_router():
        return key_router_url()
    if has_own():                       # its own direct key: never route it through the pool's router
        return ""
    return (os.environ.get("GFR_BASE_URL") or "").strip().rstrip("/")


def router_token() -> str:
    own = site_ai()
    if own.get("gemini_base_url"):
        return own.get("router_token", "")
    if uses_key_router():
        return gemini_api_key()          # the router service takes the key from the request
    return os.environ.get("GFR_TOKEN") or ""


def gemini_api_key() -> str:
    """The Gemini key for direct calls (the image check, AI-visibility checks, a router-less site)."""
    return site_ai().get("gemini_api_key") or (os.environ.get("GEMINI_API_KEY") or "").strip()


# ---- is anything connected? ----------------------------------------------------------------------------------
class AINotConfigured(RuntimeError):
    """The current site has no AI key of its own, from its engine, or shared."""


def status() -> Dict[str, object]:
    """Which providers the CURRENT site can write with. Says nothing about whether the keys are valid: see probe()."""
    from lib import services
    gemini = ""
    if has_own():
        gemini = "engine" if scope().startswith("engine:") else "site"
    elif gemini_base_url() or gemini_api_key():
        gemini = "shared"
    openrouter = bool(services.get("OPENROUTER_API_KEY"))
    return {"gemini": gemini, "openrouter": openrouter, "ready": bool(gemini or openrouter)}


def _probe_one(provider: str, url: str, headers: Dict[str, str]) -> Dict[str, object]:
    import requests
    try:
        r = requests.get(url, headers=headers, timeout=10, allow_redirects=False)
    except requests.RequestException as exc:
        return {"provider": provider, "ok": False, "message": f"Could not reach {provider} ({type(exc).__name__})."}
    if r.status_code == 200:
        return {"provider": provider, "ok": True, "message": f"{provider} accepted the key."}
    if r.status_code in (400, 401, 403):
        return {"provider": provider, "ok": False, "message": f"{provider} refused the key. Check it was copied in full."}
    if r.status_code == 429:
        return {"provider": provider, "ok": False, "message": f"{provider} accepted the key but its quota is used up."}
    return {"provider": provider, "ok": False, "message": f"{provider} answered HTTP {r.status_code}."}


def probe(typed_gemini_key: str = "") -> Dict[str, object]:
    """Ask each configured provider whether it accepts the key. Lists models / reads key info only: no tokens spent."""
    from lib import services
    checks = []
    google = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1"
    typed = (typed_gemini_key or "").strip()
    if typed:
        checks.append(_probe_one("Gemini", google, {"x-goog-api-key": typed}))
    elif uses_key_router():
        # The router answers /models without asking Google, so the key is tried at Google as well.
        checks.append(_probe_one("Gemini", google, {"x-goog-api-key": gemini_api_key()}))
        checks.append(_probe_one("Gemini router", f"{gemini_base_url()}/models",
                                 {"Authorization": f"Bearer {router_token()}"}))
    elif gemini_base_url():
        checks.append(_probe_one("Gemini router", f"{gemini_base_url()}/models",
                                 {"Authorization": f"Bearer {router_token() or 'router'}"}))
    elif gemini_api_key():
        checks.append(_probe_one("Gemini", google, {"x-goog-api-key": gemini_api_key()}))
    openrouter = services.get("OPENROUTER_API_KEY")
    if openrouter:
        checks.append(_probe_one("OpenRouter", "https://openrouter.ai/api/v1/key",
                                 {"Authorization": f"Bearer {openrouter}"}))
    if not checks:
        return {"ok": False, "checks": [], "message": "No AI key is saved for this site yet."}
    return {"ok": any(c["ok"] for c in checks), "checks": checks,
            "message": " ".join(str(c["message"]) for c in checks)}


def explain_failure(exc: BaseException) -> Dict[str, str]:
    """A provider failure in words the person at the console can act on ({} = nothing better than the raw error)."""
    where = "Open Sites, choose the site, then Setup, step \"AI key\"."
    if isinstance(exc, AINotConfigured):
        return {"error": "No AI key is set up for this site, so nothing can be written yet.", "next": where,
                "code": "ai_not_configured"}
    low = str(exc).lower()
    if type(exc).__name__ == "RunBudgetExceeded":
        return {"error": "Writing this article took longer than the time limit, so it was stopped.",
                "next": "Start it again. If it happens again, the AI provider is slow or busy: try later or add a second "
                        "provider.", "code": "run_timeout"}
    if any(k in low for k in ("missing authentication", "valid api key", "api key not valid", "invalid api key",
                              "api_key_invalid", "error code: 401", "user not found")):
        return {"error": "The AI provider refused the key saved for this site.", "next": where,
                "code": "ai_key_rejected"}
    if any(k in low for k in ("error code: 429", "resource_exhausted", "rate limit", "quota")):
        return {"error": "The AI key has reached its limit for now.",
                "next": "Try again later, or add a second provider or a paid key. " + where, "code": "ai_quota"}
    return {}
