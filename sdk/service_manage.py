"""Deciding about topics and articles, one by one or many at once.

Every item is handled by itself and gets its own answer, so one that can't be done never stops the others. Nothing is
forced: approving runs the quality checks on each article, and a published post is never rejected or deleted here.
A reason is kept with every "no", because the writer and the assistants read it (recent_reasons).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from sqlalchemy import select

from lib import keyword_evidence as ke
from lib.db import Article as ArticleModel
from lib.db import AuditLog, KeywordLedger, ReviewFeedback, get_session, init_db

from sdk import service_research
from sdk.service_core import _err, _site_by_slug, _svc, logger

MAX_ITEMS, MAX_NEW_TOPICS, MIN_REASON = 50, 100, 5
APPROVE, SEND_BACK, REJECT, REOPEN = "approve", "send_back", "reject", "reopen"
DECISIONS = (APPROVE, SEND_BACK, REJECT, REOPEN)
ON_SITE = "it is published: delete it from its own page if you really want to"
WRITING = "it is being written right now"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ids(raw: Any) -> List[int]:
    """The numbers in the request, each once, in the order given."""
    out: List[int] = []
    for value in raw if isinstance(raw, (list, tuple)) else []:
        if str(value).lstrip("-").isdigit() and int(value) not in out:
            out.append(int(value))
    return out


def _bad(problem: str, next_step: str = "") -> Dict[str, Any]:
    return {**_err(problem, next_step), "code": "invalid_input"}


def _checked(raw: Any, what: str) -> tuple[List[int], Optional[dict]]:
    ids = _ids(raw)
    if not ids:
        return [], _bad(f"no {what} chosen", "send a list of ids")
    if len(ids) > MAX_ITEMS:
        return [], _bad(f"at most {MAX_ITEMS} at a time", "send them in parts")
    return ids, None


def _each(ids: List[int], one: Callable[[int], Dict[str, Any]]) -> Dict[str, Any]:
    results = []
    for item in ids:
        try:
            results.append({"id": item, **one(item)})
        except Exception as exc:  # noqa: BLE001 - one broken item must not stop the others
            logger.exception("bulk action failed on #%s", item)
            results.append({"id": item, "ok": False, "problem": f"something went wrong ({type(exc).__name__})"})
    done = sum(1 for r in results if r["ok"])
    return {"done": done, "failed": len(results) - done, "results": results}


def _is_writing(meta: Any) -> bool:
    from sdk.service_runs import ACTIVE, run_view
    run = run_view(meta)
    return bool(run and run["state"] in ACTIVE)


def _look(article_id: int, site_slug: str) -> Dict[str, Any]:
    """What a decision needs to know about one article. An article of another site looks like a missing one."""
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is None or (site_slug and (art.site is None or art.site.slug != site_slug)):
            return {"problem": "there is no such article"}
        return {"title": art.title or f"Article {art.id}", "status": art.status, "writing": _is_writing(art.meta),
                "text": bool((art.content_md or "").strip())}
    finally:
        s.close()


# ---- articles --------------------------------------------------------------------------------------------------
def _release_topic(s, art: ArticleModel, status: str, reason: str, by: str) -> Optional[int]:
    """Take the topic away from an article that won't be used, so the topic can be decided about again."""
    row = s.get(KeywordLedger, art.keyword_id) if art.keyword_id else None
    if row is None:
        return None
    snap = ke.as_dict(row.research_snapshot)
    row.research_snapshot = {**snap, ke.EVIDENCE: {**ke.evidence_of(snap), "decision": {
        "decision": "article_rejected", "reason": reason[:400], "by": by, "at": _now()}}}
    row.status, art.keyword_id = status, None
    return row.id


def take_back(s, art: ArticleModel) -> None:
    """A rejected article is wanted after all: give it its topic back, unless another article has it by now."""
    meta = dict(art.meta) if isinstance(art.meta, dict) else {}
    old = meta.pop("rejected", None)
    art.meta = meta
    topic = old.get("keyword_id") if isinstance(old, dict) else None
    row = s.get(KeywordLedger, topic) if topic and not art.keyword_id else None
    if row is None or row.site_id != art.site_id:
        return
    if s.execute(select(ArticleModel.id).where(ArticleModel.keyword_id == row.id)).first() is None:
        art.keyword_id = row.id
        row.status = "drafted" if (art.content_md or "").strip() else "briefed"


def reject_article(article_id: int, reason: str, keep_topic: bool = False, by: str = "", site_slug: str = "") -> dict:
    """The owner doesn't want this article. It stays in the list as rejected and can be brought back. Its topic is
    rejected with it, or goes back in the queue for a new article with `keep_topic`."""
    reason = " ".join(str(reason or "").split())
    if len(reason) < MIN_REASON:
        return _bad("say why it is rejected", "the writer learns from the reason")
    init_db()
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is None or (site_slug and (art.site is None or art.site.slug != site_slug)):
            return _err(f"article {article_id} not found", "run list_articles first")
        problem = (ON_SITE if art.status == "published" else "it is already rejected" if art.status == "rejected" else
                   WRITING if _is_writing(art.meta) else "")
        if problem:
            return {**_err(problem), "code": "invalid_state"}
        before, topic = art.status, _release_topic(s, art, "approved" if keep_topic else "retired", reason, by)
        meta = dict(art.meta) if isinstance(art.meta, dict) else {}
        scores = meta.get("scores") if isinstance(meta.get("scores"), dict) else {}
        art.meta = {**meta, "rejected": {"reason": reason[:600], "by": by, "at": _now(), "was": before, "keyword_id": topic}}
        art.status = "rejected"
        s.add(AuditLog(article_id=art.id, site_id=art.site_id, action="article.reject",
                       payload={"reason": reason[:600], "was": before, "keep_topic": bool(keep_topic), "by": by}))
        s.add(ReviewFeedback(site_id=art.site_id, article_id=art.id, title=art.title or "", status="rejected",
                             score=scores.get("quality", scores.get("overall")), summary=str(meta.get("summary") or ""),
                             notes=reason[:2000], decided_by=by or "console"))
        s.commit()
        return {"id": art.id, "status": art.status}
    finally:
        s.close()


def _ask_for_changes(article_id: int, reason: str, by: str) -> None:
    """The reason also becomes the instruction for the next rewrite of this text."""
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is not None and (art.content_md or "").strip():
            meta = dict(art.meta) if isinstance(art.meta, dict) else {}
            art.meta = {**meta, "revision_request": {"feedback": [reason[:900]], "by": by[:120], "at": _now()}}
            s.commit()
    finally:
        s.close()


def decide_articles(ids: List[int], decision: str, reason: str = "", *, keep_topic: bool = False, by: str = "",
                    site_slug: str = "") -> dict:
    """approve | send_back | reject | reopen for up to 50 articles. An article that fails the checks is left as it is
    and listed with what is wrong; there is no way to force it here."""
    ids, problem = _checked(ids, "articles")
    decision, reason = str(decision or "").strip().lower(), " ".join(str(reason or "").split())
    if problem:
        return problem
    if decision not in DECISIONS:
        return _bad(f"decision must be one of {', '.join(DECISIONS)}")
    if decision in (REJECT, SEND_BACK) and len(reason) < MIN_REASON:
        return _bad("say why", "the writer learns from the reason")
    init_db()
    via = by or "console"

    def one(article_id: int) -> Dict[str, Any]:
        art = _look(article_id, site_slug)
        if "problem" in art:
            return {"ok": False, "label": f"Article {article_id}", "problem": art["problem"]}
        said = {"label": art["title"]}
        blocked = (WRITING if art["writing"] else
                   "it is published" if art["status"] == "published" else
                   "it has no text yet" if decision in (APPROVE, SEND_BACK) and not art["text"] else
                   "it is already approved" if decision == APPROVE and art["status"] == "approved" else
                   "it is not rejected" if decision == REOPEN and art["status"] != "rejected" else "")
        if blocked:
            return {**said, "ok": False, "status": art["status"], "problem": ON_SITE if decision == REJECT and art["status"] == "published" else blocked}
        if decision == REJECT:
            res = reject_article(article_id, reason, keep_topic, by, site_slug)
        elif decision == REOPEN:
            res = _reopen(article_id, by)
        else:
            res = _svc().approve_article(article_id, decision == APPROVE, reason, via=via)
        if "error" in res:
            gate = res.get("gate") if isinstance(res.get("gate"), dict) else {}
            return {**said, "ok": False, "status": art["status"], "code": res.get("code") or "", "blocking": gate.get("blocking") or [],
                    "problem": "it did not pass the checks" if gate else str(res["error"])}
        if decision == SEND_BACK:
            _ask_for_changes(article_id, reason, by)
        return {**said, "ok": True, "status": res["status"]}

    return {"decision": decision, **_each(ids, one)}


def _reopen(article_id: int, by: str) -> dict:
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        take_back(s, art)
        art.status = "needs_review" if (art.content_md or "").strip() else "briefed"
        s.add(AuditLog(article_id=art.id, site_id=art.site_id, action="article.reopen", payload={"by": by}))
        s.commit()
        return {"id": art.id, "status": art.status}
    finally:
        s.close()


def delete_articles(ids: List[int], *, by: str = "", site_slug: str = "") -> dict:
    """Delete up to 50 articles. Published ones and ones being written are left out and named."""
    ids, problem = _checked(ids, "articles")
    if problem:
        return problem
    init_db()

    def one(article_id: int) -> Dict[str, Any]:
        art = _look(article_id, site_slug)
        if "problem" in art:
            return {"ok": False, "label": f"Article {article_id}", "problem": art["problem"]}
        why = ON_SITE if art["status"] == "published" else WRITING if art["writing"] else ""
        if why:
            return {"ok": False, "label": art["title"], "status": art["status"], "problem": why}
        res = _svc().delete_article(article_id, by=by)
        return {"ok": "error" not in res, "label": art["title"], **({"problem": res["error"]} if "error" in res else {"status": "deleted"})}

    return _each(ids, one)


# ---- topics ----------------------------------------------------------------------------------------------------
def add_topics(site_slug: str, topics: List[Any], *, by: str = "", approve: bool = True, allow_overlap: bool = False) -> dict:
    """Topics the owner typed: words, or {keyword, intent, reason}. Typing a topic is a decision, so it is approved
    unless `approve` is off. One the site already covers is refused and named."""
    items, seen = [], set()
    for t in topics if isinstance(topics, list) else []:
        t = dict(t) if isinstance(t, dict) else {"keyword": t}
        t["keyword"] = " ".join(str(t.get("keyword") or "").split())
        if t["keyword"] and t["keyword"].lower() not in seen:
            seen.add(t["keyword"].lower())
            items.append({**{k: t[k] for k in ("keyword", "intent", "reason") if t.get(k)}, "allow_overlap": bool(allow_overlap)})
    if not items:
        return _bad("no topics given", "write one topic per line")
    if len(items) > MAX_NEW_TOPICS:
        return _bad(f"at most {MAX_NEW_TOPICS} topics at a time", "send them in parts")
    results: List[Dict[str, Any]] = []
    for start in range(0, len(items), service_research.MAX_KEYWORDS):
        saved = service_research.save_keywords(site_slug, items[start:start + service_research.MAX_KEYWORDS], by=by)
        if "error" in saved:
            return saved
        for t in saved["topics"]:
            known = t["saved"] and not t["new"]
            results.append({"id": t.get("id"), "label": t["keyword"], "ok": t["saved"], "status": t.get("status"),
                            **({"note": f"it was already in the list ({t['status']})"} if known else {}),
                            **({"covered_by": t["covered_by"]} if t.get("covered_by") else {}),
                            **({"problem": "; ".join(t["problems"])} if not t["saved"] else {})})
    new = [r for r in results if r["ok"] and r["status"] == "researched"]
    if approve and new:
        done = service_research.decide_keywords(site_slug, [{"id": r["id"], "decision": APPROVE} for r in new], by=by)
        status = {r.get("id"): r.get("status") for r in done.get("results", []) if r["ok"]}
        for r in new:
            r["status"] = status.get(r["id"], r["status"])
    ok = sum(1 for r in results if r["ok"])
    return {"done": ok, "failed": len(results) - ok, "results": results}


def decide_topics(site_slug: str, ids: List[int], decision: str, reason: str = "", *, by: str = "") -> dict:
    """approve | reject | later for up to 50 topics."""
    ids, problem = _checked(ids, "topics")
    if problem:
        return problem
    if decision not in service_research.DECISIONS:
        return _bad(f"decision must be one of {', '.join(service_research.DECISIONS)}")
    if decision == REJECT and len(str(reason or "").strip()) < MIN_REASON:
        return _bad("say why", "the next research learns from the reason")
    res = service_research.decide_keywords(site_slug, [{"id": i, "decision": decision, "reason": reason} for i in ids], by=by)
    if "error" in res:
        return res
    results = [{"id": i, "label": r["topic"], "ok": r["ok"], **({"status": r["status"]} if r["ok"] else {"problem": r["problem"]})}
               for i, r in zip(ids, res["results"])]
    return {"decision": decision, "done": res["changed"], "failed": res["failed"], "results": results}


def delete_topics(site_slug: str, ids: List[int], *, by: str = "") -> dict:
    """Delete up to 50 topics. One that belongs to an article is left out: the article would lose its keyword."""
    ids, problem = _checked(ids, "topics")
    if problem:
        return problem
    init_db()
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        if site is None:
            return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")

        def one(keyword_id: int) -> Dict[str, Any]:
            row = s.get(KeywordLedger, keyword_id)
            if row is None or row.site_id != site.id:
                return {"ok": False, "label": f"Topic {keyword_id}", "problem": "there is no such topic on this site"}
            used = s.execute(select(ArticleModel.title).where(ArticleModel.keyword_id == row.id)).scalars().first()
            if used is not None:
                return {"ok": False, "label": row.keyword, "status": row.status, "problem": f"the article '{used}' belongs to it"}
            label = row.keyword
            s.delete(row)
            try:
                s.commit()
            except Exception:
                s.rollback()
                raise
            return {"ok": True, "label": label, "status": "deleted"}

        out = _each(ids, one)
        gone = [r["label"] for r in out["results"] if r["ok"]]
        if gone:
            s.add(AuditLog(site_id=site.id, action="research.delete", payload={"by": by, "topics": gone}))
            s.commit()
        return out
    finally:
        s.close()


# ---- what was turned down, and why -----------------------------------------------------------------------------
def recent_reasons(s, site_id: int, limit: int = 8) -> List[Dict[str, str]]:
    """The latest articles that were rejected or sent back with a reason a person typed, newest first, each once."""
    out: List[Dict[str, str]] = []
    rows = s.execute(select(ReviewFeedback).where(
        ReviewFeedback.site_id == site_id, ReviewFeedback.status.in_(("rejected", "needs_review")),
        ReviewFeedback.notes != "").order_by(ReviewFeedback.decided_at.desc()).limit(limit * 4)).scalars()
    for r in rows:
        note = " ".join((r.notes or "").split())
        # Older console versions wrote this line by themselves.
        if len(note) < MIN_REASON or note.lower().startswith("rejected from approvals queue") or any(o["reason"] == note for o in out):
            continue
        out.append({"title": r.title or "", "decision": "rejected" if r.status == "rejected" else "sent back", "reason": note[:300],
                    "on": r.decided_at.date().isoformat() if r.decided_at else ""})
        if len(out) >= limit:
            break
    return out


def turned_down_topics(s, site_id: int, limit: int = 12) -> List[Dict[str, str]]:
    """Topics somebody rejected, with the reason: the next research should not bring them back."""
    out = []
    for row in s.execute(select(KeywordLedger).where(KeywordLedger.site_id == site_id, KeywordLedger.status == "retired")
                         .order_by(KeywordLedger.id.desc()).limit(200)).scalars():
        said = ke.evidence_of(row.research_snapshot).get("decision")
        if isinstance(said, dict) and said.get("reason"):
            out.append({"topic": row.keyword, "reason": str(said["reason"])[:300], "at": str(said.get("at") or "")})
    return sorted(out, key=lambda r: r["at"], reverse=True)[:limit]
