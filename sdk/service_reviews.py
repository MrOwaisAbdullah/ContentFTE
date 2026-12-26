"""Judging a draft: saving a review, sending its fixes back to the writer, handing the draft to the owner.

Whoever judges (an outside assistant, the built-in judge or a person) goes through the same door. The rules a review
must meet are in lib/review.py. Nothing here approves or publishes.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from lib import review
from lib.db import Article as ArticleModel
from lib.db import AuditLog, get_session, init_db

from sdk.service_core import _err, _parse_faqs

JUDGED = ("drafted", "generated", "needs_review", "approved")


def _load(s, article_id: int):
    art = s.get(ArticleModel, article_id)
    if art is None:
        return None, _err(f"article {article_id} not found", "run list_articles first")
    if not (art.content_md or "").strip():
        return None, {**_err(f"article {article_id} has no text yet", "write it first"), "code": "no_content"}
    if art.status not in JUDGED:
        return None, {**_err(f"article {article_id} is {art.status}", "only drafts are judged"), "code": "wrong_status"}
    return art, None


def _view(st: Dict[str, Any]) -> Dict[str, Any]:
    latest = st.get("latest") or {}
    return {"state": st["state"], "verdict": st.get("verdict"), "rounds_used": st["rounds_used"], "rounds_left": st["rounds_left"],
            **({"overall": latest.get("overall"), "scores": latest.get("sub_scores"), "evidence": latest.get("evidence"),
                "fixes": latest.get("guidance"), "summary": latest.get("summary"), "by": latest.get("by"), "kind": latest.get("kind"),
                "sources_checked": latest.get("sources_checked"), "wrote_text": bool(latest.get("wrote_text")), "at": latest.get("at")} if latest else {})}


def review_of(art: ArticleModel) -> Dict[str, Any]:
    """Everything the article page shows: verdict, scores with their quotes, and the fixes asked for."""
    return {"required": review.required(art.meta), **_view(review.state(art.meta, review.article_hash(art)))}


def handover_of(art: ArticleModel) -> Optional[Dict[str, Any]]:
    """What the owner has to see before approving an assistant's work: its note, and the answers it saved as the owner's
    own words. A post may say "I" because of those, so the owner checks that they really said it."""
    meta = art.meta if isinstance(art.meta, dict) else {}
    sent = meta.get("sent_to_owner") if isinstance(meta.get("sent_to_owner"), dict) else {}
    brief = meta.get("brief") if isinstance(meta.get("brief"), dict) else {}
    answers = [{k: str(a.get(k) or "") for k in ("question", "answer", "by", "at")} for a in brief.get("owner_answers") or [] if isinstance(a, dict)]
    out = {**({"note": str(sent["note"]), "by": str(sent.get("by") or ""), "at": str(sent.get("at") or "")} if sent.get("note") else {}),
           **({"answers": answers} if answers else {})}
    return out or None


def review_badge(art: ArticleModel) -> Dict[str, Any]:
    """The short form for a list row."""
    needed = review.required(art.meta)
    if not review.reviews_of(art.meta):
        return {"state": "none", "verdict": None, "required": needed}
    st = review.state(art.meta, review.article_hash(art))
    return {"state": st["state"], "verdict": st["verdict"], "required": needed}


def review_state(article_id: int) -> dict:
    init_db()
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is None:
            return _err(f"article {article_id} not found", "run list_articles first")
        return {"id": art.id, **review_of(art)}
    finally:
        s.close()


def save_review(article_id: int, raw: Dict[str, Any], by: str = "", kind: str = "assistant", read_hash: str = "") -> dict:
    """Store a review of the current text. `read_hash`: the version the reviewer read; a draft changed since then is
    refused, because the scores would belong to other words."""
    if kind not in review.KINDS:
        return {**_err(f"kind must be one of {', '.join(review.KINDS)}"), "code": "invalid_input"}
    init_db()
    s = get_session()
    try:
        art, problem = _load(s, article_id)
        if problem:
            return problem
        meta = dict(art.meta) if isinstance(art.meta, dict) else {}
        now_hash = review.article_hash(art)
        if read_hash and read_hash != now_hash:
            return {**_err("the draft changed after you read it", "read it again, then review the new text"), "code": "stale"}
        clean, problems = review.validate(raw, content_md=art.content_md or "", title=art.title or "",
                                          summary=str(meta.get("summary") or ""), faqs=_parse_faqs(meta.get("faqs")))
        if clean is None:
            return {**_err("the review was not saved: " + "; ".join(problems[:6]), "correct these points and send it again"),
                    "code": "invalid_review", "problems": problems}
        row = {**clean, "wrote_text": bool(raw.get("wrote_text")), "by": str(by or "")[:120], "kind": kind, "content_hash": now_hash, "cycle": review.cycle_of(meta)}
        meta["reviews"] = [*review.reviews_of(meta), row][-review.MAX_REVIEWS:]
        meta["scores"] = {"overall": clean["overall"], "sub_scores": clean["sub_scores"], "source": "review", "by": row["by"],
                          "kind": kind, "content_hash": now_hash, "at": clean["at"]}
        art.meta = meta
        st = review.state(meta, now_hash)
        s.add(AuditLog(article_id=art.id, site_id=art.site_id, action="article.review", payload={
            "by": row["by"], "kind": kind, "overall": clean["overall"], "verdict": st["verdict"], "round": st["rounds_used"]}))
        s.commit()
        return {"id": art.id, "saved": True, "meaning": {
            review.READY: "It passes. Send it to the owner.",
            review.REVISE: "Send the fixes back to the writer, or correct small things yourself, then review the new text.",
            review.NEEDS_DECISION: f"{review.MAX_ROUNDS} rounds did not get it there. Send it to the owner to decide.",
        }[st["verdict"]], **_view(st)}
    finally:
        s.close()


def request_revision(article_id: int, feedback: Optional[List[str]] = None, by: str = "") -> dict:
    """Leave the fixes for the writer; the next write edits the draft instead of starting again. Without `feedback` the
    latest review's fixes are used."""
    init_db()
    s = get_session()
    try:
        art, problem = _load(s, article_id)
        if problem:
            return problem
        meta = dict(art.meta) if isinstance(art.meta, dict) else {}
        st = review.state(meta, review.article_hash(art))
        if st["rounds_left"] <= 0:
            return {**_err(f"{review.MAX_ROUNDS} rounds are used up", "send it to the owner to decide"), "code": "needs_decision"}
        lines = [" ".join(str(f).split())[:900] for f in feedback or [] if str(f).strip()]
        if not lines and st["state"] == "current":
            lines = review.as_feedback(st["latest"])
        if not lines:
            return {**_err("nothing to change", "review the current text first, or say what to change"), "code": "invalid_input"}
        meta["revision_request"] = {"feedback": lines[:20], "by": str(by or "")[:120], "at": datetime.now(timezone.utc).isoformat()}
        art.meta = meta
        s.add(AuditLog(article_id=art.id, site_id=art.site_id, action="article.revision_requested", payload={"by": by, "fixes": len(lines)}))
        s.commit()
        return {"id": art.id, "requested": True, "fixes": len(lines), "round": st["rounds_used"]}
    finally:
        s.close()


def send_to_owner(article_id: int, note: str = "", by: str = "", open_checks: Optional[List[str]] = None) -> dict:
    """The end of an assistant's work: the draft waits in Approvals with its review. Needs a review of the current text
    that passes, or the last round used up."""
    init_db()
    s = get_session()
    try:
        art, problem = _load(s, article_id)
        if problem:
            return problem
        meta = dict(art.meta) if isinstance(art.meta, dict) else {}
        now_hash = review.article_hash(art)
        st = review.state(meta, now_hash)
        if st["verdict"] not in (review.READY, review.NEEDS_DECISION):
            why = {"none": "it has no review yet", "stale": "it changed after its review"}.get(st["state"], "its review asks for changes")
            return {**_err(f"not ready for the owner: {why}", "review the current text first"), "code": "not_ready"}
        if isinstance(meta.get("editor"), dict):
            meta["editor"] = {**meta["editor"], "active": False}
        meta["review_required"] = True
        meta["sent_to_owner"] = {"at": datetime.now(timezone.utc).isoformat(), "by": str(by or "")[:120], "note": str(note or "").strip()[:600],
                                 "verdict": st["verdict"], "content_hash": now_hash,
                                 **({"open_checks": open_checks} if open_checks else {})}
        art.meta = meta
        s.add(AuditLog(article_id=art.id, site_id=art.site_id, action="article.sent_to_owner", payload={"by": by, "verdict": st["verdict"]}))
        s.commit()
        return {"id": art.id, "status": art.status, "verdict": st["verdict"], "waiting_for": "the owner's approval in the console"}
    finally:
        s.close()
