"""Shared-service credentials (OpenRouter, Tavily, Cloudflare, Discord), resolved per engine.

An engine may hold its own copy of these in its `services` group, so one engine can run on a different Tavily or
Discord server than another. The lookup order for the site being worked on is:

    engine's services group  ->  process default (Engine settings -> Shared services, or the environment)

`get("TAVILY_API_KEY")` replaces `os.environ.get("TAVILY_API_KEY")` wherever the value is per-run. Outside a site run
(no tenant context) it is exactly the environment lookup, so single-site instances behave as before.
"""
from __future__ import annotations

import os
from typing import Any, Mapping, Optional

# environment-style name -> key inside the engine's `services` group
FIELDS = {
    "OPENROUTER_API_KEY": "openrouter_api_key",
    "TAVILY_API_KEY": "tavily_api_key",
    "DISCORD_WEBHOOK_URL": "discord_webhook_url",
    "CLOUDFLARE_API_TOKEN": "cloudflare_api_token",
    "CLOUDFLARE_ACCOUNT_ID": "cloudflare_account_id",
}


def get(name: str, settings: Optional[Mapping[str, Any]] = None) -> str:
    """The value of `name` for the current site, falling back to the process default. Never raises."""
    key = FIELDS.get(name)
    if key:
        try:
            if settings is None:
                from lib import tenant
                settings = tenant.current().settings if tenant.is_scoped() else None
            if settings:
                from lib import secretbox
                val = secretbox.secret_value(settings, "services", key).strip()
                if val:
                    return val
        except Exception:  # noqa: BLE001 - a lookup problem falls back to the process default
            pass
    return (os.environ.get(name) or "").strip()
