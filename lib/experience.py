"""SEO-10: first-hand experience must be real, or not claimed.

A draft earns "experience" only from the owner: a matching `voice` brain note for the site, or an
owner-supplied evidence block on the brief (`owner_evidence` / `evidence`: command output, a version, a
number). The engine never writes these itself.

* No evidence at all          -> the article is FLAGGED "no original data" (advisory; it can still publish,
                                 but the approver sees it and the meta records it).
* No evidence, yet the draft claims first-hand experience ("In my pipelines...", "I tested...",
                                 "our clients...") -> the claim is unsupported. EXPERIENCE_GATE=block
                                 (default) refuses approval; warn only reports; off skips the check.
Pure: the caller passes the voice notes and the brief.
"""
from __future__ import annotations

import os
import re
from typing import Any, Dict, Iterable, List, Optional

_CLAIMS = re.compile(
    r"\b(?:"
    r"in my (?:experience|own|work|projects?|pipelines?|tests?|testing|setup|team|company|agency|clients?)"
    r"|i (?:built|tested|ran|migrated|deployed|shipped|measured|benchmarked|used|switched|moved|have used|"
    r"'ve used|'ve built|'ve tested|personally)"
    r"|we (?:built|tested|ran|migrated|deployed|shipped|measured|benchmarked|switched|moved)"
    r"|(?:my|our) (?:clients?|benchmarks?|production|own (?:tests?|projects?)|customers?)"
    # "our team provides / can help" is an offer, not something that happened.
    r"|(?:my|our) team(?! (?:provides?|offers?|can|will|helps?|is (?:here|ready|available))\b)"
    r"|when i (?:tried|tested|built|ran|deployed)"
    r")\b",
    re.I,
)
_EVIDENCE_KEYS = ("owner_evidence", "evidence", "first_hand", "original_data")


def mode() -> str:
    val = (os.environ.get("EXPERIENCE_GATE") or "block").strip().lower()
    return val if val in ("block", "warn", "off") else "block"


def _strip_code_and_quotes(md: str) -> str:
    md = re.sub(r"^(```|~~~).*?^\1\s*$", " ", md or "", flags=re.M | re.S)   # fenced code
    md = re.sub(r"`[^`\n]*`", " ", md)                                     # inline code
    md = re.sub(r"^\s*>.*$", " ", md, flags=re.M)                          # block quotes (someone else's words)
    md = re.sub(r"“[^”]*”|\"[^\"\n]{0,300}\"", " ", md)    # quoted speech
    return md


def first_person_claims(content_md: str, limit: int = 5) -> List[str]:
    text = _strip_code_and_quotes(content_md)
    out: List[str] = []
    for m in _CLAIMS.finditer(text):
        start = max(0, text.rfind("\n", 0, m.start()) + 1, m.start() - 60)
        snippet = " ".join(text[start: m.end() + 60].split())
        if snippet not in out:
            out.append(snippet)
        if len(out) >= limit:
            break
    return out


def owner_evidence(brief: Optional[Dict[str, Any]]) -> List[str]:
    if not isinstance(brief, dict):
        return []
    found = []
    for key in _EVIDENCE_KEYS:
        val = brief.get(key)
        if isinstance(val, str) and len(val.strip()) >= 20:
            found.append(key)
        elif isinstance(val, (list, dict)) and val:
            found.append(key)
    return found


def owner_evidence_text(brief: Optional[Dict[str, Any]]) -> List[str]:
    """The actual operator-supplied evidence strings on a brief (not just their key names).

    Only real provided values are returned (min 20 chars each) so the writer prompt can quote
    them; it never invents evidence. Accepts strings, lists, or dict values under the evidence keys."""
    if not isinstance(brief, dict):
        return []
    out: List[str] = []

    def _walk(val: Any) -> None:
        if isinstance(val, str):
            text = val.strip()
            if len(text) >= 20 and text not in out:
                out.append(text)
        elif isinstance(val, (list, tuple)):
            for item in val:
                _walk(item)
        elif isinstance(val, dict):
            for item in val.values():
                _walk(item)

    for key in _EVIDENCE_KEYS:
        if brief.get(key) is not None:
            _walk(brief.get(key))
    return out


def assess(content_md: str, voice_notes: Iterable[Dict[str, Any]] = (), brief: Optional[Dict[str, Any]] = None
           ) -> Dict[str, Any]:
    notes = [n for n in voice_notes or [] if isinstance(n, dict) and n.get("kind") == "voice"]
    evidence = owner_evidence(brief)
    has_evidence = bool(notes or evidence)
    claims = [] if has_evidence else first_person_claims(content_md)
    return {
        "original_data": has_evidence,
        "voice_notes": [str(n.get("title") or "") for n in notes][:5],
        "owner_evidence": evidence,
        "unsupported_claims": claims,
    }
