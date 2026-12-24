"""Keys are tried at the provider before they are saved (lib/key_check.py), and the Google login for Search Console."""
import json

import pytest
import requests

from lib import key_check, platform_settings, search_console

LOGIN = {"type": "service_account", "client_email": "reader@proj.iam.gserviceaccount.com", "private_key": "-----BEGIN\nx\n",
         "token_uri": "https://oauth2.googleapis.com/token"}


@pytest.fixture()
def provider(monkeypatch):
    """The provider's HTTP answer; records what was asked."""
    class P:
        status, error, asked = 200, None, []

    P.asked = []

    def get(url, headers=None, **kw):
        P.asked.append((url, headers or {}))
        if P.error:
            raise P.error
        return type("R", (), {"status_code": P.status})()
    monkeypatch.setattr(requests, "get", get)
    for name in ("CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    return P


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'keys.db'}")
    monkeypatch.setenv("SDK_MASTER_KEY", "master")
    for name in key_check.CHECKS:
        monkeypatch.setenv(name, "")                       # restored afterwards, whatever a save applies
    import lib.db as mod
    if mod._engine is not None:
        mod._engine.dispose()
    mod._engine = mod._SessionLocal = None
    mod.init_db()
    platform_settings._original.clear()
    platform_settings._applied.clear()
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sdk.server import router
    app = FastAPI()
    app.include_router(router)
    yield TestClient(app, headers={"X-Site-Key": "master"})
    platform_settings.save(clear=list(platform_settings.MANAGED))
    mod._engine.dispose()
    mod._engine = mod._SessionLocal = None


@pytest.mark.parametrize("name,status,refused", [
    ("TAVILY_API_KEY", 401, True), ("TAVILY_API_KEY", 200, False), ("TAVILY_API_KEY", 429, False),
    ("OPENROUTER_API_KEY", 401, True), ("GEMINI_API_KEY", 400, True), ("PEXELS_API_KEY", 401, True),
])
def test_only_a_clear_no_is_a_refusal(provider, name, status, refused):
    provider.status = status
    no, unknown = key_check.check({name: "some-key"})
    assert (name in no) is refused and unknown == {}
    assert "some-key" not in str(no) and "some-key" not in provider.asked[0][0]        # the key travels in a header


def test_a_provider_that_cannot_answer_does_not_block_saving(provider):
    provider.status = 503
    assert key_check.check({"TAVILY_API_KEY": "k"})[1].keys() == {"TAVILY_API_KEY"}
    provider.error = requests.ConnectionError("down")
    no, unknown = key_check.check({"TAVILY_API_KEY": "k", "OPENROUTER_API_KEY": " ", "ENGINE_TYPE": "saas"})
    assert no == {} and list(unknown) == ["TAVILY_API_KEY"]


def test_cloudflare_is_tested_as_a_pair(provider, monkeypatch):
    provider.status = 401
    assert key_check.check({"CLOUDFLARE_API_TOKEN": "t"}) == ({}, {}) and provider.asked == []     # no account yet
    assert "CLOUDFLARE_API_TOKEN" in key_check.check({"CLOUDFLARE_API_TOKEN": "t", "CLOUDFLARE_ACCOUNT_ID": "abc1"})[0]
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "saved")
    key_check.check({"CLOUDFLARE_ACCOUNT_ID": "abc2"})                                     # a new account, the saved token
    url, headers = provider.asked[-1]
    assert "/accounts/abc2/" in url and headers["Authorization"] == "Bearer saved"
    asked = len(provider.asked)
    assert key_check.check({"CLOUDFLARE_API_TOKEN": "t", "CLOUDFLARE_ACCOUNT_ID": "../x"})[0] and len(provider.asked) == asked


def test_a_discord_check_only_asks_discord(provider):
    for bad in ("http://discord.com/api/webhooks/1/a", "https://evil.test/api/webhooks/1/a", "https://discord.com/x"):
        assert key_check.check({"DISCORD_WEBHOOK_URL": bad})[0]
    assert provider.asked == []
    provider.status = 404
    assert "deleted" in key_check.check({"DISCORD_WEBHOOK_URL": "https://discord.com/api/webhooks/1/a"})[0]["DISCORD_WEBHOOK_URL"]


@pytest.mark.parametrize("raw,says", [
    ("not json", "paste all of it"), (json.dumps({"web": {}}), "service account"),
    (json.dumps({**LOGIN, "private_key": ""}), "incomplete"),
    (json.dumps({**LOGIN, "token_uri": "https://evil.test/token"}), "unknown sign-in"),
])
def test_a_wrong_google_file_is_explained(raw, says):
    assert says in key_check.check({"SEARCH_CONSOLE_CREDENTIALS": raw})[0]["SEARCH_CONSOLE_CREDENTIALS"]
    assert says in platform_settings.save({"SEARCH_CONSOLE_CREDENTIALS": raw})["error"]


def test_a_refused_key_is_not_saved_and_an_untested_one_is_noted(client, provider):
    url = "/sdk/v1/platform/settings"
    provider.status = 401
    r = client.put(url, json={"values": {"TAVILY_API_KEY": "made-up"}, "verify": True})
    assert r.status_code == 400 and "Tavily refused" in r.text and "made-up" not in r.text
    assert client.get(url).json()["fields"]["TAVILY_API_KEY"]["set"] is False
    provider.status = 503
    r = client.put(url, json={"values": {"TAVILY_API_KEY": "real"}, "verify": True})
    assert r.status_code == 200 and len(r.json()["notes"]) == 1 and r.json()["fields"]["TAVILY_API_KEY"]["set"] is True
    asked = len(provider.asked)
    assert "notes" not in client.put(url, json={"values": {"TAVILY_API_KEY": "x"}}).json() and len(provider.asked) == asked


def test_a_named_engines_keys_are_tested_too(client, provider):
    client.post("/sdk/v1/engines", json={"name": "Team", "kind": "saas"})
    provider.status = 401
    body = {"settings": {"services": {"tavily_api_key": "k"}, "ai": {"gemini_api_key": "g"}}, "verify": True}
    r = client.put("/sdk/v1/engines/team", json=body)
    assert r.status_code == 400 and "Tavily refused" in r.text and "Gemini refused" in r.text
    provider.status = 200
    assert client.put("/sdk/v1/engines/team", json=body).status_code == 200


def test_the_google_login_is_kept_on_one_line_and_never_returned(client, monkeypatch):
    monkeypatch.setenv("GOOGLE_CREDENTIALS", json.dumps({**LOGIN, "client_email": "sheets@x"}))
    out = platform_settings.save({"SEARCH_CONSOLE_CREDENTIALS": json.dumps(LOGIN, indent=2)})
    assert out["fields"]["SEARCH_CONSOLE_CREDENTIALS"] == {"kind": "secret", "source": "console", "set": True}
    raw = search_console.credentials_json()
    assert "\n" not in raw and json.loads(raw) == LOGIN                      # wins over the shared Google login
    platform_settings.save(clear=["SEARCH_CONSOLE_CREDENTIALS"])
    assert json.loads(search_console.credentials_json())["client_email"] == "sheets@x"


def test_production_passes_every_console_key_to_the_engine():
    import pathlib
    text = (pathlib.Path(__file__).parents[1] / "deploy/compose.production.yml").read_text("utf-8")
    engine = text.split("\n  engine:\n", 1)[1].split("\n  console:\n", 1)[0]
    for name in [*key_check.CHECKS, "CLOUDFLARE_ACCOUNT_ID"]:
        assert f"      {name}: ${{{name}:-}}\n" in engine, name
