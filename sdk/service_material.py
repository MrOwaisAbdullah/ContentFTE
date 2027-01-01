"""What only the owner can give an article: answers to three questions, and material such as a video transcript.

Answers are the owner's own words: they back first-person sentences and are kept as voice notes for later posts.
A transcript says whose video it is; someone else's is information, never the owner's experience (lib/source_material).
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Dict, List

from sqlalchemy import delete, func

from lib import experience, source_material
from lib import keyword_evidence as ke
from lib.db import Article as ArticleModel
from lib.db import AuditLog, BrainEntry, KeywordLedger, get_session, init_db

from sdk.service_core import _err

MAX_ANSWERS = 10
MIN_ANSWER = 20


def _topic(art) -> str:
    meta = art.meta if isinstance(art.meta, dict) else {}
    return str(meta.get("keyword") or art.title or "").strip()[:120]


# Short on purpose: they are read on the article's own page, and a full title inside each one reads badly.
DEFAULT_QUESTIONS = ("What have you charged or paid for this, and when?",
                     "What mistake have you seen people make with this?",
                     "What surprised you when you did it yourself?")


def _brief(art) -> Dict[str, Any]:
    meta = art.meta if isinstance(art.meta, dict) else {}
    return dict(meta["brief"]) if isinstance(meta.get("brief"), dict) else {}


def _stored(s, art) -> List[dict]:
    snapshot = None
    if art.keyword_id:
        row = s.get(KeywordLedger, art.keyword_id)
        snapshot = row.research_snapshot if row is not None else None
    return source_material.collect(art.meta, snapshot)


SHORT_QUESTIONS = ("What do your customers ask you about this, and what do you answer?",
                   "What should the reader do when it goes wrong? Give one real case.")


def _claimed(content: str) -> List[str]:
    """The sentences that say something happened to the owner, as the reader sees them."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", content or "")
    return [" ".join(x.split())[:180] for x in re.split(r"(?<=[.!?])\s+|\n+", text) if experience.first_person_claims(x)]


def _problem_questions(article_id: int, content: str) -> List[tuple]:
    """(question, why) for each failed check that only the owner can put right."""
    if not content.strip():
        return []
    from sdk.service_gates import check_article_gate
    failed = check_article_gate(article_id, check_links=False).get("blocking") or []
    asks = []
    if any(str(r).startswith("experience:") for r in failed):
        asks += [(f'The draft says: "{c}" What really happened? If nothing did, remove that sentence.', "claim") for c in _claimed(content)[:2]]
    if any("'words' failed" in str(r) for r in failed):
        asks += [(q, "short") for q in SHORT_QUESTIONS]
    return asks


def material_view(article_id: int) -> dict:
    """The three questions with any answers, and the material on file (without its text)."""
    init_db()
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is None:
            return _err(f"article {article_id} not found", "run list_articles first")
        brief = _brief(art)
        given = [{"question": str(a.get("question") or ""), "answer": str(a.get("answer") or "")}
                 for a in brief.get("owner_answers") or [] if isinstance(a, dict)]
        seen = {g["question"].lower() for g in given}
        ask = brief.get("owner_questions") if isinstance(brief.get("owner_questions"), list) else []
        for q in [*ask, *DEFAULT_QUESTIONS]:
            q = " ".join(str(q).split())[:300]
            if len(given) >= 3:
                break
            if q and q.lower() not in seen:
                given.append({"question": q, "answer": ""})
                seen.add(q.lower())
        view = {"id": art.id, "questions": given, "sources": source_material.public_view(_stored(s, art))}
        content = art.content_md or ""
    finally:
        s.close()
    # What the checks found comes first; the form holds three.
    answered = {g["question"].lower() for g in view["questions"] if g["answer"]}
    asks = [{"question": q[:300], "answer": "", "why": why} for q, why in _problem_questions(article_id, content)
            if q[:300].lower() not in answered][:3]
    if asks:
        view["questions"] = [*asks, *[g for g in view["questions"] if g["question"].lower() not in {a["question"].lower() for a in asks}]][:3]
    return view


def clean_answers(answers: Any) -> List[Dict[str, str]]:
    good = []
    for a in (answers if isinstance(answers, list) else [])[:MAX_ANSWERS]:
        a = a if isinstance(a, dict) else {}
        question = " ".join(str(a.get("question") or "").split())[:300]
        answer = str(a.get("answer") or "").replace("\x00", "").strip()[:4000]
        if question and len(answer) >= MIN_ANSWER:
            good.append({"question": question, "answer": answer})
    return good


def store_answers(s, art, good: List[Dict[str, str]], by: str) -> tuple[Dict[str, Any], int]:
    """Put the answers on the article (in the given session, not committed). -> (the new meta, answers on file)."""
    meta = dict(art.meta) if isinstance(art.meta, dict) else {}
    brief = _brief(art)
    now = datetime.now(timezone.utc).isoformat()
    asked = {g["question"].lower() for g in good}
    kept = [a for a in brief.get("owner_answers") or [] if isinstance(a, dict) and str(a.get("question")).lower() not in asked]
    rows = [*kept, *({**g, "by": by, "at": now} for g in good)][-MAX_ANSWERS:]
    # `first_hand` is what the writer and the checks read; the questions are only for people.
    brief.update(owner_answers=rows, first_hand=[r["answer"] for r in rows])
    meta["brief"] = brief
    topic = _topic(art)
    s.execute(delete(BrainEntry).where(BrainEntry.article_id == art.id, BrainEntry.source == "owner_answer",
                                       func.lower(BrainEntry.title).in_(asked)))
    for g in good:
        s.add(BrainEntry(site_id=art.site_id, article_id=art.id, kind="voice", title=g["question"], tags=[topic] if topic else [],
                         content=g["answer"], source="owner_answer"))
    s.add(AuditLog(article_id=art.id, site_id=art.site_id, action="article.owner_answers", payload={"by": by, "answers": len(good)}))
    return meta, len(rows)


def save_answers(article_id: int, answers: List[dict], by: str = "") -> dict:
    good = clean_answers(answers)
    if not good:
        return {**_err(f"write at least one answer of {MIN_ANSWER} characters or more"), "code": "invalid_input"}
    init_db()
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is None:
            return _err(f"article {article_id} not found", "run list_articles first")
        art.meta, on_file = store_answers(s, art, good, str(by or "")[:120])
        s.commit()
        return {"id": art.id, "saved": len(good), "answers_on_file": on_file}
    finally:
        s.close()


def delete_source(article_id: int, source_id: str, by: str = "") -> dict:
    """Take material off an article (and off its topic, where an assistant may have saved it)."""
    init_db()
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is None:
            return _err(f"article {article_id} not found", "run list_articles first")
        found = False

        def without(items):
            nonlocal found
            left = [i for i in items or [] if not (isinstance(i, dict) and i.get("id") == source_id)]
            found = found or len(left) != len(items or [])
            return left

        meta = dict(art.meta) if isinstance(art.meta, dict) else {}
        meta[source_material.META_KEY] = without(meta.get(source_material.META_KEY))
        if source_id == "legacy" and isinstance(meta.get("brief"), dict) and meta["brief"].get("source_transcript"):
            meta["brief"] = {k: v for k, v in meta["brief"].items() if not k.startswith("source_transcript")}
            found = True
        art.meta = meta
        row = s.get(KeywordLedger, art.keyword_id) if art.keyword_id else None
        if row is not None:
            snap = ke.as_dict(row.research_snapshot)
            ev = ke.evidence_of(snap)
            if ev.get("sources"):
                ev["sources"] = without(ev["sources"])
                row.research_snapshot = {**snap, ke.EVIDENCE: ev}
        if not found:
            return _err("that material is not on this article")
        s.add(AuditLog(article_id=art.id, site_id=art.site_id, action="research.source_removed", payload={"by": by, "source": source_id}))
        s.commit()
        return {"id": art.id, "removed": True}
    finally:
        s.close()
