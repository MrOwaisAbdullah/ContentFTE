"""Notice posts that were sent to WordPress as drafts and have been published there since (sdk/service_delivery.py).

    python scripts/check_wp_drafts.py

Run about once an hour by the engine's own jobs loop (ENGINE_JOBS=1) or by scripts/run_jobs.py. Reads WordPress only;
in the engine's database it saves the publish date and the public address, then tells the search engines.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main() -> int:
    from sdk import service
    out = service.check_drafts()
    print(f"{out['waiting']} draft(s) waiting in WordPress, {len(out['went_live'])} now live, "
          f"{out['failed']} could not be checked")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
