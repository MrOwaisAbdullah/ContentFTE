"""Process-wide count of successful sheet WRITES (PIPE-11).

`FallbackAgentRunner.run_with_fallback` retries a failed agent run on the next model. For an agent whose job is to
WRITE (the brief stage appends rows inside its loop), that retry replays the whole task: if the first model already
appended its row and then hit MaxTurnsExceeded, the second model appends it again. A plain counter lets the runner
see "something was written during that attempt" and refuse the replay instead of duplicating the write.

A module-level counter rather than a context variable on purpose: tool calls run in child tasks, and a context
variable set there is invisible to the runner that started them. Under concurrency it can only over-report (a write
by another run makes this run refuse a replay), which fails safe - the operator re-runs the stage.
"""
from __future__ import annotations

import threading

WRITE_ACTIONS = frozenset({"append_row", "insert_row", "update_row", "update_cell", "update_cells",
                           "delete_row", "clear_sheet"})

_lock = threading.Lock()
_count = 0


def note_mutation() -> None:
    global _count
    with _lock:
        _count += 1


def mutations() -> int:
    return _count


class RunReplayRefused(RuntimeError):
    """An agent run failed AFTER it had already written to the sheet; running it again would duplicate the write."""
