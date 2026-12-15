"""PIPE-05: a poison brief is quarantined instead of blocking the queue every day."""
import asyncio

import pytest


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'att.db'}")
    monkeypatch.setenv("OPENROUTER_API_KEY", "t")
    monkeypatch.setenv("GEMINI_API_KEY", "t")
    monkeypatch.setenv("TAVILY_API_KEY", "t")
    import lib.db as d
    if d._engine is not None:
        d._engine.dispose()
    d._engine = None
    d._SessionLocal = None
    yield d
    if d._engine is not None:
        d._engine.dispose()
    d._engine = None
    d._SessionLocal = None


def test_failures_accumulate_per_item_clear_on_success_and_never_cross_items(db, monkeypatch):
    from lib import attempts
    monkeypatch.setenv("QUEUE_MAX_FAILURES", "3")
    assert attempts.record_failure("content", "Best CRM", "boom") == 1
    assert attempts.record_failure("content", "best crm") == 2             # case-insensitive
    assert attempts.record_failure("content", "other kw") == 1
    assert attempts.is_quarantined("content", "best crm") is False
    assert attempts.record_failure("content", "best crm") == 3
    assert attempts.is_quarantined("content", "best crm") is True
    assert attempts.is_quarantined("content", "other kw") is False
    assert attempts.is_quarantined("post", "best crm") is False             # another stage
    attempts.clear("content", "best crm")
    assert attempts.failures("content", "best crm") == 0 and attempts.is_quarantined("content", "best crm") is False
    assert attempts.record_failure("content", "") == 0 and attempts.failures("content", "") == 0


def _stage(monkeypatch, rs, inner):
    sheet = []

    def fake_sheet(**kw):
        sheet.append(kw)
        a = kw["action"]
        if a == "find_row_by_key":
            return {"status": "success", "found": True, "row_index": 4, "data": {"Keyword/Topic": "poison kw"}}
        if a == "get_row":
            return {"status": "success", "data": ["Keyword/Topic", "Generated", "Other"]}
        return {"status": "success"}

    monkeypatch.setattr(rs, "manage_sheet_data", fake_sheet)
    monkeypatch.setattr(rs, "_run_content_inner", inner)
    notes = []
    monkeypatch.setattr(rs, "_notify_discord_status", lambda stage, success, detail="", **k: notes.append((stage, success, detail)))
    return sheet, notes


def test_the_third_failure_quarantines_the_brief_and_tells_the_operator(db, monkeypatch):
    from scripts import run_stage as rs
    monkeypatch.setenv("QUEUE_MAX_FAILURES", "3")

    async def boom():
        raise RuntimeError("model never produces a passing draft")

    sheet, notes = _stage(monkeypatch, rs, boom)
    for expected_quarantine in (False, False, True):
        with pytest.raises(RuntimeError):
            asyncio.run(rs.run_content())
        quarantined = [c for c in sheet if c["action"] == "update_cell"]
        assert bool(quarantined) is expected_quarantine
    cell = [c for c in sheet if c["action"] == "update_cell"][0]
    assert cell["row_index"] == 4 and cell["col_index"] == 2 and cell["data"] == "Quarantined"
    assert notes and "quarantined" in notes[-1][2] and "poison kw" in notes[-1][2]


def test_a_successful_run_clears_the_count(db, monkeypatch):
    from lib import attempts
    from scripts import run_stage as rs
    attempts.record_failure("content", "poison kw")
    attempts.record_failure("content", "poison kw")

    async def ok():
        return None

    _stage(monkeypatch, rs, ok)
    asyncio.run(rs.run_content())
    assert attempts.failures("content", "poison kw") == 0


# ---- PIPE-15: a killed run's keyword claim expires instead of leaking forever -----------------------------------------
def test_a_stale_keyword_claim_counts_as_free_and_a_fresh_one_does_not(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from tools.sheet_tool import claim_is_live
    monkeypatch.setenv("KEYWORD_CLAIM_TTL_HOURS", "6")
    now = datetime(2026, 11, 2, 12, 0, tzinfo=timezone.utc)
    iso = lambda h: (now - timedelta(hours=h)).isoformat()                    # noqa: E731
    assert claim_is_live({"claimed_at": iso(1)}, now) is True                 # a run may still be on it
    assert claim_is_live({"claimed_at": iso(7)}, now) is False                # the run died: reclaim
    assert claim_is_live({}, now) is False and claim_is_live({"claimed_at": ""}, now) is False
    assert claim_is_live({"claimed_at": "garbage"}, now) is False             # never lose a keyword over a bad stamp
    assert claim_is_live({"claimed_at": (now - timedelta(hours=1)).replace(tzinfo=None).isoformat()}, now) is True


def test_the_ledger_claim_skips_live_claims_but_takes_expired_ones(db, monkeypatch):
    from datetime import datetime, timedelta, timezone
    import tools.sheet_tool as st
    from lib.db import KeywordLedger, Site, get_session, init_db
    init_db()
    s = get_session()
    try:
        site = Site(slug="claimsite", name="C")
        s.add(site)
        s.commit()
        stale = (datetime.now(timezone.utc) - timedelta(hours=9)).isoformat()
        fresh = datetime.now(timezone.utc).isoformat()
        s.add_all([KeywordLedger(site_id=site.id, keyword="live", research_snapshot={"claimed_at": fresh}, status="researched"),
                   KeywordLedger(site_id=site.id, keyword="orphaned", research_snapshot={"claimed_at": stale}, status="researched")])
        s.commit()
    finally:
        s.close()
    monkeypatch.setattr(st, "_pg_site", lambda session: session.query(Site).filter_by(slug="claimsite").one())
    for k in list(st._keyword_claim):
        st._keyword_claim[k] = None
    out = st._pg_keyword_claim()
    assert out.get("selected_keyword") == "orphaned"                          # the dead run's keyword is back in play
    for k in list(st._keyword_claim):
        st._keyword_claim[k] = None


# ---- PIPE-04: the Published flag is written by Python once Sanity has confirmed the post ------------------------------
def _sheet(rows, headers=("Title", "Published")):
    calls = []

    def fake(**kw):
        calls.append(kw)
        a = kw["action"]
        if a == "find_row_by_key":
            row = rows.get(kw["key_value"])
            return {"status": "success", "found": bool(row), "row_index": 5, "data": row or {}}
        if a == "get_row":
            return {"status": "success", "data": list(headers)}
        return {"status": "success"}
    return fake, calls


def test_the_flag_is_set_only_for_a_confirmed_post_and_only_once():
    from blog_agent.posting_agent import ensure_published_flag
    fake, calls = _sheet({"my post": {"Title": "my post", "Published": "No"}})
    assert ensure_published_flag("my post", {"post_id": "post-my-post"}, sheet=fake) == "set"
    upd = [c for c in calls if c["action"] == "update_cell"][0]
    assert upd["row_index"] == 5 and upd["col_index"] == 2 and upd["data"] == "Yes"
    # no confirmed post id -> never touch the sheet
    fake2, calls2 = _sheet({"my post": {"Title": "my post", "Published": "No"}})
    assert ensure_published_flag("my post", {}, sheet=fake2) == "skipped" and calls2 == []
    assert ensure_published_flag("", {"post_id": "x"}, sheet=fake2) == "skipped"
    # the model already flipped it: leave it alone
    fake3, calls3 = _sheet({"my post": {"Title": "my post", "Published": "Yes"}})
    assert ensure_published_flag("my post", {"post_id": "x"}, sheet=fake3) == "already"
    assert not [c for c in calls3 if c["action"] == "update_cell"]


def test_a_missing_row_or_a_sheet_error_never_breaks_a_successful_publish():
    from blog_agent.posting_agent import ensure_published_flag
    fake, _ = _sheet({})
    assert ensure_published_flag("unknown", {"post_id": "x"}, sheet=fake) == "skipped"

    def boom(**kw):
        raise RuntimeError("quota")

    assert ensure_published_flag("my post", {"post_id": "x"}, sheet=boom) == "failed"
    nohdr, _ = _sheet({"my post": {"Published": "No"}}, headers=("Title", "Other"))
    assert ensure_published_flag("my post", {"post_id": "x"}, sheet=nohdr) == "failed"


def test_the_sanity_slug_is_a_stable_function_of_its_input():
    from tools.tools import canonical_slug
    assert canonical_slug("Brand_Consistency  In Social-Media!", "t") == "brand-consistency-in-social-media"
    assert canonical_slug("brand-consistency-in-social-media", "t") == "brand-consistency-in-social-media"
    a = canonical_slug("Some Weird__slug--", "t")
    assert canonical_slug(a, "t") == a                                       # idempotent
    assert canonical_slug(None, "My Great Post: A Guide") == "my-great-post-a-guide"
    assert canonical_slug("   ", "Title Here") == "title-here"
    assert canonical_slug("", "") == "untitled"
    assert len(canonical_slug("word " * 60, "t")) <= 80
    assert canonical_slug("人工智能 指南", "t") not in ("", "untitled")


# ---- PIPE-11: no replay on another model once an attempt has already written ---------------------------------------------
def _runner(models):
    from blog_agent import custom_runner as cr
    r = object.__new__(cr.FallbackAgentRunner)
    r.LLM_MODELS = [{"name": m, "model": m, "provider": "gemini"} for m in models]
    r.LAST_RESORT_MODELS = []
    r.RUN_MAX_MODEL_CALLS = r.RUN_MAX_SECONDS = 0
    r.reset_run_budget()
    r._sort_models_by_performance = lambda: list(r.LLM_MODELS)
    r.provider_unavailable_until = {}

    async def avail(name):
        return True

    async def inc(name):
        return None

    async def stats(*a, **k):
        return None

    r.is_model_available, r.increment_usage, r._update_provider_stats = avail, inc, stats
    r._log_usage_to_sheet = stats
    r.get_model_by_name = lambda name: name
    return r


def test_a_failed_attempt_that_already_wrote_is_not_replayed_on_the_next_model():
    from blog_agent import custom_runner as cr
    from lib import run_state
    r = _runner(["m1", "m2"])
    runs = []

    async def fake_exec(agent, input_data, **kw):
        runs.append(agent.model)
        run_state.note_mutation()                       # m1 appends its row ...
        raise cr.MaxTurnsExceeded("max turns exceeded by the model")   # ... then runs out of turns

    r._execute_agent_run = fake_exec
    agent = type("A", (), {"name": "Brief Agent", "model": None})()
    with pytest.raises(run_state.RunReplayRefused):
        asyncio.run(r.run_with_fallback(agent, "go", max_retries=1))
    assert runs == ["m1"]                                # m2 never ran, so the row was written once


def test_a_failed_attempt_that_wrote_nothing_still_falls_back():
    from blog_agent import custom_runner as cr
    r = _runner(["m1", "m2"])
    runs = []

    async def fake_exec(agent, input_data, **kw):
        runs.append(agent.model)
        if len(runs) == 1:
            raise cr.MaxTurnsExceeded("max turns exceeded by the model")
        return "done"

    r._execute_agent_run = fake_exec
    agent = type("A", (), {"name": "Brief Agent", "model": None})()
    assert asyncio.run(r.run_with_fallback(agent, "go", max_retries=1)) == "done"
    assert runs == ["m1", "m2"]


def test_only_successful_sheet_writes_are_counted(monkeypatch):
    import tools.sheet_tool as st
    from lib import run_state
    inner_results = iter([{"status": "success"}, {"status": "error"}, {"status": "success"}])
    wrapped = st._count_writes(lambda worksheet_name, action, **kw: next(inner_results))
    before = run_state.mutations()
    wrapped("ws", "append_row")                         # success write  -> counted
    wrapped("ws", "append_row")                         # failed write   -> not counted
    wrapped(worksheet_name="ws", action="get_all_records")   # a read     -> not counted
    assert run_state.mutations() == before + 1


def test_quarantined_lists_items_past_the_limit(db, monkeypatch):
    from lib import attempts
    monkeypatch.setenv("QUEUE_MAX_FAILURES", "2")
    attempts.record_failure("post", "Poison Post")
    attempts.record_failure("post", "Poison Post")
    attempts.record_failure("post", "flaky post")
    attempts.record_failure("content", "other")
    attempts.record_failure("content", "other")
    assert attempts.quarantined("post") == ["poison post"]
    attempts.clear("post", "poison post")
    assert attempts.quarantined("post") == []
