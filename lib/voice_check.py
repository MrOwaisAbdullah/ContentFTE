"""Voice distinctiveness check (seo-pack brand-voice, blind-distinguishability).

The real test is a person (or a judge model) picking the client's draft out of unbranded ones. That needs a reader.
What can run on every draft without one is the reverse of the test: how much of the text is the generic "AI voice"
anyone could have written, and does it carry the site's own signature phrases and avoid its banned ones.
Score 0-100; below `MIN_SCORE` the gate adds a warning. It never blocks and it does not replace the human test.
Pure function, no I/O.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Optional

MIN_SCORE = 60
GENERIC_TELLS = (
    "in today's fast-paced", "in the ever-evolving", "ever-evolving landscape", "it's important to note",
    "it is important to note", "in conclusion", "delve into", "dive into", "unlock the power", "game-changer",
    "game changer", "navigate the complexities", "at the end of the day", "a testament to", "rich tapestry",
    "plays a crucial role", "in the realm of", "look no further", "whether you're a", "elevate your",
    "seamless", "robust solution", "cutting-edge", "take it to the next level", "stands as a",
)


def _count(low: str, phrases) -> list:
    return [p for p in phrases if p and p.lower() in low]


def assess(content_md: str, profile: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    text = content_md or ""
    low = text.lower()
    words = max(1, len(re.findall(r"\w+", text)))
    prof = profile if isinstance(profile, dict) else {}
    tells = _count(low, GENERIC_TELLS)
    banned = _count(low, [str(p) for p in prof.get("banned_phrases") or []])
    sig = [str(p) for p in prof.get("signature_phrases") or [] if str(p).strip()]
    sig_hit = _count(low, sig)
    per_1k = len(tells) * 1000.0 / words
    score = 100.0 - min(45.0, per_1k * 15.0) - min(30.0, len(banned) * 10.0)
    if sig:
        score -= 20.0 * (1 - len(sig_hit) / len(sig)) if len(sig_hit) == 0 else 0.0
    score = int(max(0.0, min(100.0, round(score))))
    findings = []
    if tells:
        findings.append("generic phrasing a reader recognises as filler: " + ", ".join(f"'{t}'" for t in tells[:4]))
    if banned:
        findings.append("uses the site's banned phrase(s): " + ", ".join(f"'{t}'" for t in banned[:4]))
    if sig and not sig_hit:
        findings.append("none of the site's signature phrases appear")
    return {"score": score, "pass": score >= MIN_SCORE, "generic_tells": tells[:8], "banned_hits": banned,
            "signature_hits": sig_hit, "profile_used": bool(prof), "findings": findings}
