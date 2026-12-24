"""What happened to a post after it was sent to WordPress.

A post is normally sent as a WordPress draft and somebody publishes it there later. The engine is not told when that
happens, so it asks: `check_delivery` for one article (the console's "Check now"), `check_drafts` for every waiting
draft (scripts/check_wp_drafts.py, about once an hour). When the post is live its publish date and public address are
saved and the search engines are told, exactly as if it had gone live at publish time.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

from lib import own_links
from lib.db import Article, AuditLog, Site, get_session, init_db
from sdk.service_core import _article_tenant, _err, _iso, _resolve_slug, _svc, _wp_config, delivery_state

DELETED = "This post was deleted in WordPress. Publish it again to send a new one."
UNREACHABLE = "WordPress did not answer, so its status could not be checked. Try again in a moment."


def delivery_view(art: Article) -> dict:
    """The article's delivery for the console. Makes no requests."""
    state = delivery_state(art)
    meta = art.meta if isinstance(art.meta, dict) else {}
    base = ((art.site.base_url if art.site is not None else "") or "").strip().rstrip("/")
    slug = _resolve_slug(art)
    out = {"state": state, "error": str(meta.get("wp_error") or "") if state == "failed" else "",
           "wp_status": str(meta.get("wp_status") or ""), "url": "", "edit_url": "",
           "published_at": _iso(art.published_at)}
    if state == "live":
        if meta.get("wp_post_id") or meta.get("wp_url"):
            out["url"] = str(meta.get("public_url") or "") or own_links.public_url(
                str(meta.get("wp_url") or ""), base, slug, check=False)
        elif base:
            out["url"] = f"{base}/{slug}"
    if meta.get("wp_post_id"):
        wp = _wp_config(art.site).base_url
        if wp:
            out["edit_url"] = f"{wp}/wp-admin/post.php?post={int(meta['wp_post_id'])}&action=edit"
    return out


def _published_when(post: dict) -> datetime:
    """The moment WordPress says the post went live; now, when it does not say or names a future time."""
    now = datetime.now(timezone.utc)
    try:
        when = datetime.fromisoformat(str(post.get("date_gmt") or "").replace("Z", "+00:00"))
    except ValueError:
        return now
    when = when.replace(tzinfo=timezone.utc) if when.tzinfo is None else when
    return min(when, now)


def _is_deleted(exc: Exception) -> bool:
    """WordPress itself says there is no such post. A missing API or a site that is down is not that."""
    resp = getattr(exc, "response", None)
    if getattr(resp, "status_code", None) not in (404, 410):
        return False
    try:
        return str((resp.json() or {}).get("code") or "") == "rest_post_invalid_id"
    except Exception:  # noqa: BLE001
        return False


@_article_tenant
def check_delivery(article_id: int, via: str = "api") -> dict:
    """Ask WordPress what became of one sent post, and record it."""
    svc = _svc()
    if not svc._claim("publish", article_id):
        return {**_err(f"article {article_id} is being published right now", "check again when that has finished"),
                "code": "publish_in_progress"}
    try:
        return _check(article_id, via)
    finally:
        svc._release("publish", article_id)


def _check(article_id: int, via: str) -> dict:
    init_db()
    s = get_session()
    try:
        art = s.get(Article, article_id)
        if art is None:
            return _err(f"article {article_id} not found", "run list_articles for valid ids")
        meta = dict(art.meta) if isinstance(art.meta, dict) else {}
        before = delivery_state(art)
        if not before or not meta.get("wp_post_id"):
            return {"id": art.id, "ok": True, "checked": False, "delivery": delivery_view(art)}
        cfg = _wp_config(art.site)
        if not (cfg.base_url and cfg.username and cfg.app_password):
            return {"id": art.id, "ok": False, "checked": False, "delivery": delivery_view(art),
                    "error": "WordPress is not connected for this site."}
        from lib.wordpress import WordPressConnector
        try:
            post = WordPressConnector(cfg).get_post(int(meta["wp_post_id"]))
        except Exception as exc:  # noqa: BLE001 - an unreadable post changes nothing here
            if not _is_deleted(exc):
                return {"id": art.id, "ok": False, "checked": False, "delivery": delivery_view(art),
                        "error": UNREACHABLE}
            post = None

        if post is None:
            for key in ("wp_post_id", "wp_url", "public_url", "wp_status"):
                meta.pop(key, None)
            meta["wp_error"] = DELETED
            art.published_at = None
        else:
            status = str(post.get("status") or "").lower()
            meta["wp_status"] = status
            if status == "publish":
                meta["wp_url"] = str(post.get("url") or "") or str(meta.get("wp_url") or "")
                base = ((art.site.base_url if art.site is not None else "") or "").strip()
                meta["public_url"] = own_links.public_url(
                    meta["wp_url"], base, str(post.get("slug") or "") or _resolve_slug(art))
                meta.pop("wp_error", None)
                if art.published_at is None:
                    art.published_at = _published_when(post)
        art.meta = meta
        after = delivery_state(art)
        if after != before:
            s.add(AuditLog(article_id=art.id, site_id=art.site_id, action="article.delivery",
                           payload={"from": before, "to": after, "via": via}))
        s.commit()
        out = {"id": art.id, "ok": True, "checked": True, "changed": after != before, "delivery": delivery_view(art)}
        if after == "live" and before != "live":
            from sdk.service_publishing import _submit_live
            out["indexing"] = _submit_live(art.site, str(meta.get("public_url") or ""))
        return out
    finally:
        s.close()


def check_drafts(limit: int = 200) -> dict:
    """Every post still waiting as a WordPress draft, newest first. One unreachable site does not hold up the rest."""
    init_db()
    s = get_session()
    try:
        rows = s.execute(
            select(Article.id, Article.site_id, Article.status, Article.published_at, Article.meta)
            .join(Site, Site.id == Article.site_id)
            .where(Article.status == "published", Article.published_at.is_(None), Site.site_type == "wordpress")
            .order_by(Article.id.desc())).all()
        waiting = [(r.id, r.site_id) for r in rows if delivery_state(r) == "draft"][:limit]
    finally:
        s.close()
    out = {"waiting": len(waiting), "went_live": [], "failed": 0}
    down: set[int] = set()
    for article_id, site_id in waiting:
        if site_id in down:
            continue
        res = _svc().check_delivery(article_id, via="job")
        if not res.get("ok"):
            out["failed"] += 1
            if res.get("code") != "publish_in_progress":
                down.add(site_id)
        elif res.get("changed") and (res.get("delivery") or {}).get("state") == "live":
            out["went_live"].append(article_id)
    return out
