"""Who gets into the assistant server: its own keys and the apps that signed in with one, and nobody else. Goes through the
real HTTP app, the way Claude or ChatGPT does."""
import base64
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import pytest

URL = "https://assistant.test"
BACK = "https://claude.ai/api/mcp/auth_callback"
VERIFIER = "v" * 64
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")


@pytest.fixture
def db(fresh_db, monkeypatch):
    d = fresh_db
    monkeypatch.setenv("SDK_MASTER_KEY", "master-key-for-this-test")
    s = d.get_session()
    s.add_all([d.Site(slug="mine", name="Mine", base_url="https://mine.test"), d.Site(slug="other", name="Other", base_url="https://other.test")])
    s.commit()
    s.close()
    return d


@pytest.fixture
def web(db):
    from starlette.testclient import TestClient

    from mcp_server.editor import http_app
    with TestClient(http_app(URL), base_url=URL, follow_redirects=False) as c:
        yield c


def key(site="", label="Laptop"):
    from sdk import assistant_keys
    return assistant_keys.create_key(label, site)


def call(web, token="", tool="contentfte_list_sites", args=None, headers=None):
    head = {"Accept": "application/json, text/event-stream", **({"Authorization": f"Bearer {token}"} if token else {}), **(headers or {})}
    return web.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args or {}}}, headers=head)


def answer(response):
    assert response.status_code == 200, response.text
    return json.loads(response.json()["result"]["content"][0]["text"])


def register(web, back=BACK, **more):
    return web.post("/register", json={"client_name": "Claude", "redirect_uris": [back], "grant_types": ["authorization_code", "refresh_token"],
                                       "response_types": ["code"], "token_endpoint_auth_method": "none", **more})


def ask(web, client_id, back=BACK, **more):
    return web.get("/authorize", params={"response_type": "code", "client_id": client_id, "redirect_uri": back, "state": "s-1",
                                         "code_challenge": CHALLENGE, "code_challenge_method": "S256", "resource": f"{URL}/mcp", **more})


def request_of(response):
    assert response.status_code == 302, response.text
    assert response.headers["location"].startswith(f"{URL}/connect?request=")
    return parse_qs(urlsplit(response.headers["location"]).query)["request"][0]


def trade(web, client_id, code, back=BACK, verifier=VERIFIER):
    return web.post("/token", data={"grant_type": "authorization_code", "client_id": client_id, "code": code, "redirect_uri": back,
                                    "code_verifier": verifier})


def renew(web, client_id, refresh):
    return web.post("/token", data={"grant_type": "refresh_token", "client_id": client_id, "refresh_token": refresh})


def sign_in(web, secret, back=BACK):
    cid = register(web, back).json()["client_id"]
    done = web.post("/connect", data={"request": request_of(ask(web, cid, back)), "key": secret})
    assert done.status_code == 303, done.text
    got = parse_qs(urlsplit(done.headers["location"]).query)
    assert got["state"] == ["s-1"]
    return cid, got["code"][0]


def age(db, kind, **shift):
    s = db.get_session()
    try:
        for row in s.query(db.AssistantToken).filter_by(kind=kind):
            for field, delta in shift.items():
                if getattr(row, field) is not None:
                    setattr(row, field, getattr(row, field) - delta)
        s.commit()
    finally:
        s.close()


# ---- keys
def test_only_a_live_assistant_key_opens_the_door(db, web):
    from sdk import assistant_keys, keys
    made = key("mine")
    assert made["key"].startswith("cfta_") and made["site"] == "mine"
    assert [x["site"] for x in answer(call(web, made["key"]))["sites"]] == ["mine"]
    # the ways apps send a key
    assert answer(call(web, headers={"X-Api-Key": made["key"]}))["sites"]
    assert answer(call(web, headers={"Authorization": made["key"]}))["sites"]
    site_key = keys.create_site_key("mine", label="site", scopes=["admin"])["key"]
    for bad in ("", "nonsense", "cfta_" + "x" * 43, "master-key-for-this-test", site_key):
        refused = call(web, bad)
        assert refused.status_code == 401, bad
        assert f'resource_metadata="{URL}/.well-known/oauth-protected-resource/mcp"' in refused.headers["www-authenticate"]
    assistant_keys.revoke_key(made["id"])
    assert call(web, made["key"]).status_code == 401
    s = db.get_session()
    row = s.query(db.AssistantKey).one()
    assert made["key"] not in (row.key_hash, row.prefix) and len(row.prefix) == 12
    s.close()


def test_the_owner_makes_lists_and_revokes_keys(db, monkeypatch):
    monkeypatch.delenv("SDK_ALLOW_UNAUTHENTICATED", raising=False)
    monkeypatch.delenv("ASSISTANT_PUBLIC_URL", raising=False)
    from fastapi.testclient import TestClient

    import main
    from sdk import keys
    c, at = TestClient(main.app), "/sdk/v1/assistant-keys"
    c.headers["X-Site-Key"] = "master-key-for-this-test"
    made = c.post(at, json={"label": "Claude on my laptop", "site_slug": "mine"}).json()
    assert made["key"].startswith("cfta_") and c.post(at).json()["all_sites"]
    assert c.post(at, json={"site_slug": "nowhere"}).status_code == 404
    seen = c.get(at)
    assert seen.json()["active"] == 2 and seen.json()["address"] == "" and made["key"] not in seen.text
    monkeypatch.setenv("ASSISTANT_PUBLIC_URL", f"{URL}/")
    assert c.get(at).json()["address"] == f"{URL}/mcp"
    # A key of one site, even with every right, makes no doors.
    site_key = keys.create_site_key("mine", label="site", scopes=["read", "write", "approve", "publish", "admin"])["key"]
    for call_ in (c.get, c.post):
        assert call_(at, headers={"X-Site-Key": site_key}).status_code == 403
    assert c.delete(f"{at}/{made['id']}").json()["revoked"] and c.get(at).json()["active"] == 1
    assert c.delete(f"{at}/999").status_code == 404


def test_the_online_container_gets_the_database_and_no_other_secret():
    from pathlib import Path
    text = (Path(__file__).resolve().parents[1] / "deploy" / "compose.production.yml").read_text(encoding="utf-8")
    block = text.split("\n  assistant:\n", 1)[1].split("\n  # Optional, one per site", 1)[0]
    settings = re.findall(r"^      ([A-Z_]+):", block, re.M)
    assert settings == ["DATABASE_URL", "ASSISTANT_PUBLIC_URL", "ENGINE_WAKE_URL", "ASSISTANT_DAILY_WRITES", "FORWARDED_ALLOW_IPS"]
    assert 'profiles: ["mcp"]' in block and "ports:" not in block and "volumes:" not in block


def test_an_assistant_key_is_refused_by_the_api_and_the_internal_server(db, monkeypatch):
    monkeypatch.delenv("SDK_ALLOW_UNAUTHENTICATED", raising=False)
    from fastapi.testclient import TestClient

    import main
    secret = key()["key"]
    c = TestClient(main.app)
    for head in ({"X-Site-Key": secret}, {"Authorization": f"Bearer {secret}"}):
        assert c.get("/sdk/v1/sites", headers=head).status_code in (401, 403)
        assert c.post("/mcp/", json={}, headers=head).status_code in (401, 403)


def test_two_keys_see_only_their_own_site(db, web):
    a, b, everything = key("mine", "A")["key"], key("other", "B")["key"], key("", "All")["key"]
    for _ in range(2):
        assert [x["site"] for x in answer(call(web, a))["sites"]] == ["mine"]
        assert [x["site"] for x in answer(call(web, b))["sites"]] == ["other"]
    assert len(answer(call(web, everything))["sites"]) == 2
    refused = call(web, a, "contentfte_list_content", {"site": "other"})
    assert answer(refused)["code"] == "not_found" and refused.json()["result"]["isError"] is True


def test_a_deleted_site_takes_its_keys_along(db, web):
    from sdk import service
    made = key("mine")
    service.delete_site("mine")
    assert call(web, made["key"]).status_code == 401


# ---- signing in
def test_an_app_signs_in_uses_renews_and_signs_out(db, web):
    from sdk import assistant_keys
    meta = web.get("/.well-known/oauth-authorization-server").json()
    assert meta["authorization_endpoint"] == f"{URL}/authorize" and "S256" in meta["code_challenge_methods_supported"]
    for path in ("/.well-known/oauth-protected-resource/mcp", "/.well-known/oauth-protected-resource"):
        assert web.get(path).json()["resource"] == f"{URL}/mcp"
    cid, code = sign_in(web, key("mine")["key"])
    got = trade(web, cid, code).json()
    assert got["token_type"] == "Bearer" and got["expires_in"] == 3600
    assert [x["site"] for x in answer(call(web, got["access_token"]))["sites"]] == ["mine"]
    assert assistant_keys.list_keys()["keys"][0]["apps"] == ["Claude"]
    fresh = renew(web, cid, got["refresh_token"]).json()
    assert answer(call(web, fresh["access_token"]))["sites"]
    s = db.get_session()
    hashes = [r.token_hash for r in s.query(db.AssistantToken)]
    s.close()
    assert not {got["access_token"], got["refresh_token"], fresh["refresh_token"], code} & set(hashes)      # only hashes are kept
    assert web.post("/revoke", data={"client_id": cid, "client_secret": "", "token": fresh["access_token"]}).status_code == 200
    assert call(web, fresh["access_token"]).status_code == 401 and renew(web, cid, fresh["refresh_token"]).status_code == 400


def test_a_wrong_key_leaves_the_page_open_and_revoking_ends_every_app(db, web):
    from sdk import assistant_keys
    made = key()
    cid = register(web).json()["client_id"]
    token = request_of(ask(web, cid))
    for wrong, words in (("cfta_" + "x" * 43, "This key doesn&#x27;t work"), ("master-key-for-this-test", "That isn&#x27;t an assistant key")):
        page = web.post("/connect", data={"request": token, "key": wrong})
        assert page.status_code == 401 and words in page.text and wrong not in page.text
    code = parse_qs(urlsplit(web.post("/connect", data={"request": token, "key": made["key"]}).headers["location"]).query)["code"][0]
    assert web.post("/connect", data={"request": token, "key": made["key"]}).status_code == 410                 # one request, one answer
    got = trade(web, cid, code).json()
    assistant_keys.revoke_key(made["id"])
    assert call(web, got["access_token"]).status_code == 401 and renew(web, cid, got["refresh_token"]).status_code == 400


def test_codes_and_tokens_expire(db, web):
    cid, code = sign_in(web, key()["key"])
    age(db, "code", expires_at=timedelta(minutes=6))
    assert trade(web, cid, code).json()["error"] == "invalid_grant"
    cid, code = sign_in(web, key()["key"])
    got = trade(web, cid, code).json()
    age(db, "access", expires_at=timedelta(hours=2))
    assert call(web, got["access_token"]).status_code == 401
    assert renew(web, cid, got["refresh_token"]).status_code == 200
    token = request_of(ask(web, cid))
    age(db, "request", expires_at=timedelta(minutes=20))
    assert web.get("/connect", params={"request": token}).status_code == 410


def test_a_copied_code_or_refresh_token_ends_the_sign_in(db, web):
    cid, code = sign_in(web, key()["key"])
    got = trade(web, cid, code).json()
    assert trade(web, cid, code).status_code == 400
    assert call(web, got["access_token"]).status_code == 401                                                    # the code was seen twice

    cid, code = sign_in(web, key()["key"])
    first = trade(web, cid, code).json()
    second = renew(web, cid, first["refresh_token"]).json()
    assert renew(web, cid, first["refresh_token"]).status_code == 200                                           # a repeat within a minute is a lost answer
    age(db, "refresh", used_at=timedelta(minutes=5))
    assert renew(web, cid, first["refresh_token"]).status_code == 400
    assert call(web, second["access_token"]).status_code == 401


def test_a_code_belongs_to_one_app_one_address_and_one_secret(db, web):
    cid, code = sign_in(web, key()["key"])
    thief = register(web).json()["client_id"]
    assert trade(web, thief, code).status_code == 400
    assert trade(web, cid, code, verifier="w" * 64).status_code == 400
    assert trade(web, cid, code, back="https://claude.ai/other").status_code == 400
    assert trade(web, cid, code).status_code == 200


@pytest.mark.parametrize("back,ok", [
    ("https://chatgpt.com/connector/oauth/abc", True), ("http://127.0.0.1:3000/cb", True), ("http://localhost/cb", True), ("cursor://anysphere/cb", True),
    ("http://evil.test/cb", False), ("javascript:alert(1)", False), ("data:text/html,x", False), ("file:///c:/x", False),
    ("https://user:pw@evil.test/cb", False)])
def test_where_an_app_may_be_sent_back_to(web, back, ok):
    assert register(web, back).status_code == (201 if ok else 400)


def test_an_address_that_was_not_registered_is_refused_except_another_port_on_this_computer(web):
    cid = register(web).json()["client_id"]
    refused = ask(web, cid, "https://claude.ai.evil.test/cb")
    assert refused.status_code == 400 and "location" not in refused.headers
    local = register(web, "http://127.0.0.1:3000/cb").json()["client_id"]
    assert request_of(ask(web, local, "http://127.0.0.1:51234/cb"))
    assert ask(web, local, "http://127.0.0.1:51234/elsewhere").status_code == 400
    elsewhere = ask(web, cid, resource="https://another.test/mcp")
    assert "error=invalid_request" in elsewhere.headers["location"]


def test_the_sign_in_page_is_honest_and_locked_down(db, web):
    cid = register(web, client_name="<script>alert(1)</script>").json()["client_id"]
    page = web.get("/connect", params={"request": request_of(ask(web, cid, scope="everything admin"))})
    assert page.status_code == 200 and "<script" not in page.text and "&lt;script&gt;" in page.text
    assert "<strong>claude.ai</strong>" in page.text and "can't approve or publish" in page.text
    rules = page.headers["content-security-policy"]
    assert "default-src 'none'" in rules and "frame-ancestors 'none'" in rules and "form-action 'self' https://claude.ai;" in rules
    style = re.search(r"<style>(.*?)</style>", page.text, re.S).group(1)
    assert base64.b64encode(hashlib.sha256(style.encode()).digest()).decode() in rules
    assert page.headers["cache-control"] == "no-store" and page.headers["x-frame-options"] == "DENY"
    token = re.search(r'name="request" value="([^"]+)"', page.text).group(1)
    no = web.post("/connect", data={"request": token, "key": "", "cancel": "1"})
    assert no.status_code == 303 and no.headers["location"].startswith(BACK) and "error=access_denied" in no.headers["location"]
    assert web.get("/connect", params={"request": "made-up"}).status_code == 410


# ---- limits
def test_limits_per_address_and_small_bodies(db, web):
    assert register(web, client_name="x" * 70_000).status_code == 413
    codes = [register(web).status_code for _ in range(12)]
    assert codes[0] == 201 and codes[-1] == 429
    assert web.get("/health").json() == {"ok": True}


def test_calls_per_key_are_limited(db, web, monkeypatch):
    from mcp_server import editor
    monkeypatch.setattr(editor, "CALLS_PER_MINUTE", 3)
    a, b = key("mine")["key"], key("other")["key"]
    out = [answer(call(web, a)) for _ in range(4)]
    assert out[2]["sites"] and out[3]["code"] == "rate_limited"
    assert answer(call(web, b))["sites"]


def test_unknown_apps_do_not_pile_up(db, web, monkeypatch):
    from sdk import assistant_keys
    monkeypatch.setattr(assistant_keys, "MAX_CLIENTS", 2)
    assert [register(web).status_code for _ in range(3)] == [201, 201, 400]
    s = db.get_session()
    for row in s.query(db.AssistantClient):
        row.created_at = datetime.now(timezone.utc) - timedelta(days=3)
    s.commit()
    s.close()
    assert register(web).status_code == 201


def test_a_foreign_host_or_website_is_refused(db, web):
    secret = key()["key"]
    assert call(web, secret, headers={"Host": "evil.test"}).status_code == 421
    assert call(web, secret, headers={"Origin": "https://evil.test"}).status_code == 403
    assert call(web, secret, headers={"Origin": "https://claude.ai"}).status_code == 200


@pytest.mark.parametrize("address", ["http://assistant.test", "https://assistant.test/app", "assistant.test", "ftp://assistant.test"])
def test_the_public_address_has_to_be_a_safe_one(address):
    from mcp_server.editor import build
    with pytest.raises(ValueError):
        build(address)


def test_it_does_not_start_online_without_its_two_settings(monkeypatch, capsys):
    from mcp_server import editor
    for name in ("DATABASE_URL", "ASSISTANT_PUBLIC_URL"):
        monkeypatch.delenv(name, raising=False)
    assert editor.main(["--http"]) == 2
    assert "DATABASE_URL and ASSISTANT_PUBLIC_URL" in capsys.readouterr().err
