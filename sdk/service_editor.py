"""What an outside assistant may do: research, brief, start the writing, judge, correct, hand over. Nothing else.

Every function takes the `Caller` first and checks the site or the article against it, so a key for one site can't see
or touch another: a foreign article is "not found". There is no function here that approves, publishes, deletes or
changes a setting, and there must never be one. mcp_server/editor.py is a thin layer over this module.

Published and approved articles are out of reach as well. The owner decided about those.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import delete, func, select

from lib import brand_dna, brief_templates, content_rules, freshness, geo, keyword_evidence, playbook, review
from lib import search_snapshot, source_material, structure, style_check
from lib.db import Article, AuditLog, BrainEntry, KeywordLedger, Site, get_session, init_db

from sdk import service_material, service_research, service_reviews
from sdk.service_core import _err, _iso, _parse_faqs, _resolve_slug, _site_by_slug, _stale_year_in, _svc, recheck_draft
from sdk.service_gates import _assess_gate, _sibling_articles
from sdk.service_manage import recent_reasons, turned_down_topics
from sdk.service_runs import run_view

OPEN = ("briefed", "drafted", "generated", "needs_review")       # what an assistant may still change
MAX_EDITS, MAX_LIST, MAX_ANSWERS, MAX_SOURCES = 30, 100, 10, 15
SELF_WRITTEN = 0.25          # share of the words an assistant changed itself before its review counts as its own work
PICKUP_SECONDS = 60
WRITE = "article.assistant_write"


@dataclass(frozen=True)
class Caller:
    """Who is asking. `site_id` None = a key for every site (or the owner's own PC)."""

    label: str = "Assistant"
    site_id: Optional[int] = None
    key_id: Optional[int] = None


def _bad(message: str, nxt: str = "", code: str = "invalid_input", **extra: Any) -> dict:
    return {**_err(message, nxt), "code": code, **extra}


def _site(s, caller: Caller, slug: str) -> Tuple[Optional[Site], Optional[dict]]:
    slug = (slug or "").strip()
    if not slug and caller.site_id is not None:
        return s.get(Site, caller.site_id), None
    site = _site_by_slug(s, slug) if slug else None
    if site is None or (caller.site_id is not None and site.id != caller.site_id):
        return None, _bad(f"site '{slug}' not found" if slug else "say which site", "call list_sites for the names", "not_found")
    return site, None


def _article(s, caller: Caller, article_id: int, *, change: bool = False, take_back: bool = False) -> Tuple[Optional[Article], Optional[dict]]:
    art = s.get(Article, int(article_id or 0))
    if art is None or (caller.site_id is not None and art.site_id != caller.site_id):
        return None, _bad(f"article {article_id} not found", "call list_content for the ids", "not_found")
    if not change:
        return art, None
    if art.status not in OPEN:
        return None, _bad(f"article {article_id} is {art.status}: the owner has decided about it",
                          "ask the owner to reopen it in the console", "invalid_state")
    run = run_view(art.meta)
    if run and run["state"] in ("queued", "writing", "images"):
        return None, _bad(f"article {article_id} is being written", "wait until get_article shows it is done", "run_in_progress")
    meta = art.meta if isinstance(art.meta, dict) else {}
    if meta.get("sent_to_owner") and art.status != "needs_review" and not take_back:
        return None, _bad(f"article {article_id} is waiting for the owner's decision",
                          "send take_back=true only when the owner asked you for a change", "with_owner")
    return art, None


def _working(meta: Dict[str, Any], by: str) -> Dict[str, Any]:
    """Marks the article as in an assistant's hands: the scheduler leaves it alone, and it needs a review."""
    old = meta.get("editor") if isinstance(meta.get("editor"), dict) else {}
    meta.pop("sent_to_owner", None)
    return {**meta, "editor": {**old, "active": True, "at": datetime.now(timezone.utc).isoformat(), "by": by[:120]}, "review_required": True}


def _text(value: Any, limit: int) -> str:
    return str(value or "").replace("\x00", "").strip()[:limit]


# ---- learn -----------------------------------------------------------------------------------------------------
def list_sites(caller: Caller) -> dict:
    init_db()
    s = get_session()
    try:
        q = select(Site).order_by(Site.name)
        if caller.site_id is not None:
            q = q.where(Site.id == caller.site_id)
        sites = s.execute(q).scalars().all()
        ids = [x.id for x in sites]
        arts: Dict[int, Dict[str, int]] = {}
        for site_id, status, n in s.execute(select(Article.site_id, Article.status, func.count()).where(Article.site_id.in_(ids))
                                            .group_by(Article.site_id, Article.status)).all():
            arts.setdefault(site_id, {})[status or ""] = n
        topics: Dict[int, Dict[str, int]] = {}
        for site_id, status, n in s.execute(select(KeywordLedger.site_id, KeywordLedger.status, func.count())
                                            .where(KeywordLedger.site_id.in_(ids)).group_by(KeywordLedger.site_id, KeywordLedger.status)).all():
            topics.setdefault(site_id, {})[status or ""] = n
        return {"sites": [{"site": x.slug, "name": x.name, "address": x.base_url or "", "topics": topics.get(x.id, {}),
                           "articles": arts.get(x.id, {})} for x in sites]}
    finally:
        s.close()


def _market(settings: Dict[str, Any]) -> Tuple[str, str]:
    """(country, language) when somebody set them; a guess would send the research to the wrong country."""
    from lib import seo_provider
    seo = settings.get("seo") if isinstance(settings.get("seo"), dict) else {}
    code = str(seo.get("location_code") or os.environ.get("DATAFORSEO_LOCATION_CODE") or "").strip()
    country = seo_provider._COUNTRY.get(int(code), f"location {code}") if code.isdigit() else ""
    return country, str(seo.get("language_code") or os.environ.get("DATAFORSEO_LANGUAGE_CODE") or "").strip()


def _site_info(s, site: Site) -> Dict[str, Any]:
    """What lib/playbook.site_block shows about one site. No secrets: only the fields named here."""
    settings = site.settings if isinstance(site.settings, dict) else {}
    content = settings.get("content") if isinstance(settings.get("content"), dict) else {}
    profile = brand_dna.load_profile(s, site.id) or {}
    rules = content_rules.settings_for(settings)
    author = geo.identity_from_settings(settings, site.name or "", site.base_url or "")["author"] or {}
    country, language = _market(settings)
    offers = [o for o in [*(profile.get("offers") or []), *(settings.get("offers") or [])] if isinstance(o, dict)]
    recent = s.execute(select(Article.content_md).where(Article.site_id == site.id, Article.content_md != "", Article.status != "rejected")
                       .order_by(Article.id.desc()).limit(6)).scalars().all()
    voice = _text(content.get("brand_voice_prompt"), 4000)
    missing = [what for what, there in (("who the author is", author.get("name")), ("how the site should sound", voice),
                                        ("the country it serves", country), ("its language", language),
                                        ("what it sells (offers with links)", offers)) if not there]
    return {"name": site.name, "slug": site.slug, "base_url": site.base_url, "language": language, "country": country,
            "author": {k: str(author[k]) for k in ("name", "job_title", "url") if author.get(k)}, "voice": voice,
            "signature_phrases": profile.get("signature_phrases"), "banned_phrases": profile.get("banned_phrases"),
            "offers": [{"name": str(o.get("name") or ""), "url": str(o.get("url") or "")} for o in offers][:12],
            "allowed_domains": rules["allowed_domains"], "min_words": content.get("min_words"), "client_site": rules["client_site"],
            "turned_down": recent_reasons(s, site.id, limit=6),
            "recent_shapes": [", ".join(style_check.shape(md)) or "plain" for md in recent], "missing": missing}


def get_playbook(caller: Caller, site: str = "", section: str = "", intent: str = "") -> dict:
    section = (section or "").strip().lower()
    if section and section not in playbook.SECTIONS:
        return _bad(f"no section '{section}'", f"use one of {', '.join(playbook.SECTIONS)}, or none for the basics")
    init_db()
    s = get_session()
    try:
        info = None
        if (site or "").strip() or caller.site_id is not None:
            row, problem = _site(s, caller, site)
            if problem:
                return problem
            info = _site_info(s, row)
        template = brief_templates.template_text(intent, structure={"answer": "lead"}) if intent else ""
        return {"sections": playbook.sections(section, site=info, intent_template=template),
                "more_sections": [n for n in playbook.SECTIONS if n != section]}
    finally:
        s.close()


def get_search_data(caller: Caller, site: str) -> dict:
    """The saved copy of Search Console data. An old copy is renewed: here when this process has the Google login,
    otherwise by the engine."""
    init_db()
    s = get_session()
    try:
        row, problem = _site(s, caller, site)
        if problem:
            return problem
        slug = row.slug
        covered = s.execute(select(Article.title).where(Article.site_id == row.id, Article.status.in_(("published", "approved")))
                            .order_by(Article.id.desc()).limit(150)).scalars().all()
        turned_down = [{"topic": t["topic"], "reason": t["reason"]} for t in turned_down_topics(s, row.id)]
    finally:
        s.close()
    data = search_snapshot.read(slug)
    asked = False
    if data is None or not data["fresh"]:
        if search_snapshot.has_login():
            search_snapshot.refresh(slug)
            data = search_snapshot.read(slug)
        else:
            from lib import engine_jobs
            engine_jobs.add(engine_jobs.SEARCH, slug)
            asked = True
    out: Dict[str, Any] = {"site": slug, "already_covered": [t for t in covered if t],
                           **({"turned_down": turned_down} if turned_down else {})}
    if data is None:
        return {**out, "state": "loading", "next": "The engine is reading Search Console. Ask again in a minute, and go on with "
                                                   "the other sources meanwhile."}
    kept = {k: v for k, v in data.items() if k not in ("queries", "fresh", "tried_at", "error") and v not in (None, [], {})}
    if not data.get("from"):
        return {**out, "state": "unavailable", "why": data.get("error") or "no data", "next": "Work without it and tell the owner."}
    return {**out, "state": "refreshing" if asked else "ready", **kept, **({"problem": data["error"]} if data.get("error") else {}),
            "how_to_read": "within_reach: the site is between position 3 and 20, so improving the page can pay quickly. "
                           "long_questions: answer them on the page that already ranks, not with a new one."
                           " far_away: people are shown the site but it has no real answer yet. seen_not_clicked: the title "
                           "or the first lines are weak."}


def list_content(caller: Caller, site: str = "", kind: str = "topics", status: str = "", search: str = "", limit: int = 30, offset: int = 0) -> dict:
    kind = (kind or "topics").strip().lower()
    if kind not in ("topics", "articles"):
        return _bad("kind must be topics or articles")
    limit, offset = max(1, min(int(limit or 30), MAX_LIST)), max(0, int(offset or 0))
    init_db()
    s = get_session()
    try:
        row, problem = _site(s, caller, site)
        if problem:
            return problem
        model = KeywordLedger if kind == "topics" else Article
        name = KeywordLedger.keyword if kind == "topics" else Article.title
        q = select(model).where(model.site_id == row.id)
        if (status or "").strip():
            q = q.where(model.status == status.strip().lower())
        if (search or "").strip():
            text = search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            q = q.where(name.ilike(f"%{text}%", escape="\\"))
        total = int(s.execute(select(func.count()).select_from(q.subquery())).scalar_one())
        order = (KeywordLedger.priority_score.desc(), KeywordLedger.id.desc()) if kind == "topics" else (Article.id.desc(),)
        rows = s.execute(q.order_by(*order).limit(limit).offset(offset)).scalars().all()
        items = [_topic_row(r) for r in rows] if kind == "topics" else [_article_row(a) for a in rows]
        return {"site": row.slug, kind: items, "total": total, "shown": len(items),
                **({"next_offset": offset + len(items)} if offset + len(items) < total else {})}
    finally:
        s.close()


def _topic_row(row: KeywordLedger) -> Dict[str, Any]:
    view = keyword_evidence.summary(row.research_snapshot)
    score = view["score"] or {}
    return {"id": row.id, "topic": row.keyword, "status": row.status, "intent": row.intent, "score": score.get("total"),
            "volume": view["volume"], "difficulty": view["difficulty"], "trend": view["trend"], "reason": view["reason"][:200],
            "unknown": view["unknown"]}


def _article_row(art: Article) -> Dict[str, Any]:
    meta = art.meta if isinstance(art.meta, dict) else {}
    run = run_view(meta)
    return {"id": art.id, "title": art.title, "status": art.status, "words": len((art.content_md or "").split()),
            "review": service_reviews.review_badge(art)["verdict"] or service_reviews.review_badge(art)["state"],
            **({"run": run["state"]} if run and run["state"] != "done" else {}),
            **({"with_owner": True} if meta.get("sent_to_owner") else {}),
            "published_at": _iso(art.published_at)}


def _run_words(run: Optional[dict]) -> Optional[dict]:
    if not run:
        return None
    out = {k: run[k] for k in ("state", "error", "next", "updated_at") if run.get(k)}
    if run["state"] == "queued" and run.get("job"):
        waited = (datetime.now(timezone.utc) - datetime.fromisoformat(str(run["updated_at"]))).total_seconds()
        out["note"] = ("The engine starts in a moment." if waited < PICKUP_SECONDS else
                       f"No engine has picked this up for {int(waited // 60) or 1} min. It starts at the engine's next look, at the "
                       "latest after half an hour. If it stays like this, tell the owner the engine may be off.")
    elif run["state"] in ("writing", "images"):
        out["note"] = "This usually takes two to six minutes."
    return out


def get_article(caller: Caller, article_id: int, include_text: bool = True) -> dict:
    init_db()
    s = get_session()
    try:
        art, problem = _article(s, caller, article_id)
        if problem:
            return problem
        meta = art.meta if isinstance(art.meta, dict) else {}
        brief = meta.get("brief") if isinstance(meta.get("brief"), dict) else {}
        topic = s.get(KeywordLedger, art.keyword_id) if art.keyword_id else None
        saved = source_material.collect(meta, topic.research_snapshot if topic else None)
        out: Dict[str, Any] = {
            "id": art.id, "site": art.site.slug if art.site else "", "title": art.title, "slug": _resolve_slug(art), "status": art.status,
            "topic": topic.keyword if topic else str(meta.get("keyword") or ""), "topic_id": art.keyword_id,
            "words": len((art.content_md or "").split()), "run": _run_words(run_view(meta)),
            "brief": {k: v for k, v in brief.items() if k in BRIEF_SHOWN and v not in (None, "", [], {})},
            "owner_answers": brief.get("owner_answers") or [], "saved_sources": source_material.public_view(saved),
            "with_owner": bool(meta.get("sent_to_owner")), "you_can_change_it": art.status in OPEN,
        }
        if (art.content_md or "").strip():
            out["version"] = review.article_hash(art)
            out["review"] = service_reviews.review_of(art)
            out["summary"] = str(meta.get("summary") or "")
            out["blocks"] = structure.of(meta.get("generation"))
            if include_text:
                out["text"] = art.content_md
                out["faqs"] = _parse_faqs(meta.get("faqs")) or []
        return {k: v for k, v in out.items() if v is not None}
    finally:
        s.close()


# ---- research --------------------------------------------------------------------------------------------------
def _slug_for(caller: Caller, site: str) -> Tuple[str, Optional[dict]]:
    init_db()
    s = get_session()
    try:
        row, problem = _site(s, caller, site)
        return (row.slug if row else ""), problem
    finally:
        s.close()


def save_keywords(caller: Caller, site: str, topics: List[dict]) -> dict:
    slug, problem = _slug_for(caller, site)
    if problem:
        return problem
    snapshot = search_snapshot.read(slug) or {}
    known: Dict[str, List[dict]] = {}
    for t in topics or []:
        word = " ".join(str((t or {}).get("keyword") or "").split()).lower() if isinstance(t, dict) else ""
        shown = (snapshot.get("queries") or {}).get(word)
        if shown:
            number, _ = keyword_evidence.clean_number({"metric": "impressions", "value": shown, "source": "search_console",
                                                       "seen_on": snapshot.get("to")}, by_engine=True)
            known[word] = [number] if number else []
    out = service_research.save_keywords(slug, topics, by=caller.label, known=known)
    if "error" in out:
        return out
    return {**out, "topics": [_saved_topic(t) for t in out["topics"]]}


def _saved_topic(t: Dict[str, Any]) -> Dict[str, Any]:
    if not t.get("saved"):
        return t
    score = t.get("score") or {}
    page = t.get("page_type") or {}
    return {"id": t["id"], "keyword": t["keyword"], "saved": True, "new": t["new"], "status": t["status"], "score": score.get("total"),
            "parts": {k: {"points": v.get("points"), "why": v.get("reason") or v.get("basis")} for k, v in (score.get("parts") or {}).items()},
            "volume": t["volume"], "difficulty": t["difficulty"], "unknown": t["unknown"],
            **({"page_type": page.get("verdict")} if page.get("verdict") not in (None, "", "unknown") else {}),
            **({"related_to": score["related_to"]} if score.get("related_to") else {}),
            **({"problems": t["problems"]} if t.get("problems") else {})}


def decide_keywords(caller: Caller, site: str, decisions: List[dict]) -> dict:
    slug, problem = _slug_for(caller, site)
    return problem or service_research.decide_keywords(slug, decisions, by=caller.label)


def save_source(caller: Caller, source: Dict[str, Any], article_id: Optional[int] = None, topic_id: Optional[int] = None) -> dict:
    init_db()
    s = get_session()
    try:
        if article_id:
            _, problem = _article(s, caller, article_id, change=True)
        else:
            row = s.get(KeywordLedger, int(topic_id or 0))
            problem = None if row is not None and caller.site_id in (None, row.site_id) else _bad(
                f"topic {topic_id} not found" if topic_id else "say where it belongs: article_id or topic_id", "", "not_found")
        if problem:
            return problem
    finally:
        s.close()
    return service_research.save_source(source, article_id=article_id or None, keyword_id=None if article_id else topic_id, by=caller.label)


# ---- brief -----------------------------------------------------------------------------------------------------
_TEXT = {"title": 200, "reader": 600, "goal": 600, "angle": 800, "information_gain": 800, "secondary_keywords": 600, "keyword": 200}
_LISTS = {"serp_gaps": (5, 300), "questions": (10, 300), "owner_questions": (5, 300)}
BRIEF_SHOWN = (*_TEXT, "outline", *_LISTS, "sources", "internal_links", "structure", "slug", "briefed_by", "operator_brief", "faq_count", "min_words")


def _outline(raw: Any) -> str:
    """A list of {heading, point} as markdown; plain text is kept."""
    if not isinstance(raw, list):
        return _text(raw, 12_000)
    lines: List[str] = []
    for i in raw[:25]:
        i = i if isinstance(i, dict) else {"heading": i}
        heading = " ".join(str(i.get("heading") or "").split())[:200]
        if heading:
            lines += [f"## {heading}", _text(i.get("point"), 800)]
    return "\n".join(line for line in lines if line)[:12_000]


def _brief_sources(raw: Any, problems: List[str]) -> List[Dict[str, str]]:
    out = []
    for i, item in enumerate(raw if isinstance(raw, list) else [], 1):
        item = item if isinstance(item, dict) else {"url": item}
        url = str(item.get("url") or "").strip()[:500]
        extract = _text(item.get("extract"), 2000)
        if not re.match(r"^https?://[^/\s]+/\S", url):
            problems.append(f"source {i}: give the address of the exact page, not a home page")
        elif len(extract) < 40:
            problems.append(f"source {i}: copy the passage that holds the fact (extract, at least 40 characters)")
        else:
            out.append({"title": _text(item.get("title"), 300) or url, "url": url, "extract": extract})
    if len(out) > MAX_SOURCES:
        problems.append(f"only the first {MAX_SOURCES} sources were kept")
    return out[:MAX_SOURCES]


def _links(raw: Any, base: str, problems: List[str]) -> List[Dict[str, str]]:
    from lib import own_links
    out = []
    for item in raw if isinstance(raw, list) else []:
        item = item if isinstance(item, dict) else {"url": item}
        url = str(item.get("url") or "").strip()[:500]
        if url.startswith("/") and base:
            url = base.rstrip("/") + url
        own = content_rules.own_domains(base)
        if not url.startswith(("http://", "https://")) or not any(own_links.host(url) == d or own_links.host(url).endswith("." + d) for d in own):
            problems.append(f"internal link '{url[:80]}' is not on this site's domain")
        else:
            out.append({"title": _text(item.get("title"), 200) or url, "url": url})
    return out[:12]


def save_brief(caller: Caller, site: str = "", topic: str = "", article_id: Optional[int] = None, brief: Optional[Dict[str, Any]] = None) -> dict:
    """Create the article for a topic, or change the brief of one that exists. Fields that are left out stay as they are."""
    raw, problems = brief if isinstance(brief, dict) else {}, []
    unknown = [k for k in raw if k not in (*_TEXT, *_LISTS, "outline", "sources", "internal_links", "structure", "faq_count", "slug", "min_words")]
    if unknown:
        problems.append(f"not a brief field, so not saved: {', '.join(unknown)}")
    clean: Dict[str, Any] = {}
    for key, limit in _TEXT.items():
        value = ", ".join(map(str, raw[key])) if isinstance(raw.get(key), list) else raw.get(key)
        if _text(value, limit):
            clean[key] = _text(value, limit)
    for key, (count, limit) in _LISTS.items():
        values = [_text(v, limit) for v in raw.get(key) or []] if isinstance(raw.get(key), list) else []
        if any(values):
            clean[key] = [v for v in values if v][:count]
    if raw.get("outline"):
        clean["outline"] = _outline(raw["outline"])
    if raw.get("sources"):
        clean["sources"] = _brief_sources(raw["sources"], problems)
    if raw.get("structure"):
        shape = structure.clean(raw["structure"])
        if shape:
            clean["structure"] = shape
        else:
            problems.append("structure: " + "; ".join(f"{k} = {' | '.join(v)}" for k, v in structure.CHOICES.items()))
    if str(raw.get("faq_count") if raw.get("faq_count") is not None else "").strip().isdigit():
        clean["faq_count"] = min(10, int(raw["faq_count"]))
        clean["faq_required"] = clean["faq_count"] > 0
    if str(raw.get("min_words") or "").strip().isdigit():
        clean["min_words"] = max(300, min(4000, int(raw["min_words"])))
    if raw.get("slug"):
        clean["slug"] = re.sub(r"[^a-z0-9]+", "-", str(raw["slug"]).lower()).strip("-")[:120]

    init_db()
    s = get_session()
    try:
        if article_id:
            art, problem = _article(s, caller, article_id, change=True)
            base = str((art.site.base_url if art and art.site else "") or "")
        else:
            row, problem = _site(s, caller, site)
            art, base = None, str((row.base_url if row else "") or "")
            slug = row.slug if row else ""
            if not problem and not (topic or "").strip():
                problem = _bad("say which topic the brief is for (topic), or which article (article_id)")
        if problem:
            return problem
    finally:
        s.close()
    if raw.get("internal_links"):
        clean["internal_links"] = _links(raw["internal_links"], base, problems)
    if not clean:
        return _bad("the brief is empty", "get_playbook section 'brief' says what it needs", problems=problems)
    if not article_id:
        made = _svc().submit_article(slug, topic.strip(), {"title": clean.get("title") or topic.strip()}, create_site=False)
        if "error" in made:
            return made
        article_id = made["id"]

    s = get_session()
    try:
        art, problem = _article(s, caller, article_id, change=True)
        if problem:
            return problem
        meta = dict(art.meta) if isinstance(art.meta, dict) else {}
        old = meta.get("brief") if isinstance(meta.get("brief"), dict) else {}
        meta["brief"] = {**old, **clean, "briefed_by": caller.label}
        if "questions" in clean:
            meta["brief"]["discourse_questions"] = clean["questions"]
        if clean.get("keyword"):
            meta["keyword"] = clean["keyword"]          # the checks and rewrites read this one first
        if not (art.content_md or "").strip():
            art.title = clean.get("title") or art.title
        if art.status != "published":                   # a live page keeps its address
            art.slug = clean.get("slug") or art.slug
        art.meta = _working(meta, caller.label)
        s.add(AuditLog(article_id=art.id, site_id=art.site_id, action="article.brief_edit", payload={"by": caller.label, "found": sorted(clean)}))
        s.commit()
        full = meta["brief"]
        missing = [k for k in ("reader", "angle", "information_gain", "outline", "sources", "serp_gaps") if not full.get(k)]
        answered = bool(full.get("first_hand") or full.get("owner_evidence") or meta.get("owner_evidence"))
        ask = "" if answered else "ask the owner the three questions, save the answers with add_evidence, then "
        return {"id": art.id, "status": art.status, "saved": sorted(clean), "problems": problems, "still_missing": missing,
                "next": (f"Fill in what is missing, then {ask}start_writing." if missing else f"{ask[:1].upper()}{ask[1:]}start_writing."
                         if ask else "start_writing.")}
    finally:
        s.close()


def add_evidence(caller: Caller, article_id: int, answers: List[dict]) -> dict:
    """The owner's answers, word for word. They back first-person sentences in this post, and are kept as voice notes for
    later posts on the same subject. The owner sees them, with who saved them, before approving."""
    good = service_material.clean_answers(answers)
    if not good:
        return _bad("no usable answer", "send [{question, answer}] with the owner's own words, at least 20 characters each")
    init_db()
    s = get_session()
    try:
        art, problem = _article(s, caller, article_id, change=True)
        if problem:
            return problem
        meta, on_file = service_material.store_answers(s, art, good, caller.label)
        art.meta = _working(meta, caller.label)
        s.commit()
        return {"id": art.id, "saved": len(good), "answers_on_file": on_file}
    finally:
        s.close()


# ---- write -----------------------------------------------------------------------------------------------------
def daily_writes() -> int:
    """ASSISTANT_DAILY_WRITES: most texts one key may ask for in a day. Each one costs the owner money."""
    try:
        return max(0, int(os.environ.get("ASSISTANT_DAILY_WRITES") or 20))
    except ValueError:
        return 20


def _writes_today(s, caller: Caller) -> int:
    rows = s.execute(select(AuditLog.payload).where(AuditLog.action == WRITE, AuditLog.created_at >= datetime.now(timezone.utc) - timedelta(hours=24)))
    return sum(1 for p in rows.scalars() if (p or {}).get("key_id") == caller.key_id)


def start_writing(caller: Caller, article_id: int, revise: bool = False, feedback: Optional[List[str]] = None, take_back: bool = False,
                  here: Any = None) -> dict:
    """Ask for the first draft, or send an existing one back with fixes. `here(article_id, regenerate)` starts the writing
    in this process (the owner's PC); without it the engine does it."""
    init_db()
    s = get_session()
    try:
        art, problem = _article(s, caller, article_id, change=True, take_back=take_back)
        if problem:
            return problem
        asked_today = _writes_today(s, caller)
        has_text = bool((art.content_md or "").strip())
        meta = art.meta if isinstance(art.meta, dict) else {}
        brief = meta.get("brief") if isinstance(meta.get("brief"), dict) else {}
        answered = bool(brief.get("first_hand") or brief.get("owner_evidence"))
        reviewed = bool(meta.get("review"))
        site_slug = art.site.slug if art.site else ""
    finally:
        s.close()
    if has_text and not revise:
        return _bad(f"article {article_id} already has a draft", "send revise=true with your fixes, or correct it with edit_draft", "invalid_state")
    if revise and not has_text:
        return _bad(f"article {article_id} has no draft to revise", "leave revise out for the first draft", "invalid_state")
    limit = daily_writes()
    if asked_today >= limit:
        return _bad(f"{limit} texts were asked for in the last 24 hours, which is the limit", "go on tomorrow, or correct small things with edit_draft",
                    "rate_limited")
    if revise:
        asked = service_reviews.request_revision(article_id, feedback, by=caller.label)
        if "error" in asked:
            return asked
    _mark(article_id, caller)
    out = here(article_id, revise) if here else _svc().leave_for_engine(article_id, regenerate=revise, by=caller.label, key_id=caller.key_id)
    if "error" in out:
        return out
    s = get_session()
    try:
        s.add(AuditLog(article_id=article_id, action=WRITE, payload={"by": caller.label, "key_id": caller.key_id, "revise": revise}))
        s.commit()
    finally:
        s.close()
    note = ("There is no saved review, so the rewrite has only your feedback and what the checks found."
            if revise and not reviewed else "" if answered or revise else
            "The owner has not answered the three questions for this post, so it will have no first-hand detail and may be refused.")
    return {"id": article_id, "site": site_slug, "started": True, "next": "Look with get_article in about two minutes. Do not ask more often than "
            "once a minute.", **({"note": note} if note else {})}


def _mark(article_id: int, caller: Caller) -> None:
    s = get_session()
    try:
        art = s.get(Article, article_id)
        art.meta = _working(dict(art.meta) if isinstance(art.meta, dict) else {}, caller.label)
        s.commit()
    finally:
        s.close()


def edit_draft(caller: Caller, article_id: int, version: str, edits: Optional[List[dict]] = None, title: str = "", summary: str = "",
               reason: str = "", take_back: bool = False) -> dict:
    """Exact replacements in the draft. All of them happen or none. `version` is the one get_article showed: a text that
    changed since is not touched."""
    edits = [e for e in edits or [] if isinstance(e, dict)]
    if not edits and not (title or "").strip() and not (summary or "").strip():
        return _bad("nothing to change", "send edits=[{find, replace}], a title or a summary")
    if len(edits) > MAX_EDITS:
        return _bad(f"at most {MAX_EDITS} edits at a time", "a change this big belongs to the writer: start_writing with revise=true")
    init_db()
    s = get_session()
    try:
        art, problem = _article(s, caller, article_id, change=True, take_back=take_back)
        if problem:
            return problem
        before = art.content_md or ""
        if not before.strip():
            return _bad(f"article {article_id} has no text yet", "start_writing first", "no_content")
        if version != review.article_hash(art):
            return _bad("the draft changed after you read it", "read it again with get_article, then edit the new text", "stale")
        text, problems = before, []
        meta = dict(art.meta) if isinstance(art.meta, dict) else {}
        faqs = [dict(f) for f in _parse_faqs(meta.get("faqs")) or []]
        faqs_changed = False
        for i, e in enumerate(edits, 1):
            find, put = str(e.get("find") or ""), str(e.get("replace") or "")
            spots = [(f, k) for f in faqs for k in ("question", "answer") if find and find in str(f[k])]
            count = text.count(find) + sum(str(f[k]).count(find) for f, k in spots) if find else 0
            if count != 1:
                problems.append(f"edit {i}: " + ("'find' is empty" if not find else "this text is not in the draft" if not count else
                                                 f"this text appears {count} times; include more of the sentence") + (f": '{find[:80]}'" if find else ""))
                continue
            if spots:
                f, k = spots[0]
                f[k] = str(f[k]).replace(find, put).strip()
                if not f[k]:
                    problems.append(f"edit {i}: that would leave an empty {k}")
                faqs_changed = True
            else:
                text = text.replace(find, put)
        if problems:
            return _bad("nothing was changed: " + "; ".join(problems[:5]), "correct these and send all edits again", problems=problems)
        if len(text.split()) < 50:
            return _bad("that would leave almost no text", "edit_draft is for corrections")
        new_title, new_summary = " ".join((title or "").split())[:300], _text(summary, 300)
        changed = [n for n, on in (("text", text != before), ("faqs", faqs_changed), ("title", new_title and new_title != art.title),
                                   ("summary", new_summary and new_summary != meta.get("summary"))) if on]
        if not changed:
            return _bad("nothing to change: it already reads like this")
        meta = freshness.bump_modified(meta, before, text)
        if faqs_changed:
            meta["faqs"] = faqs
        art.content_md, art.title = text, new_title or art.title
        if new_summary:
            meta["summary"] = new_summary
        meta = recheck_draft(meta, content=text, title=str(art.title or ""), site_base_url=(art.site.base_url if art.site else "") or "")
        meta["edit_log"] = [*(meta.get("edit_log") or []), {"at": datetime.now(timezone.utc).isoformat(), "note": _text(reason, 300),
                                                            "via": caller.label, "fields": changed}]
        meta = _working(meta, caller.label)
        meta["editor"]["edited_words"] = int(meta["editor"].get("edited_words") or 0) + sum(
            max(len(str(e.get("find") or "").split()), len(str(e.get("replace") or "").split())) for e in edits)
        art.meta = meta
        s.add(AuditLog(article_id=art.id, site_id=art.site_id, action="article.edit", payload={
            "by": caller.label, "via": "assistant", "note": _text(reason, 300), "fields": changed, "edits": len(edits)}))
        s.commit()
        return {"id": art.id, "changed": changed, "version": review.article_hash(art), "words": len(text.split()),
                "next": "The last review belongs to the old text. check_draft, then save_review for this version."}
    finally:
        s.close()


# ---- judge -----------------------------------------------------------------------------------------------------
def _open_checks(s, art: Article, links: bool) -> Tuple[List[str], List[str]]:
    """(what must be fixed, what to look at). A missing review is not listed: it is what the assistant does next."""
    gate = _assess_gate(s, art, links)
    return [b for b in gate["blocking"] if not b.startswith("review:")], [w for w in gate["warnings"] if not w.startswith("review:")]


_SETTINGS = "the owner, in Sites > this site > Settings > Brand voice"
_FIXES = {
    "draft check 'tldr'": "This post's layout wants a short TL;DR answer at the top. To drop it, save_brief structure.answer=lead and rewrite.",
    "draft check 'faqs'": "Too few questions and answers: rewrite, or set faq_count in the brief.",
    "draft check 'sources'": "Add a '## Sources' section listing the sources used.",
    "draft check 'summary'": "The summary (meta description) must be 1 to 160 characters: edit_draft summary=...",
    "draft check 'internal_links'": "Link to more pages of this site.",
    "links: not on the approved": f"Remove the link, or have it approved by {_SETTINGS}, 'Websites your posts may link to'.",
    "offer: this is a client site": f"Only {_SETTINGS}, 'What you sell', can add the services.",
}


def _how_to_fix(blocking: List[str], art: Article) -> List[str]:
    out = [f"{reason} -> {hint}" for reason in blocking for start, hint in _FIXES.items() if reason.startswith(start)]
    if any(r.startswith("draft check 'stale_year'") for r in blocking):
        found = _stale_year_in(art.content_md or "") or (art.title or "")
        out.append(f"draft check 'stale_year' -> this reads as if a past year were now: '{found[:200]}'. Change the year, or name the "
                   "source in the same sentence if it dates a fact.")
    return out[:12]


def check_draft(caller: Caller, article_id: int) -> dict:
    init_db()
    s = get_session()
    try:
        art, problem = _article(s, caller, article_id)
        if problem:
            return problem
        if not (art.content_md or "").strip():
            return _bad(f"article {article_id} has no text yet", "start_writing first", "no_content")
        meta = art.meta if isinstance(art.meta, dict) else {}
        blocking, warnings = _open_checks(s, art, True)
        recent = [md for _, _, md in _sibling_articles(s, art, 10)]
        style = style_check.check(art.content_md, title=art.title or "", summary=str(meta.get("summary") or ""), recent=recent)
        return {"id": art.id, "version": review.article_hash(art), "passes": not blocking, "must_fix": blocking[:30],
                "how_to_fix": _how_to_fix(blocking, art),
                "look_at": warnings[:30], "style": style_check.as_text(style)[:30], "words": len(art.content_md.split()),
                "note": "Your scores cannot overrule must_fix. Something only the owner can give (first-hand detail, a real price) is a "
                        "question for the owner, not something to invent."}
    finally:
        s.close()


def save_review(caller: Caller, article_id: int, version: str, scores: Dict[str, Any], fixes: Optional[List[dict]] = None,
                sources_checked: Optional[List[Any]] = None, summary: str = "", wrote_text: bool = False) -> dict:
    if not (version or "").strip():
        return _bad("version is missing", "send the version get_article showed with the text you read")
    init_db()
    s = get_session()
    try:
        art, problem = _article(s, caller, article_id, change=True, take_back=True)
        if problem:
            return problem
        editor = (art.meta or {}).get("editor") if isinstance(art.meta, dict) else None
        edited = int((editor or {}).get("edited_words") or 0) if isinstance(editor, dict) else 0
        mostly_own = edited > SELF_WRITTEN * max(1, len((art.content_md or "").split()))
    finally:
        s.close()
    return service_reviews.save_review(article_id, {"scores": scores, "fixes": fixes or [], "sources_checked": sources_checked or [], "summary": summary,
                                                    "wrote_text": bool(wrote_text) or mostly_own}, by=caller.label, kind="assistant", read_hash=version)


def send_to_owner(caller: Caller, article_id: int, note: str = "", with_open_checks: bool = False) -> dict:
    """The end of the assistant's work. What code still finds wrong is not hidden behind a good score: it has to be fixed,
    or sent along openly when only the owner can fix it."""
    init_db()
    s = get_session()
    try:
        art, problem = _article(s, caller, article_id, change=True)
        if problem:
            return problem
        if not (art.content_md or "").strip():
            return _bad(f"article {article_id} has no text yet", "start_writing first", "no_content")
        blocking, _ = _open_checks(s, art, None)
        verdict = service_reviews.review_of(art)["verdict"]
    finally:
        s.close()
    if blocking and not with_open_checks and verdict == review.READY:
        return _bad("the checks still find problems: " + "; ".join(blocking[:5]),
                    "fix them, or send with_open_checks=true when only the owner can, and say so in the note", "checks_failed", must_fix=blocking[:30])
    out = service_reviews.send_to_owner(article_id, note, by=caller.label, open_checks=blocking[:20])
    if "error" in out:
        return out
    return {**out, "open_checks": blocking[:20], "tell_the_owner": "It is in Approvals in the ContentFTE console. Say what is good, what is weak "
            "and what you could not verify."}
