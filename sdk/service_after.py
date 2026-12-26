"""After publishing: is the page still there, is it in Google, is it losing visitors, and what should link to it.

A weekly pass (the engine's own loop, or the console's button) keeps one report per site. Nothing on the live site is
changed by the pass. A link is added only when the owner picks it, and the phrase is found again here at that moment.
"""
from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from sqlalchemy import delete, select

from lib import linkguard, own_links, secretbox, tenant
from lib.db import Article, AuditLog, KeywordLedger, SeoCache, Site, get_session, init_db

from sdk.service_core import _err, _site_by_slug
from sdk.service_delivery import delivery_view

logger = logging.getLogger("contentfte.after")

PROVIDER = "after_publishing"
EVERY = timedelta(days=7)
MAX_PAGES = 200          # live pages asked per pass
MAX_INSPECT = 25         # Google allows 2,000 a day per property; the rest wait for the next pass
ENOUGH_LINKS = 3         # a page with this many links from other posts needs no more
MAX_SUGGESTIONS = 30
_PROTECTED = re.compile(r"```.*?```|`[^`]*`|!?\[[^\]]*\]\([^)]*\)|^#{1,6} [^\n]*$|<[^>]+>|https?://\S+", re.S | re.M)


def enabled() -> bool:
    return os.environ.get("AFTER_PUBLISH_CHECKS", "1").strip().lower() not in ("0", "off", "false", "no")


def _published(s, site_id: int) -> List[tuple]:
    rows = s.execute(select(Article).where(Article.site_id == site_id, Article.status == "published")
                     .order_by(Article.id.desc()).limit(MAX_PAGES)).scalars().all()
    return [(a, url) for a in rows if (url := delivery_view(a)["url"]).startswith(("http://", "https://"))]


def _report(s, slug: str) -> Dict[str, Any]:
    row = s.execute(select(SeoCache).where(SeoCache.provider == PROVIDER, SeoCache.keyword == slug)
                    .order_by(SeoCache.id.desc())).scalars().first()
    return dict(row.data or {}) if row is not None else {}


def missing_pages(site_id: int) -> List[str]:
    """Addresses the last pass found gone, so no new article links to them."""
    s = get_session()
    try:
        site = s.get(Site, site_id)
        pages = _report(s, site.slug).get("pages") if site is not None else None
        return [p["url"] for p in (pages or {}).values() if p.get("live") == "missing"]
    finally:
        s.close()


def check_site(site_slug: str) -> dict:
    """One pass over a site's published pages. Every part that cannot run says why instead of failing the rest."""
    init_db()
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        if site is None:
            return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")
        slug, base, settings = site.slug, site.base_url or "", dict(site.settings or {})
        pages = {str(a.id): {"url": url} for a, url in _published(s, site.id)}
        old = _report(s, slug).get("pages") or {}
    finally:
        s.close()
    notes: List[str] = []
    seen = own_links.statuses(p["url"] for p in pages.values())
    for p in pages.values():
        opens, status = seen.get(p["url"], (True, None))
        p["live"], p["code"] = ("missing" if status in (404, 410) else "ok" if opens else "unknown"), status
    for key, p in pages.items():
        before = old.get(key) or {}
        if before.get("url") == p["url"] and before.get("indexed") is not None:
            p.update({k: before[k] for k in ("indexed", "coverage", "inspected_at") if k in before})
    falling: List[dict] = []
    from lib import search_console
    with tenant.use_site(slug) as ctx:
        prop = ctx.search_console_site_url or search_console.resolve_site_property(base, settings)
        if not search_console.credentials_json() or not prop:
            notes.append("Search Console is not connected, so Google's index and visitor numbers were not checked.")
        else:
            # Never looked at first, then the oldest answer.
            queue = sorted((p for p in pages.values() if p["live"] != "missing"), key=lambda p: p.get("inspected_at") or "")
            for p in queue[:MAX_INSPECT]:
                try:
                    result = search_console.inspect_url(p["url"], prop)
                except Exception as exc:  # noqa: BLE001 - one refusal means the rest would be refused too
                    logger.warning("url inspection failed for %s: %s", slug, type(exc).__name__)
                    notes.append("Google did not answer the index check.")
                    break
                p.update(indexed=result["indexed"], coverage=result["coverage"], inspected_at=datetime.now(timezone.utc).isoformat())
            try:
                from scripts import decay_job
                found = decay_job.run(dry_run=True, site_slug=slug)
                falling = [{"url": b["page_url"], "why": str(b.get("reason") or "")[:300]} for b in found.get("refresh_briefs") or []]
            except Exception as exc:  # noqa: BLE001
                logger.warning("decay check failed for %s: %s", slug, type(exc).__name__)
                notes.append("The visitor numbers could not be compared this time.")
    data = {"checked_at": datetime.now(timezone.utc).isoformat(), "pages": pages, "falling": falling, "notes": notes}
    s = get_session()
    try:
        s.execute(delete(SeoCache).where(SeoCache.provider == PROVIDER, SeoCache.keyword == slug))
        s.add(SeoCache(provider=PROVIDER, keyword=slug, data=data))
        s.commit()
    finally:
        s.close()
    return {"site": slug, "checked": len(pages), "missing": sum(1 for p in pages.values() if p["live"] == "missing")}


def run_due(now: datetime | None = None) -> List[dict]:
    """Every site whose last pass is a week old. Never raises: the writing loop calls this."""
    if not enabled():
        return []
    init_db()
    now, done = now or datetime.now(timezone.utc), []
    s = get_session()
    try:
        due = []
        for site in s.execute(select(Site)).scalars().all():
            at = _report(s, site.slug).get("checked_at")
            has = s.execute(select(Article.id).where(Article.site_id == site.id, Article.status == "published").limit(1)).first()
            if has and (not at or now - datetime.fromisoformat(at) >= EVERY):
                due.append(site.slug)
    finally:
        s.close()
    for slug in due:
        try:
            done.append(check_site(slug))
        except Exception as exc:  # noqa: BLE001
            logger.warning("after-publishing check failed for %s: %s", slug, type(exc).__name__)
    return done


# ---- links between the site's own posts -----------------------------------------------------------------------
def _phrase_span(markdown: str, phrase: str):
    """Where `phrase` stands in ordinary text: not in a link, heading, code or address."""
    taken = [m.span() for m in _PROTECTED.finditer(markdown or "")]
    for m in re.finditer(rf"(?<![\w-]){re.escape(phrase)}(?![\w-])", markdown or "", re.I):
        if not any(a < m.end() and m.start() < b for a, b in taken):
            return m.span()
    return None


def _phrases(s, art: Article) -> List[str]:
    meta = art.meta if isinstance(art.meta, dict) else {}
    brief = meta.get("brief") if isinstance(meta.get("brief"), dict) else {}
    row = s.get(KeywordLedger, art.keyword_id) if art.keyword_id else None
    found = [meta.get("keyword"), brief.get("keyword"), row.keyword if row is not None else "", art.title]
    # One word would link to the wrong thing too often.
    return list(dict.fromkeys(p for f in found if len((p := " ".join(str(f or "").split())).split()) >= 2))


def _links_to(markdown: str, url: str) -> bool:
    want = linkguard.path_key(url)
    return any(linkguard.path_key(link["url"]) == want for link in linkguard.extract_links(markdown or ""))


def _suggestions(s, pages: List[tuple], gone: set) -> List[dict]:
    live = [(a, u) for a, u in pages if u not in gone]
    out, used = [], set()
    inbound = {t.id: sum(1 for a, _ in live if a.id != t.id and _links_to(a.content_md or "", u)) for t, u in live}
    for target, url in sorted(live, key=lambda p: inbound[p[0].id]):
        room = min(2, ENOUGH_LINKS - inbound[target.id])
        for source, _ in sorted(live, key=lambda p: p[0].id):          # older posts first: they have the visitors
            if room <= 0 or len(out) >= MAX_SUGGESTIONS:
                break
            if source.id == target.id or source.id in used or _links_to(source.content_md or "", url):
                continue
            for phrase in _phrases(s, target):
                span = _phrase_span(source.content_md or "", phrase)
                if span:
                    text = source.content_md
                    out.append({"source_id": source.id, "source_title": source.title, "target_id": target.id,
                                "target_title": target.title, "target_url": url, "phrase": text[span[0]:span[1]],
                                "context": " ".join(text[max(0, span[0] - 70):span[1] + 70].split()), "inbound": inbound[target.id]})
                    used.add(source.id)
                    room -= 1
                    break
    return out


def view(site_slug: str) -> dict:
    init_db()
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        if site is None:
            return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")
        report = _report(s, site.slug)
        pages = _published(s, site.id)
        titles = {str(a.id): a.title for a, _ in pages}
        checked = report.get("pages") or {}
        by_url = {u: a for a, u in pages}

        def listed(test) -> List[dict]:
            return [{"id": int(k), "title": titles[k], "url": p["url"], "code": p.get("code"), "coverage": p.get("coverage") or ""}
                    for k, p in checked.items() if k in titles and test(p)]

        identity = (site.settings or {}).get("identity") if isinstance(site.settings, dict) else None
        author = (identity or {}).get("author") if isinstance(identity, dict) else None
        gone = {p["url"] for p in checked.values() if p.get("live") == "missing"}
        return {
            "site": site.slug, "published": len(pages), "checked_at": report.get("checked_at"),
            "missing": listed(lambda p: p.get("live") == "missing"),
            "not_indexed": listed(lambda p: p.get("indexed") is False and p.get("live") != "missing"),
            "falling": [{"id": by_url[f["url"]].id, "title": by_url[f["url"]].title, "url": f["url"], "why": f.get("why", "")}
                        for f in report.get("falling") or [] if f.get("url") in by_url],
            "links": _suggestions(s, pages, gone), "notes": report.get("notes") or [],
            "author": {k: str(author.get(k) or "") for k in ("name", "url", "job_title")} if isinstance(author, dict) and author.get("name") else None,
        }
    finally:
        s.close()


def add_links(site_slug: str, picks: List[dict], by: str = "") -> dict:
    """Put the chosen links into the posts and, on WordPress, update the live pages."""
    from sdk import service
    now = view(site_slug)
    if "error" in now:
        return now
    offered = {(x["source_id"], x["target_id"]): x for x in now["links"]}
    results = []
    for pick in picks[:MAX_SUGGESTIONS]:
        link = offered.get((int(pick.get("source_id") or 0), int(pick.get("target_id") or 0)))
        if link is None:
            results.append({"source_id": pick.get("source_id"), "ok": False, "problem": "this suggestion no longer applies"})
            continue
        s = get_session()
        try:
            text = s.get(Article, link["source_id"]).content_md or ""
        finally:
            s.close()
        a, b = _phrase_span(text, link["phrase"])
        edited = service.update_content(link["source_id"], f"{text[:a]}[{text[a:b]}]({link['target_url']}){text[b:]}",
                                        note=f"internal link to article {link['target_id']}", via="after-publishing")
        if edited.get("error"):
            results.append({"source_id": link["source_id"], "ok": False, "problem": edited["error"]})
            continue
        pushed = service.refresh_article(link["source_id"], via="after-publishing")
        results.append({"source_id": link["source_id"], "ok": True,
                        **({"note": f"saved here, but the live page was not updated: {pushed['error']}"} if pushed.get("error") else
                           {"note": "saved; your site picks it up when it next reads the post"} if pushed.get("render_target") == "custom" else {})})
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        s.add(AuditLog(site_id=site.id, action="after.links_added", payload={"by": by, "added": sum(r["ok"] for r in results)}))
        s.commit()
    finally:
        s.close()
    return {"added": sum(r["ok"] for r in results), "results": results}


def save_author(site_slug: str, name: str, url: str = "", job_title: str = "") -> dict:
    name, url, job_title = " ".join(str(name or "").split())[:120], str(url or "").strip()[:300], " ".join(str(job_title or "").split())[:120]
    if not name:
        return {**_err("write the author's name"), "code": "invalid_input"}
    if url and not url.startswith(("http://", "https://")):
        return {**_err("the author's page must start with http:// or https://"), "code": "invalid_input"}
    init_db()
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        if site is None:
            return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")
        settings = dict(site.settings or {})
        identity = dict(settings.get("identity") or {})
        identity["author"] = {**(identity.get("author") or {}), "name": name, "url": url, "job_title": job_title}
        site.settings = secretbox.encrypt_settings({**settings, "identity": identity})
        s.commit()
        return {"site": site.slug, "author": name}
    finally:
        s.close()
