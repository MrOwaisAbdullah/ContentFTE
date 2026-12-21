"""The five gaps the enforcement matrix listed: YMYL, SERP-gap coverage, voice, update radar, Core Web Vitals,
plus discourse on the brief."""
from __future__ import annotations

import pytest

from lib import generation, pagespeed, quality_gate, serp_coverage, update_radar, voice_check, ymyl


# ---- YMYL
def test_ymyl_detects_by_keyword_and_needs_reviewer(monkeypatch):
    monkeypatch.delenv("YMYL_MODE", raising=False)
    body = "Your options are explained here. Not medical advice; consult a doctor."
    r = ymyl.assess(meta={}, keyword="side effects of metformin", title="", content_md=body)
    assert r["is_ymyl"] and "health" in r["categories"]
    assert r["blocking"] and r["disclaimer"] is True
    ok = ymyl.assess(meta={"reviewed_by": "Dr. A. Khan"}, keyword="side effects of metformin", content_md=body)
    assert not ok["blocking"] and ok["reviewed"] is True


def test_ymyl_ignores_ordinary_topic_and_modes(monkeypatch):
    assert not ymyl.assess(meta={}, keyword="best crm for agencies", content_md="invest once in a tool")["is_ymyl"]
    monkeypatch.setenv("YMYL_MODE", "warn")
    r = ymyl.assess(meta={}, keyword="how to invest in index funds", content_md="x")
    assert not r["blocking"] and r["warnings"]
    monkeypatch.setenv("YMYL_MODE", "off")
    off = ymyl.assess(meta={}, keyword="how to invest in index funds", content_md="x")
    assert off["enabled"] is False and off["blocking"] == [] and off["warnings"] == []


def test_ymyl_blocks_in_the_quality_gate(monkeypatch):
    monkeypatch.delenv("YMYL_MODE", raising=False)
    res = quality_gate.assess(content_md="## Intro\nSome text about treatment of diabetes.", meta={},
                              title="Diabetes treatment guide", keyword="diabetes treatment")
    assert not res["pass"] and any(b.startswith("ymyl:") for b in res["blocking"])
    res2 = quality_gate.assess(content_md="## Intro\nSome text about treatment of diabetes. Not medical advice.",
                               meta={"reviewed_by": "Dr. Rao"}, title="Diabetes treatment guide",
                               keyword="diabetes treatment")
    assert not any(b.startswith("ymyl:") for b in res2["blocking"])


# ---- SERP gaps
BRIEF = "# T\n\n## SERP Gaps\n- Pricing tiers - buyers ask what it costs\n- Migration from spreadsheets - common\n\n## Next\nx"


def test_gaps_parsed_and_checked():
    gaps = serp_coverage.gaps_from_brief(BRIEF)
    assert len(gaps) == 2
    draft = "## What do the pricing tiers cost?\nPlans start low.\n\n## Other\nNothing else."
    res = serp_coverage.assess(draft, gaps)
    assert res["covered"] == 1 and len(res["missing"]) == 1 and "Migration" in res["missing"][0]


def test_gate_warns_on_missing_gap_and_discourse():
    meta = {"generation": {"checks": {}}, "brief": {"brief_content": BRIEF}}
    res = quality_gate.assess(content_md="## Pricing tiers\nCosts.", meta=meta, title="T", keyword="crm",
                              serp_gaps=serp_coverage.gaps_for(meta))
    assert any(w.startswith("serp gaps:") for w in res["warnings"])
    assert any(w.startswith("discourse:") for w in res["warnings"])
    meta["brief"]["brief_content"] += "\n\n## Discourse Appendix\n- people ask how to switch"
    res2 = quality_gate.assess(content_md="x", meta=meta, title="T", keyword="crm")
    assert not any(w.startswith("discourse:") for w in res2["warnings"])


def test_brief_payload_carries_gaps_and_discourse_into_prompt():
    brief = generation.build_brief_payload(keyword="crm", intent="informational",
                                           brief_meta={"brief_content": BRIEF, "discourse": ["how do I switch?"]})
    assert brief["serp_gaps"] and brief["discourse"] == ["how do I switch?"]
    prompt = generation.render_prompt(brief)
    assert "SERP GAPS" in prompt and "REAL USER QUESTIONS" in prompt


# ---- voice
def test_voice_flags_generic_filler_and_banned_phrases():
    bad = "In today's fast-paced world, let's delve into the game-changer. It's important to note this."
    r = voice_check.assess(bad, {"banned_phrases": ["game-changer"], "signature_phrases": ["plainly put"]})
    assert not r["pass"] and r["banned_hits"] and r["findings"]
    good = voice_check.assess("Plainly put, it costs 40 dollars and takes a day to set up.",
                              {"signature_phrases": ["plainly put"]})
    assert good["pass"] and good["score"] == 100


# ---- update radar
def test_radar_baseline_then_change(monkeypatch):
    import uuid
    base = f"https://x.test/{uuid.uuid4().hex}"          # the test database persists between runs
    pages = {f"{base}/a": "<html><p>one</p></html>",
             f"{base}/feed": "<rss><item><title>Old</title></item></rss>"}
    watch = [("A", f"{base}/a", "page"), ("Feed", f"{base}/feed", "feed")]
    first = update_radar.scan(fetch=lambda u: pages[u], watch=watch)
    assert first["baseline"] == ["A", "Feed"] and not first["changed"]
    again = update_radar.scan(fetch=lambda u: pages[u], watch=watch)
    assert not again["changed"]
    pages[f"{base}/a"] = "<html><p>one two</p></html>"
    pages[f"{base}/feed"] = "<rss><item><title>New</title></item><item><title>Old</title></item></rss>"
    third = update_radar.scan(fetch=lambda u: pages[u], watch=watch)
    assert {c["source"] for c in third["changed"]} == {"A", "Feed"}
    feed = next(c for c in third["changed"] if c["source"] == "Feed")
    assert feed["new_items"] == ["New"]
    assert "2 source(s) changed" in update_radar.digest_text(third)


def test_radar_survives_a_dead_source():
    def boom(url):
        raise OSError("down")
    res = update_radar.scan(fetch=boom, watch=[("A", "https://x.test/dead", "page")], store=False)
    assert res["errors"] and not res["changed"] and update_radar.digest_text(res) == ""


# ---- Core Web Vitals
def test_pagespeed_parses_field_data_and_verdicts():
    payload = {"loadingExperience": {"metrics": {
        "LARGEST_CONTENTFUL_PAINT_MS": {"percentile": 3100},
        "INTERACTION_TO_NEXT_PAINT": {"percentile": 150},
        "CUMULATIVE_LAYOUT_SHIFT_SCORE": {"percentile": 5}}}}
    res = pagespeed.measure("https://x.test/", fetch=lambda u: payload)
    m = res["metrics"]
    assert res["ok"] and res["has_field_data"]
    assert m["lcp_ms"]["verdict"] == "needs-improvement" and m["inp_ms"]["verdict"] == "good"
    assert m["cls"]["value"] == pytest.approx(0.05) and m["cls"]["verdict"] == "good"
    assert any("LCP" in w for w in pagespeed.warnings_for(res))


def test_pagespeed_falls_back_to_lab_and_survives_failure():
    lab = {"lighthouseResult": {"audits": {"largest-contentful-paint": {"numericValue": 5200},
                                            "cumulative-layout-shift": {"numericValue": 0.02}}}}
    res = pagespeed.measure("https://x.test/", fetch=lambda u: lab)
    assert res["metrics"]["lcp_ms"]["source"] == "lab" and res["metrics"]["lcp_ms"]["verdict"] == "poor"
    assert res["metrics"]["inp_ms"]["verdict"] == "unknown"

    def boom(u):
        raise TimeoutError()
    assert pagespeed.measure("https://x.test/", fetch=boom)["ok"] is False


# ---- repurpose bundle and link hygiene
def test_repurpose_uses_only_draft_text():
    from lib import repurpose
    body = ("## TL;DR\nA CRM stores customer data and reminds your team to follow up with every lead on time.\n\n"
            "## What does a CRM cost?\n" + "Plans vary by seat. " * 30 + "\n\n## How do you switch?\n" + "Export, map, import. " * 30 +
            "\n\n## Bottom Line\nPick the plan you will actually use. Skip add-ons at first.\n\n## Sources\n- x")
    out = repurpose.build(body, "CRM guide")
    assert out["video_seed"]["talking_points"] == ["What does a CRM cost", "How do you switch"]
    assert out["linkedin"].startswith("A CRM stores") and "Pick the plan" in out["linkedin"]
    assert out["x_thread"][0].startswith("A CRM stores") and out["x_thread"][-1].startswith("Pick the plan")
    assert repurpose.build("too short") == {}


def test_gate_warns_on_link_hygiene_but_does_not_block():
    links = " ".join(f"[best crm](https://a.test/{i})" for i in range(5))
    res = quality_gate.assess(content_md="## T\n" + links, meta={}, title="T", keyword="crm")
    assert any(w.startswith("links:") for w in res["warnings"])
    assert not any(b.startswith("links:") for b in res["blocking"])
