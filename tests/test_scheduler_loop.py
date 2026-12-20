"""The in-process scheduler loop (lib/scheduler_loop.py): interval parsing, off switch, and resilience."""
import asyncio

import pytest

from lib import scheduler_loop


@pytest.mark.parametrize("raw,expected", [
    ("", 600), ("10", 600), ("0", 0), ("-5", 0), ("abc", 600), ("0.5", 60), ("99999", 86400),
])
def test_interval_parsing(monkeypatch, raw, expected):
    monkeypatch.setenv("SCHEDULER_INTERVAL_MINUTES", raw)
    assert scheduler_loop.interval_seconds() == expected


def test_off_means_no_task(monkeypatch):
    monkeypatch.setenv("SCHEDULER_INTERVAL_MINUTES", "0")

    async def go():
        return scheduler_loop.start()

    assert asyncio.run(go()) is None


def test_a_failing_pass_does_not_stop_the_loop(monkeypatch):
    calls = []

    async def flaky_tick():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("db down")
        return [{"site": "a", "action": "generated"}]

    import lib.scheduler as sched
    monkeypatch.setattr(sched, "tick", flaky_tick)

    async def go():
        task = asyncio.create_task(scheduler_loop.run_forever(interval=0.01))
        while len(calls) < 3:
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(asyncio.wait_for(go(), timeout=5))
    assert len(calls) >= 3
