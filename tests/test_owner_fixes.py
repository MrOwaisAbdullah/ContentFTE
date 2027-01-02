"""What the first outside-assistant run could not fix: the keyword, the FAQs, the owner's other domains, a dated fact."""
from datetime import date

from lib import content_rules
from sdk.service_core import _stale_year_in

LAST = date.today().year - 1


def test_a_dated_fact_with_its_source_is_not_stale():
    assert not _stale_year_in(f"Jumia reported a 25% rate in {LAST}.")
    assert not _stale_year_in(f"Rates fell in {LAST} ([filing](https://example.com/a)).")
    assert _stale_year_in(f"These are the best tools in {LAST}.")
    # a source in one sentence does not cover the next one
    assert _stale_year_in(f"See [this](https://example.com). The best tools in {LAST} are these.")


def test_the_owners_other_subdomains_are_theirs():
    ok = content_rules.own_domains("https://cms.example.com/")
    assert not content_rules.unapproved_links("[a](https://go.example.com/services/)", ok)
    assert content_rules.unapproved_links("[a](https://other.com/)", ok)
    assert content_rules.own_domains("https://blog.example.co.uk") == ["blog.example.co.uk", "example.co.uk"]
    # a shared host is not the owner's
    assert content_rules.own_domains("https://blog.github.io") == ["blog.github.io"]
    assert content_rules.own_domains("https://go.co.uk") == ["go.co.uk"]


def test_the_writer_is_told_what_the_site_sells():
    from lib.generation import _offer_lines
    assert _offer_lines({}) == []
    line = _offer_lines({"client_site": True, "offers": [{"name": "Chatbots", "url": "https://example.com/chat/"}]})[0]
    assert "Chatbots: https://example.com/chat/" in line and "at least one" in line


def test_a_fact_in_an_faq_needs_a_source_too():
    from lib import quality_gate
    body = "Cash on delivery returns can be cut by confirming every order before it ships. " * 20
    faqs = [{"question": "How many orders come back?", "answer": "About 47% of them come back."}]
    out = quality_gate.assess(content_md=body, meta={}, title="Cutting returns", keyword="returns",
                              source_excerpts=["Confirm each order before shipping."], faqs=faqs, check_links=False)
    assert any("47%" in b for b in out["blocking"])


def test_a_length_asked_for_one_post_reaches_the_writer():
    from lib.generation import build_brief_payload
    assert build_brief_payload(keyword="returns", brief_meta={"min_words": 1200})["min_words"] == 1200
    assert "min_words" not in build_brief_payload(keyword="returns", brief_meta={})


def test_a_gap_answered_by_a_whole_section_counts():
    from lib import serp_coverage
    draft = ("## What the app requires\n\nCustomers must opt in first.\n\nMessages use approved templates.\n\n"
             "These are the rules.\n")
    gap = "The app's rules on opt-in and approved templates, which affect confirmation messages"
    assert serp_coverage.assess(draft, [gap])["missing"] == []
    assert serp_coverage.assess(draft, ["Delivery insurance for fragile parcels"])["missing"]


def test_a_trailing_zero_does_not_make_a_different_number():
    from lib import factcheck
    assert factcheck._normalise_numbers("2.0% of 1,200 at 2.50, version 1.0.3 and 200") == "2% of 1200 at 2.5, version 1.0.3 and 200"
    sources = ["Only 2.0% of the retailers surveyed offered cash on delivery."]
    assert content_rules.unsourced("Only 2% of the retailers surveyed offered cash on delivery.", sources) == []
    assert content_rules.unsourced("Only 20% of the retailers surveyed offered cash on delivery.", sources)
