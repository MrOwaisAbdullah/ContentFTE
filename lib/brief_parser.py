"""Read a pasted brief ("Topic: ... / Main keyword: ... / Rules: ...") into the fields the pipeline uses.

People write briefs as labelled paragraphs, so labels are matched loosely and everything is optional. Nothing is lost:
the whole text is kept as `operator_brief` and reaches the writer word for word; the parsed fields only drive what the
engine itself must know (keyword, title, slug, links, number of FAQs, facts). Pure functions: no I/O, no LLM.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

MAX_BRIEF_CHARS = 12_000
MAX_KEYWORD_CHARS = 200

_LABELS = {
    "title": ("topic", "title", "headline", "working title", "article title", "blog title"),
    "keyword": ("main keyword", "keyword", "primary keyword", "focus keyword", "target keyword", "focus keyphrase"),
    # "Secondary keywords" are a hard target (the draft is refused without them); "Related" is only guidance.
    "secondary_keywords": ("secondary keywords", "secondary keyword"),
    "related": ("related", "related keywords", "related terms", "related topics", "lsi keywords"),
    "reader": ("reader", "audience", "target audience", "target reader", "who is it for"),
    "goal": ("goal", "objective", "purpose", "call to action", "cta"),
    "slug": ("slug", "url slug", "url"),
    "cover": ("cover", "outline", "points to cover", "sections", "what to cover"),
    "include": ("include", "must include", "requirements", "format"),
    "internal_links": ("internal links", "internal link", "links", "link to"),
    "rules": ("rules", "guidelines", "constraints", "tone", "style"),
    "tags": ("tags",),
    "evidence": ("evidence", "real details", "our experience", "first-hand details", "first hand details", "real numbers",
                 "facts from us", "our data"),
}
_BY_LABEL = {label: field for field, labels in _LABELS.items() for label in labels}
_LABEL_RE = re.compile(r"^\s*(?:[-*#>]+\s*)?(?:\*\*|__)?([A-Za-z][A-Za-z \-/]{1,40}?)(?:\*\*|__)?\s*:\s*(?:\*\*|__)?\s*(.*)$")
_FAQ_RE = re.compile(r"\b(\d{1,2})\s*(?:to\s*\d{1,2}\s*)?(?:FAQs?|frequently asked questions|questions and answers)\b", re.I)
_LINK_RE = re.compile(r"https?://[^\s,;)>\]]+|(?<![\w/:.<])/[a-z0-9][a-z0-9\-_/.]*", re.I)


def _slug(text: str) -> str:
    from slugify import slugify
    text = text.strip()
    if "/" in text:
        text = text.split("?")[0].rstrip("/").rsplit("/", 1)[-1]
    return slugify(text)[:80]


def _items(text: str) -> List[str]:
    return [p.strip(" .\t-*") for p in re.split(r"[,;\n]", text) if p.strip(" .\t-*")]


def sections(text: str) -> Dict[str, str]:
    """{field: text} for every label found; a label's text runs until the next KNOWN label."""
    found: Dict[str, List[str]] = {}
    current = ""
    for line in (text or "").replace("\r\n", "\n").split("\n"):
        m = _LABEL_RE.match(line)
        field = _BY_LABEL.get(re.sub(r"\s+", " ", m.group(1)).strip().lower()) if m else None
        if field and field not in found:
            current = field
            found[field] = [m.group(2)]
        elif current:
            found[current].append(line)
    return {k: "\n".join(v).strip() for k, v in found.items() if "\n".join(v).strip()}


def parse(text: str) -> Dict[str, Any]:
    """Brief fields plus `operator_brief` (the text as pasted) and `found` (what was recognised, for the console)."""
    text = (text or "").strip()[:MAX_BRIEF_CHARS]
    if not text:
        return {}
    got = sections(text)
    one = lambda key: re.sub(r"\s+", " ", got.get(key, "").split("\n\n")[0]).strip(" \"'“”*")   # noqa: E731
    out: Dict[str, Any] = {"operator_brief": text}
    for key, limit in (("title", 300), ("keyword", MAX_KEYWORD_CHARS)):
        if one(key):
            out[key] = one(key)[:limit]
    for key in ("secondary_keywords", "related", "tags"):
        items = _items(got.get(key, "").split("\n\n")[0])
        if items:
            out[key] = ", ".join(items) if key == "secondary_keywords" else items[:15 if key == "related" else 5]
    for key in ("reader", "goal"):
        if one(key):
            out[key] = one(key)[:500]
    if one("slug") and _slug(one("slug")):
        out["slug"] = _slug(one("slug"))
    links = list(dict.fromkeys(m.group(0).rstrip(".") for m in _LINK_RE.finditer(got.get("internal_links", ""))))
    if links:
        out["internal_links"] = links[:10]
    faq = _FAQ_RE.search(text)
    if faq and int(faq.group(1)) > 0:
        out["faq_count"] = min(10, int(faq.group(1)))
    if got.get("evidence"):
        out["owner_evidence"] = got["evidence"][:4000]
    out["found"] = sorted(got)
    return out
