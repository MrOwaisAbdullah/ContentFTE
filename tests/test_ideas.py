"""Topic ideas: what belongs on an existing page stays there, and only unanswered searches become new topics."""
from datetime import date

from test_review_and_research import db  # noqa: F401


def _row(query, position, impressions=50, clicks=0):
    return {"keys": [query, "https://mine.test/a"], "position": position, "impressions": impressions, "clicks": clicks}


def test_close_and_long_searches_improve_a_page_and_far_ones_are_new_topics(db, monkeypatch):  # noqa: F811
    from lib import search_snapshot
    from sdk import service
    data = search_snapshot.build([_row("bin size", 4), _row("how big a bin do two people who cook need", 30),
                                  _row("steel bin price", 45)], None, date(2026, 9, 1), date(2026, 12, 1))
    assert [r["query"] for r in data["within_reach"]] == ["bin size"]
    monkeypatch.setattr(search_snapshot, "read", lambda slug: {**data, "fresh": True})
    s = db.get_session()
    slug = s.get(db.Site, 1).slug
    s.close()
    out = service.topic_ideas(slug)
    assert [(r["query"], r["why"]) for r in out["improve"]] == [("how big a bin do two people who cook need", "question"),
                                                                ("bin size", "close")]
    assert [r["query"] for r in out["new"]] == ["steel bin price"]


def test_questions_are_lifted_from_search_results_once():
    from sdk.service_ideas import questions_in
    got = questions_in([{"url": "u", "title": "How big should a kitchen bin be?",
                         "content": "Guide. How big should a kitchen bin be? Why? Does a small bin smell less?"}])
    assert [q["query"] for q in got] == ["How big should a kitchen bin be", "Does a small bin smell less"]


def test_numbers_are_only_fetched_when_a_provider_is_connected(db, monkeypatch):  # noqa: F811
    from sdk import service
    monkeypatch.delenv("SEO_DATA_PROVIDER", raising=False)
    s = db.get_session()
    slug = s.get(db.Site, 1).slug
    s.close()
    assert service.refresh_numbers(slug)["looked_up"] == 0
