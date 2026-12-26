"""Topics: a number has a source or it is not saved, unknown is said, and Google's own first page is read."""
import pytest

from lib import keyword_evidence as ke
from lib import serp_fit

PAGE = "https://ads.google.com/aw/keywordplanner"


def num(**kw):
    return {"metric": "volume", "value": "100 - 1K", "source": "google keyword planner", "url": PAGE, "country": "PK", **kw}


def test_a_range_is_kept_as_a_range():
    rec, why = ke.clean_number(num())
    assert not why and (rec["low"], rec["high"], rec["exact"]) == (100, 1000, False)
    assert ke.describe(rec).startswith("100 to 1,000 (Google Keyword Planner, PK")
    assert 310 < ke.figure(rec) < 320                          # the middle of a range that grows by powers of ten


@pytest.mark.parametrize("change, said", [
    ({"source": ""}, "source"), ({"url": ""}, "address"), ({"country": ""}, "country"), ({"value": "a lot"}, "number"),
    ({"metric": "difficulty", "value": 140}, "between 0 and 100"), ({"source": "DataForSEO"}, "fetched by ContentFTE"),
    ({"seen_on": "2099-01-01"}, "future"), ({"value": -5}, "number"),
])
def test_a_number_that_cannot_be_checked_is_refused(change, said):
    rec, why = ke.clean_number(num(**change))
    assert rec is None and said in why


def test_provider_numbers_win_and_the_free_ones_stay():
    free, _ = ke.clean_number(num())
    paid, _ = ke.clean_number({"metric": "volume", "value": 720, "source": "dataforseo", "country": "PK"}, by_engine=True)
    numbers, replaced = ke.merge_numbers([free], [paid])
    assert len(numbers) == 2 and not replaced and ke.best_number(numbers, "volume")["source"] == "dataforseo"


def test_unknown_is_not_zero_and_a_guess_is_capped():
    blank = ke.topic_score({}, {"overlap_ratio": 0})
    assert blank["parts"]["demand"] == {"points": ke.UNKNOWN_POINTS, "basis": "unknown", "reason": "unknown: nobody has checked this yet"}
    keen = ke.topic_score({"signals": {"demand": {"points": 20, "reason": "many Reddit threads ask it"}}}, {"overlap_ratio": 0})
    assert keen["parts"]["demand"]["points"] == ke.JUDGED_CAP["demand"] and "capped" in keen["parts"]["demand"]["reason"]


def test_numbers_choose_the_topic_and_never_become_facts():
    snap = {"brief": "Write about bins.", ke.EVIDENCE: {"numbers": [ke.clean_number(num())[0]]}, ke.TOPIC_SCORE: {"total": 50}, "pinned": True}
    assert ke.for_writer(snap) == {"brief": "Write about bins."}
    assert "1000" not in ke.writer_text(snap) and ke.writer_text({ke.EVIDENCE: {}}) == ""


def rows(*urls):
    return [{"url": u, "title": t} for u, t in urls]


SHOPS = rows(*[(f"https://shop{i}.test/products/bin-{i}", "Kitchen bin") for i in range(7)], ("https://a.test/blog/bins", "How to choose a bin"),
             ("https://b.test/", "Bins"), ("https://c.test/guide", "Bin guide"))
POSTS = rows(*[(f"https://site{i}.test/blog/post-{i}", f"How to clean a bin {i}") for i in range(7)], ("https://www.reddit.com/r/home/1", "Bins smell"),
             ("https://shop.test/products/x", "Bin"), ("https://d.test/x", "Bins"))


def test_shops_on_page_one_mean_a_post_cannot_win():
    assert serp_fit.fit(SHOPS)["verdict"] == "mismatch"
    ev = {"signals": {"win": {"points": 16, "reason": "small sites rank"}}, "results": {"items": SHOPS}}
    part = ke.topic_score(ev, {"overlap_ratio": 0})["parts"]["win"]
    assert part["points"] == ke.WRONG_PAGE_TYPE and "wrong kind of page" in part["reason"]


def test_articles_on_page_one_fit_and_a_forum_is_an_open_door():
    got = serp_fit.fit(POSTS)
    assert got["verdict"] == "fits" and got["open_door"] and "forum" in got["reason"]
    assert serp_fit.fit(POSTS[:3])["verdict"] == "unknown"      # three results prove nothing


@pytest.mark.parametrize("url, title, kind", [
    ("https://www.youtube.com/watch?v=1", "How to", "video"), ("https://a.test/collections/bins", "Best bins", "category"),
    ("https://a.test/", "Bins | A", "home page"), ("https://a.test/", "10 best bins in 2026", "list"),
    ("https://a.test/x", "Notion vs Obsidian", "comparison"), ("https://docs.a.test/x", "Install", "docs"),
    ("https://a.test/tools/x", "Mortgage calculator", "tool"), ("https://a.test/blog/x", "Our bins", "guide"),
])
def test_page_types(url, title, kind):
    assert serp_fit.page_type(url, title) == kind


def test_two_keywords_with_the_same_results_are_one_post():
    near = serp_fit.closest(POSTS, [("other", SHOPS), ("bin cleaning", POSTS[:8])])
    assert near == {"keyword": "bin cleaning", "shared": 8, "relation": "same page"}
    part = ke.topic_score({"results": {"items": POSTS}}, {"overlap_ratio": 0}, near)["parts"]["coverage"]
    assert part["points"] == 2 and "one post should answer both" in part["reason"]
    assert serp_fit.closest(POSTS, [("other", SHOPS)]) is None
    assert [serp_fit.relation(n) for n in (7, 4, 2, 1)] == ["same page", "same group", "related", "separate"]
