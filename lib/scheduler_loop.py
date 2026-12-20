"""Run the per-site scheduler inside the engine process, so choosing an automation level in the console works without
setting up a cron job (lib/scheduler.py; before this, only `scripts/scheduler_tick.py` run by hand or by cron ever
acted on a site).

    SCHEDULER_INTERVAL_MINUTES=10   # default; 0 turns the in-process loop off (use cron + scripts/scheduler_tick.py)

Safe with several workers or a cron job running too: `tick()` takes a per-site lease, so a site is never worked on by two
passes at once. The loop waits one interval BEFORE its first pass (a restart never triggers work by itself) and only
touches sites whose settings say `scheduler.enabled: true`, which the console writes only when an operator picks
"Write drafts for review" or "Autopilot".
"""
from __future__ import annotations

import asyncio
import logging
import os
from typing import Optional

log = logging.getLogger("contentfte.scheduler")

DEFAULT_MINUTES = 10


def interval_seconds() -> int:
    """Seconds between passes; 0 = the loop is off. Unparseable values fall back to the default; capped at a day."""
    raw = (os.environ.get("SCHEDULER_INTERVAL_MINUTES") or "").strip()
    try:
        minutes = float(raw) if raw else DEFAULT_MINUTES
    except ValueError:
        minutes = DEFAULT_MINUTES
    if minutes <= 0:
        return 0
    return int(max(1.0, min(minutes, 1440.0)) * 60)


async def run_forever(interval: Optional[int] = None) -> None:
    """Sleep, run one pass, repeat. A failing pass is logged and the loop carries on; cancellation stops it."""
    from lib.scheduler import tick

    every = interval_seconds() if interval is None else interval
    if every <= 0:
        return
    while True:
        await asyncio.sleep(every)
        try:
            for act in await tick():
                if act.get("action") not in ("skip",):
                    log.info("scheduler %s", {k: v for k, v in act.items() if v not in (None, "")})
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - the loop must outlive any one bad pass
            log.warning("scheduler pass failed: %s: %s", type(exc).__name__, exc)


def start() -> Optional[asyncio.Task]:
    """Start the loop on the running event loop, or return None when it is turned off."""
    if interval_seconds() <= 0:
        return None
    log.info("in-process scheduler on: a pass every %ss", interval_seconds())
    return asyncio.get_running_loop().create_task(run_forever(), name="contentfte-scheduler")
