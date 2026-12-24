"""One web search before an article is written, so the writer has real pages to cite.

Without this the writer was asked for a Sources list while it had nothing to list, and it made one up. Used only when
the brief brings no sources and no research is on file. Never raises: no search service, a used-up budget or a failed
search all come back as a state the caller saves, and the writer is then told to name no sources at all.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Iterable, List
from urllib.parse import urlsplit

from lib import citations

logger = logging.getLogger("contentfte.web_research")

MAX_RESULTS = 6
MAX_TEXT = 1_200          # characters kept from each page
# Anyone can write there: good for ideas, not a source for a fact.
_NOT_A_SOURCE = ("reddit.com", "quora.com", "facebook.com", "instagram.com", "x.com", "twitter.com", "tiktok.com",
                 "pinterest.com", "youtube.com", "linkedin.com", "medium.com")


def _host(url: str) -> str:
    host = (urlsplit(url or "").hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def usable(results: Iterable[Any], own_hosts: Iterable[str] = ()) -> List[Dict[str, str]]:
    """{title, url, content} of the results that can be cited: a real page on somebody else's site, each once."""
    skip = tuple(_NOT_A_SOURCE) + tuple(h for h in own_hosts if h)
    out: List[Dict[str, str]] = []
    for r in results or []:
        if not isinstance(r, dict):
            continue
        url, text = str(r.get("url") or "").strip(), " ".join(str(r.get("content") or "").split())
        host = _host(url)
        if not url.startswith(("http://", "https://")) or citations.is_home_page(url) or not text:
            continue
        if any(host == h or host.endswith("." + h) for h in skip) or any(o["url"] == url for o in out):
            continue
        out.append({"title": str(r.get("title") or host).strip()[:200], "url": url, "content": text[:MAX_TEXT]})
    return out[:MAX_RESULTS]


async def find(topic: str, own_hosts: Iterable[str] = ()) -> Dict[str, Any]:
    """{"state": "done" | "none" | "off" | "paused" | "failed", "results": [...]}"""
    from lib import services
    if not (topic or "").strip() or not services.get("TAVILY_API_KEY"):
        return {"state": "off", "results": []}
    try:
        from lib.tavily_meter import meter
        from tools.search_tools import tavily_client
        if not meter().get("allowed"):
            return {"state": "paused", "results": []}
        answer = await tavily_client.search(topic.strip()[:380], max_results=MAX_RESULTS + 4, topic="general",
                                            search_depth="basic")
        results = usable((answer or {}).get("results"), own_hosts)
        return {"state": "done" if results else "none", "results": results}
    except Exception as exc:  # noqa: BLE001 - research helps the article, it never stops it
        logger.warning("web research failed: %s", type(exc).__name__)
        return {"state": "failed", "results": []}
