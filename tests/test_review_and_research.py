"""The second brain's side of the engine: topics saved with proof, drafts judged with quotes, fixes sent back, and an
approval gate that knows whether the text it sees is the text that was judged."""
import asyncio
import json

import pytest

from lib import review
from lib.eval_gate import SUB_SCORES

BODY = ("A 30 litre bin suits two people. " * 3 + "\n\n## Which size do you need?\n\n"
        + "Two people who cook every evening fill 30 litres in about three days. " * 30
        + "\n\n## What does it cost?\n\n" + "The owner paid 4,500 rupees for the steel one and still has it. " * 25)
QUOTE = "Two people who cook every evening fill 30 litres"


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'review.db'}")
    monkeypatch.setenv("QUALITY_GATE_ENFORCE", "1")
    import lib.db as d
    if d._engine is not None:
        d._engine.dispose()
    d._engine = d._SessionLocal = None
    d.init_db()
    s = d.get_session()
    s.add(d.Site(slug="blog", name="Blog", base_url="https://blog.test", settings={}))
    s.commit()
    s.close()
    yield d
    if d._engine is not None:
        d._engine.dispose()
    d._engine = d._SessionLocal = None


def add_article(d, **kw):
    s = d.get_session()
    try:
        art = d.Article(site_id=1, title=kw.pop("title", "Which kitchen bin size do you need"), status=kw.pop("status", "drafted"),
                        content_md=kw.pop("content_md", BODY), meta=kw.pop("meta", {}), **kw)
        s.add(art)
        s.commit()
        return art.id
    finally:
        s.close()


def read(d, aid):
    s = d.get_session()
    try:
        art = s.get(d.Article, aid)
        return art.status, dict(art.meta or {}), art.content_md
    finally:
        s.close()


def verdict(points=93, fixes=(), **scores):
    return {"scores": {n: {"score": scores.get(n, points), "reason": "It answers the question with a real price.", "quotes": [QUOTE]}
                       for n in SUB_SCORES}, "fixes": list(fixes), "summary": "Solid."}


FIX = {"score": "depth", "observation": "The cost section repeats one line", "change": "Say what a cheap bin costs over five years",
       "fail_check": "The section still has one price only", "leading_indicator": "Clicks on 'bin cost' searches"}


# ---- judging
def test_an_invented_quote_or_a_vague_fix_is_refused(db):
    from sdk import service
    aid = add_article(db)
    raw = verdict(depth=70)
    raw["scores"]["voice"]["quotes"] = ["This sentence was never in the draft at all"]
    out = service.save_review(aid, raw, by="tester")
    assert out["code"] == "invalid_review"
    assert any("not in the draft" in p for p in out["problems"]) and any("depth is 70" in p for p in out["problems"])
    out = service.save_review(aid, verdict(depth=70, fixes=[{"score": "depth", "change": "More detail"}]))
    assert any("too vague" in p for p in out["problems"])
    assert "reviews" not in read(db, aid)[1]


def test_a_review_belongs_to_the_text_it_read(db):
    from sdk import service
    aid = add_article(db)
    seen = service.review_state(aid)
    assert seen["state"] == "none"
    s = db.get_session()
    read_hash = review.article_hash(s.get(db.Article, aid))
    s.close()
    done = service.save_review(aid, verdict(), by="tester", read_hash=read_hash)
    assert done["verdict"] == review.READY and read(db, aid)[1]["scores"]["sub_scores"]["accuracy"] == 93
    service.update_content(aid, BODY + "\n\nOne more line about lids.")
    assert service.review_state(aid)["state"] == "stale"
    assert service.save_review(aid, verdict(), read_hash=read_hash)["code"] == "stale"
    assert service.send_to_owner(aid)["code"] == "not_ready"


def test_three_rounds_and_then_the_owner_decides(db):
    from sdk import service
    aid = add_article(db)
    for n in range(1, 4):
        out = service.save_review(aid, verdict(depth=70, fixes=[FIX]), by="tester")
        assert out["rounds_used"] == n
        assert out["verdict"] == (review.NEEDS_DECISION if n == 3 else review.REVISE)
        if n < 3:
            assert service.request_revision(aid)["fixes"] == 1
            service.update_content(aid, BODY + "\n\nChange number " + "x" * n)
    assert service.request_revision(aid)["code"] == "needs_decision"
    assert service.send_to_owner(aid, note="Depth is still thin", by="tester")["verdict"] == review.NEEDS_DECISION
    assert read(db, aid)[0] == "drafted"                       # sending is not approving


def test_approval_needs_a_current_review_only_where_one_is_required(db):
    from sdk import service
    plain, judged = add_article(db), add_article(db, title="How to keep a bin from smelling", content_md=BODY.replace("litre", "liter"),
                                                 meta={"review_required": True})
    assert not any(b.startswith("review") for b in service.check_article_gate(plain)["blocking"])
    assert "review: nobody has judged this text yet" in service.check_article_gate(judged)["blocking"]
    assert service.approve_article(judged)["code"] == "gate_failed"
    raw = json.loads(json.dumps(verdict()).replace("litre", "liter"))
    assert service.save_review(judged, raw)["saved"]
    assert not any(b.startswith("review") for b in service.check_article_gate(judged)["blocking"])
    service.update_content(judged, BODY.replace("litre", "liter") + "\n\nEdited after the review.")
    assert "review: the text changed after it was judged" in service.check_article_gate(judged)["blocking"]


def test_style_blocks_only_where_a_judge_is_in_the_loop(db):
    from sdk import service
    body = BODY + "\n\nLet's dive into lids \u2014 they matter."
    plain, judged = add_article(db, content_md=body), add_article(db, title="Lids", content_md=body + " Really.", meta={"review_required": True})
    a, b = service.check_article_gate(plain), service.check_article_gate(judged)
    assert any(w.startswith("style:") for w in a["warnings"]) and not any(x.startswith("style:") for x in a["blocking"])
    assert any(x.startswith("style:") for x in b["blocking"])


def test_someone_elses_transcript_is_not_proof_and_not_to_be_copied(db):
    from sdk import service
    aid = add_article(db, meta={"brief": {"keyword": "bin size", "source_transcript": "x " * 30 + "4,500 rupees"}})
    text = " ".join(BODY.split())
    out = service.save_source({"kind": "transcript", "owner": "third_party", "url": "https://youtu.be/x", "title": "Bins", "text": text},
                              article_id=aid, by="tester")
    assert out["saved"] and "text" not in out["source"]
    gate = service.check_article_gate(aid)
    assert any(b.startswith("copied:") for b in gate["blocking"])
    s = db.get_session()
    from sdk.service_gates import _research_corpus
    corpus = " ".join(_research_corpus(s, s.get(db.Article, aid)))
    s.close()
    assert "4,500" not in corpus and "youtu.be/x" in corpus


def test_pasted_text_is_held_to_the_same_checks(db):
    from sdk import service
    aid = add_article(db, status="briefed", content_md="", meta={"brief": {"keyword": "bins"}})
    service.update_content(aid, "Short text.")
    status, meta, _ = read(db, aid)
    assert status == "drafted" and meta["generation"]["pasted"]
    gate = service.check_article_gate(aid)
    assert any("'words'" in b for b in gate["blocking"]) and not any("'tldr'" in b or "'faqs'" in b for b in gate["blocking"])
    service.update_content(aid, "Short text, edited by hand.")                  # "no FAQs needed" survives an edit
    assert not any("'faqs'" in b for b in service.check_article_gate(aid)["blocking"])


def test_the_console_gets_the_review_with_the_article_and_in_the_list(db):
    from sdk import service
    aid = add_article(db)
    assert service.get_article(aid)["review"]["state"] == "none"
    row = next(a for a in service.list_articles("blog")["articles"] if a["id"] == aid)
    assert row["review"] == {"state": "none", "verdict": None, "required": False}


# ---- topics
def item(**kw):
    return {"keyword": "kitchen bin size", "intent": "informational", "reason": "People ask it every week", "numbers": [
        {"metric": "volume", "value": "100 - 1K", "source": "Google Keyword Planner", "url": "https://ads.google.com/x", "country": "PK"}],
        "signals": {"fit": {"points": 18, "reason": "the shop sells kitchen bins"}}, "proof": [{"what": "Reddit thread", "url": "https://reddit.com/x"}], **kw}


def test_topics_are_saved_with_proof_and_ranked(db):
    from sdk import service
    out = service.save_keywords("blog", [item(), item(keyword="bin odour fix", numbers=[{"metric": "volume", "value": 9000}])], by="tester")
    first, second = out["topics"]
    assert first["saved"] and first["volume"].startswith("100 to 1,000") and first["score"]["total"] == first["priority"]
    assert second["saved"] and second["volume"] == "unknown" and any("source" in p for p in second["problems"])
    queue = {q["keyword"]: q for q in service.list_queue("blog")["queue"]}
    assert queue["kitchen bin size"]["evidence"]["reason"] == "People ask it every week" and queue["kitchen bin size"]["status"] == "researched"


def test_a_topic_the_site_covers_is_refused_with_the_page_named(db):
    from sdk import service
    add_article(db, title="Kitchen bin size", status="published")
    out = service.save_keywords("blog", [item()])["topics"][0]
    assert not out["saved"] and out["covered_by"] == "Kitchen bin size"
    assert service.save_keywords("blog", [item(allow_overlap=True)])["saved"] == 1


def test_a_topic_does_not_compete_with_its_own_article(db):
    from sdk import service
    kid = service.save_keywords("blog", [item()])["topics"][0]["id"]
    add_article(db, title="Kitchen bin size", keyword_id=kid, status="briefed", content_md="")
    assert service.edit_keyword(kid, {"reason": "Still asked"})["score"]["parts"]["coverage"]["points"] == 20


def test_rejecting_needs_a_reason_and_other_sites_topics_are_out_of_reach(db):
    from sdk import service
    s = db.get_session()
    s.add(db.Site(slug="other", name="Other", settings={}))
    s.commit()
    s.close()
    kid = service.save_keywords("blog", [item()])["topics"][0]["id"]
    assert not service.decide_keywords("blog", [{"id": kid, "decision": "reject"}])["results"][0]["ok"]
    assert "no such topic" in service.decide_keywords("other", [{"id": kid, "decision": "approve"}])["results"][0]["problem"]
    out = service.decide_keywords("blog", [{"id": kid, "decision": "reject", "reason": "We do not sell these"}, {"id": 999, "decision": "approve"}])
    assert (out["changed"], out["failed"]) == (1, 1)
    assert service.list_queue("blog")["queue"][0]["status"] == "retired"


def test_the_owners_priority_outranks_later_research(db):
    from sdk import service
    kid = service.save_keywords("blog", [item()])["topics"][0]["id"]
    top = service.prioritize_keyword(kid)["priority_score"]
    service.save_keywords("blog", [item(reason="Checked again")])
    q = service.list_queue("blog")["queue"][0]
    assert q["pinned"] and q["priority_score"] == top


def test_a_data_provider_fills_the_queue_and_a_limit_protects_the_balance(db, monkeypatch):
    from lib import seo_provider
    from sdk import service
    ids = [service.save_keywords("blog", [item(keyword=k, numbers=[])])["topics"][0]["id"] for k in ("bin size", "lid repair", "compost smell")]
    assert service.refresh_numbers("blog")["provider"] == "off"
    asked = []

    def fake(session, keyword, **kw):
        asked.append(keyword)
        return {"provider": "dataforseo", "keyword": keyword, "volume": 1900, "difficulty": 0.0, "unknown": ["difficulty"],
                "serp": [{"url": f"https://shop{i}.test/products/x", "title": "Bin"} for i in range(8)], "paa": ["Which bin?"]}
    monkeypatch.setattr(seo_provider, "provider_name", lambda *a, **k: "dataforseo")
    monkeypatch.setattr(seo_provider, "get_keyword_data", fake)
    monkeypatch.setenv("SEO_DATA_DAILY_LIMIT", "2")
    out = service.refresh_numbers("blog")
    assert len(asked) == 2 and "daily limit" in out["note"]
    row = next(q for q in service.list_queue("blog")["queue"] if q["keyword"] == asked[0])
    assert row["volume"] == 1900 and "DataForSEO" in row["evidence"]["volume"] and row["evidence"]["difficulty"] == "unknown"
    assert row["evidence"]["page_type"]["verdict"] == "mismatch"
    assert service.refresh_numbers("blog")["looked_up"] == 0 and len(ids) == 3


# ---- writing
def envelope(body, title="Which kitchen bin size do you need", summary="How big a kitchen bin two people need, and what it costs."):
    return json.dumps({"status": "success", "Title": title, "Generated Content": body, "Summary": summary, "Quality Score": "95",
                       "FAQs": [{"question": f"Question {i}?", "answer": "Yes."} for i in range(6)]})


def write(d, aid, bodies, monkeypatch, **kw):
    from sdk import service
    seen = []

    async def fake(brief):
        seen.append(brief)
        return envelope(bodies[min(len(seen), len(bodies)) - 1])
    monkeypatch.setenv("CONTENTFTE_REVISE", "1")
    monkeypatch.setenv("GEN_MIN_WORDS", "50")
    out = asyncio.run(service.generate_content(aid, generate_fn=fake, **kw))
    return out, seen


def test_the_writer_gets_its_own_draft_back_with_what_to_fix(db, monkeypatch):
    bad = "> **TL;DR** - Get 30 litres.\n\n" + BODY + "\n\nLet's dive in. Studies show bins matter. Lids \u2014 always.\n\n## Conclusion\n\nBuy it."
    good = "> **TL;DR** - Get 30 litres.\n\n" + BODY + "\n\nLids \u2014 always."
    aid = add_article(db, status="briefed", content_md="", meta={"brief": {"keyword": "bin size"}})
    out, seen = write(db, aid, [bad, good], monkeypatch)
    assert out["revisions"] == 1 and seen[1]["previous_draft"].startswith("> **TL;DR**")
    assert any("signposting" in f for f in seen[1]["revision_feedback"])
    _, meta, content = read(db, aid)
    assert "\u2014" not in content and meta["scores"] == {"overall": 95, "source": "writer"}
    assert meta["generation"]["structure"]["answer"] == "tldr" and meta["generation"]["style"] == []


def test_one_small_style_problem_does_not_cost_a_second_run(db, monkeypatch):
    aid = add_article(db, status="briefed", content_md="", meta={"brief": {"keyword": "bin size"}})
    out, seen = write(db, aid, ["> **TL;DR** - Get 30 litres.\n\n" + BODY + "\n\n## Conclusion\n\nBuy it \u2014 now."], monkeypatch)
    assert len(seen) == 1 and out["revisions"] == 0


def test_a_requested_revision_edits_the_draft_and_keeps_its_rounds(db, monkeypatch):
    from sdk import service
    aid = add_article(db, meta={"generation": {"checks": {"words": {"pass": True}}, "structure": {"answer": "lead", "closing": "none", "headings": "mixed"}}})
    service.save_review(aid, verdict(depth=70, fixes=[FIX]))
    service.request_revision(aid)
    out, seen = write(db, aid, [BODY + "\n\nA cheap bin costs more over five years."], monkeypatch, regenerate=True)
    assert "error" not in out and seen[0]["previous_draft"] == BODY and "five years" in seen[0]["revision_feedback"][0]
    _, meta, _ = read(db, aid)
    assert "revision_request" not in meta and meta["generation"]["structure"]["answer"] == "lead"
    state = service.review_state(aid)
    assert (state["state"], state["rounds_used"]) == ("stale", 1)
    write(db, aid, [BODY + "\n\nA fresh text."], monkeypatch, regenerate=True)
    assert service.review_state(aid)["rounds_used"] == 0        # a rewrite nobody asked for starts over


def test_research_saved_as_an_object_does_not_stop_the_writer(db, monkeypatch):
    from sdk import service
    kid = service.save_keywords("blog", [item()])["topics"][0]["id"]
    s = db.get_session()
    row = s.get(db.KeywordLedger, kid)
    row.research_snapshot = {**row.research_snapshot, "notes": "Two people fill 30 litres in 3 days, see https://a.test/bins"}
    s.commit()
    s.close()
    aid = add_article(db, status="briefed", content_md="", keyword_id=kid, meta={"brief": {"keyword": "kitchen bin size"}})
    out, seen = write(db, aid, ["> **TL;DR** - Get 30 litres.\n\n" + BODY], monkeypatch)
    assert "error" not in out and "100 to 1,000" not in seen[0]["brief_markdown"] and "topic_score" not in seen[0]["brief_markdown"]


def test_a_source_saved_while_writing_is_not_lost(db, monkeypatch):
    from sdk import service
    aid = add_article(db, status="briefed", content_md="", meta={"brief": {"keyword": "bin size"}})

    async def fake(brief):
        service.save_source({"kind": "page", "url": "https://a.test/x", "title": "A", "text": "Bins last ten years when cleaned weekly."}, article_id=aid)
        return envelope("> **TL;DR** - Get 30 litres.\n\n" + BODY)
    monkeypatch.setenv("GEN_MIN_WORDS", "50")
    asyncio.run(service.generate_content(aid, generate_fn=fake))
    assert read(db, aid)[1]["source_material"][0]["url"] == "https://a.test/x"
