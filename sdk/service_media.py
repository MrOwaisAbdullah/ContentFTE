"""Image staging, regeneration and media access operations (ENG-22: split out of sdk/service.py)."""
from __future__ import annotations

import copy
import os
import shutil
import tempfile
from typing import Any

from lib import image_format, image_look, image_settings, services
from lib.cost_ledger import record_cost
from lib.db import Article, Article as ArticleModel, AuditLog, get_session, init_db

from sdk.service_articles import get_article
from sdk.service_core import _article_tenant, _budget_block, _content_sections, _err


def default_staging_dir() -> str:
    """Where staged images live when IMAGE_STAGING_DIR is not set: a per-DATABASE folder under the temp dir.

    The old shared `contentfte_images/` folder named files `article<id>_<slot>`, and article ids restart at 1 in
    every database, so two instances on one machine (or a dev DB and a test DB) overwrote each other's images
    (TEN-07). The folder is keyed by a hash of the database URL, so each database gets its own."""
    import hashlib
    from lib.db import database_url
    tag = hashlib.sha256(database_url().encode("utf-8")).hexdigest()[:10]
    return os.path.join(tempfile.gettempdir(), "contentfte_images", tag)



def _clean_alt(*candidates: Any, limit: int = 125) -> str:
    """First non-empty whitespace-collapsed candidate, cut to `limit` chars."""
    for c in candidates:
        text = " ".join(str(c or "").split()).strip()
        if text:
            return text[:limit]
    return ""


def _apply_image_dimensions(row: dict, local_path: str | None, res: dict) -> None:
    """Record width/height from the real local file (or the tool result); drop stale dims when unknown."""
    dims = image_format.dimensions_from_path(local_path) if local_path and os.path.isfile(local_path) else None
    if not dims:
        try:
            w = int(res.get("width") or 0)
            h = int(res.get("height") or 0)
            if w > 0 and h > 0:
                dims = {"width": w, "height": h}
        except (TypeError, ValueError):
            dims = None
    if dims:
        row["width"] = int(dims["width"])
        row["height"] = int(dims["height"])
    else:
        row.pop("width", None)
        row.pop("height", None)


def _stage_copy(src: str, art_id: int, slot: str, n: int = 0) -> str | None:
    """Copy a generated image to a stable staging path so the file survives
    past the NamedTemporaryFile that produced it (publish/refresh re-upload
    from meta.images later)."""
    try:
        d = os.environ.get("IMAGE_STAGING_DIR") or default_staging_dir()
        os.makedirs(d, exist_ok=True)
        ext = os.path.splitext(src)[1] or ".jpg"
        suffix = f"_{n}" if n else ""
        dst = os.path.join(d, f"article{art_id}_{slot}{suffix}{ext}")
        shutil.copyfile(src, dst)
        image_look.shrink(dst)
        return dst
    except Exception:
        return None



def _images_lost(rows: list) -> bool:
    """True when no row can be shown or uploaded any more: no remote address, and no file on this machine."""
    return not any(isinstance(r, dict) and (r.get("url") or r.get("image_url") or os.path.isfile(str(r.get("path") or "")))
                   for r in rows)


def picture_service_missing() -> str:
    """Why no picture can be made for the current site, "" when a service is connected. Half a Cloudflare connection
    says which half is missing: "not connected" sends someone who entered the account ID looking in the wrong place."""
    account, token = services.get("CLOUDFLARE_ACCOUNT_ID"), services.get("CLOUDFLARE_API_TOKEN")
    if (account and token) or os.environ.get("PEXELS_API_KEY"):
        return ""
    if account:
        return "no image provider credentials (the Cloudflare account ID is saved, CLOUDFLARE_API_TOKEN is missing)"
    if token:
        return "no image provider credentials (the Cloudflare token is saved, CLOUDFLARE_ACCOUNT_ID is missing)"
    return "no image provider credentials (CLOUDFLARE_API_TOKEN / PEXELS_API_KEY)"


def why_no_images(out: dict) -> str:
    """The reason a staging call made no picture, in one line; "" when the article has pictures."""
    if out.get("error"):
        return str(out["error"])[:300]
    if out.get("images"):
        return ""
    return str(out.get("skipped") or "; ".join(str(e) for e in out.get("errors") or []) or "no picture came back")[:300]


@image_settings.site_scoped(lambda art: getattr(getattr(art, "site", None), "settings", None))
def _stage_images_for(art: ArticleModel, meta: dict, *,
                      reason: str = "manual") -> dict:
    """Generate + stage featured/in-post images into meta.images (§5.9).

    Stock-first in-section in-post via _select_inpost_image; featured is
    AI-only. Section-aware: each in-post image is generated for one `## `
    section (its own prompt headline + summary, never the whole-article
    title) with `after_h2` set so publish injects it INLINE, before the
    FAQ. Skips cleanly with no provider credentials (CI/tests: zero
    network). Never raises — returns what happened."""
    if isinstance(meta.get("images"), list) and meta["images"]:
        if art.status == "published" or not _images_lost(meta["images"]):
            return {"skipped": "images already staged", "reason": reason}
        meta["images"] = []                          # every file is gone (a container was replaced): make them again
        meta.pop("image_costs_recorded", None)
    if image_look.background() != "gradient" and (absent := picture_service_missing()):
        return {"skipped": absent, "reason": reason}
    try:
        from tools.tools import _generate_image, _select_inpost_image
    except Exception as exc:  # noqa: BLE001 — fail-open contract
        return {"error": f"image tools unavailable: {exc}", "reason": reason}

    keyword = str(meta.get("keyword") or art.title or "").strip()
    title = str(art.title or "")
    summary = str(meta.get("summary") or "")
    rows: list[dict] = []
    out: dict[str, Any] = {"reason": reason, "featured": False,
                           "inpost": 0, "errors": []}

    if image_settings.featured_ai_allowed() or image_look.background() != "ai":
        try:
            res = _generate_image(keyword=keyword, title=title,
                                  summary=summary, slot="featured",
                                  hook=str(meta.get("image_hook") or ""))
        except Exception as exc:  # noqa: BLE001
            res = {"error": str(exc)}
    else:
        res = {"skipped": "image_preference=stock_only: no AI featured image"}
    if isinstance(res, dict) and res.get("image_url"):
        staged = _stage_copy(str(res["image_url"]), art.id, "featured") \
            or str(res["image_url"])
        alt = _clean_alt(res.get("alt_text"), res.get("alt"), summary, keyword, title) \
            or "Article featured image"
        row: dict[str, Any] = {"slot": "featured", "path": staged, "alt": alt}
        _apply_image_dimensions(row, staged, res)
        if res.get("source"):
            row["source"] = str(res["source"])[:120]
        if isinstance(res.get("cost_usd"), (int, float)):
            row["cost_usd"] = float(res["cost_usd"])
        if isinstance(res.get("qa"), dict):
            # Jev style pick + VLM lanes — the Wave-3 Media tab reads these.
            row["qa"] = res["qa"]
        rows.append(row)
        out["featured"] = True
    elif isinstance(res, dict) and (res.get("error") or res.get("skipped")):
        out["errors"].append(f"featured: {res.get('error') or res.get('skipped')}")

    sections = [s for s in _content_sections(art.content_md or "")
                if s["heading"]]
    words = len((art.content_md or "").split())
    want = 2 if words >= 1300 else 1
    pool = sections[1:] or sections
    picks: list[dict] = []
    if pool:
        picks = [pool[0]]
        if want == 2 and len(pool) > 1:
            picks.append(pool[-1])
    for i, sec in enumerate(picks):
        alt_ip = f"{keyword}: {sec['heading']}"[:125] if keyword \
            else sec["heading"][:125]
        try:
            r2 = _select_inpost_image(
                topic=sec["heading"] or keyword,
                section_summary=(sec["text"] or summary)[:600],
                alt_text=alt_ip)
        except Exception as exc:  # noqa: BLE001
            r2 = {"error": str(exc)}
        src = ""
        if isinstance(r2, dict):
            src = str(r2.get("image_url") or r2.get("url") or "")
        if src:
            local = os.path.isfile(src)
            staged = _stage_copy(src, art.id, "inpost", i) if local else None
            alt = _clean_alt(r2.get("alt_text"), r2.get("alt"), alt_ip,
                             sec["heading"], keyword, title) or "Article image"
            row = {"slot": "inpost", ("path" if (staged or local) else "url"):
                   staged or src, "alt": alt, "after_h2": sec["index"]}
            _apply_image_dimensions(row, staged if staged else (src if local else None), r2)
            if isinstance(r2.get("cost_usd"), (int, float)):
                row["cost_usd"] = float(r2["cost_usd"])
            if isinstance(r2.get("qa"), dict):
                # Jev style pick + VLM lanes — the Wave-3 Media tab reads these.
                row["qa"] = r2["qa"]
            rows.append(row)
            out["inpost"] += 1
        else:
            err = (r2 or {}).get("error") if isinstance(r2, dict) else "failed"
            out["errors"].append(
                f"inpost[{sec['heading'][:40]}]: {err or 'no image'}")
    if rows:
        meta["images"] = rows
    return out



@_article_tenant
def stage_images(article_id: int) -> dict:
    """Public op: stage images into meta.images when missing (§5.9).

    Wired REST `POST /sdk/v1/articles/{id}/stage-images` + MCP
    `contentfte_stage_images`. publish_article calls the same helper
    automatically, so this is for pre-approval visibility / retries."""
    init_db()
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is None:
            return _err(f"article {article_id} not found",
                        "submit one first: contentfte_submit_article")
        blocked = _budget_block(s, art)
        if blocked:
            return blocked
        meta = dict(art.meta) if isinstance(art.meta, dict) else {}
        out = _stage_images_for(art, meta, reason="manual")
        run = meta.get("run") if isinstance(meta.get("run"), dict) else {}
        if not meta.get("images") and run.get("state") == "done":
            # The article page shows why the last attempt made nothing; an older reason would contradict it.
            s.refresh(art)
            fresh = dict(art.meta) if isinstance(art.meta, dict) else {}
            if isinstance(fresh.get("run"), dict) and fresh["run"].get("state") == "done":
                art.meta = {**fresh, "run": {**fresh["run"], "image_error": why_no_images(out)}}
                s.commit()
        if meta.get("images"):
            # Mirror publish: record what this call did on the article. The
            # skip paths never set `featured`, so an idempotent re-call won't
            # clobber publish-time metadata.
            if out.get("featured") is not None:
                meta["image_staging"] = {k: out.get(k)
                                         for k in ("reason", "featured",
                                                   "inpost", "errors", "skipped")
                                         if out.get(k) is not None}
            img_usd = 0.0
            if not meta.get("image_costs_recorded"):
                img_usd = sum(float(r.get("cost_usd") or 0.0)
                              for r in (meta.get("images") or [])
                              if isinstance(r, dict))
                meta["image_costs_recorded"] = True
            # Single assignment AFTER every mutation: record_cost below
            # commits this flush together with its ledger row. Mutating
            # `meta` in place after an earlier commit is invisible to
            # SQLAlchemy (the in-memory committed object mutates too, so
            # history shows no net change and the UPDATE never fires).
            art.meta = dict(meta)
            if img_usd > 0:
                try:
                    record_cost(s, art.id, "image", round(img_usd, 6),
                                detail={"slots": len(meta["images"]),
                                        "reason": "manual staging"})
                except Exception:
                    pass
            s.add(AuditLog(article_id=art.id, site_id=art.site_id,
                           action="article.images",
                           payload={"event": "article.images_staged",
                                    **{k: out.get(k)
                                       for k in ("featured", "inpost",
                                                 "skipped", "errors")}}))
            s.commit()
        return {"id": art.id, "event": "article.images",
                "images": len(meta.get("images") or []), **out}
    finally:
        s.close()



def _find_image_row(meta_images: list, asked_name: str) -> dict | None:
    """The meta.images row whose ``path`` basename is *asked_name*.

    Mirrors the allowlist logic in ``get_article_image`` so the regenerate op
    can only ever target images the article actually references; remote-only
    rows (``url``, no local ``path``) are not regeneratable by name."""
    if not isinstance(meta_images, list):
        return None
    for row in meta_images:
        if not isinstance(row, dict):
            continue
        p = str(row.get("path") or "")
        if p and os.path.basename(p) == asked_name:
            return row
    return None



def regenerate_article_image(article_id: int, image_name: str) -> dict:
    """Re-generate one staged meta.images row (featured or inpost).

    - Only allowlisted by the article's own ``meta.images`` rows (path basename
      must match *image_name*).
    - Featured rows: re-run ``_generate_image`` with the same keyword/title/summary,
      copy to staging, replace the row in-place (keep slot/after_h2/alt).
    - Inpost rows: re-run ``_select_inpost_image`` using the section that the
      row's ``after_h2`` points to (heading + trimmed text as prompt), replace
      the row in-place (keep slot/after_h2/alt).
    - ``cost_usd`` and ``qa`` are overwritten from the new generation.
    - Best-effort: if no provider credentials, return ``skipped``; any error
      returns ``{"error": "...}`` but does NOT raise — the caller should surface
      the user a confirm dialog (spends credits) and a cost surface.
    - Never raises — returns what happened, just like ``_stage_images_for``.
    """
    init_db()
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is None:
            return _err(f"article {article_id} not found", "run list_articles first")
        blocked = _budget_block(s, art)
        if blocked:
            return blocked
        # Deep copy before mutating: a shallow copy shares the nested `images`
        # row objects with the committed value, so an in-place row edit would
        # compare EQUAL to the old meta and SQLAlchemy would never mark the
        # column dirty (no UPDATE fires — see the stage_images note).
        meta = copy.deepcopy(art.meta) if isinstance(art.meta, dict) else {}
        rows = meta.get("images") if isinstance(meta.get("images"), list) else []
        row = _find_image_row(rows, str(image_name or "").strip())
        if row is None:
            return _err(f"image '{image_name}' not found on article {article_id}",
                        "the article's meta.images rows are the allowlist")
        if image_look.background() != "gradient" and (absent := picture_service_missing()):
            return {"skipped": absent,
                    "reason": "regenerate", "featured": False, "inpost": 0,
                    "images": len(rows), "errors": []}
        slot = "inpost" if row.get("slot") == "inpost" else "featured"
        after_h2 = int(row.get("after_h2") or 0)
        keyword = str(meta.get("keyword") or art.title or "").strip()
        title = str(art.title or "")
        summary = str(meta.get("summary") or "")
        try:
            from tools.tools import _generate_image, _select_inpost_image
        except Exception as exc:  # noqa: BLE001 — fail-open contract
            return {"error": f"image tools unavailable: {exc}",
                    "reason": "regenerate", "featured": False, "inpost": 0,
                    "images": len(rows), "errors": []}

        ok = False
        err = ""
        res: dict[str, Any] = {}
        if slot == "featured":
            try:
                res = _generate_image(keyword=keyword, title=title,
                                      summary=summary, slot="featured",
                                  hook=str(meta.get("image_hook") or ""))
            except Exception as exc:  # noqa: BLE001
                res = {"error": str(exc)}
            res = res if isinstance(res, dict) else {}
            if res.get("image_url"):
                # Same staged name as stage-images: the file is replaced in
                # place, keeping slot/after_h2 and the row's position.
                row.pop("url", None)
                row["path"] = _stage_copy(str(res["image_url"]), art.id,
                                          "featured") or str(res["image_url"])
                ok = True
            else:
                err = str(res.get("error") or res.get("skipped") or "no image")
        else:  # slot == "inpost"
            # Reuse the section the row's after_h2 points at (1-based over all
            # H2s) — the same anchor publish injects before.
            sections = [sec for sec in _content_sections(art.content_md or "")
                        if sec["heading"]]
            target = next((sec for sec in sections if sec["index"] == after_h2),
                          None) or (sections[0] if sections else {})
            topic = str(target.get("heading") or keyword)
            try:
                res = _select_inpost_image(
                    topic=topic,
                    section_summary=str(target.get("text") or summary)[:600],
                    alt_text=str(row.get("alt") or topic)[:125])
            except Exception as exc:  # noqa: BLE001
                res = {"error": str(exc)}
            res = res if isinstance(res, dict) else {}
            src = str(res.get("image_url") or res.get("url") or "")
            if src:
                if os.path.isfile(src):  # freshly generated local file
                    row.pop("url", None)
                    row["path"] = _stage_copy(src, art.id, "inpost") or src
                else:  # remote stock: keep the URL, never a fake path
                    row.pop("path", None)
                    row["url"] = src
                ok = True
            else:
                err = str(res.get("error") or "no image")

        new_cost = 0.0
        if ok:
            # Cost and QA are overwritten from the new result (old scores are
            # stale the moment the file changed).
            if isinstance(res.get("cost_usd"), (int, float)):
                new_cost = float(res["cost_usd"])
            # Preserve the row's existing alt text; only fill a missing/empty one.
            if not _clean_alt(row.get("alt"), row.get("alt_text")):
                row["alt"] = _clean_alt(res.get("alt_text"), res.get("alt"), summary,
                                        keyword, title) or "Article image"
            local_new = row.get("path") if (row.get("path") and os.path.isfile(str(row.get("path")))) else None
            _apply_image_dimensions(row, local_new, res)
            row["cost_usd"] = new_cost
            row["qa"] = res["qa"] if isinstance(res.get("qa"), dict) else {}
            if res.get("source"):
                row["source"] = str(res["source"])[:120]
            meta["images"] = rows
            art.meta = meta  # single assignment, beside the audit row below
            if new_cost > 0:
                # A regenerate is a new spend: ledger it (the staged rows were
                # already counted once via image_costs_recorded).
                try:
                    record_cost(s, art.id, "image", round(new_cost, 6),
                                detail={"slot": slot, "reason": "regenerate"})
                except Exception:
                    pass
            via = f" (after_h2={after_h2})" if slot == "inpost" else ""
            detail = f"{slot} image '{image_name}'{via} regenerated"
            if new_cost:
                detail += f", cost=${new_cost:.4f}"
        else:
            detail = f"{slot} image '{image_name}' regenerate failed: {err}"
        s.add(AuditLog(article_id=art.id, site_id=art.site_id,
                       action="article.images",
                       payload={"event": "article.images_regenerated",
                                "slot": slot, "image": image_name,
                                "ok": ok, "detail": detail[:400]}))
        s.commit()
        return {"id": art.id, "event": "article.images",
                "images": len(meta.get("images") or []),
                "reason": "regenerate",
                "featured": slot == "featured" and ok,
                "inpost": 1 if (slot == "inpost" and ok) else 0,
                "errors": [] if ok else [err],
                "detail": detail}
    finally:
        s.close()



PREVIEWS_PER_DAY = 25
_PREVIEW_WIDTH = 1000


def preview_image(site_slug: str, image: dict | None = None, title: str = "") -> dict:
    """Make one test picture from image settings that need not be saved yet. Nothing is stored on any article.

    `image` replaces the site's saved image group for this one picture (null values are dropped), so the settings
    page can show what a choice does before it is saved. Returns the picture as a data URL."""
    import base64
    import io
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import func, select

    from lib import tenant
    from sdk.service_core import _site_by_slug, budget_status
    init_db()
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        if site is None:
            return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")
        budget = budget_status(s, site)
        if budget["exceeded"]:
            return {**_err("this site has used its spend limit for the month",
                           "raise the limit under AI key & limits, or wait until next month"), "code": "budget_exceeded"}
        since = datetime.now(timezone.utc) - timedelta(days=1)
        used = s.scalar(select(func.count(AuditLog.id)).where(
            AuditLog.site_id == site.id, AuditLog.action == "site.image_preview", AuditLog.created_at >= since)) or 0
        if used >= PREVIEWS_PER_DAY:
            return _err(f"{PREVIEWS_PER_DAY} test pictures were made for this site in the last 24 hours",
                        "try again tomorrow, or save the settings and make the picture on an article")
        saved = (site.settings or {}).get("image") if isinstance(site.settings, dict) else None
        group = image if isinstance(image, dict) else saved
        group = {k: v for k, v in (group or {}).items() if v is not None}
        latest = s.execute(select(ArticleModel.title).where(ArticleModel.site_id == site.id, ArticleModel.title != "")
                           .order_by(ArticleModel.id.desc()).limit(1)).scalar()
        subject = " ".join(str(title or "").split())[:200] or latest or "How to choose the right service for your business"
        with tenant.use_site(site_slug), image_settings.using(group):
            mode = image_look.background()
            if mode == "ai" and not (services.get("CLOUDFLARE_ACCOUNT_ID") and services.get("CLOUDFLARE_API_TOKEN")):
                return _err("AI pictures need a Cloudflare account ID and token",
                            "add both on the AI & engine page, or choose a stock photo or gradient")
            from tools.tools import preview_featured_image
            made = preview_featured_image(subject)
        if made.get("error") or not made.get("image_url"):
            return _err(str(made.get("error") or "no picture came back"), str(made.get("next") or "try again"))
        path = str(made["image_url"])
        try:
            from PIL import Image
            with Image.open(path) as img:
                size = {"width": img.width, "height": img.height}
                small = img.convert("RGB")
                small.thumbnail((_PREVIEW_WIDTH, _PREVIEW_WIDTH))
                buf = io.BytesIO()
                small.save(buf, "JPEG", quality=82)
        finally:
            if os.path.isfile(path):
                os.remove(path)
        cost = float(made.get("cost_usd") or 0.0)
        # cost_ledger rows need an article, and a test picture has none; the audit row carries the cost instead.
        s.add(AuditLog(site_id=site.id, action="site.image_preview",
                       payload={"model": str(made.get("model") or mode), "cost_usd": cost}))
        s.commit()
        return {"image": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii"),
                "title": subject, "source": made.get("source") or "", "model": made.get("model") or mode,
                # A stock search that finds nothing falls back to the AI model; say so instead of hiding it.
                "background": "ai" if str(made.get("model") or "").startswith("@cf/") else mode,
                "cost_usd": cost, "left_today": PREVIEWS_PER_DAY - used - 1, **size}
    finally:
        s.close()


def get_images(article_id: int) -> dict:
    data = get_article(article_id, include_content=True)
    if "error" in data:
        return data
    images = (data.get("meta") or {}).get("images", [])
    return {"images": images, "count": len(images)}



_IMAGE_MEDIA_TYPES = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".webp": "image/webp", ".gif": "image/gif",
}



def get_article_image(article_id: int, name: str) -> dict:
    """Resolve one staged `meta.images` file for static serving (Wave 3).

    The article's own `meta.images` rows are the complete allowlist: `name`
    is matched against each row's basename, so a request can never reach a
    file the article doesn't reference (and path traversal is a non-starter).
    Remote-only rows (`url`, no local `path`) are not servable — the console
    renders those from their source URL directly."""
    init_db()
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is None:
            return _err(f"article {article_id} not found", "run list_articles first")
        asked = str(name or "").strip()
        if (not asked or "/" in asked or "\\" in asked
                or os.path.basename(asked) != asked or asked in (".", "..")):
            return _err("invalid image name", "pass the file name only")
        rows = (art.meta or {}).get("images") or []
        for row in rows:
            if not isinstance(row, dict):
                continue
            p = str(row.get("path") or "")
            if not p or os.path.basename(p) != asked:
                continue
            if not os.path.isfile(p):
                return _err(f"image '{asked}' is no longer on disk",
                            "re-run stage-images to refresh meta.images")
            media_type = _IMAGE_MEDIA_TYPES.get(os.path.splitext(p)[1].lower())
            if media_type is None:
                return _err(f"'{asked}' is not a servable image type",
                            "jpg/png/webp/gif only")
            return {"path": p, "media_type": media_type,
                    "bytes": os.path.getsize(p)}
        return _err(f"image '{asked}' not found on article {article_id}",
                    "GET /articles/{id}/content for meta.images")
    finally:
        s.close()
