"""Work left for the engine by the assistant server (mcp_server/editor.py).

The assistant server can stand on the internet, so it has no AI key, no Google login and no master key. When an
assistant asks for something that needs them, a row goes into `engine_jobs` and the engine, which nobody outside can
reach, does the work:

    write   {article_id}   write or revise the article, then its pictures
    images  {article_id}   only the pictures (the text was written on the owner's PC)
    search  {site_slug}    read Search Console and keep a copy (lib/search_snapshot.py)

The engine looks once when it starts, whenever `POST /wake` rings, and otherwise as rarely as the scheduler: a free
Neon database sleeps between uses, and looking every minute would keep it awake all month. Ringing carries no data and
answers the same to everyone. A job is claimed with one conditional UPDATE, so two workers never run the same one.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import delete, func, select, update

from lib.db import EngineJob, get_session, init_db

log = logging.getLogger("contentfte.jobs")

WRITE, IMAGES, SEARCH = "write", "images", "search"
LANES = ((SEARCH,), (WRITE, IMAGES))
EXPIRES = timedelta(hours=24)            # older than this and never picked up: nobody is waiting for it any more
KEEP = timedelta(days=30)
WAKE_PATH = "/wake"
MAX_PER_PASS = 20

_ring: Optional[asyncio.Event] = None
_loop: Optional[asyncio.AbstractEventLoop] = None


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---- asking ----------------------------------------------------------------------------------------------------
def add(kind: str, ref: Any, data: Optional[Dict[str, Any]] = None) -> int:
    """Leave a job and ring the engine. The same job still waiting is not added twice."""
    init_db()
    s = get_session()
    try:
        waiting = s.execute(select(EngineJob).where(EngineJob.kind == kind, EngineJob.ref == str(ref), EngineJob.claimed_at.is_(None),
                                                    EngineJob.created_at > _now() - EXPIRES)).scalars().first()
        if waiting is not None:
            waiting.data = dict(data or {})
            job_id = waiting.id
        else:
            row = EngineJob(kind=kind, ref=str(ref), data=dict(data or {}))
            s.add(row)
            s.flush()
            job_id = row.id
        s.commit()
    finally:
        s.close()
    ring()
    return job_id


def ring() -> None:
    """Tell the engine there is work: directly when it runs in this process, else at ENGINE_WAKE_URL. A missed ring is
    not lost work, only later work."""
    if _ring is not None and _loop is not None:
        _loop.call_soon_threadsafe(_ring.set)
        return
    url = (os.environ.get("ENGINE_WAKE_URL") or "").strip()
    if not url:
        return
    try:
        import requests
        requests.post(url, timeout=3, allow_redirects=False)
    except Exception as exc:  # noqa: BLE001
        log.warning("could not wake the engine: %s", type(exc).__name__)


# ---- doing -----------------------------------------------------------------------------------------------------
def _take(kinds: Tuple[str, ...]) -> Optional[Dict[str, Any]]:
    """Claim the oldest waiting job of these kinds, or None."""
    s = get_session()
    try:
        for _ in range(5):
            row = s.execute(select(EngineJob).where(EngineJob.kind.in_(kinds), EngineJob.claimed_at.is_(None),
                                                    EngineJob.created_at > _now() - EXPIRES)
                            .order_by(EngineJob.id).limit(1)).scalar_one_or_none()
            if row is None:
                return None
            won = s.execute(update(EngineJob).where(EngineJob.id == row.id, EngineJob.claimed_at.is_(None)).values(claimed_at=_now()))
            s.commit()
            if won.rowcount == 1:
                return {"id": row.id, "kind": row.kind, "ref": row.ref, "data": dict(row.data or {})}
        return None
    finally:
        s.close()


def _finish(job_id: int, error: str = "") -> None:
    s = get_session()
    try:
        s.execute(update(EngineJob).where(EngineJob.id == job_id).values(done_at=_now(), error=error[:300]))
        s.commit()
    finally:
        s.close()


def _do(job: Dict[str, Any]) -> str:
    """Runs one job; returns what went wrong, "" when nothing did."""
    from sdk import service
    if job["kind"] == WRITE:
        article_id = int(job["ref"])
        if not service.is_waiting_for(article_id, str(job["data"].get("ticket") or "")):
            return "no longer wanted"
        out = service.run_instant_pipeline_in_thread(article_id, bool(job["data"].get("regenerate")))
    elif job["kind"] == IMAGES:
        out = service.stage_images(int(job["ref"]))
    elif job["kind"] == SEARCH:
        from lib import search_snapshot
        out = search_snapshot.refresh(job["ref"])
    else:
        return f"unknown kind {job['kind']}"
    return str(out.get("error") or "") if isinstance(out, dict) else ""


def run_pending(kinds: Tuple[str, ...] = (SEARCH, WRITE, IMAGES)) -> List[Dict[str, Any]]:
    """Do everything that waits, one after the other. Never raises: one bad job must not stop the next."""
    init_db()
    from lib import platform_settings
    platform_settings.apply()                       # keys saved in the console
    done: List[Dict[str, Any]] = []
    while len(done) < MAX_PER_PASS:
        job = _take(kinds)
        if job is None:
            break
        try:
            error = _do(job)
        except Exception as exc:  # noqa: BLE001
            log.exception("engine job %s failed", job["id"])
            error = f"{type(exc).__name__}: {exc}"
        _finish(job["id"], error)
        done.append({**job, "error": error})
    if done:
        s = get_session()
        try:
            s.execute(delete(EngineJob).where(EngineJob.created_at < _now() - KEEP))
            s.commit()
        finally:
            s.close()
    return done


def waiting() -> int:
    init_db()
    s = get_session()
    try:
        return int(s.execute(select(func.count()).select_from(EngineJob).where(EngineJob.claimed_at.is_(None),
                                                                               EngineJob.created_at > _now() - EXPIRES)).scalar_one())
    finally:
        s.close()


# ---- the engine's loop -----------------------------------------------------------------------------------------
def poll_seconds() -> int:
    """As often as the scheduler, so both use the database at the same moment."""
    from lib import scheduler_loop
    return scheduler_loop.interval_seconds() or scheduler_loop.default_minutes() * 60


async def run_forever(every: Optional[int] = None) -> None:
    global _ring, _loop
    _ring, _loop = asyncio.Event(), asyncio.get_running_loop()
    every = every or poll_seconds()
    start = time.monotonic()
    try:
        while True:
            _ring.clear()
            try:
                # Two lanes: reading search data takes seconds and must not wait for an article being written.
                for lane in await asyncio.gather(*(asyncio.to_thread(run_pending, kinds) for kinds in LANES)):
                    for job in lane:
                        log.info("engine job %s %s %s", job["kind"], job["ref"], job["error"] or "done")
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - the loop must outlive any one bad pass
                log.warning("engine jobs pass failed: %s: %s", type(exc).__name__, exc)
            try:
                await asyncio.wait_for(_ring.wait(), timeout=every - (time.monotonic() - start) % every)
            except asyncio.TimeoutError:
                pass
    finally:
        _ring = _loop = None


def start() -> asyncio.Task:
    return asyncio.get_running_loop().create_task(run_forever(), name="contentfte-engine-jobs")
