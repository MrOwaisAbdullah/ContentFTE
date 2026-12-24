"""Links to the site's own pages, checked against the pages that exist.

A writer asked for internal links bends addresses it was given ("/services/" became "/blog/services/") or guesses new
ones. After writing, each link to the site is kept when it is one of the supplied pages, corrected when only the folder
is wrong, and turned back into plain text when the site itself says the page is not there.
"""
from __future__ import annotations

import os
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlsplit

_LINK_RE = re.compile(r"(?<!!)\[([^\]]*)\]\((https?://[^)\s]+|/[^)\s]*)([^)]*)\)")
_GONE = (404, 410)


def enabled() -> bool:
    """OWN_LINK_CHECK=off: no requests are made and every address counts as existing."""
    return os.environ.get("OWN_LINK_CHECK", "1").strip().lower() not in ("0", "off", "false", "no")


def host(url: str) -> str:
    h = (urlsplit(url or "").hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def _key(url: str) -> str:
    parts = urlsplit(url)
    return f"{host(url)}{parts.path.rstrip('/').lower()}"


def _last(url: str) -> str:
    return urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1].lower()


def _status(url: str) -> Tuple[bool, Optional[int]]:
    from lib.link_validator import _head_ok
    return _head_ok(url, timeout=6.0)


def statuses(urls: Iterable[str]) -> Dict[str, Tuple[bool, Optional[int]]]:
    """{url: (opens, http status)}, asked at the same time so a slow site costs one wait and not ten."""
    todo = list(dict.fromkeys(u for u in urls if u))
    if not todo:
        return {}
    if not enabled():
        return {u: (True, None) for u in todo}
    with ThreadPoolExecutor(max_workers=min(8, len(todo))) as pool:
        return dict(zip(todo, pool.map(_status, todo)))


def missing(urls: Iterable[str]) -> List[str]:
    """Only the pages their site reports as not found. A timeout or a refusal says nothing about the page."""
    return [u for u, (_, status) in statuses(urls).items() if status in _GONE]


def public_url(wp_url: str, base: str, slug: str = "", check: bool = True) -> str:
    """Where visitors read a post that WordPress reports at `wp_url`.

    The same address, unless the site is read somewhere else than where WordPress runs (WordPress only holds the
    content). Then the post's path is looked up on the public address; the first one that opens wins. `check=False`
    asks nobody and returns the most likely one."""
    wp_url, base = str(wp_url or "").strip(), str(base or "").strip().rstrip("/")
    if not wp_url or not base or host(base) == host(wp_url):
        return wp_url
    path = urlsplit(wp_url).path
    if path in ("", "/"):                       # a draft, or a WordPress with plain addresses: /?p=123
        if not slug:
            return wp_url
        path = f"/{slug}/"
    options = [f"{base}{path}", f"{base}/blog/{path.rstrip('/').rsplit('/', 1)[-1]}"]
    if check:
        opens = statuses(options)
        return next((u for u in options if opens.get(u, (False, None))[0]), options[0])
    return options[0]


def repair(markdown: str, pages: Iterable[str], own_hosts: Iterable[str], base_url: str = "",
           known_missing: Iterable[str] = (), find_missing: Callable[[Iterable[str]], List[str]] = missing,
           ) -> Tuple[str, List[str]]:
    """(article, addresses that were unlinked). `pages` are the site's pages the writer was given."""
    given = {_key(p): p for p in pages if p}
    by_name = {_last(p): p for p in given.values() if _last(p)}
    hosts = {h for h in own_hosts if h}
    base = (base_url or "").rstrip("/")
    gone_keys = {_key(u) for u in known_missing}

    def full(url: str) -> str:
        return base + url if url.startswith("/") and base else url

    unknown = []
    for _, url, _rest in _LINK_RE.findall(markdown or ""):
        u = full(url)
        if host(u) in hosts and _key(u) not in given and _last(u) not in by_name and _key(u) not in gone_keys:
            unknown.append(u)
    gone_keys |= {_key(u) for u in find_missing(unknown)} if unknown else set()
    removed: List[str] = []

    def fix(m: "re.Match[str]") -> str:
        text, url, rest = m.group(1), full(m.group(2)), m.group(3)
        if host(url) not in hosts:
            return m.group(0)
        page = given.get(_key(url)) or (by_name.get(_last(url)) if _last(url) else None)
        if page:
            return f"[{text}]({page}{rest})"
        if _key(url) in gone_keys:
            removed.append(url)
            return text
        return f"[{text}]({url}{rest})"

    return _LINK_RE.sub(fix, markdown or ""), list(dict.fromkeys(removed))
