"""The list under `## Sources`: is each entry something a reader can open and check?

A writer with no research still knows it is expected to name sources, so it lists well-known organisations with a link
to their home page ("[E-commerce in Pakistan](https://www.worldbank.org) (World Bank, 2023)"). That looks sourced and
proves nothing. A home page is never a source for a statement, so such entries are found here, taken out when the
engine wrote the article, and block approval when a person's text has them. Pure functions, no network.
"""
from __future__ import annotations

import re
from typing import List, Tuple
from urllib.parse import urlsplit

_HEADING_RE = re.compile(r"^#{1,6}[ \t]+(.+?)[ \t#]*$")
_SOURCES_HEADING_RE = re.compile(r"^(sources?|references|citations|sources (?:and|&) (?:references|further reading))\b\W*$", re.I)
_LINK_RE = re.compile(r"\[([^\]]*)\]\(\s*<?(https?://[^)\s>]+)[^)]*\)|<?(https?://[^\s)>\]]+)")
_LINK_TARGET_RE = re.compile(r"(?<=\])\([^)]*\)|<?https?://[^\s)>\]]+>?")


def source_lines(markdown: str) -> List[int]:
    """Indexes of the lines inside a Sources / References section, without its heading."""
    out: List[int] = []
    inside = False
    for i, line in enumerate((markdown or "").splitlines()):
        heading = _HEADING_RE.match(line.strip())
        if heading:
            inside = bool(_SOURCES_HEADING_RE.match(heading.group(1).strip(" *_")))
        elif inside:
            out.append(i)
    return out


def without_link_targets(line: str) -> str:
    """The line as a reader sees it: a year in a web address is not something the article claims."""
    return _LINK_TARGET_RE.sub(" ", line or "")


def is_home_page(url: str) -> bool:
    parts = urlsplit((url or "").strip().rstrip(".,;:"))
    return bool(parts.netloc) and parts.path in ("", "/") and not parts.query and not parts.fragment


def _links(line: str) -> List[Tuple[str, str]]:
    return [((m.group(1) or "").strip(), (m.group(2) or m.group(3) or "").rstrip(".,;:")) for m in _LINK_RE.finditer(line)]


def home_page_sources(markdown: str) -> List[dict]:
    """Entries of the Sources list whose every link only opens a home page: [{line, title, url}]."""
    lines = (markdown or "").splitlines()
    out = []
    for i in source_lines(markdown):
        links = _links(lines[i])
        if links and all(is_home_page(url) for _, url in links):
            out.append({"line": i, "title": links[0][0] or links[0][1], "url": links[0][1]})
    return out


def drop_home_page_sources(markdown: str) -> Tuple[str, List[dict]]:
    """The article without those entries, and without the Sources heading when nothing is left under it."""
    bad = home_page_sources(markdown)
    if not bad:
        return markdown, []
    lines = markdown.splitlines()
    gone = {b["line"] for b in bad}
    section = source_lines(markdown)
    if not any(lines[i].strip() for i in section if i not in gone):
        gone.update(section)
        gone.update(i for i, line in enumerate(lines)
                    if (h := _HEADING_RE.match(line.strip())) and _SOURCES_HEADING_RE.match(h.group(1).strip(" *_")))
    text = "\n".join(line for i, line in enumerate(lines) if i not in gone)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n", bad
