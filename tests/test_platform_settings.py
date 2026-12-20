"""Engine settings edited in the console (lib/platform_settings.py): stored in the database, secrets encrypted and
never returned, applied to the running process, and removable (the environment's own value comes back)."""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from sdk import keys
from sdk.server import router

MASTER = "master-secret-key"


@pytest.fixture
def world(tmp_path, monkeypatch):
    from cryptography.fernet import Fernet
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'ps.db'}")
    monkeypatch.setenv("SDK_MASTER_KEY", MASTER)
    monkeypatch.setenv("SECRETS_KEY", Fernet.generate_key().decode())
    monkeypatch.delenv("SDK_ALLOW_UNAUTHENTICATED", raising=False)
    for name in ("TAVILY_API_KEY", "SITE_DEFAULT_ARTICLES_PER_MONTH", "TENANCY_MODE", "GFR_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    import lib.db as db
    from lib import platform_settings as ps
    if db._engine is not None:
        db._engine.dispose()
    db._engine = None
    db._SessionLocal = None
    ps._original.clear()
    ps._applied.clear()
    ps._loaded_at = 0.0
    from sdk import service
    service.init()
    app = FastAPI()
    app.include_router(router)
    yield {"client": TestClient(app, raise_server_exceptions=False), "ps": ps, "service": service}
    import os
    for name in list(ps._applied):
        # pop directly: monkeypatch.delenv here would record the applied value and restore it after the test
        os.environ.pop(name, None)
    if db._engine is not None:
        db._engine.dispose()
    db._engine = None
    db._SessionLocal = None


def H():
    return {"X-Site-Key": MASTER}


def test_a_saved_key_is_applied_encrypted_and_never_returned(world):
    import os
    c = world["client"]
    out = c.put("/sdk/v1/platform/settings", headers=H(), json={"values": {"TAVILY_API_KEY": "tvly-secret-123"}})
    assert out.status_code == 200
    body = out.json()
    assert body["fields"]["TAVILY_API_KEY"] == {"kind": "secret", "source": "console", "set": True}
    assert "tvly-secret-123" not in out.text and body["encrypted"] is True
    assert os.environ["TAVILY_API_KEY"] == "tvly-secret-123", "the running engine uses it"
    from lib.db import PlatformSetting, get_session
    s = get_session()
    try:
        stored = s.query(PlatformSetting).filter_by(key="TAVILY_API_KEY").one().value
    finally:
        s.close()
    assert stored.startswith("enc:v1:") and "tvly" not in stored
    assert "tvly-secret-123" not in c.get("/sdk/v1/platform/settings", headers=H()).text


def test_a_blank_secret_keeps_the_stored_one_and_clear_restores_the_environment(world, monkeypatch):
    import os
    c = world["client"]
    monkeypatch.setenv("TAVILY_API_KEY", "from-the-host")
    c.put("/sdk/v1/platform/settings", headers=H(), json={"values": {"TAVILY_API_KEY": "from-console"}})
    assert os.environ["TAVILY_API_KEY"] == "from-console"
    c.put("/sdk/v1/platform/settings", headers=H(), json={"values": {"TAVILY_API_KEY": ""}})
    assert os.environ["TAVILY_API_KEY"] == "from-console", "blank = keep"
    out = c.put("/sdk/v1/platform/settings", headers=H(), json={"clear": ["TAVILY_API_KEY"]}).json()
    assert os.environ["TAVILY_API_KEY"] == "from-the-host"
    assert out["fields"]["TAVILY_API_KEY"]["source"] == "environment"


def test_default_limits_and_engine_type_are_applied_and_validated(world):
    import os
    c = world["client"]
    ok = c.put("/sdk/v1/platform/settings", headers=H(), json={"values": {
        "SITE_DEFAULT_ARTICLES_PER_MONTH": "30", "TENANCY_MODE": "shared", "ENGINE_TYPE": "saas"}})
    assert ok.status_code == 200 and ok.json()["fields"]["ENGINE_TYPE"]["value"] == "saas"
    from lib import limits
    assert limits.articles_per_month({}) == 30
    assert os.environ["TENANCY_MODE"] == "shared"
    assert "ENGINE_TYPE" not in os.environ, "a label is stored, not exported"
    for bad in ({"SITE_DEFAULT_ARTICLES_PER_MONTH": "lots"}, {"TENANCY_MODE": "wild"}, {"GFR_BASE_URL": "ftp://x"},
                {"TAVILY_API_KEY": "a\nSDK_MASTER_KEY=owned"}, {"NOT_A_SETTING": "x"}):
        r = c.put("/sdk/v1/platform/settings", headers=H(), json={"values": bad})
        assert r.status_code == 400, bad
    assert os.environ["TENANCY_MODE"] == "shared", "a refused save changes nothing"


def test_only_the_platform_key_can_read_or_change_them(world):
    c = world["client"]
    world["service"].upsert_site("s", "S", "custom", "https://s.test", {})
    key = keys.create_site_key("s", label="t", scopes=["read", "write", "admin"])["key"]
    assert c.get("/sdk/v1/platform/settings", headers={"X-Site-Key": key}).status_code == 403
    assert c.put("/sdk/v1/platform/settings", headers={"X-Site-Key": key}, json={"values": {}}).status_code == 403
    assert c.get("/sdk/v1/platform/settings").status_code in (401, 403, 503)


def test_a_change_made_by_another_worker_is_picked_up(world):
    """Two workers share the table: a row written behind this process's back applies on its next refresh."""
    import os
    ps = world["ps"]
    ps.apply(force=True)
    from lib import secretbox
    from lib.db import PlatformSetting, get_session
    s = get_session()
    try:
        s.add(PlatformSetting(key="GFR_BASE_URL", value="http://router:8787/v1"))
        s.commit()
    finally:
        s.close()
    assert "GFR_BASE_URL" not in os.environ
    ps._loaded_at = 0.0
    ps.apply()
    assert os.environ["GFR_BASE_URL"] == "http://router:8787/v1"
    assert secretbox.enabled()
