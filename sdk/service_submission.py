"""Article submission (ENG-22: split out of sdk/service.py)."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from lib.db import Article, Article as ArticleModel, AuditLog, Site, get_session, init_db
from lib.ledger import upsert_keyword

from sdk.service_core import _err, _site_by_slug, valid_site_slug


def submit_article(site_slug: str, keyword: str = "", brief: dict | None = None,
                   create_site: bool = True) -> dict:
    """Create an article in 'briefed' state. Idempotent per (site, keyword).

    §5.16 lineage: when a keyword is given, the article is bound to its ledger
    row (resolved or created), so "zero articles without a keyword row" holds
    for anything submitted through the SDK/MCP.

    `create_site=False` (what the REST and MCP entry points pass unless `_may_autocreate_site`) makes an
    unknown slug an error instead of inventing a tenant. Internal callers keep the old behaviour.

    A pasted brief (`brief.operator_brief`) is read by lib/brief_parser.py: it can supply the keyword, title and slug,
    and submitting it again for an article that is not written yet replaces that article's brief."""
    brief = dict(brief or {})
    pasted = str(brief.get("operator_brief") or "").strip()
    if pasted:
        from lib import brief_parser
        # Fields the person typed next to the text win over what was read from it.
        brief = {**brief_parser.parse(pasted), **{k: v for k, v in brief.items() if v not in (None, "", [], {})
                                                  and k != "operator_brief"}}
        keyword = (keyword or "").strip() or str(brief.get("keyword") or brief.get("title") or "").strip()[:200]
        if not keyword:
            return {**_err("no keyword or topic found in the brief",
                           "add a line such as \"Main keyword: ...\" or fill in the keyword field"),
                    "code": "invalid_input"}
        brief["keyword"] = keyword
    init_db()
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        if site is None:
            if not valid_site_slug(site_slug):
                return _err(f"invalid site slug {site_slug!r}",
                            "use lower-case letters, digits and hyphens (max 63 chars)")
            if not create_site:
                return _err(f"site '{site_slug}' not found",
                            "create it first (upsert_site / console Sites), or check the spelling; "
                            "set SDK_AUTO_CREATE_SITES=1 to restore create-on-submit")
            site = Site(slug=site_slug, name=site_slug.title())
            s.add(site)
            try:
                s.commit()
                s.refresh(site)
            except IntegrityError:
                s.rollback()
                site = _site_by_slug(s, site_slug)
                if site is None:
                    raise
        title = (brief or {}).get("title") or keyword or "Untitled"
        # Dedupe prefers the keyword binding: generation renames the article
        # title to the generated H1, so a title-only lookup would miss the
        # existing row and create a duplicate on a repeat submit.
        keyword_id = None
        existing = None
        if (keyword or "").strip():
            kw_row = upsert_keyword(s, site.id, keyword.strip())
            keyword_id = kw_row.id
            existing = s.execute(
                select(ArticleModel).where(ArticleModel.site_id == site.id,
                                           ArticleModel.keyword_id == keyword_id)
            ).scalars().first()
        if existing is None:
            existing = s.execute(
                select(ArticleModel).where(ArticleModel.site_id == site.id,
                                           ArticleModel.title == title,
                                           ArticleModel.status != "rejected")
            ).scalars().first()
        if existing is not None and pasted and not (existing.content_md or "").strip():
            from sdk.service_runs import apply_brief
            apply_brief(existing, brief)
            s.add(AuditLog(article_id=existing.id, site_id=site.id, action="article.brief_edit",
                           payload={"found": brief.get("found") or []}))
            s.commit()
            return {"id": existing.id, "status": existing.status, "deduplicated": True, "brief_updated": True,
                    "event": "article.ready"}
        if existing is not None:
            return {"id": existing.id, "status": existing.status, "deduplicated": True,
                    "event": "article.ready"}
        art = ArticleModel(site_id=site.id, keyword_id=keyword_id, title=title,
                           status="briefed", slug=str(brief.get("slug") or "") if pasted else "",
                           meta={"brief": brief or {}, "keyword": keyword})
        s.add(art)
        try:
            s.flush()
            s.add(AuditLog(article_id=art.id, site_id=site.id, action="article.submit",
                           payload={"keyword": keyword, "title": title,
                                    "keyword_id": keyword_id}))
            s.commit()
        except IntegrityError:
            # A concurrent submit of the same (site, keyword) won the race and the unique index refused ours:
            # that is a duplicate submit, not an error - return the winner (ENG-12).
            s.rollback()
            winner = s.execute(
                select(ArticleModel).where(ArticleModel.site_id == site.id,
                                           ArticleModel.keyword_id == keyword_id)).scalars().first()
            if winner is None:
                raise
            return {"id": winner.id, "status": winner.status, "deduplicated": True, "event": "article.ready"}
        s.refresh(art)
        return {"id": art.id, "status": art.status, "event": "article.ready",
                "keyword_id": keyword_id}
    finally:
        s.close()
