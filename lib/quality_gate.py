"""One deterministic quality gate that actually runs (plan SEO-01 / SEO-02 / SEO-24).

Before this, the pieces existed but nothing called them: `lib/eval_gate.check_gate` had no
production caller (the evaluator prompt even claimed "the caller still enforces" it), the
fact-check was an LLM-optional tool, and link/AEO checks ran only inside WP publish. The
live article that scored 94 taught a wrong API.

`assess()` is a pure function over an article's stored content and meta. It returns:

    {"pass": bool,
     "blocking": ["<reason>", ...],     # approval is refused unless explicitly forced
     "warnings": ["<reason>", ...],     # shown to the approver, never block
     "checks":   {...structured detail per gate...},
     "assessed_at": iso8601}

What blocks (all provable, none a judgment call):
  * a failed deterministic draft check recorded at generation time (word floor, TL;DR,
    Sources, summary length, stale year, required keywords...);
  * fact-check: numeric/date claims the research on file does not support;
  * eval gate: when all six sub-scores were recorded, any below the floor / overall < 90;
  * listicle/comparison disclosure: the draft must carry an explicit affiliate/sponsorship/ownership
    disclosure (seo-pack C5);
  * programmatic/location pages without their own unique data (seo-pack C3);
  * a post that repeats someone else's transcript or page (lib/source_material.COPY_BLOCK);
  * for articles that need a review (lib/review.required): no review of the current text, or style rules broken;
  * (opt-in) broken external links.
What only warns: AEO lint findings (including title length/keyword position), dateModified without a
substantive content diff, missing research/sub-scores (not enough data to judge), overall score below
90 with no sub-scores, unverifiable (bot-blocked) links, missing image alt/dimensions.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, Optional

from lib import (aeo_lint, citations, content_rules, disclosure, freshness, programmatic, review, serp_coverage,
                 source_material, style_check, voice_check, ymyl)
from lib import structure as post_structure
from lib.eval_gate import PUBLISH_THRESHOLD, SUB_SCORES, EvalReport, check_gate
import re
from lib.factcheck import extract_claims, verify_claims

# Statuses where "can't tell if it's broken" is more likely than "it is broken".
from lib.link_validator import UNVERIFIABLE_STATUSES as _UNVERIFIABLE_STATUSES


def content_required() -> bool:
    """QUALITY_GATE_REQUIRE_CONTENT=1: approving an article with an empty body is REFUSED (default: it is a
    warning). Publishing an empty article is always refused (see service.publish_article), so this is about
    catching it a step earlier."""
    return os.environ.get("QUALITY_GATE_REQUIRE_CONTENT", "").strip().lower() in ("1", "true", "yes", "on")


def eval_required() -> bool:
    """QUALITY_GATE_REQUIRE_EVAL=1: an ENGINE-GENERATED article must carry the evaluator's six sub-scores to be
    approved. Off by default (articles written by hand, or imported, have none); turn it on once your pipeline
    records them, so a draft that skipped the evaluator cannot ride on a cheap classifier alone (PIPE-03)."""
    return os.environ.get("QUALITY_GATE_REQUIRE_EVAL", "").strip().lower() in ("1", "true", "yes", "on")


def links_check_enabled() -> bool:
    return os.environ.get("QUALITY_GATE_CHECK_LINKS", "").strip().lower() in ("1", "true", "yes", "on")


def _check_external_links(markdown: str, head_fn: Optional[Callable[[str], tuple]] = None) -> dict:
    """HEAD every external link. Internal links are skipped here (they are validated against
    the CMS during publish). 401/403/405/429/999 are 'unverifiable', not 'broken'."""
    from lib.link_validator import _head_ok, extract_markdown_links, _is_internal_url

    head = head_fn or (lambda u: _head_ok(u, timeout=8.0))
    broken, unverifiable, checked = [], [], 0
    for link in extract_markdown_links(markdown):
        url = link["url"]
        if _is_internal_url(url):
            continue
        checked += 1
        ok, status = head(url)
        if ok:
            continue
        (unverifiable if status in _UNVERIFIABLE_STATUSES else broken).append(
            {"url": url, "status": status})
    return {"checked": checked, "broken": broken, "unverifiable": unverifiable}


def assess(
    *,
    content_md: str,
    meta: Optional[dict] = None,
    title: str = "",
    keyword: str = "",
    source_excerpts: Optional[Iterable[str]] = None,
    faqs: Optional[list] = None,
    check_links: Optional[bool] = None,
    head_fn: Optional[Callable[[str], tuple]] = None,
    siblings: Optional[Iterable[tuple]] = None,
    structure: Optional[dict] = None,
    experience: Optional[dict] = None,
    serp_gaps: Optional[Iterable[str]] = None,
    voice_profile: Optional[dict] = None,
    base_url: str = "",
    rules: Optional[dict] = None,
    material: Optional[Iterable[dict]] = None,
) -> dict:
    meta = meta if isinstance(meta, dict) else {}
    content_md = content_md or ""
    title = str(title or "")
    keyword = str(keyword or "")
    blocking: list[str] = []
    warnings: list[str] = []
    checks: dict[str, Any] = {}
    siblings = list(siblings) if siblings is not None else None
    made = meta.get("generation") if isinstance(meta.get("generation"), dict) else {}
    judged = review.required(meta)

    # 0) there must be something to approve (ENG-10): a brief with no body used to sail through every check
    #    below, because each of them passes vacuously on empty text.
    if not content_md.strip():
        msg = "the article has no content yet (generate or write it before approving)"
        (blocking if content_required() else warnings).append(msg)
        checks["content"] = {"pass": False, "words": 0}
    else:
        checks["content"] = {"pass": True, "words": len(content_md.split())}

    # 1) deterministic draft checks recorded when the article was generated
    stored = (meta.get("generation") or {}).get("checks")
    if isinstance(stored, dict) and stored:
        failed = {k: v for k, v in stored.items() if isinstance(v, dict) and not v.get("pass")}
        checks["draft"] = {"failed": sorted(failed), "total": len(stored)}
        for name, val in sorted(failed.items()):
            detail = ""
            if "value" in val and "need" in val:
                detail = f" ({val['value']} vs {val['need']} needed)"
            blocking.append(f"draft check '{name}' failed{detail}")
    else:
        checks["draft"] = {"skipped": "no generation checks recorded (not engine-generated)"}

    # 1a) honest dateModified (seo-pack C4): a modified date must be backed by a substantive diff.
    #     Advisory only; never blocks. `lib/freshness.modified_evidence` checks the stored hashes/ratio.
    evidence = freshness.modified_evidence(meta, content_md)
    checks["freshness"] = evidence
    if evidence.get("flagged"):
        warnings.append("freshness: dateModified is set but no substantive content change backs it: "
                        + "; ".join(evidence.get("reasons") or []))

    # 1b) listicle/comparison disclosure (seo-pack C5): a page that ranks products/services must disclose
    #     affiliate, sponsorship, or ownership relationships. Blocks approval (force overrides).
    kind = disclosure.page_kind(meta, title=title, keyword=keyword)
    needs_disclosure = disclosure.required(meta, title=title, keyword=keyword)
    has_disc = disclosure.has_disclosure(content_md) if needs_disclosure else True
    checks["disclosure"] = {"required": needs_disclosure, "pass": has_disc, "page_kind": kind}
    if needs_disclosure and not has_disc:
        blocking.append(
            f"disclosure: this {kind} page needs an explicit affiliate/sponsorship/ownership disclosure "
            "(say who pays or who owns the products being ranked)")

    # 1c) programmatic / location pages (seo-pack C3): each needs unique data of its own.
    is_prog = programmatic.is_programmatic(meta)
    if is_prog:
        has_ud = programmatic.has_unique_data(meta)
        checks["programmatic"] = {"unique_data": has_ud}
        if not has_ud:
            blocking.append(
                "programmatic: this programmatic/location page has no unique data or original evidence "
                f"(meta.unique_data needs >= {programmatic.MIN_UNIQUE_DATA_CHARS} characters)")

    # 1c2) YMYL topics (seo-pack eval-gates): a named reviewer is required; a disclaimer is advised.
    yres = ymyl.assess(meta=meta, keyword=keyword, title=title, content_md=content_md)
    if yres["is_ymyl"]:
        checks["ymyl"] = {k: yres[k] for k in ("mode", "categories", "reviewed", "disclaimer")}
        blocking.extend(yres["blocking"])
        warnings.extend(yres["warnings"])

    # 1d) near-duplicate of an article the site already has (scaled-content control, SEO-05).
    #     `siblings` = (id, title, markdown) of the site's other articles; the caller supplies them.
    if siblings is not None:
        from lib import similarity
        dupes = similarity.near_duplicates(content_md, siblings)
        checks["near_duplicate"] = {"matches": dupes, "threshold": similarity.DEFAULT_THRESHOLD}
        if dupes and dupes[0]["similarity"] >= similarity.DEFAULT_THRESHOLD:
            top = dupes[0]
            blocking.append(f"near-duplicate of article #{top['id']} '{top['title']}' "
                            f"({int(top['similarity'] * 100)}% of its phrasing is shared)")
        elif dupes:
            top = dupes[0]
            warnings.append(f"overlaps article #{top['id']} '{top['title']}' "
                            f"({int(top['similarity'] * 100)}% shared phrasing) - check it is not the same article")

    # 1e) someone else's words: a post may use a video or a page for ideas, not repeat it.
    if material and content_md.strip():
        near = source_material.copied_from(content_md, material)
        checks["copied"] = {"matches": near, "limit": source_material.COPY_BLOCK}
        for c in near[:3]:
            (blocking if c["share"] >= source_material.COPY_BLOCK else warnings).append(
                f"copied: {round(c['share'] * 100)}% of the phrasing comes from '{c['title']}'")

    # 2) fact-check against the research on file
    excerpts = [e for e in (source_excerpts or []) if str(e).strip()]
    # The questions and answers are published with the post, so their facts and links are held to the same rules.
    with_faqs = "\n\n".join([content_md, *(f"{f.get('question')}\n{f.get('answer')}" for f in faqs or [] if isinstance(f, dict))]
                            if isinstance(faqs, list) and content_md.strip() else [content_md])
    claims = extract_claims(with_faqs)
    unverified: list[str] = []
    if not claims:
        checks["factcheck"] = {"claims": 0, "pass": True}
    elif not excerpts:
        checks["factcheck"] = {"claims": len(claims), "skipped": "no research on file"}
        warnings.append(f"{len(claims)} numeric/date claim(s) could not be fact-checked: "
                        "no research is stored for this article")
    else:
        res = verify_claims(claims, excerpts)
        unv = res["unverified"]
        checks["factcheck"] = {"claims": len(claims), "unverified": len(unv), "pass": not unv,
                               "examples": [{"claim": c["claim"], "context": c["context"][:140]}
                                            for c in unv[:5]]}
        if unv:
            unverified = [c["claim"] for c in unv]
            named = list(dict.fromkeys(unverified))
            shown = ", ".join(f"'{c}'" for c in named[:4])
            more = f" (+{len(named) - 4} more)" if len(named) > 4 else ""
            blocking.append(f"{len(unv)} claim(s) not supported by the research on file: {shown}{more}")

    # 2b) every entry of the Sources list must open the page it names. A home page is what a writer without research lists.
    unusable = citations.home_page_sources(content_md)
    checks["citations"] = {"home_pages": len(unusable), "pass": not unusable}
    if unusable:
        blocking.append(f"citations: {len(unusable)} source(s) only open a home page: "
                        + ", ".join(f"{u['title'][:60]} ({u['url']})" for u in unusable[:4]))

    # 3) eval gate — only enforceable when the sub-scores were actually recorded
    scores = meta.get("scores") if isinstance(meta.get("scores"), dict) else {}
    sub = scores.get("sub_scores") if isinstance(scores.get("sub_scores"), dict) else {}
    overall = scores.get("overall", scores.get("quality"))
    standing = review.state(meta, review.content_hash(content_md, title, meta.get("summary") or "", meta.get("faqs")))
    checks["review"] = {"required": judged, "state": standing["state"], "verdict": standing["verdict"],
                        "rounds_used": standing["rounds_used"]}
    if standing["state"] == "stale" or (judged and standing["state"] == "none"):
        (blocking if judged else warnings).append(
            "review: the text changed after it was judged" if standing["state"] == "stale" else "review: nobody has judged this text yet")
    elif judged and standing["verdict"] == review.NEEDS_DECISION:
        warnings.append(f"review: still under the mark after {standing['rounds_used']} rounds, so this one is the owner's decision")
    if standing["state"] == "stale":
        checks["eval"] = {"skipped": "the scores belong to an older text", "overall": overall}
    elif sub and all(k in sub for k in SUB_SCORES) and overall is not None:
        verdict = check_gate(EvalReport(overall=int(overall), sub_scores=dict(sub)))
        checks["eval"] = {"pass": verdict["publish"], "overall": overall, "reasons": verdict["reasons"]}
        blocking.extend(f"eval gate: {r}" for r in verdict["reasons"])
    else:
        checks["eval"] = {"skipped": "sub-scores not recorded", "overall": overall}
        if eval_required() and made and not made.get("pasted"):
            blocking.append("no evaluator sub-scores were recorded for this engine-generated article "
                            "(the evaluation step was skipped); run the evaluation before approving")
        if overall is not None and float(overall) < PUBLISH_THRESHOLD:
            warnings.append(f"overall quality {overall} is below {PUBLISH_THRESHOLD} "
                            "(sub-scores weren't recorded, so the floor can't be enforced)")
        elif overall is None:
            warnings.append("no quality score recorded for this article")

    # 4) external links (network; opt-in)
    do_links = links_check_enabled() if check_links is None else check_links
    if do_links:
        lr = _check_external_links(content_md, head_fn)
        checks["links"] = lr
        if lr["broken"]:
            blocking.append(f"{len(lr['broken'])} broken external link(s): "
                            + ", ".join(b["url"] for b in lr["broken"][:3]))
        if lr["unverifiable"]:
            warnings.append(f"{len(lr['unverifiable'])} link(s) could not be verified (site blocks bots)")
    else:
        checks["links"] = {"skipped": "link check off (QUALITY_GATE_CHECK_LINKS=1 or check_links=True)"}

    # 5) AEO lint — advisory (includes title length / keyword position, seo-pack C6)
    lint = aeo_lint.lint(content_md, faqs, title=title, keyword=keyword)
    if post_structure.of(made)["headings"] != "questions":              # this post was not meant to have them
        lint = [f for f in lint if f["id"] != "question_headings"]
    checks["aeo"] = {"findings": len(lint)}
    warnings.extend(f"{f['id']}: {f['message']}" for f in lint)

    # 5a) the brief's SERP gaps must show up in the draft; discourse should be on the brief (seo-pack brief-research)
    gaps = list(serp_gaps or [])
    if gaps and content_md.strip():
        cov = serp_coverage.assess(content_md, gaps)
        checks["serp_gaps"] = cov
        if cov["missing"]:
            warnings.append(f"serp gaps: the draft does not cover {len(cov['missing'])} of {cov['gaps']} gap(s) the brief "
                            "named: " + "; ".join(f"'{g[:70]}'" for g in cov["missing"][:3]))
    if isinstance(meta.get("generation"), dict) and not serp_coverage.has_discourse(meta):
        checks["discourse"] = {"present": False}
        warnings.append("discourse: the brief has no real user questions (forums/Reddit); add a Discourse Appendix")
    elif isinstance(meta.get("generation"), dict):
        checks["discourse"] = {"present": True}

    # 5a1) what the writer could not get: said once, with the reason, so the owner knows what to connect or correct.
    if made.get("research") in ("off", "paused", "failed", "none"):
        checks["research"] = {"state": made["research"]}
        warnings.append(f"research: {made['research']}: the article was written without web research")
    if isinstance(made.get("missing_pages"), list) and made["missing_pages"]:
        warnings.append("missing pages: not found on the site, so not linked: " + ", ".join(map(str, made["missing_pages"][:4])))

    # 5a2) voice distinctiveness proxy (seo-pack brand-voice): generic filler, banned phrases, missing signature phrases
    if content_md.strip():
        vres = voice_check.assess(content_md, voice_profile)
        checks["voice"] = {"score": vres["score"], "pass": vres["pass"], "profile_used": vres["profile_used"]}
        if not vres["pass"]:
            warnings.append(f"voice: distinctiveness {vres['score']} < {voice_check.MIN_SCORE}: "
                            + "; ".join(vres["findings"]))

    # 5a2b) what makes a text read as machine-written (lib/style_check). Blocks only where a judge is in the loop.
    if content_md.strip():
        style = style_check.check(content_md, title=title, summary=str(meta.get("summary") or ""),
                                  recent=[md for _, _, md in (siblings or [])[:10]])
        checks["style"] = {"pass": style["pass"], "fixes": style["fixes"], "rules": [f["rule"] for f in style["findings"]]}
        broken = [f["message"] for f in style["findings"] if f["severity"] == "fix"]
        if broken:
            (blocking if judged else warnings).append("style: " + "; ".join(broken))

    # 5a3) link hygiene (seo-pack authority-internal): the minimum link counts already block as draft checks; the caps and
    #      the exact-match anchor limit are advisory here (`lib/linkguard.check_hygiene`, minimums switched off).
    if content_md.strip():
        from lib import linkguard
        body = re.split(r"(?mi)^##[ \t]+Sources\b", content_md)[0]
        hyg = linkguard.check_hygiene(body, base_url=base_url, min_internal=0, min_external=0)
        checks["link_hygiene"] = {k: hyg[k] for k in ("pass", "internal_count", "external_count", "duplicate_anchors")}
        warnings.extend(f"links: {g}" for g in hyg["guidance"])

    # 5a4) operator content rules (lib/content_rules.py): answer first, something unique, sources, approved links, offer.
    if rules is not None:
        # What the two checks above already report is not reported again in other words.
        cr = content_rules.assess(content_md=with_faqs, keyword=keyword, ctx={
            **rules, "reported_claims": unverified, "reported_links": [u["url"] for u in unusable]})
        if cr["checks"]:
            checks["content_rules"] = {"mode": cr["mode"], **cr["checks"]}
        blocking.extend(cr["blocking"])
        warnings.extend(cr["warnings"])

    # 5b) image alt text and dimensions (seo-pack C8) — advisory at generation/approval.
    rows = meta.get("images") if isinstance(meta.get("images"), list) else []
    if rows:
        missing_alt = []
        missing_dims = []
        for idx, row in enumerate(rows):
            if not isinstance(row, dict):
                continue
            if not str(row.get("alt") or row.get("alt_text") or "").strip():
                missing_alt.append(idx)
            try:
                dims_ok = int(row.get("width") or 0) > 0 and int(row.get("height") or 0) > 0
            except (TypeError, ValueError):
                dims_ok = False
            if not dims_ok:
                missing_dims.append(idx)
        checks["images"] = {"count": len(rows), "missing_alt": len(missing_alt),
                            "missing_dimensions": len(missing_dims)}
        if missing_alt:
            warnings.append(f"image: {len(missing_alt)} of {len(rows)} image row(s) have no alt text")
        if missing_dims:
            warnings.append(f"image: {len(missing_dims)} of {len(rows)} image row(s) have no recorded "
                            "width/height (layout shift risk)")

    # SEO-10: first-hand experience is the owner's, or it is not claimed.
    if experience is not None:
        from lib import experience as _exp
        exp_mode = _exp.mode()
        if exp_mode != "off":
            checks["experience"] = experience
            if not experience.get("original_data"):
                warnings.append("no original data: no matching brain voice note and no owner evidence on the brief "
                                "- add a real first-hand note (brain/) or an evidence block to lift this")
            claims = experience.get("unsupported_claims") or []
            if claims:
                msg = (f"{len(claims)} first-hand experience claim(s) with no brain note or owner evidence behind "
                       f"them: " + "; ".join(f"'{c}'" for c in claims[:3]))
                (blocking if exp_mode == "block" else warnings).append(f"experience: {msg}")

    # SEO-09: code a reader will copy must at least parse and not call an API its library removed.
    from lib import code_snippets
    snip_mode = code_snippets.mode()
    if snip_mode != "off" and content_md:
        snip = code_snippets.check(content_md)
        if snip["blocks"]:
            checks["code"] = {"pass": not snip["errors"], **snip}
            (blocking if snip_mode == "block" else warnings).extend(f"code: {e}" for e in snip["errors"])
            warnings.extend(f"code: {d}" for d in snip["deprecated"])

    # 5) internal-link structure (SEO-13) - advisory: the caller computed it from the site's live link graph
    if isinstance(structure, dict):
        checks["structure"] = {k: structure.get(k) for k in ("inbound", "orphan", "deep_pages", "suggest")}
        warnings.extend(str(w) for w in structure.get("warnings") or [])

    return {
        "pass": not blocking,
        "blocking": blocking,
        "warnings": warnings,
        "checks": checks,
        "assessed_at": datetime.now(timezone.utc).isoformat(),
    }
