"""The built-in judge: it reviews what the writer made, sends its fixes back once, and never gets past the quote check."""
import asyncio
import json

import pytest

from lib.eval_gate import SUB_SCORES
from test_review_and_research import db  # noqa: F401 - the same throwaway database with one site

QUOTE = "Two people who cook every evening fill 30 litres"
BODY = "## Which size do you need?\n\n" + (QUOTE + " in about three days. ") * 40


def answer(score=94, quote=QUOTE):
    fixes = [] if score >= 90 else [{"score": n, "observation": "The cost part gives one price only", "change": "Compare it with a cheap plastic bin",
                                     "fail_check": "The section still has one price", "leading_indicator": "Clicks on cost searches"} for n in SUB_SCORES]
    return json.dumps({"scores": {n: {"score": score, "reason": "A real household example carries the point.", "quotes": [quote]} for n in SUB_SCORES},
                       "fixes": fixes, "summary": "Plain and useful."})


def judge(*answers):
    seen = []

    async def fn(prompt):
        seen.append(prompt)
        return answers[min(len(seen), len(answers)) - 1], {}
    fn.seen = seen
    return fn


def writer(body=BODY):
    seen = []

    async def fn(brief):
        seen.append(brief)
        return json.dumps({"Title": "Which kitchen bin size", "Summary": "How big a bin two people need.", "Generated Content": body + f"\n\nDraft {len(seen)}.", "status": "success"})
    fn.seen = seen
    return fn


@pytest.fixture
def art(db, monkeypatch):  # noqa: F811
    from lib import web_research

    async def nothing(*a, **k):
        return {"state": "off", "results": []}
    monkeypatch.setattr(web_research, "find", nothing)
    s = db.get_session()
    a = db.Article(site_id=1, title="Which kitchen bin size", status="briefed", meta={"keyword": "kitchen bin size"})
    s.add(a)
    s.commit()
    aid = a.id
    s.close()
    return aid


def _meta(db_, aid):
    s = db_.get_session()
    try:
        return dict(s.get(db_.Article, aid).meta or {})
    finally:
        s.close()


def test_a_new_draft_is_judged_and_needs_that_review(db, art, monkeypatch):  # noqa: F811
    from sdk import service
    monkeypatch.setenv("CONTENTFTE_JUDGE", "1")
    fn = judge(answer())
    monkeypatch.setattr(service, "_default_judge", fn)
    out = asyncio.run(service.generate_content(art, generate_fn=writer()))
    assert out["review"]["verdict"] == "ready" and len(fn.seen) == 1
    meta = _meta(db, art)
    assert meta["review_required"] and meta["reviews"][-1]["kind"] == "builtin" and meta["scores"]["source"] == "review"


def test_a_failing_draft_goes_back_to_the_writer_once(db, art, monkeypatch):  # noqa: F811
    from sdk import service
    monkeypatch.setenv("CONTENTFTE_JUDGE", "1")
    monkeypatch.setattr(service, "_default_judge", judge(answer(70), answer(70), answer(70)))
    write = writer()
    out = asyncio.run(service.generate_content(art, generate_fn=write))
    assert len(write.seen) == 2 and write.seen[1]["revision_feedback"][0].startswith("accuracy:")
    assert write.seen[1]["previous_draft"].endswith("Draft 1.")
    assert out["review"]["verdict"] == "revise" and "revision_request" not in _meta(db, art)


def test_an_invented_quote_is_refused_and_asked_again(db, art, monkeypatch):  # noqa: F811
    from sdk import service
    asyncio.run(service.generate_content(art, generate_fn=writer()))
    fn = judge(answer(quote="words that are nowhere in the draft"), answer())
    out = asyncio.run(service.judge_article(art, judge_fn=fn))
    assert out["saved"] and len(fn.seen) == 2 and "not in the draft" in fn.seen[1]


def test_a_judge_that_cannot_run_keeps_the_draft_unreviewed(db, art, monkeypatch):  # noqa: F811
    from sdk import service
    monkeypatch.setenv("CONTENTFTE_JUDGE", "1")

    async def broken(prompt):
        raise RuntimeError("no network")
    monkeypatch.setattr(service, "_default_judge", broken)
    out = asyncio.run(service.generate_content(art, generate_fn=writer()))
    assert out["status"] == "drafted" and out["review"]["error"]
    meta = _meta(db, art)
    assert meta["review_required"] and not meta.get("reviews")


def test_an_assistants_article_is_left_to_the_assistant(db, art, monkeypatch):  # noqa: F811
    from datetime import datetime, timezone

    from sdk import service
    monkeypatch.setenv("CONTENTFTE_JUDGE", "1")
    fn = judge(answer())
    monkeypatch.setattr(service, "_default_judge", fn)
    s = db.get_session()
    a = s.get(db.Article, art)
    a.meta = {**a.meta, "editor": {"active": True, "at": datetime.now(timezone.utc).isoformat()}}
    s.commit()
    s.close()
    out = asyncio.run(service.generate_content(art, generate_fn=writer()))
    assert "review" not in out and not fn.seen
