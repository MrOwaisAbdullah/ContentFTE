"""Which standard blocks ONE post gets.

Every post used to get the same set: a TL;DR box, question headings, FAQs, "## Bottom Line", "## Sources". Each block is
useful somewhere; all of them everywhere is what makes a blog look stamped out. Here the blocks are a choice per article:
the brief decides when it says so, otherwise the search intent does, avoiding the shape the site's recent posts share.

    {"answer": "tldr" | "lead", "closing": "bottom_line" | "next_step" | "none", "headings": "questions" | "statements" | "mixed"}

What never varies: the main question is answered in the first lines, and sources are listed when there are sources.
Pure functions, no I/O. An article written before this has no saved structure and keeps the old rules (LEGACY).
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Dict, Iterable, List, Optional

from lib.brief_templates import template_for

CHOICES = {"answer": ("tldr", "lead"), "closing": ("bottom_line", "next_step", "none"),
           "headings": ("questions", "statements", "mixed")}
LEGACY = {"answer": "tldr", "closing": "bottom_line", "headings": "questions"}

# First entry = the best fit for that intent; the rest are acceptable when the site has used the first too often.
_PREFER: Dict[str, Dict[str, tuple]] = {
    "informational": {"answer": ("tldr", "lead"), "closing": ("bottom_line", "next_step", "none"),
                      "headings": ("mixed", "questions", "statements")},
    "commercial": {"answer": ("tldr", "lead"), "closing": ("bottom_line", "next_step"), "headings": ("statements", "mixed")},
    "transactional": {"answer": ("lead", "tldr"), "closing": ("next_step", "none"), "headings": ("statements", "mixed")},
    "local": {"answer": ("lead", "tldr"), "closing": ("next_step", "none"), "headings": ("statements", "mixed")},
    "navigational": {"answer": ("lead",), "closing": ("none", "next_step"), "headings": ("statements",)},
    "announcement": {"answer": ("lead",), "closing": ("none", "next_step"), "headings": ("statements",)},
    "press-release": {"answer": ("lead",), "closing": ("none",), "headings": ("statements",)},
}
CROWDED = 0.4               # a choice used by this share of recent posts gives way to the next acceptable one
MIN_RECENT = 4

_TLDR = re.compile(r"TL\s*;?\s*DR", re.I)
_BOTTOM = re.compile(r"^##[ \t]+.*\b(?:bottom line|verdict)\b", re.I | re.M)
_H2 = re.compile(r"^##[ \t]+(.+?)[ \t#]*$", re.M)


def clean(raw: Any) -> Dict[str, str]:
    """Only known keys with known values; anything else is dropped."""
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for key, allowed in CHOICES.items():
        value = str(raw.get(key) or "").strip().lower().replace(" ", "_").replace("-", "_")
        if value in allowed:
            out[key] = value
    return out


def used_by(content_md: str) -> Dict[str, str]:
    md = content_md or ""
    heads = [h for h in _H2.findall(md) if not re.search(r"sources|faq|bottom line|references", h, re.I)]
    asked = sum(h.strip().endswith("?") for h in heads) / len(heads) if heads else 0
    return {"answer": "tldr" if _TLDR.search(md[:800]) else "lead", "closing": "bottom_line" if _BOTTOM.search(md) else "none",
            "headings": "questions" if asked >= 0.6 else "statements" if asked <= 0.2 else "mixed"}


def choose(intent: str = "", explicit: Any = None, recent: Iterable[str] = ()) -> Dict[str, str]:
    """`recent`: the site's newest posts as markdown, newest first."""
    prefer = _PREFER.get(template_for(intent)["intent"], _PREFER["informational"])
    seen: List[Dict[str, str]] = [used_by(md) for md in list(recent or [])[:10] if (md or "").strip()]
    out = {}
    for key, options in prefer.items():
        counts = Counter(s[key] for s in seen)
        fresh = [o for o in options if len(seen) < MIN_RECENT or counts[o] / len(seen) < CROWDED]
        out[key] = fresh[0] if fresh else min(options, key=lambda o: (counts[o], options.index(o)))
    return {**out, **clean(explicit)}


def of(source: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """The structure saved on a brief or an article's generation record; the old fixed one when there is none."""
    saved = clean((source or {}).get("structure")) if isinstance(source, dict) else {}
    return {**LEGACY, **saved}


def prompt_lines(structure: Dict[str, str], *, sources: bool, faqs: int) -> List[str]:
    """The exact blocks for this post. They outrank any general advice about blocks in the writer's instructions."""
    s = {**LEGACY, **clean(structure)}
    listed = "`## Sources` as the LAST section" if sources else "NO `## Sources` section"
    where = "immediately BEFORE `## Sources`" if sources else "at the very end"
    lines = ["- Structure for THIS post (it overrides any general rule about blocks):"]
    lines.append("  - Opening: a `> **TL;DR** - ` block quote of 40-60 words that answers the main question (TL;DR near the "
                 "top, first ~800 chars)." if s["answer"] == "tldr" else
                 "  - Opening: NO TL;DR block. The first paragraph itself answers the main question in 2-3 plain sentences, "
                 "then the post goes on.")
    lines.append({"questions": "  - Headings: question-form H2s, the way searchers ask, each answered in its first sentences.",
                  "statements": "  - Headings: H2s that state the point or name the thing. No question-form H2s.",
                  "mixed": "  - Headings: write each H2 as a question only where a searcher would really ask it; the others "
                           "state the point."}[s["headings"]])
    lines.append({"bottom_line": f"  - Closing: a `## Bottom Line` section (60-100 words) placed {where}: a decisive verdict that "
                                 "includes 1-2 of the internal links below, for the reader who stops there.",
                  "next_step": f"  - Closing: NO 'Bottom Line' or 'Conclusion' section. End {where} with a short section whose heading "
                               "names the reader's next step, with one internal link if one fits.",
                  "none": "  - Closing: no closing section and no summary. The last section ends when its point is made."}[s["closing"]])
    lines.append(f"  - {listed}, " + (f"{faqs}+ FAQs" if faqs else
                                      "FAQs only if real searchers ask those questions (otherwise none - do not pad)") + ".")
    lines.append("  - No 'Introduction', 'Overview' or 'Conclusion' heading: name what the section says.")
    return lines


def checks(content_md: str, structure: Dict[str, str]) -> Dict[str, dict]:
    """The part of the structure code can prove."""
    s = {**LEGACY, **clean(structure)}
    has = bool(_TLDR.search((content_md or "")[:800]))
    return {"tldr": {"pass": has} if s["answer"] == "tldr" else {"pass": True, "asked": False}}
