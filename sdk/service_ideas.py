"""Topic ideas without an outside assistant: what Search Console shows, and questions found by web search.

Two kinds come out. A search the site already half answers belongs on the page that ranks for it, so it is offered as
an improvement. Only a search with no real answer yet is offered as a new topic. Nothing is added until the owner picks.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

from sqlalchemy import select

from lib import ledger, search_snapshot, tenant
from lib.db import Article, get_session, init_db

from sdk.service_core import _err, _site_by_slug, logger
from sdk.service_research import SAME_TOPIC

MAX_IDEAS = 20
MAX_QUESTIONS = 12


def _snapshot(slug: str) -> Dict[str, Any] | None:
    """The saved Search Console copy, refreshed first when it is old. Only the engine calls this, and it holds the login."""
    data = search_snapshot.read(slug)
    if (data is None or not data["fresh"]) and search_snapshot.has_login():
        search_snapshot.refresh(slug)
        data = search_snapshot.read(slug)
    return data


def topic_ideas(site_slug: str) -> dict:
    init_db()
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        if site is None:
            return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")
        slug, site_id = site.slug, site.id
    finally:
        s.close()
    data = _snapshot(slug)
    if data is None or not data.get("from"):
        why = (data or {}).get("error") or ("Search Console is not connected. Connect it on the site's setup page." if not search_snapshot.has_login()
                                            else "No Search Console data yet.")
        return {"state": "unavailable", "why": why, "new": [], "improve": []}
    improve: List[dict] = []
    seen: set[str] = set()
    for kind, rows in (("question", data.get("long_questions") or []), ("close", data.get("within_reach") or [])):
        for r in rows:
            key = r["query"].lower()
            if key not in seen and len(improve) < MAX_IDEAS:
                seen.add(key)
                improve.append({**{k: r[k] for k in ("query", "page", "impressions", "position")}, "why": kind})
    new: List[dict] = []
    s = get_session()
    try:
        titles = list(s.execute(select(Article.title).where(Article.site_id == site_id)).scalars())
        for r in data.get("far_away") or []:
            key = r["query"].lower()
            if key in seen or len(new) >= MAX_IDEAS:
                continue
            seen.add(key)
            if ledger.check_cannibalization(s, site_id, r["query"], titles=titles)["overlap_ratio"] < SAME_TOPIC:
                new.append({k: r[k] for k in ("query", "impressions", "position")})
    finally:
        s.close()
    return {"state": "ready", "from": data["from"], "to": data["to"], "new": new, "improve": improve,
            **({"why": data["error"]} if data.get("error") else {})}


def questions_in(results: List[dict]) -> List[dict]:
    """The questions people wrote in search results, each with the page it came from. Pure."""
    out, seen = [], set()
    for r in results:
        text = f"{r.get('title') or ''}. {r.get('content') or ''}"
        for piece in re.split(r"(?<=[.!?])\s+|[\n|•#*>]+", text):
            q = " ".join(piece.split()).strip(" -–:\"'“”")
            key = re.sub(r"\W+", " ", q.lower()).strip()
            if q.endswith("?") and 4 <= len(q.split()) <= 16 and len(q) <= 120 and key not in seen:
                seen.add(key)
                out.append({"query": q.rstrip("?").strip(), "url": str(r.get("url") or "")})
    return out[:MAX_QUESTIONS]


async def web_ideas(site_slug: str, subject: str) -> dict:
    subject = " ".join(str(subject or "").split())[:120]
    if len(subject) < 3:
        return {**_err("write a subject to search for"), "code": "invalid_input"}
    init_db()
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        if site is None:
            return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")
        slug = site.slug
    finally:
        s.close()
    from lib.tavily_meter import meter
    from tools.search_tools import tavily_client
    with tenant.use_site(slug):
        if not meter().get("allowed"):
            return {**_err("this month's web search allowance is used up"), "code": "budget_exceeded"}
        try:
            found = await tavily_client.search(f"{subject} questions", max_results=10)
        except Exception as exc:  # noqa: BLE001 - no key, or the service is down
            logger.warning("web ideas for %s failed: %s", slug, type(exc).__name__)
            return {**_err("web search did not answer. Check the Tavily key on AI & engine."), "code": "search_failed"}
    results = found.get("results") or []
    return {"subject": subject, "questions": questions_in(results),
            "pages": [{"title": str(r.get("title") or r.get("url"))[:160], "url": str(r.get("url") or "")} for r in results[:6]]}
