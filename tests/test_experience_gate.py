"""SEO-10: experience comes from the owner (voice note / evidence) or is not claimed."""
from lib import experience
from lib.quality_gate import assess

CLAIMING = "Intro.\n\nIn my pipelines, retries halved the cost. I tested three routers.\n" + " word" * 40
NEUTRAL = "Teams often retry failed calls. A router can halve cost.\n" + " word" * 40


def test_no_evidence_flags_and_unsupported_claims_block(monkeypatch):
    monkeypatch.delenv("EXPERIENCE_GATE", raising=False)
    exp = experience.assess(CLAIMING, [], {})
    assert not exp["original_data"] and len(exp["unsupported_claims"]) == 2
    g = assess(content_md=CLAIMING, experience=exp)
    assert any(b.startswith("experience:") for b in g["blocking"])
    assert any(w.startswith("no original data") for w in g["warnings"])
    g2 = assess(content_md=NEUTRAL, experience=experience.assess(NEUTRAL, [], {}))
    assert not any(b.startswith("experience:") for b in g2["blocking"])
    assert any(w.startswith("no original data") for w in g2["warnings"])


def test_voice_note_or_owner_evidence_supports_claims():
    assert experience.assess(CLAIMING, [{"kind": "voice", "title": "Router costs"}], {})["original_data"]
    assert not experience.assess(CLAIMING, [{"kind": "coverage", "title": "x"}], {})["original_data"]
    ev = experience.assess(CLAIMING, [], {"owner_evidence": "$ gfr stats -> 412 calls, 3.1% retried, v2.4.0"})
    assert ev["original_data"] and not ev["unsupported_claims"]


def test_quotes_and_code_are_not_claims_and_warn_mode(monkeypatch):
    md = '> In my experience this fails.\n\n```python\n# I tested this\n```\n"I built it", said the vendor.\n'
    assert experience.first_person_claims(md) == []
    monkeypatch.setenv("EXPERIENCE_GATE", "warn")
    g = assess(content_md=CLAIMING, experience=experience.assess(CLAIMING, [], {}))
    assert not any(b.startswith("experience:") for b in g["blocking"])


def test_coverage_files_are_not_voice():
    from sdk import service
    notes = service.get_brain_notes(topic="spec driven development")
    assert all(e["kind"] != "voice" for e in notes["entries"] if str(e.get("source_file", "")).startswith("coverage-"))
