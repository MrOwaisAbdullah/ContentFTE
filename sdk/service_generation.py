"""Content generation operations (ENG-22: split out of sdk/service.py)."""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone

from lib import (citations, experience, factcheck, generation, geo, keyword_evidence, own_links, review, source_material,
                 structure, style_check, web_research)
from lib.cost_ledger import record_cost, usage_cost
from lib.db import Article, Article as ArticleModel, AuditLog, KeywordLedger, get_session, init_db
from lib.ledger import set_status

from sdk import service_after, service_judge
from sdk.service_core import (
    _article_tenant,
    _budget_block,
    _article_limit_block,
    _checks_pass,
    _content_checks,
    _err,
    _merge_usage,
    _stale_year_re,
    _svc,
)
from sdk.service_gates import apply_site_content_settings, site_offers
from sdk.service_manage import recent_reasons
from sdk.service_publishing import _claim, _enrich_brief_with_links, _release


async def _default_generate(brief: dict) -> str:
    """Production generation seam: lazily runs content_generator_agent
    (heavy agents stack loads only on first generation). Tests and the MCP
    end-to-end smoke monkeypatch this — never hit the network in CI."""
    from lib import ai_provider
    if not ai_provider.status()["ready"]:
        raise ai_provider.AINotConfigured("no AI key for this site")
    from blog_agent.generation import generate_with_agent

    return await generate_with_agent(brief)



@_article_tenant
async def generate_content(article_id: int, *, generate_fn=None,
                           regenerate: bool = False) -> dict:
    """One generation per article at a time (a concurrent call returns `code: generation_in_progress`
    instead of paying for a second LLM run that would overwrite the first). See `_generate_content_locked`."""
    if not _claim("generate", article_id):
        return {"error": f"article {article_id} is already being generated",
                "next": "wait for the current generation to finish, then check the article",
                "code": "generation_in_progress"}
    try:
        written = await _generate_content_locked(article_id, generate_fn=generate_fn, regenerate=regenerate)
        if written.get("error") or written.get("status") != "drafted" or written.get("event") != "article.drafted":
            return written
        return await service_judge.after_writing(
            article_id, written, lambda: _generate_content_locked(article_id, generate_fn=generate_fn, regenerate=True))
    finally:
        _release("generate", article_id)



def _existing_page(s, art) -> dict | None:
    """Content rules: before writing, check existing pages. A published page on the same topic is updated instead."""
    from lib import content_rules, ledger
    meta = art.meta or {}
    brief = meta.get("brief") if isinstance(meta.get("brief"), dict) else {}
    if meta.get("allow_overlap") or brief.get("allow_overlap"):
        return None
    if content_rules.settings_for(getattr(art.site, "settings", None) or {})["mode"] != "block":
        return None
    wanted = ledger._norm(str(meta.get("keyword") or brief.get("keyword") or art.title or ""))
    if not wanted:
        return None
    for other in s.query(ArticleModel).filter(ArticleModel.site_id == art.site_id, ArticleModel.id != art.id,
                                              ArticleModel.status == "published"):
        names = [other.title or "", str((other.meta or {}).get("keyword") or "")]
        if any(ledger.overlap_ratio(wanted, ledger._norm(n)) >= 0.6 for n in names if n):
            return {"error": f"article {other.id} '{other.title}' already covers this topic",
                    "next": f"update that page (generate_content on article {other.id} with regenerate=true); if this "
                            "really is a different page, set meta.allow_overlap on this article",
                    "code": "existing_page", "existing_article_id": other.id}
    return None



RECENT_POSTS = 10
STYLE_REWRITE_AT = 2        # a second paid run for style alone needs this many separate problems


def _recent_posts(s, art) -> list[str]:
    """The site's newest other posts, newest first: a new post should not have the same shape as all of them."""
    rows = s.query(ArticleModel.content_md).filter(
        ArticleModel.site_id == art.site_id, ArticleModel.id != art.id, ArticleModel.status != "rejected",
        ArticleModel.content_md.is_not(None), ArticleModel.content_md != "").order_by(ArticleModel.id.desc()).limit(RECENT_POSTS)
    return [r[0] for r in rows]


def _requested_changes(art, meta: dict) -> list[str]:
    """What a reviewer asked for on the text as it is now; [] when nobody asked."""
    asked = meta.get("revision_request") if isinstance(meta.get("revision_request"), dict) else {}
    if asked.get("feedback"):
        return [str(f) for f in asked["feedback"]][:20]
    state = review.state(meta, review.article_hash(art))
    return review.as_feedback(state["latest"]) if state["state"] == "current" and state["verdict"] != review.READY else []


# Failed checks the writer cannot put right: pictures, links from other posts, an old score, missing site setup.
_NOT_THE_WRITERS = ("image:", "orphan page", "eval gate:", "offer: this is a client site", "review:", "no evaluator", "programmatic:")


def _mistakes(s, art) -> list[str]:
    """What the checks find wrong with the text as it is now, so a rewrite corrects it instead of starting blind."""
    from sdk.service_gates import _assess_gate
    out = []
    for reason in _assess_gate(s, art, False).get("blocking") or []:
        reason = str(reason)
        if reason.startswith(_NOT_THE_WRITERS):
            continue
        if reason.startswith("draft check 'words' failed"):
            reason += ": add what the reader still needs (steps, an example, mistakes to avoid). No filler and no invented facts."
        elif reason.startswith("experience:"):
            reason += ". Say only what the owner's own details support, and remove or reword the rest."
        out.append(reason)
    return out[:20]


def _remember_failure(article_id: int, why: str) -> None:
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is not None:
            art.meta = {**(art.meta if isinstance(art.meta, dict) else {}), "last_failure": why}
            s.commit()
    finally:
        s.close()


def _style_feedback(style: dict) -> list[str]:
    return [f"style, {line}" for line in style_check.as_text(style, only_fixes=True)]


async def _generate_content_locked(article_id: int, *, generate_fn=None,
                                   regenerate: bool = False) -> dict:
    """§5.5/§5.13 — real generation behind generate_article: briefed → drafted.

    Composes the brief in-memory (submitted brief + ledger research + intent
    template), runs `generate_fn` (default: the shared content_generator_agent
    with the article's brief embedded — no Sheets involved), then persists the
    envelope onto the Article (content_md, title, summary, FAQs, quality
    score), advances the ledger row to 'drafted', and writes an audit row.

    Idempotent: an article that already has content returns as-is (pass
    regenerate=true to rewrite; an approved article reverts to 'drafted' so
    it must be re-approved before publishing). Fail-open: every failure —
    runner exception, unusable output, envelope status=error — comes back
    as {"error", "next"}, never raises, and leaves the row untouched.
    """
    init_db()
    s = get_session()
    try:
        art = s.get(ArticleModel, article_id)
        if art is None:
            return _err(f"article {article_id} not found",
                        "submit one first: contentfte_generate_article / POST /sdk/v1/articles")
        if (art.content_md or "").strip() and not regenerate:
            return {"id": art.id, "status": art.status, "event": "article.drafted",
                    "deduplicated": True, "has_content": True}
        if art.status == "published" and not regenerate:
            return _err(f"article {article_id} is published",
                        "pass regenerate=true to rewrite it (status returns to 'drafted')")
        if not regenerate:
            existing = _existing_page(s, art)
            if existing:
                return existing
        blocked = _budget_block(s, art) or _article_limit_block(s, art)
        if blocked:
            return blocked

        meta = art.meta if isinstance(art.meta, dict) else {}
        brief_meta = meta.get("brief") if isinstance(meta.get("brief"), dict) else {}
        intent, snapshot, volume, difficulty = "", None, None, None
        if art.keyword_id:
            row = s.get(KeywordLedger, art.keyword_id)
            if row is not None:
                intent = row.intent or ""
                snapshot = row.research_snapshot
                volume, difficulty = row.volume, row.difficulty
        research = keyword_evidence.writer_text(snapshot)
        material = source_material.collect(meta, snapshot)
        recent = _recent_posts(s, art)
        changes = []
        if regenerate and (art.content_md or "").strip():
            changes = list(dict.fromkeys([*_requested_changes(art, meta), *_mistakes(s, art)]))
        keyword = str(meta.get("keyword") or brief_meta.get("keyword") or art.title or "").strip()
        # An edit keeps the post's blocks; a new text gets the ones that fit its intent and differ from recent posts.
        made = meta.get("generation") if isinstance(meta.get("generation"), dict) else {}
        blocks = ({**structure.of(made), **structure.clean(brief_meta.get("structure"))} if changes
                  else structure.choose(intent, brief_meta.get("structure"), recent))
        # C7 (seo-pack): carry only REAL identity / evidence / voice into the writer prompt. An unset
        # author is omitted; with no evidence the prompt explicitly forbids first-person claims.
        site = art.site
        site_id_for_links = art.site_id
        try:
            author = geo.identity_from_settings(
                site.settings if site else None, site.name if site else "",
                (site.base_url if site else "") or "")["author"]
        except Exception:  # noqa: BLE001 - malformed settings = no author
            author = None
        evidence_brief = dict(brief_meta)
        for key in ("owner_evidence", "evidence", "first_hand", "original_data"):
            val = meta.get(key)
            if val not in (None, "", [], {}) and not evidence_brief.get(key):
                evidence_brief[key] = val
        owner_evidence = experience.owner_evidence_text(evidence_brief)
        voice_notes: list[str] = []
        try:
            notes = _svc().get_brain_notes(topic=keyword or str(art.title or ""),
                                           site_slug=site.slug if site else "")
            entries = notes.get("entries") or [] if isinstance(notes, dict) else []
            for entry in entries:
                if not isinstance(entry, dict) or entry.get("kind") != "voice":
                    continue
                title_txt = str(entry.get("title") or "").strip()
                body_txt = str(entry.get("content") or "").strip()
                text = f"{title_txt}: {body_txt}" if title_txt and body_txt else (body_txt or title_txt)
                if text:
                    voice_notes.append(text)
        except Exception:  # noqa: BLE001 - unreadable notes = no voice notes
            voice_notes = []
        brief = generation.build_brief_payload(
            keyword=keyword, intent=intent, brief_meta=brief_meta,
            research_snapshot=snapshot or "", volume=volume, difficulty=difficulty,
            author=author, owner_evidence=owner_evidence, voice_notes=voice_notes[:5], material=material, blocks=blocks,
            turned_down=recent_reasons(s, art.site_id, limit=6))
        if changes:
            brief.update(revision_feedback=changes, previous_draft=art.content_md, previous_title=art.title or "")
        elif meta.get("last_failure"):
            brief["revision_feedback"] = [str(meta["last_failure"])[:900]]
        # Real internal-link candidates for WordPress sites so even a
        # tool-skipping model can weave genuine links (checks enforce it).
        brief = _enrich_brief_with_links(art, brief, str(brief.get("keyword") or ""))
        brief = apply_site_content_settings(brief, art.site)
        offers = site_offers(s, art.site)
        if offers:
            brief = {**brief, "offers": offers,
                     "client_site": content_rules.settings_for(art.site.settings or {})["client_site"]}
        own_hosts = {own_links.host(str(u or "")) for u in
                     ((site.base_url if site else ""), ((site.settings or {}).get("wp") or {}).get("base_url") if site else "")}
        saved_research = meta.get("research") if isinstance(meta.get("research"), list) else []
        previous_title = art.title

        # Generation can take 30-120s: do not hold a DB transaction (and its
        # connection) open across the await (ENG-04). Reopen for the write.
        s.close()
        s = None

        # A brief without sources gets one web search, so the writer cites real pages. What was found is saved with the
        # article: the fact-check reads it, and a rewrite uses it again instead of paying for a second search.
        research_state = "brief"
        found: list[dict] = []
        if not brief.get("sources") and "://" not in research:
            if saved_research:
                research_state, found = "done", saved_research
            else:
                looked = await web_research.find(" ".join(dict.fromkeys(
                    t for t in (str(previous_title or "").strip(), keyword) if t)), own_hosts)
                research_state, found = looked["state"], looked["results"]
            if found:
                brief["sources"] = [{"title": r.get("title"), "url": r.get("url")} for r in found]
                brief["web_research"] = found
        # Someone else's transcript is not proof of anything, so it never joins the facts by way of the brief.
        fact_base = [p for p in (research, json.dumps(found, ensure_ascii=False) if found else "",
                                 json.dumps(source_material.brief_facts(brief_meta), ensure_ascii=False, default=str), *source_material.fact_text(material)) if p]

        fn = generate_fn if generate_fn is not None else _svc()._default_generate
        revise_on = os.environ.get("CONTENTFTE_REVISE", "1").strip().lower() \
            not in ("0", "off", "false", "no")
        max_attempts = 2 if revise_on else 1
        gen_started = time.time()
        gen_usage: dict = {}
        parsed = None
        hook = ""
        checks: dict = {}
        revisions = 0
        attempt = 0
        # A draft still under its length after the rewrite gets one more pass, for length.
        extra = 0
        while attempt < max_attempts + extra:
            attempt += 1
            try:
                output = await fn(brief)
            except Exception as exc:  # runner/provider failure — fail-open
                if attempt == 1:
                    from lib import ai_provider
                    clear = ai_provider.explain_failure(exc)
                    if clear:
                        return {**clear, "detail": str(exc)[:600]}
                    return _err(
                        f"generation failed: {exc}",
                        "check LLM keys (OPENROUTER_API_KEY / GEMINI_API_KEY / ...) "
                        "and retry generate_content")
                break
            try:
                from blog_agent import generation as agent_generation
                reported = {}
                getter = getattr(agent_generation, "get_last_usage", None)
                if callable(getter):
                    reported = getter() or {}
                if not reported:
                    reported = getattr(agent_generation, "LAST_USAGE", None) or {}
                gen_usage = _merge_usage(gen_usage, dict(reported))
            except Exception:
                pass
            cand = generation.parse_generation_output(output)
            if cand is None or str(generation.get_field(cand, "status") or "").lower() == "error":
                if attempt == 1:
                    if cand is None:
                        return _err("agent returned no usable content",
                                    "retry generate_content (fallback model skipped both "
                                    "the JSON envelope and a salvageable Markdown post)")
                    message = str(generation.get_field(cand, "message") or "").strip()
                    return _err(message or "generation failed per agent envelope",
                                "fix the brief (contentfte_get_brief) and retry")
                break
            cand_content = str(generation.get_field(cand, "Generated Content") or "").strip()
            if len(cand_content) < 50:
                if attempt == 1:
                    return _err("generated content missing or too short",
                                "retry generate_content")
                break
            cand_content, dropped = citations.drop_home_page_sources(cand_content)
            cand_content, unlinked = own_links.repair(
                cand_content, [l.get("url") for l in [*(brief.get("internal_links") or []), *(brief.get("offers") or [])] if isinstance(l, dict)], own_hosts,
                base_url=str(brief.get("site_base_url") or ""), known_missing=[*(brief.get("missing_pages") or []), *service_after.missing_pages(site_id_for_links)])
            parsed = cand
            content = cand_content
            title = str(generation.get_field(cand, "Title") or "").strip()
            summary = str(generation.get_field(cand, "Summary") or "").strip()
            hook = str(generation.get_field(cand, "Image Hook") or "").strip()
            faqs = generation.parse_faqs(generation.get_field(cand, "FAQs")) \
                or generation.parse_faqs(brief_meta.get("faqs"))
            checks = _content_checks(content=content, title=title,
                                     summary=summary, faqs=faqs, brief=brief)
            unsupported = list(dict.fromkeys(
                c["claim"] for c in factcheck.gate_factcheck(content, fact_base)["unverified"])) \
                if found or research or material else []
            style = style_check.check(content, title=title, summary=summary, recent=recent)
            # Em dashes are put right below without paying for a second run.
            costly = [f for f in style["findings"] if f["severity"] == "fix" and f["rule"] != "em_dash"]
            copied = [c for c in source_material.copied_from(content, material) if c["share"] >= source_material.COPY_BLOCK]
            if (_checks_pass(checks) and not unsupported and not copied and len(costly) < STYLE_REWRITE_AT) \
                    or attempt >= max_attempts + extra:
                short = not (checks.get("words") or {}).get("pass", True)
                if not (short and revise_on and not extra and attempt >= max_attempts):
                    break
                extra = 1
            # A bounded revision: feed the failing checks back.
            revisions += 1
            feedback = []
            if unsupported:
                feedback.append("facts: these figures or dates are not in the research or the brief: "
                                + ", ".join(f"'{c}'" for c in unsupported[:12])
                                + ". Replace each with a figure from the research and link its page, or remove it.")
            for c in copied:
                feedback.append(f"copied: {round(c['share'] * 100)}% of the phrasing comes from '{c['title']}'. Keep the idea, "
                                "write it in your own words and order, and link the page once.")
            feedback += _style_feedback(style)
            for name, val in checks.items():
                if val.get("pass"):
                    continue
                # keyword_usage carries human-readable guidance; other checks
                # are {pass, value, need} and read fine as JSON.
                guide = val.get("guidance")
                if name == "words":
                    feedback.append(f"length: the draft has {val.get('value')} words and needs at least {val.get('need')}. Keep what is there and "
                                    "add what the reader still needs (steps, an example, mistakes to avoid, common questions). No filler and "
                                    "no invented facts or experience.")
                elif guide:
                    feedback.append(f"{name}: " + " ".join(guide))
                else:
                    feedback.append(f"{name}: {json.dumps(val)}")
            brief = dict(brief)
            brief["revision_feedback"] = feedback
            brief["previous_draft"], brief["previous_title"] = content, title

        gen_wall_s = round(time.time() - gen_started, 1)
        if parsed is None:
            return _err("agent returned no usable content",
                        "retry generate_content")

        if any("—" in part for part in (content, title, summary)) or any("—" in str(f) for f in faqs or []):
            content, summary = style_check.without_em_dashes(content), style_check.without_em_dashes(summary)
            title = style_check.plain_title(title)
            faqs = [{**f, "question": style_check.without_em_dashes(str(f.get("question") or "")),
                     "answer": style_check.without_em_dashes(str(f.get("answer") or ""))} for f in faqs or []]
            checks = _content_checks(content=content, title=title, summary=summary, faqs=faqs, brief=brief)

        # HARD GATE on operator-supplied keywords: the revise loop already ran,
        # so a draft that still misses a supplied keyword is not published.
        # Reporting why is the point -- the operator sees the exact keyword,
        # its per-slot counts and where it was expected.
        kw_check = checks.get("keyword_usage") or {}
        if kw_check and not kw_check.get("pass"):
            why = " ".join(kw_check.get("guidance") or [])
            _remember_failure(article_id, f"the last attempt was refused for its keywords: {why}")
            return _err(
                f"keyword gate failed after {revisions} revision(s): {why}",
                "add the missing keyword(s) to a heading and the body, then "
                "regenerate")

        s = get_session()
        art = s.get(ArticleModel, article_id)
        if art is None:
            return _err(f"article {article_id} not found",
                        "submit one first: contentfte_generate_article / POST /sdk/v1/articles")
        quality = generation.parse_score(generation.get_field(parsed, "Quality Score"))
        warnings = generation.get_field(parsed, "warnings") or []
        errors = generation.get_field(parsed, "errors") or []
        claims_notes = str(generation.get_field(parsed, "Claims Notes") or "").strip()

        # Mechanical stale-year fix in the title only ("in 2025" -> current
        # year): safe because the pattern is explicit; body years are left to
        # the model instructions + the revise feedback above.
        stale_title = _stale_year_re().search(title or "")
        if stale_title:
            year = datetime.now(timezone.utc).year
            title = _stale_year_re().sub(f"in {year}", title)
            checks = _content_checks(content=content, title=title,
                                     summary=summary, faqs=faqs, brief=brief)

        if art.keyword_id:
            try:
                # Best-effort lifecycle advance (§5.16); a ledger quirk must
                # never discard a finished post (lib rule: fail-open).
                set_status(s, art.keyword_id, "drafted")
            except Exception:
                pass

        if title:
            art.title = title
        art.content_md = content
        art.status = "drafted"
        # The row as it is now: a source or an answer saved while the writer was busy must survive.
        new_meta = dict(art.meta) if isinstance(art.meta, dict) else {}
        if new_meta.pop("revision_request", None) is None and regenerate:
            new_meta["review_cycle"] = review.cycle_of(new_meta) + 1        # a fresh rewrite starts with fresh rounds
        new_meta.pop("scheduler_hold", None)
        new_meta.pop("last_failure", None)
        if found:
            new_meta["research"] = found
        if summary:
            new_meta["summary"] = summary
        from lib import image_look
        clean_hook = image_look.clean_hook(hook, title)
        if clean_hook:
            new_meta["image_hook"] = clean_hook
        if faqs:
            new_meta["faqs"] = faqs
        tags = generation.get_field(parsed, "Tags")
        if isinstance(tags, list) and not new_meta.get("tags") and brief.get("operator_brief"):
            new_meta["tags"] = [str(t).strip()[:60] for t in tags if str(t).strip()][:5]
        new_meta["generation"] = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "quality_score": quality,
            "regenerated": regenerate,
            "wall_s": gen_wall_s,
            "usage": gen_usage or None,
            "checks": checks,
            "revisions": revisions,
            "claims_notes": claims_notes,
            "structure": blocks,
            "style": [f["rule"] for f in style_check.check(content, title=title, summary=summary, recent=recent)["findings"]
                      if f["severity"] == "fix"],
            "research": research_state,
            **({"sources_removed": [d["url"] for d in dropped]} if dropped else {}),
            **({"links_removed": unlinked} if unlinked else {}),
            **({"missing_pages": brief["missing_pages"]} if brief.get("missing_pages") else {}),
            "warnings": warnings if isinstance(warnings, list) else [str(warnings)],
            "errors": errors if isinstance(errors, list) else [str(errors)],
        }
        from lib import repurpose
        from lib import content_rules
        new_meta["topic_type"] = content_rules.topic_type(str(new_meta.get("keyword") or title or art.title or ""),
                                                          new_meta.get("topic_type"))
        bundle = repurpose.build(content, title or str(art.title or ""))
        if bundle:
            new_meta["repurpose"] = bundle
        art.meta = new_meta
        # Scores belong to a text. The old ones go, and this one is only the writer's opinion of its own work.
        new_meta.pop("scores", None)
        if quality is not None:
            new_meta["scores"] = {"overall": quality, "source": "writer"}
        art.meta = new_meta

        words = len(content.split())
        s.add(AuditLog(
            article_id=art.id, site_id=art.site_id, action="article.generate",
            payload={"event": "article.drafted", "keyword": meta.get("keyword"),
                     "regenerated": regenerate, "words": words,
                     "quality_score": quality, "revisions": revisions,
                     "checks_pass": _checks_pass(checks),
                     **({"title": title} if title and title != previous_title else {})}))
        s.commit()

        # §5.10-6: price the run's token usage into the per-post cost ledger
        # (models priced in lib.cost_ledger; unpriced usage records nothing).
        llm_usd = 0.0
        if gen_usage.get("input_tokens") or gen_usage.get("output_tokens"):
            try:
                llm_usd, price_detail = usage_cost(gen_usage)
                if llm_usd > 0:
                    record_cost(s, art.id, "llm", round(llm_usd, 6),
                                detail=price_detail)
            except Exception:
                llm_usd = 0.0
        return {"id": art.id, "status": art.status, "event": "article.drafted",
                "title": art.title, "words": words,
                "checks": checks, "needs_revision": not _checks_pass(checks),
                "revisions": revisions,
                **({"quality_score": quality} if quality is not None else {}),
                **({"llm_usd": round(llm_usd, 6)} if llm_usd > 0 else {})}
    finally:
        if s is not None:
            s.close()
