"""§5.12 Custom-site SDK — REST routes (FastAPI APIRouter).

Thin HTTP layer over `sdk/service.py` (the canonical operations). MCP tools
consume the same service, so API and MCP behavior cannot drift.

Endpoints:
    POST /sdk/v1/articles                 -> submit brief/keyword
    GET  /sdk/v1/articles                 -> list articles (site_slug, status, limit, offset)
    GET  /sdk/v1/articles/{id}            -> status, scores, cost
    POST /sdk/v1/articles/{id}/generate   -> run real generation (briefed -> drafted)
    POST /sdk/v1/articles/{id}/approve    -> approve / needs_review
    POST /sdk/v1/articles/{id}/publish    -> mark published (approved only);
                                             site_type="wordpress" sites are
                                             pushed to WP in the same call
                                             ({"wp": {...}} in the response)
    POST /sdk/v1/articles/{id}/refresh    -> update an existing WP post in place
                                             (decay path; custom sites re-pull)
    GET  /sdk/v1/articles/{id}/content    -> unified delivery payload
                                              (html + markdown + meta + JSON-LD)
    GET  /sdk/v1/articles/{id}/images/{name} -> static-serve one staged
                                              meta.images file (row-name allowlist)
    GET  /sdk/v1/sites                    -> list sites
    POST /sdk/v1/sites                    -> create / update a site
    GET  /sdk/v1/sites/{slug}/health      -> site health
    GET  /sdk/v1/sites/{slug}/queue       -> keyword-ledger view (console; parity §B1)
    GET  /sdk/v1/sites/{slug}/brief       -> next briefable keyword (read-only peek)
    GET  /sdk/v1/sites/{slug}/research    -> research_data worksheet view (console)
    GET  /sdk/v1/sites/{slug}/briefs      -> content_briefs worksheet view (console)
    GET  /sdk/v1/logs                     -> audit + cost ledger view,
                                             limit/offset paged (console)
    PATCH /sdk/v1/articles/{id}/content   -> operator edit of content_md (console)
    POST /sdk/v1/run/{stage}              -> trigger a pipeline stage in the
                                              background (console; 409 on overlap)
    GET  /sdk/v1/stages                   -> stage history (stage.run audit rows)
                                              + live running set (console)
    GET  /sdk/v1/sites/{slug}/llms.txt    -> site llms.txt (§5.8 GEO) from published articles
    GET  /sdk/v1/wp/posts/{id}            -> read a WP post back (raw content + SEO meta)
    GET  /sdk/v1/elementor/available      -> Elementor REST meta probe (status body)
    GET  /sdk/v1/elementor/posts/{id}     -> current Elementor document (elements)
    POST /sdk/v1/elementor/posts/{id}     -> replace the document (elements, page_settings)
    POST /sdk/v1/elementor/articles/{id}/build -> compose article as Elementor doc

Auth: per-site API key via X-Site-Key header (SDK_MASTER_KEY, dev-open when
unset). Idempotency-Key honored on POST /articles (24h in-memory cache, bounded; see sdk/idempotency.py).
Webhook events returned in responses: article.ready / article.drafted /
article.approved (legacy: article.published) / article.needs_review. Every mutating action is
audit-logged by the service.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import threading
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import sdk.keys as site_keys
from sdk.errors import EngineHTTPError
import sdk.service as service
from sdk.auth import AuthContext, authenticate, current
from sdk.authz import authorize
from sdk.idempotency import IdempotencyCache

# `authorize` runs before every handler: it authenticates the key and, for site-scoped keys, enforces
# the route table in sdk/authz.py (unlisted routes are refused to site keys).
router = APIRouter(prefix="/sdk/v1", tags=["sdk"], dependencies=[Depends(authorize)])

logger = logging.getLogger("sdk.server")

_idempotency = IdempotencyCache(shared=True)


def _ctx() -> AuthContext:
    """Who is calling, as resolved by the router-level `authorize` dependency."""
    ctx = current()
    if ctx is None:  # defensive: handler reached without the router dependency
        raise HTTPException(status_code=500, detail="auth context missing")
    return ctx


def _check_site_key(x_site_key: str | None) -> str:
    """Kept so every handler still reads as "authenticated first". The real work happens once, in
    the router dependency (`sdk.authz.authorize`); this returns that result's label. Falls back to
    authenticating directly if the dependency somehow did not run."""
    ctx = current() or authenticate(x_site_key)
    return ctx.label


# Service error dicts may carry a machine-readable `code`; map it to the right HTTP status instead of
# the generic 404 (the article exists -- it's the request that can't be honoured).
_CODE_STATUS = {"budget_exceeded": 402, "article_limit_reached": 402, "gate_failed": 409, "existing_page": 409,
                "publish_in_progress": 409, "generation_in_progress": 409, "run_in_progress": 409,
                "ai_not_configured": 424, "ai_key_rejected": 424, "ai_quota": 429}


def _resolve(data: dict) -> dict:
    """Service error dicts become HTTP errors; success passes through."""
    if "error" in data:
        raise EngineHTTPError(data)
    return data


class ArticleSubmit(BaseModel):
    site_slug: str
    keyword: str | None = None
    brief: dict[str, Any] = {}
    instant: bool = False


class ArticleApprove(BaseModel):
    approved: bool = True
    note: str = ""
    # Override a failed quality gate. Audited; use only after reading the reasons.
    force: bool = False


class ArticlesDecide(BaseModel):
    ids: list[int]
    decision: str                       # approve | send_back | reject | reopen
    reason: str = ""                    # needed for send_back and reject; the writer reads it
    keep_topic: bool = False            # reject only: write a new article on the same topic later


class Chosen(BaseModel):
    ids: list[int]


class TopicsAdd(BaseModel):
    topics: list[str | dict[str, Any]]  # words, or {keyword, intent, reason}
    approve: bool = True
    allow_overlap: bool = False


class TopicsDecide(BaseModel):
    ids: list[int]
    decision: str                       # approve | reject | later
    reason: str = ""


class TopicEdit(BaseModel):
    keyword: str | None = None
    intent: str | None = None
    reason: str | None = None


class ArticleGenerate(BaseModel):
    regenerate: bool = False  # true = rewrite an article that already has content


class ArticlePublish(BaseModel):
    mode: str = "draft"  # draft (default for new sites) | publish
    force: bool = False
    enforce_cadence: bool = False


class SiteUpsert(BaseModel):
    slug: str
    name: str = ""
    site_type: str = ""  # custom | wordpress; empty = keep existing (create defaults to custom)
    base_url: str = ""
    settings: dict[str, Any] | None = None


class ContentPatch(BaseModel):
    content_md: str
    note: str = ""


class StageRunRequest(BaseModel):
    site_slug: str | None = None


class ElementorSave(BaseModel):
    elements: list[dict[str, Any]]
    page_settings: dict[str, Any] | None = None
    post_type: str = "posts"  # posts | pages (whitelisted in the service)
    site_slug: str = ""       # whose WordPress credentials to use (required on a multi-site engine)


class ElementorBuild(BaseModel):
    post_id: int | None = None  # omit → create (or reuse meta.wp_post_id)
    mode: str = "draft"  # draft (default) | auto


@router.post("/articles")
def submit_article(
    body: ArticleSubmit,
    background_tasks: BackgroundTasks,
    x_site_key: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
) -> dict:
    site_key = _check_site_key(x_site_key)
    # A site key may only submit to its own site (naming another is a 403; omitting means "mine").
    site_slug = _ctx().scoped_site(body.site_slug)
    body_hash = hashlib.sha256(body.model_dump_json().encode()).hexdigest()
    cache_key = None
    if idempotency_key:
        # Includes the site: two clients can pick the same label and Idempotency-Key.
        cache_key = hashlib.sha256(
            f"{site_key}:{site_slug}:{idempotency_key}:{body_hash}".encode()).hexdigest()
        replay = _idempotency.get(cache_key)
        if replay is not None:
            return replay
    result = service.submit_article(site_slug, keyword=body.keyword or "", brief=body.brief,
                                    create_site=service._may_autocreate_site(site_slug))
    if "error" in result:
        raise EngineHTTPError(result, 400)
    if body.instant and "id" in result:
        # The article is kept whatever happens here; a refusal (no AI key, already written) is reported beside it.
        started = service.start_run(result["id"])
        if "error" in started:
            result["instant_error"] = {k: started[k] for k in ("error", "next", "code") if k in started}
        else:
            background_tasks.add_task(service.run_instant_pipeline_in_thread, result["id"])
        result["instant_triggered"] = "error" not in started
    if cache_key:
        _idempotency.set(cache_key, result)
    return result


@router.get("/articles/stats")
def article_stats(site_slug: str = "", since_days: int = 30,
                  x_site_key: str | None = Header(default=None)) -> dict:
    """Aggregated real (engine-backed) stats for the console (Overview,
    Sites, Insights): counts by status, quality aggregates, word totals,
    spend totals, and a per-day created series for the velocity chart.
    """
    _check_site_key(x_site_key)
    site_slug = _ctx().scoped_site(site_slug)
    return _resolve(service.article_stats(site_slug=site_slug,
                                          since_days=since_days))


@router.get("/articles")
def list_articles(site_slug: str = "", status: str = "", limit: int = 100,
                  offset: int = 0, q: str = "", sort: str = "created_at",
                  order: str = "desc", has_images: bool = False, delivery: str = "",
                  x_site_key: str | None = Header(default=None)) -> dict:
    """List articles newest-first, optionally scoped to a site and/or status.

    Powers the custom-site content loader: enumerate a site's published
    articles, then GET /articles/{id}/content for each.
    """
    _check_site_key(x_site_key)
    site_slug = _ctx().scoped_site(site_slug)
    return _resolve(service.list_articles(site_slug=site_slug, status=status,
                                          limit=limit, offset=offset, q=q,
                                          sort=sort, order=order,
                                          has_images=has_images, delivery=delivery))


@router.get("/articles/{article_id}")
def get_article(article_id: int, x_site_key: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    return _resolve(service.get_article(article_id))


@router.post("/articles/{article_id}/generate")
def generate_article(article_id: int, body: ArticleGenerate | None = None,
                     x_site_key: str | None = Header(default=None)) -> dict:
    """Run real generation for a submitted article (briefed -> drafted, §5.5).
    Long-running (LLM, typically 30-120s) — idempotent: articles that
    already have content return as-is unless regenerate=true."""
    _check_site_key(x_site_key)
    # Its own loop in this worker thread: generation makes blocking calls that would freeze the server's loop.
    result = asyncio.run(service.generate_content(article_id, regenerate=bool(body and body.regenerate)))
    if "error" in result:
        if result.get("code") in _CODE_STATUS:
            raise EngineHTTPError(result)
        if "not found" in result["error"]:
            raise EngineHTTPError(result, 404)
        if result["error"].startswith(("generation failed", "agent returned",
                                       "generated content")):
            raise EngineHTTPError(result, 502)
        raise EngineHTTPError(result, 400)
    return result


@router.post("/articles/{article_id}/judge")
def judge_article(article_id: int, x_site_key: str | None = Header(default=None)) -> dict:
    """The built-in judge reads the current text now and saves its review. Long-running (one LLM call, sometimes two)."""
    _check_site_key(x_site_key)
    return _resolve(asyncio.run(service.judge_article(article_id)))


class BriefText(BaseModel):
    text: str = Field(max_length=12_000)
    owner_evidence: str = Field(default="", max_length=4_000)


@router.post("/briefs/parse")
def parse_brief(body: BriefText, x_site_key: str | None = Header(default=None)) -> dict:
    """What the engine reads out of a pasted brief. Saves nothing."""
    _check_site_key(x_site_key)
    from lib import brief_parser
    parsed = brief_parser.parse(body.text)
    parsed.pop("operator_brief", None)
    return parsed


@router.put("/articles/{article_id}/brief")
def put_brief(article_id: int, body: BriefText, x_site_key: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    return _resolve(service.update_brief(article_id, body.text, body.owner_evidence))


@router.get("/articles/{article_id}/material")
def get_material(article_id: int, x_site_key: str | None = Header(default=None)) -> dict:
    """The three questions for the owner, their answers, and the transcripts or pages on file."""
    _check_site_key(x_site_key)
    return _resolve(service.material_view(article_id))


class Answer(BaseModel):
    question: str = Field(max_length=300)
    answer: str = Field(max_length=4_000)


class Answers(BaseModel):
    answers: list[Answer] = Field(max_length=10)


@router.post("/articles/{article_id}/answers")
def post_answers(article_id: int, body: Answers, x_site_key: str | None = Header(default=None),
                 x_operator: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    return _resolve(service.save_answers(article_id, [a.model_dump() for a in body.answers], by=_actor(x_operator)))


class Source(BaseModel):
    kind: str = Field(default="transcript", max_length=20)
    owner: str = Field(default="", max_length=20)
    url: str = Field(default="", max_length=500)
    title: str = Field(default="", max_length=300)
    text: str = Field(max_length=130_000)


@router.post("/articles/{article_id}/sources")
def post_source(article_id: int, body: Source, x_site_key: str | None = Header(default=None),
                x_operator: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    return _resolve(service.save_source(body.model_dump(), article_id=article_id, by=_actor(x_operator)))


@router.delete("/articles/{article_id}/sources/{source_id}")
def remove_source(article_id: int, source_id: str, x_site_key: str | None = Header(default=None),
                  x_operator: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    return _resolve(service.delete_source(article_id, source_id[:40], by=_actor(x_operator)))


@router.get("/articles/{article_id}/run")
def get_run(article_id: int, x_site_key: str | None = Header(default=None)) -> dict:
    """Progress of the background run: queued, writing, images, done or failed (with the reason)."""
    _check_site_key(x_site_key)
    return _resolve(service.get_run(article_id))


@router.post("/articles/{article_id}/run")
def start_run(article_id: int, background_tasks: BackgroundTasks, body: ArticleGenerate | None = None,
              x_site_key: str | None = Header(default=None)) -> dict:
    """Write the article and prepare its images in the background; returns at once. Poll GET .../run."""
    _check_site_key(x_site_key)
    regenerate = bool(body and body.regenerate)
    result = _resolve(service.start_run(article_id, regenerate=regenerate))
    background_tasks.add_task(service.run_instant_pipeline_in_thread, article_id, regenerate)
    return result


@router.post("/articles/{article_id}/approve")
def approve_article(article_id: int, body: ArticleApprove,
                    x_site_key: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    result = service.approve_article(article_id, approved=body.approved,
                                     note=body.note, via="sdk", force=body.force)
    if result.get("code") == "gate_failed":
        # 409, not the generic 404 _resolve() would give: the article exists, its state
        # just doesn't pass. The reasons are in `detail` so any client can show them.
        raise EngineHTTPError(result, 409)
    return _resolve(result)


@router.get("/articles/{article_id}/gate")
def article_gate(article_id: int, check_links: bool | None = None,
                 x_site_key: str | None = Header(default=None)) -> dict:
    """Run the deterministic quality gate without approving (read-only): blocking failures,
    warnings and per-gate detail. `check_links=true` also HEADs every external link."""
    _check_site_key(x_site_key)
    return _resolve(service.check_article_gate(article_id, check_links=check_links))


@router.post("/articles/{article_id}/publish")
def publish_article(article_id: int, body: ArticlePublish | None = None,
                    x_site_key: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    result = service.publish_article(article_id,
                                     mode=(body.mode if body else "draft"),
                                     via="sdk",
                                     force=(body.force if body else False),
                                     enforce_cadence=(body.enforce_cadence if body else False))
    if "error" in result:
        err_msg = str(result["error"])
        if "cadence limit reached" in err_msg.lower():
            raise EngineHTTPError(result, 429)
        if "requires 'approved'" in err_msg or result.get("code") == "publish_in_progress":
            raise EngineHTTPError(result, 409)
        raise EngineHTTPError(result, 404)
    return result


@router.post("/articles/{article_id}/refresh")
def refresh_article(article_id: int, x_site_key: str | None = Header(default=None)) -> dict:
    """Refresh an already-published article on its site (§5.11 decay path).

    WordPress: updates the existing post in place (content + SEO meta +
    taxonomy) — never creates, never un-publishes. Custom sites: no push —
    re-pull GET /articles/{id}/content.
    """
    _check_site_key(x_site_key)
    return _resolve(service.refresh_article(article_id, via="sdk"))


@router.post("/articles/{article_id}/check-delivery")
def check_delivery(article_id: int, x_site_key: str | None = Header(default=None)) -> dict:
    """Ask WordPress whether a post sent as a draft has been published there (runs by itself about once an hour)."""
    _check_site_key(x_site_key)
    result = service.check_delivery(article_id, via="sdk")
    if result.get("code") == "publish_in_progress":
        raise EngineHTTPError(result, 409)
    return result if "ok" in result else _resolve(result)


@router.post("/articles/{article_id}/stage-images")
def stage_images(article_id: int, x_site_key: str | None = Header(default=None)) -> dict:
    """Stage featured/in-post images into meta.images (§5.9).

    Publish does this automatically when the article has no images yet;
    this route exists for pre-approval visibility and retries. No provider
    credentials (CLOUDFLARE_API_TOKEN / PEXELS_API_KEY) -> clean skip.
    """
    _check_site_key(x_site_key)
    return _resolve(service.stage_images(article_id))


@router.post("/articles/{article_id}/images/{name}/regenerate")
def regenerate_article_image(article_id: int, name: str,
                             x_site_key: str | None = Header(default=None)) -> dict:
    """Regenerate one staged meta.images row (featured / inpost).

    Re-runs the AI image generation for that slot and replaces the row in
    ``meta.images`` in-place. Cost and QA are overwritten from the new result.
    Best-effort: if no provider credentials, returns ``skipped``; any error
    returns ``{"error", "next"}`` without raising — the caller should surface
    the user a confirm dialog (spends credits) and a cost surface.

    The *name* must match the allowlisted row's ``path`` basename (same rule as
    ``GET /articles/{id}/images/{name}``) so a request can never reach an image
    the article doesn't reference.

    Returns:
        dict: {"id", "event": "article.images", "images", "featured", "inpost",
        "errors"?, "detail"} or {"error", "next"}.
    """
    _check_site_key(x_site_key)
    return _resolve(service.regenerate_article_image(article_id, name))


@router.get("/articles/{article_id}/content")
def get_content(article_id: int, x_site_key: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    return _resolve(service.get_article(article_id, include_content=True))


@router.get("/articles/{article_id}/images/{name}")
def get_article_image(article_id: int, name: str,
                      x_site_key: str | None = Header(default=None)) -> FileResponse:
    """Static-serve one staged meta.images file (console Media gallery).

    Allowlisted by the article's own meta.images rows; the console proxies
    these bytes to the browser so the page never needs the X-Site-Key."""
    _check_site_key(x_site_key)
    result = service.get_article_image(article_id, name)
    if "error" in result:
        raise EngineHTTPError(result, 404)
    return FileResponse(result["path"], media_type=result["media_type"],
                        headers={"Cache-Control": "private, max-age=60"})


@router.post("/articles/decide")
def decide_articles(body: ArticlesDecide, x_site_key: str | None = Header(default=None),
                    x_operator: str | None = Header(default=None)) -> dict:
    """Approve, send back, reject or bring back up to 50 articles, each with its own result. Approving runs the quality
    checks on every article; one that fails stays as it was and is listed with the reasons. Nothing is forced."""
    _check_site_key(x_site_key)
    return _resolve(service.decide_articles(body.ids, body.decision, body.reason, keep_topic=body.keep_topic,
                                            by=_actor(x_operator), site_slug=_ctx().scoped_site("")))


@router.post("/articles/delete")
def delete_articles(body: Chosen, x_site_key: str | None = Header(default=None),
                    x_operator: str | None = Header(default=None)) -> dict:
    """Delete up to 50 articles. Published ones and ones being written are left out and named in the answer."""
    _check_site_key(x_site_key)
    return _resolve(service.delete_articles(body.ids, by=_actor(x_operator), site_slug=_ctx().scoped_site("")))


@router.delete("/articles/{article_id}")
def delete_article(article_id: int, x_site_key: str | None = Header(default=None),
                   x_operator: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    return _resolve(service.delete_article(article_id, by=_actor(x_operator)))


@router.patch("/keywords/{keyword_id}")
def edit_keyword(keyword_id: int, body: TopicEdit, x_site_key: str | None = Header(default=None),
                 x_operator: str | None = Header(default=None)) -> dict:
    """Change a topic's wording, search intent or reason. Its numbers, proof and history stay."""
    _check_site_key(x_site_key)
    return _resolve(service.edit_keyword(keyword_id, body.model_dump(exclude_none=True), by=_actor(x_operator)))


@router.delete("/keywords/{keyword_id}")
def delete_keyword(keyword_id: int, x_site_key: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    return _resolve(service.delete_keyword(keyword_id))


@router.post("/keywords/{keyword_id}/prioritize")
def prioritize_keyword(keyword_id: int, x_site_key: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    return _resolve(service.prioritize_keyword(keyword_id))


@router.get("/sites")
def list_sites(x_site_key: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    result = service.list_sites()
    ctx = _ctx()
    if not ctx.is_platform:  # a site key sees its own site and nothing else
        result["sites"] = [x for x in result["sites"] if x["slug"] == ctx.site_slug]
        result["count"] = len(result["sites"])
    return result


@router.post("/sites")
def upsert_site(body: SiteUpsert, x_site_key: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    return service.upsert_site(body.slug, name=body.name,
                               site_type=body.site_type, base_url=body.base_url,
                               settings=body.settings)


class PlatformSettingsBody(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    clear: list[str] = Field(default_factory=list)
    verify: bool = False        # ask each provider first; a key it refuses is not saved (lib/key_check.py)


class EngineCreateBody(BaseModel):
    name: str
    kind: str = "own-keys"


class EngineUpdateBody(BaseModel):
    name: str | None = None
    settings: dict[str, Any] = Field(default_factory=dict)
    verify: bool = False        # as in PlatformSettingsBody


def _engine_result(out: dict) -> dict:
    if "error" in out:
        raise HTTPException(status_code=int(out.get("status") or 400), detail=out["error"])
    return out


@router.get("/engines")
def get_engines(x_site_key: str | None = Header(default=None)) -> dict:
    """The named engines set up in the console. Platform key only; never returns a secret."""
    _check_site_key(x_site_key)
    from lib import engines
    return engines.list_engines()


@router.post("/engines")
def post_engine(body: EngineCreateBody, x_site_key: str | None = Header(default=None)) -> dict:
    label = _check_site_key(x_site_key)
    from lib import engines
    return _engine_result(engines.create(body.name, body.kind, actor=str(label or "")))


@router.put("/engines/{engine_slug}")
def put_engine(engine_slug: str, body: EngineUpdateBody, x_site_key: str | None = Header(default=None)) -> dict:
    label = _check_site_key(x_site_key)
    from lib import engines
    notes: list[str] = []
    if body.verify:
        from lib import key_check, services
        group = body.settings.get("services") if isinstance(body.settings.get("services"), dict) else {}
        ai = body.settings.get("ai") if isinstance(body.settings.get("ai"), dict) else {}
        typed = {name: group.get(field) for name, field in services.FIELDS.items()}
        typed["GEMINI_API_KEY"] = ai.get("gemini_api_key")
        refused, unchecked = key_check.check(typed)
        if refused:
            raise HTTPException(status_code=400, detail=" ".join([*refused.values(), "Nothing was saved."]))
        notes = list(unchecked.values())
    out = _engine_result(engines.update(engine_slug, body.settings, name=body.name, actor=str(label or "")))
    return {**out, "notes": notes} if notes else out


@router.delete("/engines/{engine_slug}")
def delete_engine(engine_slug: str, x_site_key: str | None = Header(default=None)) -> dict:
    label = _check_site_key(x_site_key)
    from lib import engines
    return _engine_result(engines.delete(engine_slug, actor=str(label or "")))


@router.get("/platform/settings")
def get_platform_settings(x_site_key: str | None = Header(default=None)) -> dict:
    """Engine-wide settings for the console's Engine settings page. Platform key only; never returns a secret."""
    _check_site_key(x_site_key)
    from lib import platform_settings
    return platform_settings.view()


@router.put("/platform/settings")
def put_platform_settings(body: PlatformSettingsBody, x_site_key: str | None = Header(default=None)) -> dict:
    label = _check_site_key(x_site_key)
    from lib import platform_settings
    notes: list[str] = []
    if body.verify:
        from lib import key_check
        refused, unchecked = key_check.check(body.values)
        if refused:
            raise HTTPException(status_code=400, detail=" ".join([*refused.values(), "Nothing was saved."]))
        notes = list(unchecked.values())
    out = platform_settings.save(body.values, body.clear, actor=str(label or ""))
    if "error" in out:
        raise HTTPException(status_code=400, detail=out["error"])
    return {**out, "notes": notes} if notes else out


class ProvisionRequest(BaseModel):
    slug: str = Field(max_length=63)
    name: str = Field(default="", max_length=200)
    site_type: str = "custom"           # custom | wordpress
    base_url: str = Field(default="", max_length=300)
    settings: dict[str, Any] | None = None
    key_label: str = Field(default="", max_length=120)
    key_scopes: list[str] | None = None  # default: read + write
    rotate_key: bool = False
    check_health: bool = True


@router.post("/provision")
def provision_site(body: ProvisionRequest, x_site_key: str | None = Header(default=None)) -> dict:
    """Onboard a site in one call: create/update it, mint its scoped API key (shown once) and check that it can
    reach its CMS. Idempotent. Platform key only."""
    _check_site_key(x_site_key)
    result = service.provision_site(
        body.slug, name=body.name, site_type=body.site_type, base_url=body.base_url, settings=body.settings,
        key_label=body.key_label, key_scopes=body.key_scopes, rotate_key=body.rotate_key,
        check_health=body.check_health, via="sdk")
    if "error" in result:
        raise EngineHTTPError(result, 400 if "invalid" in result["error"] or "unknown scope" in result["error"] else None)
    return result


@router.delete("/sites/{site_slug}")
def delete_site(site_slug: str, x_site_key: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    return _resolve(service.delete_site(site_slug))


class KeyCreate(BaseModel):
    label: str = ""
    # any of: read, write, approve, publish, admin. Empty = ["read"] (least privilege).
    scopes: list[str] | None = None


@router.get("/sites/{site_slug}/keys")
def list_site_keys(site_slug: str, x_site_key: str | None = Header(default=None)) -> dict:
    """List a site's API keys (prefix, label, scopes, last used, revoked). Never the secret."""
    _check_site_key(x_site_key)
    return _resolve(site_keys.list_site_keys(site_slug))


@router.post("/sites/{site_slug}/keys")
def create_site_key(site_slug: str, body: KeyCreate | None = None,
                    x_site_key: str | None = Header(default=None)) -> dict:
    """Mint a per-site API key. The plaintext `key` in the response is shown ONCE."""
    _check_site_key(x_site_key)
    body = body or KeyCreate()
    result = site_keys.create_site_key(site_slug, label=body.label, scopes=body.scopes, via="sdk")
    if "error" in result and "unknown scope" in result["error"]:
        raise EngineHTTPError(result, 400)
    return _resolve(result)


@router.delete("/sites/{site_slug}/keys/{key_id}")
def revoke_site_key(site_slug: str, key_id: int,
                    x_site_key: str | None = Header(default=None)) -> dict:
    """Revoke a key immediately (the row is kept for the audit trail)."""
    _check_site_key(x_site_key)
    return _resolve(site_keys.revoke_site_key(site_slug, key_id, via="sdk"))


class AssistantKeyCreate(BaseModel):
    label: str = Field(default="", max_length=120)
    site_slug: str = Field(default="", max_length=100)       # empty = every site


@router.get("/assistant-keys")
def list_assistant_keys(x_site_key: str | None = Header(default=None)) -> dict:
    """Keys for outside assistants (mcp_server/editor.py), the apps signed in with each, and the address apps connect to
    ("" while the online server is not set up). Never a key."""
    _check_site_key(x_site_key)
    from sdk import assistant_keys
    base = os.environ.get("ASSISTANT_PUBLIC_URL", "").strip().rstrip("/")
    return {**assistant_keys.list_keys(), "address": f"{base}/mcp" if base else ""}


@router.post("/assistant-keys")
def create_assistant_key(body: AssistantKeyCreate | None = None, x_site_key: str | None = Header(default=None)) -> dict:
    """The plaintext `key` in the response is shown ONCE. It cannot approve or publish, and works nowhere else."""
    _check_site_key(x_site_key)
    from sdk import assistant_keys
    body = body or AssistantKeyCreate()
    return _resolve(assistant_keys.create_key(body.label, body.site_slug, via="sdk"))


@router.delete("/assistant-keys/{key_id}")
def revoke_assistant_key(key_id: int, x_site_key: str | None = Header(default=None)) -> dict:
    """Ends the key and signs out every app that used it."""
    _check_site_key(x_site_key)
    from sdk import assistant_keys
    return _resolve(assistant_keys.revoke_key(key_id, via="sdk"))


@router.get("/search-console")
def search_console_status(x_site_key: str | None = Header(default=None)) -> dict:
    """Per-site Search Console connectivity (multi-property, one SA).

    Property resolves per site (settings override, else base_url + "/");
    `connected` compares it against the properties the instance's
    GOOGLE_CREDENTIALS service account can access (one sites.list call).
    Tri-state: true / false / null when the check couldn't run."""
    _check_site_key(x_site_key)
    return service.get_search_console_status()


class WpTestPayload(BaseModel):
    base_url: str | None = None
    username: str | None = None
    app_password: str | None = None


@router.post("/sites/{site_slug}/test-connection")
def test_site_connection(site_slug: str, body: WpTestPayload | None = None,
                         x_site_key: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    cfg = body.model_dump() if body else None
    return service.test_wp_connection(site_slug, wp_config=cfg)


class AiTestPayload(BaseModel):
    gemini_api_key: str = Field(default="", max_length=400)   # blank = test what is saved


@router.post("/sites/{site_slug}/test-ai")
def test_site_ai(site_slug: str, body: AiTestPayload | None = None,
                 x_site_key: str | None = Header(default=None)) -> dict:
    """Ask the site's AI providers whether they accept its keys (no tokens spent)."""
    _check_site_key(x_site_key)
    return _resolve(service.test_site_ai(site_slug, body.gemini_api_key if body else ""))


class DeliveryTestPayload(BaseModel):
    webhook_url: str = Field(default="", max_length=2000)     # blank = test what is saved
    secret: str = Field(default="", max_length=400)


@router.post("/sites/{site_slug}/test-delivery")
def test_site_delivery(site_slug: str, body: DeliveryTestPayload | None = None,
                       x_site_key: str | None = Header(default=None)) -> dict:
    """Send a test message to the address where a custom site receives its published posts."""
    _check_site_key(x_site_key)
    body = body or DeliveryTestPayload()
    return _resolve(service.test_delivery(site_slug, body.webhook_url, body.secret))


class ImagePreviewPayload(BaseModel):
    image: dict[str, Any] | None = None                  # unsaved image settings; blank = the saved ones
    title: str = Field(default="", max_length=300)


@router.post("/sites/{site_slug}/image-preview")
def preview_image(site_slug: str, body: ImagePreviewPayload | None = None,
                  x_site_key: str | None = Header(default=None)) -> dict:
    """Make one test featured picture with settings that need not be saved yet (spends a little image quota)."""
    _check_site_key(x_site_key)
    return _resolve(service.preview_image(site_slug, body.image if body else None, body.title if body else ""))


@router.get("/sites/{site_slug}/setup")
def site_setup(site_slug: str, x_site_key: str | None = Header(default=None)) -> dict:
    """Setup checklist: what the site still needs before posts can be written and published."""
    _check_site_key(x_site_key)
    return _resolve(service.site_setup(site_slug))


@router.get("/sites/{site_slug}/cadence")
def site_cadence(site_slug: str, x_site_key: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    return _resolve(service.site_cadence(site_slug))


@router.get("/sites/{site_slug}/health")
def site_health(site_slug: str, x_site_key: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    return _resolve(service.site_health(site_slug))


@router.get("/sites/{site_slug}/llms.txt")
def llms_txt(site_slug: str, full: bool = False, x_site_key: str | None = Header(default=None)) -> dict:
    """Compose the site's llms.txt (§5.8 GEO) from its published articles.

    Returns JSON {"site", "count", "llms_txt"} (+ "llms_full_txt" with ?full=true) — the site serves the text at
    its own /llms.txt URL. Companion to the per-article markdown_alternate.
    """
    _check_site_key(x_site_key)
    return _resolve(service.llms_txt(site_slug, full=full))


@router.get("/sites/{site_slug}/sitemap.xml")
def sitemap_xml(site_slug: str, x_site_key: str | None = Header(default=None)) -> dict:
    """Compose the site's XML sitemap (§5.6) from its published articles.

    Returns JSON {"site", "count", "sitemap_xml"} — the site serves the XML
    at its own /sitemap.xml URL (WordPress sites use core sitemaps instead).
    """
    _check_site_key(x_site_key)
    return _resolve(service.sitemap_xml(site_slug))


# --- Operator console backing (spec-site2-postgres-frontend §5) ---


@router.get("/sites/{site_slug}/queue")
def get_queue(site_slug: str, status: str = "", limit: int = 100,
              x_site_key: str | None = Header(default=None)) -> dict:
    """Keyword-ledger view (read-only): rows + per-status counts for the
    console queue screen and dashboard counters."""
    _check_site_key(x_site_key)
    return _resolve(service.list_queue(site_slug, status=status, limit=limit))


@router.post("/sites/{site_slug}/topics")
def add_topics(site_slug: str, body: TopicsAdd, x_site_key: str | None = Header(default=None),
               x_operator: str | None = Header(default=None)) -> dict:
    """Add up to 100 topics to the list. One the site already covers is refused and named, unless `allow_overlap`."""
    _check_site_key(x_site_key)
    return _resolve(service.add_topics(site_slug, body.topics, by=_actor(x_operator), approve=body.approve,
                                       allow_overlap=body.allow_overlap))


@router.post("/sites/{site_slug}/topics/decide")
def decide_topics(site_slug: str, body: TopicsDecide, x_site_key: str | None = Header(default=None),
                  x_operator: str | None = Header(default=None)) -> dict:
    """Approve, reject or postpone up to 50 topics, each with its own result. A rejection needs a reason."""
    _check_site_key(x_site_key)
    return _resolve(service.decide_topics(site_slug, body.ids, body.decision, body.reason, by=_actor(x_operator)))


@router.post("/sites/{site_slug}/topics/delete")
def delete_topics(site_slug: str, body: Chosen, x_site_key: str | None = Header(default=None),
                  x_operator: str | None = Header(default=None)) -> dict:
    """Delete up to 50 topics. One an article belongs to is left out and named in the answer."""
    _check_site_key(x_site_key)
    return _resolve(service.delete_topics(site_slug, body.ids, by=_actor(x_operator)))


@router.get("/sites/{site_slug}/brief")
def get_brief(site_slug: str, x_site_key: str | None = Header(default=None)) -> dict:
    """Next briefable keyword (read-only peek, highest priority first).
    Returns {"status": "empty"} when the queue has nothing briefable."""
    _check_site_key(x_site_key)
    return _resolve(service.get_brief(site_slug))


@router.get("/sites/{site_slug}/ideas")
def get_ideas(site_slug: str, x_site_key: str | None = Header(default=None)) -> dict:
    """Topic ideas from the saved Search Console copy: new topics, and searches an existing page should answer."""
    _check_site_key(x_site_key)
    return _resolve(service.topic_ideas(site_slug))


class Subject(BaseModel):
    subject: str = Field(max_length=200)


@router.post("/sites/{site_slug}/ideas/search")
async def post_web_ideas(site_slug: str, body: Subject, x_site_key: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    return _resolve(await service.web_ideas(site_slug, body.subject))


@router.post("/sites/{site_slug}/numbers")
def post_numbers(site_slug: str, x_site_key: str | None = Header(default=None)) -> dict:
    """Ask the connected data provider for real numbers on topics that have none, then rank again (daily limit)."""
    _check_site_key(x_site_key)
    return _resolve(service.refresh_numbers(site_slug))


@router.get("/sites/{site_slug}/after-publishing")
def get_after(site_slug: str, x_site_key: str | None = Header(default=None)) -> dict:
    """What the last pass found on the published pages, and the links that could be added between them."""
    _check_site_key(x_site_key)
    return _resolve(service.after_view(site_slug))


@router.post("/sites/{site_slug}/after-publishing/check")
def post_after_check(site_slug: str, x_site_key: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    return _resolve(service.check_site(site_slug))


class LinkPick(BaseModel):
    source_id: int
    target_id: int


class LinkPicks(BaseModel):
    links: list[LinkPick] = Field(max_length=30)


@router.post("/sites/{site_slug}/after-publishing/links")
def post_after_links(site_slug: str, body: LinkPicks, x_site_key: str | None = Header(default=None),
                     x_operator: str | None = Header(default=None)) -> dict:
    """Edits published posts (and the live WordPress page), so it needs the same right as publishing."""
    _check_site_key(x_site_key)
    return _resolve(service.add_links(site_slug, [p.model_dump() for p in body.links], by=_actor(x_operator)))


class Author(BaseModel):
    name: str = Field(max_length=200)
    url: str = Field(default="", max_length=400)
    job_title: str = Field(default="", max_length=200)


@router.put("/sites/{site_slug}/author")
def put_author(site_slug: str, body: Author, x_site_key: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    return _resolve(service.save_author(site_slug, body.name, body.url, body.job_title))


@router.get("/sites/{site_slug}/research")
def get_research(site_slug: str, status: str = "", limit: int = 100,
                 x_site_key: str | None = Header(default=None)) -> dict:
    """research_data worksheet view (read-only): keyword rows with their
    research snapshot — subject, summary, primary/secondary keywords,
    Generated flag — for the console Research screen."""
    _check_site_key(x_site_key)
    return _resolve(service.list_research(site_slug, status=status, limit=limit))


@router.get("/sites/{site_slug}/briefs")
def get_briefs(site_slug: str, limit: int = 100,
               x_site_key: str | None = Header(default=None)) -> dict:
    """content_briefs worksheet view (read-only): rows whose snapshot
    carries a brief — brief content, FAQs, sources, summary — for the
    console Briefs screen."""
    _check_site_key(x_site_key)
    return _resolve(service.list_briefs(site_slug, limit=limit))


@router.get("/logs")
def get_logs(kind: str = "", limit: int = 200, offset: int = 0, site_slug: str = "",
             x_site_key: str | None = Header(default=None)) -> dict:
    """Logs worksheet view (read-only): audit_log rows (kind = action
    prefix, e.g. "usage" or "publish"; empty = all) + the cost ledger.
    `offset` pages the surfaced list(s) — the console's Older/Newer pager."""
    _check_site_key(x_site_key)
    # A site key sees its own rows only; the platform key may pass a site or omit it for everything.
    return _resolve(service.list_logs(kind=kind, limit=limit, offset=offset,
                                      site_slug=_ctx().scoped_site(site_slug)))


@router.get("/spend/summary")
def get_spend_summary(site_slug: str = "",
                      x_site_key: str | None = Header(default=None)) -> dict:
    """Aggregated SQL spend summary (WTD, MTD, Total) for mission control dashboard."""
    _check_site_key(x_site_key)
    return service.get_spend_summary(site_slug=_ctx().scoped_site(site_slug))


@router.patch("/articles/{article_id}/content")
def patch_content(article_id: int, body: ContentPatch,
                  x_site_key: str | None = Header(default=None)) -> dict:
    """Operator edit of an article's markdown; an approved article is
    reopened to generated so the approve gate runs on the edited text."""
    _check_site_key(x_site_key)
    return _resolve(service.update_content(article_id, body.content_md,
                                           note=body.note))


class FaqPair(BaseModel):
    question: str = Field(default="", max_length=300)
    answer: str = Field(default="", max_length=2000)


class MetaPatch(BaseModel):
    """The editable meta fields. Typed so a list/object/oversized value is a 422 at the door instead of being
    str()-ed into the article (ENG-17). Unknown keys are ignored, as before."""
    title: str | None = Field(default=None, max_length=300)
    slug: str | None = Field(default=None, max_length=200)
    focus_keyword: str | None = Field(default=None, max_length=200)
    summary: str | None = Field(default=None, max_length=2000)
    tldr: str | None = Field(default=None, max_length=1500)
    faqs: list[FaqPair] | None = Field(default=None, max_length=30)


@router.patch("/articles/{article_id}/meta")
def patch_meta(article_id: int, body: MetaPatch,
               x_site_key: str | None = Header(default=None)) -> dict:
    """Operator PATCH of allowed meta fields (title / slug / focus_keyword /
    summary / tldr). Only allowlisted keys are applied; every other meta key
    stays untouched. An approved article is reopened to generated so the approve
    gate can re-run on the new fields; a published article keeps its status."""
    _check_site_key(x_site_key)
    return _resolve(service.patch_article_meta(article_id, body.model_dump(exclude_none=True)))


from sdk import stage_runner as _stage_runner  # noqa: E402

# Shared with the MCP tool (one registry, one lock). Kept under these names for existing importers.
_running_stages = _stage_runner._running
_run_lock = _stage_runner._lock


@router.get("/stages")
def get_stages(limit: int = 200, site: str | None = None,
               x_site_key: str | None = Header(default=None)) -> dict:
    """Stage history + live running set (console Wave 5, read-only).

    History = newest `stage.run` audit rows (one per finished run, written by
    the run route); running = this engine process's in-flight stages (for the
    requested site when `site` is given)."""
    _check_site_key(x_site_key)
    running = _stage_runner.running(site)
    return _resolve(service.list_stages(running=running, limit=limit, site_slug=site))


@router.post("/run/{stage}", status_code=202)
def run_stage(stage: str, background_tasks: BackgroundTasks,
              body: StageRunRequest | None = None,
              x_site_key: str | None = Header(default=None)) -> dict:
    """Trigger a pipeline stage in the background, FOR the given site (console).

    Wraps scripts/run_stage.STAGE_HANDLERS — the same stage functions the
    scheduler runs — inside that site's TenantContext (ENG-05). One concurrent
    run per (stage, site): 409 on overlap; 404 for an unknown stage or site."""
    _check_site_key(x_site_key)
    site_slug = (body.site_slug if body and body.site_slug else "").strip()
    try:
        key, site = _stage_runner.begin(stage, site_slug)
    except _stage_runner.StageRunError as e:
        raise HTTPException(status_code=e.status, detail=e.message)

    def _invoke() -> None:
        try:
            started = datetime.now(timezone.utc)
            t0 = time.monotonic()
            ok, detail = True, ""
            try:
                asyncio.run(_stage_runner.execute(stage, site))
            except Exception as e:
                ok, detail = False, f"{type(e).__name__}: {e}"
                raise
            finally:
                try:
                    service.record_stage_run(
                        stage, ok=ok, detail=detail,
                        duration_ms=int((time.monotonic() - t0) * 1000),
                        started_at=started, site_slug=site_slug or None)
                except Exception:  # telemetry must never mask the stage outcome
                    logger.exception("stage.run record failed for %r", stage)
        finally:
            _stage_runner.end(key)

    background_tasks.add_task(_invoke)
    out = {"status": "accepted", "stage": stage}
    if site_slug:
        out["site_slug"] = site_slug
    return out


# --- Console accounts (docs/auth-improvements-plan.md) -------------------------------------------------
# Master key only (the console calls these with ENGINE_API_KEY). Password hashing, tokens and email all
# happen here; the console never sees a password hash. A site key is refused by sdk/authz.py.


class ConsoleLogin(BaseModel):
    name: str = Field(max_length=40)
    password: str = Field(max_length=500)
    ip: str = Field(default="", max_length=64)
    user_agent: str = Field(default="", max_length=300)


class ConsoleForgot(BaseModel):
    identifier: str = Field(default="", max_length=254)
    base_url: str = Field(default="", max_length=300)


class ConsoleReset(BaseModel):
    token: str = Field(max_length=500)
    password: str = Field(max_length=500)


class ConsoleChangePassword(BaseModel):
    name: str = Field(max_length=40)
    current_password: str = Field(max_length=500)
    new_password: str = Field(max_length=500)


class ConsoleClaim(BaseModel):
    name: str = Field(max_length=40)
    email: str = Field(default="", max_length=254)
    password: str = Field(max_length=500)
    role: str = Field(default="owner", max_length=20)


class ConsoleInvite(BaseModel):
    name: str = Field(max_length=40)
    email: str = Field(default="", max_length=254)
    role: str = Field(default="client", max_length=20)
    base_url: str = Field(default="", max_length=300)


class ConsoleUserUpdate(BaseModel):
    role: str | None = None
    disabled: bool | None = None
    email: str | None = Field(default=None, max_length=254)


class ConsoleLink(BaseModel):
    base_url: str = Field(default="", max_length=300)


class ConsoleEmail(BaseModel):
    name: str = Field(max_length=40)
    email: str = Field(default="", max_length=254)


def _accounts():
    from lib import accounts
    return accounts


def _accounts_session():
    from lib.db import get_session, init_db

    init_db()
    return get_session()


def _account_call(fn):
    """Run one account operation, mapping AccountError to a clean HTTP error."""
    from lib.accounts import AccountError

    try:
        return fn()
    except AccountError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc


def _actor(request_operator: str | None) -> str:
    import re as _re

    return _re.sub(r"[^A-Za-z0-9_.@-]", "", request_operator or "")[:60]


@router.post("/console/login")
def console_login(body: ConsoleLogin, x_site_key: str | None = None,
                  x_operator: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    accounts = _accounts()
    session = _accounts_session()
    try:
        return _account_call(lambda: accounts.verify_login(
            session, body.name, body.password, ip=body.ip, user_agent=body.user_agent))
    finally:
        session.close()


@router.get("/console/session")
def console_session(name: str = "", version: int | None = None,
                    x_site_key: str | None = Header(default=None)) -> dict:
    """Whether a database account exists, and — when `version` is given — whether that session
    version is still current. The console caches the answer for 30 seconds."""
    _check_site_key(x_site_key)
    accounts = _accounts()
    session = _accounts_session()
    try:
        state = accounts.session_state(session, name)
        if state is None:
            return {"exists": False, "valid": False}
        valid = not state["disabled"] and (version is None or int(version) == state["session_version"])
        return {"exists": True, "valid": valid, **state}
    finally:
        session.close()


@router.post("/console/forgot")
def console_forgot(body: ConsoleForgot, x_site_key: str | None = None) -> dict:
    """Always the same answer (no account enumeration). Sends at most 3 reset emails per hour."""
    _check_site_key(x_site_key)
    accounts = _accounts()
    session = _accounts_session()
    try:
        accounts.forgot(session, body.identifier, base_url=body.base_url)
        return {"ok": True}
    finally:
        session.close()


@router.post("/console/reset")
def console_reset(body: ConsoleReset, x_site_key: str | None = None) -> dict:
    _check_site_key(x_site_key)
    accounts = _accounts()
    session = _accounts_session()
    try:
        user = _account_call(lambda: accounts.reset_with_token(session, body.token, body.password))
        _send_changed_email(user)
        return {"ok": True, "user": accounts.public_user(user)}
    finally:
        session.close()


@router.post("/console/change-password")
def console_change_password(body: ConsoleChangePassword, x_site_key: str | None = None,
                            x_operator: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    accounts = _accounts()
    session = _accounts_session()
    try:
        user = _account_call(lambda: accounts.change_password(
            session, body.name, body.current_password, body.new_password,
            actor=_actor(x_operator)))
        _send_changed_email(user)
        return {"ok": True, "user": accounts.public_user(user)}
    finally:
        session.close()


@router.post("/console/claim")
def console_claim(body: ConsoleClaim, x_site_key: str | None = None,
                  x_operator: str | None = Header(default=None)) -> dict:
    """Move a CONSOLE_USERS account into the database with an email and a real password."""
    _check_site_key(x_site_key)
    accounts = _accounts()
    session = _accounts_session()
    try:
        user = _account_call(lambda: accounts.claim(
            session, name=body.name, email=body.email, password=body.password,
            role=body.role, actor=_actor(x_operator)))
        return {"ok": True, "user": accounts.public_user(user)}
    finally:
        session.close()


@router.get("/console/users")
def console_users(x_site_key: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    from lib import mailer

    accounts = _accounts()
    session = _accounts_session()
    try:
        return {"users": accounts.list_users(session),
                "mail_configured": mailer.configured(),
                "public_url": mailer.public_url()}
    finally:
        session.close()


@router.post("/console/users/invite")
def console_invite(body: ConsoleInvite, x_site_key: str | None = None,
                   x_operator: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    accounts = _accounts()
    session = _accounts_session()
    try:
        return _account_call(lambda: accounts.invite(
            session, name=body.name, email=body.email, role=body.role,
            base_url=body.base_url, actor=_actor(x_operator)))
    finally:
        session.close()


@router.patch("/console/users/{user_id}")
def console_update_user(user_id: int, body: ConsoleUserUpdate, x_site_key: str | None = None,
                        x_operator: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    accounts = _accounts()
    session = _accounts_session()
    try:
        user = _account_call(lambda: accounts.update_user(
            session, user_id, role=body.role, disabled=body.disabled, email=body.email,
            actor=_actor(x_operator)))
        return {"ok": True, "user": accounts.public_user(user)}
    finally:
        session.close()


@router.delete("/console/users/{user_id}")
def console_delete_user(user_id: int, x_site_key: str | None = None,
                        x_operator: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    accounts = _accounts()
    session = _accounts_session()
    try:
        _account_call(lambda: accounts.delete_user(session, user_id, actor=_actor(x_operator)))
        return {"ok": True}
    finally:
        session.close()


@router.post("/console/users/{user_id}/sign-out-everywhere")
def console_sign_out_everywhere(user_id: int, x_site_key: str | None = None,
                                x_operator: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    accounts = _accounts()
    session = _accounts_session()
    try:
        def _bump():
            user = accounts.get_user_by_id(session, user_id)
            if user is None:
                raise accounts.AccountError("not_found", "User not found.", 404)
            return accounts.bump_session_version(session, user, actor=_actor(x_operator))

        user = _account_call(_bump)
        return {"ok": True, "user": accounts.public_user(user)}
    finally:
        session.close()


@router.post("/console/users/{user_id}/reset-link")
def console_reset_link(user_id: int, body: ConsoleLink | None = None,
                       x_site_key: str | None = None,
                       x_operator: str | None = Header(default=None)) -> dict:
    """Create a one-time reset link for an owner to copy (works when email is not configured)."""
    _check_site_key(x_site_key)
    accounts = _accounts()
    session = _accounts_session()
    try:
        def _link():
            user = accounts.get_user_by_id(session, user_id)
            if user is None:
                raise accounts.AccountError("not_found", "User not found.", 404)
            return accounts.reset_link(session, user, (body.base_url if body else ""),
                                       actor=_actor(x_operator))

        url = _account_call(_link)
        return {"ok": True, "url": url}
    finally:
        session.close()


@router.post("/console/account/email")
def console_account_email(body: ConsoleEmail, x_site_key: str | None = None,
                          x_operator: str | None = Header(default=None)) -> dict:
    """A signed-in user changes their own email address."""
    _check_site_key(x_site_key)
    accounts = _accounts()
    session = _accounts_session()
    try:
        def _set():
            user = accounts.get_user(session, body.name)
            if user is None:
                raise accounts.AccountError("not_found", "User not found.", 404)
            return accounts.update_user(session, user.id, email=body.email,
                                        actor=_actor(x_operator) or body.name)

        user = _account_call(_set)
        return {"ok": True, "user": accounts.public_user(user)}
    finally:
        session.close()


@router.get("/console/logins")
def console_logins(limit: int = 50, x_site_key: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    accounts = _accounts()
    session = _accounts_session()
    try:
        return {"events": accounts.recent_logins(session, limit=limit)}
    finally:
        session.close()


def _send_changed_email(user) -> None:
    """Best-effort "your password changed" notice; never fails the account action."""
    from lib import mailer

    if not user.email or not mailer.configured():
        return
    subject, html, text = mailer.changed_email(user.name)
    mailer.send(user.email, subject, html, text)


@router.get("/wp/posts/{post_id}")
def wp_post(post_id: int, site_slug: str = "", x_site_key: str | None = Header(default=None)) -> dict:
    """Read a WordPress post back (raw content + registered SEO meta) — the
    refresh/decay read path. `site_slug` selects the site whose WordPress credentials are used
    (required on a multi-site engine)."""
    _check_site_key(x_site_key)
    return _resolve(service.wp_post(post_id, site_slug=site_slug))


# --- Elementor (§5.11/§5.13 — native REST target) ---


@router.get("/elementor/available")
def elementor_available(site_slug: str = "", x_site_key: str | None = Header(default=None)) -> dict:
    """Preflight: 200 always — the body carries available/flag or error+next."""
    _check_site_key(x_site_key)
    return service.elementor_available(site_slug=site_slug)


@router.get("/elementor/posts/{post_id}")
def elementor_document(post_id: int, post_type: str = "posts", site_slug: str = "",
                       x_site_key: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    return _resolve(service.elementor_document(post_id, post_type=post_type, site_slug=site_slug))


@router.post("/elementor/posts/{post_id}")
def elementor_save(post_id: int, body: ElementorSave,
                   x_site_key: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    return _resolve(service.elementor_save(post_id, body.elements,
                                           post_type=body.post_type,
                                           page_settings=body.page_settings,
                                           site_slug=body.site_slug))


@router.post("/elementor/articles/{article_id}/build")
def elementor_build(article_id: int, body: ElementorBuild | None = None,
                    x_site_key: str | None = Header(default=None)) -> dict:
    _check_site_key(x_site_key)
    result = service.elementor_build(article_id,
                                     post_id=(body.post_id if body else None),
                                     mode=(body.mode if body else "draft"))
    if "error" in result:
        if "not found" in result["error"] or "no content" in result["error"]:
            raise EngineHTTPError(result, 404)
        raise EngineHTTPError(result, 400)
    return result
