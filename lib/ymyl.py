"""YMYL (health, money, legal, safety) detection and review gate (seo-pack eval-gates, YMYL section).

Pure functions, no I/O, no LLM. A topic is YMYL when the keyword or title carries a strong term, or the body
carries several distinct ones. A YMYL draft needs a named human review on the article before approval, and a
plain "not advice" disclaimer in the text. Missing review blocks approval (an audited `force` overrides);
a missing disclaimer is a warning.

    YMYL_MODE = block (default) | warn | off
"""
from __future__ import annotations

import os
import re
from typing import Any, Dict, List

CATEGORIES: Dict[str, tuple] = {
    "health": ("symptom", "diagnos", "treatment", "dosage", "medication", "prescription", "side effect",
               "disease", "cancer", "diabetes", "pregnan", "mental health", "depression", "anxiety disorder",
               "vaccine", "supplement", "therapy for", "surgery", "blood pressure", "cholesterol"),
    "finance": ("invest", "retirement", "mortgage", "loan", "credit score", "tax return", "stock market",
                "crypto", "bitcoin", "insurance", "debt", "401k", "ira ", "forex", "trading strategy",
                "financial advice", "savings account"),
    "legal": ("lawsuit", "attorney", "lawyer", "legal advice", "contract law", "custody", "divorce", "visa",
              "immigration", "trademark", "copyright law", "gdpr compliance", "liability", "sue "),
    "safety": ("emergency", "first aid", "poison", "overdose", "fire safety", "child safety", "recall"),
}
_BODY_MIN_DISTINCT = 3
_REVIEW_KEYS = ("reviewed_by", "medically_reviewed_by", "legally_reviewed_by", "expert_reviewer",
                "reviewer", "fact_checked_by")
_DISCLAIMER_RE = re.compile(
    r"(?:not\s+(?:a\s+substitute\s+for\s+)?(?:medical|legal|financial|professional|investment|tax)\s+advice"
    r"|(?:for\s+)?(?:informational|educational)\s+purposes\s+only"
    r"|consult\s+(?:a|an|your)\s+(?:qualified\s+)?(?:doctor|physician|lawyer|attorney|financial|professional|"
    r"advisor|adviser|accountant|specialist)"
    r"|this\s+is\s+not\s+(?:medical|legal|financial)\s+advice)", re.IGNORECASE)


def mode() -> str:
    raw = (os.environ.get("YMYL_MODE") or "block").strip().lower()
    return raw if raw in ("block", "warn", "off") else "block"


def _hits(text: str) -> Dict[str, List[str]]:
    low = f" {str(text or '').lower()} "
    out: Dict[str, List[str]] = {}
    for cat, terms in CATEGORIES.items():
        found = sorted({t.strip() for t in terms if t in low})
        if found:
            out[cat] = found
    return out


def detect(*, keyword: str = "", title: str = "", content_md: str = "") -> Dict[str, Any]:
    """{"is_ymyl", "categories", "matched"}. The keyword/title decide on one strong term; the body needs
    several distinct terms from one category (one stray word in a long post is not a YMYL topic)."""
    head = _hits(f"{keyword} {title}")
    body = {c: t for c, t in _hits(content_md).items() if len(t) >= _BODY_MIN_DISTINCT}
    cats = sorted(set(head) | set(body))
    matched = sorted({t for c in cats for t in (head.get(c, []) + body.get(c, []))})
    return {"is_ymyl": bool(cats), "categories": cats, "matched": matched[:10]}


def review_present(meta: Any) -> bool:
    """True when a named reviewer is recorded on the article (meta.reviewed_by, meta.review.reviewer, or on its brief)."""
    if not isinstance(meta, dict):
        return False
    review = meta.get("review") if isinstance(meta.get("review"), dict) else {}
    brief = meta.get("brief") if isinstance(meta.get("brief"), dict) else {}
    for pool in (meta, brief, review):
        for key in _REVIEW_KEYS:
            val = pool.get(key)
            if isinstance(val, dict):
                val = val.get("name")
            if isinstance(val, str) and len(val.strip()) >= 3:
                return True
    name = review.get("name")
    if isinstance(name, str) and len(name.strip()) >= 3:
        return True
    return False


def has_disclaimer(content_md: str) -> bool:
    return bool(_DISCLAIMER_RE.search(content_md or ""))


def assess(*, meta: Any = None, keyword: str = "", title: str = "", content_md: str = "") -> Dict[str, Any]:
    """Gate result: {"enabled", "is_ymyl", "categories", "reviewed", "disclaimer", "blocking", "warnings"}."""
    m = mode()
    det = detect(keyword=keyword, title=title, content_md=content_md)
    res: Dict[str, Any] = {"enabled": m != "off", "mode": m, **det, "reviewed": None, "disclaimer": None,
                           "blocking": [], "warnings": []}
    if m == "off" or not det["is_ymyl"]:
        return res
    res["reviewed"] = review_present(meta)
    res["disclaimer"] = has_disclaimer(content_md)
    cats = "/".join(det["categories"])
    if not res["reviewed"]:
        msg = (f"ymyl: this is a {cats} topic; record a named expert or qualified reviewer on the article "
               "(meta.reviewed_by) before approving")
        (res["blocking"] if m == "block" else res["warnings"]).append(msg)
    if not res["disclaimer"]:
        res["warnings"].append(f"ymyl: add a plain 'not {det['categories'][0]} advice, consult a qualified "
                               "professional' disclaimer")
    return res
