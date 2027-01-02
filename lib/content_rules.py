"""Operator content rules: topic mix, the publishing gate, and "update before you write".

The gate BLOCKS approval (an audited `force` by a person overrides) when any of these fail:
  * the main question is answered in the first few lines;
  * the page has something a generic article lacks, supplied by the client and actually used (never invented);
  * every price, spec and claim has a source;
  * no link leaves the approved domains / cited research sources;
  * client sites: the page links to a service or product the client sells.
"A person approves" is enforced in lib/scheduler.py (no auto-approval while the rules block).

Mode: `Site.settings["content_rules"]["mode"]`, else env CONTENT_RULES_MODE, else "block" (block | warn | off).
Per site: {"mode", "person_approves": bool (default true), "client_site": bool, "allowed_domains": [..]}. Pure functions, no I/O, no LLM. These are
word-level checks: they cannot judge whether an answer is good or a source is right. A person still does that.
"""
from __future__ import annotations

import os
import re
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urlsplit

from lib import factcheck
from lib.serp_coverage import _stems

LASTING, NEWS = "LASTING", "NEWS"
_NEWS_RE = re.compile(r"\b(launch(es|ed)?|announc\w*|releas(e|es|ed)|updates?|updated|rolls?\s+out|rolled\s+out|"
                      r"introduc\w*|now\s+available|new\s+features?|news)\b", re.IGNORECASE)
_PRICE_RE = re.compile(r"(?:\$|£|€|₨|\bRs\.?|\bPKR|\bUSD|\bAED|\bGBP|\bEUR)\s?(\d[\d,]*(?:\.\d+)?)", re.IGNORECASE)
_URL_RE = re.compile(r"https?://[^\s)\"'<>\]}]+")
_MD_LINK_RE = re.compile(r"\[[^\]]*\]\((https?://[^)\s]+|/[^)\s]*)")
ANSWER_WINDOW_WORDS = 120


def settings_for(site_settings: Any) -> Dict[str, Any]:
    raw = site_settings.get("content_rules") if isinstance(site_settings, dict) else None
    raw = raw if isinstance(raw, dict) else {}
    mode = str(raw.get("mode") or os.environ.get("CONTENT_RULES_MODE") or "block").strip().lower()
    domains = raw.get("allowed_domains")
    return {"mode": mode if mode in ("block", "warn", "off") else "block",
            # False = the owner lets Autopilot approve posts that pass every check (console: Automation).
            "person_approves": raw.get("person_approves") is not False,
            "client_site": bool(raw.get("client_site")),
            "allowed_domains": [str(d) for d in domains] if isinstance(domains, list) else []}


_HOST_PREFIXES = ("www", "cms", "wp", "blog", "go", "app", "admin")
_SHARED_HOSTS = ("github.io", "wordpress.com", "blogspot.com", "vercel.app", "netlify.app", "pages.dev")


def own_domains(*urls: Any) -> List[str]:
    """The site's own domains, from its addresses. cms.example.com and blog.example.com belong to example.com, so a
    link to another of the owner's subdomains is theirs too."""
    out: List[str] = []
    for url in urls:
        host = _host(str(url or ""))
        if not host:
            continue
        out.append(host)
        first, _, rest = host.partition(".")
        labels = rest.split(".")
        if (first in _HOST_PREFIXES and len(labels) >= 2 and rest not in _SHARED_HOSTS
                and not (len(labels) == 2 and labels[0] in ("co", "com", "org", "net", "edu", "gov", "ac"))):
            out.append(rest)
    return list(dict.fromkeys(out))


# ---- topic selection -----------------------------------------------------------------------------------------
def topic_type(text: str, explicit: Any = None) -> str:
    """LASTING (useful in 12 months) or NEWS (launch or update). An explicit tag always wins."""
    tag = str(explicit or "").strip().upper()
    if tag in (LASTING, NEWS):
        return tag
    return NEWS if _NEWS_RE.search(text or "") else LASTING


def news_allowed(recent_types: Iterable[str]) -> bool:
    """2 LASTING to 1 NEWS: NEWS only when neither of the last two topics was NEWS. `recent_types` newest first."""
    return NEWS not in list(recent_types)[:2]


def order_by_mix(items: List[Any], recent_types: Iterable[str], type_of) -> List[Any]:
    """Keep priority order, but put LASTING items first when NEWS is not due. Never drops an item."""
    if news_allowed(recent_types):
        return list(items)
    return sorted(items, key=lambda it: type_of(it) == NEWS)


# ---- the gate ------------------------------------------------------------------------------------------------
def answers_early(content_md: str, keyword: str) -> bool:
    need = _stems(keyword)
    if not need:
        return True
    body = re.sub(r"^#{1,6}\s.*$", " ", content_md or "", flags=re.MULTILINE)
    head = " ".join(body.split()[:ANSWER_WINDOW_WORDS])
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", head) if s.strip() and not s.rstrip().endswith("?")]
    return len(need & _stems(" ".join(sentences))) / len(need) >= 0.6


def used_evidence(content_md: str, evidence: Iterable[str]) -> List[str]:
    """The client-supplied items the draft actually uses (half of the item's meaningful words appear)."""
    have = _stems(content_md)
    out = []
    for item in evidence or []:
        words = _stems(str(item))
        if words and len(words & have) / len(words) >= 0.5:
            out.append(str(item))
    return out


def _nums(text: str) -> set:
    return {factcheck._normalise_numbers(n).replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text or "")}


def unsourced(content_md: str, sources: Iterable[str]) -> List[str]:
    """Prices and checkable claims whose number appears in no source on file."""
    corpus = [str(s) for s in sources or [] if str(s).strip()]
    known = _nums("\n".join(corpus))
    text = _URL_RE.sub(" ", content_md or "")
    bad = [m.group(0) for m in _PRICE_RE.finditer(text) if not _nums(m.group(1)) <= known]
    claims = factcheck.extract_claims(text)
    if claims:
        if not corpus:
            bad += [c["claim"] for c in claims]
        else:
            bad += [c["claim"] for c in factcheck.verify_claims(claims, corpus)["unverified"]]
    return list(dict.fromkeys(bad))


def _host(value: str) -> str:
    value = (value or "").strip().lower()
    if "//" not in value:
        value = "//" + value
    host = urlsplit(value).hostname or ""
    return host[4:] if host.startswith("www.") else host


def unapproved_links(content_md: str, approved: Iterable[str]) -> List[str]:
    ok = {h for h in (_host(a) for a in approved or []) if h}
    bad = []
    for url in _MD_LINK_RE.findall(content_md or "") + _URL_RE.findall(content_md or ""):
        if url.startswith("/"):
            continue
        url = url.rstrip(".,;:")
        host = _host(url)
        if host and not any(host == d or host.endswith("." + d) for d in ok):
            bad.append(url)
    return list(dict.fromkeys(bad))


def links_offer(content_md: str, offer_urls: Iterable[str]) -> bool:
    def key(url: str) -> str:
        return urlsplit(url).path.rstrip("/").lower() or "/"
    links = _MD_LINK_RE.findall(content_md or "")
    for offer in (o for o in offer_urls or [] if o):
        for link in links:
            same_host = link.startswith("/") or not _host(offer) or _host(link) == _host(offer)
            if same_host and key(link) == key(offer):
                return True
    return False


def assess(*, content_md: str, keyword: str, ctx: Dict[str, Any]) -> Dict[str, Any]:
    """ctx: {mode, client_site, allowed_domains, base_url, offer_urls, evidence, sources}; `reported_claims` and
    `reported_links` are what the caller already lists, so the same point is not made twice."""
    mode = ctx.get("mode") or "block"
    res: Dict[str, Any] = {"mode": mode, "checks": {}, "blocking": [], "warnings": []}
    if mode == "off" or not (content_md or "").strip():
        return res
    failed: List[str] = []

    early = answers_early(content_md, keyword)
    res["checks"]["answers_early"] = early
    if not early:
        failed.append(f"answer: the first {ANSWER_WINDOW_WORDS} words do not answer the main question ('{keyword}')")

    evidence = [str(e) for e in ctx.get("evidence") or [] if str(e).strip()]
    used = used_evidence(content_md, evidence)
    res["checks"]["unique"] = {"supplied": len(evidence), "used": len(used)}
    if not used:
        why = "the client has supplied none" if not evidence else "the draft does not use what was supplied"
        failed.append("unique: nothing a generic article lacks (own experience, real price, local detail, example, "
                      f"screenshot): {why}; add it to the brief's evidence, never invent it")

    sources = list(ctx.get("sources") or []) + evidence
    reported = _nums(" ".join(ctx.get("reported_claims") or []))
    bad = [b for b in unsourced(content_md, sources) if not (_nums(b) and _nums(b) <= reported)]
    res["checks"]["sources"] = {"unsourced": len(bad)}
    if bad:
        failed.append("source: no source on file for " + ", ".join(f"'{b}'" for b in bad[:4])
                      + (f" (+{len(bad) - 4} more)" if len(bad) > 4 else ""))

    cited = [u for s in sources for u in _URL_RE.findall(str(s))]
    approved = list(ctx.get("allowed_domains") or []) + cited + list(ctx.get("offer_urls") or [])
    approved += own_domains(ctx.get("base_url"), *(ctx.get("own_urls") or []))
    links = [u for u in unapproved_links(content_md, approved) if u not in set(ctx.get("reported_links") or [])]
    res["checks"]["links"] = {"unapproved": links[:8]}
    if links:
        failed.append("links: not on the approved domains or cited sources: " + ", ".join(links[:3]))

    if ctx.get("client_site"):
        offers = [o for o in ctx.get("offer_urls") or [] if o]
        linked = links_offer(content_md, offers)
        res["checks"]["offer"] = {"offers": len(offers), "linked": linked}
        if not offers:
            failed.append("offer: this is a client site with no services or products listed; add them to the site's offers")
        elif not linked:
            failed.append("offer: client posts must link to a service or product the client sells")

    (res["blocking"] if mode == "block" else res["warnings"]).extend(failed)
    return res
