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
     the oldest waiting draft THROUGH THE QUALITY GATE (a draft the gate refuses is held and reported, never forced),
     then publish it in the site's `publish_mode` with cadence enforced.

Nothing here bypasses a control: approval, the gate, the cadence cap, the budget cap and single-flight are the
service's own. The engine runs it every SCHEDULER_INTERVAL_MINUTES (lib/scheduler_loop.py, default 10); cron /
Actions can also run `python scripts/scheduler_tick.py`. The console's automation choice (console/lib/automation.ts)
writes `scheduler.enabled`, `auto_publish` and `require_approval` together.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select

from lib import lease
from lib.db import Article, Site, get_session, init_db

WAITING = ("drafted", "generated")
# Errors that are not the brief's fault: they must not count toward quarantining it.
TRANSIENT_CODES = {"budget_exceeded", "article_limit_reached", "generation_in_progress",
                   "ai_not_configured", "ai_key_rejected", "ai_quota"}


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
        waiting, briefed = ids(WAITING), ids(("briefed",))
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

    if len(waiting) < buffer and briefed:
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

    if not auto:
        if waiting:
            out.append(_action(slug, "waiting_for_approval", count=len(waiting)))
        return out
    if not can_publish:
        out.append(_action(slug, "hold", reason="cadence window is full", next=cadence.get("next_allowed_at")))
        return out
    if not waiting:
        return out

    if person_only:
        if not approved_ids:
            out.append(_action(slug, "waiting_for_approval", count=len(waiting), reason="a person approves"))
            return out
        aid = approved_ids[0]
    else:
        aid = waiting[0]
        approved = service.approve_article(aid, approved=True, note="auto-approved by the scheduler", via="scheduler")
        if "error" in approved:
            out.append(_action(slug, "held_by_gate", article_id=aid, reason=str(approved["error"])[:300]))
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
