"""Approval gate and site content-settings operations (ENG-22: split out of sdk/service.py)."""
from __future__ import annotations

import json
import os
from typing import Any

from sqlalchemy import select

from lib import keyword_evidence, quality_gate, source_material
from lib.db import Article, Article as ArticleModel, AuditLog, KeywordLedger, ReviewFeedback, get_session, init_db

from sdk.service_core import _err, _focus_keyphrase, _int_setting, _svc, logger, recheck_draft


def gate_enforced() -> bool:
    """QUALITY_GATE_ENFORCE=off turns the approval gate into report-only (still assessed,
    recorded and audited, never refused). Default: enforced."""
    return os.environ.get("QUALITY_GATE_ENFORCE", "1").strip().lower() not in ("0", "off", "false", "no")



def _snapshot(s, art: ArticleModel) -> Any:
    kw = s.get(KeywordLedger, art.keyword_id) if art.keyword_id else None
    return kw.research_snapshot if kw is not None else None


def _material(s, art: ArticleModel) -> list[dict]:
    """Transcripts, pages and results on file for this article or its topic."""
    return source_material.collect(art.meta or {}, _snapshot(s, art))


def _research_corpus(s, art: ArticleModel) -> list[str]:
    """Text the fact-check may ground claims in: the keyword's stored research, the brief, the owner's own transcript
    and saved pages. Search volumes and other people's transcripts are left out: they prove nothing. Empty when no
    research was stored (the gate then warns instead of blocking)."""
    parts: list[str] = []

    def _add(v: Any) -> None:
        if v in (None, "", [], {}):
            return
        parts.append(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str))

    _add(keyword_evidence.writer_text(_snapshot(s, art)))
    meta = art.meta or {}
    for key in ("research", "research_excerpts"):
        _add(meta.get(key))
    brief = meta.get("brief")
    _add(source_material.brief_facts(brief) if isinstance(brief, dict) else brief)
    parts += source_material.fact_text(_material(s, art))
    return [p for p in parts if p.strip()]



def apply_site_content_settings(brief: dict, site) -> dict:
    """Copy the site's Content settings (Settings > Content in the console) into the generation brief, so they
    are READ instead of only saved (CON-05): `min_words` -> the word floor, `generate_faqs=false` -> FAQs optional,
    `brand_voice_prompt` -> extra voice instructions. A value already on the brief wins (a per-article override)."""
    content = ((getattr(site, "settings", None) or {}).get("content")) if site is not None else None
    if not isinstance(content, dict):
        return brief
    out = dict(brief)
    mw = _int_setting(content.get("min_words"), default=0, lo=0, hi=10000)
    if mw and "min_words" not in out:
        out["min_words"] = mw
    if content.get("generate_faqs") is False and "faq_required" not in out:
        out["faq_required"] = False
    voice = str(content.get("brand_voice_prompt") or "").strip()
    if voice and "brand_voice_prompt" not in out:
        out["brand_voice_prompt"] = voice[:4000]
    return out



def _sibling_articles(s, art: ArticleModel, limit: int = 300) -> list[tuple]:
    """(id, title, markdown) of the SAME site's other articles that have content - what a draft is compared
    with for near-duplicate detection. Same site only: another tenant's articles are not ours to read."""
    rows = s.execute(
        select(ArticleModel.id, ArticleModel.title, ArticleModel.content_md)
        .where(ArticleModel.site_id == art.site_id, ArticleModel.id != art.id,
               ArticleModel.content_md.is_not(None), ArticleModel.status != "rejected")
        .order_by(ArticleModel.id.desc()).limit(limit)
    ).all()
    return [(r[0], r[1] or "", r[2] or "") for r in rows if (r[2] or "").strip()]



def _link_structure(s, art: ArticleModel) -> dict | None:
    """SEO-13: the article's place in its site's live internal-link graph (advisory gate input). None on any error -
    structure advice must never break an approval."""
    try:
        from lib import linkguard
        rows = s.execute(
            select(ArticleModel.slug, ArticleModel.title, ArticleModel.content_md)
            .where(ArticleModel.site_id == art.site_id, ArticleModel.id != art.id,
                   ArticleModel.status == "published")
            .order_by(ArticleModel.published_at.desc().nullslast(), ArticleModel.id.desc()).limit(500)).all()
        site = art.site
        settings = dict(getattr(site, "settings", None) or {})
        base = ((getattr(site, "base_url", "") or "").rstrip("/"))
        siblings = [(f"/blog/{slug}", title or "", md or "") for slug, title, md in rows if slug]
        meta = art.meta or {}
        brief = meta.get("brief") if isinstance(meta.get("brief"), dict) else {}
        role = str(meta.get("page_role") or brief.get("page_role") or "").strip()
        money: list[str] = []
        if role:
            try:
                from lib.brand_dna import load_profile
                money = [str(o.get("url") or "") for o in (load_profile(s, art.site_id) or {}).get("offers") or []
                         if isinstance(o, dict) and o.get("url")]
            except Exception:  # noqa: BLE001
                money = []
        page_size = _int_setting((settings.get("content") or {}).get("blog_index_page_size")
                                 if isinstance(settings.get("content"), dict) else None, default=10, lo=1, hi=100)
        return linkguard.assess_structure(
            f"/blog/{art.slug}" if art.slug else "", art.content_md or "", siblings, base_url=base,
            role=role, money_targets=money, page_size=page_size, published=art.status == "published")
    except Exception as exc:  # noqa: BLE001
        logger.debug("link structure skipped for article %s: %s", getattr(art, "id", "?"), exc)
        return None



def _measured_again(art: ArticleModel) -> dict:
    """The article's meta with the draft checks that FAILED at writing time measured again on today's text and rules.
    One that passed then is left alone: this only ever clears."""
    meta = art.meta or {}
    generation = meta.get("generation") if isinstance(meta.get("generation"), dict) else {}
    stored = generation.get("checks") if isinstance(generation.get("checks"), dict) else {}
    if all(c.get("pass") for c in stored.values() if isinstance(c, dict)):
        return meta
    fresh = recheck_draft(meta, content=art.content_md or "", title=str(art.title or ""),
                          site_base_url=str((art.site.base_url if art.site else "") or ""))["generation"]["checks"]
    checks = {name: old if not isinstance(old, dict) or old.get("pass") or not fresh[name].get("pass") else fresh[name]
              for name, old in stored.items()}
    return {**meta, "generation": {**generation, "checks": checks}}



def _assess_gate(s, art: ArticleModel, check_links: bool | None = None) -> dict:
    meta = _measured_again(art)
    brief = meta.get("brief") if isinstance(meta.get("brief"), dict) else {}
    return quality_gate.assess(
        content_md=art.content_md or "",
        meta=meta,
        title=str(art.title or ""),
        keyword=_focus_keyphrase(meta, brief),
        source_excerpts=_research_corpus(s, art),
        faqs=meta.get("faqs"),
        check_links=check_links,
        siblings=_sibling_articles(s, art),
        structure=_link_structure(s, art),
        experience=_experience(s, art),
        material=_material(s, art),
        serp_gaps=_serp_gaps(art),
        voice_profile=_voice_profile(s, art),
        base_url=str((art.site.base_url if art.site else "") or ""),
        rules=_content_rules_ctx(s, art),
    )



def _serp_gaps(art: ArticleModel) -> list:
    from lib import serp_coverage
    return serp_coverage.gaps_for(art.meta or {})



def _voice_profile(s, art: ArticleModel) -> dict | None:
    """The site's distilled brand voice (signature / banned phrases), if one was saved; None otherwise."""
    try:
        from lib import brand_dna
        profile = brand_dna.load_profile(s, art.site_id)
        return profile if (profile.get("signature_phrases") or profile.get("banned_phrases")) else None
    except Exception:  # noqa: BLE001 - no profile = generic-voice check only
        return None



def site_offers(s, site) -> list[dict]:
    """[{name, url}] the site sells: Settings > Content first, then the brand profile. One per address."""
    if site is None:
        return []
    listed = list((getattr(site, "settings", None) or {}).get("offers") or [])
    try:
        from lib.brand_dna import load_profile
        listed += list((load_profile(s, site.id) or {}).get("offers") or [])
    except Exception:  # noqa: BLE001 - no readable profile = only the settings list
        pass
    out: dict[str, dict] = {}
    for o in listed:
        url = str(o.get("url") or "").strip() if isinstance(o, dict) else ""
        if url:
            out.setdefault(url, {"name": str(o.get("name") or "").strip(), "url": url})
    return list(out.values())



def _content_rules_ctx(s, art: ArticleModel) -> dict:
    """What lib/content_rules needs: the site's rules, its offers, the client's evidence and the research on file."""
    from lib import content_rules, experience
    site = art.site
    cfg = content_rules.settings_for(getattr(site, "settings", None) or {})
    if cfg["mode"] == "off":
        return cfg
    meta = art.meta or {}
    brief = meta.get("brief") if isinstance(meta.get("brief"), dict) else {}
    merged = dict(brief)
    for key in ("owner_evidence", "evidence", "first_hand", "original_data", "unique_data"):
        if meta.get(key) and not merged.get(key):
            merged[key] = meta[key]
    evidence = experience.owner_evidence_text(merged)
    extra = merged.get("unique_data")
    if isinstance(extra, str) and extra.strip():
        evidence.append(extra.strip())
    try:
        notes = _svc().get_brain_notes(topic=str(meta.get("keyword") or art.title or ""),
                                       site_slug=site.slug if site else "")
        evidence += [str(e.get("content") or "") for e in (notes.get("entries") or [])
                     if isinstance(e, dict) and e.get("kind") == "voice"]
    except Exception:  # noqa: BLE001 - no notes readable = no notes
        pass
    evidence += source_material.own_evidence(_material(s, art))
    settings = getattr(site, "settings", None) or {}
    offers = [o["url"] for o in site_offers(s, site)]
    wp = settings.get("wp") if isinstance(settings.get("wp"), dict) else {}
    return {**cfg, "base_url": str((site.base_url if site else "") or ""), "offer_urls": offers,
            "own_urls": [str(wp.get("base_url") or "")],
            "evidence": [e for e in evidence if e.strip()], "sources": _research_corpus(s, art)}



def _experience(s, art: ArticleModel) -> dict | None:
    """SEO-10: the site's matching voice notes, the brief's owner evidence and the owner's own video, judged against
    the draft."""
    from lib import experience
    if experience.mode() == "off" or not (art.content_md or "").strip():
        return None
    meta = art.meta or {}
    brief = meta.get("brief") if isinstance(meta.get("brief"), dict) else {}
    topic = str(meta.get("keyword") or brief.get("keyword") or brief.get("title") or art.title or "")
    try:
        notes = _svc().get_brain_notes(topic=topic, site_slug=art.site.slug if art.site else "")
        entries = notes.get("entries") or [] if isinstance(notes, dict) else []
    except Exception:  # noqa: BLE001 - no notes readable = no notes
        entries = []
    # Evidence supplied at the article meta level counts too (operator edit / integration).
    evidence_brief = dict(brief)
    for key in ("owner_evidence", "evidence", "first_hand", "original_data"):
        val = meta.get(key)
        if val not in (None, "", [], {}) and not evidence_brief.get(key):
            evidence_brief[key] = val
    own = source_material.own_evidence(_material(s, art))
    if own and not evidence_brief.get("first_hand"):
        evidence_brief["first_hand"] = own[:5]
    answers = [str(f.get("answer") or "") for f in meta.get("faqs") or [] if isinstance(f, dict)] \
        if isinstance(meta.get("faqs"), list) else []
    return experience.assess("\n\n".join([art.content_md or "", *answers]), entries, evidence_brief)



def check_article_gate(article_id: int, check_links: bool | None = None) -> dict:
    """Read-only: run the deterministic quality gate (draft checks, fact-check against the stored
    research, eval floor, optional link check, AEO lint) and return the report. Nothing is changed."""
    init_db()
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is None:
            return _err(f"article {article_id} not found", "run list_articles first")
        if not (art.content_md or "").strip():
            return _err(f"article {article_id} has no content yet", "run generate_content first")
        return {"id": art.id, "enforced": gate_enforced(),
                **_assess_gate(s, art, check_links)}
    finally:
        s.close()



def approve_article(article_id: int, approved: bool = True, note: str = "",
                    via: str = "api", force: bool = False) -> dict:
    """Approve (or reopen) an article.

    Approving runs the deterministic quality gate first (see lib/quality_gate.py). If it has
    blocking failures the approval is REFUSED (`code: gate_failed`) unless the caller passes
    `force=True` — an explicit, audited operator override. Reopening (`approved=False`) is never gated."""
    init_db()
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is None:
            return _err(f"article {article_id} not found", "run generate_article first")

        if approved and art.status == "published":
            # Approving a live article used to knock it back to 'approved' (and the next publish would
            # then take the dedupe path). It is already past this gate: report, change nothing.
            return {"id": art.id, "status": art.status, "event": "article.published",
                    "note": "already published; status unchanged"}

        gate: dict | None = None
        overridden: list[str] = []
        if approved:
            gate = _assess_gate(s, art)
            if not gate["pass"]:
                if gate_enforced() and not force:
                    s.add(AuditLog(article_id=art.id, site_id=art.site_id,
                                   action="article.gate_blocked",
                                   payload={"blocking": gate["blocking"], "via": via, "note": note}))
                    s.commit()
                    return {"error": "quality gate failed: " + "; ".join(gate["blocking"][:5]),
                            "next": "fix the listed issues (edit or regenerate), or approve again with "
                                    "force=true to override (the override is audited)",
                            "code": "gate_failed", "gate": gate}
                overridden = list(gate["blocking"])
            new_meta = dict(art.meta or {})
            new_meta["gate"] = {"pass": gate["pass"], "blocking": gate["blocking"],
                                "warnings": gate["warnings"], "assessed_at": gate["assessed_at"],
                                **({"overridden": True} if overridden else {})}
            art.meta = new_meta
        if art.status == "rejected":
            from sdk.service_manage import take_back
            take_back(s, art)
        art.status = "approved" if approved else "needs_review"
        s.add(AuditLog(article_id=art.id, site_id=art.site_id,
                       action="article.approve" if approved else "article.needs_review",
                       payload={"note": note, "via": via,
                                **({"gate_pass": gate["pass"], "warnings": len(gate["warnings"])}
                                   if gate else {}),
                                **({"forced": True, "overridden": overridden} if overridden else {})}))
        # Self-learning input: a dedicated review_feedback row carrying the
        # operator's note/reason (the audit row above keeps the same data, but
        # this table is what mine_feedback scans for patterns).
        s.add(ReviewFeedback(
            site_id=art.site_id, article_id=art.id, title=art.title or "",
            status="approved" if approved else "needs_review",
            score=(art.meta or {}).get("scores", {}).get("quality", (art.meta or {}).get("scores", {}).get("overall"))
                   if isinstance((art.meta or {}).get("scores"), dict) else None,
            summary=str((art.meta or {}).get("summary") or ""),
            notes=note or "", decided_by=via or "console",
        ))
        s.commit()
        return {"id": art.id, "status": art.status,
                # Approval is not publication: the event is `article.approved`. `legacy_event` keeps the old
                # (misleading) name for one release so a consumer keyed on it keeps working (ENG-10).
                "event": "article.approved" if approved else "article.needs_review",
                **({"legacy_event": "article.published"} if approved else {}),
                **({"gate": {"pass": gate["pass"], "warnings": gate["warnings"],
                             **({"overridden": overridden} if overridden else {})}}
                   if gate else {})}
    finally:
        s.close()
