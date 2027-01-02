"""Which keys go through the router service (deploy/router-host.mjs), and which key each call carries."""
from __future__ import annotations

import pytest

from lib import ai_provider, tenant

ROUTER = "http://router:8787/v1"


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("GEMINI_ROUTER_URL", ROUTER)
    monkeypatch.setenv("GEMINI_API_KEY", "shared-key")
    for name in ("GEMINI_USE_ROUTER", "GFR_BASE_URL", "GFR_TOKEN"):
        monkeypatch.delenv(name, raising=False)


def _connection(ai: dict):
    ctx = tenant.TenantContext(slug="s", base_url="https://s.test", search_console_site_url="", author_profile_api_url="",
                               spreadsheet="", keywords_spreadsheet="", site_id=1, settings={"ai": ai})
    with tenant.use(ctx):
        return ai_provider.gemini_base_url(), ai_provider.router_token(), ai_provider.gemini_api_key()


def test_the_router_is_off_until_it_is_chosen():
    assert _connection({}) == ("", "", "shared-key")
    assert _connection({"gemini_api_key": "own-key"}) == ("", "", "own-key")


def test_a_site_key_that_chose_the_router_is_sent_to_it():
    assert _connection({"gemini_api_key": "own-key", "use_router": True}) == (ROUTER, "own-key", "own-key")


def test_the_shared_choice_covers_the_shared_key_only(monkeypatch):
    monkeypatch.setenv("GEMINI_USE_ROUTER", "on")
    assert _connection({}) == (ROUTER, "shared-key", "shared-key")
    assert _connection({"gemini_api_key": "own-key"}) == ("", "", "own-key")      # the site chooses for its own key


def test_a_router_address_of_the_sites_own_never_receives_the_shared_key(monkeypatch):
    monkeypatch.setenv("GEMINI_USE_ROUTER", "on")
    url, token, _ = _connection({"gemini_base_url": "http://mine:9000/v1", "use_router": True})
    assert (url, token) == ("http://mine:9000/v1", "")


def test_without_a_router_service_the_tick_changes_nothing(monkeypatch):
    monkeypatch.delenv("GEMINI_ROUTER_URL")
    assert _connection({"gemini_api_key": "own-key", "use_router": True}) == ("", "", "own-key")
