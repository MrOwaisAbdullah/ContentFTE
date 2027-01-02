"""Article listing/reading/editing operations (ENG-22: split out of sdk/service.py)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import case, delete, func, select, update
from sqlalchemy.orm import defer

from lib import custom_site, keyword_evidence, structure
from lib.db import (ApiKey, Article, Article as ArticleModel, AuditLog, BrainEntry, CostLedger,
                    KeywordLedger, ReviewFeedback, Site, get_session, init_db)
from lib.ledger import INTENT_VALUE, briefable_rows
from lib.store import article_scores

from sdk.service_core import (
    _META_FIELD_LIMITS,
    _clamp_limit,
    _content_checks,
    _cost_map,
    _err,
    _featured_image_ref,
    _focus_keyphrase,
    _iso,
    _modified_iso,
    _parse_faqs,
    _resolve_slug,
    _schema_extra,
    _site_by_slug,
    delivery_state,
    recheck_draft,
)
from sdk.service_gates import apply_site_content_settings
from sdk.service_reviews import handover_of, review_badge, review_of


def _keep_records(s, art: ArticleModel) -> None:
    """What was spent, decided and learnt outlives the article: the rows stay and only lose their link to it."""
    generated = s.execute(select(AuditLog.id).where(AuditLog.article_id == art.id, AuditLog.action == "article.generate")
                          .order_by(AuditLog.id.desc())).scalars().all()
    if len(generated) > 1:                                     # one article counts once towards the monthly limit
        s.execute(delete(AuditLog).where(AuditLog.id.in_(generated[1:])))
    s.execute(update(CostLedger).where(CostLedger.article_id == art.id, CostLedger.site_id.is_(None)).values(site_id=art.site_id))
    s.execute(delete(BrainEntry).where(BrainEntry.article_id == art.id, BrainEntry.kind == "coverage"))
    for table in (AuditLog, ReviewFeedback, BrainEntry, CostLedger):
        s.execute(update(table).where(table.article_id == art.id).values(article_id=None))


def delete_article(article_id: int, by: str = "") -> dict:
    """Delete an article. Its costs, history and the owner's reasons stay, so a delete never gives budget back. A topic
    that was only waiting for this article goes back to "waiting for a decision"."""
    init_db()
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is None:
            return _err(f"article {article_id} not found")
        topic = s.get(KeywordLedger, art.keyword_id) if art.keyword_id else None
        if topic is not None and topic.status in ("briefed", "drafted"):
            topic.status = "researched"
        _keep_records(s, art)
        s.add(AuditLog(site_id=art.site_id, action="article.delete", payload={
            "article": article_id, "title": art.title or "", "status": art.status, "slug": art.slug or "", "by": by}))
        s.delete(art)
        s.commit()
        return {"deleted": article_id}
    finally:
        s.close()



def delete_keyword(keyword_id: int) -> dict:
    """Delete a keyword ledger row."""
    init_db()
    s = get_session()
    try:
        kw = s.get(KeywordLedger, keyword_id)
        if kw is None:
            return _err(f"keyword {keyword_id} not found")
        # Unbind from articles first if any
        articles = s.execute(select(Article).where(Article.keyword_id == keyword_id)).scalars().all()
        for a in articles:
            a.keyword_id = None
        s.delete(kw)
        s.commit()
        return {"deleted": keyword_id}
    finally:
        s.close()



def prioritize_keyword(keyword_id: int, boost: float = 100.0) -> dict:
    """Prioritize a keyword by assigning it the highest priority score in the ledger."""
    init_db()
    s = get_session()
    try:
        kw = s.get(KeywordLedger, keyword_id)
        if kw is None:
            return _err(f"keyword {keyword_id} not found")
        # Find current maximum priority in the site's ledger
        max_prio = s.query(func.max(KeywordLedger.priority_score)).filter(KeywordLedger.site_id == kw.site_id).scalar() or 0.0
        kw.priority_score = max(max_prio + 10.0, boost)
        # The owner's choice outranks the topic score, also after the next research run.
        kw.research_snapshot = {**keyword_evidence.as_dict(kw.research_snapshot), "pinned": True}
        kw.status = "approved" if kw.status in ("queued", "researched") else kw.status
        s.commit()
        s.refresh(kw)
        return {
            "id": kw.id,
            "keyword": kw.keyword,
            "priority_score": kw.priority_score,
            "status": kw.status,
            "prioritized": True
        }
    finally:
        s.close()



def list_articles(site_slug: str = "", status: str = "", limit: int = 100,
                  offset: int = 0, q: str = "", sort: str = "created_at",
                  order: str = "desc", has_images: bool = False, delivery: str = "") -> dict:
    """List articles newest-first, optionally scoped to a site and/or status.

    Powers the custom-site **content loader** (§5.12 pull): enumerate a site's
    published articles, then fetch each one's `/content` payload by id. Only
    routing fields are returned (no html/markdown) — cheap to page through.

    Additive console filters (Wave 0+):
      - ``q`` matches title/slug (case-insensitive) in SQL so pagination
        counts stay correct.
      - ``sort``/``order`` control ordering: created_at|title|quality|cost|status
        (quality/cost are resolved in Python because they live in meta/ledger).
      - ``has_images`` restricts to rows with staged art (client Media page).
      - ``delivery`` restricts to published articles that are ``live``, still a ``draft`` in WordPress, or
        ``failed`` to reach the site (service_core.delivery_state).
    All new params are optional and default to the legacy newest-first
    behavior, so existing callers (custom-site loader, MCP) are unaffected.
    """
    init_db()
    s = get_session()
    try:
        limit = max(1, min(int(limit or 100), 500))
        offset = max(0, int(offset or 0))
        stmt = select(Article)
        scoped_site = None
        if (site_slug or "").strip():
            scoped_site = _site_by_slug(s, site_slug.strip())
            if scoped_site is None:
                return _err(f"site '{site_slug}' not found",
                            "run list_sites for valid slugs")
            stmt = stmt.where(Article.site_id == scoped_site.id)
        if (status or "").strip():
            stmt = stmt.where(Article.status == status.strip())
        if (q or "").strip():
            # `%` / `_` / `\` in the search text are literals, not wildcards (ENG-17)
            esc = (q or "").strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            needle = f"%{esc}%"
            stmt = stmt.where(
                (Article.title.ilike(needle, escape="\\")) | (Article.slug.ilike(needle, escape="\\"))
            )
        if has_images:
            cand_rows = s.execute(
                stmt.with_only_columns(Article.id, Article.meta)
            ).all()
            img_ids = [r[0] for r in cand_rows
                       if isinstance(r[1], dict) and (r[1].get("images") or [])]
            if not img_ids:
                return {"articles": [], "count": 0, "total": 0,
                        "limit": limit, "offset": offset}
            stmt = stmt.where(Article.id.in_(img_ids))
        if (delivery or "").strip():
            wanted = delivery.strip().lower()
            sent = s.execute(stmt.where(Article.status == "published").with_only_columns(
                Article.id, Article.status, Article.published_at, Article.meta)).all()
            stmt = stmt.where(Article.id.in_([r.id for r in sent if delivery_state(r) == wanted]))
        total = int(s.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
        stmt = stmt.options(defer(Article.content_html))  # a list never shows it; it is the biggest column
        sort_key = (sort or "created_at").strip().lower()
        order_desc = (order or "desc").strip().lower() != "asc"
        if sort_key in ("created_at", "title", "status"):
            col = {"created_at": Article.created_at, "title": Article.title,
                   "status": Article.status}[sort_key]
            order_expr = col.desc() if order_desc else col.asc()
            rows = s.execute(
                stmt.order_by(order_expr, Article.id.desc())
                    .limit(limit).offset(offset)
            ).scalars().all()
        elif sort_key == "cost":
            cost_sub = (select(func.coalesce(func.sum(CostLedger.amount_usd), 0.0))
                        .where(CostLedger.article_id == Article.id))
            rows = s.execute(
                stmt.order_by((cost_sub.scalar_subquery()).desc() if order_desc
                              else (cost_sub.scalar_subquery()).asc(),
                              Article.id.desc())
                    .limit(limit).offset(offset)
            ).scalars().all()
        elif sort_key == "quality":
            all_rows = s.execute(stmt).scalars().all()
            def _q(a):
                sc = (a.meta or {}).get("scores") if isinstance(a.meta, dict) else {}
                if not isinstance(sc, dict):
                    return 0.0
                v = sc.get("quality")
                if v is None:
                    v = sc.get("overall")
                if v is None:
                    sub = sc.get("sub_scores")
                    if isinstance(sub, dict):
                        v = sub.get("overall")
                try:
                    return float(v) if v is not None else 0.0
                except (TypeError, ValueError):
                    return 0.0
            all_rows.sort(key=_q, reverse=order_desc)
            rows = all_rows[offset:offset + limit]
        else:
            rows = s.execute(
                stmt.order_by(Article.created_at.desc(), Article.id.desc())
                    .limit(limit).offset(offset)
            ).scalars().all()
        slug_by_id: dict[int, str] = ({scoped_site.id: scoped_site.slug}
                                      if scoped_site else {})
        articles: list[dict] = []
        costs = _cost_map(s, [a.id for a in rows])
        for a in rows:
            if a.site_id not in slug_by_id:
                row = s.get(Site, a.site_id)
                slug_by_id[a.site_id] = row.slug if row else ""
            articles.append({
                "id": a.id, "site_id": a.site_id, "site_slug": slug_by_id[a.site_id],
                "title": a.title, "slug": _resolve_slug(a), "status": a.status,
                # published only: live | draft (waiting in WordPress) | failed (never reached the site)
                "delivery": delivery_state(a),
                "created_at": _iso(a.created_at), "published_at": _iso(a.published_at),
                "cost_usd": costs.get(a.id, 0.0),
                # console Content screen (generated_posts sheet parity):
                # Quality Score + Summary columns, still no html/markdown.
                "quality": (
                    article_scores(a).get("quality")
                    or article_scores(a).get("overall")
                    or (article_scores(a).get("sub_scores", {}).get("overall")
                        if isinstance(article_scores(a).get("sub_scores"), dict) else None)
                ),
                "summary": (
                    (a.meta or {}).get("summary")
                    or (a.meta or {}).get("content_summary")
                    or (a.meta or {}).get("description")
                    or ""
                ),
                # console Media page: which articles have art, so it can
                # detail-fetch only those (still no image rows in the list).
                "images": len((a.meta or {}).get("images") or []),
                # real word count (replaces the console's "1,450 words" fallback)
                "word_count": len((a.content_md or "").split())
                if (a.content_md or "").strip() else 0,
                # where its review stands; `quality` alone can be the writer's own number
                "review": review_badge(a),
            })
        return {"articles": articles, "count": len(articles), "total": total,
                "limit": limit, "offset": offset}
    finally:
        s.close()



def article_stats(site_slug: str = "", since_days: int = 30) -> dict:
    """Aggregated, real (engine-backed) stats for the operator console
    (Overview / Sites / Insights). Returns counts by status, quality
    aggregates, word totals, spend totals, and a per-day created/published
    series for the velocity chart. Additive — no change to list_articles
    behavior. `since_days` scopes the per-day series and the "recent" window;
    counts/quality are all-time.
    """
    init_db()
    s = get_session()
    try:
        since_days = max(1, int(since_days or 30))
        cutoff = datetime.now(timezone.utc) - timedelta(days=since_days)
        # Every dashboard hit used to load EVERY article's full markdown just to count its words (ENG-18). The body
        # is deferred and the word count is computed in the database: spaces + 1 over the whitespace-normalised
        # text. That is an approximation (runs of spaces over-count slightly), which is fine for an aggregate; the
        # exact per-article `word_count` still comes from `get_article`/`list_articles`.
        flat = func.replace(func.trim(func.coalesce(ArticleModel.content_md, "")), "\n", " ")
        words_sql = case(
            (func.length(flat) == 0, 0),
            else_=func.length(flat) - func.length(func.replace(flat, " ", "")) + 1,
        )
        stmt = select(ArticleModel, words_sql.label("wc")).options(
            defer(ArticleModel.content_md), defer(ArticleModel.content_html))
        scoped_site = None
        if (site_slug or "").strip():
            scoped_site = _site_by_slug(s, site_slug.strip())
            if scoped_site is None:
                return _err(f"site '{site_slug}' not found",
                            "run list_sites for valid slugs")
            stmt = stmt.where(Article.site_id == scoped_site.id)
        rows = s.execute(stmt).all()
        slug_by_id: dict[int, str] = ({scoped_site.id: scoped_site.slug}
                                      if scoped_site else {})
        by_status: dict[str, int] = {}
        # A published article counts as published only when it is really on the site.
        by_delivery = {"live": 0, "draft": 0, "failed": 0}
        scored = 0
        qual_sum = 0.0
        qual_pass = 0  # >= 90 (engine publish gate threshold)
        words_total = 0
        in_range_created = 0
        in_range_published = 0
        per_day: dict[str, int] = {}
        per_site: dict[str, dict] = {}
        for a, wc_sql in rows:
            st = a.status or "unknown"
            by_status[st] = by_status.get(st, 0) + 1
            sent = delivery_state(a)
            if sent:
                by_delivery[sent] += 1
            wc = int(wc_sql or 0)
            words_total += wc
            sc = article_scores(a)
            q = sc.get("quality")
            if q is None:
                q = sc.get("overall")
            if q is None:
                sub = sc.get("sub_scores")
                if isinstance(sub, dict):
                    q = sub.get("overall")
            if q is not None:
                try:
                    qf = float(q)
                    scored += 1
                    qual_sum += qf
                    if qf >= 90:
                        qual_pass += 1
                except (TypeError, ValueError):
                    pass
            ca = a.created_at
            if ca is not None:
                if ca.tzinfo is None:
                    ca = ca.replace(tzinfo=timezone.utc)
                if ca >= cutoff:
                    in_range_created += 1
                dkey = ca.date().isoformat()
                per_day[dkey] = per_day.get(dkey, 0) + 1
                if sent == "live":
                    pa = a.published_at or a.created_at
                    if pa is not None:
                        if pa.tzinfo is None:
                            pa = pa.replace(tzinfo=timezone.utc)
                        if pa >= cutoff:
                            in_range_published += 1
            if a.site_id not in slug_by_id:
                row = s.get(Site, a.site_id)
                slug_by_id[a.site_id] = row.slug if row else ""
            sl = slug_by_id[a.site_id]
            site_row = per_site.setdefault(sl, {
                "slug": sl, "articles": 0, "published": 0, "approved": 0, "review": 0,
                "wp_drafts": 0, "not_sent": 0, "quality_sum": 0.0, "scored": 0, "words": 0,
            })
            site_row["articles"] += 1
            site_row["words"] += wc
            if sent:
                site_row[{"live": "published", "draft": "wp_drafts", "failed": "not_sent"}[sent]] += 1
            if a.status == "approved":
                site_row["approved"] += 1
            if a.status in ("generated", "needs_review", "drafted"):      # the console's Review queue
                site_row["review"] += 1
            if q is not None:
                try:
                    site_row["quality_sum"] += float(q)
                    site_row["scored"] += 1
                except (TypeError, ValueError):
                    pass
        for sl, sr in per_site.items():
            sr["quality_avg"] = round(sr["quality_sum"] / sr["scored"], 1) \
                if sr["scored"] else None
            del sr["quality_sum"]
        # cost ledger aggregates
        cost_base = select(func.coalesce(func.sum(CostLedger.amount_usd), 0.0)).where(
            CostLedger.kind != "total"
        )
        if scoped_site:
            ids_sub = select(Article.id).where(Article.site_id == scoped_site.id)
            cost_base = cost_base.where(
                (CostLedger.site_id == scoped_site.id)
                | (CostLedger.article_id.in_(ids_sub))
            )
        cost_total = float(s.scalar(cost_base) or 0.0)
        # per-kind split
        kind_rows = s.execute(
            select(CostLedger.kind, func.coalesce(func.sum(CostLedger.amount_usd), 0.0))
            .where(CostLedger.kind != "total")
            .group_by(CostLedger.kind)
        ).all()
        kind_totals = {k: float(v or 0.0) for k, v in kind_rows}
        if scoped_site:
            kind_rows = s.execute(
                select(CostLedger.kind, func.coalesce(func.sum(CostLedger.amount_usd), 0.0))
                .where(CostLedger.kind != "total")
                .where((CostLedger.site_id == scoped_site.id)
                       | (CostLedger.article_id.in_(ids_sub)))
                .group_by(CostLedger.kind)
            ).all()
            kind_totals = {k: float(v or 0.0) for k, v in kind_rows}
        # per-day series (sorted)
        series = [{"date": d, "created": per_day[d]} for d in sorted(per_day)]
        # keep only the last `since_days` entries
        series = series[-since_days:]
        return {
            "site_slug": (site_slug or "").strip(),
            "range_days": since_days,
            "total": len(rows),
            "by_status": by_status,
            "by_delivery": by_delivery,
            "scored": scored,
            "avg_quality": round(qual_sum / scored, 1) if scored else None,
            "quality_pass_rate": round(100.0 * qual_pass / scored, 1) if scored else None,
            "words_total": words_total,
            "in_range": {"created": in_range_created,
                         "published": in_range_published},
            "cost": {"total_usd": round(cost_total, 4),
                     "per_kind": kind_totals,
                     "per_1k_words_usd": round(cost_total / (words_total / 1000.0), 4)
                     if words_total else None},
            "published_per_day": series,
            "sites": list(per_site.values()),
        }
    finally:
        s.close()



def list_queue(site_slug: str, status: str = "", limit: int = 100) -> dict:
    """Read-only keyword-ledger view for the operator console (parity §B1).

    Returns the ledger rows (newest first) plus per-status counts, so one
    call covers both the queue screen and the dashboard counters. Read-only:
    claiming stays an explicit action (get_brief / submit_article)."""
    init_db()
    limit = _clamp_limit(limit, 100)
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        if site is None:
            return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")
        counts: dict[str, int] = {}
        for st, n in s.execute(
            select(KeywordLedger.status, func.count())
            .where(KeywordLedger.site_id == site.id)
            .group_by(KeywordLedger.status)
        ):
            counts[st or ""] = n
        q = select(KeywordLedger).where(KeywordLedger.site_id == site.id)
        if (status or "").strip():
            q = q.where(KeywordLedger.status == status.strip())
        rows = s.execute(q.order_by(KeywordLedger.id.desc()).limit(limit)).scalars()
        queue = [
            {"id": r.id, "keyword": r.keyword, "status": r.status,
             "intent": r.intent, "volume": r.volume, "difficulty": r.difficulty,
             "priority_score": r.priority_score,
             "subject": keyword_evidence.as_dict(r.research_snapshot).get("subject", ""),
             "pinned": bool(keyword_evidence.as_dict(r.research_snapshot).get("pinned")),
             "evidence": keyword_evidence.summary(r.research_snapshot),
             "decision": keyword_evidence.evidence_of(r.research_snapshot).get("decision"),
             "added_at": _iso(r.added_at)}
            for r in rows
        ]
        return {"site": site.slug, "counts": counts, "queue": queue,
                "count": len(queue)}
    finally:
        s.close()



def get_brief(site_slug: str) -> dict:
    """§5.16 — briefs pull ONLY from approved/queued rows, highest priority first."""
    init_db()
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        if site is None:
            return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")
        rows = briefable_rows(s, site.id, limit=1)
        if not rows:
            return {"status": "empty",
                    "hint": "no approved/queued keywords — approve a ledger row first (§5.16)"}
        r = rows[0]
        return {"keyword": r.keyword, "intent": r.intent, "volume": r.volume,
                "difficulty": r.difficulty, "priority_score": r.priority_score,
                "intent_value": INTENT_VALUE.get((r.intent or "").lower(), 1.0),
                "research_snapshot": r.research_snapshot,
                "ledger_id": r.id, "status": r.status}
    finally:
        s.close()



def list_research(site_slug: str, status: str = "", limit: int = 100) -> dict:
    """Read-only research_data view for the console (Sheets parity).

    One row per keyword carrying the research worksheet's columns:
    subject, intent, volume, difficulty, content summary, primary/secondary
    keywords, and Generated (= a brief exists in the snapshot)."""
    init_db()
    limit = _clamp_limit(limit, 100)
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        if site is None:
            return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")
        q = select(KeywordLedger).where(KeywordLedger.site_id == site.id)
        if (status or "").strip():
            q = q.where(KeywordLedger.status == status.strip())
        rows = s.execute(q.order_by(KeywordLedger.id.desc()).limit(limit)).scalars()
        research = []
        for r in rows:
            snap = r.research_snapshot or {}
            research.append({
                "id": r.id, "keyword": r.keyword, "status": r.status,
                "intent": r.intent, "volume": r.volume, "difficulty": r.difficulty,
                "subject": snap.get("subject", ""),
                "summary": snap.get("summary", ""),
                "primary_keyword": snap.get("primary_keyword", ""),
                "secondary_keywords": snap.get("secondary_keywords", ""),
                "generated": bool(snap.get("brief")),
                "added_at": _iso(r.added_at),
            })
        return {"site": site.slug, "research": research, "count": len(research)}
    finally:
        s.close()



def _typed_brief(art: ArticleModel) -> dict:
    """An article that waits to be written, in the shape of a `list_briefs` row."""
    meta = art.meta if isinstance(art.meta, dict) else {}
    brief = meta.get("brief") if isinstance(meta.get("brief"), dict) else {}

    def text(value: Any, sep: str = "\n") -> str:
        if isinstance(value, (list, tuple)):
            parts = [(v.get("question") or v.get("url") or v.get("title") or "") if isinstance(v, dict) else v
                     for v in value]
            return sep.join(str(p).strip() for p in parts if str(p or "").strip())
        return str(value or "").strip()

    return {"id": art.keyword_id or -art.id, "article_id": art.id,
            "keyword": str(meta.get("keyword") or brief.get("keyword") or art.title or "").strip(),
            "status": art.status, "intent": "",
            "brief": text(brief.get("operator_brief") or brief.get("source_transcript") or brief.get("outline")),
            "faqs": text(brief.get("faqs")), "sources": text(brief.get("sources")),
            "summary": text(brief.get("title") or art.title),
            "secondary_keywords": text(brief.get("secondary_keywords"), ", ")}



def list_briefs(site_slug: str, limit: int = 100) -> dict:
    """The site's briefs for the console, newest first; the limit applies after the filter.

    Two kinds: briefs typed or pasted under New article that are still waiting to be written (these carry an
    `article_id`), then the ones the pipeline wrote from a keyword's research (the content_briefs worksheet shape:
    brief content, FAQs, sources, summary, secondary keywords)."""
    init_db()
    limit = _clamp_limit(limit, 100)
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        if site is None:
            return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")
        # Over-fetch: the brief lives in JSON, so the filter runs in Python.
        rows = s.execute(
            select(KeywordLedger).where(KeywordLedger.site_id == site.id)
            .order_by(KeywordLedger.id.desc()).limit(max(100, limit * 5))
        ).scalars()
        rows = list(rows)
        researched = {r.id for r in rows if (r.research_snapshot or {}).get("brief")}
        briefs = [b for b in (_typed_brief(a) for a in s.execute(
            select(Article).where(Article.site_id == site.id, Article.status == "briefed")
            .options(defer(ArticleModel.content_md)).order_by(Article.id.desc()).limit(limit)).scalars())
            if b["brief"] or b["id"] not in researched]
        typed_for = {b["id"] for b in briefs}
        for r in rows:
            snap = r.research_snapshot or {}
            if not snap.get("brief") or r.id in typed_for:
                continue
            if len(briefs) >= limit:
                break
            briefs.append({
                "id": r.id, "keyword": r.keyword, "status": r.status,
                "intent": r.intent,
                "brief": snap.get("brief", ""),
                "faqs": snap.get("faqs", ""),
                "sources": snap.get("sources", ""),
                "summary": snap.get("summary", ""),
                "secondary_keywords": snap.get("secondary_keywords", ""),
            })
        return {"site": site.slug, "briefs": briefs, "count": len(briefs)}
    finally:
        s.close()



def get_article(article_id: int, include_content: bool = False) -> dict:
    init_db()
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is None:
            return _err(f"article {article_id} not found", "run generate_article first")
        # Normalize the stored score shape so the console's detail page and
        # the list endpoint agree (UX-03): the DB stores either
        # {"quality": N} (legacy) or {"overall": N, "sub_scores": {...}}
        # (eval-gated runs). Expose both keys plus a resolved `overall`.
        raw_scores = article_scores(art)
        normalized = dict(raw_scores)
        if "overall" not in normalized and "quality" in normalized:
            normalized["overall"] = normalized["quality"]
        if "quality" not in normalized and "overall" in normalized:
            normalized["quality"] = normalized["overall"]
        sub = normalized.get("sub_scores")
        if not isinstance(sub, dict):
            sub = {}
            normalized["sub_scores"] = sub
        # flatten sub_scores onto the top level so the console's per-subscore
        # reads (accuracy, depth, seo, voice, originality, citability) work
        for k, v in sub.items():
            normalized.setdefault(k, v)
        data: dict[str, Any] = {"id": art.id, "site_id": art.site_id, "title": art.title,
                                "slug": _resolve_slug(art), "status": art.status,
                                "scores": normalized,
                                "raw_scores": raw_scores,
                                "review": review_of(art),
                                "handover": handover_of(art),
                                "cost_usd": _cost_map(s, [art.id]).get(art.id, 0.0),
                                "keyword_id": art.keyword_id,
                                "word_count": len((art.content_md or "").split())
                                if (art.content_md or "").strip() else 0}
        if include_content:
            from sdk.service_delivery import delivery_view
            data["delivery"] = delivery_view(art)
            meta = art.meta or {}
            brief = meta.get("brief") if isinstance(meta.get("brief"), dict) else {}
            slug = _resolve_slug(art)
            base = ((art.site.base_url if art.site else "") or "").strip().rstrip("/")
            url = f"{base}/{slug}" if base else ""
            payload = custom_site.build_delivery_payload(
                title=art.title or slug,
                markdown=art.content_md or "",
                meta_description=str(brief.get("description") or meta.get("summary") or ""),
                slug=slug,
                url=url,
                faqs=_parse_faqs(meta.get("faqs") or brief.get("faqs")),
                date_published=_iso(art.published_at or art.created_at),
                date_modified=_modified_iso(art),
                schema_extra=_schema_extra(art, meta, brief),
                focus_keyword=_focus_keyphrase(meta, brief),
                # An operator PATCH of meta.tldr (SEO tab) wins over the
                # TL;DR block parsed from the markdown by build_delivery_payload.
                tldr=str(meta.get("tldr") or ""),
                meta_title=str(brief.get("meta_title") or ""),
                canonical=url,
                featured_image=_featured_image_ref(meta),
            )
            data.update(payload)
            data["slug"] = slug
            data["meta"] = meta
        return data
    finally:
        s.close()



def _first_text(s, art: ArticleModel, meta: dict, content_md: str, via: str) -> dict:
    """Text pasted into an article that had none. It becomes a draft like any other and is measured like one; before, it
    stayed 'briefed' with no checks saved, so approval had nothing to hold it to. The blocks are the ones it has."""
    if art.status == "briefed":
        art.status = "drafted"
        if art.keyword_id:
            row = s.get(KeywordLedger, art.keyword_id)
            if row is not None and row.status in ("researched", "approved", "queued", "briefed"):
                row.status = "drafted"
    if isinstance(meta.get("generation"), dict) and meta["generation"].get("checks"):
        return meta
    shape = structure.used_by(content_md)
    brief = dict(meta["brief"]) if isinstance(meta.get("brief"), dict) else {}
    brief = apply_site_content_settings({**brief, "structure": shape, "faq_required": False, "site_base_url": str(
        brief.get("site_base_url") or (art.site.base_url if art.site is not None else "") or "")}, art.site)
    checks = _content_checks(content=content_md, title=str(art.title or ""), summary=str(meta.get("summary") or ""),
                             faqs=_parse_faqs(meta.get("faqs")), brief=brief)
    return {**meta, "generation": {"generated_at": datetime.now(timezone.utc).isoformat(), "pasted": True, "written_by": via,
                                   "structure": shape, "checks": checks}}


def update_content(article_id: int, content_md: str, note: str = "",
                   via: str = "api") -> dict:
    """Operator edit of an article's markdown (console PATCH /articles/{id}/content).

    - Every edit is appended to `meta["edit_log"]` and audit-logged.
    - An `approved` article is reopened to `generated` so the approve gate
      runs again on the edited text; a `published` one keeps its status
      (the live post changes on the next refresh).
    - The draft checks (length, links, summary...) are measured again on the
      new text. The evaluator's scores are not: rewriting is the path for a
      full re-score."""
    init_db()
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is None:
            return _err(f"article {article_id} not found", "run generate_article first")
        if not (content_md or "").strip():
            return _err("content_md is empty", "send the full replacement markdown")
        reopened = art.status == "approved"
        previous_md = art.content_md or ""
        art.content_md = content_md
        if reopened:
            art.status = "generated"
        from lib import freshness
        meta = freshness.bump_modified(art.meta or {}, previous_md, content_md)
        if not previous_md.strip():
            meta = _first_text(s, art, meta, content_md, via)
        meta = recheck_draft(meta, content=content_md, title=str(art.title or ""),
                             site_base_url=(art.site.base_url if art.site is not None else "") or "")
        meta["edit_log"] = [
            *(meta.get("edit_log") or []),
            {"at": datetime.now(timezone.utc).isoformat(), "note": note, "via": via},
        ]
        art.meta = meta  # assign-before-commit (JSON in-place mutation fix)
        s.add(AuditLog(article_id=art.id, site_id=art.site_id,
                       action="article.edit",
                       payload={"note": note, "via": via,
                                "reopened": reopened,
                                "chars": len(content_md)}))
        s.commit()
        return {"id": art.id, "status": art.status, "reopened": reopened,
                "edits": len(meta["edit_log"]), "event": "article.edited"}
    finally:
        s.close()



def patch_article_meta(article_id: int, fields: dict[str, str]) -> dict:
    """Operator PATCH of allowed meta fields (title / slug / focus_keyword / summary / tldr).

    - Only allowlisted keys are applied; every other meta key stays untouched.
    - Every edit is appended to ``meta["edit_log"]`` and audit-logged.
    - An ``approved`` article is reopened to ``generated`` so the approve gate
      can re-run on the new fields; a ``published`` article keeps its status
      (the live post changes on the next refresh).
    - Returns the updated article dict (same shape as ``get_article`` without
      ``include_content=True``).
    """
    init_db()
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is None:
            return _err(f"article {article_id} not found", "run list_articles first")
        if not isinstance(fields, dict) or not fields:
            return _err("no allowlisted fields supplied (fields dict is empty)", "send at least one of title,slug,focus_keyword,summary,tldr,faqs")
        too_long = [k for k, limit in _META_FIELD_LIMITS.items()
                    if k in fields and len(str(fields[k] if fields[k] is not None else "")) > limit]
        if too_long:
            return _err(f"invalid value: {', '.join(too_long)} too long "
                        f"(max {', '.join(f'{k}={_META_FIELD_LIMITS[k]}' for k in too_long)} chars)",
                        "shorten the field and retry")
        meta = dict(art.meta) if isinstance(art.meta, dict) else {}
        brief = meta.get("brief") if isinstance(meta.get("brief"), dict) else {}
        changed: list[str] = []
        # --- title ---
        if "title" in fields and str(fields["title"]).strip():
            art.title = str(fields["title"]).strip()
            changed.append("title")
        # --- slug ---
        if "slug" in fields and str(fields["slug"]).strip():
            art.slug = str(fields["slug"]).strip()
            changed.append("slug")
        # --- focus_keyword (stored as brief.keyword — what the page writes for) ---
        if "focus_keyword" in fields and str(fields["focus_keyword"]).strip():
            brief["keyword"] = str(fields["focus_keyword"]).strip()
            meta["brief"] = brief
            meta["keyword"] = brief["keyword"]            # the checks and rewrites read this one first
            changed.append("focus_keyword")
        # --- summary ---
        if "summary" in fields and str(fields["summary"]).strip():
            meta["summary"] = str(fields["summary"]).strip()
            changed.append("summary")
        # --- tldr ---
        if "tldr" in fields and str(fields["tldr"]).strip():
            meta["tldr"] = str(fields["tldr"]).strip()
            changed.append("tldr")
        # --- faqs (the whole list; a pair emptied on both sides is removed) ---
        if fields.get("faqs") is not None:
            pairs = [{"question": str(f.get("question") or "").strip(), "answer": str(f.get("answer") or "").strip()}
                     for f in fields["faqs"] if isinstance(f, dict)]
            if any(bool(p["question"]) != bool(p["answer"]) for p in pairs):
                return _err("invalid value: every question needs an answer", "fill in both, or empty both to remove it")
            pairs = [p for p in pairs if p["question"]]
            meta["faqs"] = pairs
            if not pairs and brief.pop("faqs", None) is not None:      # or the brief's list would come back
                meta["brief"] = brief
            changed.append("faqs")
        if not changed:
            return _err("no allowlisted fields supplied or all empty",
                        "send at least one of title,slug,focus_keyword,summary,tldr")
        meta = recheck_draft(meta, content=art.content_md or "", title=str(art.title or ""),
                             site_base_url=(art.site.base_url if art.site is not None else "") or "")
        # --- edit_log (mirrors update_content pattern) ---
        meta["edit_log"] = [*(meta.get("edit_log") or []), {
            "at": datetime.now(timezone.utc).isoformat(),
            "note": "meta edit via PATCH /sdk/v1/articles/{id}/meta",
            "via": "api",
            "fields": changed,
        }]
        # --- reopen approved (mirrors update_content); published keeps status ---
        reopened = art.status == "approved"
        if reopened:
            art.status = "generated"
        art.meta = meta  # assign-before-commit (JSON in-place mutation fix)
        s.add(AuditLog(article_id=art.id, site_id=art.site_id,
                       action="article.meta_edit",
                       payload={"via": "api", "fields": changed,
                                "reopened": reopened}))
        s.commit()
        # --- return updated article dict (same shape as get_article w/o content) ---
        data: dict[str, Any] = {"id": art.id, "site_id": art.site_id,
                                "title": art.title, "slug": _resolve_slug(art),
                                "status": art.status,
                                "scores": article_scores(art),
                                "cost_usd": _cost_map(s, [art.id]).get(art.id, 0.0),
                                "keyword_id": art.keyword_id,
                                "meta": meta}
        return data
    finally:
        s.close()
