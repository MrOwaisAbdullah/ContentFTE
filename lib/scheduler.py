"""Per-site scheduler tick for the SDK-native pipeline (TEN-04).

The legacy pipeline is one GitHub Actions cron for ONE site: fixed times, no way to address a site, and every
site's `posting_frequency` / `max_posts_per_cadence` / `auto_publish` / `require_approval` settings were saved by the
console but never acted on. This tick acts on them, for every site that opts in:

    Site.settings["scheduler"] = {"enabled": true, "buffer": 1}

For each enabled site, in order:
  1. skip it entirely if its cadence is `manual`, or another tick holds its lease (two workers never double-run a site);
  2. GENERATE: keep `buffer` drafts waiting for review by generating the oldest `briefed` article (the monthly spend
     cap and the generate single-flight still apply inside `generate_content`);
  3. PUBLISH: only if the site is `auto_publish` and NOT `require_approval`, and its cadence window has room: approve
     the oldest waiting draft THROUGH THE QUALITY GATE, then publish it in the site's `publish_mode` with cadence
     enforced. A draft the gate refuses is held (never forced) and the next one gets its turn: the same text is not
     tried again until it changes or a day has passed. With HELD_LIMIT refused drafts waiting for the owner, no more
     are written. An article an assistant is working on is left alone. What an assistant worked on is never approved
     here; it waits for the owner, and the writing goes on until HELD_LIMIT of those wait.

Nothing here bypasses a control: approval, the gate, the cadence cap, the budget cap and single-flight are the
service's own. The engine runs it every SCHEDULER_INTERVAL_MINUTES (lib/scheduler_loop.py, default 10); cron /
Actions can also run `python scripts/scheduler_tick.py`. The console's automation choice (console/lib/automation.ts)
writes `scheduler.enabled`, `auto_publish` and `require_approval` together.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select

from lib import lease, review
from lib.db import Article, Site, get_session, init_db

WAITING = ("drafted", "generated")
HELD_LIMIT = 3
RECHECK_HOURS = 24          # what blocked a draft may be fixed outside its text (an answer, an offer, a setting)
# Errors that are not the brief's fault: they must not count toward quarantining it.
TRANSIENT_CODES = {"budget_exceeded", "article_limit_reached", "generation_in_progress",
                   "ai_not_configured", "ai_key_rejected", "ai_quota"}


def _hold_of(art: Article) -> Optional[dict]:
    """The scheduler's own note that the gate refused this exact text; None once the text has changed."""
    hold = (art.meta or {}).get("scheduler_hold") if isinstance(art.meta, dict) else None
    return hold if isinstance(hold, dict) and hold.get("content_hash") == review.article_hash(art) else None


def _resting(hold: Optional[dict], now: datetime) -> bool:
    try:
        return bool(hold) and now - datetime.fromisoformat(str(hold.get("at"))) < timedelta(hours=RECHECK_HOURS)
    except (TypeError, ValueError):
        return False


def _hold(article_id: int, reasons: List[str], now: datetime) -> None:
    s = get_session()
    try:
        art = s.get(Article, article_id)
        if art is not None:
            art.meta = {**(art.meta if isinstance(art.meta, dict) else {}), "scheduler_hold": {
                "content_hash": review.article_hash(art), "at": now.isoformat(), "reasons": [str(r)[:300] for r in reasons][:10]}}
            s.commit()
    finally:
        s.close()


def _attempt_stage(slug: str) -> str:
    return f"scheduler.generate:{slug}"


def _action(site: str, action: str, **extra: Any) -> Dict[str, Any]:
    return {"site": site, "action": action, **extra}


def _enabled(settings: dict) -> Optional[dict]:
    cfg = settings.get("scheduler") if isinstance(settings, dict) else None
    return cfg if isinstance(cfg, dict) and cfg.get("enabled") is True else None


async def _tick_site(slug: str, cfg: dict, now: datetime) -> List[Dict[str, Any]]:
    from sdk import service

    out: List[Dict[str, Any]] = []
    s = get_session()
    try:
        site = s.execute(select(Site).where(Site.slug == slug)).scalar_one()
        settings = dict(site.settings or {})
        cadence = service.get_site_cadence_status(s, site)
        if str(cadence.get("frequency") or "") == "manual":
            return [_action(slug, "skip", reason="cadence is manual")]
        try:
            buffer = max(0, min(10, int(cfg.get("buffer", 1))))
        except (TypeError, ValueError):
            buffer = 1
        ids = lambda status: [r[0] for r in s.execute(                                   # noqa: E731
            select(Article.id).where(Article.site_id == site.id, Article.status.in_(status))
            .order_by(Article.id.asc())).all()]
        rows = s.execute(select(Article).where(Article.site_id == site.id, Article.status.in_((*WAITING, "briefed")))
                         .order_by(Article.id.asc())).scalars().all()
        mine = [a for a in rows if not review.with_editor(a.meta, now)]
        holds = {a.id: h for a in mine if a.status in WAITING and (h := _hold_of(a))}
        waiting = [a.id for a in mine if a.status in WAITING and a.id not in holds]
        # What an assistant worked on goes to a person, whatever the site's automation level says.
        assisted = {a.id for a in mine if review.by_assistant(a.meta)}
        ready = [a.id for a in mine if a.status in WAITING and not _resting(holds.get(a.id), now) and a.id not in assisted]
        briefed = [a.id for a in mine if a.status == "briefed"]
        from lib import ledger
        briefed = ledger.order_articles_by_mix(s, site.id, briefed)
        publish_mode = str(settings.get("publish_mode") or "draft")
        auto = bool(settings.get("auto_publish", False)) and not bool(settings.get("require_approval", True))
        # Content rules: a person approves before publishing. While they block, the scheduler only publishes what
        # someone already approved; it never approves by itself, unless the owner turned that on for the site.
        from lib import content_rules
        rules = content_rules.settings_for(settings)
        person_only = rules["mode"] == "block" and rules["person_approves"]
        approved_ids = ids(("approved",))
        can_publish = bool(cadence.get("can_publish_now", True))
    finally:
        s.close()
    # On a site that runs by itself, a few assistant drafts waiting for the owner must not stop the writing.
    for_owner = [a for a in waiting if a in assisted] if auto and not person_only else []
    due = len(waiting) - (len(for_owner) if len(for_owner) < HELD_LIMIT else 0)

    if len(holds) >= HELD_LIMIT:
        out.append(_action(slug, "held_drafts", count=len(holds), reason="the quality check refused these; correct or delete "
                                                                          "them before more are written"))
    elif due < buffer and briefed:
        # PIPE-05 for the scheduler: a brief that keeps failing is skipped after QUEUE_MAX_FAILURES so the briefs
        # behind it still get generated, instead of paying for the same failing generation on every tick.
        from lib import attempts
        stage = _attempt_stage(slug)
        candidates = [a for a in briefed if not attempts.is_quarantined(stage, str(a))]
        skipped = len(briefed) - len(candidates)
        if skipped:
            out.append(_action(slug, "quarantined_briefs", count=skipped))
        if candidates:
            aid = candidates[0]
            res = await service.generate_content(aid)
            if "error" in res:
                code = str(res.get("code", "") or "")
                act = _action(slug, "generate_failed", article_id=aid, error=str(res["error"])[:200], code=code)
                if code not in TRANSIENT_CODES:
                    count = attempts.record_failure(stage, str(aid), str(res["error"]))
                    act["failures"] = count
                    if count >= attempts.max_failures():
                        act["quarantined"] = True
                out.append(act)
            else:
                attempts.clear(stage, str(aid))
                out.append(_action(slug, "generated", article_id=aid))
                waiting.append(aid)
                if aid not in assisted:
                    ready.append(aid)

    if not auto:
        if waiting:
            out.append(_action(slug, "waiting_for_approval", count=len(waiting)))
        return out
    if for_owner:
        out.append(_action(slug, "waiting_for_approval", count=len(for_owner), reason="an assistant worked on these"))
    if not can_publish:
        out.append(_action(slug, "hold", reason="cadence window is full", next=cadence.get("next_allowed_at")))
        return out
    if not (waiting or ready or (person_only and approved_ids)):
        return out

    if person_only:
        if not approved_ids:
            out.append(_action(slug, "waiting_for_approval", count=len(waiting), reason="a person approves"))
            return out
        aid = approved_ids[0]
    else:
        aid = None
        for candidate in ready[:HELD_LIMIT]:
            approved = service.approve_article(candidate, approved=True, note="auto-approved by the scheduler", via="scheduler")
            if "error" not in approved:
                aid = candidate
                break
            out.append(_action(slug, "held_by_gate", article_id=candidate, reason=str(approved["error"])[:300]))
            if approved.get("code") == "gate_failed":
                _hold(candidate, (approved.get("gate") or {}).get("blocking") or [str(approved["error"])], now)
        if aid is None:
            return out
    pub = service.publish_article(aid, mode=publish_mode, via="scheduler", enforce_cadence=True)
    if "error" in pub:
        out.append(_action(slug, "publish_failed", article_id=aid, error=str(pub["error"])[:200]))
    else:
        out.append(_action(slug, "published", article_id=aid, mode=publish_mode, live=pub.get("live")))
    return out


async def tick(now: Optional[datetime] = None, only_site: str = "") -> List[Dict[str, Any]]:
    """One scheduling pass over every opted-in site. Never raises; each site's outcome is a list of actions."""
    now = now or datetime.now(timezone.utc)
    init_db()
    from lib import platform_settings
    platform_settings.apply()                      # the scheduler also uses the keys saved in the console
    s = get_session()
    try:
        sites = [(r.slug, dict(r.settings or {})) for r in s.execute(select(Site).order_by(Site.id)).scalars()]
    finally:
        s.close()
    actions: List[Dict[str, Any]] = []
    for slug, settings in sites:
        cfg = _enabled(settings)
        if cfg is None or (only_site and slug != only_site):
            continue
        if lease.claim(f"tick:{slug}", ttl=1800) is False:
            actions.append(_action(slug, "skip", reason="another scheduler pass holds this site"))
            continue
        try:
            from lib import tenant
            with tenant.use_site(slug):                      # TEN-02: the whole pass speaks for this site
                actions += await _tick_site(slug, cfg, now)
        except Exception as exc:  # noqa: BLE001 - one site's failure must not stop the others
            actions.append(_action(slug, "error", error=f"{type(exc).__name__}: {str(exc)[:200]}"))
        finally:
            lease.release(f"tick:{slug}")
    return actions
