"""Listicle / comparison disclosure check (seo-pack alignment C5).

A "best X for Y" listicle or an X-vs-Y comparison that ranks the client, a product the
publisher owns, or uses affiliate/sponsorship links must say so on the page. This module
detects those page types and whether the draft carries a clear disclosure. Pure function,
no I/O, no LLM.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional

from lib import tactics

_PAGE_KIND_MARKERS = (
    "listicle", "comparison", "roundup", "round-up", "versus", "vs", "best-of",
    "best_of", "best of", "top-list", "top_list", "top list",
)
_DISCLOSURE_RE = re.compile(
    r"(?:"
    r"disclos(?:ure|ed|es|ing)"
    r"|affiliate"
    r"|sponsored"
    r"|compensat"
    r"|paid\s+(?:partnership|promotion|link|placement|endorsement)"
    r"|client\s+relationship"
    r"|we\s+(?:own|operate|represent|run|built|make|sell)\b"
    r"|our\s+(?:own\s+)?(?:product|company|tool|platform|service|client|business)"
    r"|conflict\s+of\s+interest"
    r"|commission"
    r"|referral\s+fee"
    r"|financial\s+interest"
    r"|advertorial"
    r"|partner\s+link"
    r"|(?:built|made|operated|owned)\s+by\s+us"
    r")",
    re.IGNORECASE,
)


def _sources(meta: Any) -> List[dict]:
    if not isinstance(meta, dict):
        return []
    out: List[dict] = [meta]
    brief = meta.get("brief")
    if isinstance(brief, dict):
        out.append(brief)
    return out


def _explicit_kind(meta: Any) -> Optional[str]:
    for src in _sources(meta):
        for key in ("page_type", "template", "content_type", "format"):
            val = str(src.get(key) or "").strip().lower()
            if not val:
                continue
            if any(marker == val or marker in val for marker in _PAGE_KIND_MARKERS):
                return "comparison" if ("comparison" in val or "versus" in val or val == "vs"
                                        or " vs " in val) else "listicle"
    return None


def page_kind(meta: Any = None, *, title: str = "", keyword: str = "") -> Optional[str]:
    """Return "comparison" or "listicle" when this page is one, else None."""
    explicit = _explicit_kind(meta)
    if explicit:
        return explicit
    for text in (keyword, title):
        if not str(text or "").strip():
            continue
        kind = tactics.classify_keyword(str(text))
        if kind in ("comparison", "listicle"):
            return kind
    return None


def required(meta: Any = None, *, title: str = "", keyword: str = "") -> bool:
    """True when the draft is a listicle/comparison and must carry a disclosure."""
    return page_kind(meta, title=title, keyword=keyword) is not None


def has_disclosure(content_md: str) -> bool:
    """True when the text contains an explicit relationship/affiliate/sponsorship disclosure."""
    return bool(_DISCLOSURE_RE.search(content_md or ""))


def missing_disclosure(content_md: str, *, meta: Any = None, title: str = "",
                       keyword: str = "") -> bool:
    return required(meta, title=title, keyword=keyword) and not has_disclosure(content_md)
