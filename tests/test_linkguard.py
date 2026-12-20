"""Phase 1 §5.6 internal-link hardening — lib/linkguard + tools/linkguard_tool."""
import os

from lib.linkguard import (
    check_hygiene,
    classify_links,
    extract_links,
    inbound_counts,
    rescue_order,
)
from tools.linkguard_tool import check_link_hygiene, fetch_rescue_links

BASE = "https://owaisabdullah.dev"

GOOD_DRAFT = "\n".join(
    [
        "Intro with [guide A](https://owaisabdullah.dev/blog/guide-a) and "
        "[guide B](https://owaisabdullah.dev/blog/guide-b).",
        "More with [guide C](https://owaisabdullah.dev/blog/guide-c), "
        "[guide D](https://owaisabdullah.dev/blog/guide-d).",
        "Cite [Coffee Review](https://coffeereview.com/x) and "
        "[SCA](https://sca.coffee/y).",
        "One more internal [guide E](https://owaisabdullah.dev/blog/guide-e).",
    ]
)


def test_extract_and_classify_links():
    links = extract_links(GOOD_DRAFT)
    assert len(links) == 7
    classified = classify_links(links, base_url=BASE)
    assert len(classified["internal"]) == 5
    assert len(classified["external"]) == 2


def test_hygiene_pass_and_duplicate_anchor_detection():
    report = check_hygiene(GOOD_DRAFT, base_url=BASE)
    assert report["pass"] is True
    assert report["internal_count"] == 5 and report["external_count"] == 2
    assert report["duplicate_anchors"] == {}

    # same exact-match anchor 3x -> fails (max 2)
    spammy = " ".join(
        f"[best espresso machine](https://owaisabdullah.dev/blog/p{i})"
        for i in range(3)
    )
    bad = check_hygiene(spammy, base_url=BASE)
    assert bad["pass"] is False
    assert "best espresso machine" in bad["duplicate_anchors"]
    assert any("anchor diversity" in g for g in bad["guidance"])


def test_hygiene_flags_too_few_internal_links():
    only_external = "[NYT](https://nytimes.com/a) and [Guardian](https://theguardian.com/b)"
    report = check_hygiene(only_external, base_url=BASE)
    assert report["pass"] is False
    assert report["internal_count"] == 0
    assert any("3-8" in g for g in report["guidance"])


def test_inbound_counts_counts_other_posts_linking_in():
    source_hrefs = {
        "/blog/post-one": ["https://owaisabdullah.dev/blog/target-post", "https://x.com/a"],
        "/blog/post-two": ["https://other.host/blog/target-post"],
        "/blog/target-post": ["https://owaisabdullah.dev/blog/target-post"],
    }
    counts = inbound_counts(
        source_hrefs,
        ["/blog/target-post", "/blog/lonely"],
        self_slug="/blog/target-post",
    )
    # post-one + post-two hit; self link ignored
    assert counts["/blog/target-post"] == 2
    assert counts["/blog/lonely"] == 0


def test_rescue_order_puts_orphans_first_stable():
    candidates = [
        {"slug": "/blog/linked-3", "inbound": 5},
        {"slug": "/blog/zero", "inbound": 0},
        {"slug": "/blog/two", "inbound": 2},
        {"slug": "/blog/also-zero", "inbound": 0},
        {"slug": "/blog/linked-4", "inbound": 9},
    ]
    counts = {c["slug"]: c["inbound"] for c in candidates}
    ordered = rescue_order(candidates, counts)
    slugs = [c["slug"] for c in ordered]
    # needy first ascending; ties keep original relative order (stable)
    assert slugs == [
        "/blog/zero",
        "/blog/also-zero",
        "/blog/two",
        "/blog/linked-3",
        "/blog/linked-4",
    ]


def test_check_link_hygiene_tool_envelope():
    ok = check_link_hygiene(GOOD_DRAFT, base_url=BASE)
    assert ok["status"] == "ok" and ok["pass"] is True

    empty = check_link_hygiene("   ")
    assert empty["status"] == "error" and empty["pass"] is False


def test_fetch_rescue_links_degrades_without_env(monkeypatch):
    monkeypatch.delenv("SANITY_PROJECT_ID", raising=False)
    result = fetch_rescue_links("coffee makers", max_results=3)
    assert result["status"] == "error"
    assert result["links"] == []
    assert "Failed to fetch rescue links" in result["error"]


def test_generator_wires_link_hardening():
    from blog_agent.blog_agents import content_generator_agent

    instr = content_generator_agent.instructions
    assert "fetch_rescue_links_tool" in instr
    assert "check_link_hygiene_tool" in instr
    assert "Orphan rescue" in instr and "needs_rescue" in instr
    assert "3-8" in instr

    names = {getattr(t, "name", None) for t in content_generator_agent.tools}
    assert "fetch_rescue_links_tool" in names
    assert "check_link_hygiene_tool" in names


def test_inbound_counts_match_the_whole_path_not_a_substring():
    """SEO-13: /blog/ai must not be credited by a link to /blog/ai-agents (it hid real orphans)."""
    counts = inbound_counts(
        {"/blog/other": ["https://s.test/blog/ai-agents", "/blog/ai-agents/?utm=x"],
         "/blog/third": ["https://s.test/blog/ai/#faq"]},
        ["ai", "ai-agents", "agents"],
    )
    assert counts == {"ai": 1, "ai-agents": 1, "agents": 0}


def test_minimum_internal_links_scale_to_what_the_site_has():
    """SEO-13: a site with 1 other post must not be asked for 3 internal links (it deadlocked drafts)."""
    from lib.linkguard import check_hygiene
    md = "Read [our guide](/blog/guide) and the [source](https://ext.example/a)."
    assert check_hygiene(md, base_url="https://s.test")["pass"] is False                  # fixed minimum of 3
    assert check_hygiene(md, base_url="https://s.test", available_internal=1)["pass"] is True
    assert check_hygiene("no links", base_url="https://s.test", available_internal=0)["internal_count"] == 0


def test_find_orphans_lists_pages_nothing_links_to():
    from lib.linkguard import find_orphans
    pages = ["/blog/a", "/blog/b", "/blog/c", "/blog/ai", "/blog/ai-agents"]
    hrefs = {
        "/blog/a": ["https://s.test/blog/b", "/blog/a"],            # a's self-link does not count
        "/blog/b": ["/blog/ai-agents/#faq"],
        "/blog/c": [],
    }
    assert find_orphans(pages, hrefs) == ["/blog/a", "/blog/ai", "/blog/c"]
    assert find_orphans(["/", "/blog/x"], {}, home="/") == ["/blog/x"]


def test_path_key_treats_www_and_bare_host_as_the_same_site():
    from lib.linkguard import path_key
    assert path_key("https://www.example.com/blog/x/", "https://www.example.com") == "/blog/x"
    assert path_key("https://example.com/blog/x", "https://www.example.com") == "/blog/x"
    assert path_key("https://WWW.Example.com/Blog/X", "https://example.com/") == "/blog/x"
    assert path_key("https://other.com/blog/x", "https://www.example.com") == ""


# --- SEO-13: structure assessment wired into the gate ---------------------------------------------------------------
def _sibs(n, links=None):
    links = links or {}
    return [(f"/blog/post-{i}", f"Kubernetes topic {i}" if i % 2 else f"Gardening {i}", links.get(i, ""))
            for i in range(n)]


def test_old_posts_are_deep_through_pagination_and_related_ones_are_suggested():
    from lib.linkguard import assess_structure, index_depths
    assert index_depths(["/a", "/b", "/c"], page_size=2) == {"/a": 2, "/b": 2, "/c": 3}
    rep = assess_structure("/blog/new", "Scaling Kubernetes clusters in production.", _sibs(30), page_size=10)
    assert rep["deep_pages"] > 0
    assert rep["suggest"] and all("Kubernetes" in d["title"] for d in rep["suggest"])
    assert any("hard to reach" in w for w in rep["warnings"])


def test_in_body_links_shorten_depth_and_count_as_inbound():
    from lib.linkguard import assess_structure
    # newest post links to the oldest Kubernetes post, so it is 3 clicks away, not 4+
    sibs = _sibs(31, {0: "[old](/blog/post-29)"})
    rep = assess_structure("/blog/post-29", "Kubernetes.", [s for s in sibs if s[0] != "/blog/post-29"],
                           page_size=10, published=True)
    assert rep["inbound"] == 1 and rep["orphan"] is False
    lonely = assess_structure("/blog/lonely", "x", _sibs(3), published=True)
    assert lonely["orphan"] is True and any("orphan page" in w for w in lonely["warnings"])


def test_role_rule_flags_a_hub_without_a_money_link():
    from lib.linkguard import assess_structure
    rep = assess_structure("/blog/hub", "[guide](/blog/x)", [], role="hub", money_targets=["/pricing"])
    assert rep["role"]["pass"] is False and any("BOFU" in w for w in rep["warnings"])


def test_the_gate_reports_structure_as_advice_only():
    from lib import quality_gate
    out = quality_gate.assess(content_md="Hello world " * 50, meta={},
                              structure={"inbound": 0, "orphan": True, "deep_pages": 2, "suggest": [],
                                         "warnings": ["orphan page: no other post links here"]})
    assert out["checks"]["structure"]["orphan"] is True
    assert "orphan page: no other post links here" in out["warnings"]
    assert not any("orphan" in b for b in out["blocking"])
