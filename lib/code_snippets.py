"""SEO-09: check the code a draft publishes before a reader copies it.

A cheap evaluator scores code it cannot run, so a snippet that does not even parse, or that calls an API its
library removed, used to sail through with a 94. This module checks every fenced block it understands:

* python - `ast.parse` (REPL prompts `>>> ` / `... ` and notebook `!pip` / `%magic` lines stripped first)
* json   - `json.loads` (skipped when the block is visibly abridged: `...` or `//` comments)
* known API traps - a small table of calls that were REMOVED (blocking) or deprecated (warning) in widely used
  libraries, e.g. the A1 article that passed openai-agents handoffs as `tools=[...]`.

It also lists the third-party modules each Python block imports, so a reviewer (or a docs lookup) knows which
library versions the snippet is written against. Pure: no network, no execution of the snippet.
"""
from __future__ import annotations

import ast
import json
import os
import re
import sys
from typing import Any, Dict, List

_FENCE = re.compile(r"^(```|~~~)[ \t]*([A-Za-z0-9_+.-]*)[^\n]*\n(.*?)^\1[ \t]*$", re.M | re.S)
_PY = {"python", "py", "python3", "py3"}
_JSON = {"json"}

# (regex, message, severity) - severity "removed" blocks, "deprecated" warns.
API_TRAPS = [
    (re.compile(r"\bopenai\.(ChatCompletion|Completion|Embedding)\.create\b"),
     "openai.{0}.create was removed in openai-python 1.0 - use client.chat.completions.create / "
     "client.embeddings.create", "removed"),
    (re.compile(r"\bfrom\s+langchain\.(llms|chat_models|embeddings|vectorstores)\s+import\b"),
     "langchain.{0} moved to langchain_community / langchain_openai (the old path is gone in langchain 0.2+)",
     "removed"),
    (re.compile(r"\btools\s*=\s*\[[^\]]*\bhandoff", re.S),
     "openai-agents handoffs go in Agent(handoffs=[...]) / handoff(), not in tools=[...]", "removed"),
    (re.compile(r"\bdatetime\.utcnow\(\)"),
     "datetime.utcnow() is deprecated since Python 3.12 - use datetime.now(timezone.utc)", "deprecated"),
    (re.compile(r"\bpkg_resources\b"),
     "pkg_resources is deprecated - use importlib.metadata / importlib.resources", "deprecated"),
]


def mode() -> str:
    """CODE_SNIPPET_GATE: block (default) - a snippet that cannot parse or calls a removed API blocks approval;
    warn - reported only; off - not checked."""
    val = (os.environ.get("CODE_SNIPPET_GATE") or "block").strip().lower()
    return val if val in ("block", "warn", "off") else "block"


def extract_blocks(markdown: str) -> List[Dict[str, Any]]:
    out = []
    for m in _FENCE.finditer(markdown or ""):
        out.append({"lang": (m.group(2) or "").strip().lower(), "code": m.group(3),
                    "line": (markdown or "")[: m.start()].count("\n") + 1})
    return out


def _clean_python(code: str) -> str:
    lines = []
    for raw in code.splitlines():
        stripped = raw.lstrip()
        if stripped.startswith(("!", "%")):
            continue
        if stripped.startswith(">>> ") or stripped == ">>>":
            raw = stripped[4:]
        elif stripped.startswith("... ") and lines:
            raw = stripped[4:]
        lines.append(raw)
    return "\n".join(lines)


def _imports(tree: ast.AST) -> List[str]:
    mods = []
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names = [node.module]
        for n in names:
            top = n.split(".")[0]
            if top and top not in sys.stdlib_module_names and top not in mods:
                mods.append(top)
    return mods


def check(markdown: str) -> Dict[str, Any]:
    """{blocks, checked, errors: [...], deprecated: [...], imports: [...]}; each finding names the block's line."""
    blocks = extract_blocks(markdown)
    errors: List[str] = []
    deprecated: List[str] = []
    imports: List[str] = []
    checked = 0
    for b in blocks:
        lang, code, line = b["lang"], b["code"], b["line"]
        if lang in _PY:
            checked += 1
            try:
                tree = ast.parse(_clean_python(code))
                for mod in _imports(tree):
                    if mod not in imports:
                        imports.append(mod)
            except SyntaxError as exc:
                errors.append(f"python block at line {line} does not parse: {exc.msg} (snippet line {exc.lineno})")
        elif lang in _JSON:
            if "..." in code or re.search(r"^\s*//", code, re.M):
                continue
            checked += 1
            try:
                json.loads(code)
            except ValueError as exc:
                errors.append(f"json block at line {line} is not valid JSON: {exc}")
        if lang in _PY or lang in ("", "bash", "sh", "shell", "console"):
            for rx, msg, severity in API_TRAPS:
                hit = rx.search(code)
                if not hit:
                    continue
                text = msg.format(*(hit.groups() or ("",)))
                (errors if severity == "removed" else deprecated).append(f"block at line {line}: {text}")
    return {"blocks": len(blocks), "checked": checked, "errors": errors, "deprecated": deprecated,
            "imports": imports}
