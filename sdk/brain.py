"""Brain notes and review feedback (ENG-22: split out of sdk/service.py).

The first-hand voice notes / coverage entries the writer is grounded in, plus the approval-feedback log the
feedback miner reads. sdk.service re-exports every public name here, so REST, MCP, tools and tests that use
`service.get_brain_notes` etc. keep working unchanged (and monkeypatching them on sdk.service still works for
callers that go through the service module).
"""
from __future__ import annotations

from sqlalchemy import select

from lib.db import Article, Article as ArticleModel, BrainEntry, ReviewFeedback, get_session, init_db


# Shared service helpers, resolved at call time so importing this module first never creates an import cycle.
def _err(*a, **kw):
    from sdk.service import _err as f
    return f(*a, **kw)


def _iso(*a, **kw):
    from sdk.service import _iso as f
    return f(*a, **kw)


def _scope_site(*a, **kw):
    from sdk.service import _scope_site as f
    return f(*a, **kw)


def _clamp_limit(*a, **kw):
    from sdk.service import _clamp_limit as f
    return f(*a, **kw)


def _brain_entry_to_dict(e):
    return {
        "id": e.id, "site_id": e.site_id, "kind": e.kind, "title": e.title,
        "tags": list(e.tags or []), "content": e.content, "source": e.source,
        "article_id": e.article_id,
        "created_at": _iso(e.created_at), "updated_at": _iso(e.updated_at),
    }


def list_brain_entries(site_slug="", kind=""):
    init_db()
    s = get_session()
    try:
        site, bad = _scope_site(s, site_slug, require_in_shared=True)
        if bad:
            return bad
        q = select(BrainEntry)
        if site is not None:
            q = q.where(BrainEntry.site_id == site.id)
        if kind:
            q = q.where(BrainEntry.kind == kind.strip())
        rows = s.execute(q.order_by(BrainEntry.created_at.desc())).scalars().all()
        return {"entries": [_brain_entry_to_dict(e) for e in rows], "count": len(rows)}
    finally:
        s.close()


def get_brain_entry(entry_id):
    init_db()
    s = get_session()
    try:
        e = s.get(BrainEntry, entry_id)
        if e is None:
            return _err("brain entry %d not found" % entry_id)
        return _brain_entry_to_dict(e)
    finally:
        s.close()


def create_brain_entry(site_slug="", kind="voice", title="", tags=None, content="",
                       article_id=None, source="manual"):
    init_db()
    s = get_session()
    try:
        site, bad = _scope_site(s, site_slug, require_in_shared=True)
        if bad:
            return bad   # a typo'd slug used to create a site-less entry visible to EVERY site
        if not (title or "").strip():
            return _err("title is required", "pass a title for the brain entry")
        e = BrainEntry(site_id=site.id if site else None,
                       kind=(kind or "voice").strip(), title=title.strip(),
                       tags=list(tags or []), content=content or "",
                       source=source or "manual", article_id=article_id)
        s.add(e)
        s.commit()
        s.refresh(e)
        return _brain_entry_to_dict(e)
    finally:
        s.close()


def update_brain_entry(entry_id, title=None, tags=None, content=None, kind=None):
    init_db()
    s = get_session()
    try:
        e = s.get(BrainEntry, entry_id)
        if e is None:
            return _err("brain entry %d not found" % entry_id)
        if title is not None:
            e.title = title.strip() or e.title
        if tags is not None:
            e.tags = list(tags)
        if content is not None:
            e.content = content
        if kind is not None and kind.strip():
            e.kind = kind.strip()
        s.commit()
        s.refresh(e)
        return _brain_entry_to_dict(e)
    finally:
        s.close()


def delete_brain_entry(entry_id):
    init_db()
    s = get_session()
    try:
        e = s.get(BrainEntry, entry_id)
        if e is None:
            return _err("brain entry %d not found" % entry_id)
        s.delete(e)
        s.commit()
        return {"deleted": entry_id}
    finally:
        s.close()


def get_brain_notes(topic="", site_slug=""):
    """Brain notes for a topic. These are injected into the writer's prompt, so on an engine that
    serves several sites they must come ONLY from that site: the site-less ("global") rows and the
    repo's brain/*.md files belong to the operator's own site and are not shared with tenants
    (plan ENG-08 -- one tenant's first-hand stories used to surface in another tenant's draft)."""
    from lib.site_env import is_shared_mode
    shared = is_shared_mode()
    init_db()
    s = get_session()
    try:
        site, bad = _scope_site(s, site_slug, require_in_shared=True)
        if bad:
            return bad
        q = select(BrainEntry)
        if site is not None:
            cond = BrainEntry.site_id == site.id
            q = q.where(cond if shared else (cond | BrainEntry.site_id.is_(None)))
        rows = s.execute(q).scalars().all()
        db_entries = [{"title": e.title, "tags": list(e.tags or []),
                       "content": e.content, "kind": e.kind} for e in rows]
    finally:
        s.close()

    file_entries = []
    try:
        from pathlib import Path
        brain_dir = Path(__file__).resolve().parents[1] / "brain"
        if brain_dir.is_dir() and not shared:
            for pp in sorted(brain_dir.glob("*.md")):
                if pp.name == "README.md" or pp.name.startswith("_"):
                    continue
                try:
                    text = pp.read_text(encoding="utf-8")
                except Exception:
                    continue
                title = ""
                tags = []
                for line in text.splitlines()[:12]:
                    sl = line.strip()
                    if sl.startswith("# ") and not title:
                        title = sl[2:].strip()
                    if sl.lower().startswith("tags:"):
                        tags = [t.strip() for t in sl[5:].split(",") if t.strip()]
                # coverage-*.md are auto-logged records of what was published, NOT first-hand voice
                # (brain/README.md); labelling them "voice" handed them to the writer as the owner's stories.
                file_entries.append({"title": title or pp.stem, "tags": tags,
                                    "content": text,
                                    "kind": "coverage" if pp.name.startswith("coverage-") else "voice",
                                    "source_file": pp.name})
    except Exception:
        pass

    seen = {e["title"] for e in db_entries}
    for fe in file_entries:
        if fe["title"] not in seen:
            db_entries.append(fe)
            seen.add(fe["title"])

    topic_l = (topic or "").lower()
    matched = []
    for e in db_entries:
        haystack = " ".join([e["title"]] + (e.get("tags") or []) + [e.get("content", "")[:200]]).lower()
        if not topic_l or any(w in haystack for w in topic_l.split() if len(w) > 3):
            matched.append(e)
    matched.sort(key=lambda e: 0 if e.get("kind") == "voice" else 1)
    combined = "\n\n---\n\n".join(
        "# %s\nTags: %s\n\n%s" % (e["title"], ", ".join(e.get("tags") or []), e["content"])
        for e in matched
    )
    return {"topic": topic, "matches": len(matched), "entries": matched, "text": combined}


def log_coverage(article_id):
    init_db()
    s = get_session()
    try:
        art = s.get(Article, article_id) if False else s.get(ArticleModel, article_id)
        if art is None:
            return _err("article %d not found" % article_id)
        if art.status not in ("approved", "published"):
            return _err("article %d is %r - coverage only for approved/published" % (article_id, art.status))
        title = art.title or ("#%d" % art.id)
        tags = [w.lower() for w in (title or "").split() if len(w) > 3][:8]
        summary = str((art.meta or {}).get("summary") or "")
        sc = (art.meta or {}).get("scores")
        score = sc.get("quality") if isinstance(sc, dict) else None
        content = ("Auto-logged coverage record (not personal voice).\n"
                   "Approved: %s\nQuality score: %s\nSummary: %s\n"
                   % (__import__("datetime").datetime.now(__import__("datetime").timezone.utc).date().isoformat(),
                      score, summary))
        e = BrainEntry(site_id=art.site_id, kind="coverage", title=title,
                       tags=tags, content=content, source="auto_coverage",
                       article_id=art.id)
        s.add(e)
        s.commit()
        s.refresh(e)
        return _brain_entry_to_dict(e)
    finally:
        s.close()


def mine_feedback(site_slug="", min_rows=5):
    init_db()
    s = get_session()
    try:
        site, bad = _scope_site(s, site_slug, require_in_shared=True)
        if bad:
            return bad
        q = select(ReviewFeedback)
        if site is not None:
            q = q.where(ReviewFeedback.site_id == site.id)
        rows = s.execute(q.order_by(ReviewFeedback.decided_at.desc())).scalars().all()
        if len(rows) < min_rows:
            return {"status": "insufficient_data", "rows": len(rows),
                    "min_rows": min_rows,
                    "message": "need more approve/reject decisions before mining"}
        rejected = [r for r in rows if r.status in ("rejected", "needs_review")]
        approved = [r for r in rows if r.status == "approved"]
        proposals = []
        if rejected:
            from collections import Counter
            words = Counter()
            for r in rejected:
                for w in (r.notes or "").lower().split():
                    if len(w) > 4:
                        words[w] += 1
            top = [w for w, n in words.most_common(5) if n >= 2]
            if top:
                proposals.append({"kind": "voice", "title": "Recurring rejection themes",
                                 "tags": top,
                                 "content": ("Candidate (operator must author the real entry):\n"
                                             "Rejection notes most often mention: " + ", ".join(top) +
                                             ". Based on %d rejected rows." % len(rejected))})
        proposals.append({"kind": "coverage", "title": "Approval summary",
                          "tags": ["approval", "stats"],
                          "content": "Approved: %d, rejected/needs_review: %d (of %d total)."
                                     % (len(approved), len(rejected), len(rows))})
        return {"status": "ok", "rows_scanned": len(rows),
                "approved": len(approved), "rejected": len(rejected),
                "proposals": proposals,
                "note": "proposals only - nothing is written to brain_entries automatically"}
    finally:
        s.close()


def list_review_feedback(site_slug="", limit=100):
    init_db()
    limit = _clamp_limit(limit, 100)
    s = get_session()
    try:
        site, bad = _scope_site(s, site_slug, require_in_shared=True)
        if bad:
            return bad
        q = select(ReviewFeedback)
        if site is not None:
            q = q.where(ReviewFeedback.site_id == site.id)
        rows = s.execute(q.order_by(ReviewFeedback.decided_at.desc()).limit(limit)).scalars().all()
        return {"items": [{"id": r.id, "site_id": r.site_id, "article_id": r.article_id,
                           "title": r.title, "status": r.status, "score": r.score,
                           "summary": r.summary, "notes": r.notes,
                           "decided_by": r.decided_by, "decided_at": _iso(r.decided_at)}
                          for r in rows], "count": len(rows)}
    finally:
        s.close()
