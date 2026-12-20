"""Per-site notification settings for the legacy single-site pipeline (CON-05).

The console saves `Site.settings["notifications"]` -- webhook URL plus three
on/off switches -- but `scripts/run_stage.py` used to read only the process-wide
`DISCORD_WEBHOOK_URL` and always notify. This module is the one place that
resolves those values, kept light so it can be unit tested without importing
the whole agent stack.
"""
from __future__ import annotations

import os
from typing import Optional

DRAFT = "notify_on_draft"
APPROVAL_NEEDED = "notify_on_approval_needed"
PUBLISH = "notify_on_publish"


def _first_site_settings() -> Optional[dict]:
    """Settings of the pipeline's site, or None. Never raises (notifications are
    best-effort and must never break a stage).

    The legacy pipeline writes into DEFAULT_SITE_SLUG (lib/store.py), so that
    site's switches are the ones that apply; the lowest-id site is only the
    fallback when that slug is not in the database. Reading "the first site"
    unconditionally obeyed another tenant's settings in a multi-site database."""
    try:
        from sqlalchemy import select

        from lib.db import Site, get_session, init_db

        init_db()
        session = get_session()
        try:
            from lib.tenant import current
            slug = current().slug
            site = session.execute(select(Site).where(Site.slug == slug)).scalars().first()
            if site is None:
                site = session.execute(
                    select(Site).order_by(Site.id.asc())
                ).scalars().first()
            if site is not None and isinstance(site.settings, dict):
                from lib import engines
                return engines.layered(site.settings)
        finally:
            session.close()
    except Exception:  # noqa: BLE001
        pass
    return None


def discord_webhook_url() -> str:
    """The site's own webhook, falling back to DISCORD_WEBHOOK_URL."""
    settings = _first_site_settings() or {}
    # SEC-14: the webhook is Fernet-encrypted at rest when SECRETS_KEY is set; reading the raw value posted
    # every notice to an "enc:..." string (which failed silently). secret_value decrypts, or returns "" when the
    # value can't be decrypted, so a key problem falls back to the env webhook rather than a garbage URL.
    try:
        from lib import secretbox
        url = str(secretbox.secret_value(settings, "notifications", "discord_webhook_url") or "").strip()
    except Exception:  # noqa: BLE001 - best-effort, like everything here
        url = ""
    if url:
        return url
    from lib import services
    return services.get("DISCORD_WEBHOOK_URL", settings)


def notification_enabled(kind: str) -> bool:
    """One of notify_on_draft / notify_on_approval_needed / notify_on_publish.

    Absent settings mean on, matching the engine's historical behaviour and
    the console form defaults."""
    settings = _first_site_settings() or {}
    group = settings.get("notifications")
    if isinstance(group, dict) and group.get(kind) is not None:
        return bool(group.get(kind))
    return True
