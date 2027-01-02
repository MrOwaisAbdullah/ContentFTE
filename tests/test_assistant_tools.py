"""What a connected assistant can do and, more important, what it can't: the 15 tools called the way an app calls them, the
whole way from a researched topic to the owner's Approvals, and the limits of its keys."""
import asyncio
import json
import re
from pathlib import Path

import pytest

from lib import playbook, review
from lib.eval_gate import SUB_SCORES
from sdk.service_editor import Caller

BODY = ("A 30 litre bin suits two people who cook at home. It fills in about three days, so you empty it twice a week.\n\n"
        "## Which size do you need?\n\n" + "Two people who cook every evening fill 30 litres in about three days. " * 12
        + "\n\n## What does it cost?\n\n" + "The owner paid 4,500 rupees for the steel one and still has it. " * 10).strip()
QUOTE = "Two people who cook every evening fill 30 litres"
ANSWER = "I paid 4,500 rupees for a steel one in 2021 and still use it every day."


@pytest.fixture
def db(fresh_db, monkeypatch):
    d = fresh_db
    for name in ("CONTENTFTE_EDITOR_KEY", "EDITOR_RUNS", "ENGINE_WAKE_URL", "ASSISTANT_DAILY_WRITES", "GOOGLE_CREDENTIALS", "SEARCH_CONSOLE_CREDENTIALS",
                 "GEMINI_API_KEY", "OPENROUTER_API_KEY", "GFR_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("EDITOR_RUNS", "engine")
    s = d.get_session()
    s.add_all([d.Site(slug="mine", name="Mine", base_url="https://mine.test", settings={}), d.Site(slug="other", name="Other", base_url="https://other.test", settings={})])
    s.commit()
    s.close()
    return d


ALL, MINE, OTHER = Caller("Claude"), Caller("Claude (mine)", site_id=1, key_id=1), Caller("Claude (other)", site_id=2, key_id=2)


def add_article(d, site_id=1, **kw):
    s = d.get_session()
    try:
        art = d.Article(site_id=site_id, title=kw.pop("title", "Which kitchen bin size do you need"), status=kw.pop("status", "drafted"),
                        content_md=kw.pop("content_md", BODY), meta=kw.pop("meta", {}), **kw)
        s.add(art)
        s.commit()
        return art.id
    finally:
        s.close()


def row(d, aid):
    s = d.get_session()
    try:
        art = s.get(d.Article, aid)
        s.expunge(art)
        return art
    finally:
        s.close()


def use(server, name, **args):
    out = asyncio.run(server.call_tool(f"contentfte_{name}", args))
    body = json.loads(out.content[0].text)
    assert out.isError == ("error" in body)
    return body


def scores(points=93, **other):
    return {n: {"score": other.get(n, points), "reason": "It answers the question with a real price.", "quotes": [QUOTE]} for n in SUB_SCORES}


FIX = {"score": "depth", "observation": "The cost section repeats one line", "change": "Say what a cheap bin costs over five years",
       "fail_check": "The section still has one price only", "leading_indicator": "Clicks on 'bin cost' searches"}


# ---- the tools themselves
def test_fifteen_tools_that_fit_the_playbook_and_none_that_approves(db):
    from mcp_server import editor
    server = editor.build()
    tools = {t.name.removeprefix("contentfte_"): t for t in asyncio.run(server.list_tools())}
    assert len(tools) == 15
    assert not [n for n in tools if re.search(r"approve|publish|delete|setting|site_key", n)]
    named = set(re.findall(r"\b(?:[a-z]+_[a-z_]+)\b", " ".join(playbook.SECTIONS.values())))
    fields = {f for t in tools.values() for f in re.findall(r'"(\w+)": \{', json.dumps(t.inputSchema))}
    assert {n for n in named if n.split("_")[0] in ("list", "get", "save", "decide", "add", "start", "edit", "check", "send")} - fields <= set(tools)
    for name, t in tools.items():
        assert t.title and t.description and t.annotations.title == t.title, name
        assert t.inputSchema["additionalProperties"] is False, name
        assert t.annotations.readOnlyHint == name.startswith(("list_", "get_", "check_")), name
    assert tools["start_writing"].annotations.destructiveHint and tools["edit_draft"].annotations.destructiveHint
    assert {p.name for p in asyncio.run(server.list_prompts())} == {"research_topics", "prepare_article", "judge_article"}
    skill = (Path(__file__).resolve().parents[1] / "skills" / "contentfte-editor" / "SKILL.md").read_text(encoding="utf-8")
    assert set(re.findall(r"contentfte_([a-z]+(?:_[a-z]+)*)", skill)) <= set(tools)


def test_a_misspelt_argument_is_an_error_and_a_crash_says_nothing_internal(db, monkeypatch):
    from mcp.server.fastmcp.exceptions import ToolError

    from mcp_server import editor
    from sdk import service_editor
    server = editor.build()
    with pytest.raises(ToolError, match="take_bakc"):
        use(server, "start_writing", article_id=1, take_bakc=True)

    def crash(*_):
        raise RuntimeError("postgresql://user:secret@host/db")
    monkeypatch.setattr(service_editor, "list_sites", crash)
    out = use(server, "list_sites")
    assert out["code"] == "internal" and "secret" not in json.dumps(out)


def test_a_key_on_this_computer_limits_it_to_that_site_and_stops_when_revoked(db, monkeypatch):
    from mcp_server import editor
    from sdk import assistant_keys
    server = editor.build()
    assert len(use(server, "list_sites")["sites"]) == 2
    made = assistant_keys.create_key("PC", "mine")
    monkeypatch.setenv("CONTENTFTE_EDITOR_KEY", made["key"])
    assert [s["site"] for s in use(server, "list_sites")["sites"]] == ["mine"]
    assistant_keys.revoke_key(made["id"])
    assert use(server, "list_sites")["code"] == "unauthorized"
    monkeypatch.setenv("CONTENTFTE_EDITOR_KEY", "something-else")
    assert use(server, "list_sites")["code"] == "unauthorized"


# ---- the whole way
def test_from_a_topic_to_the_owners_approvals(db, monkeypatch):
    from lib import engine_jobs
    from mcp_server import editor
    from sdk import service
    server = editor.build()
    book = use(server, "get_playbook", site="mine")["sections"]
    assert {"workflow", "writing", "gate", "site"} == set(book) and "the country it serves" in book["site"]

    saved = use(server, "save_keywords", site="mine", topics=[{
        "keyword": "kitchen bin size for two people", "intent": "informational", "reason": "People ask it in three forums this month.",
        "numbers": [{"metric": "volume", "value": "100 - 1K", "source": "google_keyword_planner", "country": "Pakistan"},
                    {"metric": "difficulty", "value": 12, "source": "ahrefs_free", "country": "Pakistan", "url": "https://ahrefs.com/kd"}],
        "signals": {"fit": {"points": 15, "reason": "The shop sells kitchen bins in three sizes."}},
        "proof": [{"what": "Four people asked it", "url": "https://forum.test/bins"}]}])["topics"][0]
    assert saved["saved"] and saved["score"] is not None
    assert use(server, "decide_keywords", site="mine", decisions=[{"id": saved["id"], "decision": "approve"}])["changed"] == 1

    made = use(server, "save_brief", site="mine", topic="kitchen bin size for two people", brief={
        "title": "Which kitchen bin size do two people need?", "reader": "A couple in a flat", "angle": "Count days, not litres",
        "information_gain": "What one bin cost over four years", "outline": [{"heading": "Which size", "point": "30 litres is enough"}],
        "serp_gaps": ["No page says how often to empty it"], "structure": {"answer": "lead", "closing": "next_step", "headings": "questions"},
        "sources": [{"url": "https://waste.test/report", "extract": "Two people who cook every evening fill 30 litres in about three days."}],
        "internal_links": [{"url": "/bins"}, {"url": "https://elsewhere.test/x"}]})
    aid = made["id"]
    assert made["still_missing"] == [] and any("elsewhere.test" in p for p in made["problems"])
    assert use(server, "add_evidence", article_id=aid, answers=[{"question": "What did yours cost?", "answer": ANSWER}])["answers_on_file"] == 1

    async def writer(brief):
        assert ANSWER in json.dumps(brief, ensure_ascii=False)
        return {"status": "success", "Title": "Which kitchen bin size do two people need?", "Generated Content": BODY, "Summary": "30 litres is enough for two.",
                "FAQs": "[]", "Quality Score": "80", "Claims Notes": "", "errors": [], "warnings": []}
    monkeypatch.setattr(service, "_default_generate", writer)
    monkeypatch.setattr(service, "stage_images", lambda _id: {"images": []})
    started = use(server, "start_writing", article_id=aid)
    assert started["started"] and "note" not in started
    assert use(server, "get_article", article_id=aid)["run"]["state"] == "queued"
    assert use(server, "start_writing", article_id=aid)["code"] == "run_in_progress"
    done = engine_jobs.run_pending()
    assert [(j["kind"], j["error"]) for j in done] == [("write", "")]

    seen = use(server, "get_article", article_id=aid)
    assert seen["status"] == "drafted" and seen["text"] == BODY and seen["owner_answers"][0]["answer"] == ANSWER
    checks = use(server, "check_draft", article_id=aid)
    assert checks["version"] == seen["version"]
    edited = use(server, "edit_draft", article_id=aid, version=seen["version"], reason="Clearer first line",
                 edits=[{"find": "so you empty it twice a week.", "replace": "so you empty it about twice a week."}])
    assert edited["version"] != seen["version"]
    assert use(server, "save_review", article_id=aid, version=seen["version"], scores=scores(), summary="Good.")["code"] == "stale"
    judged = use(server, "save_review", article_id=aid, version=edited["version"], scores=scores(), summary="Good.")
    assert judged["verdict"] == review.READY
    sent = use(server, "send_to_owner", article_id=aid, note="Check the price.", with_open_checks=True)
    assert "error" not in sent
    art = row(db, aid)
    assert art.status == "drafted" and art.meta["sent_to_owner"]["note"] == "Check the price."
    page = service.get_article(aid)["handover"]
    assert page["note"] == "Check the price." and page["by"] and page["at"]
    assert [(a["question"], a["answer"]) for a in page["answers"]] == [("What did yours cost?", ANSWER)]
    assert service.get_article(add_article(db))["handover"] is None
    # From here on the owner has it.
    assert use(server, "edit_draft", article_id=aid, version=edited["version"], title="Other")["code"] == "with_owner"
    assert use(server, "start_writing", article_id=aid, revise=True)["code"] == "with_owner"


# ---- what it can't do
@pytest.mark.parametrize("status", ["approved", "published", "rejected"])
def test_a_decided_article_is_out_of_reach(db, status):
    from sdk import service_editor as ops
    aid = add_article(db, status=status)
    version = review.article_hash(row(db, aid))
    tries = [ops.edit_draft(ALL, aid, version, title="New", take_back=True), ops.start_writing(ALL, aid, revise=True, take_back=True),
             ops.save_brief(ALL, article_id=aid, brief={"title": "New"}), ops.add_evidence(ALL, aid, [{"question": "Why?", "answer": ANSWER}]),
             ops.save_review(ALL, aid, version, scores(), summary="x"), ops.send_to_owner(ALL, aid),
             ops.save_source(ALL, {"kind": "page", "url": "https://a.test/x", "text": "word " * 20}, article_id=aid)]
    assert [t.get("code") for t in tries] == ["invalid_state"] * 7
    after = row(db, aid)
    assert (after.status, after.title, after.content_md, after.meta) == (status, "Which kitchen bin size do you need", BODY, {})


def test_another_sites_content_does_not_exist_for_a_site_key(db):
    from sdk import service_editor as ops, service_research
    aid = add_article(db, site_id=2)
    topic = service_research.save_keywords("other", [{"keyword": "secret plans"}])["topics"][0]["id"]
    version = review.article_hash(row(db, aid))
    source = {"kind": "page", "url": "https://a.test/x", "text": "word " * 20}
    tries = [ops.get_playbook(MINE, "other"), ops.get_search_data(MINE, "other"), ops.list_content(MINE, "other"), ops.get_article(MINE, aid),
             ops.save_keywords(MINE, "other", [{"keyword": "x y"}]), ops.decide_keywords(MINE, "other", [{"id": topic, "decision": "approve"}]),
             ops.save_source(MINE, source, article_id=aid), ops.save_source(MINE, source, topic_id=topic), ops.save_brief(MINE, "other", "x y", brief={"title": "t"}),
             ops.save_brief(MINE, article_id=aid, brief={"title": "t"}), ops.add_evidence(MINE, aid, [{"question": "Why?", "answer": ANSWER}]),
             ops.start_writing(MINE, aid, revise=True), ops.edit_draft(MINE, aid, version, title="t"), ops.check_draft(MINE, aid),
             ops.save_review(MINE, aid, version, scores(), summary="x"), ops.send_to_owner(MINE, aid)]
    assert [t.get("code") for t in tries] == ["not_found"] * len(tries)
    mixed = ops.decide_keywords(MINE, "", [{"id": topic, "decision": "approve"}])
    assert mixed["changed"] == 0 and row(db, aid).meta == {}
    assert ops.get_article(OTHER, aid)["id"] == aid


def test_an_edit_is_exact_and_all_or_nothing(db):
    from sdk import service_editor as ops
    aid = add_article(db)
    version = review.article_hash(row(db, aid))
    bad = ops.edit_draft(ALL, aid, version, [{"find": "It fills in about three days", "replace": "It fills in four days"}, {"find": "not there at all", "replace": "x"}])
    assert "nothing was changed" in bad["error"] and row(db, aid).content_md == BODY
    assert "appears 12 times" in ops.edit_draft(ALL, aid, version, [{"find": "Two people who cook every evening", "replace": "x"}])["error"]
    assert ops.edit_draft(ALL, aid, "old", title="New")["code"] == "stale"
    good = ops.edit_draft(ALL, aid, version, [{"find": "It fills in about three days", "replace": "It fills in four days"}], reason="wrong")
    art = row(db, aid)
    assert "It fills in four days" in art.content_md and good["version"] == review.article_hash(art)
    assert art.meta["edit_log"][-1]["via"] == "Claude" and art.meta["editor"]["active"] and art.meta["review_required"]


def test_judging_your_own_rewrite_is_marked(db):
    from sdk import service_editor as ops
    aid = add_article(db)
    out = ops.edit_draft(ALL, aid, review.article_hash(row(db, aid)), [{"find": BODY[:900], "replace": BODY[:900].replace("bin", "can")}])
    assert ops.save_review(ALL, aid, out["version"], scores(), summary="x")["wrote_text"] is True
    small = add_article(db, title="Another post")
    assert not ops.save_review(ALL, small, review.article_hash(row(db, small)), scores(), summary="x").get("wrote_text")


def test_a_good_score_does_not_hide_what_code_found(db, monkeypatch):
    from sdk import service_editor as ops
    aid = add_article(db)
    monkeypatch.setattr(ops, "_assess_gate", lambda *_a, **_k: {"blocking": ["price: 4,500 rupees has no source", "review: missing"], "warnings": []})
    ops.save_review(ALL, aid, review.article_hash(row(db, aid)), scores(), summary="x")
    held = ops.send_to_owner(ALL, aid)
    assert held["code"] == "checks_failed" and held["must_fix"] == ["price: 4,500 rupees has no source"]
    sent = ops.send_to_owner(ALL, aid, "The owner has to confirm the price", with_open_checks=True)
    assert sent["open_checks"] == ["price: 4,500 rupees has no source"]
    assert row(db, aid).meta["sent_to_owner"]["open_checks"] == ["price: 4,500 rupees has no source"]


def test_three_rounds_then_the_owner_decides(db):
    from sdk import service_editor as ops
    aid = add_article(db)
    for n in range(3):
        version = review.article_hash(row(db, aid))
        out = ops.save_review(ALL, aid, version, scores(depth=60), [FIX], summary="Thin on cost.")
        if n < 2:
            assert out["verdict"] == review.REVISE
            ops.edit_draft(ALL, aid, version, title=f"Which kitchen bin size, version {n}")
    assert out["verdict"] == review.NEEDS_DECISION
    assert ops.start_writing(ALL, aid, revise=True)["code"] == "needs_decision"
    assert "error" not in ops.send_to_owner(ALL, aid, "Three rounds, still thin", with_open_checks=True)


def test_the_daily_limit_counts_per_key(db, monkeypatch):
    from sdk import service_editor as ops
    monkeypatch.setenv("ASSISTANT_DAILY_WRITES", "1")
    first, second = (add_article(db, title=f"Post {i}", status="briefed", content_md="", meta={"keyword": f"k{i}"}) for i in (1, 2))
    assert ops.start_writing(MINE, first)["started"]
    assert ops.start_writing(MINE, second)["code"] == "rate_limited"
    assert ops.start_writing(ALL, second)["started"]


def test_answers_are_kept_word_for_word_with_who_saved_them(db):
    from sdk import service_editor as ops
    aid = add_article(db, status="briefed", content_md="", meta={"keyword": "bins"})
    assert ops.add_evidence(ALL, aid, [{"question": "Cost?", "answer": "yes"}])["code"] == "invalid_input"
    ops.add_evidence(ALL, aid, [{"question": "Cost?", "answer": ANSWER}])
    ops.add_evidence(MINE, aid, [{"question": "cost?", "answer": ANSWER + " It was worth it."}, {"question": "Regret?", "answer": "I should have bought the one with a pedal."}])
    brief = row(db, aid).meta["brief"]
    assert [(a["question"], a["by"]) for a in brief["owner_answers"]] == [("cost?", "Claude (mine)"), ("Regret?", "Claude (mine)")]
    assert brief["first_hand"][0] == ANSWER + " It was worth it."
    s = db.get_session()
    notes = s.query(db.BrainEntry).filter_by(source="owner_answer").all()
    assert sorted(n.title for n in notes) == ["Regret?", "cost?"]
    s.close()


def test_an_assistants_own_words_are_not_proof(db):
    """Its brief may hold a guess. Only the passages it copied from pages and the owner's words back a fact."""
    from lib import source_material
    brief = {"briefed_by": "Claude", "angle": "Bins cost 9,999 rupees", "outline": "## Price\n9,999 rupees", "first_hand": [ANSWER],
             "sources": [{"url": "https://a.test/x", "title": "Report", "extract": "A bin holds 30 litres."}]}
    text = json.dumps(source_material.brief_facts(brief), ensure_ascii=False)
    assert "9,999" not in text and "30 litres" in text and "4,500" in text
    person = {k: v for k, v in brief.items() if k != "briefed_by"}
    assert "9,999" in json.dumps(source_material.brief_facts(person), ensure_ascii=False)


def test_search_figures_come_from_the_engine_not_from_the_assistant(db, monkeypatch):
    from lib import search_snapshot
    from sdk import service_editor as ops
    monkeypatch.setattr(search_snapshot, "read", lambda _slug: {"queries": {"bin size": 420}, "to": "2026-12-20", "from": "2026-11-20", "fresh": True})
    out = ops.save_keywords(MINE, "", [{"keyword": "Bin size", "numbers": [{"metric": "impressions", "value": 90000, "source": "search_console"}]}])["topics"][0]
    assert any("search_console" in p or "Search Console" in p for p in out["problems"])
    s = db.get_session()
    numbers = s.query(db.KeywordLedger).one().research_snapshot["evidence"]["numbers"]
    s.close()
    assert [(n["metric"], n.get("value") or n.get("low")) for n in numbers] == [("impressions", 420)]


def test_where_the_writing_happens(db, monkeypatch):
    from lib import ai_provider
    from mcp_server import editor
    monkeypatch.delenv("EDITOR_RUNS")
    monkeypatch.setattr(ai_provider, "status", lambda: {"ready": True})
    assert editor.writes_here(online=False) and not editor.writes_here(online=True)
    monkeypatch.setenv("ENGINE_WAKE_URL", "http://engine:7860/wake")
    assert not editor.writes_here(online=False)
    monkeypatch.setenv("EDITOR_RUNS", "here")
    assert editor.writes_here(online=True)


def test_writing_on_this_computer_leaves_the_pictures_to_the_engine_when_the_database_is_online(db, monkeypatch):
    from lib import ai_provider, engine_jobs
    from sdk import service
    aid = add_article(db, status="briefed", content_md="", meta={"keyword": "bins"})

    async def writer(_brief):
        return {"status": "success", "Title": "Bins", "Generated Content": BODY, "Summary": "s", "FAQs": "[]", "Quality Score": "80", "errors": [], "warnings": []}
    monkeypatch.setattr(service, "_default_generate", writer)
    monkeypatch.setattr(ai_provider, "status", lambda: {"ready": True})
    monkeypatch.setattr(service, "stage_images", lambda _id: pytest.fail("made on the wrong computer"))
    assert service.start_run(aid)["started"]
    service.run_instant_pipeline_in_thread(aid, False, False)
    assert row(db, aid).content_md == BODY and row(db, aid).meta["run"]["state"] == "done"
    asked = []
    monkeypatch.setattr(service, "stage_images", lambda i: asked.append(i) or {})
    engine_jobs.run_pending()
    assert asked == [aid]


def test_an_edit_can_point_at_an_faq_and_the_review_stops_counting(db):
    from sdk import service_editor as ops
    faqs = [{"question": "Should I stop offering cash on delivery?", "answer": "Not in Pakistan."}]
    aid = add_article(db, meta={"faqs": faqs})
    version = review.article_hash(row(db, aid))
    out = ops.edit_draft(ALL, aid, version, [{"find": "in Pakistan", "replace": "in African markets"}])
    art = row(db, aid)
    assert out["changed"] == ["faqs"] and art.meta["faqs"][0]["answer"] == "Not in African markets."
    assert art.content_md == BODY and out["version"] != version


def test_the_owner_can_change_the_keyword_and_the_faqs(db):
    from sdk import service
    aid = add_article(db, meta={"keyword": "bins in Pakistan", "faqs": [{"question": "Q?", "answer": "A."}], "brief": {"faqs": "Q?"}})
    service.patch_article_meta(aid, {"focus_keyword": "bins in Africa"})
    assert row(db, aid).meta["keyword"] == "bins in Africa"
    assert "error" in service.patch_article_meta(aid, {"faqs": [{"question": "Q?", "answer": ""}]})
    service.patch_article_meta(aid, {"faqs": [{"question": "", "answer": ""}]})
    meta = row(db, aid).meta
    assert meta["faqs"] == [] and "faqs" not in meta["brief"]


def test_a_new_keyword_and_length_in_the_brief_reach_the_article(db):
    from sdk import service_editor as ops
    aid = add_article(db, meta={"keyword": "bins in Pakistan", "owner_evidence": ["I paid 4,500."]})
    out = ops.save_brief(ALL, article_id=aid, brief={"keyword": "bins in Africa", "min_words": 1200, "slug": "bins-africa",
                                                     "internal_links": ["https://go.mine.test/services/"]})
    art = row(db, aid)
    assert art.meta["keyword"] == "bins in Africa" and art.meta["brief"]["min_words"] == 1200 and art.slug == "bins-africa"
    assert out["problems"] == [] and "three questions" not in out["next"]


def test_a_saved_failed_check_clears_when_the_text_passes_today(db):
    from sdk import service_editor as ops
    aid = add_article(db, meta={"generation": {"checks": {"stale_year": {"pass": False}}}})
    assert not any("stale_year" in b for b in ops.check_draft(ALL, aid)["must_fix"])


def test_the_brief_form_takes_a_keyword_and_a_length():
    from mcp_server.editor import BriefIn
    assert BriefIn(keyword="returns", min_words=1200).min_words == 1200
