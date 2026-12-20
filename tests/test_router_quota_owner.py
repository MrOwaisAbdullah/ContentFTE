"""PIPE-13: the router is the sole quota owner for the models it serves."""
import asyncio

from blog_agent import custom_runner as cr


def test_router_owns_only_gemini_when_configured(monkeypatch):
    monkeypatch.delenv("GFR_BASE_URL", raising=False)
    assert not cr.router_owns_quota("gemini")
    monkeypatch.setenv("GFR_BASE_URL", "http://127.0.0.1:8787/v1")
    assert cr.router_owns_quota("gemini")
    assert not cr.router_owns_quota("openrouter")
    monkeypatch.setenv("GFR_RUNNER_QUOTA", "1")
    assert not cr.router_owns_quota("gemini")


def test_safety_margin_is_proportional(monkeypatch):
    monkeypatch.delenv("QUOTA_SAFETY_MARGIN", raising=False)
    assert cr.rpd_safety_margin(20) == 2
    assert cr.rpd_safety_margin(1000) == 5
    assert cr.rpd_safety_margin(5) == 1
    monkeypatch.setenv("QUOTA_SAFETY_MARGIN", "0")
    assert cr.rpd_safety_margin(20) == 0


def test_router_served_model_skips_runner_books(monkeypatch):
    monkeypatch.setenv("GFR_BASE_URL", "http://127.0.0.1:8787/v1")
    monkeypatch.delenv("GFR_RUNNER_QUOTA", raising=False)
    monkeypatch.setattr(cr.FallbackAgentRunner, "_seed_usage_from_sheet", lambda self: None)
    runner = cr.FallbackAgentRunner()
    gem = next(m["name"] for m in runner.LLM_MODELS if m["provider"] == "gemini")
    runner.model_usage[gem] = 10 ** 6          # far past any RPD the runner knows
    assert asyncio.run(runner.is_model_available(gem)) is True
    monkeypatch.delenv("GFR_BASE_URL")
    assert asyncio.run(runner.is_model_available(gem)) is False
