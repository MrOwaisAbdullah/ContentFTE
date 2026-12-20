"""The engine's scheduled housekeeping in one long-running process, for a container (docker-compose `jobs` service)
or any host without cron:

    python scripts/run_jobs.py

  every 5 minutes   retry queued custom-site deliveries        (scripts/process_outbox.py)
  once a day        post operational alerts to Discord          (scripts/alerts_check.py)
  once a day        back up the database, keep the last N       (scripts/backup_db.py; BACKUP_KEEP, default 14,
                                                                 into BACKUP_DIR, default /backups)

The per-site writing/publishing scheduler is NOT here: the engine runs it itself (lib/scheduler_loop.py).
A job that fails is logged and tried again at its next turn; the loop never exits. Nothing secret is printed.
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
log = logging.getLogger("contentfte.jobs")

OUTBOX_EVERY_S = 5 * 60
DAILY_EVERY_S = 24 * 3600


def _run(*args: str) -> None:
    try:
        done = subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, text=True, timeout=900)
        tail = (done.stdout or "").strip().splitlines()[-3:]
        if done.returncode != 0:
            log.warning("%s failed (exit %s): %s", args[0], done.returncode, " | ".join(
                (done.stderr or "").strip().splitlines()[-3:]))
        elif tail:
            log.info("%s: %s", args[0], " | ".join(tail))
    except Exception as exc:  # noqa: BLE001 - a job must never kill the loop
        log.warning("%s could not run: %s", args[0], type(exc).__name__)


def daily() -> None:
    _run("scripts/alerts_check.py")
    _run("scripts/backup_db.py", "--dir", os.environ.get("BACKUP_DIR") or "/backups",
         "--keep", os.environ.get("BACKUP_KEEP") or "14")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    next_outbox = time.monotonic() + OUTBOX_EVERY_S
    next_daily = time.monotonic() + 3600            # first daily run an hour after start, not on every restart
    log.info("jobs running: outbox every %ss, alerts + backup daily", OUTBOX_EVERY_S)
    while True:
        now = time.monotonic()
        if now >= next_outbox:
            _run("scripts/process_outbox.py")
            next_outbox = now + OUTBOX_EVERY_S
        if now >= next_daily:
            daily()
            next_daily = now + DAILY_EVERY_S
        time.sleep(15)


if __name__ == "__main__":
    main()
