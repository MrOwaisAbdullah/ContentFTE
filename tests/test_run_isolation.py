"""An article started from the console gets its own time limit, and writing it never freezes the API."""
import asyncio
import threading
import time
from datetime import datetime, timedelta

import pytest

from blog_agent import custom_runner as cr


class _Agent:
    name = "Content Generator Agent"
    model = None


def _runner(monkeypatch):
    monkeypatch.setattr(cr.FallbackAgentRunner, "_seed_usage_from_sheet", lambda self: None)
    r = cr.FallbackAgentRunner()

    async def available(name):
        return True

    async def nothing(*a, **k):
        return None

    monkeypatch.setattr(r, "is_model_available", available)
    monkeypatch.setattr(r, "_log_usage_to_sheet", nothing)
    monkeypatch.setattr(r, "get_model_by_name", lambda name: name)
    return r


def test_each_run_starts_its_own_clock(monkeypatch):
    r = _runner(monkeypatch)
    seen = []

    async def execute(agent, input_data, **kw):
        seen.append(dict(r._budget()))
        r._budget()["started"] = datetime.now() - timedelta(seconds=r.RUN_MAX_SECONDS + 400)     # a long time ago
        return "ok"

    monkeypatch.setattr(r, "_execute_agent_run", execute)

    async def two():
        return [await r.run_with_fallback(_Agent(), "a"), await r.run_with_fallback(_Agent(), "b")]

    assert asyncio.run(two()) == ["ok", "ok"]
    assert [b["calls"] for b in seen] == [1, 1]


def test_a_nested_agent_spends_its_callers_budget(monkeypatch):
    r = _runner(monkeypatch)
    calls = []

    async def execute(agent, input_data, **kw):
        calls.append(r._budget()["calls"])
        if input_data == "outer":
            await r.run_with_fallback(_Agent(), "inner")
        return "ok"

    monkeypatch.setattr(r, "_execute_agent_run", execute)
    asyncio.run(r.run_with_fallback(_Agent(), "outer"))
    assert calls == [1, 2]


def test_a_stage_budget_still_covers_all_its_runs(monkeypatch):
    r = _runner(monkeypatch)
    monkeypatch.setattr(r, "RUN_MAX_MODEL_CALLS", 1)

    async def execute(agent, input_data, **kw):
        return "ok"

    monkeypatch.setattr(r, "_execute_agent_run", execute)

    async def stage():
        r.reset_run_budget()
        await r.run_with_fallback(_Agent(), "a")
        await r.run_with_fallback(_Agent(), "b")

    with pytest.raises(cr.RunBudgetExceeded):
        asyncio.run(stage())


def test_model_clients_do_not_wait_ten_minutes(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    client = _runner(monkeypatch).get_openrouter_client()
    assert client.timeout == cr.MODEL_TIMEOUT_S and client.max_retries == 1


def test_blocking_work_while_writing_does_not_stop_the_api(monkeypatch):
    """The real route: a blocking call inside the run, and another request answered meanwhile."""
    import httpx
    from fastapi import FastAPI

    from sdk import server, service
    began, server_thread = threading.Event(), threading.get_ident()
    where = []

    async def slow(article_id, regenerate=False, pictures=True):
        where.append(threading.get_ident())
        began.set()
        time.sleep(1.5)          # what a slow WordPress or Sheets call does

    monkeypatch.setattr(service, "start_run", lambda aid, regenerate=False: {"id": aid, "started": True})
    monkeypatch.setattr(service, "run_instant_pipeline", slow)
    monkeypatch.setattr(server, "_check_site_key", lambda *a, **k: None)
    app = FastAPI()
    app.include_router(server.router)

    @app.get("/ping")
    async def ping():
        return {}

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            run = asyncio.create_task(c.post("/sdk/v1/articles/1/run"))
            while not began.is_set() and not run.done():       # a run that failed must not leave the test waiting
                await asyncio.sleep(0.01)
            t = time.monotonic()
            assert (await c.get("/ping")).status_code == 200
            waited = time.monotonic() - t
            await run
            return waited

    assert asyncio.run(go()) < 1.0
    assert where and where[0] != server_thread
