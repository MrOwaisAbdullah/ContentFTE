"""ContentFTE Phase 1 — Postgres (Neon) models + engine.

Spec: ContentFTE-Engine-Spec-v1 §5.16 (ledger), §5.1 (brand DNA),
§5.2 (audit), §5.10-6 (cost ledger), §5.14 (SEO cache).

Additive only — does NOT touch the model router / fallback chain
(blog_agent/custom_runner.py). Sheets stay the live store until the
cutover commit; this module is the new source of truth going forward.

Usage:
    DATABASE_URL=postgresql+psycopg://user:pass@host/db  (Neon)
    DATABASE_URL unset -> local sqlite ./contentfte.db (dev/test)
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
    create_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker
from sqlalchemy.types import TypeDecorator


def database_url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if url:
        return url
    return "sqlite:///./contentfte.db"


def describe_database() -> str:
    """Human-readable, credential-free description of the configured database,
    for error messages ("which DB did this job actually connect to?")."""
    raw = os.environ.get("DATABASE_URL", "").strip()
    if not raw:
        return ("DATABASE_URL is not set, so this process used the local sqlite "
                "file ./contentfte.db (empty on a CI runner)")
    try:
        from sqlalchemy.engine import make_url
        u = make_url(raw)
        where = u.host or (u.database or "local file")
        db = f"/{u.database}" if u.host and u.database else ""
        return f"{u.get_backend_name()} database at {where}{db}"
    except Exception:
        return "a database from DATABASE_URL (unparseable URL)"


class Base(DeclarativeBase):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """Always return timezone-aware UTC datetimes, even on SQLite (ENG-15).

    SQLite has no native timestamp type and returns naive values; without
    this the same column yields aware datetimes on Postgres and naive ones
    on SQLite, so API responses and comparisons differ by backend.
    """
    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class Site(Base):
    __tablename__ = "sites"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    site_type: Mapped[str] = mapped_column(String(40), default="custom")  # wordpress|custom|sanity
    base_url: Mapped[str] = mapped_column(String(500), default="")
    api_key: Mapped[str] = mapped_column(String(120), default="")
    # publish_mode (draft|auto) rides in settings — the column was always
    # the default value; nothing ever wrote it.
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)


class BrandProfile(Base):
    """§5.1 Brand DNA — versioned per site, auto-loaded at prompt level."""

    __tablename__ = "brand_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    profile: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)

    site: Mapped[Site] = relationship()


class KeywordLedger(Base):
    """§5.16 site keyword ledger (campaign memory).

    Deliberately lean: intent/volume/difficulty/priority_score/status are
    the queryable filter+sort dimensions the queue and brief pipeline run
    on; everything else the research sheet carried rides in
    research_snapshot (JSON). cluster_id/target_url were never written and
    are gone."""

    __tablename__ = "keyword_ledger"
    __table_args__ = (
        UniqueConstraint("site_id", "keyword", name="uq_site_keyword"),
        Index("ix_kw_site_status", "site_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False)
    keyword: Mapped[str] = mapped_column(String(300), nullable=False)
    intent: Mapped[str] = mapped_column(String(40), default="informational")
    volume: Mapped[int] = mapped_column(Integer, default=0)
    difficulty: Mapped[float] = mapped_column(Float, default=0.0)
    priority_score: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(30), default="researched")
    research_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    added_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)
    review_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    cluster_id: Mapped[str] = mapped_column(String(120), default="")
    target_url: Mapped[str] = mapped_column(String(500), default="")

    site: Mapped[Site] = relationship()


class Article(Base):
    """One generated post. Lean by design: eval detail rides in
    meta["scores"], the live URL in meta["published_url"], and per-post
    spend is derived from cost_ledger (never denormalized here).
    content_html was never written (render happens at serve time) and
    cost_usd duplicated the cost_ledger sum — both gone."""

    __tablename__ = "articles"
    __table_args__ = (
        Index("ix_articles_site_status", "site_id", "status"),
        # One article per (site, keyword): two concurrent submits of the same keyword both passed the
        # check-then-insert and created duplicates (ENG-12). Partial, because articles without a keyword
        # (hand-written, imported) are allowed in any number. Existing databases get it from migration 0002.
        Index("uq_articles_site_keyword", "site_id", "keyword_id", unique=True,
              sqlite_where=text("keyword_id IS NOT NULL"), postgresql_where=text("keyword_id IS NOT NULL")),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False)
    keyword_id: Mapped[int | None] = mapped_column(ForeignKey("keyword_ledger.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(500), default="")
    slug: Mapped[str] = mapped_column(String(300), default="")
    status: Mapped[str] = mapped_column(String(30), default="drafted")
    content_md: Mapped[str] = mapped_column(Text, default="")
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    scores: Mapped[dict] = mapped_column(JSON, default=dict)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    content_html: Mapped[str] = mapped_column(Text, default="")

    site: Mapped[Site] = relationship()


class CostLedger(Base):
    """§5.10-6 per-post cost ledger (LLM + images + data).

    The single source of truth for spend — articles no longer denormalize
    a cost_usd copy; payloads derive it with one grouped SUM."""

    __tablename__ = "cost_ledger"
    __table_args__ = (
        Index("ix_cost_article", "article_id"),
        Index("ix_cost_site", "site_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Empty once the article was deleted: the money is still spent, and the month's budget counts it.
    article_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id"), nullable=True)
    site_id: Mapped[int | None] = mapped_column(ForeignKey("sites.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)  # llm|image|data|total
    amount_usd: Mapped[float] = mapped_column(Float, default=0.0)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)

    site: Mapped[Site | None] = relationship()


class AuditLog(Base):
    """§5.2 every publish decision writes an audit row.

    History only grows — indexed on the filters the Logs screen and the
    ops queries actually use (action, article, site)."""

    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_action", "action"),
        Index("ix_audit_article", "article_id"),
        Index("ix_audit_site", "site_id"),
        Index("ix_audit_created", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id"), nullable=True)
    site_id: Mapped[int | None] = mapped_column(ForeignKey("sites.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)


class SeoCache(Base):
    """§5.14 30-day cache per keyword per provider."""

    __tablename__ = "seo_cache"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    keyword: Mapped[str] = mapped_column(String(300), nullable=False)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)


class ShareOfVoice(Base):
    """§5.8 / §24 monthly AI share-of-voice log.

    One row per (site, month, platform, prompt): whether the brand was cited
    in the answer. Aggregated into share-of-voice % per month — the Factory
    retainer report's proof metric."""

    __tablename__ = "share_of_voice"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False)
    month: Mapped[str] = mapped_column(String(7), nullable=False)  # "YYYY-MM"
    platform: Mapped[str] = mapped_column(String(40), nullable=False)
    prompt: Mapped[str] = mapped_column(String(500), nullable=False)
    cited: Mapped[bool] = mapped_column(Boolean, default=False)
    position: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Competitor names the answer mentioned (migration 0003); persisted so a
    # later load_summary call does not silently lose the share-of-voice data.
    competitors: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)

    site: Mapped[Site] = relationship()


class TavilyUsage(Base):
    """§5.10-7 Tavily metering per site per month.

    Guards against publishing under-researched content: when a site's monthly
    Tavily budget is exhausted, research tools pause-and-flag rather than
    silently degrade."""

    __tablename__ = "tavily_usage"
    __table_args__ = (UniqueConstraint("site_id", "month", name="uq_site_tavily_month"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False)
    month: Mapped[str] = mapped_column(String(7), nullable=False)  # "YYYY-MM"
    calls: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)

    site: Mapped[Site] = relationship()


class ApiKey(Base):
    """A per-site API key (plan SEC-03). The plaintext is shown ONCE at creation and never stored:
    only its SHA-256 (`key_hash`, unique + indexed — keys are 256-bit random, so a plain hash is
    sufficient and lets the lookup be a single indexed equality) and a short `prefix` for
    identification in listings. `scopes` is a JSON list drawn from
    read | write | approve | publish | admin. Revoked keys stay as rows for the audit trail."""

    __tablename__ = "api_keys"
    __table_args__ = (Index("ix_api_keys_site", "site_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    prefix: Mapped[str] = mapped_column(String(24), default="")
    label: Mapped[str] = mapped_column(String(120), default="")
    scopes: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)
    last_used_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    site: Mapped[Site] = relationship()


class DeliveryOutbox(Base):
    """A custom-site webhook delivery that did not succeed on the first try, kept for retry (lib/outbox.py)."""

    __tablename__ = "delivery_outbox"
    __table_args__ = (Index("ix_outbox_status_next", "status", "next_attempt_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False)
    article_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    delivery_id: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[str] = mapped_column(Text, default="")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(12), default="pending")      # pending | delivered | dead
    last_error: Mapped[str] = mapped_column(String(300), default="")
    next_attempt_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)
    delivered_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class EngineProfile(Base):
    """A named engine set up in the console (lib/engines.py): one kind, one set of keys and limits, and the sites
    assigned to it (`Site.settings["engine"]["slug"]`). All engines run inside the same engine process."""

    __tablename__ = "engine_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(63), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), default="own-keys")     # own-keys | saas
    # Same shape as Site.settings, so the same merge / encrypt / redact code applies: {"ai": {...}, "limits": {...},
    # "budget": {...}}. Secrets inside are Fernet-encrypted when SECRETS_KEY is set.
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)


class PlatformSetting(Base):
    """Engine-wide settings an operator edits in the console (lib/platform_settings.py): provider keys, the engine
    type, per-site default limits. One row per setting; secret values are Fernet-encrypted when SECRETS_KEY is set."""

    __tablename__ = "platform_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    value: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, onupdate=_now)


class Lease(Base):
    """A time-limited exclusive claim on a named operation ("publish:42"), shared by every worker process
    (lib/lease.py). The UNIQUE key is the lock; `expires_at` lets a crashed holder's claim lapse."""

    __tablename__ = "leases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    holder: Mapped[str] = mapped_column(String(80), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)


class IdempotencyRecord(Base):
    """A stored response for an Idempotency-Key, replayed for 24h by any worker (lib/lease.py)."""

    __tablename__ = "idempotency_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    response: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)


class BrainEntry(Base):
    """§5.x what the writer actually knows — real voice entries + auto-logged
    coverage history. Mirrors brain/*.md so the store is the source of truth
    (the markdown files remain the git-auditable artifact).

    `kind`: "voice" (owner-authored, first-person) or "coverage"
    (auto-logged factual record of an approved topic). `get_brain_notes`
    matches on tags/title.
    """

    __tablename__ = "brain_entries"
    __table_args__ = (Index("ix_brain_site_kind", "site_id", "kind"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    site_id: Mapped[int | None] = mapped_column(ForeignKey("sites.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String(20), default="voice")
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    content: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(40), default="manual")  # manual|auto_coverage|backfill
    article_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, onupdate=_now)

    site: Mapped[Site] = relationship()


class ConsoleUser(Base):
    """A console account owned by the engine (docs/auth-improvements-plan.md, migration 0005).

    Passwords are scrypt hashes (lib/accounts.py), never plaintext. `session_version` is carried in
    the v3 console session cookie; bumping it signs the user out everywhere within the console's
    30-second cache. `disabled` is the off switch that keeps the row (and its history) intact.
    """

    __tablename__ = "console_users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    email: Mapped[str | None] = mapped_column(String(254), unique=True, nullable=True)
    role: Mapped[str] = mapped_column(String(20), default="client", nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, default="", nullable=False)
    disabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    session_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)


class AuthToken(Base):
    """A single-use reset / invite token. Only the SHA-256 of the token is stored."""

    __tablename__ = "auth_tokens"
    __table_args__ = (Index("ix_auth_tokens_user_kind", "user_id", "kind"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("console_users.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # reset | invite
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)


class LoginEvent(Base):
    """One sign-in attempt (success or failure) for the Users page and the per-name lockout."""

    __tablename__ = "login_events"
    __table_args__ = (
        Index("ix_login_events_name_at", "name", "at"),
        Index("ix_login_events_at", "at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    ok: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ip: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    user_agent: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    reason: Mapped[str] = mapped_column(String(60), default="", nullable=False)
    at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, nullable=False)


class AssistantKey(Base):
    """A key for an outside assistant (Claude, ChatGPT, Gemini...), for one site or for all of them.

    Kept apart from `api_keys` on purpose: those open the REST API, these open only the assistant server
    (mcp_server/editor.py), which can research, brief, judge and correct a draft but never approve or publish.
    A key from one table means nothing to the other. Only the SHA-256 is stored; the plaintext is shown once."""

    __tablename__ = "assistant_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    site_id: Mapped[int | None] = mapped_column(ForeignKey("sites.id"), nullable=True)   # None = every site
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    prefix: Mapped[str] = mapped_column(String(24), default="")
    label: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)
    last_used_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class AssistantClient(Base):
    """An app that registered itself for sign-in (OAuth). Registering gives no access: a key must still be entered."""

    __tablename__ = "assistant_clients"

    client_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)


class AssistantToken(Base):
    """One step of an app's sign-in: `request` (waiting for the key), `code`, `access` or `refresh`. Hash only.
    Every row but `request` belongs to a key, and revoking that key ends all of them. `family` ties together the
    refresh tokens of one sign-in, so a stolen, reused one ends the whole sign-in."""

    __tablename__ = "assistant_tokens"
    __table_args__ = (Index("ix_assistant_tokens_key", "key_id"), Index("ix_assistant_tokens_family", "family"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    key_id: Mapped[int | None] = mapped_column(ForeignKey("assistant_keys.id"), nullable=True)
    client_id: Mapped[str] = mapped_column(String(80), default="")
    family: Mapped[str] = mapped_column(String(40), default="")
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)


class EngineJob(Base):
    """Work the assistant server asks the engine to do (lib/engine_jobs.py): `write` an article, make its `images`, or read
    `search` data. The assistant server faces the internet, so it holds no AI key, no Google login and no master key;
    it leaves a row here and the private engine does the work."""

    __tablename__ = "engine_jobs"
    __table_args__ = (Index("ix_engine_jobs_open", "claimed_at", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    ref: Mapped[str] = mapped_column(String(120), nullable=False)                         # article id or site slug
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)
    claimed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    done_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    error: Mapped[str] = mapped_column(String(300), default="")


class ReviewFeedback(Base):
    """§5.x raw approve/reject log with notes — the self-learning input.

    Every approve/disapprove decision (console, Discord, agent) writes one row
    carrying the operator's note/reason, so `mine_feedback` can propose brain
    entries from recurring patterns. Mirrors the legacy `review`/`review_feedback_log`
    worksheet; the sheet stays a parallel artifact until the bot migrates.
    """

    __tablename__ = "review_feedback"
    __table_args__ = (Index("ix_review_site_status", "site_id", "status"),
                      Index("ix_review_decided", "decided_at"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    site_id: Mapped[int | None] = mapped_column(ForeignKey("sites.id"), nullable=True)
    article_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(500), default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # approved|rejected|needs_review
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    decided_by: Mapped[str] = mapped_column(String(120), default="console")
    decided_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)

    site: Mapped[Site] = relationship()


_engine = None
_SessionLocal = None


def get_engine():
    global _engine
    if _engine is None:
        url = database_url()
        is_sqlite = url.startswith("sqlite")
        # `timeout` = how long a writer waits for the lock instead of failing at once with
        # "database is locked" (the REST API, MCP and the pipeline share one file in dev).
        connect_args = {"check_same_thread": False, "timeout": 30} if is_sqlite else {}
        _engine = create_engine(url, connect_args=connect_args, pool_pre_ping=True)
        if is_sqlite:
            _tune_sqlite(_engine)
    return _engine


def _tune_sqlite(engine) -> None:
    """A 30s busy timeout always (a writer waits for the lock instead of failing at once with "database is
    locked" when the API and a pipeline run share the file). WAL + NORMAL sync is OPT-IN with SQLITE_WAL=1:
    it lets readers and the writer overlap, but it leaves `-wal`/`-shm` files next to the database, and
    deleting just the `.db` file (a common dev reset) would then replay a stale WAL into the new one.
    Foreign keys stay as they were - turning them on would change delete semantics the code relies on."""
    from sqlalchemy import event

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_conn, _record):  # noqa: ANN001
        path = engine.url.database
        cur = dbapi_conn.cursor()
        try:
            cur.execute("PRAGMA busy_timeout=30000")
            wal = (os.environ.get("SQLITE_WAL") or "").strip().lower() in ("1", "true", "yes", "on")
            if wal and path and path != ":memory:":
                cur.execute("PRAGMA journal_mode=WAL")
                cur.execute("PRAGMA synchronous=NORMAL")
        finally:
            cur.close()


def get_session():
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(bind=get_engine(), expire_on_commit=False)
    return _SessionLocal()


def _schema_ready(eng) -> bool:
    """True when `init_db` already created the tables for THIS engine and they can still be there.

    A SQLite file that has been deleted underneath a running process (a dev wiping the database, or a
    test fixture removing its file and leaving the cached engine behind) invalidates the flag: SQLite
    quietly makes a new EMPTY file on the next connect, and "tables already created" would then be a lie
    that surfaces as `no such table`. The old every-call `create_all` self-healed this by accident."""
    if not getattr(eng, "_cfte_schema_ready", False):
        return False
    if eng.dialect.name == "sqlite":
        path = eng.url.database
        if path and path != ":memory:" and not os.path.exists(path):
            return False
    return True


def init_db() -> None:
    """Create missing tables (additive). Runs once per engine: it used to run `create_all` -- a dozen
    catalogue queries -- on EVERY service call, which on a remote Postgres (Neon) added a round-trip
    storm to each request (plan ENG-15). A new engine (restart, or a test that resets `_engine`)
    re-checks; there is still no Alembic, so column changes need the migration scripts."""
    eng = get_engine()
    if _schema_ready(eng):
        return
    Base.metadata.create_all(eng)
    if eng.dialect.name == "sqlite":
        with eng.connect() as conn:
            try:
                cols = [r[1] for r in conn.exec_driver_sql("PRAGMA table_info(cost_ledger)").fetchall()]
                if cols and "site_id" not in cols:
                    conn.exec_driver_sql("ALTER TABLE cost_ledger ADD COLUMN site_id INTEGER REFERENCES sites(id)")
                    conn.commit()
            except Exception:
                pass
    eng._cfte_schema_ready = True


from sqlalchemy import event as _sa_event  # noqa: E402


@_sa_event.listens_for(AuditLog, "before_insert")
def _stamp_actor(_mapper, _connection, target) -> None:
    """Every audit row records WHO did it (the API key that made the request) without each of the ~40 call
    sites having to remember to (OPS-01). A row that already names an actor keeps it; outside a request there
    is no actor and the payload is left alone."""
    from lib.actor import current_actor
    actor = current_actor()
    if not actor:
        return
    payload = dict(target.payload) if isinstance(target.payload, dict) else {}
    if "actor" not in payload:
        payload["actor"] = actor
        target.payload = payload


def explain_missing_site(session, site_slug: str = "") -> str:
    """Say WHY a job found no site. An empty database (typically a CI job whose
    DATABASE_URL secret is unset or points elsewhere) reads very differently
    from a mistyped slug, and the old "site 'default' not found" hid the
    difference."""
    from sqlalchemy import func, select
    total = session.execute(select(func.count(Site.id))).scalar() or 0
    where = describe_database()
    if total == 0:
        return (f"no sites exist in the database this job connected to ({where}). "
                "Check that the workflow's DATABASE_URL secret points at the engine's "
                "database - an unset secret falls back to an empty local sqlite file.")
    names = ", ".join(session.execute(select(Site.slug).order_by(Site.id)).scalars())
    if site_slug:
        return f"site '{site_slug}' not found in {where}; sites there: {names}"
    return f"no usable site found in {where}; sites there: {names}"
