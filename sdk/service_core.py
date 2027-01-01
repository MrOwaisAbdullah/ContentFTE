"""Shared helpers for the sdk.service split (ENG-22: split out of sdk/service.py).

Small pure/tenancy helpers every operation module depends on: error/doc shapes, serialization,
budget guards, content checks, WP credential resolution and the per-article tenant decorator.
Re-exported from sdk.service so existing imports keep working.
"""
from __future__ import annotations

import contextlib
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from slugify import slugify
from sqlalchemy import func, select

from lib import secretbox
from lib.db import Article, Article as ArticleModel, AuditLog, CostLedger, Site, get_session, init_db

logger = logging.getLogger(__name__)


# Shared service helpers, resolved at call time so importing this module first never creates an import cycle.
def _svc():
    """The public `sdk.service` module; lookup attributes on it at call time so monkeypatching
    `sdk.service.<name>` (the documented seam used by tests) still takes effect."""
    from sdk import service
    return service


logger = logging.getLogger(__name__)



def _err(message: str, nxt: str = "") -> dict:
    return {"error": message, **({"next": nxt} if nxt else {})}



def _resolve_slug(art: ArticleModel) -> str:
    """Article slug, derived from the title when the row never got one."""
    existing = (art.slug or "").strip()
    if existing:
        return existing
    return slugify(art.title or "")[:80] or "untitled"



def delivery_state(art: ArticleModel) -> str:
    """What really happened to a published article: `live`, `draft` (waiting in WordPress), or `failed` (never
    reached the site). Empty for an article that is not published. The status alone cannot tell these apart: it
    says that a person decided to publish, whatever the site did with the post."""
    if art.status != "published":
        return ""
    meta = art.meta if isinstance(art.meta, dict) else {}
    if meta.get("wp_error") and art.published_at is None:
        return "failed"
    if meta.get("wp_post_id") and (art.published_at is None
                                   or str(meta.get("wp_status") or "publish") != "publish"):
        return "draft"
    return "live"



def _parse_faqs(raw: Any) -> list[dict] | None:
    """`meta.faqs` arrives as a JSON string (sheet mirror) or an already-decoded
    list; normalize to [{question, answer}, ...] or None. Never raises."""
    if not raw:
        return None
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (ValueError, TypeError):
            return None
    if not isinstance(raw, list):
        return None
    items = [f for f in raw if isinstance(f, dict) and f.get("question") and f.get("answer")]
    return items or None



def _iso(dt: Any) -> str | None:
    """ISO-8601 with an explicit offset. Every stored timestamp is UTC, but SQLite hands back
    NAIVE datetimes (Postgres hands back aware ones), so the same row used to serialize as
    '...T17:30:50' on one backend and '...T17:30:50+00:00' on the other -- and structured data
    (datePublished/dateModified) needs the offset."""
    if not dt:
        return None
    if isinstance(dt, datetime) and dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()



def _modified_iso(art: ArticleModel) -> str | None:
    """`dateModified` for structured data: the last SUBSTANTIVE edit (meta.modified_at), never
    earlier than the publish date. It used to be the publish date itself, so freshness was never
    signalled; and it is only bumped for real content changes (lib/freshness.py)."""
    from lib import freshness
    return freshness.effective_modified(art.meta, _iso(art.published_at), _iso(art.created_at))



def _schema_extra(art: ArticleModel, meta: dict, brief: dict) -> dict:
    """Optional Article JSON-LD enrichment from REAL data only: the site's configured author and
    publisher (Site.settings["identity"]), the brief's description/keywords, the word count and a
    remote featured-image URL when one is recorded. Missing pieces are omitted, never invented."""
    from lib import geo
    site = art.site
    ident = geo.identity_from_settings(
        site.settings if site else None, site.name if site else "",
        (site.base_url if site else "") or "")
    image = None
    rows = meta.get("images") if isinstance(meta.get("images"), list) else []
    remote = [r for r in rows if isinstance(r, dict)
              and str(r.get("url") or "").startswith(("http://", "https://"))]
    chosen = next((r for r in remote if str(r.get("slot") or "").lower() == "featured"), None) \
        or (remote[0] if remote else None)
    if chosen is not None:
        image = {"url": chosen["url"],
                 "caption": str(chosen.get("alt") or chosen.get("alt_text") or "")}
        for dim in ("width", "height"):
            try:
                if chosen.get(dim) and int(chosen[dim]) > 0:
                    image[dim] = int(chosen[dim])
            except (TypeError, ValueError):
                pass
    kws = [_focus_keyphrase(meta, brief)] + [
        k.strip() for k in str(brief.get("secondary_keywords") or "").replace(";", ",").split(",")
        if k.strip()]
    return {
        "author": ident["author"],
        "publisher": ident["publisher"],
        "image": image,
        "description": str(brief.get("description") or meta.get("summary") or ""),
        "keywords": [k for k in kws if k],
        "word_count": len((art.content_md or "").split()) or None,
    }



def _cost_map(s, article_ids: list[int]) -> dict[int, float]:
    """Per-article spend, derived from cost_ledger with one grouped SUM —
    articles no longer denormalize a cost_usd copy."""
    if not article_ids:
        return {}
    rows = s.execute(
        select(CostLedger.article_id, func.sum(CostLedger.amount_usd))
        .where(CostLedger.article_id.in_(article_ids))
        .group_by(CostLedger.article_id)
    ).all()
    return {int(i): float(t or 0.0) for i, t in rows}



def _site_by_slug(s, slug: str) -> Site | None:
    return s.execute(select(Site).where(Site.slug == slug)).scalar_one_or_none()



def init() -> None:
    init_db()



def _scope_site(s, site_slug: str, *, require_in_shared: bool = False):
    """Resolve an optional site filter -> (site | None, error | None).

    The old pattern was `site = lookup(slug) if slug else None` followed by "filter only if site is
    not None" -- so a MISTYPED slug, or no slug at all, silently returned every tenant's rows (plan
    ENG-08). Now:
      * a slug that doesn't exist is an error, never a wider query;
      * with `require_in_shared`, an empty slug on an engine that serves several sites
        (TENANCY_MODE=shared) is an error too -- tenant content must always be asked for by site;
      * an empty slug on a single-site engine still means "this instance's site(s)"."""
    from lib.site_env import is_shared_mode
    slug = (site_slug or "").strip()
    if slug:
        site = _site_by_slug(s, slug)
        if site is None:
            return None, _err(f"site '{slug}' not found", "run list_sites for valid slugs")
        return site, None
    if require_in_shared and is_shared_mode():
        return None, _err("site_slug is required: this engine serves several sites",
                          "pass the site's slug")
    return None, None



def _site_cost_filter(site_id: int):
    """CostLedger rows that belong to a site: recorded against it, or against one of its articles."""
    return (CostLedger.site_id == site_id) | (
        CostLedger.article_id.in_(select(Article.id).where(Article.site_id == site_id)))



def _month_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now(timezone.utc)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)



def site_month_spend(s, site_id: int) -> float:
    """Month-to-date USD spent by one site (every cost row except the `total` roll-ups)."""
    q = (select(func.coalesce(func.sum(CostLedger.amount_usd), 0.0))
         .where(CostLedger.kind != "total", CostLedger.created_at >= _month_start())
         .where(_site_cost_filter(site_id)))
    return float(s.scalar(q) or 0.0)



def default_site_cap_usd() -> float:
    """TEN-09 (decided: pooled paid provider keys + per-tenant caps): on a shared engine every site spends the
    same pooled keys, so a site with no cap of its own gets SITE_DEFAULT_MONTHLY_USD (default 20). An explicit
    0 on the site still means "no cap"; a single-site / isolated instance keeps no default cap."""
    from lib.site_env import is_shared_mode
    if not is_shared_mode():
        return 0.0
    try:
        return max(0.0, float(os.environ.get("SITE_DEFAULT_MONTHLY_USD") or 20))
    except ValueError:
        return 20.0



def budget_status(s, site: Site) -> dict:
    """Spend vs the site's monthly cap (`Site.settings["budget"]["monthly_usd"]`; explicit 0 = no cap; unset =
    the pooled-key default on a shared engine, else no cap)."""
    from lib import engines
    raw = (engines.layered(site.settings).get("budget") or {}).get("monthly_usd")
    if raw in (None, ""):
        raw = default_site_cap_usd() or None
    try:
        cap = float(raw) if raw not in (None, "") else 0.0
    except (TypeError, ValueError):
        cap = 0.0
    spent = _svc().site_month_spend(s, site.id)
    return {"cap_usd": round(cap, 4) if cap > 0 else None, "mtd_usd": round(spent, 4),
            "remaining_usd": round(max(0.0, cap - spent), 4) if cap > 0 else None,
            "exceeded": bool(cap > 0 and spent >= cap)}



def _budget_block(s, art: ArticleModel) -> dict | None:
    """An error dict when this article's site has used up its monthly cap, else None. Called before
    every operation that spends money (LLM generation, image generation) so one client cannot run up
    the platform's bill (plan TEN-03). Publishing and reading are never blocked by it."""
    site = art.site
    if site is None:
        return None
    b = budget_status(s, site)
    if not b["exceeded"]:
        return None
    return {"error": (f"monthly spend cap reached for site '{site.slug}': ${b['mtd_usd']:.2f} of "
                      f"${b['cap_usd']:.2f} used this month"),
            "next": "raise settings.budget.monthly_usd for this site, or wait until next month",
            "code": "budget_exceeded", "budget": b}



def articles_this_month(s, site_id: int) -> int:
    """Distinct articles of a site that were written (generated) this calendar month. A deleted one still counts: its
    one remaining `article.generate` row has no article any more (delete_article)."""
    q = (select(func.count(func.distinct(func.coalesce(AuditLog.article_id, -AuditLog.id))))
         .where(AuditLog.site_id == site_id, AuditLog.action == "article.generate",
                AuditLog.created_at >= _month_start()))
    return int(s.scalar(q) or 0)



def usage_status(s, site: Site) -> dict:
    """The site's plan usage this month: articles written vs its limit (lib/limits.py)."""
    from lib import engines, limits
    eff = engines.layered(site.settings)
    limit = limits.articles_per_month(eff)
    used = articles_this_month(s, site.id)
    return {"articles_used": used, "articles_limit": limit or None,
            "articles_remaining": max(0, limit - used) if limit else None,
            "articles_exceeded": bool(limit and used >= limit),
            "requests_per_minute": limits.requests_per_minute(eff) or None}



def _article_limit_block(s, art: ArticleModel) -> dict | None:
    """An error dict when this article's site has written its plan's articles for the month, else None. An article
    that was already written this month may be regenerated (it is already counted); only a NEW one is refused."""
    site = art.site
    if site is None:
        return None
    u = usage_status(s, site)
    if not u["articles_exceeded"]:
        return None
    already = s.scalar(select(func.count(AuditLog.id)).where(
        AuditLog.article_id == art.id, AuditLog.action == "article.generate",
        AuditLog.created_at >= _month_start()))
    if already:
        return None
    return {"error": (f"monthly article limit reached for site '{site.slug}': {u['articles_used']} of "
                      f"{u['articles_limit']} written this month"),
            "next": "raise settings.limits.articles_per_month for this site, or wait until next month",
            "code": "article_limit_reached", "usage": u}



_SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,62})$")



def valid_site_slug(slug: str) -> bool:
    """Lower-case letters, digits and hyphens, 1-63 chars, not starting with a hyphen. The slug is used in
    URLs, file names and cache keys, so anything else (spaces, slashes, unicode tricks) is refused (ENG-13)."""
    return bool(_SLUG_RE.match(slug or ""))



def _may_autocreate_site(slug: str) -> bool:
    """Submitting an article may create its site only for the instance's own default site, or when the
    operator opted in with SDK_AUTO_CREATE_SITES=1. Otherwise a typo ('blgo' for 'blog') silently created a
    phantom tenant and the article vanished from the real one."""
    from lib.store import default_site_slug
    if (os.environ.get("SDK_AUTO_CREATE_SITES") or "").strip().lower() in ("1", "true", "yes", "on"):
        return True
    return slug == default_site_slug()



def _focus_keyphrase(meta: dict, brief: dict) -> str:
    """Focus keyphrase for the SEO meta (Yoast/Rank Math): the submitted
    keyword first (what the page was written for), then the brief's."""
    for src in (brief, meta):
        val = str((src or {}).get("keyword") or "").strip()
        if val:
            return val
    return ""



def _content_sections(md: str) -> list[dict]:
    """`## ` sections of a draft: {index, heading, text}.

    `index` counts ALL H2 headings (1-based) so it lines up with
    wp_render.inject_inpost_images' heading-block anchors; trailing
    Sources/FAQ sections are excluded as image targets."""
    text = md or ""
    heads = list(re.finditer(r"^##[ \t]+(.+)$", text, re.M))
    out: list[dict] = []
    for pos, m in enumerate(heads):
        heading = m.group(1).strip()
        if re.match(r"(sources|frequently asked questions|faqs?)\b",
                    heading, re.I):
            continue
        end = heads[pos + 1].start() if pos + 1 < len(heads) else len(text)
        out.append({"index": pos + 1, "heading": heading,
                    "text": text[m.end():end].strip()})
    return out



def _clamp_limit(limit: Any, default: int = 100, hi: int = 500) -> int:
    """A usable page size. An unclamped `limit` was a footgun: a negative value means "no limit" on
    SQLite and a 500 on Postgres, and a huge one loads the whole table (plan ENG-17)."""
    try:
        n = int(limit)
    except (TypeError, ValueError):
        n = default
    return max(1, min(n, hi))



def _stale_year_re(now: datetime | None = None) -> "re.Pattern[str]":
    """Matches 'in <past year>' (2010 .. last year). The pattern used to be hard-coded to
    20(1\\d|2[0-5]), so from 2026 on it never flagged a stale 'in 2025'/'in 2026' again."""
    current = (now or datetime.now(timezone.utc)).year
    return re.compile(rf"\bin\s+(?:{'|'.join(str(y) for y in range(2010, current))})\b", re.I)



_SOURCED_RE = re.compile(r"https?://|\baccording to\b|\b(?:reported|report|filing|study|survey)\b", re.I)


def _stale_year_in(text: str) -> str:
    """The first sentence with a past year written as if it were now, or "". A sentence that names its source ('Jumia reported ... in 2025') is dating
    a fact, and changing the year there would make it false."""
    stale = _stale_year_re()
    return next((sentence.strip() for sentence in re.split(r"(?<=[.!?])\s+|\n+", text or "")
                 if stale.search(sentence) and not _SOURCED_RE.search(sentence)), "")


def _content_checks(*, content: str, title: str, summary: str,
                    faqs: list | None, brief: dict) -> dict:
    """Deterministic draft gate — every check is {pass, value, need}.

    Checks whose inputs are absent (no link candidates, no sources) pass
    fail-open so a sparse brief never dead-locks generation; only provable
    failures report. The word floor is intent-aware (`word_floor_for` —
    compact buyer-intent pages floor at their template's 400-500, flagship
    informational at 900) with `GEN_MIN_WORDS` as an operator override."""
    from lib import content_rules, own_links, structure
    from lib.brief_templates import faq_min_for, word_floor_for_brief
    from lib.seo_keywords import check_keywords, parse_keywords

    words = len((content or "").split())
    min_words = word_floor_for_brief(brief)
    md_links = re.findall(r"\[[^\]]*\]\(([^)\s]+)\)", content or "")
    site_base = str(brief.get("site_base_url") or "").rstrip("/")
    own_pages = {str(c.get("url") or "").rstrip("/") for c in (brief.get("internal_links") or []) if isinstance(c, dict)}
    own_hosts = content_rules.own_domains(site_base)
    internal = [l for l in md_links if (site_base and l.startswith(site_base)) or l.rstrip("/") in own_pages
                or any(own_links.host(l) == d or own_links.host(l).endswith("." + d) for d in own_hosts)]
    external = [l for l in md_links if l.startswith(("http://", "https://")) and l not in internal]
    checks: dict[str, dict] = {
        "words": {"pass": words >= min_words, "value": words, "need": min_words},
        **structure.checks(content, structure.of(brief)),
        # Asked for only when there are sources to list. Without them a writer fills the list with invented ones.
        "sources": {"pass": not brief.get("sources")
                    or bool(re.search(r"^##[ \t]+Sources\b", content or "", re.M | re.I))},
        "faqs": {"pass": len(faqs or []) >= faq_min_for(brief), "value": len(faqs or []),
                 "need": faq_min_for(brief)},
        "stale_year": {"pass": not _stale_year_re().search(title or "") and not _stale_year_in(content)},
        "summary": {"pass": 0 < len((summary or "").strip()) <= 160,
                    "value": len((summary or "").strip()), "need": 160},
    }
    candidates = brief.get("internal_links") or []
    if candidates:
        need = min(3, len(candidates))
        checks["internal_links"] = {"pass": len(internal) >= need,
                                    "value": len(internal), "need": need}
    if brief.get("sources"):
        checks["external_links"] = {"pass": len(external) >= 1,
                                    "value": len(external), "need": 1}
    # Operator-supplied SECONDARY keyword targets -- hard-gated. The primary
    # keyword is NOT gated here: it is the ledger topic and the prompts
    # already enforce it (H1, TL;DR, intro), so counting it would reject
    # drafts that legitimately use it once. Only the secondary targets are
    # new data with no other enforcement point.
    # Fail-open when the operator supplied none -- that is how the 2026-10-08
    # featured-image incident deadlocked a post, and it must not repeat here.
    kw = check_keywords(content, primary="", secondary=parse_keywords(
        str(brief.get("secondary_keywords") or ""))[0])
    if kw["checked"]:
        checks["keyword_usage"] = {
            "pass": kw["pass"],
            "value": [c["total"] for c in kw["counts"]],
            "need": [c["min_uses"] for c in kw["counts"]],
            "counts": kw["counts"],
            "missing": kw["missing"],
            "guidance": kw["guidance"],
        }
    return checks



def recheck_draft(meta: dict, *, content: str, title: str, site_base_url: str = "") -> dict:
    """`meta` with the draft checks saved at writing time measured again on the edited text.

    The checks block approval, so a problem fixed by hand must clear (and a new one must show). Only checks that
    were saved are repeated, against the need saved with them. An article without saved checks is returned as is."""
    generation = meta.get("generation") if isinstance(meta.get("generation"), dict) else {}
    stored = generation.get("checks")
    if not isinstance(stored, dict) or not stored:
        return meta

    def need(name: str) -> int:
        value = (stored.get(name) or {}).get("need")
        return value if isinstance(value, int) else 0

    brief = dict(meta["brief"]) if isinstance(meta.get("brief"), dict) else {}
    brief["site_base_url"] = str(brief.get("site_base_url") or site_base_url or "")
    brief["structure"] = generation.get("structure")            # the blocks this post was written with
    fresh = _content_checks(content=content, title=title, summary=str(meta.get("summary") or ""),
                            faqs=_parse_faqs(meta.get("faqs")),
                            brief={**brief, "min_words": need("words") or brief.get("min_words"),
                                   "internal_links": ["-"] * need("internal_links"),
                                   "sources": ["-"] if "external_links" in stored else []})
    for name in ("words", "faqs"):
        # 0 is an answer too: a post written with "no FAQs" must not need five of them after a hand edit
        if isinstance((stored.get(name) or {}).get("need"), int):
            fresh[name] = {**fresh[name], "need": need(name), "pass": fresh[name]["value"] >= need(name)}
    checks = {name: fresh.get(name, old) for name, old in stored.items()}
    return {**meta, "generation": {**generation, "checks": checks}}



def _checks_pass(checks: dict) -> bool:
    return all(bool(c.get("pass")) for c in (checks or {}).values())



def _merge_usage(base: dict, add: dict) -> dict:
    """Sum token usage across revise-loop attempts (models deduped)."""
    if not add:
        return base
    if not base:
        return dict(add)
    out = dict(base)
    for k in ("requests", "input_tokens", "output_tokens", "total_tokens"):
        out[k] = int(out.get(k) or 0) + int(add.get(k) or 0)
    models = list(out.get("models") or [])
    for m in (add.get("models") or []):
        if m not in models:
            models.append(m)
    if models:
        out["models"] = models
    return out



def _wp_config(site=None):
    """WordPress credentials for one site.

    Site.settings["wp"] = {"base_url", "username", "app_password"} wins;
    otherwise the process WP_* env (one WP per instance). Per-site
    resolution means a shared engine can never push site B's article into
    site A's WordPress — the highest-severity cross-instance bleed there
    is. Post-id-scoped ops (wp_post/_elementor_client) have no article to
    resolve from and stay env-based.

    Shared mode (TENANCY_MODE=shared, one process / many sites): there is no
    "the" WordPress for the process, so a site without its own settings["wp"]
    gets an EMPTY config (callers report "not configured") instead of silently
    publishing into whichever WP the process env names -- or, in site_health,
    sending that site's password to another tenant's host (plan TEN-01 / SEC-08)."""
    from lib.site_env import is_shared_mode
    from lib.wordpress import WPConfig

    settings = getattr(site, "settings", None)
    wp = settings.get("wp") if isinstance(settings, dict) else None
    if isinstance(wp, dict) and wp.get("base_url"):
        return WPConfig(base_url=str(wp.get("base_url") or "").rstrip("/"),
                        username=str(wp.get("username") or ""),
                        app_password=secretbox.secret_value(settings, "wp", "app_password"))
    if is_shared_mode():
        return WPConfig(base_url="", username="", app_password="")
    return WPConfig.from_env()



def _article_site_slug(article_id) -> str:
    try:
        init_db()
        s = get_session()
        try:
            row = s.execute(select(Site.slug).join(ArticleModel, ArticleModel.site_id == Site.id)
                            .where(ArticleModel.id == int(article_id))).first()
            return row[0] if row else ""
        finally:
            s.close()
    except Exception:  # noqa: BLE001 - scoping is best-effort; the call itself reports a missing article
        return ""



def _article_tenant(fn):
    """Run an article operation inside its OWN site's TenantContext (TEN-02 / PIPE-06): the agents' prompts render
    that site's host and Brand DNA, image prompts and internal-link prefixes use its identity. Before, an SDK
    generation for site B ran with whichever site the process env named."""
    import functools
    import inspect as _inspect

    from lib import tenant as _tenant

    def _scope(article_id):
        slug = _article_site_slug(article_id)
        if not slug:
            return contextlib.nullcontext()
        try:
            return _tenant.use(_tenant.for_site(slug))
        except Exception:  # noqa: BLE001
            return contextlib.nullcontext()

    if _inspect.iscoroutinefunction(fn):
        @functools.wraps(fn)
        async def _async(article_id, *a, **kw):
            with _scope(article_id):
                return await fn(article_id, *a, **kw)
        return _async

    @functools.wraps(fn)
    def _sync(article_id, *a, **kw):
        with _scope(article_id):
            return fn(article_id, *a, **kw)
    return _sync



_META_FIELD_LIMITS = {"title": 300, "slug": 200, "focus_keyword": 200, "summary": 2000, "tldr": 1500}



def _featured_image_ref(meta: dict) -> dict | None:
    """The article's featured image as {url, alt, width, height} for the delivery payload - only an image that
    already has a public http(s) URL (a local staging path is not something a remote site can load)."""
    rows = meta.get("images") if isinstance(meta, dict) else None
    if not isinstance(rows, list):
        return None
    for row in rows:
        if not isinstance(row, dict) or str(row.get("slot") or "").strip().lower() == "inpost":
            continue
        url = str(row.get("url") or row.get("image_url") or "").strip()
        if url.startswith(("http://", "https://")):
            ref = {"url": url, "alt": str(row.get("alt") or row.get("alt_text") or "").strip()}
            for k in ("width", "height"):
                try:
                    if row.get(k):
                        ref[k] = int(row[k])
                except (TypeError, ValueError):
                    pass
            return ref
    return None



def publish_requires_content() -> bool:
    """PUBLISH_REQUIRE_CONTENT=0 lets an article with an empty body be published (default: refused). Only
    meant for test fixtures that exercise the status lifecycle without writing a body."""
    return os.environ.get("PUBLISH_REQUIRE_CONTENT", "1").strip().lower() not in ("0", "off", "false", "no")



def _int_setting(value: Any, *, default: int, lo: int, hi: int) -> int:
    """A numeric setting from `Site.settings` (a free-form JSON blob an operator or a client edits), as an int
    in [lo, hi]. A string like "abc", null or a nested object used to raise ValueError/TypeError inside
    `get_site_cadence_status`, which the console, publish and the scheduler all call - one bad value took the
    whole site's pages down (ENG-17)."""
    try:
        n = int(float(str(value).strip())) if value not in (None, "", False) else default
    except (TypeError, ValueError, OverflowError):
        return default
    return max(lo, min(hi, n))
