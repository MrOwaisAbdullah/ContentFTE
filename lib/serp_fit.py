"""What Google already shows for a topic, and whether a blog post can compete there.

Two questions a keyword's wording cannot answer:
  * page type: when most of page one is shops, tools or home pages, a post will not rank however good it is;
  * same topic or not: two keywords for which Google shows mostly the same pages need ONE post, even when they share no
    words. Two that share a few pages belong together and should link to each other.

Works on saved results (an assistant's browser, or a data provider). Pure functions, no I/O.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlsplit

from lib.serp_drift import normalize_url

TOP = 10
MIN_RESULTS = 5
ARTICLE_TYPES = ("guide", "list", "comparison", "news")
NOT_ARTICLES = ("product", "category", "tool", "home page", "video")
MISMATCH_SHARE, FIT_SHARE = 0.6, 0.4
SAME_PAGE, SAME_GROUP, RELATED = 7, 4, 2        # shared pages in two top tens

_VIDEO = ("youtube.com", "youtu.be", "vimeo.com", "tiktok.com", "dailymotion.com")
_FORUM = ("reddit.com", "quora.com", "stackoverflow.com", "stackexchange.com", "facebook.com")
_PATHS = (
    ("forum", r"/(?:forums?|community|threads?|discussions?|questions)/"),
    ("product", r"/(?:products?|p|dp|item|itm)/"),
    ("category", r"/(?:collections?|categor(?:y|ies)|shop|store|c)(?:/|$)"),
    ("news", r"/(?:news|press)/"),
    ("docs", r"/(?:docs?|documentation|reference|api|help|support)/"),
)
_TITLES = (
    ("comparison", r"\bvs\.?\b|\bversus\b|\balternatives?\b|\bcompar(?:ed|ison)\b"),
    ("list", r"^\W*(?:the\s+)?(?:\d+\+?\s+(?:\w+\s+){0,3}|best\b|top\s+\d+)|\b\d+\s+best\b"),
    ("tool", r"\b(?:calculator|generator|checker|converter|free tool|template download)\b"),
    ("guide", r"\bhow (?:to|do|does|much|long)\b|\bwhat (?:is|are)\b|\bwhy\b|\bguide\b|\btutorial\b|\bexplained\b|\btips\b|\?$"),
)


def page_type(url: str, title: str = "") -> str:
    parts = urlsplit(str(url or "").strip().lower())
    host = parts.netloc[4:] if parts.netloc.startswith("www.") else parts.netloc
    path, text = parts.path or "/", str(title or "").strip().lower()

    def on(hosts: Tuple[str, ...]) -> bool:
        return any(host == h or host.endswith("." + h) for h in hosts)
    if on(_VIDEO):
        return "video"
    if on(_FORUM):
        return "forum"
    for kind, pattern in _PATHS[:3]:
        if re.search(pattern, path):
            return kind
    for kind, pattern in _TITLES:
        if re.search(pattern, text):
            return kind
    if path.strip("/") == "":
        return "home page"
    if host.startswith("docs."):
        return "docs"
    for kind, pattern in _PATHS[3:]:
        if re.search(pattern, path):
            return kind
    return "guide" if re.search(r"/(?:blog|articles?|guides?|learn|resources|insights|posts?)/", path) else "page"


def clean_results(raw: Any) -> List[Dict[str, str]]:
    """[{url, title}] in order, each page once; at most the top ten."""
    out: List[Dict[str, str]] = []
    seen: set = set()
    for item in raw if isinstance(raw, list) else []:
        item = item if isinstance(item, dict) else {"url": item}
        url = str(item.get("url") or item.get("link") or "").strip()[:500]
        key = normalize_url(url)
        if not re.match(r"^https?://\S+$", url) or not key or key in seen:
            continue
        seen.add(key)
        out.append({"url": url, "title": str(item.get("title") or "").strip()[:200]})
    return out[:TOP]


def fit(results: Iterable[dict]) -> Dict[str, Any]:
    """{verdict: fits | mixed | mismatch | unknown, types, top, reason, open_door}"""
    types = [page_type(r.get("url", ""), r.get("title", "")) for r in results or [] if isinstance(r, dict)][:TOP]
    counts = Counter(types)
    out: Dict[str, Any] = {"verdict": "unknown", "types": dict(counts), "count": len(types), "open_door": counts["forum"] > 0}
    if len(types) < MIN_RESULTS:
        return {**out, "reason": "Google's first page was not saved, so the page type is unknown"}
    n = len(types)
    other = {k: v for k, v in counts.items() if k in NOT_ARTICLES}
    articles = sum(counts[t] for t in ARTICLE_TYPES)
    out["top"] = counts.most_common(1)[0][0]
    if sum(other.values()) / n >= MISMATCH_SHARE:
        named = ", ".join(f"{v} {k}{'s' if v > 1 and k != 'category' else ''}".replace("category", "category pages" if v > 1 else "category page")
                          for k, v in sorted(other.items(), key=lambda kv: -kv[1]))
        return {**out, "verdict": "mismatch", "reason": f"Google shows {named} in the top {n}; a blog post is the wrong kind of page here"}
    if articles / n >= FIT_SHARE:
        door = "; a forum thread ranks, so the question is not answered well yet" if out["open_door"] else ""
        return {**out, "verdict": "fits", "reason": f"{articles} of the top {n} are articles{door}"}
    return {**out, "verdict": "mixed", "reason": f"the top {n} mixes page types ({', '.join(f'{v} {k}' for k, v in counts.most_common(4))})"}


def shared_pages(a: Iterable[dict], b: Iterable[dict]) -> int:
    def keys(rows: Iterable[dict]) -> set:
        return {normalize_url(str(r.get("url") or "")) for r in list(rows or [])[:TOP] if isinstance(r, dict)} - {""}
    return len(keys(a) & keys(b))


def relation(shared: int) -> str:
    return "same page" if shared >= SAME_PAGE else "same group" if shared >= SAME_GROUP else "related" if shared >= RELATED else "separate"


def closest(results: Iterable[dict], others: Iterable[Tuple[str, Iterable[dict]]]) -> Optional[Dict[str, Any]]:
    """`others` = (keyword, its results). The one sharing the most pages, or None when nothing is related."""
    mine = list(results or [])
    best = max(((shared_pages(mine, rows), kw) for kw, rows in others), default=(0, ""), key=lambda t: t[0])
    return {"keyword": best[1], "shared": best[0], "relation": relation(best[0])} if best[0] >= RELATED else None
