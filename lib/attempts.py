"""Per-item attempt counting and quarantine for queue stages (PIPE-05).

The content stage always takes the FIRST `Generated=No` brief. If that brief is a "poison" row (one the model can
never turn into a passing draft), every scheduled run spends a full generation on it, fails, and the rows behind
it never get a turn - head-of-line blocking, paid for daily.

Failures are recorded in the audit log (no schema change) keyed by (stage, item). After `MAX_FAILURES` within the
window the item is QUARANTINED: the stage marks its queue row so the next run takes the next item, and the operator
is told. A success clears the count.

    record_failure("content", "best crm") -> 1, 2, 3 ...
    is_quarantined("content", "best crm")
    clear("content", "best crm")
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import delete, func, select

from lib.db import AuditLog, get_session, init_db

ACTION = "stage.item_failed"
RESET_ACTION = "stage.item_cleared"


def max_failures() -> int:
    try:
        return max(1, int(os.environ.get("QUEUE_MAX_FAILURES") or "3"))
    except ValueError:
        return 3


def window_days() -> int:
    try:
        return max(1, int(os.environ.get("QUEUE_FAILURE_WINDOW_DAYS") or "7"))
    except ValueError:
        return 7


def _since() -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=window_days())


def _count(session, stage: str, item: str) -> int:
    rows = session.execute(select(AuditLog.payload).where(
        AuditLog.action == ACTION, AuditLog.created_at >= _since())).scalars().all()
    return sum(1 for p in rows if isinstance(p, dict) and p.get("stage") == stage and p.get("item") == item)


def record_failure(stage: str, item: str, reason: str = "") -> int:
    """Record one failed attempt; returns how many failures this item now has in the window."""
    item = (item or "").strip().lower()
    if not item:
        return 0
    init_db()
    s = get_session()
    try:
        s.add(AuditLog(action=ACTION, payload={"stage": stage, "item": item, "reason": (reason or "")[:300]}))
        s.commit()
        return _count(s, stage, item)
    finally:
        s.close()


def failures(stage: str, item: str) -> int:
    item = (item or "").strip().lower()
    if not item:
        return 0
    init_db()
    s = get_session()
    try:
        return _count(s, stage, item)
    finally:
        s.close()


def is_quarantined(stage: str, item: str) -> bool:
    return failures(stage, item) >= max_failures()


def quarantined(stage: str) -> list[str]:
    """Every item of `stage` at or past the failure limit in the window (for stages whose queue row is picked by
    an agent rather than by code, so the agent can be told what to skip)."""
    init_db()
    s = get_session()
    try:
        rows = s.execute(select(AuditLog.payload).where(
            AuditLog.action == ACTION, AuditLog.created_at >= _since())).scalars().all()
    finally:
        s.close()
    counts: dict = {}
    for p in rows:
        if isinstance(p, dict) and p.get("stage") == stage and p.get("item"):
            counts[p["item"]] = counts.get(p["item"], 0) + 1
    limit = max_failures()
    return sorted(k for k, v in counts.items() if v >= limit)


def clear(stage: str, item: str) -> None:
    """A success wipes the item's failure history (the rows stay in the audit log; a reset marker outranks them)."""
    item = (item or "").strip().lower()
    if not item:
        return
    init_db()
    s = get_session()
    try:
        rows = s.execute(select(AuditLog).where(AuditLog.action == ACTION)).scalars().all()
        for r in rows:
            if isinstance(r.payload, dict) and r.payload.get("stage") == stage and r.payload.get("item") == item:
                r.payload = {**r.payload, "cleared": True, "stage": f"{stage}#cleared"}
        s.commit()
    finally:
        s.close()
