"""Background writing runs whose progress and errors are saved on the article, plus a site's setup status.

`meta["run"]` = {state, started_at, updated_at, finished_at?, error?, next?, code?}
    state: queued -> writing -> images -> done | failed
The console polls GET /articles/{id}/run. Before this, a background run that failed only wrote a log line, so the
person who started it saw an article that never changed.
"""
from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select

from lib import tenant
from lib.db import Article as ArticleModel, AuditLog, BrandProfile, get_session, init_db

from sdk.service_core import _article_tenant, _err, _site_by_slug, _svc, _wp_config, logger

ACTIVE = ("queued", "writing", "images")
# A run left for the engine by the assistant server (lib/engine_jobs.py) may wait for the engine's next look.
QUEUE_STALE_AFTER = timedelta(hours=24)
# Longer than any real step. A run that has not moved for this long was cut off (engine restart, crash).
STALE_AFTER = timedelta(minutes=30)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def run_view(meta: Any) -> dict | None:
    """The saved run, with a run that was cut off shown as failed instead of "writing" for ever."""
    run = meta.get("run") if isinstance(meta, dict) else None
    if not isinstance(run, dict) or not run.get("state"):
        return None
    if run["state"] in ACTIVE:
        try:
            moved = datetime.fromisoformat(str(run.get("updated_at") or run.get("started_at")))
        except ValueError:
            moved = None
        limit = QUEUE_STALE_AFTER if run["state"] == "queued" and run.get("job") else STALE_AFTER
        if moved is None or datetime.now(timezone.utc) - moved > limit:
            return {**run, "state": "failed", "code": "interrupted",
                    "error": "Writing stopped before it finished, most likely because the engine restarted.",
                    "next": "Start it again."}
    return dict(run)


def _set_run(article_id: int, state: str, **extra: Any) -> None:
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is None:
            return
        meta = dict(art.meta) if isinstance(art.meta, dict) else {}
        previous = meta.get("run") if isinstance(meta.get("run"), dict) else {}
        started = _now() if state == "queued" else (previous.get("started_at") or _now())
        run = {"state": state, "started_at": started, "updated_at": _now(), **extra}
        if state in ("done", "failed"):
            run["finished_at"] = run["updated_at"]
        meta["run"] = run
        art.meta = meta
        if state == "failed":
            s.add(AuditLog(article_id=art.id, site_id=art.site_id, action="article.run_failed",
                           payload={"error": str(extra.get("error") or "")[:300], "code": extra.get("code") or ""}))
        s.commit()
    finally:
        s.close()


def get_run(article_id: int) -> dict:
    init_db()
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is None:
            return _err(f"article {article_id} not found", "run list_articles first")
        return {"id": art.id, "status": art.status, "has_content": bool((art.content_md or "").strip()),
                "run": run_view(art.meta)}
    finally:
        s.close()


def _refuse_run(art: ArticleModel | None, article_id: int, regenerate: bool) -> dict | None:
    """Why writing can't start now, or None."""
    if art is None:
        return _err(f"article {article_id} not found", "run list_articles first")
    run = run_view(art.meta)
    if run and run["state"] in ACTIVE:
        return {**_err(f"article {article_id} is already being written", "wait for it to finish"), "code": "run_in_progress"}
    if art.status == "rejected":
        return {**_err(f"article {article_id} is rejected", "bring it back first"), "code": "invalid_state"}
    if (art.content_md or "").strip() and not regenerate:
        return {**_err(f"article {article_id} already has a draft", "pass regenerate=true to rewrite it"), "code": "invalid_state"}
    return None


def leave_for_engine(article_id: int, *, regenerate: bool = False, by: str = "", key_id: int | None = None) -> dict:
    """Queue the writing for the engine, from a process that has no AI keys of its own. Returns at once."""
    from lib import engine_jobs
    init_db()
    s = get_session()
    try:
        refused = _refuse_run(s.get(ArticleModel, article_id), article_id, regenerate)
    finally:
        s.close()
    if refused:
        return refused
    ticket = uuid.uuid4().hex[:12]                  # on both the article and the job, so an older job can't start this run
    _set_run(article_id, "queued", job=ticket, by=by)
    engine_jobs.add(engine_jobs.WRITE, article_id, {"ticket": ticket, "regenerate": regenerate, "by": by, "key_id": key_id})
    return {"id": article_id, "started": True, "run": {"state": "queued"}}


def is_waiting_for(article_id: int, ticket: str) -> bool:
    """True while the article still waits for exactly this job (not cancelled, restarted or written meanwhile)."""
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        run = run_view(art.meta) if art is not None else None
        return bool(run and run["state"] == "queued" and run.get("job") == ticket)
    finally:
        s.close()


@_article_tenant
def start_run(article_id: int, *, regenerate: bool = False) -> dict:
    """Check that a run can start and mark it queued. The caller then runs `run_instant_pipeline` in the background."""
    from lib import ai_provider
    init_db()
    s = get_session()
    try:
        refused = _refuse_run(s.get(ArticleModel, article_id), article_id, regenerate)
        if refused:
            return refused
    finally:
        s.close()
    if not ai_provider.status()["ready"]:
        problem = ai_provider.explain_failure(ai_provider.AINotConfigured())
        _set_run(article_id, "failed", **problem)
        return dict(problem)
    _set_run(article_id, "queued")
    return {"id": article_id, "started": True, "run": {"state": "queued"}}


async def run_instant_pipeline(article_id: int, regenerate: bool = False, pictures: bool = True) -> dict:
    """Write the article, then prepare its images, saving each step (and any failure) on the article. Without `pictures`
    they are left for the engine: this process runs on another computer, and the files would stay there."""
    try:
        _set_run(article_id, "writing")
        res = await _svc().generate_content(article_id, regenerate=regenerate)
        if "error" in res:
            logger.warning(f"run_instant_pipeline generate error on #{article_id}: {res}")
            _set_run(article_id, "failed", error=str(res["error"])[:600], next=str(res.get("next") or "")[:300],
                     code=str(res.get("code") or ""))
            return res
        if not pictures:
            from lib import engine_jobs
            _set_run(article_id, "done")
            await asyncio.to_thread(engine_jobs.add, engine_jobs.IMAGES, article_id)
            return {"id": article_id, "status": "drafted", "instant_ready": True}
        _set_run(article_id, "images")
        note = ""
        try:
            # In a thread: image generation is blocking, and on the event loop it froze every other request.
            staged = await asyncio.to_thread(_svc().stage_images, article_id)
            if isinstance(staged, dict):
                note = _svc().why_no_images(staged)
        except Exception as exc:  # noqa: BLE001 - a post without images is still a finished draft
            logger.warning(f"run_instant_pipeline image staging exception on #{article_id}: {exc}")
            note = str(exc)[:300]
        _set_run(article_id, "done", **({"image_error": note} if note else {}))
        return {"id": article_id, "status": "drafted", "instant_ready": True}
    except Exception as exc:  # noqa: BLE001
        logger.exception(f"run_instant_pipeline failed on #{article_id}: {exc}")
        try:
            _set_run(article_id, "failed", error=f"{type(exc).__name__}: {exc}"[:600], next="Start it again.")
        except Exception:  # noqa: BLE001 - the database itself is the problem
            logger.exception("could not save the failed run")
        return {"id": article_id, "error": str(exc)}


def run_instant_pipeline_in_thread(article_id: int, regenerate: bool = False, pictures: bool = True) -> dict:
    """`run_instant_pipeline` on an event loop of its own; hand THIS to BackgroundTasks (a plain function runs in a
    worker thread). Writing makes blocking calls (WordPress, Sheets, the database), and on the server's own loop each
    one froze every other request: the console showed "engine did not answer within 8s" while an article was written."""
    return asyncio.run(_svc().run_instant_pipeline(article_id, regenerate, pictures))


def update_brief(article_id: int, text: str, owner_evidence: str = "") -> dict:
    """Replace an article's pasted brief. The next write (or rewrite) follows it; existing text is not touched."""
    from lib import brief_parser
    parsed = brief_parser.parse(text)
    if not parsed:
        return {**_err("the brief is empty", "paste the brief text"), "code": "invalid_input"}
    init_db()
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is None:
            return _err(f"article {article_id} not found", "run list_articles first")
        run = run_view(art.meta)
        if run and run["state"] in ACTIVE:          # the writer saves its own copy of the brief when it finishes
            return {**_err(f"article {article_id} is being written", "wait for it to finish, then change the brief"),
                    "code": "run_in_progress"}
        apply_brief(art, parsed, owner_evidence)
        s.add(AuditLog(article_id=art.id, site_id=art.site_id, action="article.brief_edit",
                       payload={"found": parsed.get("found") or []}))
        s.commit()
        return {"id": art.id, "status": art.status, "found": parsed.get("found") or []}
    finally:
        s.close()


# Fields the parser owns: a new brief replaces them, so a line removed from the text is really gone.
_PARSED = ("operator_brief", "title", "keyword", "secondary_keywords", "related", "reader", "goal", "slug", "tags",
           "internal_links", "faq_count", "found", "owner_evidence", "source_transcript", "notes")


def apply_brief(art: ArticleModel, brief: dict, owner_evidence: str = "") -> None:
    """Store a parsed brief on an article row (no commit)."""
    meta = dict(art.meta) if isinstance(art.meta, dict) else {}
    old = meta.get("brief") if isinstance(meta.get("brief"), dict) else {}
    new = {**{k: v for k, v in old.items() if k not in _PARSED}, **brief}
    if owner_evidence.strip():
        new["owner_evidence"] = owner_evidence.strip()[:4000]
    meta["brief"] = new
    art.meta = meta
    if not (art.content_md or "").strip():          # nothing written yet: the brief also names the page
        if new.get("title"):
            art.title = str(new["title"])[:300]
        if new.get("slug"):
            art.slug = str(new["slug"])


def site_setup(site_slug: str) -> dict:
    """What a site still needs before posts can be written and published, in order. Reads the database only."""
    from lib import ai_provider, content_rules, services
    from sdk.keys import active_key_count
    from sdk.service_publishing import _delivery_target
    init_db()
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        if site is None:
            return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")
        settings = site.settings if isinstance(site.settings, dict) else {}
        with tenant.use_site(site_slug):
            ai = ai_provider.status()
            pictures = {"ai": bool(services.get("CLOUDFLARE_API_TOKEN") and services.get("CLOUDFLARE_ACCOUNT_ID")),
                        "account": bool(services.get("CLOUDFLARE_ACCOUNT_ID")),
                        "token": bool(services.get("CLOUDFLARE_API_TOKEN")),
                        "stock": bool(os.environ.get("PEXELS_API_KEY"))}
            searchable = bool(services.get("TAVILY_API_KEY"))
        wordpress = (site.site_type or "") == "wordpress"
        wp = _wp_config(site)
        articles = s.execute(select(func.count()).select_from(ArticleModel)
                             .where(ArticleModel.site_id == site.id)).scalar_one()
        if wordpress:
            connected = bool(wp.base_url and wp.username and wp.app_password)
        else:
            # Another website gets its posts in one of two ways: we send them to its address, or it fetches them with
            # a key. A site that already has published posts is working, however its owner connected it.
            connected = bool(site.base_url) and bool(
                _delivery_target(site)[0] or active_key_count(s, site.id)
                or s.execute(select(func.count()).select_from(ArticleModel)
                             .where(ArticleModel.site_id == site.id, ArticleModel.status == "published")).scalar_one())
        content = settings.get("content") if isinstance(settings.get("content"), dict) else {}
        branded = bool(str(content.get("brand_voice_prompt") or "").strip()) or s.execute(
            select(func.count()).select_from(BrandProfile).where(BrandProfile.site_id == site.id)).scalar_one() > 0
        rules = content_rules.settings_for(settings)
        steps = [
            {"key": "connect", "required": True, "done": connected},
            {"key": "ai", "required": True, "done": bool(ai["ready"])},
            {"key": "search", "required": False, "done": searchable},
            {"key": "voice", "required": False, "done": branded},
            {"key": "images", "required": False, "done": bool(settings.get("image"))},
            {"key": "automation", "required": False, "done": isinstance(settings.get("scheduler"), dict)},
            {"key": "first_article", "required": True, "done": articles > 0},
        ]
        return {"site": site.slug, "site_type": site.site_type or "", "steps": steps, "ai": ai,
                "pictures": pictures,
                "person_approves": rules["mode"] == "block" and rules["person_approves"],
                "ready": all(x["done"] for x in steps if x["required"] and x["key"] != "first_article")}
    finally:
        s.close()


def test_site_ai(site_slug: str, gemini_api_key: str = "") -> dict:
    from lib import ai_provider
    init_db()
    s = get_session()
    try:
        if _site_by_slug(s, site_slug) is None:
            return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")
    finally:
        s.close()
    with tenant.use_site(site_slug):
        return ai_provider.probe(gemini_api_key)
