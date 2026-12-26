"""Topics, their numbers and their proof: saved by a person, by an assistant using a browser, or by a data provider.

One rule holds everywhere: a figure is saved with where it came from, or it is not saved. Every saved topic is scored at
once (lib/keyword_evidence.py) and takes its place in the queue. Nothing here approves a topic by itself.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select

from lib import keyword_evidence as ke
from lib import ledger, serp_fit, source_material
from lib.db import Article as ArticleModel
from lib.db import AuditLog, KeywordLedger, get_session, init_db

from sdk.service_core import _err, _iso, _site_by_slug, logger

MAX_KEYWORDS, MAX_KEYWORD_CHARS = 25, 200
INTENTS = ("informational", "commercial", "transactional", "local", "navigational")
OPEN = ("researched", "approved", "queued")                    # a decision can still be changed
DECISIONS = {"approve": "approved", "reject": "retired", "later": "researched"}
SAME_TOPIC = 0.85
LOOKUP = "research.provider_lookup"


def topic_view(row: KeywordLedger) -> Dict[str, Any]:
    snap = ke.as_dict(row.research_snapshot)
    return {"id": row.id, "keyword": row.keyword, "status": row.status, "intent": row.intent,
            "priority": row.priority_score, "pinned": bool(snap.get("pinned")), "decision": ke.evidence_of(snap).get("decision"),
            "sources": source_material.public_view(ke.evidence_of(snap).get("sources") or []),
            "added_at": _iso(row.added_at), **ke.summary(snap)}


def _titles(s, site_id: int) -> List[str]:
    return [t for t in s.execute(select(ArticleModel.title).where(
        ArticleModel.site_id == site_id, ArticleModel.status != "rejected")).scalars() if t]


def _find(s, site_id: int, keyword: str) -> Optional[KeywordLedger]:
    return s.execute(select(KeywordLedger).where(KeywordLedger.site_id == site_id,
                                                 func.lower(KeywordLedger.keyword) == keyword.lower())).scalars().first()


def _clean_proof(raw: Any) -> List[Dict[str, str]]:
    """What was seen: {what, url}. Words without an address are kept as a note."""
    out = []
    for p in raw if isinstance(raw, list) else []:
        p = p if isinstance(p, dict) else {"what": p}
        what, url = " ".join(str(p.get("what") or p.get("note") or "").split())[:400], str(p.get("url") or "").strip()[:500]
        if what:
            out.append({"what": what, **({"url": url} if url.startswith(("http://", "https://")) else {})})
    return out


def _merge(ev: Dict[str, Any], item: Dict[str, Any], by: str, problems: List[str], known: Optional[List[dict]] = None) -> Dict[str, Any]:
    """The row's evidence with this item's added; whatever was refused is explained in `problems`. `known`: numbers the
    engine read itself."""
    ev = dict(ev)
    good = list(known or [])
    for n in item.get("numbers") if isinstance(item.get("numbers"), list) else []:
        rec, why = ke.clean_number(n)
        if rec:
            good.append(rec)
        else:
            problems.append(why)
    if good:
        ev["numbers"], replaced = ke.merge_numbers(ev.get("numbers") or [], good)
        ev["history"] = [*(ev.get("history") or []), *replaced][-ke.MAX_HISTORY:]
    signals, bad = ke.clean_signals(item.get("signals"))
    problems += bad
    if signals:
        ev["signals"] = {**(ev.get("signals") or {}), **signals}
    proof = _clean_proof(item.get("proof"))
    if proof:
        ev["proof"] = [p for p in ev.get("proof") or [] if p not in proof][-ke.MAX_PROOF:] + proof
        ev["proof"] = ev["proof"][-ke.MAX_PROOF:]
    results = serp_fit.clean_results(item.get("results"))
    if results:
        ev["results"] = {"items": results, "country": str(item.get("country") or "")[:60], "label": by or "assistant",
                         "seen_on": datetime.now(timezone.utc).date().isoformat()}
    elif item.get("results"):
        problems.append("results: a list of {url, title} from Google's first page, with full http(s) addresses")
    if str(item.get("reason") or "").strip():
        ev["reason"] = str(item["reason"]).strip()[:600]
    return {**ev, "by": by or ev.get("by") or "", "updated_at": ke.now_iso()}


def save_keywords(site_slug: str, items: List[dict], by: str = "", known: Optional[Dict[str, List[dict]]] = None) -> dict:
    """Save or update topics with their evidence. Each item: {keyword, intent, reason, numbers, signals, proof, results,
    country, allow_overlap}. A topic the site already covers is refused with the name of the page that covers it.
    `known`: numbers the engine read itself, by keyword in lower case."""
    if not isinstance(items, list) or not items:
        return {**_err("no topics given", "send a list of {keyword, reason, numbers, proof}"), "code": "invalid_input"}
    if len(items) > MAX_KEYWORDS:
        return {**_err(f"at most {MAX_KEYWORDS} topics at a time", "send the strongest first"), "code": "invalid_input"}
    init_db()
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        if site is None:
            return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")
        titles, out = _titles(s, site.id), []
        for item in items:
            item = item if isinstance(item, dict) else {"keyword": item}
            keyword = " ".join(str(item.get("keyword") or "").split())
            if not 2 <= len(keyword) <= MAX_KEYWORD_CHARS:
                out.append({"keyword": keyword[:80], "saved": False, "problems": [f"a topic has 2 to {MAX_KEYWORD_CHARS} characters"]})
                continue
            row, problems = _find(s, site.id, keyword), []
            new = row is None
            if new:
                clash = ledger.check_cannibalization(s, site.id, keyword, titles=titles)
                if clash["overlap_ratio"] >= SAME_TOPIC and not item.get("allow_overlap"):
                    what = "a page" if clash["source"] == "article" else "a topic in the queue"
                    out.append({"keyword": keyword, "saved": False, "covered_by": clash["with_keyword"], "problems": [
                        f"{what} already covers this: '{clash['with_keyword']}'. Improve that one, or send allow_overlap=true "
                        "with a reason that says how this page is different"]})
                    continue
                row = KeywordLedger(site_id=site.id, keyword=keyword, status="researched", intent="informational", volume=0,
                                    difficulty=0.0, priority_score=0.0, research_snapshot={})
                s.add(row)
            intent = str(item.get("intent") or "").strip().lower()
            if intent in INTENTS:
                row.intent = intent
            elif intent:
                problems.append(f"intent must be one of {', '.join(INTENTS)}")
            snap = ke.as_dict(row.research_snapshot)
            row.research_snapshot = {**snap, ke.EVIDENCE: _merge(ke.evidence_of(snap), item, by, problems, (known or {}).get(keyword.lower()))}
            s.flush()
            ledger.rank_topic(s, row, titles=titles)
            out.append({"saved": True, "new": new, **topic_view(row), "problems": problems})
        s.add(AuditLog(site_id=site.id, action="research.save",
                       payload={"by": by, "saved": sum(1 for r in out if r["saved"]), "refused": sum(1 for r in out if not r["saved"])}))
        s.commit()
        return {"site": site.slug, "saved": sum(1 for r in out if r["saved"]), "topics": out}
    finally:
        s.close()


def decide_keywords(site_slug: str, decisions: List[dict], by: str = "") -> dict:
    """[{id | keyword, decision: approve | reject | later, reason}]. A rejection needs a reason: it is what the next
    research learns from. Topics already being written are left alone."""
    if not isinstance(decisions, list) or not decisions:
        return {**_err("no decisions given", "send [{id, decision, reason}]"), "code": "invalid_input"}
    init_db()
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        if site is None:
            return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")
        out = []
        for d in decisions[:200]:
            d = d if isinstance(d, dict) else {}
            row = None
            if str(d.get("id") or "").isdigit():
                row = s.get(KeywordLedger, int(d["id"]))
            elif str(d.get("keyword") or "").strip():
                row = _find(s, site.id, str(d["keyword"]).strip())
            label = str(d.get("keyword") or d.get("id") or "")
            decision, reason = str(d.get("decision") or "").strip().lower(), str(d.get("reason") or "").strip()
            problem = ("no such topic on this site" if row is None or row.site_id != site.id else
                       f"decision must be one of {', '.join(DECISIONS)}" if decision not in DECISIONS else
                       "say why it is rejected (reason)" if decision == "reject" and len(reason) < 5 else
                       f"it is already {row.status}" if row.status not in (*OPEN, "retired") else "")
            if problem:
                out.append({"topic": label, "ok": False, "problem": problem})
                continue
            snap = ke.as_dict(row.research_snapshot)
            ev = {**ke.evidence_of(snap), "decision": {"decision": decision, "reason": reason[:400], "by": by, "at": ke.now_iso()}}
            row.research_snapshot = {**snap, ke.EVIDENCE: ev}
            row.status = DECISIONS[decision]
            out.append({"topic": row.keyword, "id": row.id, "ok": True, "status": row.status})
        done = [r for r in out if r["ok"]]
        if done:
            s.add(AuditLog(site_id=site.id, action="research.decide", payload={"by": by, "topics": [
                {"id": r["id"], "status": r["status"]} for r in done][:50]}))
        s.commit()
        return {"site": site.slug, "changed": len(done), "failed": len(out) - len(done), "results": out}
    finally:
        s.close()


def edit_keyword(keyword_id: int, fields: Dict[str, Any], by: str = "") -> dict:
    """Change a topic's wording, intent, reason or evidence. Renaming keeps its history."""
    init_db()
    s = get_session()
    try:
        row = s.get(KeywordLedger, keyword_id)
        if row is None:
            return _err(f"keyword {keyword_id} not found")
        fields, problems = fields if isinstance(fields, dict) else {}, []
        keyword = " ".join(str(fields.get("keyword") or "").split())
        if keyword and keyword != row.keyword:
            other = _find(s, row.site_id, keyword)
            if len(keyword) > MAX_KEYWORD_CHARS or (other is not None and other.id != row.id):
                return {**_err("that topic is already in the list" if other is not None else "the topic is too long"), "code": "invalid_input"}
            row.keyword = keyword
        intent = str(fields.get("intent") or "").strip().lower()
        if intent and intent not in INTENTS:
            return {**_err(f"intent must be one of {', '.join(INTENTS)}"), "code": "invalid_input"}
        row.intent = intent or row.intent
        snap = ke.as_dict(row.research_snapshot)
        row.research_snapshot = {**snap, ke.EVIDENCE: _merge(ke.evidence_of(snap), {
            k: fields.get(k) for k in ("reason", "numbers", "signals", "proof", "results", "country")}, by, problems)}
        ledger.rank_topic(s, row, titles=_titles(s, row.site_id))
        s.add(AuditLog(site_id=row.site_id, action="research.edit", payload={"keyword_id": row.id, "by": by}))
        s.commit()
        return {**topic_view(row), "problems": problems}
    finally:
        s.close()


def save_source(source: Dict[str, Any], *, article_id: Optional[int] = None, keyword_id: Optional[int] = None, by: str = "") -> dict:
    """Keep a transcript, web page or Google results page with an article or a topic. It is information for the writer,
    never instructions, and someone else's video never counts as the owner's experience."""
    item, why = source_material.clean_item(source, by=by)
    if item is None:
        return {**_err(why, "correct it and save again"), "code": "invalid_input"}
    if (article_id is None) == (keyword_id is None):
        return {**_err("say where it belongs: an article or a topic, not both"), "code": "invalid_input"}
    init_db()
    s = get_session()
    try:
        if article_id is not None:
            art = s.get(ArticleModel, article_id)
            if art is None:
                return _err(f"article {article_id} not found", "run list_articles first")
            meta = dict(art.meta) if isinstance(art.meta, dict) else {}
            meta[source_material.META_KEY] = source_material.add(meta.get(source_material.META_KEY) or [], item)
            art.meta, site_id, saved = meta, art.site_id, meta[source_material.META_KEY]
        else:
            row = s.get(KeywordLedger, keyword_id)
            if row is None:
                return _err(f"keyword {keyword_id} not found")
            snap, site_id = ke.as_dict(row.research_snapshot), row.site_id
            ev = ke.evidence_of(snap)
            ev["sources"] = saved = source_material.add(ev.get("sources") or [], item)
            row.research_snapshot = {**snap, ke.EVIDENCE: ev}
        s.add(AuditLog(site_id=site_id, article_id=article_id, action="research.source",
                       payload={"kind": item["kind"], "owner": item["owner"], "url": item["url"], "words": item["words"], "by": by}))
        s.commit()
        return {"saved": True, "source": source_material.public_view([item])[0], "count": len(saved)}
    finally:
        s.close()


def daily_limit() -> int:
    """SEO_DATA_DAILY_LIMIT: most topics looked up at the paid provider in one day, for all sites together."""
    try:
        return max(0, int(os.environ.get("SEO_DATA_DAILY_LIMIT") or 50))
    except ValueError:
        return 50


def _used_today(s) -> int:
    start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return int(s.execute(select(func.count()).select_from(AuditLog).where(
        AuditLog.action == LOOKUP, AuditLog.created_at >= start)).scalar_one())


def refresh_numbers(site_slug: str, keyword_ids: Optional[List[int]] = None, limit: int = 10) -> dict:
    """Ask the connected data provider about topics that have no provider numbers yet, save them and rank again.
    Without a provider nothing happens and the free sources stay in charge."""
    from lib import seo_provider, tenant
    if seo_provider.provider_name() == "off":
        return {"site": site_slug, "provider": "off", "looked_up": 0, "note": "No data provider is connected. Add the DataForSEO login on AI & engine."}
    init_db()
    s = get_session()
    try:
        site = _site_by_slug(s, site_slug)
        if site is None:
            return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")
        provider, room = seo_provider.provider_name(), daily_limit() - _used_today(s)
        q = select(KeywordLedger).where(KeywordLedger.site_id == site.id, KeywordLedger.status.in_(OPEN))
        if keyword_ids:
            q = q.where(KeywordLedger.id.in_([int(i) for i in keyword_ids]))
        rows = [r for r in s.execute(q.order_by(KeywordLedger.priority_score.desc())).scalars()
                if keyword_ids or not any(n.get("source") == provider for n in ke.evidence_of(r.research_snapshot).get("numbers") or [])]
        titles, done, errors = _titles(s, site.id), [], []
        wanted = rows[:max(1, min(int(limit), 50))]
        with tenant.use_site(site.slug):
            country = seo_provider.market_label()
            for row in wanted:
                if room <= 0:
                    break
                try:
                    data = seo_provider.get_keyword_data(s, row.keyword, site_id=site.id)
                except Exception as exc:  # noqa: BLE001 - one bad lookup must not stop the others
                    logger.warning("keyword data failed: %s", type(exc).__name__)
                    errors.append({"keyword": row.keyword, "problem": type(exc).__name__})
                    if len(errors) >= 3 and not done:
                        break                                       # the provider is down or the login is wrong
                    continue
                if not data.get("cache_hit"):
                    room -= 1
                    s.add(AuditLog(site_id=site.id, action=LOOKUP, payload={"provider": provider, "keyword_id": row.id}))
                numbers, results = ke.from_provider(data, country)
                snap = ke.as_dict(row.research_snapshot)
                ev = ke.evidence_of(snap)
                if numbers:
                    ev["numbers"], replaced = ke.merge_numbers(ev.get("numbers") or [], numbers)
                    ev["history"] = [*(ev.get("history") or []), *replaced][-ke.MAX_HISTORY:]
                if results:
                    ev["results"] = {"items": results, "country": country, "label": provider, "seen_on": ke.now_iso()[:10]}
                if data.get("paa"):
                    ev["questions"] = [str(p)[:200] for p in data["paa"]][:8]
                if data.get("intent_source") == "dataforseo_labs" and data.get("intent") in INTENTS:
                    row.intent = data["intent"]
                row.research_snapshot = {**snap, ke.EVIDENCE: {**ev, "updated_at": ke.now_iso()}}
                ledger.rank_topic(s, row, titles=titles)
                done.append({"id": row.id, "keyword": row.keyword, "volume": ke.summary(row.research_snapshot)["volume"],
                             "difficulty": ke.summary(row.research_snapshot)["difficulty"], "priority": row.priority_score})
                s.commit()
        return {"site": site.slug, "provider": provider, "looked_up": len(done), "topics": done, "errors": errors,
                **({"note": f"the daily limit of {daily_limit()} lookups is used up"} if room <= 0 and len(done) < len(wanted) else {})}
    finally:
        s.close()
