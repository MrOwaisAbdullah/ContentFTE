#!/usr/bin/env python3
"""Probe every model the runner actually uses (PIPE-12).

    python scripts/check_models.py

Reads the fleet from FallbackAgentRunner.LLM_MODELS, so this can never drift
from the pipeline the way the old hand-maintained workflow list did. Prints
HTTP status + a short body per model; exits 0 either way (it is a diagnostic).
"""
from __future__ import annotations

import os
import sys

os.environ.setdefault("SHEETS_ENABLED", "0")

import requests

from blog_agent.custom_runner import FallbackAgentRunner


GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
PAYLOAD = {"messages": [{"role": "user", "content": "reply with just OK"}], "max_tokens": 8}


def probe(model: str, url: str, key: str) -> tuple[int, str]:
    try:
        resp = requests.post(
            url,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={**PAYLOAD, "model": model},
            timeout=30,
        )
        body = (resp.text or "")[:300].replace("\n", " ")
        return resp.status_code, body
    except Exception as exc:  # noqa: BLE001 - diagnostic, never abort the run
        return 0, f"{type(exc).__name__}: {exc}"


def main() -> int:
    runner = FallbackAgentRunner()
    gemini_key = os.getenv("GEMINI_API_KEY", "")
    openrouter_key = os.getenv("OPENROUTER_API_KEY", "")
    for entry in runner.LLM_MODELS:
        model = entry["model"]
        provider = entry.get("provider", "")
        if provider == "gemini":
            url, key = GEMINI_URL, gemini_key
        else:
            url, key = OPENROUTER_URL, openrouter_key
        if not key:
            print(f"=== {entry['name']} ({model}) ===")
            print("SKIPPED: no API key")
            continue
        code, body = probe(model, url, key)
        print(f"=== {entry['name']} ({model}) ===")
        print(f"HTTP {code}")
        print(body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
