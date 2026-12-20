"""PIPE-01: the Sheets content stage enforces the fact-check gate in code."""
import pytest


def _brief(**data):
    return {"status": "success", "found": True, "data": {"Keyword/Topic": "crm pricing", **data}}


class _Item:
    def __init__(self, output):
        self.type = "tool_call_output_item"
        self.output = output


class _Run:
    def __init__(self, *outputs):
        self.new_items = [_Item(o) for o in outputs]


def test_an_unsupported_figure_blocks_the_draft(monkeypatch):
    from scripts import run_stage as rs
    monkeypatch.delenv("CONTENT_FACTCHECK", raising=False)
    draft = {"Generated Content": "HubSpot costs $45 per month and 73% of teams use it."}
    research = _Run({"results": [{"content": "HubSpot Starter costs $45 per month."}]})
    with pytest.raises(RuntimeError, match="fact-check gate failed.*73%"):
        rs._enforce_factcheck_gate(draft, _brief(), research)


def test_supported_figures_pass_and_tool_outputs_count_as_evidence(monkeypatch):
    from scripts import run_stage as rs
    draft = {"Generated Content": "HubSpot costs $45 per month and 73% of teams use it."}
    research = _Run({"results": [{"content": "HubSpot Starter costs $45 per month. A survey: 73% of teams use a CRM."}]})
    assert rs._enforce_factcheck_gate(draft, _brief(), research)["pass"] is True


def test_the_draft_echoed_by_a_sheet_write_is_not_evidence(monkeypatch):
    from scripts import run_stage as rs
    draft = {"Generated Content": "Teams save 41 hours a month."}
    echo = _Run({"status": "success", "message": "Row appended to generated_posts", "row": "Teams save 41 hours a month."},
                "Search result: CRMs help teams save time.")
    with pytest.raises(RuntimeError):
        rs._enforce_factcheck_gate(draft, _brief(), echo)


def test_no_research_warns_and_warn_mode_never_blocks(monkeypatch):
    from scripts import run_stage as rs
    monkeypatch.setattr(rs, "_content_factcheck_corpus", lambda *a, **k: [])
    assert rs._enforce_factcheck_gate({"Generated Content": "99% of X."}, _brief())["skipped"] == "no research"
    monkeypatch.undo()
    monkeypatch.setenv("CONTENT_FACTCHECK", "warn")
    out = rs._enforce_factcheck_gate({"Generated Content": "99% of X."}, _brief(), _Run("unrelated text"))
    assert out["pass"] is False                                    # reported, not raised
