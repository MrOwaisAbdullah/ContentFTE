"""Housekeeping inside the engine process, for a host that runs ONE container (Dokploy, a single VPS service):

    ENGINE_JOBS=1     retry queued custom-site deliveries, notice WordPress drafts that were published there,
                      post daily alerts, back up the database, weekly SEO update radar + Core Web Vitals

The same work as the compose `jobs` service (scripts/run_jobs.py), run by the engine itself so there is no third
container to deploy. Off unless ENGINE_JOBS=1. Safe with several workers: each job takes a database lease first, so
only one worker runs it per turn. The first pass of each job waits one interval, so a restart never triggers work.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Optional

log = logging.getLogger("contentfte.jobs")
DAILY_S = 24 * 3600
DRAFTS_EVERY_S = 3600
FIRST_DAILY_S = 3600
WEEKLY_S = 7 * DAILY_S
FIRST_WEEKLY_S = 7200


def enabled() -> bool:
    return (os.environ.get("ENGINE_JOBS") or "").strip().lower() in ("1", "true", "yes", "on")


def _mine(key: str, ttl: int) -> bool:
    """True when this worker should run the job now. No usable database lease -> run it (a duplicate is harmless:
    deliveries are idempotent, a second backup is just another file)."""
    from lib import lease
    return lease.claim(key, ttl=ttl) is not False


async def _outbox_loop(every: int) -> None:
    from scripts import run_jobs
    drafts_at = float("-inf")
    while True:
        await asyncio.sleep(every)
        try:
            if _mine("jobs:outbox", max(30, int(every * 0.8))):
                await asyncio.to_thread(run_jobs._run, "scripts/process_outbox.py")
            # About once an hour, on the outbox's turn so that a sleeping database is not woken a second time.
            if time.monotonic() - drafts_at >= DRAFTS_EVERY_S * 0.9:
                drafts_at = time.monotonic()
                if _mine("jobs:wp-drafts", int(DRAFTS_EVERY_S * 0.8)):
                    await asyncio.to_thread(run_jobs._run, "scripts/check_wp_drafts.py")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - the loop must outlive any one bad pass
            log.warning("outbox job failed: %s: %s", type(exc).__name__, exc)


async def _daily_loop() -> None:
    from scripts import run_jobs
    await asyncio.sleep(FIRST_DAILY_S)
    while True:
        try:
            if _mine("jobs:daily", int(DAILY_S * 0.8)):
                await asyncio.to_thread(run_jobs.daily)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.warning("daily job failed: %s: %s", type(exc).__name__, exc)
        await asyncio.sleep(DAILY_S)


async def _weekly_loop() -> None:
    from scripts import run_jobs
    await asyncio.sleep(FIRST_WEEKLY_S)
    while True:
        try:
            if _mine("jobs:weekly", int(WEEKLY_S * 0.8)):
                await asyncio.to_thread(run_jobs.weekly)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.warning("weekly job failed: %s: %s", type(exc).__name__, exc)
        await asyncio.sleep(WEEKLY_S)


def start() -> Optional[list]:
    """Start the job loops on the running event loop, or return None when ENGINE_JOBS is off."""
    if not enabled():
        return None
    from scripts import run_jobs
    loop = asyncio.get_running_loop()
    log.info("in-process jobs on: outbox every %ss, alerts + backup daily, update radar weekly", run_jobs.OUTBOX_EVERY_S)
    return [loop.create_task(_outbox_loop(run_jobs.OUTBOX_EVERY_S), name="contentfte-outbox"),
            loop.create_task(_daily_loop(), name="contentfte-daily"),
            loop.create_task(_weekly_loop(), name="contentfte-weekly")]
