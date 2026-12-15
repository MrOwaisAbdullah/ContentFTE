"""lib.taxonomy — category/tag derivation for the Article → WP path (§5.11).

Pins the precedence and anti-drift rules:
    categories: brief/meta override > prefer-reuse lexical match vs existing
    > JEV Choice judge (stubbed here — never network) > title-cased
    propose-new. tags: deterministic only (keyword/title phrase + salient
    tokens, stopwords stripped, capped).

Offline by construction: every test injects a `jev=` stub, or relies on the
conftest offline guard (lib.jev_tools.jev_classify_category stubbed to "{}"
-> _jev_judge swallows -> None). Catch-alls ("Uncategorized") are never
reuse candidates, and the judge must answer action="reuse".
"""
from lib import taxonomy as tax


def _no_jev(topic, existing):
    raise AssertionError("jev judge must not be called in this test")


# --- tags (deterministic) -----------------------------------------------------

def test_derive_tags_brief_wins():
    tags = tax.derive_tags(keyword="ai agent tools",
                           title="Something Else",
                           brief={"tags": ["Custom", "from brief"]})
    assert tags == ["Custom", "from brief"]


def test_derive_tags_phrase_plus_salient_tokens():
    tags = tax.derive_tags(keyword="ai agent tools",
                           title="AI Agent Tools: The Complete Guide")
    assert tags[0] == "ai agent tools"
    assert "ai" in tags and "agent" in tags and "tools" in tags
    # stopwords/filler never become tags
    assert not ({"guide", "complete", "the"} & set(t.lower() for t in tags))
    assert len(tags) <= tax.MAX_TAGS


def test_derive_tags_dedupes_case_insensitively_and_caps():
    tags = tax.derive_tags(keyword="seo tools", title="SEO Tools Best Picks",
                           max_tags=3)
    assert len(tags) <= 3
    lowered = [t.lower() for t in tags]
    assert len(lowered) == len(set(lowered))


def test_derive_tags_empty_topic_is_empty():
    assert tax.derive_tags(keyword="", title="") == []


# --- category resolution precedence -------------------------------------------

def test_lexical_prefers_reuse_over_any_jev_call():
    name, score = tax._lexical_match(
        "ai agent tools comparison", ["AI Agents", "Web Development"])
    assert name == "AI Agents" and score == 1.0  # containment: ai+agent ⊆ topic

    category, source = tax.resolve_category(
        keyword="ai agent tools", title="AI Agent Tools Guide",
        existing=["AI Agents", "Web Development"], jev=_no_jev)
    assert (category, source) == ("AI Agents", "lexical")


def test_lexical_match_scores_specificity_on_ties():
    name, _ = tax._lexical_match("ai agent tools", ["AI", "AI Agents"])
    # both fully contained; the more specific (2 tokens) wins deterministically
    assert name == "AI Agents"


def test_lexical_miss_falls_through_to_jev_reuse():
    calls = []

    def judge(topic, existing):
        calls.append(topic)
        return "Data Engineering"  # judge picks an existing name

    existing = ["Data Engineering", "Product News"]
    category, source = tax.resolve_category(
        keyword="etl pipelines", title="Best ETL Pipelines",
        existing=existing, jev=judge)
    assert (category, source) == ("Data Engineering", "jev_reuse")
    assert len(calls) == 1


def test_lexical_miss_jev_can_judge_a_new_name():
    def judge(topic, existing):
        return "Data Engineering"  # NOT in existing -> fresh, judged name

    category, source = tax.resolve_category(
        keyword="etl pipelines", title="",
        existing=["Product News"], jev=judge)
    assert (category, source) == ("Data Engineering", "jev_new")


def test_jev_failure_falls_back_to_propose_new():
    def judge(topic, existing):
        raise RuntimeError("jev down")

    category, source = tax.resolve_category(
        keyword="wp acceptance", title="", existing=["AI Agents"], jev=judge)
    assert (category, source) == ("Wp Acceptance", "new")


def test_no_existing_terms_skips_jev_entirely():
    category, source = tax.resolve_category(
        keyword="wp acceptance", title="", existing=[], jev=_no_jev)
    assert (category, source) == ("Wp Acceptance", "new")
    assert category == "wp acceptance".title()


def test_propose_new_prefers_keyword_then_title():
    assert tax._propose_new("wp acceptance", "WP Acceptance Post") == "Wp Acceptance"
    assert tax._propose_new("", "Only Title Here") == "Only Title Here"
    assert tax._propose_new("", "") == ""


# --- full derivation -----------------------------------------------------------

def test_derive_taxonomy_brief_override_short_circuits_everything():
    result = tax.derive_taxonomy(
        keyword="ai agent tools", title="Whatever",
        brief={"categories": ["SEO", "AI"], "tags": ["x"]},
        existing_categories=["AI Agents"],
        jev=_no_jev)  # neither lexical nor jev runs for supplied fields
    assert result["categories"] == ["SEO", "AI"]
    assert result["category_source"] == "brief"
    assert result["tags"] == ["x"]
    assert result["tag_source"] == "brief"


def test_derive_taxonomy_meta_override_is_second_in_line():
    result = tax.derive_taxonomy(
        keyword="kw", title="Title",
        brief={"categories": [], "tags": []},
        meta={"categories": ["From Meta"], "tags": ["meta-tag"]})
    assert result["categories"] == ["From Meta"]
    assert result["category_source"] == "meta"
    assert result["tags"] == ["meta-tag"]
    assert result["tag_source"] == "meta"


def test_derive_taxonomy_mixed_fields_derive_independently():
    result = tax.derive_taxonomy(
        keyword="ai agent tools", title="AI Agent Tools Guide",
        brief={"tags": ["brief-tag"]},
        existing_categories=["AI Agents"], jev=_no_jev)
    assert result["categories"] == ["AI Agents"]      # derived (lexical)
    assert result["category_source"] == "lexical"
    assert result["tags"] == ["brief-tag"]            # supplied
    assert result["tag_source"] == "brief"


def test_derive_taxonomy_never_empty_categories_with_a_topic():
    result = tax.derive_taxonomy(keyword="some topic", title="",
                                 existing_categories=[], jev=_no_jev)
    assert result["categories"] == ["Some Topic"]
    assert result["category_source"] == "new"


def test_derive_taxonomy_tolerates_none_inputs():
    result = tax.derive_taxonomy(keyword="", title="", brief=None, meta=None)
    assert result["categories"] == []   # no topic -> safety net downstream
    assert result["tags"] == []


def test_derive_taxonomy_caps_categories_and_tags():
    result = tax.derive_taxonomy(
        keyword="k", title="t",
        brief={"categories": ["A", "B", "C", "D"],
               "tags": ["1", "2", "3", "4", "5", "6"]})
    assert len(result["categories"]) == tax.MAX_CATEGORIES
    assert len(result["tags"]) == tax.MAX_TAGS


# --- JEV judge env gate ---------------------------------------------------------

def test_jev_judge_requires_api_key(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    assert tax._jev_judge("topic", ["AI Agents"]) is None


def test_jev_judge_uses_key_and_swallows_errors(monkeypatch):
    import lib.jev_tools

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    monkeypatch.setattr(
        lib.jev_tools, "jev_classify_category",
        lambda topic, existing: '{"action": "reuse", "category": "AI Agents"}')
    assert tax._jev_judge("topic", ["AI Agents"]) == "AI Agents"

    def boom(topic, existing):
        raise RuntimeError("jev down")

    monkeypatch.setattr(lib.jev_tools, "jev_classify_category", boom)
    assert tax._jev_judge("topic", ["AI Agents"]) is None


def test_jev_judge_empty_existing_never_calls(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")

    def boom(topic, existing):
        raise AssertionError("no judgment without an existing taxonomy")

    import lib.jev_tools
    monkeypatch.setattr(lib.jev_tools, "jev_classify_category", boom)
    assert tax._jev_judge("topic", []) is None


# --- live-observed guards (first backfill: 3/3 jev_reuse=Uncategorized) -----

def test_jev_judge_ignores_non_reuse_action(monkeypatch):
    import lib.jev_tools

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    monkeypatch.setattr(
        lib.jev_tools, "jev_classify_category",
        lambda topic, existing:
            '{"action": "propose_new", "category": "Uncategorized", '
            '"confidence": 0.3}')
    assert tax._jev_judge("topic", ["AI Agents"]) is None
    monkeypatch.setattr(
        lib.jev_tools, "jev_classify_category",
        lambda topic, existing:
            '{"category": "Uncategorized", "confidence": 0.9}')
    assert tax._jev_judge("topic", ["AI Agents"]) is None


def test_catch_all_is_never_a_reuse_candidate():
    def jev_boom(topic, existing):
        raise AssertionError(f"catch-all must be filtered before JEV: {existing}")

    category, source = tax.resolve_category(
        keyword="Anthropic Haiku 5.5 vs Deepseek V4.1 Flash",
        title="Anthropic Haiku 5.5 vs DeepSeek V4.1 Flash: Which Should You Choose?",
        existing=["Uncategorized", "Default Category"], jev=jev_boom)
    assert source == "new"
    assert category == "Anthropic Haiku 5.5 vs Deepseek V4.1 Flash".title()


def test_catch_all_filtered_but_real_categories_still_reuse():
    category, source = tax.resolve_category(
        keyword="ai agent tools",
        title="Best AI Agent Tools",
        existing=["Uncategorized", "AI Agents"],
        jev=_no_jev)
    assert (category, source) == ("AI Agents", "lexical")


# --- JEV tool: the choice must be able to say "none of these" ----------------

def test_jev_tool_none_escape_maps_to_propose_new(monkeypatch):
    import json
    import types

    import lib.jev_tools as jt

    captured = {}

    def fake_call_jev_sync(state, questions):
        captured["criteria"] = questions["category"]["criteria"]
        ans = types.SimpleNamespace(choice="(propose new: none of these fit)",
                                    confidence=0.9)
        usage = types.SimpleNamespace(model_dump=lambda: {"tokens": 1})
        return types.SimpleNamespace(answers={"category": ans}, usage=usage)

    monkeypatch.setattr(jt, "call_jev_sync", fake_call_jev_sync)
    out = json.loads(jt.jev_classify_category("Haiku vs DeepSeek",
                                              json.dumps(["SEO"])))
    assert "(propose new: none of these fit)" in captured["criteria"]
    assert out["action"] == "propose_new"
    assert out["fallback"] is False
    assert out["category"] == "Haiku vs DeepSeek".title()


def test_jev_tool_still_reuses_a_confident_match(monkeypatch):
    import json
    import types

    import lib.jev_tools as jt

    def fake_call_jev_sync(state, questions):
        ans = types.SimpleNamespace(choice="SEO", confidence=0.9)
        usage = types.SimpleNamespace(model_dump=lambda: {"tokens": 1})
        return types.SimpleNamespace(answers={"category": ans}, usage=usage)

    monkeypatch.setattr(jt, "call_jev_sync", fake_call_jev_sync)
    out = json.loads(jt.jev_classify_category("on-page SEO checklist",
                                              json.dumps(["SEO", "Reviews"])))
    assert out["action"] == "reuse"
    assert out["category"] == "SEO"


# --- SEO-22: minimum article count before a NEW term is created --------------------------------------------------
def test_a_new_category_that_would_hold_one_post_falls_back_to_the_closest_existing_one(monkeypatch):
    from lib.taxonomy import derive_taxonomy
    monkeypatch.setenv("TAXONOMY_TERM_MIN_POSTS", "2")
    tax = derive_taxonomy(keyword="crm onboarding checklist", title="CRM Onboarding Checklist",
                          existing_categories=["Sales CRM", "Marketing"], existing_tags=[],
                          sibling_topics=["email marketing tips"], jev=lambda *a: None)
    assert tax["categories"] == ["Sales CRM"] and tax["category_source"] == "lexical_weak"


def test_a_new_category_shared_with_another_article_is_created(monkeypatch):
    from lib.taxonomy import derive_taxonomy
    tax = derive_taxonomy(keyword="kubernetes", title="Kubernetes basics", existing_categories=["Marketing"],
                          existing_tags=[], sibling_topics=["kubernetes autoscaling"], jev=lambda *a: None)
    assert tax["categories"] == ["Kubernetes"] and tax["category_source"] == "new"


def test_no_overlap_keeps_the_new_category_rather_than_misfiling(monkeypatch):
    from lib.taxonomy import derive_taxonomy
    tax = derive_taxonomy(keyword="sourdough starter", title="Sourdough starter", existing_categories=["Marketing"],
                          existing_tags=[], sibling_topics=[], jev=lambda *a: None)
    assert tax["categories"] == ["Sourdough Starter"]


def test_derived_tags_keep_only_existing_or_shared_terms(monkeypatch):
    from lib.taxonomy import derive_taxonomy
    monkeypatch.setenv("DERIVED_TAGS_MAX", "5")
    tax = derive_taxonomy(keyword="python async tutorial", title="Python async tutorial",
                          existing_categories=["Python"], existing_tags=["Async"],
                          sibling_topics=["python packaging", "django on python"])
    # "python async tutorial" (one post) dropped; "python" shared by siblings; "async" already exists
    assert [t.lower() for t in tax["tags"]] == ["python", "async"]


def test_without_sibling_evidence_the_old_behaviour_is_kept():
    from lib.taxonomy import derive_taxonomy
    tax = derive_taxonomy(keyword="python async", title="Python async", existing_categories=["Marketing"],
                          jev=lambda *a: None)
    assert tax["categories"] == ["Python Async"] and "python async" in [t.lower() for t in tax["tags"]]
