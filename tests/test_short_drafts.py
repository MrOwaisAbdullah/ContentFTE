"""A short draft goes back to the writer again, and a sales line is not a claim of experience."""
import asyncio

from lib import experience
from test_quality_fixes import _GOOD_ENVELOPE, _isolated_db, _long_body  # noqa: F401 - fixture


def test_an_offer_is_not_experience():
    assert experience.first_person_claims("If you need help, our team provides automation services.") == []
    assert experience.first_person_claims("Our team can set this up for you.") == []
    assert experience.first_person_claims("Our team saw returns fall after the change.")
    assert experience.first_person_claims("Our clients cut returns in half.")


def test_a_draft_still_short_after_one_rewrite_gets_another(monkeypatch):
    from sdk import service
    monkeypatch.setenv("CONTENTFTE_REVISE", "1")
    briefs = []

    async def writer(brief):
        briefs.append(brief)
        env = dict(_GOOD_ENVELOPE)
        if len(briefs) < 3:
            env["Generated Content"] = "## Why\n\nA short answer about the topic that is far too thin to publish anywhere."
        return env

    service.upsert_site("short-site", name="Short", site_type="custom", base_url="https://short.test")
    art = service.submit_article("short-site", keyword="short kw")
    out = asyncio.run(service.generate_content(art["id"], generate_fn=writer))
    assert len(briefs) == 3
    assert any(line.startswith("length: the draft has") for line in briefs[1]["revision_feedback"])
    assert out["checks"]["words"]["pass"]


def test_a_rewrite_gets_the_old_text_and_what_was_wrong_with_it(monkeypatch):
    from sdk import service
    briefs = []

    async def writer(brief):
        briefs.append(brief)
        env = dict(_GOOD_ENVELOPE)
        if len(briefs) == 1:
            env["Generated Content"] = "## Why\n\nOur team saw returns fall. A short answer that is far too thin to publish."
        return env

    service.upsert_site("again-site", name="Again", site_type="custom", base_url="https://again.test")
    art = service.submit_article("again-site", keyword="again kw")
    asyncio.run(service.generate_content(art["id"], generate_fn=writer))     # CONTENTFTE_REVISE=0: one pass, left short
    assert "previous_draft" not in briefs[0]
    asyncio.run(service.generate_content(art["id"], generate_fn=writer, regenerate=True))
    assert "Our team saw returns fall" in briefs[1]["previous_draft"]
    said = " | ".join(briefs[1]["revision_feedback"])
    assert "'words' failed" in said and "experience:" in said


def test_only_what_the_writer_can_fix_is_passed_on(monkeypatch):
    from sdk import service_generation as g, service_gates
    reasons = ["review: the text changed after it was judged", "image: 1 of 2 image row(s) have no alt text", "citations: 1 source(s) only open a home page: x"]
    monkeypatch.setattr(service_gates, "_assess_gate", lambda s, art, links: {"blocking": reasons})
    assert g._mistakes(None, None) == [reasons[2]]


def test_a_refused_run_tells_the_next_one_why(monkeypatch):
    from sdk import service
    briefs = []

    async def writer(brief):
        briefs.append(brief)
        return dict(_GOOD_ENVELOPE)

    service.upsert_site("why-site", name="Why", site_type="custom", base_url="https://why.test")
    art = service.submit_article("why-site", keyword="why kw")
    from sdk.service_generation import _remember_failure
    _remember_failure(art["id"], "the last attempt was refused for its keywords: use 'why kw' in a heading")
    asyncio.run(service.generate_content(art["id"], generate_fn=writer))
    assert "refused for its keywords" in briefs[0]["revision_feedback"][0]

