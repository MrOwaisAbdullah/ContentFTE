"""WordPress publish/refresh/delivery operations (ENG-22: split out of sdk/service.py)."""
from __future__ import annotations

import os
import threading
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from lib import custom_site, own_links, secretbox
from lib.cost_ledger import finalize, record_cost
from lib.db import Article, Article as ArticleModel, AuditLog, get_session, init_db
from lib.safe_fetch import check_url, safe_get
from lib.taxonomy import derive_taxonomy

from sdk.service_articles import get_article
from sdk.service_core import (
    _article_tenant,
    _err,
    _focus_keyphrase,
    _iso,
    _modified_iso,
    _parse_faqs,
    _resolve_slug,
    _schema_extra,
    _site_by_slug,
    _svc,
    _wp_config,
    publish_requires_content,
)
from sdk.service_media import _stage_images_for
from sdk.service_sites import get_site_cadence_status, get_site_publishing_rate_status


def _with_brief_links(art: ArticleModel, brief: dict) -> dict:
    """The operator's internal links as {title, url} with full addresses ("/services/" -> "https://site/services/").

    A page the site reports as not found is left out and named in `missing_pages`: linking it would publish a dead link."""
    links = brief.get("internal_links") or []
    if not links:
        # Briefs pasted before the brief reader existed are one text in `operator_brief`.
        from lib import brief_parser
        links = brief_parser.parse(str(brief.get("operator_brief") or "")).get("internal_links") or []
    base = str(getattr(art.site, "base_url", "") or "").rstrip("/")
    out: list[dict] = []
    for raw in links:
        url = str((raw.get("url") if isinstance(raw, dict) else raw) or "").strip()
        if url.startswith("/") and base:
            url = base + url
        if not url.startswith(("http://", "https://")):
            continue
        title = str(raw.get("title") or "").strip() if isinstance(raw, dict) else ""
        out.append({"title": title or url.rstrip("/").rsplit("/", 1)[-1].replace("-", " "), "url": url})
    if not out:
        return brief
    gone = own_links.missing(l["url"] for l in out if own_links.host(l["url"]) == own_links.host(base))
    found = {**brief, "internal_links": [l for l in out if l["url"] not in gone],
             "site_base_url": str(brief.get("site_base_url") or "") or base}
    return {**found, "missing_pages": gone} if gone else found



def _public_address(links: list[dict], base: str, wp_base: str) -> list[dict]:
    """WordPress names its own address in every link. When visitors read the site somewhere else (WordPress only holds
    the content), each link is moved to the public address, and dropped when no such page opens there."""
    public, wp = own_links.host(base), own_links.host(wp_base)
    if not public or public == wp:
        return links
    options: dict[int, list[str]] = {}
    for i, link in enumerate(links):
        url = str(link.get("url") or "")
        if own_links.host(url) == wp:
            path = "/" + url.split("//", 1)[-1].partition("/")[2]
            name = path.rstrip("/").rsplit("/", 1)[-1]
            options[i] = [f"{base}{path}", f"{base}/blog/{name}"]
    opens = own_links.statuses(u for urls in options.values() for u in urls)
    out = []
    for i, link in enumerate(links):
        if i not in options:
            out.append(link)
            continue
        url = next((u for u in options[i] if opens.get(u, (False, None))[0]), "")
        if url:
            out.append({**link, "url": url})
    return out



def _enrich_brief_with_links(art: ArticleModel, brief: dict, keyword: str) -> dict:
    """Embed REAL internal-link candidates into the generation brief.

    The generator's own link tools only know the Sanity site; WordPress
    articles need candidates from the target WP itself. Production-only
    (site_type=wordpress + WP_* env) — CI/tests never satisfy both, so no
    network in tests. Fail-open: any problem means the brief stays as-is."""
    brief = _with_brief_links(art, brief)
    if (getattr(art.site, "site_type", "") or "") != "wordpress":
        return brief
    try:
        from lib.wordpress import WordPressConnector

        cfg = _wp_config(art.site)
        if not (cfg.base_url and cfg.username and cfg.app_password):
            return brief
        conn = WordPressConnector(cfg)
        own = _resolve_slug(art)
        # Links the operator asked for come first; the site's own related posts only fill the remaining places.
        picked: list[dict] = list(brief.get("internal_links") or [])[:6]
        seen: set[str] = {own} | {str(l.get("url") or "").rstrip("/").rsplit("/", 1)[-1] for l in picked}

        def _add(links: list[dict]) -> None:
            for l in links or []:
                slug = str(l.get("slug") or "").rstrip("/")
                url = str(l.get("url") or "")
                if not url or (slug and slug in seen):
                    continue
                if slug:
                    seen.add(slug)
                picked.append({"title": str(l.get("title") or "").strip(),
                               "url": url})
                if len(picked) >= 6:
                    return

        public = str(getattr(art.site, "base_url", "") or "").rstrip("/") or cfg.base_url.rstrip("/")
        if len(picked) < 6:
            _add(_public_address(conn.fetch_internal_links(keyword or art.title or "", per_page=10), public, cfg.base_url))
        if len(picked) < 3:
            _add(_public_address(conn.list_posts(per_page=10), public, cfg.base_url))
        if not picked:
            return brief
        out = dict(brief)
        out["internal_links"] = picked
        out["site_base_url"] = public
        return out
    except Exception:
        return brief



def test_wp_connection(site_slug: str, wp_config: dict | None = None) -> dict:
    """Test WordPress REST API connection and authentication.

    If wp_config is provided ({base_url, username, app_password}), tests that config.
    Otherwise uses the site's configured settings or environment fallback.
    """
    init_db()
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        if site is None:
            return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")

        import requests
        from lib.wordpress import WPConfig

        if wp_config and isinstance(wp_config, dict) and wp_config.get("base_url"):
            cfg = WPConfig(
                base_url=str(wp_config.get("base_url") or "").rstrip("/"),
                username=str(wp_config.get("username") or "").strip(),
                app_password=str(wp_config.get("app_password") or "").strip(),
            )
        else:
            cfg = _wp_config(site)

        if not cfg.base_url:
            return {"ok": False, "error": "No WordPress base URL configured"}
        if not cfg.username or not cfg.app_password:
            return {"ok": False, "error": "Missing WordPress username or application password"}

        url = f"{cfg.base_url}/wp-json/wp/v2/users/me"
        try:
            r = safe_get(url, headers=cfg.auth_header(), timeout=8, max_bytes=1024 * 1024)
            if r.status_code == 200:
                data = r.json() or {}
                return {
                    "ok": True,
                    "user_id": data.get("id"),
                    "username": data.get("slug") or data.get("name") or cfg.username,
                    "roles": data.get("roles", []),
                    "base_url": cfg.base_url,
                    "message": f"Connected. Posts will be sent as {data.get('name') or cfg.username}."
                }
            elif r.status_code in (401, 403):
                return {
                    "ok": False,
                    "status_code": r.status_code,
                    "error": "WordPress did not accept the username or the application password. Check both and test again."
                }
            else:
                return {
                    "ok": False,
                    "status_code": r.status_code,
                    "error": f"WordPress REST API returned HTTP {r.status_code} at {url}."
                }
        except Exception as e:
            return {"ok": False, "error": f"Connection error: {str(e)}"}
    finally:
        s.close()



def _str_list(raw: Any) -> list[str]:
    """Brief/meta list field -> [str, ...] (tolerates a single string)."""
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    return [str(v).strip() for v in raw if str(v or "").strip()]



def _download_image(url: str) -> str | None:
    """Remote image -> local temp file (WP media upload needs bytes). Fail-open."""
    try:
        import requests
        from tempfile import NamedTemporaryFile

        from lib import image_format

        resp = safe_get(url, timeout=30)
        resp.raise_for_status()
        suffix = image_format.sniff_ext(resp.content, fallback=".jpg")
        with NamedTemporaryFile(delete=False, suffix=suffix) as fh:
            fh.write(resp.content)
            return fh.name
    except Exception:  # noqa: BLE001 — an unusable source skips the image
        return None



def _wp_images(meta: dict) -> tuple[str | None, str, list[dict], list[str]]:
    """meta.images -> (featured_path, featured_alt, inpost_images, temp_paths).

    Accepts the sheet-mirror / image-pipeline rows
    {slot, url|path|image_url, alt|alt_text, after_h2}. A featured row with a
    remote URL is downloaded once (upload_media needs bytes); in-post rows
    keep remote URLs as-is (publish() injects them directly). Fail-open:
    unusable rows are skipped, never raised.
    """
    rows = meta.get("images")
    if not isinstance(rows, list):
        return None, "", [], []
    featured_path: str | None = None
    featured_alt = ""
    temps: list[str] = []
    inpost: list[dict] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        src = str(row.get("path") or row.get("url") or row.get("image_url") or "").strip()
        alt = str(row.get("alt") or row.get("alt_text") or "").strip()
        if not src:
            continue
        slot = str(row.get("slot") or "").strip().lower()
        try:
            after_h2: int | None = int(row.get("after_h2")) if row.get("after_h2") is not None else None
        except (TypeError, ValueError):
            after_h2 = None
        if slot == "inpost":
            if os.path.isfile(src):
                inpost.append({"path": src, "alt": alt, "after_h2": after_h2})
            elif src.startswith(("http://", "https://")):
                inpost.append({"url": src, "alt": alt, "after_h2": after_h2})
            continue
        if featured_path is not None:
            continue
        # "featured" slot, or the first non-inpost row when no slot was recorded
        if os.path.isfile(src):
            featured_path, featured_alt = src, alt
        elif src.startswith(("http://", "https://")):
            local = _svc()._download_image(src)
            if local:
                featured_path, featured_alt = local, alt
                temps.append(local)
    return featured_path, featured_alt, inpost, temps



def _sibling_topics(art: ArticleModel, limit: int = 500) -> list[str] | None:
    """Keyword + title of the SAME site's other non-rejected articles: the evidence lib.taxonomy uses to decide
    whether a new term would hold more than one post (SEO-22). None when it can't be read (old behaviour)."""
    try:
        s = get_session()
        try:
            rows = s.execute(
                select(ArticleModel.title, ArticleModel.meta)
                .where(ArticleModel.site_id == art.site_id, ArticleModel.id != art.id,
                       ArticleModel.status != "rejected")
                .order_by(ArticleModel.id.desc()).limit(limit)).all()
        finally:
            s.close()
    except Exception:  # noqa: BLE001 - taxonomy input is best-effort
        return None
    out: list[str] = []
    for title, meta in rows:
        kw = str((meta or {}).get("keyword") or "") if isinstance(meta, dict) else ""
        out.append(f"{kw} {title or ''}".strip())
    return [t for t in out if t]



def _article_taxonomy(conn, art: ArticleModel, meta: dict, brief: dict) -> dict:
    """Categories/tags for the WP push (§5.11) — derived once and cached in
    `meta["taxonomy"]` so publish and later refreshes apply the SAME terms.

    Precedence (per lib.taxonomy): publisher brief/meta wins; else prefer-
    reuse against the site's existing categories (conn.list_terms, fail-open)
    → JEV Choice judge when lexical found nothing confident (env-gated via
    OPENROUTER_API_KEY, swallowed on any failure) → title-cased propose-new.
    The Article path submits title-only briefs, so without this every post
    would land on the default category with zero tags."""
    cached = meta.get("taxonomy")
    if isinstance(cached, dict) and (cached.get("categories") or cached.get("tags")):
        return cached
    keyword = (str(meta.get("keyword") or "").strip()
               or str(brief.get("keyword") or "").strip())
    existing: list[str] = []
    existing_tags: list[str] | None = None
    # Only read the site's taxonomy when we have to decide ourselves —
    # publisher-supplied categories make the prefer-reuse input moot.
    if not (_str_list(brief.get("categories")) or _str_list(meta.get("categories"))):
        try:
            existing = conn.list_terms("categories") or []
        except Exception:  # noqa: BLE001 — prefer-reuse input is best-effort
            existing = []
    from lib.taxonomy import term_min_posts
    if term_min_posts() > 1 and not (_str_list(brief.get("tags")) or _str_list(meta.get("tags"))):
        try:
            existing_tags = conn.list_terms("tags") or []
        except Exception:  # noqa: BLE001
            existing_tags = None
    tax = _svc().derive_taxonomy(keyword=keyword, title=art.title or "", brief=brief,
                          meta=meta, existing_categories=existing,
                          existing_tags=existing_tags,
                          sibling_topics=_sibling_topics(art) if existing_tags is not None else None)
    meta["taxonomy"] = tax
    return tax



def _wp_push(art: ArticleModel, meta: dict, mode: str) -> dict:
    """§5.11 WordPress push for site_type=wordpress — best-effort, never raises.

    Builds the PreparedPost from the Article (blocks render target: meta
    description, Article+FAQ JSON-LD, Yoast/RankMath/AIOSEO meta, categories
    + tags via _article_taxonomy (brief override, else prefer-reuse/JEV/
    propose-new — cached in meta["taxonomy"], default category only as the
    last-resort safety net), featured/in-post images from meta.images) and
    publishes through WordPressConnector. The status flip already happened —
    a WP failure only appends {"ok": false, ...} so the operator can fix and
    re-run; meta.wp_post_id dedupes a created post.
    """
    from lib.wordpress import WPConfig, WordPressConnector, build_prepared_post

    cfg = _wp_config(art.site)
    if not (cfg.base_url and cfg.username and cfg.app_password):
        return {"ok": False, "error": "WordPress not configured",
                "next": "set WP_BASE_URL, WP_USERNAME, WP_APP_PASSWORD (or "
                        "Site.settings.wp)"}
    if not (art.content_md or "").strip():
        return {"ok": False, "error": "article has no content_md",
                "next": "run contentfte_generate_article / generate_content first"}
    if meta.get("wp_post_id"):
        known = {}
        if mode in ("auto", "publish"):
            # The post exists. Whether it is live is WordPress's to say: it may still be the draft sent earlier.
            try:
                known = {"status": str(WordPressConnector(cfg).get_post(int(meta["wp_post_id"])).get("status") or "")}
            except Exception:  # noqa: BLE001 - unreadable: judged by the mode, as before
                known = {}
        return {"ok": True, "deduplicated": True, "post_id": int(meta["wp_post_id"]),
                "url": str(meta.get("wp_url") or ""), **known,
                "next": "already pushed to WordPress — edit in WP or use the "
                        "elementor ops / a WP-refresh instead of re-publishing"}

    brief = meta.get("brief") if isinstance(meta.get("brief"), dict) else {}
    slug = _resolve_slug(art)
    base = ((art.site.base_url if art.site is not None else "") or "").strip().rstrip("/")
    url = f"{base}/{slug}" if base else ""
    featured_path, featured_alt, inpost, temps = _wp_images(meta)
    try:
        conn = WordPressConnector(cfg)
        tax = _article_taxonomy(conn, art, meta, brief)
        post = build_prepared_post(
            title=art.title or slug,
            markdown=art.content_md,
            url=url,
            faqs=_parse_faqs(meta.get("faqs") or brief.get("faqs")),
            categories=tax["categories"],
            tags=tax["tags"],
            meta_title=str(brief.get("meta_title") or ""),
            meta_description=str(brief.get("description") or meta.get("summary") or ""),
            canonical=url,
            slug=slug,
            featured_image_path=featured_path,
            featured_alt=featured_alt,
            inpost_images=inpost,
            cta=brief.get("cta") if isinstance(brief.get("cta"), dict) else None,
            entities=brief.get("entities") if isinstance(brief.get("entities"), list) else None,
            date_published=_iso(art.published_at or art.created_at),
            date_modified=_modified_iso(art),
            schema_extra=_schema_extra(art, meta, brief),
            focus_keyphrase=_focus_keyphrase(meta, brief),
            render_target="blocks",
        )
        if not post.categories:
            fallback = conn.default_category()
            if fallback:
                post.categories = [fallback]
        result = conn.publish(post, mode=mode)
    except Exception as exc:  # noqa: BLE001 — the push never fails the publish
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                "next": "fix WP config / outbound links / site reachability, then "
                        "re-run publish (the article stays published; the push is retried)"}
    finally:
        for tmp in temps:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    out: dict[str, Any] = {"ok": True, "post_id": result["id"],
                           "url": result.get("url", ""),
                           "status": result.get("status", ""),
                           "slug": result.get("slug", ""),
                           "categories": list(post.categories),
                           "tags": list(post.tags),
                           "category_source": tax.get("category_source", ""),
                           "render_target": "blocks"}
    if result.get("seo_meta"):
        out["seo_meta"] = result["seo_meta"]      # which SEO plugin's fields were writable (ADP-08)
    if result.get("featured_media"):
        out["featured_media"] = result["featured_media"]
    return out



_inflight_lock = threading.Lock()



_inflight: set[tuple[str, int]] = set()



def _claim(kind: str, article_id: int) -> bool:
    """Take the single-flight slot for (operation, article). False if one is already running in this
    process. A double-clicked Publish, or a console retry while the first call is still in flight,
    used to run twice and create two WordPress posts (the id was only saved AFTER the remote create);
    two concurrent generations both ran the LLM and both wrote (plan ENG-03 / ENG-04). Across
    processes too: the claim is mirrored in the `leases` table (lib/lease.py), which expires, so a killed
    worker cannot wedge an article."""
    with _inflight_lock:
        key = (kind, int(article_id))
        if key in _inflight:
            return False
        _inflight.add(key)
    # Cross-process: the same claim in the database, so a second uvicorn worker (or a pipeline process) cannot
    # run the same publish/generation. None = the table is unusable -> keep only the process-local guard.
    from lib import lease
    held = lease.claim(f"{kind}:{int(article_id)}")
    if held is False:
        with _inflight_lock:
            _inflight.discard(key)
        return False
    return True



def _release(kind: str, article_id: int) -> None:
    with _inflight_lock:
        _inflight.discard((kind, int(article_id)))
    from lib import lease
    lease.release(f"{kind}:{int(article_id)}")



@_article_tenant
def publish_article(article_id: int, mode: str = "draft", via: str = "api",
                    force: bool = False, enforce_cadence: bool = False) -> dict:
    """Publish decision (§5.11 draft default). Requires approved status. One publish per article at a
    time: a concurrent call returns `code: publish_in_progress` instead of racing the first."""
    if not _claim("publish", article_id):
        return {"error": f"article {article_id} is already being published",
                "next": "wait for the current publish to finish, then re-check the article's status",
                "code": "publish_in_progress"}
    try:
        return _svc()._publish_article_locked(article_id, mode=mode, via=via, force=force,
                                       enforce_cadence=enforce_cadence)
    finally:
        _release("publish", article_id)



def _publish_article_locked(article_id: int, mode: str = "draft", via: str = "api",
                            force: bool = False, enforce_cadence: bool = False) -> dict:
    """Publish decision (§5.11 draft default). Requires approved status.

    WordPress sites (site_type="wordpress") additionally push the article to
    WP in this same call — zero manual steps: approve -> publish -> post in
    WP with meta description, Article+FAQ JSON-LD, categories and the
    featured/in-post images. Best-effort fail-open: the status flip and cost
    finalization always succeed; the push outcome rides along as
    {"wp": {...}} and never raises (re-running publish retries the push).
    """
    init_db()
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is None:
            return _err(f"article {article_id} not found", "run generate_article first")

        site = art.site
        if site is not None:
            cadence = get_site_cadence_status(s, site)
            if cadence.get("require_approval", True) and art.status not in ("approved", "published"):
                return _err(
                    f"article {article_id} is '{art.status}' — publish requires 'approved' (operator approval required by site cadence settings)",
                    "gate: approve the article in the console or via POST /sdk/v1/articles/{id}/approve")
            # Enforcement is opt-in per call OR per site (Site.settings["enforce_cadence"]); the
            # console never sent the per-call flag, so the cadence it shows was advisory only.
            if (enforce_cadence or cadence.get("enforced")) and not force \
                    and not cadence.get("can_publish_now", True):
                next_time = cadence.get("next_allowed_at")
                freq = cadence.get("frequency")
                hours = round((cadence.get("seconds_remaining") or 0) / 3600, 1)
                return _err(
                    f"cadence limit reached for site '{site.slug}': {cadence.get('posts_in_window')} of "
                    f"{cadence.get('max_posts_per_cadence')} allowed post(s) already went out this '{freq}' "
                    f"window. Next slot opens at {next_time} ({hours}h remaining)",
                    "wait for cadence window or pass force=true to override")

        if art.status not in ("approved", "published"):
            return _err(
                f"article {article_id} is '{art.status}' — publish requires 'approved'",
                "gate: overall >=90 and every sub-score >=80, then POST /sdk/v1/articles/{id}/approve")
        if not (art.content_md or "").strip() and publish_requires_content():
            # Never push an empty page to a live site, whatever state it reached 'approved' in (ENG-10).
            return _err(f"article {article_id} has no content to publish",
                        "generate the article (or write its body) first")
        meta_check = art.meta if isinstance(art.meta, dict) else {}
        # Per-site trailing-24h publishing caps (seo-pack C3), checked before the status flip. An
        # already-published page (re-publish/refresh) and an explicit force override are exempt.
        if site is not None and not force and art.status != "published":
            from lib import programmatic
            rate = get_site_publishing_rate_status(s, site)
            violation = programmatic.rate_violation(meta_check, rate)
            if violation:
                return _err(f"publishing rate limit reached for site '{site.slug}': {violation}",
                            "wait for the 24-hour window to clear, raise the site's publishing_rate "
                            "caps, or pass force=true to override")
        # Every image row must carry alt text before it can go live (seo-pack C8). Dimensions are
        # warned about at publish and in the quality gate, never blocked.
        img_rows = meta_check.get("images") if isinstance(meta_check.get("images"), list) else []
        missing_alt = [r for r in img_rows if isinstance(r, dict)
                       and not str(r.get("alt") or r.get("alt_text") or "").strip()]
        if missing_alt and not force:
            return _err(f"article {article_id} has {len(missing_alt)} image(s) missing alt text",
                        "add descriptive alt text to meta.images[].alt, or pass force=true to override")
        publish_warnings: list[str] = []
        art.status = "published"
        # `published_at` is stamped below, once we know the page is actually LIVE: a WordPress draft is not a
        # publication, and stamping it here made cadence, decay and dateModified treat a draft as published (ENG-20).
        # §5.10-6 finalize the per-post cost ledger at publish. Spend is read
        # back from the ledger on demand — no denormalized cost_usd copy.
        totals = finalize(s, art.id)

        meta = dict(art.meta) if isinstance(art.meta, dict) else {}
        wp_state: dict | None = None
        site_type = (art.site.site_type if art.site is not None else "") or ""
        if site_type == "wordpress":
            # §5.9 first-try images: if the generator never staged any
            # (single-shot models skip _image_plan), generate them here so
            # the very first publish already carries featured + inline art.
            staging = _svc()._stage_images_for(art, meta, reason="publish")
            if meta.get("images"):
                meta["image_staging"] = {k: staging.get(k)
                                         for k in ("reason", "featured", "inpost",
                                                   "errors", "skipped")
                                         if staging.get(k) is not None}
                # §5.10-6 price AI image generations into the same ledger
                # (once — retries see image_costs_recorded and skip).
                img_usd = 0.0
                if not meta.get("image_costs_recorded"):
                    img_usd = sum(float(r.get("cost_usd") or 0.0)
                                  for r in (meta.get("images") or [])
                                  if isinstance(r, dict))
                    meta["image_costs_recorded"] = True
                # Single assignment AFTER every mutation so the staged rows
                # persist even if the push below fails, and record_cost's
                # commit flushes meta together with its ledger row. (Mutating
                # `meta` in place after an earlier commit is invisible to
                # SQLAlchemy: the in-memory committed object mutates too, so
                # history shows no net change and the UPDATE never fires.)
                art.meta = dict(meta)
                if img_usd > 0:
                    try:
                        record_cost(s, art.id, "image", round(img_usd, 6),
                                    detail={"slots": len(meta["images"]),
                                            "reason": "publish staging"})
                    except Exception:
                        pass
            wp_state = _svc()._wp_push(art, meta, mode)
            if wp_state.get("ok") and wp_state.get("post_id") and not wp_state.get("deduplicated"):
                meta["wp_post_id"] = wp_state["post_id"]
                meta["wp_url"] = wp_state.get("url") or ""
            # Kept on the article so the console can say that it never reached the site, and offer a retry.
            meta.pop("wp_error", None)
            if not wp_state.get("ok"):
                meta["wp_error"] = str(wp_state.get("error") or "WordPress did not accept the post")[:500]

        went_live = _is_live(wp_state, mode)
        base_url = ((art.site.base_url if art.site is not None else "") or "").strip()
        if wp_state is not None:
            if went_live:
                meta["wp_status"] = "publish"
                # Where visitors read it: not WordPress's own address when the site is served from somewhere else.
                meta["public_url"] = own_links.public_url(
                    str(meta.get("wp_url") or wp_state.get("url") or ""), base_url,
                    str(wp_state.get("slug") or "") or _resolve_slug(art))
            elif wp_state.get("status"):
                meta["wp_status"] = str(wp_state["status"]).lower()
            art.meta = dict(meta)
        if went_live and art.published_at is None:
            art.published_at = datetime.now(timezone.utc)
        # Image dimensions audit/warn (seo-pack C8) — computed after any publish-time staging.
        rows_now = meta.get("images") if isinstance(meta.get("images"), list) else []
        no_dims = 0
        for r in rows_now:
            if not isinstance(r, dict):
                continue
            try:
                ok_dims = int(r.get("width") or 0) > 0 and int(r.get("height") or 0) > 0
            except (TypeError, ValueError):
                ok_dims = False
            if not ok_dims:
                no_dims += 1
        if no_dims:
            publish_warnings.append(
                f"{no_dims} image(s) have no recorded width/height (layout shift risk)")
        payload: dict[str, Any] = {"mode": mode, "via": via, "live": went_live}
        if publish_warnings:
            payload["warnings"] = list(publish_warnings)
        if wp_state is not None:
            payload["wp"] = wp_state
        if meta.get("image_staging"):
            payload["image_staging"] = meta["image_staging"]
        s.add(AuditLog(article_id=art.id, site_id=art.site_id,
                       action="article.publish", payload=payload))
        s.commit()
        out: dict[str, Any] = {"id": art.id, "status": art.status, "mode": mode, "live": went_live,
                               "cost_usd": totals["total_usd"], "event": "article.published"}
        if publish_warnings:
            out["warnings"] = list(publish_warnings)
        if wp_state is not None:
            out["wp"] = wp_state
        elif site_type != "wordpress":
            delivery = _deliver_to_custom_site(art)
            if delivery is not None:
                out["delivery"] = delivery
        # §5.6 concrete URL submission (IndexNow + Bing WMT) — best-effort,
        # after the status flip; a ping failure never fails the publish.
        live_url = str((meta.get("public_url") if went_live else "") or (wp_state or {}).get("url") or "")
        if not live_url and base_url:
            live_url = f"{base_url.rstrip('/')}/{_resolve_slug(art)}"
        if live_url and not went_live:
            # A WordPress draft (or a failed push) has no public URL: pinging search engines about it
            # trains them to distrust the site's submissions and wastes the daily IndexNow quota (ENG-20).
            out["indexing"] = {"url": live_url, "skipped": "not live yet - published as a WordPress "
                               "draft, or the push failed; it is submitted when the post goes live"}
        elif live_url:
            out["indexing"] = _submit_live(art.site, live_url)
        return out
    finally:
        s.close()



_DELIVERY_KEYS = ("title", "slug", "url", "excerpt", "html", "markdown", "markdown_alternate",
                  "faq_html", "schema", "seo")



def _delivery_target(site) -> tuple[str, str]:
    """(webhook_url, signing_secret) for a custom site: its own `Site.settings.delivery`, else - for a
    single-site instance only - SITE_PUBLISH_WEBHOOK / SITE_PUBLISH_SECRET. In shared mode a process-global
    URL would push every tenant's articles to one site, so it is not used."""
    group = ((getattr(site, "settings", None) or {}).get("delivery")) if site is not None else None
    group = group if isinstance(group, dict) else {}
    settings = getattr(site, "settings", None) if site is not None else None
    url = secretbox.secret_value(settings, "delivery", "webhook_url").strip()
    secret = secretbox.secret_value(settings, "delivery", "secret").strip()
    if not url:
        from lib.site_env import is_shared_mode
        if not is_shared_mode():
            url = (os.environ.get("SITE_PUBLISH_WEBHOOK") or "").strip()
            secret = secret or (os.environ.get("SITE_PUBLISH_SECRET") or "").strip()
    return url, secret



def _deliver_to_custom_site(art: ArticleModel) -> dict | None:
    """Push the rendered article to a custom site's publish webhook when one is configured (ADP-04).
    Signed, retried, idempotent by delivery id. Returns None when nothing is configured (the pull route
    `GET /articles/{id}/content` is still the default); never raises, never fails the publish."""
    url, secret = _delivery_target(art.site)
    if not url:
        return None
    try:
        data = get_article(art.id, include_content=True)
        payload = {k: data.get(k) for k in _DELIVERY_KEYS if k in data}
        payload["article_id"] = art.id
        payload["event"] = "article.published"
        res = custom_site.deliver(payload, webhook_url=url, secret=secret)
        if res.get("status") != "ok":
            # Not delivered: keep it for a later retry (survives a crash and a down site) instead of losing it.
            try:
                from lib import outbox
                outbox.enqueue(art.site_id, art.id, url, payload, res.get("delivery_id") or "",
                               str(res.get("message") or ""))
                res = {**res, "queued": True}
            except Exception as exc:  # noqa: BLE001
                res = {**res, "queued": False, "queue_error": type(exc).__name__}
        s = get_session()
        try:
            s.add(AuditLog(article_id=art.id, site_id=art.site_id, action="article.delivery",
                           payload={k: res.get(k) for k in ("status", "status_code", "attempts", "delivery_id",
                                                             "signed", "message") if k in res}))
            s.commit()
        finally:
            s.close()
        return res
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "message": f"{type(exc).__name__}: {exc}"}



def _indexing_keys(site) -> dict:
    """This site's own IndexNow / Bing keys (Site.settings["indexing"]) as submit_published kwargs."""
    group = ((getattr(site, "settings", None) or {}).get("indexing")) if site is not None else None
    group = group if isinstance(group, dict) else {}
    settings = getattr(site, "settings", None) if site is not None else None
    return {"indexnow_key": secretbox.secret_value(settings, "indexing", "indexnow_key"),
            "bing_key": secretbox.secret_value(settings, "indexing", "bing_wmt_key")}



def _auto_index_on_publish(site) -> bool:
    """Whether this site wants IndexNow/Bing pings on publish (CON-05)."""
    group = ((getattr(site, "settings", None) or {}).get("indexing")) if site is not None else None
    group = group if isinstance(group, dict) else {}
    return bool(group.get("auto_index_on_publish", True))



def _submit_live(site, live_url: str) -> dict:
    """Tell the search engines about one live page, unless the site turned that off. Never raises."""
    if not live_url:
        return {"skipped": "no live url to submit"}
    if not _auto_index_on_publish(site):
        return {"url": live_url, "skipped": "turned off in the site's settings"}
    from lib.indexing import submit_published
    base = ((site.base_url if site is not None else "") or "").strip()
    try:
        return submit_published(live_url, site_url=base, **_indexing_keys(site))
    except Exception:  # noqa: BLE001 — never raise from a ping
        return {"url": live_url, "error": "submission failed"}



def _is_live(wp_state: dict | None, mode: str) -> bool:
    """Whether the publish put a PUBLIC page online, i.e. whether submitting its URL is meaningful.

    Custom sites have no push (the article is served by the site itself), so they count as live as before.
    For WordPress only a post that really went to the `publish` status counts; a draft, a failed push, and
    a deduplicated re-run (status unknown) are live only when this call asked for `auto`."""
    if wp_state is None:
        return True
    if not wp_state.get("ok"):
        return False
    status = str(wp_state.get("status") or "").lower()
    if status:
        return status == "publish"
    return mode in ("auto", "publish")



def _render_wp_body(conn, post) -> str:
    """Assemble a WordPress body for an EXISTING post: upload in-post images
    that are local paths, inject at their H2 anchors, append Article+FAQ
    JSON-LD. Mirrors the publish() body assembly for the refresh path."""
    from lib import wp_render

    uploaded = []
    for img in post.inpost_images:
        src = img.get("url") or img.get("src")
        if not src and img.get("path"):
            src = conn.upload_media(img["path"], img.get("alt", ""))["url"]
        if src:
            uploaded.append({"url": src, "alt": img.get("alt", ""),
                             "after_h2": img.get("after_h2")})
    in_blocks = getattr(post, "render_target", "blocks") == "blocks"
    body = wp_render.inject_inpost_images(post.html, uploaded)
    body += "\n" + wp_render.jsonld_script(post.article_schema, blocks=in_blocks)
    if post.faq_schema:
        body += "\n" + wp_render.jsonld_script(post.faq_schema, blocks=in_blocks)
    return body



@_article_tenant
def refresh_article(article_id: int, via: str = "api") -> dict:
    """Refresh an already-published article on its site (§5.11 decay path).

    WordPress (site_type="wordpress"): updates the EXISTING post in place —
    content + SEO meta + taxonomy + optional featured image — never creates a
    post and never changes its status (a refresh must not un-publish).
    Taxonomy follows publish: brief/meta override else the cached
    `meta["taxonomy"]` (derived on first publish), so a refresh re-applies
    the exact same categories/tags. Requires `meta.wp_post_id` (publish).

    Custom sites have no push: this re-renders the article and tells the caller
    to re-pull `GET /sdk/v1/articles/{id}/content` (or re-deliver the payload).
    """
    init_db()
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is None:
            return _err(f"article {article_id} not found", "run generate_article first")
        if not (art.content_md or "").strip():
            return _err(f"article {article_id} has no content",
                        "run generate_content first")
        meta = dict(art.meta) if isinstance(art.meta, dict) else {}
        site_type = (art.site.site_type if art.site is not None else "") or ""
        if site_type != "wordpress":
            return {"article_id": art.id, "ok": True, "event": "article.refreshed",
                    "render_target": "custom",
                    "next": "custom sites have no push — re-pull "
                            f"GET /sdk/v1/articles/{art.id}/content (or re-deliver "
                            "the payload to the site)"}
        post_id = meta.get("wp_post_id")
        if not post_id:
            return _err(f"article {article_id} has no wp_post_id",
                        "publish it first — the WP post id is stored on publish")

        from lib.wordpress import WPConfig, WordPressConnector, build_prepared_post

        cfg = _wp_config(art.site)
        if not (cfg.base_url and cfg.username and cfg.app_password):
            return _err("WordPress not configured",
                        "set WP_BASE_URL, WP_USERNAME, WP_APP_PASSWORD")
        brief = meta.get("brief") if isinstance(meta.get("brief"), dict) else {}
        slug = _resolve_slug(art)
        base = ((art.site.base_url if art.site is not None else "") or "").strip().rstrip("/")
        url = f"{base}/{slug}" if base else ""
        featured_path, featured_alt, inpost, temps = _wp_images(meta)
        is_elementor = str(meta.get("render_target") or "").lower() == "elementor"
        try:
            conn = WordPressConnector(cfg)
            tax = _article_taxonomy(conn, art, meta, brief)
            post = build_prepared_post(
                title=art.title or slug,
                markdown=art.content_md,
                url=url,
                faqs=_parse_faqs(meta.get("faqs") or brief.get("faqs")),
                categories=tax["categories"],
                tags=tax["tags"],
                meta_title=str(brief.get("meta_title") or ""),
                meta_description=str(brief.get("description") or meta.get("summary") or ""),
                canonical=url,
                slug=slug,
                featured_image_path=featured_path,
                featured_alt=featured_alt,
                inpost_images=inpost,
                cta=brief.get("cta") if isinstance(brief.get("cta"), dict) else None,
                entities=brief.get("entities") if isinstance(brief.get("entities"), list) else None,
                date_published=_iso(art.published_at or art.created_at),
                date_modified=_modified_iso(art),
                schema_extra=_schema_extra(art, meta, brief),
                focus_keyphrase=_focus_keyphrase(meta, brief),
                render_target="elementor" if is_elementor else "blocks",
            )
            body = _render_wp_body(conn, post)
            res = conn.update_post(int(post_id), post, body_html=body,
                                   featured_image_path=featured_path)
            if is_elementor:
                # An Elementor page renders from `_elementor_data`, NOT from post_content: updating only the
                # content left the visible page stale (ADP-09). Rewrite the document from the new content.
                from lib import wp_render
                from lib.elementor import ElementorClient, build_blog_page_data
                elementor_body = post.html + "\n" + wp_render.jsonld_script(post.article_schema)
                if post.faq_schema:
                    elementor_body += "\n" + wp_render.jsonld_script(post.faq_schema)
                res["elementor"] = ElementorClient(cfg).save_document(
                    int(post_id), build_blog_page_data(post.title, elementor_body, faqs=post.faqs),
                    page_settings={"hide_title": "yes"})
        except Exception as exc:  # noqa: BLE001 — refresh never raises
            return _err(f"wp refresh failed: {type(exc).__name__}: {exc}",
                        "check WP config / reachability, then re-run refresh")
        finally:
            for tmp in temps:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
        # Assign-before-commit: persists the cached meta["taxonomy"] decided
        # above (in-place mutation after an earlier commit would be invisible
        # to SQLAlchemy — same pattern as publish_article).
        art.meta = dict(meta)
        s.add(AuditLog(article_id=art.id, site_id=art.site_id, action="article.refresh",
                       payload={"wp_post_id": int(post_id), "via": via,
                                "url": res.get("url", ""),
                                "categories": list(post.categories),
                                "tags": list(post.tags)}))
        s.commit()
        # §5.6 re-ping after an in-place refresh (updated content +
        # dateModified bump) — same fail-open contract as publish.
        indexing: dict = {}
        if res.get("url"):
            if str(res.get("status") or "publish").lower() == "publish":
                indexing = _submit_live(art.site, own_links.public_url(res["url"], base, slug))
            else:
                indexing = {"url": res["url"], "skipped": "not live yet"}
        return {"article_id": art.id, "ok": True, "event": "article.refreshed",
                "render_target": "blocks", "wp_post_id": int(post_id),
                "url": res.get("url", ""), "status": res.get("status", ""),
                "categories": list(post.categories), "tags": list(post.tags),
                "category_source": tax.get("category_source", ""),
                "indexing": indexing}
    finally:
        s.close()



def _config_for_site(site_slug: str = ""):
    """(WPConfig, error) for a post-id operation, resolved from the NAMED site's own credentials (TEN-06).

    These routes take a bare WordPress post id, so there is no article to infer the tenant from. They used to
    read the process WP_* env - on a shared engine that is "whichever WordPress this process happens to name",
    and an operator could read or overwrite another tenant's post by id. Now: a site_slug selects that site's
    credentials; in shared mode it is mandatory; an isolated instance may still omit it (its env WP)."""
    from lib.site_env import is_shared_mode
    slug = (site_slug or "").strip()
    if not slug:
        if is_shared_mode():
            return None, _err("site_slug is required", "pass ?site_slug=<slug> - this engine serves several sites")
        return _wp_config(None), None
    init_db()
    s = get_session()
    try:
        site = _site_by_slug(s, slug)
        if site is None:
            return None, _err(f"site '{slug}' not found", "run list_sites for valid slugs")
        return _wp_config(site), None
    finally:
        s.close()



def wp_post(post_id: int, site_slug: str = "") -> dict:
    """Read a WordPress post back — raw content + registered SEO meta
    (Yoast/RankMath/AIOSEO) — for the refresh/decay path (verify an update,
    read before rewriting, or feed decay analysis). WordPress must be
    configured (WP_BASE_URL/WP_USERNAME/WP_APP_PASSWORD)."""
    from lib.wordpress import WordPressConnector

    cfg, problem = _config_for_site(site_slug)
    if problem:
        return problem
    if not (cfg.base_url and cfg.username and cfg.app_password):
        return _err("WordPress not configured",
                    "set the site's WordPress settings (or WP_BASE_URL, WP_USERNAME, WP_APP_PASSWORD)")
    try:
        return WordPressConnector(cfg).get_post(int(post_id))
    except Exception as exc:  # noqa: BLE001 — service never raises
        return _err(f"wp post read failed: {type(exc).__name__}: {exc}",
                    "check the post id, WP config, and site reachability")


def test_delivery(site_slug: str, webhook_url: str = "", secret: str = "") -> dict:
    """Send one harmless `event: "test"` message to a custom site's address (typed values, else the saved ones)."""
    init_db()
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        if site is None:
            return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")
        saved_url, saved_secret = _delivery_target(site)
    finally:
        s.close()
    url = webhook_url.strip() or saved_url
    # The saved secret is only ever used with the saved address, so a typed address cannot collect its signature.
    key = secret.strip() or (saved_secret if url == saved_url else "")
    if not url:
        return {"ok": False, "error": "Enter the address on your website that receives posts."}
    if not url.lower().startswith("https://"):
        return {"ok": False, "error": "The address must start with https://"}
    try:
        check_url(url)
    except Exception:  # noqa: BLE001 - every refusal means the same thing to the person testing
        return {"ok": False, "error": "This address could not be found on the public internet. Check the spelling."}
    res = custom_site.deliver({"event": "test", "title": "Test from ContentFTE", "slug": "contentfte-test"},
                              webhook_url=url, secret=key, max_attempts=1, timeout=12)
    if res.get("status") == "ok":
        return {"ok": True, "message": "Your website answered. New posts will arrive here when you publish."}
    why = str(res.get("message") or "")
    if why in ("HTTP 404", "HTTP 405"):
        return {"ok": False, "error": f"Your website has no page that accepts posts at this address ({why})."}
    if why in ("HTTP 401", "HTTP 403"):
        return {"ok": False, "error": f"Your website refused the message ({why}). Check that both sides use the same secret."}
    if why.startswith("HTTP "):
        return {"ok": False, "error": f"Your website answered with an error ({why})."}
    return {"ok": False, "error": "Your website did not answer. Check the address and that the site is online."}
