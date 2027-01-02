"""Does the draft cover the SERP gaps its brief named? (seo-pack brief-research)

The Brief Agent writes a "## SERP Gaps" section (3 missed subtopics, one line each) into the brief. This module reads
those lines (or a `serp_gaps` list) and checks the draft's headings and body for each one. Token overlap, not
semantics: a gap counts as covered when most of its meaningful words appear in one heading, or in one paragraph.
Advisory (warning), because a gap line is free text. Pure function, no I/O.
"""
from __future__ import annotations

import re
from typing import Any, Iterable, List

_STOP = frozenset("a an and are as at be by can do does for from how in into is it its of on or that the their this "
                  "to vs what when where which who why with without your you we our not more most than then also "
                  "about why important matters because note missing cover covers covered should own".split())
COVERED_AT = 0.6


def _tokens(text: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", str(text or "").lower()) if len(w) > 2 and w not in _STOP}


def _stem(w: str) -> str:
    for suf in ("ing", "es", "s", "ed"):
        if w.endswith(suf) and len(w) - len(suf) >= (3 if suf == "ed" else 4):
            w = w[: -len(suf)]
            break
    return w[:-1] if len(w) > 4 and w.endswith("e") else w          # "template" and "templates" are one word


def _stems(text: str) -> set:
    return {_stem(w) for w in _tokens(text)}


def gaps_from_brief(*texts: Any) -> List[str]:
    """Pull the gap lines from a '## SERP Gaps' section in any brief text, or from a list of strings/dicts."""
    out: List[str] = []
    for src in texts:
        if isinstance(src, (list, tuple)):
            for item in src:
                line = (item.get("gap") or item.get("topic") or item.get("title") or "") if isinstance(item, dict) \
                    else item
                if str(line or "").strip():
                    out.append(str(line).strip())
            continue
        text = str(src or "")
        m = re.search(r"^#{2,3}\s*SERP\s+Gaps?\s*$(.*?)(?=^#{1,3}\s|\Z)", text, re.IGNORECASE | re.MULTILINE | re.DOTALL)
        if m:
            for line in m.group(1).splitlines():
                line = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", line).strip()
                if len(line) > 6:
                    out.append(line)
    seen, uniq = set(), []
    for g in out:
        if g.lower() not in seen:
            seen.add(g.lower())
            uniq.append(g)
    return uniq[:10]


def _gap_subject(gap: str) -> str:
    """The topic part of 'Topic - why it matters' (what comes before the explanation)."""
    return re.split(r"\s+(?:-|–|—|:)\s+|\s*:\s+|,\s+(?:which|and why|and how|because|so)\b", gap, maxsplit=1)[0]


def assess(content_md: str, gaps: Iterable[str]) -> dict:
    gaps = [g for g in (str(x).strip() for x in gaps or []) if g]
    if not gaps:
        return {"gaps": 0, "covered": 0, "missing": [], "skipped": "the brief names no SERP gaps"}
    heads = [h for h in re.findall(r"^#{2,4}\s+(.+)$", content_md or "", re.MULTILINE)]
    paras = [p for p in re.split(r"\n\s*\n", content_md or "") if p.strip()]
    head_sets = [_stems(h) for h in heads]
    para_sets = [_stems(p) for p in paras]
    para_sets += [_stems(part) for part in re.split(r"(?m)^(?=#{2,4}\s)", content_md or "") if part.strip()]
    missing, covered = [], 0
    for gap in gaps:
        need = _stems(_gap_subject(gap)) or _stems(gap)
        if not need:
            covered += 1
            continue
        best = max([len(need & s) / len(need) for s in head_sets + para_sets] or [0.0])
        if best >= COVERED_AT:
            covered += 1
        else:
            missing.append(gap)
    return {"gaps": len(gaps), "covered": covered, "missing": missing}


def brief_texts(meta: Any) -> List[Any]:
    """Every place a brief's text may live on an article's meta."""
    if not isinstance(meta, dict):
        return []
    pools = [meta, meta.get("brief") if isinstance(meta.get("brief"), dict) else {}]
    out: List[Any] = []
    for pool in pools:
        for key in ("brief_content", "content", "sections", "outline", "description", "brief_markdown"):
            if isinstance(pool.get(key), str):
                out.append(pool[key])
    return out


def gaps_for(meta: Any) -> List[str]:
    pools = [meta, meta.get("brief") if isinstance(meta, dict) and isinstance(meta.get("brief"), dict) else {}]
    listed = [p.get("serp_gaps") for p in pools if isinstance(p, dict) and isinstance(p.get("serp_gaps"), list)]
    return gaps_from_brief(*listed, *brief_texts(meta))


def has_discourse(meta: Any) -> bool:
    """True when the brief carries a Discourse Appendix section or a `discourse` list/text."""
    if not isinstance(meta, dict):
        return False
    pools = [meta, meta.get("brief") if isinstance(meta.get("brief"), dict) else {}]
    for pool in pools:
        for key in ("discourse", "discourse_questions", "reddit_summary", "user_questions"):
            if pool.get(key):
                return True
    return any(re.search(r"^#{2,3}\s*Discourse\s+Appendix\b", t, re.IGNORECASE | re.MULTILINE)
               for t in brief_texts(meta))
