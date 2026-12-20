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


def test_neon_database_polls_half_hourly_unless_told_otherwise(monkeypatch):
    """A free Neon database sleeps after 5 idle minutes; a 10-minute poll would keep it awake all month."""
    from lib import scheduler_loop as sl
    monkeypatch.delenv("SCHEDULER_INTERVAL_MINUTES", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@ep-x-123.ap-southeast-1.aws.neon.tech/neondb")
    assert sl.interval_seconds() == 30 * 60
    monkeypatch.setenv("SCHEDULER_INTERVAL_MINUTES", "7")
    assert sl.interval_seconds() == 7 * 60, "an explicit value still wins"
    monkeypatch.delenv("SCHEDULER_INTERVAL_MINUTES")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db.internal/contentfte")
    assert sl.interval_seconds() == 10 * 60


def test_jobs_outbox_interval_follows_the_database_host(monkeypatch):
    import importlib
    import scripts.run_jobs as rj
    monkeypatch.delenv("OUTBOX_EVERY_MINUTES", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@ep-x.neon.tech/neondb")
    assert rj._outbox_every_s() == 30 * 60
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db.internal/x")
    assert rj._outbox_every_s() == 5 * 60
    monkeypatch.setenv("OUTBOX_EVERY_MINUTES", "2")
    assert rj._outbox_every_s() == 2 * 60
