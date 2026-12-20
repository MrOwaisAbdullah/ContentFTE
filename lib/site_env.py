"""Per-instance site identity + tenancy mode.

Spec: docs/spec-site2-postgres-frontend.md (deployment modes: isolated vs shared).

All defaults equal site #1 (owaisabdullah.dev) so existing behavior is
unchanged until an env var says otherwise. Import-time constants follow the
codebase style (module-level env snapshot); tenancy mode is a call-time read
so tests and long-lived processes can flip it per call site.
"""
import os



def tenancy_mode() -> str:
    """`isolated` (own DB/process/env) or `shared` (platform DB, SaaS tenant)."""
    return (os.environ.get("TENANCY_MODE") or "isolated").strip().lower()


def is_shared_mode() -> bool:
    return tenancy_mode() == "shared"


def sheets_enabled() -> bool:
    """Google Sheets on/off for THIS instance (spec §3b, default on).

    Site #1 keeps Sheets as its operator queue (dual-write mirror to
    Postgres). An isolated Postgres-only instance sets SHEETS_ENABLED=0:
    every sheet choke point (tools/sheet_tool.get_gspread_client) then
    fails loudly with a clear message instead of a cryptic missing-
    credentials error, and the SDK/service path -- which is already
    Postgres-native -- is the pipeline. Call-time read so tests and
    long-lived processes can flip it."""
    return (os.environ.get("SHEETS_ENABLED", "1").strip().lower()
            not in ("0", "false", "no", "off"))


# --- Site identity: read from the CURRENT tenant at call time (TEN-02) ------------------------------------------
# These used to be module constants snapshotted at import, which pinned a process to one site and made per-site
# runs impossible. Call the functions; the old constant names still resolve (live) via module __getattr__ for
# `site_env.SITE_HOST`-style attribute access, but `from lib.site_env import SITE_HOST` would snapshot again, so
# engine code must use the functions.
def site_base_url() -> str:
    from lib.tenant import current
    return current().base_url


def site_host() -> str:
    from lib.tenant import current
    return current().host


def site_prefix() -> str:
    from lib.tenant import current
    return current().prefix


def site_url() -> str:
    from lib.tenant import current
    return current().site_url


def search_console_site_url() -> str:
    """Search Console properties include the trailing slash; a domain property ("sc-domain:...") can be set
    per site (settings.indexing.search_console_property) or with SEARCH_CONSOLE_SITE_URL."""
    from lib.tenant import current
    return current().search_console_property


def author_profile_api_url() -> str:
    from lib.tenant import current
    return current().author_profile_api_url


_LIVE = {
    "SITE_BASE_URL": site_base_url,
    "SITE_HOST": site_host,
    "SITE_PREFIX": site_prefix,
    "SITE_URL": site_url,
    "SEARCH_CONSOLE_SITE_URL": search_console_site_url,
    "AUTHOR_PROFILE_API_URL": author_profile_api_url,
}


def __getattr__(name: str):
    fn = _LIVE.get(name)
    if fn is None:
        raise AttributeError(f"module 'lib.site_env' has no attribute {name!r}")
    return fn()


def approval_channel_ids() -> list:
    """Discord approval channels this instance serves.

    DISCORD_APPROVAL_CHANNEL_IDS (comma-separated) wins; the legacy single
    DISCORD_APPROVAL_CHANNEL_ID still works. One bot token hosts ONE gateway
    process (Discord forbids two sessions per token), but that process may
    serve several channels -- e.g. one channel per tenant server after the
    shared bot is invited there.
    """
    raw = (os.environ.get("DISCORD_APPROVAL_CHANNEL_IDS", "").strip()
           or os.environ.get("DISCORD_APPROVAL_CHANNEL_ID", "").strip())
    ids = []
    for part in raw.split(","):
        part = part.strip()
        if part.isdigit():
            ids.append(int(part))
    return ids
