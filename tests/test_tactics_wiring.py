"""§5.15 tactics wiring: skill-pack existence + citation, the PAA/comparison
brief builders, cluster planning, and the agent references that point at them.

The skill pack is a tracked artifact (skills/seo-pack/); `lib/tactics.py` and
`tools/tactics_tool.py` are pure (no LLM/network). Mirrored to
~/.claude/skills/seo-pack/ for Claude Code sessions.
"""
import json
import os

import pytest

from lib import tactics
from tools import tactics_tool

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ---------------------------------------------------------------------------
# Skill pack artifacts
# ---------------------------------------------------------------------------
def test_skill_pack_files_exist():
    skill = os.path.join(REPO_ROOT, tactics.SKILL_PACK_SKILL)
    assert os.path.isfile(skill), f"missing {skill}"
    assert len(tactics.SKILL_REFERENCES) == 20
    for key, rel in tactics.SKILL_REFERENCES.items():
        path = os.path.join(REPO_ROOT, tactics.SKILL_PACK_DIR, rel)
        assert os.path.isfile(path), f"missing reference for {key}: {path}"


def test_skill_pack_has_new_topic_references():
    refs = set(tactics.SKILL_REFERENCES)
    assert {
        "experience-authorship", "ai-content-policy", "images",
        "meta-and-indexing", "structured-data", "spam-guardrails",
        "update-radar",
    } <= refs


def test_reference_path_known_and_unknown():
    p = tactics.reference_path("keyword-strategy")
    assert p.endswith("references/keyword-strategy.md")
    # unknown section never 404s mid-prompt -- falls back to SKILL.md
    assert tactics.reference_path("does-not-exist") == tactics.SKILL_PACK_SKILL


def test_skill_pack_block_cites_path_and_refs():
    block = tactics.skill_pack_block()
    assert tactics.SKILL_PACK_SKILL in block
    assert "references/keyword-strategy.md" in block
    assert "references/eval-gates.md" in block


# ---------------------------------------------------------------------------
# classify_keyword
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("kw,expected", [
    ("WordPress vs Squarespace", "comparison"),
    ("Notion versus Evernote", "comparison"),
    ("Airtable compared to Excel", "comparison"),
    ("best CRM for dental clinics", "listicle"),
    ("cheapest vpn", "listicle"),
    ("what is a knowledge graph", "article"),
])
def test_classify_keyword(kw, expected):
    assert tactics.classify_keyword(kw) == expected


# ---------------------------------------------------------------------------
# PAA + comparison builders
# ---------------------------------------------------------------------------
def test_build_paa_page_spec():
    spec = tactics.build_paa_page_spec(
        "How long does SEO take to work?", "seo timeline", link_to="/blog/seo-timeline/")
    assert spec["page_type"] == "paa"
    assert spec["h1"] == "How long does SEO take to work?"
    assert spec["target_words"] == 120
    assert "/faq/" in spec["url_path"]
    # C1: FAQPage markup is optional (no rich result since May 2026), never a blocker
    assert spec["faq_schema"] is False
    assert spec["faq_schema_optional"] is True
    assert not any("FAQPage" in r for r in spec["required"])
    assert spec["internal_link_to"] == "/blog/seo-timeline/"
    assert spec["reference"].endswith("brief-research.md")


def test_build_paa_page_spec_does_not_require_faq_schema():
    spec = tactics.build_paa_page_spec("Why?", "kw")
    assert spec["faq_schema"] is False
    assert all("FAQPage" not in r for r in spec["required"])


def test_build_comparison_page_spec():
    spec = tactics.build_comparison_page_spec(
        "ContentFTE", "Jasper", "contentfte vs jasper", benefits=["automation"])
    assert spec["h1"] == "ContentFTE vs Jasper"
    assert spec["client"] == "ContentFTE"
    assert spec["competitor"] == "Jasper"
    assert spec["neutral_tone"] is True
    assert spec["competitor_linked"] is True
    assert spec["factcheck_required"] is True
    assert spec["client_differentiators"] == ["automation"]
    assert len(spec["required_sections"]) >= 5
    assert any("competitor" in r.lower() for r in spec["rules"])
    assert spec["reference"].endswith("coverage-multiplication.md")


# ---------------------------------------------------------------------------
# Cluster planning
# ---------------------------------------------------------------------------
def test_plan_cluster_groups_and_reports_holes():
    plan = tactics.plan_cluster(
        "email marketing automation",
        ["email marketing tools", "marketing automation pricing", "sourdough recipes"],
    )
    assert plan["hub"] == "email marketing automation"
    assert plan["assigned_pct"] == 67  # 2 of 3 attach to the hub
    assert plan["holes"] == 1
    kws = {s["keyword"] for s in plan["spokes"]}
    assert "email marketing tools" in kws
    assert "sourdough recipes" not in kws
    assert plan["uncovered"] == ["sourdough recipes"]


def test_plan_cluster_empty_is_safe():
    plan = tactics.plan_cluster("seed keyword", [])
    assert plan["assigned_pct"] == 0
    assert plan["spokes"] == []


# ---------------------------------------------------------------------------
# tools/tactics_tool.py wrappers
# ---------------------------------------------------------------------------
def test_get_skill_pack_tool():
    out = tactics_tool.get_skill_pack()
    assert out["status"] == "ok"
    assert out["skill"] == tactics.SKILL_PACK_SKILL
    assert len(out["references"]) == 20
    # section-scoped call returns one reference
    out2 = tactics_tool.get_skill_pack("eval-gates")
    assert out2["reference"].endswith("references/eval-gates.md")


def _fresh_db():
    import lib.db as db
    if db._engine is not None:
        db._engine.dispose()
    db._engine = None
    db._SessionLocal = None


UNIQUE = "Our own benchmark of 40 sites: median time-to-rank was 11 weeks (raw data in the appendix)."


def test_build_paa_page_tool_requires_question(monkeypatch, tmp_path):
    _fresh_db()
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'paa.db'}")
    monkeypatch.setenv("PAA_ATOMIZATION", "on")
    assert tactics_tool.build_paa_page("", "kw")["status"] == "error"
    ok = tactics_tool.build_paa_page("What is X?", "kw", unique_data=UNIQUE)
    assert ok["status"] == "ok"
    assert ok["spec"]["page_type"] == "paa" and ok["spec"]["unique_data"] == UNIQUE


def test_paa_atomization_is_opt_in_needs_unique_data_and_is_capped(monkeypatch, tmp_path):
    _fresh_db()
    """SEO-06: one thin page per PAA question is the scaled-content pattern Google targets."""
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'paa2.db'}")
    monkeypatch.delenv("PAA_ATOMIZATION", raising=False)
    assert tactics_tool.build_paa_page("Why?", "kw", unique_data=UNIQUE)["status"] == "disabled"
    monkeypatch.setenv("PAA_ATOMIZATION", "on")
    assert tactics_tool.build_paa_page("Why?", "kw")["status"] == "error"                   # no unique data
    assert tactics_tool.build_paa_page("Why?", "kw", unique_data="short")["status"] == "error"
    monkeypatch.setenv("PAA_MAX_PAGES", "2")
    for q in ("Q1?", "Q2?"):
        assert tactics_tool.build_paa_page(q, "kw", unique_data=UNIQUE)["status"] == "ok"
    over = tactics_tool.build_paa_page("Q3?", "kw", unique_data=UNIQUE)
    assert over["status"] == "error" and "limit reached" in over["message"]


def test_paa_value_test_rejects_thin_or_duplicate_data():
    assert tactics.paa_value_test("", UNIQUE)["pass"] is False
    assert tactics.paa_value_test("Why?", "short")["pass"] is False
    parent = "In our benchmark of 40 sites, median time-to-rank was 11 weeks."
    dup = tactics.paa_value_test("Why?", parent, parent_answer=parent)
    assert dup["pass"] is False and any("duplicates" in r for r in dup["reasons"])
    assert tactics.paa_value_test("Why?", UNIQUE)["pass"] is True


def test_paa_weekly_and_cluster_caps(monkeypatch, tmp_path):
    _fresh_db()
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'paa-caps.db'}")
    monkeypatch.setenv("PAA_ATOMIZATION", "on")
    monkeypatch.setenv("PAA_WEEKLY_MAX", "2")
    monkeypatch.setenv("PAA_CLUSTER_MAX", "3")
    monkeypatch.setenv("PAA_MAX_PAGES", "10")
    # site A: weekly cap allows 2, third fails even for a different keyword
    assert tactics_tool.build_paa_page("Q1?", "cluster-a", unique_data=UNIQUE)["status"] == "ok"
    assert tactics_tool.build_paa_page("Q2?", "cluster-a", unique_data=UNIQUE)["status"] == "ok"
    over = tactics_tool.build_paa_page("Q3?", "cluster-b", unique_data=UNIQUE)
    assert over["status"] == "error" and "weekly limit reached" in over["message"]
    # site B: per-cluster cap (set lower) counts only that keyword
    monkeypatch.setenv("PAA_WEEKLY_MAX", "10")
    monkeypatch.setenv("PAA_CLUSTER_MAX", "1")
    assert tactics_tool.build_paa_page("Q1?", "cluster-a", unique_data=UNIQUE, site_slug="b")["status"] == "ok"
    over2 = tactics_tool.build_paa_page("Q2?", "cluster-a", unique_data=UNIQUE, site_slug="b")
    assert over2["status"] == "error" and "cluster limit reached" in over2["message"]
    ok_other = tactics_tool.build_paa_page("Q2?", "cluster-other", unique_data=UNIQUE, site_slug="b")
    assert ok_other["status"] == "ok"


def test_paa_merge_option_is_allowed_even_when_atomization_is_off(monkeypatch, tmp_path):
    _fresh_db()
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'paa-merge.db'}")
    monkeypatch.delenv("PAA_ATOMIZATION", raising=False)
    out = tactics_tool.build_paa_page(
        "Why does it fail?", "kw", link_to="/blog/parent/", merge_into_parent=True)
    assert out["status"] == "ok" and out["action"] == "merge"
    spec = out["spec"]
    assert spec["page_type"] == "paa_merge" and spec["new_url"] is None
    assert spec["merge_into"] == "/blog/parent/"
    assert any("parent article" in i for i in spec["instructions"])
    # no page spec audit row recorded
    assert tactics_tool._paa_pages_since(30) == 0


def test_build_comparison_page_tool_requires_both():
    assert tactics_tool.build_comparison_page("A", "")["status"] == "error"
    assert tactics_tool.build_comparison_page("", "B")["status"] == "error"
    ok = tactics_tool.build_comparison_page("A", "B")
    assert ok["status"] == "ok"
    assert ok["spec"]["h1"] == "A vs B"


def test_plan_keyword_cluster_tool_json_handling():
    assert tactics_tool.plan_keyword_cluster("", "[]")["status"] == "error"
    assert tactics_tool.plan_keyword_cluster("kw", "not json")["status"] == "error"
    assert tactics_tool.plan_keyword_cluster("kw", '{"a":1}')["status"] == "error"
    ok = tactics_tool.plan_keyword_cluster(
        "email marketing", json.dumps(["email marketing tools"]))
    assert ok["status"] == "ok"
    assert ok["plan"]["hub"] == "email marketing"


# ---------------------------------------------------------------------------
# Agent wiring (prompts cite the skill pack; brief agent has the new tools)
# ---------------------------------------------------------------------------
def _tool_names(agent):
    return {
        getattr(t, "name", None) or getattr(t, "tool_name", None)
        for t in agent.tools
    }


def test_brief_agent_has_tactics_tools():
    from blog_agent.blog_agents import brief_agent

    names = _tool_names(brief_agent)
    for tool in ("get_skill_pack_tool", "build_paa_page_tool",
                 "build_comparison_page_tool", "plan_keyword_cluster_tool"):
        assert tool in names, tool


def test_brief_agent_instructions_cite_skill_pack_and_brief_types():
    from blog_agent.blog_agents import brief_agent

    txt = brief_agent.instructions
    assert "skills/seo-pack/SKILL.md" in txt
    assert "get_skill_pack_tool" in txt
    assert "PAA Atomization" in txt
    assert "Comparison Page Spec" in txt
    assert "Cluster Plan" in txt


def test_draft_and_eval_agents_cite_skill_pack():
    from blog_agent.blog_agents import content_generator_agent, content_evaluation_agent

    assert "skills/seo-pack/SKILL.md" in content_generator_agent.instructions
    assert "skills/seo-pack/SKILL.md" in content_evaluation_agent.instructions
