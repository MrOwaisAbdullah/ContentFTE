"""Log, spend and stage-run reporting operations (ENG-22: split out of sdk/service.py)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from lib.db import Article, AuditLog, CostLedger, Site, get_session, init_db

from sdk.service_core import _clamp_limit, _iso, _scope_site, _site_cost_filter, budget_status, usage_status


def list_logs(kind: str = "", limit: int = 200, offset: int = 0, site_slug: str = "") -> dict:
    """Read-only logs view for the console (Sheets usage/audit parity).

    Returns audit rows (action-prefix filtered by `kind`: "usage" ->
    usage.model + usage.image rows, "publish" -> publish decisions; empty
    = all) plus the per-article cost ledger (llm|image|data|total).
    `offset` pages whichever list is surfaced — audit when `kind` selects
    one, the cost ledger when `kind` is "cost" or empty."""
    init_db()
    limit = _clamp_limit(limit, 200)
    s = get_session()
    try:
        site, bad = _scope_site(s, site_slug)
        if bad:
            return bad
        k = (kind or "").strip()
        offset = max(0, int(offset or 0))
        audit: list[dict] = []
        if k != "cost":
            aq = select(AuditLog)
            if site is not None:  # platform-wide rows (stage runs, usage) have no site and are excluded
                aq = aq.where(AuditLog.site_id == site.id)
            if k:
                aq = aq.where(AuditLog.action.startswith(k))
            audit_rows = s.execute(
                aq.order_by(AuditLog.id.desc()).limit(limit).offset(offset)
            ).scalars()
            audit = [{"id": a.id, "action": a.action, "article_id": a.article_id,
                      "payload": a.payload or {}, "created_at": _iso(a.created_at)}
                     for a in audit_rows]
        costs = []
        if not k or k == "cost":
            cq = select(CostLedger)
            if site is not None:
                cq = cq.where(_site_cost_filter(site.id))
            for c in s.execute(
                cq.order_by(CostLedger.id.desc())
                .limit(limit).offset(offset)
            ).scalars():
                costs.append({"id": c.id, "article_id": c.article_id, "kind": c.kind,
                              "amount_usd": c.amount_usd, "detail": c.detail or {},
                              "created_at": _iso(c.created_at)})
        return {"audit": audit, "costs": costs, "kind": k,
                "count": len(audit) + len(costs)}
    finally:
        s.close()



def get_spend_summary(site_slug: str = "") -> dict:
    """Aggregated spend summary computed entirely in SQL (§5.10-6).
    Returns WTD (week-to-date), MTD (month-to-date), and total spend."""
    init_db()
    s = get_session()
    try:
        now = datetime.now(timezone.utc)
        # Week start (Monday 00:00 UTC)
        day_of_week = now.weekday()
        wtd_start = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=day_of_week)
        # Month start (1st 00:00 UTC)
        mtd_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

        site, bad = _scope_site(s, site_slug)
        if bad:
            return bad
        site_id = site.id if site is not None else None

        base_q = select(func.coalesce(func.sum(CostLedger.amount_usd), 0.0)).where(CostLedger.kind != "total")
        if site_id:
            # Match directly or through article
            article_ids = select(Article.id).where(Article.site_id == site_id)
            base_q = base_q.where(
                (CostLedger.site_id == site_id) | (CostLedger.article_id.in_(article_ids))
            )

        wtd_spend = float(s.scalar(base_q.where(CostLedger.created_at >= wtd_start)) or 0.0)
        mtd_spend = float(s.scalar(base_q.where(CostLedger.created_at >= mtd_start)) or 0.0)
        total_spend = float(s.scalar(base_q) or 0.0)

        return {
            "site_slug": site_slug,
            **({"budget": budget_status(s, site), "usage": usage_status(s, site)} if site is not None else {}),
            "wtd_usd": round(wtd_spend, 4),
            "mtd_usd": round(mtd_spend, 4),
            "total_usd": round(total_spend, 4),
            "wtd_formatted": f"${wtd_spend:.2f}" if wtd_spend >= 1 else f"${wtd_spend:.4f}",
            "mtd_formatted": f"${mtd_spend:.2f}" if mtd_spend >= 1 else f"${mtd_spend:.4f}",
            "total_formatted": f"${total_spend:.2f}" if total_spend >= 1 else f"${total_spend:.4f}",
        }
    finally:
        s.close()



def record_stage_run(stage: str, *, ok: bool, detail: str = "",
                     duration_ms: int = 0,
                     started_at: datetime | None = None,
                     site_slug: str | None = None) -> None:
    """One `stage.run` audit row per finished stage run (console Wave 5).

    Written by the run route's background task — telemetry only: the caller
    treats a recording failure as non-fatal (it must never mask the stage
    outcome), and scheduled CI runs (`scripts/run_stage.py` on Actions)
    write this in their own environment, not here."""
    init_db()
    s = get_session()
    try:
        site_id = None
        slug = (site_slug or "").strip()
        if slug:
            try:
                site = s.execute(select(Site).where(Site.slug == slug)).scalar_one_or_none()
                if site is not None:
                    site_id = site.id
            except Exception:
                site_id = None
        s.add(AuditLog(site_id=site_id, action="stage.run", payload={
            "stage": stage,
            "ok": bool(ok),
            "detail": str(detail or "")[:400],
            "duration_ms": max(0, int(duration_ms or 0)),
            "started_at": _iso(started_at) or "",
            "site_slug": slug,
        }))
        s.commit()
    finally:
        s.close()



def list_stages(running: list[str] | None = None, limit: int = 200,
                site_slug: str | None = None) -> dict:
    """Read-only stages view for the console (Wave 5).

    Newest `stage.run` audit rows first (completed runs only — one row per
    finished run), a per-stage last-run rollup, and the caller-supplied live
    running set (process-local: whatever this engine instance has in
    flight right now)."""
    init_db()
    s = get_session()
    try:
        limit = max(1, min(int(limit or 200), 500))
        stmt = select(AuditLog).where(AuditLog.action == "stage.run")
        slug = (site_slug or "").strip()
        if slug:
            from sqlalchemy import or_
            site = s.execute(select(Site).where(Site.slug == slug)).scalar_one_or_none()
            if site is not None:
                stmt = stmt.where(or_(AuditLog.site_id == site.id,
                                     AuditLog.payload["site_slug"].as_string() == slug))
            else:
                stmt = stmt.where(AuditLog.payload["site_slug"].as_string() == slug)
        rows = s.execute(stmt.order_by(AuditLog.id.desc()).limit(limit)).scalars()
        history = []
        for r in rows:
            p = r.payload or {}
            history.append({
                "id": r.id,
                "stage": str(p.get("stage", "")),
                "ok": bool(p.get("ok", False)),
                "detail": str(p.get("detail", "")),
                "duration_ms": int(p.get("duration_ms") or 0),
                "started_at": str(p.get("started_at", "")),
                "finished_at": _iso(r.created_at),
            })
        last: dict[str, dict] = {}
        for h in history:
            last.setdefault(h["stage"], h)
        return {"running": sorted(running or []), "last": last,
                "history": history, "count": len(history)}
    finally:
        s.close()
