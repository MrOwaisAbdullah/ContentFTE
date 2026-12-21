"""Video script seed and repurpose bundle built from the finished draft (seo-pack coverage-multiplication).

Deterministic and conservative: every line is taken from the article itself (TL;DR, question headings, Bottom Line), so the
bundle can never say something the page does not. Stored on the article (`meta["repurpose"]`) at generation so the console
or a distribution step can use it. Distribution itself is not built. Pure functions, no I/O, no LLM.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")


def _clean(text: str) -> str:
    text = _LINK.sub(r"\1", text or "")
    text = re.sub(r"[*_`>#]+", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _section(md: str, name: str) -> str:
    m = re.search(rf"^#{{2,3}}\s*{name}[^\n]*\n(.*?)(?=^#{{1,3}}\s|\Z)", md or "", re.IGNORECASE | re.MULTILINE | re.DOTALL)
    return _clean(m.group(1)) if m else ""


def _sentences(text: str) -> List[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) > 20]


def _tldr(md: str) -> str:
    t = _section(md, r"TL;?DR")
    if t:
        return t
    body = re.sub(r"^#.*$", "", md or "", flags=re.MULTILINE)
    paras = [_clean(p) for p in re.split(r"\n\s*\n", body) if len(_clean(p)) > 60]
    return paras[0] if paras else ""


def build(content_md: str, title: str = "") -> Dict[str, Any]:
    md = content_md or ""
    if len(md.split()) < 80:
        return {}
    tldr, verdict = _tldr(md), _section(md, "Bottom Line")
    heads = [_clean(h) for h in re.findall(r"^##\s+(.+)$", md, re.MULTILINE)
             if not re.match(r"(?i)\s*(sources?|faqs?|frequently|bottom line|tl;?dr)", h)]
    points = [h.rstrip("?") for h in heads][:3]
    seed = {"title": _clean(title) or (heads[0] if heads else ""), "talking_points": points}
    li_parts = [tldr] + [" ".join(_sentences(verdict)[:2])]
    linkedin = "\n\n".join(p for p in li_parts if p)
    thread: List[str] = []
    if tldr:
        thread.append((_sentences(tldr) or [tldr])[0][:270])
    thread += [f"{h}" for h in heads[:3]]
    if verdict:
        thread.append((_sentences(verdict) or [verdict])[0][:270])
    return {"video_seed": seed, "linkedin": linkedin[:1300], "x_thread": thread[:5], "source": "draft"}
