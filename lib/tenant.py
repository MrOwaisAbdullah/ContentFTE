"""Per-run tenant context (TEN-02).

Site identity used to be frozen at import: `SITE_BASE_URL/SITE_HOST/SITE_PREFIX` were module constants,
`DEFAULT_SITE_SLUG` was snapshotted, and every agent prompt had the host baked in by a module-level
`.replace("owaisabdullah.dev", SITE_HOST)`. One process could therefore only ever speak for one site, and a
stage "run for site X" silently ran for whatever the env said at import (ENG-05).

Now there is ONE place that answers "which site is this work for?":

    from lib import tenant
    with tenant.use_site("acme-blog"):          # REST/MCP stage runs, the scheduler, the CLI --site flag
        await handler()
    tenant.current().host                       # anywhere below, including inside agent tools

`current()` is a contextvar, so it follows asyncio tasks and is isolated between concurrent requests. Outside any
`use(...)` it is built from the environment AT CALL TIME (never at import), which is exactly the old behaviour for
an isolated one-site instance.

`TenantPrompt` is the agent-side half: an `instructions` callable the Agents SDK renders at the start of every run,
substituting the current site's host and (for brand-bearing agents) prepending that site's Brand DNA (PIPE-06).
"""
from __future__ import annotations

import contextvars
import os
import time
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from typing import Any, Dict, Iterator, Optional

DEFAULT_BASE = "https://owaisabdullah.dev"
DEFAULT_SLUG = "owaisabdullah-dev"
# The host the prompt templates are written against; rendered to the current site's host.
TEMPLATE_HOST = "owaisabdullah.dev"
TEMPLATE_PERSONA = "Owais Abdullah"
DEFAULT_SPREADSHEET = "ContentSpark"
DEFAULT_KEYWORDS_SPREADSHEET = "ContentSpark_Keywords"


@dataclass(frozen=True)
class TenantContext:
    slug: str
    base_url: str
    search_console_site_url: str = ""
    author_profile_api_url: str = ""
    spreadsheet: str = DEFAULT_SPREADSHEET
    keywords_spreadsheet: str = DEFAULT_KEYWORDS_SPREADSHEET
    site_id: Optional[int] = None
    settings: Dict[str, Any] = field(default_factory=dict, compare=False, hash=False)

    @property
    def host(self) -> str:
        return self.base_url.split("//", 1)[-1].split("/", 1)[0]

    @property
    def prefix(self) -> str:
        """Blog post URL prefix, e.g. https://example.com/blog/."""
        return f"{self.base_url}/blog/"

    @property
    def site_url(self) -> str:
        return f"{self.base_url}/"

    @property
    def search_console_property(self) -> str:
        return self.search_console_site_url or self.site_url


_current: contextvars.ContextVar[Optional[TenantContext]] = contextvars.ContextVar("contentfte_tenant", default=None)


def default_slug() -> str:
    return (os.environ.get("DEFAULT_SITE_SLUG") or DEFAULT_SLUG).strip()


def from_env() -> TenantContext:
    """The instance's own site, from the environment as it is NOW."""
    base = (os.environ.get("SITE_BASE_URL") or DEFAULT_BASE).strip().rstrip("/")
    return TenantContext(
        slug=default_slug(),
        base_url=base,
        search_console_site_url=(os.environ.get("SEARCH_CONSOLE_SITE_URL") or "").strip(),
        author_profile_api_url=(os.environ.get("AUTHOR_PROFILE_API_URL") or f"{base}/api/profile").strip(),
        spreadsheet=(os.environ.get("SHEETS_SPREADSHEET") or DEFAULT_SPREADSHEET).strip(),
        keywords_spreadsheet=(os.environ.get("SHEETS_KEYWORDS_SPREADSHEET") or DEFAULT_KEYWORDS_SPREADSHEET).strip(),
    )


def current() -> TenantContext:
    """The tenant this work is for: the innermost `use(...)`, else the instance's env-configured site."""
    ctx = _current.get()
    return ctx if ctx is not None else from_env()


def is_scoped() -> bool:
    """True inside an explicit `use(...)` (a per-site run), False on the env default."""
    return _current.get() is not None


@contextmanager
def use(ctx: TenantContext) -> Iterator[TenantContext]:
    token = _current.set(ctx)
    try:
        yield ctx
    finally:
        _current.reset(token)


class UnknownSite(LookupError):
    pass


def for_site(slug: str) -> TenantContext:
    """Build the context for a stored site. Raises UnknownSite when the slug is not in the database.

    Identity comes from the Site row: `base_url`, `settings.indexing.search_console_property`,
    `settings.sheets.{spreadsheet,keywords_spreadsheet}`. A value the row lacks falls back to the env ONLY for the
    instance's own default site; for any other site in shared mode there is no env fallback (that would be the
    other tenant's identity)."""
    from sqlalchemy import select

    from lib.db import Site, get_session, init_db
    from lib.site_env import is_shared_mode

    slug = (slug or "").strip()
    init_db()
    s = get_session()
    try:
        site = s.execute(select(Site).where(Site.slug == slug)).scalar_one_or_none()
        if site is None:
            raise UnknownSite(f"site '{slug}' not found")
        from lib import engines
        settings = engines.layered(dict(site.settings or {}))
        site_id, base = site.id, (site.base_url or "").strip().rstrip("/")
    finally:
        s.close()

    env = from_env()
    may_inherit_env = slug == env.slug or not is_shared_mode()
    sheets = settings.get("sheets") if isinstance(settings.get("sheets"), dict) else {}
    indexing = settings.get("indexing") if isinstance(settings.get("indexing"), dict) else {}
    if not base:
        base = env.base_url if may_inherit_env else ""
    sc = str(indexing.get("search_console_property") or "").strip()
    if not sc and slug == env.slug:
        sc = env.search_console_site_url
    return TenantContext(
        slug=slug,
        base_url=base,
        search_console_site_url=sc,
        author_profile_api_url=(env.author_profile_api_url if slug == env.slug else (f"{base}/api/profile" if base else "")),
        spreadsheet=str(sheets.get("spreadsheet") or (env.spreadsheet if may_inherit_env else "")).strip(),
        keywords_spreadsheet=str(sheets.get("keywords_spreadsheet")
                                 or (env.keywords_spreadsheet if may_inherit_env else "")).strip(),
        site_id=site_id,
        settings=settings,
    )


@contextmanager
def use_site(slug: str = "") -> Iterator[TenantContext]:
    """`use(for_site(slug))`; an empty slug keeps the current context (the env default when unscoped)."""
    if not (slug or "").strip():
        yield current()
        return
    with use(for_site(slug)) as ctx:
        yield ctx


# --- Brand DNA per tenant (PIPE-06) ----------------------------------------------------------------------------
_BRAND_TTL = 60.0
_brand_cache: Dict[tuple, tuple] = {}


def brand_profile(ctx: Optional[TenantContext] = None) -> Optional[dict]:
    """The stored Brand DNA profile of the tenant's site, or None (no site row / no profile / database problem).
    Cached for a minute per (database, site) so rendering a prompt never costs a query per agent turn."""
    ctx = ctx or current()
    key = (os.environ.get("DATABASE_URL") or "", ctx.slug)
    hit = _brand_cache.get(key)
    now = time.monotonic()
    if hit and now - hit[0] < _BRAND_TTL:
        return hit[1]
    profile: Optional[dict] = None
    try:
        from sqlalchemy import select

        from lib.brand_dna import load_profile
        from lib.db import BrandProfile, Site, get_session, init_db

        init_db()
        s = get_session()
        try:
            site = s.execute(select(Site).where(Site.slug == ctx.slug)).scalar_one_or_none()
            if site is not None and s.execute(
                    select(BrandProfile.id).where(BrandProfile.site_id == site.id).limit(1)).first():
                profile = load_profile(s, site.id)
        finally:
            s.close()
    except Exception:  # noqa: BLE001 - a prompt must render even when the database is down
        profile = None
    _brand_cache[key] = (now, profile)
    return profile


_persona_cache: Dict[tuple, tuple] = {}


def persona_name(ctx: Optional[TenantContext] = None) -> str:
    """Whose voice the prompts speak in (PIPE-20): the site's Brand DNA brand_name/name, else the site row's
    name, else - only for the site the templates were written for - TEMPLATE_PERSONA, else the site's host."""
    ctx = ctx or current()
    profile = brand_profile(ctx) or {}
    for key in ("brand_name", "name"):
        val = profile.get(key) if isinstance(profile, dict) else None
        if isinstance(val, str) and val.strip():
            return val.strip()
    key = (os.environ.get("DATABASE_URL") or "", ctx.slug)
    hit = _persona_cache.get(key)
    now = time.monotonic()
    if hit and now - hit[0] < _BRAND_TTL:
        site_name = hit[1]
    else:
        site_name = ""
        try:
            from sqlalchemy import select

            from lib.db import Site, get_session, init_db

            init_db()
            s = get_session()
            try:
                site_name = s.execute(select(Site.name).where(Site.slug == ctx.slug)).scalar_one_or_none() or ""
            finally:
                s.close()
        except Exception:  # noqa: BLE001
            site_name = ""
        _persona_cache[key] = (now, site_name)
    if site_name.strip():
        return site_name.strip()
    if ctx.host in ("", TEMPLATE_HOST):
        return TEMPLATE_PERSONA
    return ctx.host


def clear_brand_cache() -> None:
    _brand_cache.clear()
    _persona_cache.clear()


class TenantPrompt:
    """Agent `instructions` that render per run for the current tenant.

    `template` is written against TEMPLATE_HOST; rendering swaps in the current site's host. With `brand=True`
    the current site's Brand DNA block is prepended (no stored profile -> no block). `str(prompt)` renders for
    the current tenant too, so code and tests that read an agent's instructions as text keep working."""

    def __init__(self, template: str, *, brand: bool = False):
        self.template = template
        self.brand = brand

    def render(self, ctx: Optional[TenantContext] = None) -> str:
        ctx = ctx or current()
        text = self.template
        if ctx.host and ctx.host != TEMPLATE_HOST:
            text = text.replace(TEMPLATE_HOST, ctx.host)
            # Another site's prompts must not speak in the template author's name (PIPE-20).
            if TEMPLATE_PERSONA in text:
                text = text.replace(TEMPLATE_PERSONA, persona_name(ctx))
        if self.brand:
            profile = brand_profile(ctx)
            if profile:
                from lib.brand_dna import inject_into_system_prompt
                text = inject_into_system_prompt(text, profile)
        return text

    # Agents SDK: instructions(run_context, agent) -> str
    def __call__(self, run_context, agent) -> str:  # noqa: ARG002 - signature fixed by the SDK
        return self.render()

    def __str__(self) -> str:
        return self.render()

    def __contains__(self, item: str) -> bool:
        return item in self.render()

    def __len__(self) -> int:
        return len(self.render())

    def __getattr__(self, name: str):
        # Read-only string API (lower, count, startswith, find, ...) on the rendered text, so code that treats an
        # agent's instructions as text keeps working. Private/dunder names are not forwarded.
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self.render(), name)

    def __repr__(self) -> str:
        return f"TenantPrompt(brand={self.brand}, {len(self.template)} chars)"


def with_overrides(ctx: TenantContext, **kw: Any) -> TenantContext:
    return replace(ctx, **kw)
