"""Deciding about topics and articles, one by one or many at once: every item gets its own answer, nothing is forced,
published posts are safe, and what was spent or said outlives a deleted article."""
import pytest

from lib import generation, playbook
from test_review_and_research import BODY, add_article, db, read  # noqa: F401  (db is a fixture)


@pytest.fixture
def svc(db, monkeypatch):  # noqa: F811
    from sdk import service
    monkeypatch.setattr(service, "_assess_gate", lambda *a, **k: None, raising=False)
    return service


def gate(monkeypatch, passes):
    from sdk import service_gates
    monkeypatch.setattr(service_gates, "_assess_gate", lambda s, art, *a, **k: {
        "pass": passes(art), "blocking": [] if passes(art) else ["too short: 90 words"], "warnings": [], "assessed_at": "now"})


def topic(d, keyword, status="approved"):
    s = d.get_session()
    try:
        row = d.KeywordLedger(site_id=1, keyword=keyword, status=status, research_snapshot={})
        s.add(row)
        s.commit()
        return row.id
    finally:
        s.close()


def topic_state(d, kid):
    s = d.get_session()
    try:
        row = s.get(d.KeywordLedger, kid)
        return row and row.status
    finally:
        s.close()


def by_id(res):
    return {r["id"]: r for r in res["results"]}


# ---- articles
def test_approving_many_checks_each_one_and_forces_none(db, svc, monkeypatch):  # noqa: F811
    good, weak = add_article(db, title="Good one"), add_article(db, title="Weak one")
    empty, live = add_article(db, title="Not written", status="briefed", content_md=""), add_article(db, title="Live", status="published")
    gate(monkeypatch, lambda art: art.title != "Weak one")
    out = svc.decide_articles([good, weak, empty, live, 999, good], "approve", by="owner")
    said = by_id(out)
    assert (out["done"], out["failed"]) == (1, 4)                      # the repeated id counts once
    assert said[good]["status"] == "approved" and said[weak]["blocking"] == ["too short: 90 words"]
    assert said[weak]["problem"] == "it did not pass the checks" and read(db, weak)[0] == "drafted"
    assert "no text" in said[empty]["problem"] and "published" in said[live]["problem"] and "no such" in said[999]["problem"]


def test_a_rejection_needs_a_reason_and_can_be_taken_back(db, svc):  # noqa: F811
    kid = topic(db, "kitchen bin size", "drafted")
    aid = add_article(db, keyword_id=kid)
    assert svc.decide_articles([aid], "reject", " no ")["code"] == "invalid_input"
    assert svc.decide_articles([aid], "reject", "This is not what our customers ask", by="owner")["done"] == 1
    status, meta, text = read(db, aid)
    assert (status, meta["rejected"]["was"], text) == ("rejected", "drafted", BODY) and topic_state(db, kid) == "retired"
    assert "already rejected" in by_id(svc.decide_articles([aid], "reject", "again please"))[aid]["problem"]
    assert svc.start_run(aid, regenerate=True)["code"] == "invalid_state"          # nothing writes it again by accident
    assert svc.decide_articles([aid], "reopen")["done"] == 1
    status, meta, _ = read(db, aid)
    assert status == "needs_review" and "rejected" not in meta and topic_state(db, kid) == "drafted"


def test_a_rejected_article_makes_room_for_a_new_one_on_its_topic(db, svc):  # noqa: F811
    kid = topic(db, "kitchen bin size", "drafted")
    old = add_article(db, title="kitchen bin size", keyword_id=kid)
    svc.reject_article(old, "Wrong angle, we sell to hotels", keep_topic=True, by="owner")
    assert topic_state(db, kid) == "approved"
    new = svc.submit_article("blog", keyword="kitchen bin size")
    assert new["id"] != old and not new.get("deduplicated")
    svc.decide_articles([old], "reopen")                                           # the topic belongs to the new one now
    s = db.get_session()
    assert s.get(db.Article, old).keyword_id is None and s.get(db.Article, new["id"]).keyword_id == kid
    s.close()


def test_published_and_unfinished_articles_are_not_rejected(db, svc):  # noqa: F811
    from datetime import datetime, timezone
    live = add_article(db, status="published")
    busy = add_article(db, title="Busy", meta={"run": {"state": "writing", "updated_at": datetime.now(timezone.utc).isoformat()}})
    said = by_id(svc.decide_articles([live, busy], "reject", "We do not want these"))
    assert "published" in said[live]["problem"] and "being written" in said[busy]["problem"]
    gone = by_id(svc.delete_articles([live, busy]))
    assert not gone[live]["ok"] and not gone[busy]["ok"] and read(db, live)[0] == "published"


def test_sending_back_tells_the_writer_what_to_change(db, svc):  # noqa: F811
    aid = add_article(db)
    assert svc.decide_articles([aid], "send_back", "")["code"] == "invalid_input"
    svc.decide_articles([aid], "send_back", "Add the price of the steel bin", by="owner")
    status, meta, _ = read(db, aid)
    assert status == "needs_review" and meta["revision_request"]["feedback"] == ["Add the price of the steel bin"]


def test_one_broken_article_does_not_stop_the_others(db, svc, monkeypatch):  # noqa: F811
    a, b = add_article(db, title="First"), add_article(db, title="Second")
    real = svc.delete_article
    monkeypatch.setattr(svc, "delete_article", lambda i, by="": 1 / 0 if i == a else real(i, by=by))
    said = by_id(svc.delete_articles([a, b]))
    assert "went wrong" in said[a]["problem"] and said[b]["ok"]


def test_too_many_or_none_are_refused(svc):
    assert svc.delete_articles([])["code"] == svc.delete_articles(list(range(1, 60)))["code"] == "invalid_input"
    assert svc.decide_articles([1], "publish")["code"] == "invalid_input"


# ---- what outlives a deleted article
def test_deleting_an_article_gives_no_budget_back(db, svc):  # noqa: F811
    from sdk.service_core import articles_this_month, site_month_spend
    kid = topic(db, "bins", "drafted")
    aid, other = add_article(db, keyword_id=kid), add_article(db, title="Stays")
    s = db.get_session()
    s.add_all([db.CostLedger(article_id=aid, site_id=None, kind="llm", amount_usd=1.5),
               db.CostLedger(article_id=aid, site_id=1, kind="image", amount_usd=0.5),
               *[db.AuditLog(article_id=i, site_id=1, action="article.generate", payload={}) for i in (aid, aid, aid, other)],
               db.ReviewFeedback(site_id=1, article_id=aid, title="Bins", status="needs_review", notes="Too many adjectives"),
               db.BrainEntry(site_id=1, kind="voice", title="What we saw", content="Steel lasts.", article_id=aid),
               db.BrainEntry(site_id=1, kind="coverage", title="Bins", article_id=aid)])
    s.commit()
    before = site_month_spend(s, 1), articles_this_month(s, 1)
    s.close()
    assert before == (2.0, 2)
    assert svc.delete_articles([aid], by="owner")["done"] == 1
    s = db.get_session()
    assert (site_month_spend(s, 1), articles_this_month(s, 1)) == before
    assert [e.title for e in s.query(db.BrainEntry).all()] == ["What we saw"] and s.get(db.Article, aid) is None
    gone = s.query(db.AuditLog).filter_by(action="article.delete").one()
    assert gone.payload["article"] == aid and gone.payload["by"] == "owner" and topic_state(db, kid) == "researched"
    assert [r["reason"] for r in svc.recent_reasons(s, 1)] == ["Too many adjectives"]
    s.close()


# ---- topics
def test_topics_are_added_in_one_go_and_doubles_are_named(db, svc):  # noqa: F811
    add_article(db, title="How to clean a kitchen bin", status="published")
    out = svc.add_topics("blog", ["Steel bin prices", " steel  bin prices ", "", "How to clean a kitchen bin", {"keyword": "hotel bins", "reason": "Three hotels asked"}], by="owner")
    said = {r["label"]: r for r in out["results"]}
    assert (out["done"], out["failed"]) == (2, 1) and said["Steel bin prices"]["status"] == "approved"
    assert said["How to clean a kitchen bin"]["covered_by"] and "already covers" in said["How to clean a kitchen bin"]["problem"]
    assert svc.add_topics("blog", ["How to clean a kitchen bin"], allow_overlap=True)["done"] == 1
    again = svc.add_topics("blog", ["hotel bins"], approve=False)["results"][0]
    assert again["ok"] and "already in the list" in again["note"]
    assert svc.add_topics("blog", [f"topic number {i}" for i in range(101)])["code"] == "invalid_input"


def test_more_topics_than_one_save_takes_are_split(db, svc):  # noqa: F811
    words = "steel copper glass bamboo rubber wicker marble paper cork linen canvas felt ceramic slate enamel nylon wool jute cedar walnut birch maple brass zinc tin lead gold".split()
    assert svc.add_topics("blog", [f"{w} waste container" for w in words], allow_overlap=True)["done"] == len(words) > 25


def test_topics_are_decided_and_deleted_together(db, svc):  # noqa: F811
    a, b, used = topic(db, "steel bins", "researched"), topic(db, "copper bins", "researched"), topic(db, "glass bins", "drafted")
    add_article(db, title="Glass bins", keyword_id=used)
    assert svc.decide_topics("blog", [a, b], "approve", by="owner")["done"] == 2 and topic_state(db, a) == "approved"
    assert svc.decide_topics("blog", [a], "reject", "")["code"] == "invalid_input"
    out = svc.decide_topics("blog", [a, used, 999], "reject", "We do not sell steel")
    assert (out["done"], out["failed"]) == (1, 2) and by_id(out)[a]["status"] == "retired"
    gone = by_id(svc.delete_topics("blog", [b, used, 999], by="owner"))
    assert gone[b]["ok"] and "Glass bins" in gone[used]["problem"] and not gone[999]["ok"] and topic_state(db, b) is None
    s = db.get_session()
    assert svc.turned_down_topics(s, 1)[0]["reason"] == "We do not sell steel"
    s.close()


# ---- the reasons are read
def test_the_writer_and_the_assistants_hear_the_reasons(db, svc):  # noqa: F811
    s = db.get_session()
    s.add_all([db.ReviewFeedback(site_id=1, title="Bins", status="needs_review", notes="Rejected from approvals queue"),
               db.ReviewFeedback(site_id=1, title="Lids", status="rejected", notes="Reads like a brochure"),
               db.ReviewFeedback(site_id=1, title="Good", status="approved", notes="Lovely, more of this")])
    s.commit()
    reasons = svc.recent_reasons(s, 1)
    s.close()
    assert [r["reason"] for r in reasons] == ["Reads like a brochure"]             # not the console's own words, not praise
    prompt = generation.render_prompt(generation.build_brief_payload(keyword="bins", turned_down=reasons))
    assert prompt.count("Reads like a brochure") == 1 and "TURNED THESE EARLIER POSTS DOWN" in prompt
    assert "TURNED THESE" not in generation.render_prompt(generation.build_brief_payload(keyword="bins"))
    assert "Reads like a brochure" in playbook.site_block({"name": "Blog", "turned_down": reasons})

