"""In-process housekeeping (lib/jobs_loop.py): off by default, runs the outbox job when on, one worker per turn."""
import asyncio

from lib import jobs_loop


def test_off_unless_engine_jobs_is_set(monkeypatch):
    monkeypatch.delenv("ENGINE_JOBS", raising=False)

    async def go():
        assert jobs_loop.start() is None
    asyncio.run(go())
    monkeypatch.setenv("ENGINE_JOBS", "1")
    assert jobs_loop.enabled()


def test_outbox_job_runs_when_this_worker_holds_the_lease(monkeypatch):
    import scripts.run_jobs as rj
    ran = []
    monkeypatch.setattr(rj, "_run", lambda *a: ran.append(a))
    monkeypatch.setattr(jobs_loop, "_mine", lambda key, ttl: key == "jobs:outbox")

    async def go():
        task = asyncio.get_running_loop().create_task(jobs_loop._outbox_loop(0.05))
        await asyncio.sleep(0.3)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    asyncio.run(go())
    assert ran and ran[0] == ("scripts/process_outbox.py",)


def test_a_worker_without_the_lease_does_nothing(monkeypatch):
    import scripts.run_jobs as rj
    ran = []
    monkeypatch.setattr(rj, "_run", lambda *a: ran.append(a))
    monkeypatch.setattr(jobs_loop, "_mine", lambda key, ttl: False)

    async def go():
        task = asyncio.get_running_loop().create_task(jobs_loop._outbox_loop(0.05))
        await asyncio.sleep(0.25)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    asyncio.run(go())
    assert ran == []
