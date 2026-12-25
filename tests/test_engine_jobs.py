"""Work an assistant leaves for the engine: done once, by whoever claims it, and never for a request that is no longer wanted."""
import asyncio
import threading
from datetime import datetime, timedelta, timezone

import pytest


@pytest.fixture
def db(fresh_db, monkeypatch):
    d = fresh_db
    for name in ("ENGINE_WAKE_URL", "GOOGLE_CREDENTIALS", "SEARCH_CONSOLE_CREDENTIALS"):
        monkeypatch.delenv(name, raising=False)
    s = d.get_session()
    s.add(d.Site(slug="mine", name="Mine", base_url="https://mine.test", settings={}))
    s.commit()
    s.add(d.Article(site_id=1, title="Bins", status="briefed", content_md="", meta={"keyword": "bins"}))
    s.commit()
    s.close()
    return d


def change(d, aid, **fields):
    s = d.get_session()
    art = s.get(d.Article, aid)
    for k, v in fields.items():
        setattr(art, k, v)
    s.commit()
    s.close()


def test_a_job_is_done_once_even_with_two_workers(db, monkeypatch):
    from lib import engine_jobs as jobs
    ran = []
    monkeypatch.setattr(jobs, "_do", lambda job: ran.append(job["ref"]) or "")
    for i in range(6):
        jobs.add(jobs.IMAGES, i)
    jobs.add(jobs.IMAGES, 3)                                   # already waiting: not a second job
    assert jobs.waiting() == 6
    workers = [threading.Thread(target=jobs.run_pending) for _ in range(3)]
    [w.start() for w in workers]
    [w.join() for w in workers]
    assert sorted(ran) == ["0", "1", "2", "3", "4", "5"] and jobs.waiting() == 0


def test_one_bad_job_does_not_stop_the_next(db, monkeypatch):
    from lib import engine_jobs as jobs

    def do(job):
        if job["ref"] == "1":
            raise RuntimeError("boom")
        return ""
    monkeypatch.setattr(jobs, "_do", do)
    jobs.add(jobs.IMAGES, 1)
    jobs.add(jobs.IMAGES, 2)
    assert [(j["ref"], j["error"]) for j in jobs.run_pending()] == [("1", "RuntimeError: boom"), ("2", "")]


def test_an_old_ticket_starts_nothing(db, monkeypatch):
    from lib import engine_jobs as jobs
    from sdk import service
    monkeypatch.setattr(service, "run_instant_pipeline_in_thread", lambda *_: pytest.fail("must not write"))
    assert service.leave_for_engine(1, by="Claude")["started"]
    s = db.get_session()
    meta = dict(s.get(db.Article, 1).meta)
    s.close()
    assert meta["run"]["job"]
    change(db, 1, meta={**meta, "run": {**meta["run"], "job": "another"}})
    assert jobs.run_pending()[0]["error"] == "no longer wanted"


def test_a_job_nobody_picked_up_in_a_day_is_dropped(db, monkeypatch):
    from lib import engine_jobs as jobs
    jobs.add(jobs.IMAGES, 1)
    s = db.get_session()
    s.query(db.EngineJob).one().created_at = datetime.now(timezone.utc) - timedelta(hours=25)
    s.commit()
    s.close()
    assert jobs.waiting() == 0 and jobs.run_pending() == []


def test_the_engine_wakes_up_when_somebody_rings(db, monkeypatch):
    from lib import engine_jobs as jobs
    ran = threading.Event()
    monkeypatch.setattr(jobs, "_do", lambda _job: ran.set() or "")

    async def scene():
        task = asyncio.create_task(jobs.run_forever(every=3600))
        await asyncio.sleep(0.3)
        await asyncio.to_thread(jobs.add, jobs.IMAGES, 1)
        assert await asyncio.to_thread(ran.wait, 5)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    asyncio.run(scene())
    assert jobs._ring is None


def test_the_bell_is_open_and_says_nothing(db):
    from fastapi.testclient import TestClient

    import main
    c = TestClient(main.app)
    out = [c.post("/wake") for _ in range(25)]
    assert {(r.status_code, r.text) for r in out} == {(202, '{"ok":true}')}


def test_ringing_another_process_never_fails(db, monkeypatch):
    import requests

    from lib import engine_jobs as jobs
    rung = []
    monkeypatch.setenv("ENGINE_WAKE_URL", "http://engine:7860/wake")
    monkeypatch.setattr(requests, "post", lambda url, **_: rung.append(url))
    jobs.add(jobs.IMAGES, 1)
    assert rung == ["http://engine:7860/wake"]

    def down(*_a, **_k):
        raise requests.ConnectionError("no")
    monkeypatch.setattr(requests, "post", down)
    assert jobs.add(jobs.IMAGES, 2)


# ---- the copy of the search data
ROWS = [{"keys": ["bin size", "https://mine.test/a"], "clicks": 4, "impressions": 400, "position": 11.0},
        {"keys": ["steel bin", "https://mine.test/b"], "clicks": 0, "impressions": 900, "position": 34.0}]


def test_the_copy_sorts_searches_by_what_can_be_done_about_them():
    from datetime import date

    from lib.search_snapshot import build
    got = build([*ROWS, {"keys": ["rare", "https://mine.test/b"], "clicks": 0, "impressions": 3, "position": 8.0}, {"keys": ["no page"]}],
                {"clicks": 4, "ctr": 0.0030769}, date(2026, 9, 1), date(2026, 11, 30))
    assert [r["query"] for r in got["within_reach"]] == ["bin size"]                       # "rare" was seen three times: noise
    assert [r["query"] for r in got["far_away"]] == ["steel bin"]
    assert [p["page"] for p in got["seen_not_clicked"]] == ["https://mine.test/b"]          # the other one is clicked 1% of the time
    assert got["seen_not_clicked"][0] == {"page": "https://mine.test/b", "clicks": 0, "impressions": 903, "queries": 2}
    assert got["best_pages"][0]["page"] == "https://mine.test/a"
    assert got["queries"] == {"steel bin": 900, "bin size": 400, "rare": 3} and got["totals"] == {"clicks": 4.0, "ctr": 0.003}
    assert build([], None, date(2026, 9, 1), date(2026, 11, 30))["totals"] is None


def test_the_engine_copies_search_data_for_a_server_that_has_no_google_login(db, monkeypatch):
    from lib import engine_jobs as jobs, search_snapshot
    from sdk import service_editor as ops
    me = ops.Caller("Claude", 1, 1)
    assert ops.get_search_data(me, "")["state"] == "loading"
    fetched = []

    def refresh(slug):
        fetched.append(slug)
        return {}
    monkeypatch.setattr(search_snapshot, "refresh", refresh)
    jobs.run_pending()
    assert fetched == ["mine"]


def test_the_scheduler_never_approves_what_an_assistant_worked_on(db, monkeypatch):
    """Even on a site that approves and publishes by itself, and even when the engine wrote the text from its brief."""
    from lib.scheduler import tick
    from sdk import service
    asked, old = [], (datetime.now(timezone.utc) - timedelta(days=5)).isoformat()
    monkeypatch.setattr(service, "approve_article", lambda aid, **_: asked.append(aid) or {"error": "held", "code": "gate_failed"})

    async def write(aid):
        change(db, aid, status="drafted")
        return {"ok": True}
    monkeypatch.setattr(service, "generate_content", write)
    s = db.get_session()
    s.get(db.Site, 1).settings = {"scheduler": {"enabled": True, "buffer": 9}, "auto_publish": True, "require_approval": False}
    s.add_all([db.Article(site_id=1, title="Judged", status="drafted", content_md="x", meta={"sent_to_owner": {"by": "Claude"}}),
               db.Article(site_id=1, title="Left half way", status="drafted", content_md="x", meta={"editor": {"active": True, "at": old}}),
               db.Article(site_id=1, title="The engine's own", status="drafted", content_md="x", meta={})])
    s.commit()
    s.close()
    change(db, 1, meta={"keyword": "bins", "editor": {"active": True, "at": old, "by": "Claude"}})
    done = asyncio.run(tick())
    assert any(a["action"] == "generated" and a["article_id"] == 1 for a in done)
    assert asked == [4]


def test_the_scheduler_waits_while_an_assistant_is_at_work(db, monkeypatch):
    from lib.scheduler import tick
    from sdk import service
    monkeypatch.setattr(service, "generate_content", lambda _aid: pytest.fail("an assistant is working on it"))
    s = db.get_session()
    s.get(db.Site, 1).settings = {"scheduler": {"enabled": True, "buffer": 9}}
    s.commit()
    s.close()
    change(db, 1, meta={"keyword": "bins", "editor": {"active": True, "at": datetime.now(timezone.utc).isoformat(), "by": "Claude"}})
    assert not any(a["action"] == "generated" for a in asyncio.run(tick()))
