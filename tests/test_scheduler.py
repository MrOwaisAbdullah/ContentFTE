"""TEN-04 / PIPE-05: the per-site scheduler tick skips a brief that keeps failing instead of blocking the site."""
import asyncio

import pytest


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'sched.db'}")
    monkeypatch.setenv("QUEUE_MAX_FAILURES", "2")
    import lib.db as d
    if d._engine is not None:
        d._engine.dispose()
    d._engine = None
    d._SessionLocal = None
    d.init_db()
    s = d.get_session()
    site = d.Site(slug="blog", name="Blog", settings={"scheduler": {"enabled": True, "buffer": 1},
                                                      "posting_frequency": "daily"})
    s.add(site)
    s.commit()
    for title in ("poison", "good"):
        s.add(d.Article(site_id=site.id, title=title, status="briefed"))
    s.commit()
    s.close()
    yield d
    if d._engine is not None:
        d._engine.dispose()
    d._engine = None
    d._SessionLocal = None


def _patch_generate(monkeypatch, fail_ids, code=""):
    from sdk import service
    calls = []

    async def fake_generate(aid):
        calls.append(aid)
        if aid in fail_ids:
            return {"error": "model produced nothing", "code": code}
        return {"ok": True}

    monkeypatch.setattr(service, "generate_content", fake_generate)
    return calls


def test_a_failing_brief_is_quarantined_and_the_next_one_gets_its_turn(db, monkeypatch):
    from lib.scheduler import tick
    calls = _patch_generate(monkeypatch, fail_ids={1})
    a1 = asyncio.run(tick())
    a2 = asyncio.run(tick())
    assert calls == [1, 1]
    assert any(a.get("quarantined") for a in a2)
    a3 = asyncio.run(tick())
    assert calls == [1, 1, 2]                                  # the poison brief no longer blocks the queue
    assert any(a["action"] == "quarantined_briefs" for a in a3)
    assert any(a["action"] == "generated" and a["article_id"] == 2 for a in a3)
    assert a1[0]["failures"] == 1


def test_budget_errors_do_not_count_against_the_brief(db, monkeypatch):
    from lib.scheduler import tick
    calls = _patch_generate(monkeypatch, fail_ids={1}, code="budget_exceeded")
    for _ in range(4):
        asyncio.run(tick())
    assert calls == [1, 1, 1, 1]                               # never quarantined: the spend cap is not its fault
