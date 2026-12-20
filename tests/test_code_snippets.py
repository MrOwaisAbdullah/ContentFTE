"""SEO-09: code snippets in a draft are checked before approval."""
from lib import code_snippets as cs
from lib.quality_gate import assess

GOOD = "Intro\n\n```python\n>>> import requests\n>>> requests.get('x')\n!pip install requests\nx = 1\n```\n"
BAD = "```python\ndef f(:\n    pass\n```\n\n```json\n{\"a\": 1,}\n```\n"
TRAP = "```python\nfrom agents import Agent\nagent = Agent(name='a', tools=[handoff_to_research])\n```\n"


def test_good_snippet_passes_and_lists_imports():
    r = cs.check(GOOD)
    assert r["checked"] == 1 and not r["errors"] and r["imports"] == ["requests"]


def test_syntax_and_json_errors():
    r = cs.check(BAD)
    assert len(r["errors"]) == 2


def test_abridged_json_skipped_and_trap_found():
    assert cs.check("```json\n{\"a\": 1, ...}\n```\n")["checked"] == 0
    r = cs.check(TRAP)
    assert any("handoffs" in e for e in r["errors"])
    assert cs.check("```python\nfrom datetime import datetime\ndatetime.utcnow()\n```\n")["deprecated"]


def test_gate_blocks_then_warn_mode(monkeypatch):
    monkeypatch.delenv("CODE_SNIPPET_GATE", raising=False)
    g = assess(content_md=BAD + " word" * 50)
    assert any(b.startswith("code:") for b in g["blocking"])
    monkeypatch.setenv("CODE_SNIPPET_GATE", "warn")
    g = assess(content_md=BAD + " word" * 50)
    assert not any(b.startswith("code:") for b in g["blocking"])
    assert any(w.startswith("code:") for w in g["warnings"])
