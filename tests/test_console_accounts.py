"""Console accounts (docs/auth-improvements-plan.md): hashing, policy, tokens, lockout, last-owner,
mailer, and the master-key-only `/sdk/v1/console/*` routes."""
import os
from datetime import datetime, timedelta, timezone

import pytest


@pytest.fixture(autouse=True)
def _isolated_db(monkeypatch):
    workdir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           ".test-tmp-console")
    os.makedirs(workdir, exist_ok=True)
    db_file = os.path.join(workdir, "accounts.db")
    for name in (db_file,):
        try:
            os.remove(name)
        except OSError:
            pass
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.delenv("SDK_MASTER_KEY", raising=False)
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.delenv("MAIL_FROM", raising=False)
    monkeypatch.delenv("CONSOLE_PUBLIC_URL", raising=False)
    import lib.db as db

    if db._engine is not None:
        db._engine.dispose()
    db._engine = None
    db._SessionLocal = None
    db.init_db()
    yield
    if db._engine is not None:
        db._engine.dispose()
    db._engine = None
    db._SessionLocal = None
    try:
        os.remove(db_file)
    except OSError:
        pass


def _session():
    from lib.db import get_session

    return get_session()


def _client(master: str | None = None):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from sdk.server import router

    app = FastAPI()
    app.include_router(router)
    if master:
        app.dependency_overrides = {}
    return TestClient(app)


def _create(name="owais", role="owner", password="correct horse battery", email="o@example.com"):
    from lib import accounts

    s = _session()
    try:
        return accounts.public_user(accounts.create_user(
            s, name=name, role=role, email=email, password=password, actor="test"))
    finally:
        s.close()


def test_password_hash_roundtrip_and_policy():
    from lib import accounts

    stored = accounts.hash_password("correct horse battery")
    assert stored.startswith("scrypt$")
    assert accounts.verify_password("correct horse battery", stored)
    assert not accounts.verify_password("wrong password here", stored)
    assert not accounts.verify_password("anything", "not-a-hash")
    assert accounts.password_problem("short") == "Use at least 12 characters."
    assert "common" in (accounts.password_problem("passwordpassword") or "")
    assert "name" in (accounts.password_problem("owais-owais-owais", "owais") or "")
    assert accounts.password_problem("a long unique passphrase", "owais") is None
    # same password, different salt
    assert accounts.hash_password("correct horse battery") != stored


def test_login_locks_a_name_after_ten_failures():
    from lib import accounts

    _create()
    s = _session()
    try:
        for _ in range(10):
            assert accounts.verify_login(s, "owais", "bad password!!")["ok"] is False
        locked = accounts.verify_login(s, "owais", "correct horse battery")
        assert locked == {"ok": False, "reason": "locked"}
    finally:
        s.close()


def test_disabled_user_cannot_sign_in():
    from lib import accounts

    user = _create(role="reviewer")
    s = _session()
    try:
        accounts.update_user(s, user["id"], disabled=True, actor="test")
        assert accounts.verify_login(s, "owais", "correct horse battery")["reason"] == "disabled"
    finally:
        s.close()


def test_token_is_single_use_and_expires():
    from lib import accounts

    user = _create(role="reviewer")
    s = _session()
    try:
        url = accounts.reset_link(s, accounts.get_user(s, "owais"), "https://console.test")
        token = url.split("token=")[1]
        accounts.reset_with_token(s, token, "a brand new passphrase")
        assert accounts.verify_password(
            "a brand new passphrase", accounts.get_user(s, "owais").password_hash)
        with pytest.raises(accounts.AccountError) as used:
            accounts.reset_with_token(s, token, "another brand new phrase")
        assert used.value.code == "used_token"

        link = accounts.reset_link(s, accounts.get_user(s, "owais"), "https://console.test")
        token2 = link.split("token=")[1]
        from lib.db import AuthToken
        from sqlalchemy import select

        row = s.execute(select(AuthToken).where(
            AuthToken.token_hash == accounts.token_hash(token2))).scalars().first()
        row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        s.commit()
        with pytest.raises(accounts.AccountError) as expired:
            accounts.reset_with_token(s, token2, "yet another passphrase")
        assert expired.value.code == "expired_token"
    finally:
        s.close()


def test_forgot_is_identical_for_known_and_unknown_names(monkeypatch):
    from lib import accounts, mailer

    _create()
    sent = []
    monkeypatch.setattr(mailer, "configured", lambda: True)
    monkeypatch.setattr(mailer, "send", lambda to, subject, html, text="", **kw: sent.append(to) or {"ok": True})
    s = _session()
    try:
        known = accounts.forgot(s, "owais", base_url="https://console.test")
        unknown = accounts.forgot(s, "nobody-here", base_url="https://console.test")
        assert known == unknown == {"ok": True}
        assert sent == ["o@example.com"]
    finally:
        s.close()


def test_last_active_owner_is_protected():
    from lib import accounts

    owner = _create()
    s = _session()
    try:
        for kwargs in ({"role": "reviewer"}, {"disabled": True}):
            with pytest.raises(accounts.AccountError) as err:
                accounts.update_user(s, owner["id"], **kwargs, actor="test")
            assert err.value.code == "last_owner"
        with pytest.raises(accounts.AccountError) as err:
            accounts.delete_user(s, owner["id"], actor="test")
        assert err.value.code == "last_owner"

        # a second owner makes the first one removable
        _create(name="sara", role="owner", email="s@example.com")
        accounts.update_user(s, owner["id"], role="reviewer", actor="test")
        assert accounts.get_user_by_id(s, owner["id"]).role == "reviewer"
    finally:
        s.close()


def test_change_password_and_sign_out_everywhere_bump_version():
    from lib import accounts

    user = _create(role="reviewer")
    s = _session()
    try:
        before = accounts.session_state(s, "owais")["session_version"]
        accounts.change_password(s, "owais", "correct horse battery", "a fresh long passphrase")
        after = accounts.session_state(s, "owais")["session_version"]
        assert after == before + 1
        accounts.bump_session_version(s, accounts.get_user(s, "owais"), actor="test")
        assert accounts.session_state(s, "owais")["session_version"] == after + 1
        with pytest.raises(accounts.AccountError):
            accounts.change_password(s, "owais", "wrong", "a fresh long passphrase")
    finally:
        s.close()


def test_mailer_uses_the_injected_transport_and_hides_the_key(monkeypatch):
    from lib import mailer

    monkeypatch.setenv("RESEND_API_KEY", "re_secret_key")
    monkeypatch.setenv("MAIL_FROM", "ContentFTE <no-reply@example.com>")
    seen = {}

    def fake(payload, key):
        seen.update(payload=payload, key=key)
        return {"ok": True, "status": 200}

    assert mailer.configured()
    subject, html, text = mailer.reset_email("https://console.test/login/reset?token=abc")
    result = mailer.send("o@example.com", subject, html, text, transport=fake)
    assert result["ok"] is True
    assert seen["payload"]["to"] == ["o@example.com"]
    assert "console.test/login/reset" in seen["payload"]["html"]
    assert seen["key"] == "re_secret_key"


def test_console_routes_require_the_master_key():
    from sdk import keys, service

    service.upsert_site("acme", name="Acme")
    minted = keys.create_site_key("acme", label="site")
    client = _client()
    res = client.post("/sdk/v1/console/login",
                      json={"name": "owais", "password": "x"},
                      headers={"X-Site-Key": minted["key"]})
    assert res.status_code == 403
    assert "platform key" in res.json()["detail"]


def test_console_route_flow_login_claim_reset_and_session(monkeypatch):
    from lib import mailer

    monkeypatch.setenv("SDK_MASTER_KEY", "master-test-key-123456789012345678")
    monkeypatch.delenv("SDK_ALLOW_UNAUTHENTICATED", raising=False)
    mailer_sent = []
    monkeypatch.setattr(mailer, "configured", lambda: True)
    monkeypatch.setattr(mailer, "send", lambda to, subject, html, text="", **kw: mailer_sent.append(to) or {"ok": True})
    client = _client()
    headers = {"X-Site-Key": "master-test-key-123456789012345678", "X-Operator": "owais"}

    claim = client.post("/sdk/v1/console/claim", headers=headers, json={
        "name": "owais", "email": "o@example.com", "password": "correct horse battery",
        "role": "owner"})
    assert claim.status_code == 200
    assert claim.json()["user"]["role"] == "owner"

    bad = client.post("/sdk/v1/console/login", headers=headers,
                      json={"name": "owais", "password": "wrong password!!"})
    assert bad.json() == {"ok": False, "reason": "invalid"}

    ok = client.post("/sdk/v1/console/login", headers=headers,
                     json={"name": "owais", "password": "correct horse battery",
                           "ip": "10.0.0.1", "user_agent": "pytest"})
    assert ok.json()["ok"] is True
    version = ok.json()["user"]["session_version"]

    session = client.get(f"/sdk/v1/console/session?name=owais&version={version}", headers=headers)
    assert session.json()["valid"] is True
    stale = client.get(f"/sdk/v1/console/session?name=owais&version={version + 5}", headers=headers)
    assert stale.json()["valid"] is False
    missing = client.get("/sdk/v1/console/session?name=ghost", headers=headers)
    assert missing.json() == {"exists": False, "valid": False}

    users = client.get("/sdk/v1/console/users", headers=headers).json()
    assert users["mail_configured"] is True
    uid = users["users"][0]["id"]

    link = client.post(f"/sdk/v1/console/users/{uid}/reset-link", headers=headers, json={})
    assert link.status_code == 200
    token = link.json()["url"].split("token=")[1]
    reset = client.post("/sdk/v1/console/reset", headers=headers,
                        json={"token": token, "password": "a fresh long passphrase"})
    assert reset.status_code == 200
    assert reset.json()["user"]["session_version"] == version + 1
    assert mailer_sent  # "your password changed" notice

    events = client.get("/sdk/v1/console/logins", headers=headers).json()["events"]
    assert any(e["ok"] and e["ip"] == "10.0.0.1" for e in events)

    from sqlalchemy import select
    from lib.db import AuditLog, get_session

    s = get_session()
    try:
        rows = s.execute(select(AuditLog).where(AuditLog.action.like("console.user.%"))).scalars().all()
        assert rows
        assert any("owais" in str(r.payload.get("actor", "")) for r in rows)
    finally:
        s.close()


def test_console_update_and_delete_rules():
    from lib import accounts

    owner = _create()
    reviewer = _create(name="sara", role="reviewer", email="s@example.com")
    s = _session()
    try:
        updated = accounts.update_user(s, reviewer["id"], role="owner", actor="owais")
        assert updated.role == "owner"
        accounts.delete_user(s, owner["id"], actor="owais")
        assert accounts.get_user(s, "owais") is None
        # deleting the last owner is refused
        with pytest.raises(accounts.AccountError) as err:
            accounts.delete_user(s, reviewer["id"], actor="owais")
        assert err.value.code == "last_owner"
    finally:
        s.close()
