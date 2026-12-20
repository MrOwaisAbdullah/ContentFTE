"""One scheduling pass for every site that opted in (TEN-04). The engine already runs this itself every
SCHEDULER_INTERVAL_MINUTES (lib/scheduler_loop.py); use this script for a one-off pass or from cron.

    python scripts/scheduler_tick.py [--site my-blog]

A site opts in with Settings JSON  {"scheduler": {"enabled": true, "buffer": 1}}  plus its normal cadence settings
(posting_frequency, max_posts_per_cadence, auto_publish, require_approval, publish_mode). See lib/scheduler.py for
exactly what a pass does and what it will never do (it cannot skip approval, the quality gate, the cadence cap or the
spend cap). Prints one line per action; exit code 0.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.scheduler import tick  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--site", default="")
    ns = ap.parse_args()
    acts = asyncio.run(tick(only_site=ns.site))
    for a in acts:
        print({k: v for k, v in a.items() if v not in (None, "")})
    if not acts:
        print("nothing to do (no site has scheduler.enabled=true, or all are idle)")
