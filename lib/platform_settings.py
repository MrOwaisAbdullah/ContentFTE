"""Engine-wide settings that an operator edits in the console instead of in a .env file on the server.

Someone who can only reach the console has no way to edit the server's environment. These settings live in the
database (table `platform_settings`), secrets encrypted with SECRETS_KEY, and are applied to the running engine:

  * the provider keys every site shares (Gemini, OpenRouter, Tavily, Cloudflare, Pexels), the Google login for Search
    Console and the Discord alert webhook;
  * the engine type (a label) and tenancy mode;
  * the default limits a site gets until it has its own (spend, articles per month, API calls per minute).

A value saved here wins over the environment; clearing it puts the environment's value back. Each worker process
re-reads the table every 15 seconds, so a change reaches both workers without a restart. The code that uses these
values reads the environment at the moment of use, which is why applying a setting means setting the variable.

Never returns a secret: the view says whether one is set and where it came from, not what it is.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from typing import Any, Dict, Iterable, Optional

from sqlalchemy import select

from lib import secretbox
from lib.db import AuditLog, PlatformSetting, get_session, init_db

logger = logging.getLogger("contentfte.platform_settings")

TTL_S = 15.0
ENGINE_TYPES = ("own-keys", "saas")

# name -> (kind, env variable it sets or "" for a stored-only label)
#   secret  never returned, encrypted at rest      number  a non-negative number      url  an http(s) URL
#   enum    one of the listed values               text    a short single-line value
MANAGED: Dict[str, Dict[str, Any]] = {
    "GEMINI_API_KEY": {"kind": "secret", "env": True},
    "OPENROUTER_API_KEY": {"kind": "secret", "env": True},
    "TAVILY_API_KEY": {"kind": "secret", "env": True},
    "CLOUDFLARE_API_TOKEN": {"kind": "secret", "env": True},
    "PEXELS_API_KEY": {"kind": "secret", "env": True},
    "CLOUDFLARE_ACCOUNT_ID": {"kind": "text", "env": True},
    "DISCORD_WEBHOOK_URL": {"kind": "secret", "env": True},
    # Google's service-account file, for Search Console only. Its own name, because GOOGLE_CREDENTIALS would also
    # switch on the Google Sheets mirror (lib/site_env.sheets_enabled).
    "SEARCH_CONSOLE_CREDENTIALS": {"kind": "secret", "env": True, "json": True},
    # Paid search numbers. The console turns the provider on when a password is saved and off when it is removed.
    "DATAFORSEO_LOGIN": {"kind": "text", "env": True},
    "DATAFORSEO_PASSWORD": {"kind": "secret", "env": True},
    "SEO_DATA_PROVIDER": {"kind": "enum", "env": True, "choices": ("off", "openseo", "dataforseo")},
    "SEO_DATA_DAILY_LIMIT": {"kind": "number", "env": True},
    "GFR_BASE_URL": {"kind": "url", "env": True},
    # "on": the shared Gemini key goes through the router service (GEMINI_ROUTER_URL, set by the deployment).
    "GEMINI_USE_ROUTER": {"kind": "enum", "env": True, "choices": ("off", "on")},
    "TENANCY_MODE": {"kind": "enum", "env": True, "choices": ("isolated", "shared")},
    "SITE_DEFAULT_MONTHLY_USD": {"kind": "number", "env": True},
    "SITE_DEFAULT_ARTICLES_PER_MONTH": {"kind": "number", "env": True},
    "SDK_KEY_RATE_LIMIT_PER_MIN": {"kind": "number", "env": True},
    "TAVILY_MONTHLY_BUDGET": {"kind": "number", "env": True},
    "ENGINE_TYPE": {"kind": "enum", "env": False, "choices": ENGINE_TYPES},
    "JUDGE_MODEL": {"kind": "enum", "env": True, "choices": ("deepseek-v4-flash", "gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.1-flash-lite")},
}

_lock = threading.Lock()
_loaded_at = 0.0
_original: Dict[str, Optional[str]] = {}     # the environment's own value, remembered before we first override it
_applied: set = set()                        # names currently overridden from the database


def due() -> bool:
    return time.monotonic() - _loaded_at >= TTL_S


def _rows() -> Dict[str, str]:
    s = get_session()
    try:
        return {r.key: r.value for r in s.execute(select(PlatformSetting)).scalars()}
    finally:
        s.close()


def _stored(raw: str, kind: str) -> str:
    if kind != "secret" or not raw:
        return raw
    try:
        return str(secretbox.decrypt(raw) or "")
    except secretbox.SecretError as exc:
        logger.error("a stored engine setting cannot be decrypted: %s", exc)
        return ""


def apply(force: bool = False) -> None:
    """Make the running process match the database. Cheap when called often; never raises."""
    global _loaded_at
    if not force and not due():
        return
    with _lock:
        try:
            init_db()
            rows = _rows()
        except Exception as exc:  # noqa: BLE001 - a database blip keeps the last known settings
            logger.warning("engine settings not refreshed: %s", type(exc).__name__)
            _loaded_at = time.monotonic()
            return
        for name, spec in MANAGED.items():
            if not spec["env"]:
                continue
            value = _stored(rows.get(name, ""), spec["kind"])
            if value:
                if name not in _applied:
                    _original.setdefault(name, os.environ.get(name))
                    _applied.add(name)
                os.environ[name] = value
            elif name in _applied:
                orig = _original.get(name)
                if orig is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = orig
                _applied.discard(name)
        _loaded_at = time.monotonic()


def _clean(name: str, raw: Any) -> str:
    """The normalised value, or raises ValueError with a message safe to show."""
    spec = MANAGED[name]
    v = str(raw if raw is not None else "").strip()
    if not v:
        return ""
    if spec.get("json"):
        if len(v) > 10_000:
            raise ValueError("This is too long to be a Google key file.")
        import json
        from lib.key_check import google_login
        return json.dumps(google_login(v), separators=(",", ":"))      # one line; line breaks inside stay escaped
    if re.search(r"[\x00-\x1f]", v) or len(v) > 2000:
        raise ValueError(f"{name} contains characters that cannot be stored")
    kind = spec["kind"]
    if kind == "number":
        try:
            n = float(v)
        except ValueError:
            raise ValueError(f"{name} must be a number") from None
        if n < 0 or n > 1_000_000:
            raise ValueError(f"{name} must be between 0 and 1,000,000")
        return str(int(n)) if n == int(n) else str(n)
    if kind == "url" and not re.match(r"^https?://", v, re.I):
        raise ValueError(f"{name} must start with http:// or https://")
    if kind == "enum" and v not in spec["choices"]:
        raise ValueError(f"{name} must be one of: {', '.join(spec['choices'])}")
    return v


def view() -> Dict[str, Any]:
    """What the console shows. Secrets appear only as `set` / `source`."""
    apply(force=True)
    init_db()
    rows = _rows()
    fields: Dict[str, Dict[str, Any]] = {}
    for name, spec in MANAGED.items():
        from_console = bool(_stored(rows.get(name, ""), spec["kind"]))
        env_value = (_original.get(name) if name in _applied else os.environ.get(name)) if spec["env"] else None
        source = "console" if from_console else ("environment" if env_value else "unset")
        entry: Dict[str, Any] = {"kind": spec["kind"], "source": source, "set": source != "unset"}
        if spec["kind"] != "secret":
            entry["value"] = (_stored(rows.get(name, ""), spec["kind"]) if from_console else (env_value or ""))
        fields[name] = entry
    return {"fields": fields, "encrypted": secretbox.enabled()}


def save(values: Optional[Dict[str, Any]] = None, clear: Optional[Iterable[str]] = None,
         actor: str = "") -> Dict[str, Any]:
    """Store the given values (a blank secret keeps the stored one) and remove the `clear` names.
    Returns `view()`, or {"error": ...} and changes nothing when any value is invalid."""
    values = values or {}
    to_clear = [n for n in (clear or []) if n in MANAGED]
    unknown = [n for n in values if n not in MANAGED]
    if unknown:
        return {"error": f"unknown setting: {unknown[0]}"}
    cleaned: Dict[str, str] = {}
    try:
        for name, raw in values.items():
            v = _clean(name, raw)
            if v == "" and MANAGED[name]["kind"] == "secret":
                continue                                       # blank secret = keep what is stored
            cleaned[name] = v
    except ValueError as exc:
        return {"error": str(exc)}
    init_db()
    s = get_session()
    try:
        changed = []
        for name, v in cleaned.items():
            if name in to_clear:
                continue
            stored = secretbox.encrypt(v) if (MANAGED[name]["kind"] == "secret" and v) else v
            row = s.execute(select(PlatformSetting).where(PlatformSetting.key == name)).scalar_one_or_none()
            if row is None:
                s.add(PlatformSetting(key=name, value=stored))
            else:
                row.value = stored
            changed.append(name)
        for name in to_clear:
            row = s.execute(select(PlatformSetting).where(PlatformSetting.key == name)).scalar_one_or_none()
            if row is not None:
                s.delete(row)
                changed.append(name)
        if changed:
            s.add(AuditLog(action="platform.settings", payload={"changed": sorted(set(changed)),
                                                                 **({"actor": actor} if actor else {})}))
        s.commit()
    finally:
        s.close()
    apply(force=True)
    return view()
