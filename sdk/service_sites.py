"""Site CRUD, settings, cadence, health and discovery endpoints (ENG-22: split out of sdk/service.py)."""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from lib import secretbox
from lib.db import (ApiKey, Article, Article as ArticleModel, AssistantKey, AssistantToken, AuditLog, BrainEntry,
                    BrandProfile, CostLedger, EngineJob, KeywordLedger, ReviewFeedback, ShareOfVoice,
                    Site, TavilyUsage, get_session, init_db)
from lib.ledger import briefable_rows
from lib.secrets_redact import merge_settings, redact_settings

from sdk.service_articles import list_articles
from sdk.service_core import (
    _err,
    _svc,
    _int_setting,
    _iso,
    _resolve_slug,
    _site_by_slug,
    _wp_config,
    valid_site_slug,
)


def _site_row(r: Site) -> dict:
    # Secrets (WP application password, IndexNow/Bing keys, Discord webhook)
    # never leave the engine: this payload goes to every API client, the MCP
    # tool (i.e. into LLM context) and the browser-facing console. `secrets_set`
    # says which exist so UIs can show "saved" without the value (plan SEC-04).
    safe_settings, secrets_set = redact_settings(r.settings)
    return {"id": r.id, "slug": r.slug, "name": r.name, "site_type": r.site_type,
            "base_url": r.base_url,
            # publish_mode rides in settings (the column it used to
            # occupy was never written — always the default).
            "publish_mode": str((r.settings or {}).get("publish_mode") or "draft"),
            "settings": safe_settings, "secrets_set": secrets_set,
            "has_key": bool(r.api_key), "created_at": _iso(r.created_at)}



def list_sites() -> dict:
    init_db()
    s = get_session()
    try:
        active = dict(s.execute(
            select(ApiKey.site_id, func.count()).where(ApiKey.revoked_at.is_(None))
            .group_by(ApiKey.site_id)).all())
        sites = []
        for r in s.execute(select(Site)).scalars():
            row = _site_row(r)
            row["active_keys"] = int(active.get(r.id, 0))
            row["has_key"] = bool(row["has_key"]) or row["active_keys"] > 0
            sites.append(row)
        return {"sites": sites, "count": len(sites)}
    finally:
        s.close()



def get_search_console_status() -> dict:
    """Per-site Search Console connectivity (console Sites screen + MCP).

    One sites.list call answers for every site on the instance: the
    property is resolved per site (settings override, else base_url + "/")
    and matched against the properties the instance's GOOGLE_CREDENTIALS
    service account can actually access. Adding that one service-account
    email as a user on each property (Search Console -> Settings ->
    Users and permissions; Restricted is enough for read-only) is the only
    manual step this cannot do. `connected` is tri-state: true / false /
    null when the check itself couldn't run (no credentials, API error)."""
    init_db()
    session = get_session()
    try:
        sites = session.execute(select(Site)).scalars().all()
    finally:
        session.close()
    from lib import search_console

    creds_raw = search_console.credentials_json()
    sa_email = ""
    if creds_raw:
        try:
            sa_email = json.loads(creds_raw).get("client_email", "")
        except Exception:
            sa_email = ""
    entries = search_console.list_accessible_properties() if creds_raw else None

    out_sites: list[dict] = []
    for site in sites:
        prop = search_console.resolve_site_property(site.base_url, site.settings)
        row: dict = {"slug": site.slug, "base_url": site.base_url,
                     "property": prop}
        if not prop:
            row.update(connected=False,
                       reason="not configured (no base_url, no "
                              "settings.search_console_site_url)")
        elif not creds_raw:
            row.update(connected=False,
                       reason="no Google login saved "
                              "(SEARCH_CONSOLE_CREDENTIALS or GOOGLE_CREDENTIALS)")
        elif entries is None:
            row.update(connected=None,
                       reason="could not list properties "
                              "(Search Console API unreachable)")
        else:
            hit = search_console.match_property(prop, entries)
            is_connected = hit is not None
            row.update(connected=is_connected,
                       permission_level=(hit or {}).get("permission_level", ""))
            if is_connected:
                perf = search_console.get_site_totals(days=28, site_url=prop)
                if perf:
                    row["metrics_28d"] = {
                        "clicks": perf.get("clicks", 0),
                        "impressions": perf.get("impressions", 0),
                        "ctr": round(perf.get("ctr", 0.0) * 100, 2),
                        "position": round(perf.get("position", 0.0), 1),
                    }
        out_sites.append(row)
    return {
        "sites": out_sites,
        "service_account_email": sa_email,
        "credentials": bool(creds_raw),
        "properties_visible": len(entries) if entries is not None else None,
        "visible": entries if entries is not None else [],
    }



def upsert_site(slug: str, name: str = "", site_type: str = "",
                base_url: str = "", settings: dict | None = None) -> dict:
    """Create a site row, or update the named fields of an existing one.

    Empty strings mean "leave alone" on update (create falls back:
    name → slug title, site_type → "custom"). Before this, an existing
    slug silently kept its old row — so the console Sites screen's edit
    (spec §5 "create/upsert rows") was a no-op.
    """
    eng = (settings or {}).get("engine") if isinstance(settings, dict) else None
    if isinstance(eng, dict) and str(eng.get("slug") or "").strip():
        from lib import engines
        if not engines.exists(str(eng["slug"]).strip()):
            return _err(f"unknown engine {eng['slug']!r}", "create the engine first, or pick one from the list")
    init_db()
    s = get_session()
    try:
        site = _site_by_slug(s, slug)
        created = False
        updated = False
        if site is None:
            if not valid_site_slug(slug):
                return _err(f"invalid site slug {slug!r}",
                            "use lower-case letters, digits and hyphens (max 63 chars)")
            site = Site(slug=slug, name=name or slug.title(),
                        site_type=site_type or "custom", base_url=base_url,
                        settings=secretbox.encrypt_settings(settings or {}))
            s.add(site)
            try:
                s.commit()
                s.refresh(site)
                created = True
            except IntegrityError:
                # A concurrent upsert created the site between our SELECT and
                # INSERT; treat that as "found existing" instead of a 500.
                s.rollback()
                site = _site_by_slug(s, slug)
                if site is None:
                    raise
        else:
            if (name or "").strip():
                site.name = name
                updated = True
            if (site_type or "").strip():
                site.site_type = site_type
                updated = True
            if (base_url or "").strip():
                site.base_url = base_url
                updated = True
            if settings is not None:
                # Group-aware merge: a partial `wp` group no longer discards the
                # stored password; blank secret = keep, None = remove (plan CON-04).
                site.settings = secretbox.encrypt_settings(merge_settings(site.settings, settings))
                updated = True
                from lib import limits
                limits.forget_site(site.id)          # a new limit applies on the next request
            if updated:
                s.commit()
                s.refresh(site)
        return {"id": site.id, "slug": site.slug, "created": created,
                "updated": updated}
    finally:
        s.close()



def delete_site(slug: str) -> dict:
    """Delete a site and cascade-clean its associated records if unreferenced."""
    init_db()
    s = get_session()
    try:
        site = _site_by_slug(s, slug)
        if site is None:
            return _err(f"site '{slug}' not found", "run list_sites for valid slugs")
        site_id = site.id
        # Delete dependent articles
        articles = s.execute(select(Article).where(Article.site_id == site_id)).scalars().all()
        for a in articles:
            s.execute(delete(CostLedger).where(CostLedger.article_id == a.id))
            s.execute(delete(BrainEntry).where(BrainEntry.article_id == a.id))
            s.execute(delete(ReviewFeedback).where(ReviewFeedback.article_id == a.id))
            s.execute(delete(AuditLog).where(AuditLog.article_id == a.id))
            s.delete(a)
        # Delete keywords
        s.execute(delete(KeywordLedger).where(KeywordLedger.site_id == site_id))
        s.execute(delete(BrainEntry).where(BrainEntry.site_id == site_id))
        s.execute(delete(ReviewFeedback).where(ReviewFeedback.site_id == site_id))
        s.execute(delete(AuditLog).where(AuditLog.site_id == site_id))
        # Every other table with a FK to sites.id. SQLite never enforced these, but
        # Postgres rejects the final DELETE with an FK violation (a 500) as soon as a
        # site has a brand profile -- which every provisioned site does (plan ENG-11).
        s.execute(delete(CostLedger).where(CostLedger.site_id == site_id))
        s.execute(delete(BrandProfile).where(BrandProfile.site_id == site_id))
        s.execute(delete(ShareOfVoice).where(ShareOfVoice.site_id == site_id))
        s.execute(delete(TavilyUsage).where(TavilyUsage.site_id == site_id))
        # A deleted site's API keys must stop working immediately (and FK-block the delete on Postgres).
        s.execute(delete(ApiKey).where(ApiKey.site_id == site_id))
        assistant_keys = select(AssistantKey.id).where(AssistantKey.site_id == site_id)
        s.execute(delete(AssistantToken).where(AssistantToken.key_id.in_(assistant_keys)))
        s.execute(delete(AssistantKey).where(AssistantKey.site_id == site_id))
        s.execute(delete(EngineJob).where(EngineJob.ref.in_([slug, *(str(a.id) for a in articles)])))
        s.delete(site)
        # The site's own audit rows are gone, so leave one site-less record of the
        # deletion itself.
        s.add(AuditLog(site_id=None, action="site.deleted",
                       payload={"slug": slug, "id": site_id, "articles": len(articles)}))
        s.commit()
        return {"deleted": slug, "id": site_id}
    finally:
        s.close()



CADENCE_INTERVALS: dict[str, timedelta | None] = {
    "manual": None,
    "daily": timedelta(days=1),
    "every_2_days": timedelta(days=2),
    "twice_a_week": timedelta(days=3, hours=12),
    "weekly": timedelta(days=7),
    "biweekly": timedelta(days=14),
    "monthly": timedelta(days=30),
}



def provision_site(slug: str, name: str = "", site_type: str = "custom", base_url: str = "",
                   settings: dict | None = None, key_label: str = "", key_scopes: list[str] | None = None,
                   rotate_key: bool = False, check_health: bool = True, via: str = "api") -> dict:
    """Onboard a site in ONE call (TEN-08): create/update the site, mint its scoped API key, and report whether
    it can reach its CMS - replacing ~21 manual steps across the console, the env and a redeploy.

    Idempotent and safe to re-run: the site is upserted (stored secrets survive a re-send, see
    `merge_settings`); a key is minted only if the site has none yet (or `rotate_key=True`), because the
    plaintext key exists exactly once. Returns `{site, key?, health?, next}` where `next` lists what is still
    left for a human (e.g. a WordPress app password was not supplied)."""
    slug = (slug or "").strip()
    if not valid_site_slug(slug):
        return _err(f"invalid site slug {slug!r}", "use lower-case letters, digits and hyphens (max 63 chars)")
    site_type = (site_type or "custom").strip().lower()
    if site_type not in ("custom", "wordpress"):
        return _err(f"invalid site_type {site_type!r}", "use 'custom' or 'wordpress'")
    base_url = (base_url or "").strip()
    if base_url and not base_url.startswith(("http://", "https://")):
        return _err("invalid base_url", "use a full URL such as https://example.com")

    site = upsert_site(slug, name=name, site_type=site_type, base_url=base_url, settings=settings or {})
    if "error" in site:
        return site

    from sdk import keys as site_keys
    existing = site_keys.list_site_keys(slug)
    active = [k for k in (existing.get("keys") or []) if not k.get("revoked")]
    out: dict[str, Any] = {"site": site, "created": bool(site.get("created"))}
    todo: list[str] = []
    if active and not rotate_key:
        out["key"] = None
        out["key_note"] = f"site already has {len(active)} active key(s); pass rotate_key=true to mint another"
    else:
        minted = site_keys.create_site_key(slug, label=key_label or "provisioned",
                                           scopes=key_scopes or ["read", "write"], via=via)
        if "error" in minted:
            return minted
        out["key"] = minted
        todo.append("store the API key now - it is shown only once")

    stored = (settings or {})
    if site_type == "wordpress":
        wp = stored.get("wp") if isinstance(stored.get("wp"), dict) else {}
        have_stored = bool(((get_site_settings_raw(slug) or {}).get("wp") or {}).get("app_password"))
        if not (wp.get("username") and (wp.get("app_password") or have_stored)):
            todo.append("add the WordPress username and application password (Settings > WordPress)")
    if not base_url and not site.get("base_url"):
        todo.append("set the site's public base URL (used for canonicals, internal links and IndexNow)")
    if check_health and (base_url or site.get("base_url")):
        try:
            out["health"] = _svc().site_health(slug)
        except Exception as exc:  # noqa: BLE001 - health is advisory
            out["health"] = {"error": f"{type(exc).__name__}: {exc}"}
    todo.append("optionally set cadence, quality and delivery/webhook settings, then submit the first article")
    out["next"] = todo
    s = get_session()
    try:
        row = _site_by_slug(s, slug)
        s.add(AuditLog(site_id=row.id if row else None, action="site.provision",
                       payload={"via": via, "site_type": site_type, "minted_key": bool(out.get("key")),
                                "created": out["created"]}))
        s.commit()
    finally:
        s.close()
    return out



def get_site_settings_raw(slug: str) -> dict | None:
    """The stored settings blob (unredacted) - for internal checks only, never returned from an API."""
    init_db()
    s = get_session()
    try:
        row = _site_by_slug(s, slug)
        return dict(row.settings or {}) if row else None
    finally:
        s.close()



def get_site_publishing_rate_status(s, site: Site) -> dict:
    """Pages published in the trailing 24h vs the site's per-day caps (seo-pack C3).

    Counts `published` articles whose publication/creation time is within the last 24 hours, split into
    generic pages and programmatic/location pages (`lib/programmatic.is_programmatic`). The caps come
    from `Site.settings["publishing_rate"]` / env (`lib/programmatic.publishing_rate_limits`); 0 means
    no generic cap, while programmatic pages default to 3/day.
    """
    from lib import programmatic

    settings = dict(site.settings or {})
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=24)

    def _aware(dt):
        return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt

    rows = s.execute(
        select(Article.meta, Article.published_at, Article.created_at)
        .where(Article.site_id == site.id, Article.status == "published")
    ).all()
    published_24h = 0
    programmatic_24h = 0
    for meta, published_at, created_at in rows:
        when = _aware(published_at or created_at)
        if when is None or when < cutoff:
            continue
        published_24h += 1
        if programmatic.is_programmatic(meta):
            programmatic_24h += 1
    return {
        "window_hours": 24,
        "published_24h": published_24h,
        "programmatic_24h": programmatic_24h,
        "max_per_day": programmatic.publishing_rate_limits(settings, programmatic=False),
        "programmatic_max_per_day": programmatic.publishing_rate_limits(settings, programmatic=True),
    }



def get_site_cadence_status(s, site: Site) -> dict:
    """Computes the current posting cadence status and next publication slot for a site."""
    settings = dict(site.settings or {})
    freq = str(settings.get("posting_frequency") or "daily")
    max_posts = _int_setting(settings.get("max_posts_per_cadence"), default=1, lo=1, hi=100)
    require_approval = bool(settings.get("require_approval", True))
    auto_publish = bool(settings.get("auto_publish", False))
    publish_mode = str(settings.get("publish_mode") or "draft")

    # Published posts, newest first. The window is the cadence interval: at most
    # `max_posts_per_cadence` posts may have gone out within the trailing interval.
    # (This used to look only at the time since the LAST post, so the cap was read,
    # reported, and never applied -- plan SEO-05.)
    rows = s.execute(
        select(Article)
        .where(Article.site_id == site.id, Article.status == "published")
        .order_by(Article.published_at.desc(), Article.created_at.desc())
        .limit(200)
    ).scalars().all()
    latest_pub = rows[0] if rows else None

    now = datetime.now(timezone.utc)
    interval = CADENCE_INTERVALS.get(freq, timedelta(days=1))

    def _aware(dt):
        return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt

    pub_times = sorted(t for t in (_aware(a.published_at or a.created_at) for a in rows) if t is not None)
    last_pub_dt = pub_times[-1] if pub_times else None
    in_window = [t for t in pub_times if interval is not None and now - t < interval]

    can_publish_now = True
    next_allowed_at = None
    seconds_remaining = 0

    if freq == "manual":
        can_auto_publish = False
    elif interval is not None:
        if len(in_window) >= max_posts:
            # The slot frees up when the oldest post that still counts ages out of the window.
            can_publish_now = False
            next_allowed_at = in_window[len(in_window) - max_posts] + interval
            seconds_remaining = max(0, int((next_allowed_at - now).total_seconds()))
        elif last_pub_dt is not None:
            next_allowed_at = last_pub_dt + interval   # informational: when the last post's window ends
        can_auto_publish = auto_publish and can_publish_now
    else:
        can_auto_publish = auto_publish

    return {
        "frequency": freq,
        "max_posts_per_cadence": max_posts,
        "require_approval": require_approval,
        "auto_publish": auto_publish,
        "publish_mode": publish_mode,
        "last_published_at": _iso(last_pub_dt) if last_pub_dt else None,
        "last_published_id": latest_pub.id if latest_pub else None,
        "last_published_title": latest_pub.title if latest_pub else None,
        "next_allowed_at": _iso(next_allowed_at) if next_allowed_at else None,
        "can_publish_now": can_publish_now,
        "seconds_remaining": seconds_remaining,
        "can_auto_publish": can_auto_publish,
        "posts_in_window": len(in_window),
        "enforced": bool(settings.get("enforce_cadence", False)),
        "publishing_rate": get_site_publishing_rate_status(s, site),
    }



def site_cadence(site_slug: str) -> dict:
    """Direct query for site posting cadence status."""
    init_db()
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        if site is None:
            return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")
        return {"site": site.slug, "cadence": get_site_cadence_status(s, site)}
    finally:
        s.close()



def _thin_archives(get, base: str) -> dict | None:
    """Category and tag archives with fewer posts than TAXONOMY_TERM_MIN_POSTS, read from the public WP REST API
    (`count` per term). With Yoast, `yoast_head_json.robots.index` says whether each archive is still indexable;
    without it `robots_known` is False. None when the API cannot be read (the check is advisory)."""
    from lib.taxonomy import term_min_posts
    min_posts = max(2, term_min_posts())
    terms: list[dict] = []
    robots_known = False
    read_any = False
    for kind in ("categories", "tags"):
        try:
            r = get(f"{base}/wp-json/wp/v2/{kind}?per_page=100&hide_empty=false"
                    "&_fields=id,name,count,link,yoast_head_json", timeout=5)
            if int(getattr(r, "status_code", 0) or 0) != 200:
                continue
            rows = r.json()
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(rows, list):
            continue
        read_any = True
        for t in rows:
            if not isinstance(t, dict):
                continue
            try:
                count = int(t.get("count") or 0)
            except (TypeError, ValueError):
                continue
            if count >= min_posts or str(t.get("name") or "").strip().lower() == "uncategorized" and count == 0:
                continue
            robots = ((t.get("yoast_head_json") or {}).get("robots") or {}) if isinstance(t.get("yoast_head_json"), dict) else {}
            if robots:
                robots_known = True
            terms.append({"kind": kind[:-1] if kind == "tags" else "category", "name": t.get("name"),
                          "count": count, "link": t.get("link"),
                          "indexable": (str(robots.get("index") or "index").lower() != "noindex") if robots else None})
    if not read_any:
        return None
    return {"min_posts": min_posts, "terms": terms[:50], "robots_known": robots_known}



def site_health(site_slug: str, *, http_get=None) -> dict:
    """§5.6 / pack technical-foundations pre-content gate.

    Beyond the ledger + WP config checks, probes the live site when it has a
    ``base_url`` (best-effort, 5s timeout each, injectable ``http_get`` for
    tests): crawlability (``robots.txt``), indexation (WP sitemap /
    engine-generated sitemap + WP search visibility ``blog_public``), and
    structure (llms.txt/sitemap availability). A blocked search-visibility
    flag is critical (flips ``ok``); robots/sitemap warnings stay advisory.
    """
    init_db()
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        if site is None:
            return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")
        briefable = len(briefable_rows(s, site.id, limit=50))
        published = len(s.execute(
            select(Article).where(Article.site_id == site.id,
                                  Article.status == "published")).scalars().all())
        # Per-site credentials (plan SEC-08): reading WP_* from the process env here
        # meant a shared engine sent tenant A's application password to tenant B's
        # host, and reported the wrong tenant's config as "OK".
        wp_cfg = _wp_config(site)
        wp_ok = bool(wp_cfg.base_url and wp_cfg.username and wp_cfg.app_password)
        checks = [
            "keyword ledger: OK" if briefable > 0 else
            "keyword ledger: EMPTY queue — research/approve keywords (§5.16)",
            "WordPress config: OK" if wp_ok else
            "WordPress config: missing base URL / username / application password "
            "(site settings, or WP_* env on a single-site instance)",
        ]
        critical: list[str] = []
        thin_report: dict | None = None
        base = (site.base_url or "").strip().rstrip("/")
        if base:
            get = http_get
            if get is None:
                import requests as _requests
                get = _requests.get
            # --- crawlability: robots.txt ---
            try:
                r = get(f"{base}/robots.txt", timeout=5)
                code = int(getattr(r, "status_code", 0) or 0)
                if code == 200:
                    checks.append("robots.txt: OK")
                elif code == 404:
                    checks.append("robots.txt: MISSING (crawl defaults apply — "
                                  "consider adding one)")
                else:
                    checks.append(f"robots.txt: unreachable (HTTP {code})")
            except Exception as exc:  # noqa: BLE001 — probe never raises
                checks.append(f"robots.txt: unreachable ({type(exc).__name__})")
            # --- indexation: sitemap ---
            if (site.site_type or "") == "wordpress":
                try:
                    r = get(f"{base}/wp-sitemap.xml", timeout=5)
                    code = int(getattr(r, "status_code", 0) or 0)
                    if code == 200:
                        checks.append("sitemap (wp-sitemap.xml): OK")
                    else:
                        checks.append(f"sitemap (wp-sitemap.xml): HTTP {code} — "
                                      "enable WP core sitemaps (WP ≥ 5.5)")
                except Exception as exc:  # noqa: BLE001
                    checks.append(f"sitemap (wp-sitemap.xml): unreachable "
                                  f"({type(exc).__name__})")
            else:
                checks.append(
                    f"sitemap: engine-generated for {published} published page(s) "
                    f"at /sdk/v1/sites/{site.slug}/sitemap.xml — serve it at "
                    "{base}/sitemap.xml")
            # --- indexation: WP search visibility (critical) ---
            if (site.site_type or "") == "wordpress" and wp_ok:
                try:
                    r = get(f"{base}/wp-json/wp/v2/settings", timeout=5,
                            auth=(wp_cfg.username, wp_cfg.app_password))
                    code = int(getattr(r, "status_code", 0) or 0)
                    if code == 200:
                        visible = (r.json() or {}).get("blog_public")
                        if visible == 1:
                            checks.append("WP search visibility: OK "
                                          "(blog_public=1, indexing allowed)")
                        else:
                            msg = ("WP search visibility: BLOCKED (blog_public=0 — "
                                   "site discourages search engines; fix in "
                                   "WP Settings → Reading)")
                            checks.append(msg)
                            critical.append(msg)
                    else:
                        checks.append(f"WP search visibility: unknown (HTTP {code})")
                except Exception as exc:  # noqa: BLE001
                    checks.append(f"WP search visibility: unknown "
                                  f"({type(exc).__name__})")
            # --- thin archives (SEO-22): category/tag pages with too few posts to deserve the index ---
            if (site.site_type or "") == "wordpress":
                thin = _thin_archives(get, base)
                if thin is not None:
                    thin_report = thin
                    if thin["terms"]:
                        idx = sum(1 for t in thin["terms"] if t.get("indexable"))
                        checks.append(
                            f"thin archives: {len(thin['terms'])} category/tag page(s) hold fewer than "
                            f"{thin['min_posts']} posts"
                            + (f", {idx} of them still indexable per the SEO plugin" if thin["robots_known"] else "")
                            + " - set them to noindex (SEO plugin -> taxonomy archives) or merge them")
                    else:
                        checks.append(f"thin archives: none (every category/tag has >= {thin['min_posts']} posts)")
        else:
            checks.append("site base_url: not set — live probes "
                          "(robots/sitemap/visibility) skipped")
        cadence = get_site_cadence_status(s, site)
        return {"site": site.slug, "ok": briefable > 0 and not critical,
                "ledger": {"briefable": briefable, "published": published},
                "wp_configured": wp_ok, "base_url": base,
                "checks": checks, "critical": critical,
                "cadence": cadence,
                **({"thin_archives": thin_report} if thin_report is not None else {})}
    finally:
        s.close()



def sitemap_xml(site_slug: str) -> dict:
    """§5.6 XML sitemap maintained per site — published articles, newest first.

    Returns JSON {"site", "count", "sitemap_xml"} (same shape as llms_txt);
    the site serves the text at {base}/sitemap.xml. WordPress sites use their
    core sitemap instead — this is the custom-site path.
    """
    init_db()
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        if site is None:
            return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")
        from lib.geo import sitemap_xml as _sitemap_xml

        base = (site.base_url or "").rstrip("/")
        rows = s.execute(
            select(Article).where(Article.site_id == site.id,
                                  Article.status == "published")
            .order_by(Article.published_at.desc())
        ).scalars().all()
        entries = []
        for a in rows:
            slug = _resolve_slug(a)
            if not slug or slug == "untitled":
                continue
            dt = a.published_at or a.created_at
            entries.append({"loc": f"{base}/{slug}" if base else slug,
                            "lastmod": dt.strftime("%Y-%m-%d") if dt else ""})
        return {"site": site.slug, "count": len(entries),
                "sitemap_xml": _sitemap_xml(entries)}
    finally:
        s.close()



def llms_txt(site_slug: str, full: bool = False) -> dict:
    """Generate the site's `llms.txt` (§5.8 GEO) from its PUBLISHED articles —
    the agent-facing index a custom site serves at `/llms.txt`.

    Companion to the per-article `markdown_alternate` (the `.md` alternate):
    the site owns the URL, the engine composes the content.
    """
    from lib.geo import generate_llms_full_txt, generate_llms_txt

    init_db()
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        if site is None:
            return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")
        site_name = site.name or site.slug
        base = (site.base_url or "").rstrip("/")
        listings = list_articles(site_slug=site.slug, status="published", limit=500)
        pages = []
        for a in listings.get("articles", []):
            slug = a.get("slug") or a.get("title") or ""
            pages.append({
                "title": a.get("title", ""),
                "url": f"{base}/{slug}" if base else slug,
                "description": a.get("summary", ""),
            })
        text = generate_llms_txt(site_name, base or site.slug, pages)
        out = {"site": site.slug, "count": len(pages), "llms_txt": text}
        if full:
            bodies = {a["id"]: (s.get(ArticleModel, a["id"]).content_md or "")
                      for a in listings.get("articles", []) if s.get(ArticleModel, a["id"]) is not None}
            full_pages = [{**p, "markdown": bodies.get(a["id"], "")}
                          for p, a in zip(pages, listings.get("articles", []))]
            out["llms_full_txt"] = generate_llms_full_txt(site_name, base or site.slug, full_pages)
        return out
    finally:
        s.close()
