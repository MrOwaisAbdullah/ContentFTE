"""The owner's three answers and their transcripts: asked, saved, kept for later posts, and removable."""
from test_review_and_research import add_article, db  # noqa: F401 - the same throwaway database with one site

LONG = "I paid 4,500 rupees for a steel one in 2021 and still use it every day."


def _article(db):
    s = db.get_session()
    a = db.Article(site_id=1, title="Kitchen bin size", status="briefed", meta={"keyword": "kitchen bin size"})
    s.add(a)
    s.commit()
    aid = a.id
    s.close()
    return aid


def test_three_questions_then_answers_that_the_writer_and_later_posts_can_use(db):  # noqa: F811
    from sdk import service
    aid = _article(db)
    asked = service.material_view(aid)["questions"]
    assert len(asked) == 3 and all(not q["answer"] and q["question"].endswith("?") for q in asked)
    assert service.save_answers(aid, [{"question": asked[0]["question"], "answer": "short"}])["code"] == "invalid_input"
    assert service.save_answers(aid, [{"question": asked[0]["question"], "answer": LONG}], by="sam")["saved"] == 1
    view = service.material_view(aid)["questions"]
    assert view[0]["answer"] == LONG and len(view) == 3
    s = db.get_session()
    meta = s.get(db.Article, aid).meta
    assert meta["brief"]["first_hand"] == [LONG] and "editor" not in meta
    assert s.query(db.BrainEntry).filter_by(source="owner_answer").one().content == LONG
    s.close()


def test_a_transcript_says_whose_it_is_and_can_be_taken_off(db):  # noqa: F811
    from sdk import service
    aid = _article(db)
    text = "So today I will show you how we pick a bin for a small kitchen, step by step."
    assert service.save_source({"kind": "transcript", "text": text}, article_id=aid)["code"] == "invalid_input"
    assert service.save_source({"kind": "transcript", "owner": "own", "text": text}, article_id=aid)["saved"]
    (source,) = service.material_view(aid)["sources"]
    assert source["owner"] == "own" and "text" not in source
    assert service.delete_source(aid, source["id"])["removed"]
    assert service.material_view(aid)["sources"] == [] and "error" in service.delete_source(aid, source["id"])


def test_failed_checks_become_questions_and_an_answer_settles_the_claim(db):  # noqa: F811
    from sdk import service
    aid = add_article(db, content_md="## Returns\n\nOur team saw returns fall after we called every buyer. It was a short month.",
                      meta={"generation": {"checks": {"words": {"pass": False, "value": 20, "need": 900}}}})
    asked = service.material_view(aid)["questions"]
    assert [q.get("why") for q in asked] == ["claim", "short", "short"]
    assert "Our team saw returns fall" in asked[0]["question"]
    service.save_answers(aid, [{"question": asked[0]["question"], "answer": "We called 40 buyers in May and 6 cancelled."}], "me")
    after = service.material_view(aid)["questions"]
    assert "claim" not in [q.get("why") for q in after]
