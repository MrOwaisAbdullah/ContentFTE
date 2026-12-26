"""The owner's three answers and their transcripts: asked, saved, kept for later posts, and removable."""
from test_review_and_research import db  # noqa: F401 - the same throwaway database with one site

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
