"""The rules a review of a draft must meet, whoever wrote it: an outside assistant, the built-in judge or a person.

A score is easy to invent, so a review is refused unless it can be checked:
  * six scores from 0 to 100, each with a reason and at least one passage copied exactly from the draft;
  * every requested fix says what was seen, what to change, how to tell that it failed, and what to watch;
  * a score under the floor comes with a fix for it.
The verdict is computed here with lib/eval_gate.py, never taken from the reviewer. A review belongs to the exact text it
read (`content_hash`), so any later edit makes it out of date. Pure functions, no I/O.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from lib.eval_gate import PUBLISH_THRESHOLD, SUB_SCORE_FLOOR, SUB_SCORES, EvalReport, check_gate, computed_overall
from lib.keyword_evidence import now_iso

MAX_ROUNDS = 3
MAX_REVIEWS = 10
EDITOR_HOURS = 72
MIN_QUOTE_WORDS = 4
MIN_REASON = 20
KINDS = ("assistant", "builtin", "person")
READY, REVISE, NEEDS_DECISION = "ready", "revise", "needs_decision"

MEANING = {
    "accuracy": "every figure, date, price and named capability is supported by a source you opened",
    "depth": "answers the whole question, every part of it, with working detail; no thin section",
    "seo": "title and description earn the click honestly, the main question is answered at once, links are real",
    "voice": "sounds like this site's owner; no stock phrases, no padding, no template feel",
    "originality": "has something the top results lack; it could not run unchanged under a competitor's logo",
    "citability": "key facts stand alone in one or two sentences with their source",
}


def content_hash(content_md: str, title: str = "", summary: str = "", faqs: Any = None) -> str:
    """Of what a reader sees. Spaces at line ends do not count as a change."""
    body = "\n".join(line.rstrip() for line in (content_md or "").replace("\r\n", "\n").strip().split("\n"))
    extra = json.dumps([str(title or "").strip(), str(summary or "").strip(), faqs or []], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(f"{body}\x00{extra}".encode()).hexdigest()[:20]


def article_hash(art: Any) -> str:
    meta = art.meta if isinstance(art.meta, dict) else {}
    return content_hash(art.content_md or "", art.title or "", meta.get("summary") or "", meta.get("faqs"))


def _flat(text: Any) -> str:
    """For comparing a quote with the draft: markup, quote style, dashes and spacing do not matter; the words do."""
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", str(text or ""))
    t = re.sub(r"[*_`#>|]", " ", t)
    t = t.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("–", "-").replace("—", "-")
    return " ".join(t.lower().split())


def in_draft(quote: Any, haystack: str) -> bool:
    """`haystack` is already flattened. A quote may skip text with '...'; its pieces must appear in that order."""
    pieces = [_flat(p).strip(" .,;:'\"-") for p in re.split(r"\s*(?:\[?\.\.\.\]?|…)\s*", str(quote or ""))]
    pieces = [p for p in pieces if p]
    if not pieces or sum(len(p.split()) for p in pieces) < MIN_QUOTE_WORDS:
        return False
    pos = 0
    for piece in pieces:
        found = haystack.find(piece, pos)
        if found < 0:
            return False
        pos = found + len(piece)
    return True


def validate(raw: Any, *, content_md: str, title: str = "", summary: str = "", faqs: Any = None) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """(clean review, []) or (None, every problem found), so the reviewer can correct all of them in one go."""
    if not isinstance(raw, dict):
        return None, ["the review must be an object with scores, fixes and summary"]
    problems: List[str] = []
    haystack = _flat("\n".join([str(title), str(summary), content_md or "",
                                " ".join(f"{f.get('question')} {f.get('answer')}" for f in faqs or [] if isinstance(f, dict))]))
    scores_in = raw.get("scores") if isinstance(raw.get("scores"), dict) else {}
    unknown = [k for k in scores_in if k not in SUB_SCORES]
    if unknown:
        problems.append(f"unknown score name(s): {', '.join(map(str, unknown))}")
    subs: Dict[str, int] = {}
    evidence: Dict[str, dict] = {}
    for name in SUB_SCORES:
        val = scores_in.get(name)
        if not isinstance(val, dict):
            problems.append(f"{name}: missing (needs score, reason and quotes)")
            continue
        try:
            points = float(val.get("score"))
        except (TypeError, ValueError):
            points = -1
        if not 0 <= points <= 100:
            problems.append(f"{name}: score must be a number from 0 to 100")
            continue
        reason = str(val.get("reason") or "").strip()
        if len(reason) < MIN_REASON:
            problems.append(f"{name}: say why (at least one sentence)")
        quotes = val.get("quotes") if isinstance(val.get("quotes"), list) else [val["quotes"]] if val.get("quotes") else []
        quotes = [str(q).strip() for q in quotes if str(q).strip()][:4]
        if not quotes:
            problems.append(f"{name}: copy at least one passage from the draft that shows it")
        for q in quotes:
            if not in_draft(q, haystack):
                problems.append(f"{name}: this quote is not in the draft (copy at least {MIN_QUOTE_WORDS} words exactly): '{q[:90]}'")
        subs[name] = int(round(points))
        evidence[name] = {"score": subs[name], "reason": reason[:600], "quotes": [q[:400] for q in quotes]}

    fixes: List[dict] = []
    for i, item in enumerate(raw.get("fixes") if isinstance(raw.get("fixes"), list) else [], 1):
        item = item if isinstance(item, dict) else {}
        fix = {k: str(item.get(k) or "").strip()[:600] for k in ("observation", "change", "fail_check", "leading_indicator", "quote")}
        area = str(item.get("score") or item.get("area") or "").strip().lower()
        missing = [k for k in ("observation", "change", "fail_check", "leading_indicator") if len(fix[k]) < 8]
        if missing:
            problems.append(f"fix {i}: too vague, fill in {', '.join(missing)}")
        if area not in SUB_SCORES:
            problems.append(f"fix {i}: say which score it is for ({', '.join(SUB_SCORES)})")
        if fix["quote"] and not in_draft(fix["quote"], haystack):
            problems.append(f"fix {i}: its quote is not in the draft")
        fixes.append({**{k: v for k, v in fix.items() if v}, "score": area})
    for name, points in subs.items():
        if points < SUB_SCORE_FLOOR and not any(f["score"] == name for f in fixes):
            problems.append(f"{name} is {points}, under {SUB_SCORE_FLOOR}: add a fix for it")
    overall_mean = computed_overall(subs)
    if overall_mean is not None and overall_mean < PUBLISH_THRESHOLD and not fixes:
        problems.append(f"the scores average {overall_mean}, under {PUBLISH_THRESHOLD}: say what to change")

    checked = []
    for c in raw.get("sources_checked") if isinstance(raw.get("sources_checked"), list) else []:
        c = c if isinstance(c, dict) else {"url": c}
        if re.match(r"^https?://\S+$", str(c.get("url") or "")):
            checked.append({"url": str(c["url"])[:500], "supports": bool(c.get("supports", True)), "note": str(c.get("note") or "")[:300]})
    if problems:
        return None, problems
    verdict = check_gate(EvalReport(overall=overall_mean, sub_scores=subs, guidance=fixes))
    return {"overall": overall_mean, "sub_scores": subs, "evidence": evidence, "guidance": fixes[:20],
            "sources_checked": checked[:20], "summary": str(raw.get("summary") or "").strip()[:1200],
            "pass": verdict["publish"], "reasons": verdict["reasons"], "at": now_iso()}, []


def reviews_of(meta: Any) -> List[dict]:
    return [r for r in (meta or {}).get("reviews") or [] if isinstance(r, dict)] if isinstance(meta, dict) else []


def cycle_of(meta: Any) -> int:
    try:
        return int((meta or {}).get("review_cycle") or 0)
    except (TypeError, ValueError, AttributeError):
        return 0


def state(meta: Any, current_hash: str) -> Dict[str, Any]:
    """Where an article stands: none | current | stale, how many rounds were used, and what may happen next."""
    rows = [r for r in reviews_of(meta) if int(r.get("cycle") or 0) == cycle_of(meta)]
    latest = rows[-1] if rows else None
    failed = len({r.get("content_hash") for r in rows if not r.get("pass")})
    out: Dict[str, Any] = {"state": "none", "rounds_used": failed, "rounds_left": max(0, MAX_ROUNDS - failed), "latest": latest}
    if latest is None:
        return {**out, "verdict": None}
    out["state"] = "current" if latest.get("content_hash") == current_hash else "stale"
    if out["state"] == "stale":
        return {**out, "verdict": None}
    return {**out, "verdict": READY if latest.get("pass") else NEEDS_DECISION if failed >= MAX_ROUNDS else REVISE}


def required(meta: Any) -> bool:
    """Articles an assistant works on, and drafts marked so when they were written, need a current review."""
    meta = meta if isinstance(meta, dict) else {}
    return bool(meta.get("review_required") or (isinstance(meta.get("editor"), dict) and meta["editor"].get("active")))


def by_assistant(meta: Any) -> bool:
    """An outside assistant briefed, judged or changed this article, now or earlier."""
    meta = meta if isinstance(meta, dict) else {}
    return bool(meta.get("editor") or meta.get("sent_to_owner"))


def with_editor(meta: Any, now: Optional[datetime] = None) -> bool:
    """An assistant is working on this article, so the scheduler keeps its hands off. An assistant that stopped half way
    does not lock the article for ever: after EDITOR_HOURS without a change the engine may go on by itself."""
    editor = meta.get("editor") if isinstance(meta, dict) else None
    if not isinstance(editor, dict) or not editor.get("active"):
        return False
    try:
        seen = datetime.fromisoformat(str(editor.get("at") or ""))
    except ValueError:
        return False
    seen = seen if seen.tzinfo else seen.replace(tzinfo=timezone.utc)
    return (now or datetime.now(timezone.utc)) - seen < timedelta(hours=EDITOR_HOURS)


def as_feedback(review: Dict[str, Any]) -> List[str]:
    """The fixes as lines for the writer."""
    out = []
    for f in review.get("guidance") or []:
        where = f" (in: '{f['quote'][:160]}')" if f.get("quote") else ""
        out.append(f"{f.get('score')}: {f.get('observation')}{where} -> {f.get('change')} It is still wrong if: {f.get('fail_check')}")
    return out
