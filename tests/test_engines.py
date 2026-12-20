"""Named engines created in the console (lib/engines.py): one kind each, their own keys and limits, sites assigned to
them, all inside one engine process."""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lib import ai_provider, limits, tenant
from sdk.server import router

MASTER = "master-secret-key"


@pytest.fixture
def world(tmp_path, monkeypatch):
    from cryptography.fernet import Fernet
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'eng.db'}")
    monkeypatch.setenv("SDK_MASTER_KEY", MASTER)
    monkeypatch.setenv("SECRETS_KEY", Fernet.generate_key().decode())
    monkeypatch.delenv("SDK_ALLOW_UNAUTHENTICATED", raising=False)
    for n in ("GEMINI_API_KEY", "GFR_BASE_URL", "TENANCY_MODE", "SITE_DEFAULT_ARTICLES_PER_MONTH", "SDK_KEY_RATE_LIMIT_PER_MIN"):
        monkeypatch.delenv(n, raising=False)
    import lib.db as db
    from lib import engines, platform_settings as ps
    if db._engine is not None:
        db._engine.dispose()
    db._engine = None
    db._SessionLocal = None
    engines.forget()
    ps._original.clear()
    ps._applied.clear()
    ps._loaded_at = 0.0
    limits.forget_all()
    from sdk import service
    service.init()
    app = FastAPI()
    app.include_router(router)
    yield TestClient(app, raise_server_exceptions=False)
    import os
    for n in list(ps._applied):
        os.environ.pop(n, None)
    if db._engine is not None:
        db._engine.dispose()
    db._engine = None
    db._SessionLocal = None
    engines.forget()


H = {"X-Site-Key": MASTER}


def _create(c, name="Client sites", kind="saas"):
    r = c.post("/sdk/v1/engines", headers=H, json={"name": name, "kind": kind})
    assert r.status_code == 200, r.text
    return r.json()


def _site(c, slug, **settings):
    r = c.post("/sdk/v1/sites", headers=H, json={"slug": slug, "name": slug, "settings": settings})
    assert r.status_code == 200, r.text


def _tenant_for(slug):
    return tenant.for_site(slug) if hasattr(tenant, "for_site") else tenant.from_slug(slug)


def test_creating_an_engine_gives_it_a_kind_and_that_kinds_starting_limits(world):
    out = _create(world)
    eng = out["engines"][0]
    assert eng["slug"] == "client-sites" and eng["kind"] == "saas"
    assert eng["settings"]["limits"] == {"articles_per_month": 30, "requests_per_minute": 120}
    own = _create(world, "My sites", "own-keys")["engines"][1]
    assert own["kind"] == "own-keys" and own["settings"]["limits"] == {}


def test_a_name_must_be_unique_and_the_kind_valid(world):
    _create(world)
    assert world.post("/sdk/v1/engines", headers=H, json={"name": "Client sites", "kind": "saas"}).status_code == 400
    assert world.post("/sdk/v1/engines", headers=H, json={"name": "x", "kind": "free"}).status_code == 400


def test_the_shared_key_is_stored_encrypted_and_never_returned(world):
    _create(world)
    r = world.put("/sdk/v1/engines/client-sites", headers=H,
                  json={"settings": {"ai": {"gemini_api_key": "AIza-shared-secret"}}})
    assert r.status_code == 200 and "AIza-shared-secret" not in r.text
    assert r.json()["engines"][0]["secrets_set"]["ai_gemini_api_key"] is True
    from lib.db import EngineProfile, get_session
    s = get_session()
    try:
        stored = s.query(EngineProfile).one().settings["ai"]["gemini_api_key"]
    finally:
        s.close()
    assert stored.startswith("enc:v1:")


def test_a_site_uses_its_engines_key_and_limits_and_the_engines_sites_share_one_bucket(world):
    _create(world)
    world.put("/sdk/v1/engines/client-sites", headers=H,
              json={"settings": {"ai": {"gemini_api_key": "AIza-shared"}, "limits": {"articles_per_month": 7}}})
    _site(world, "shop-a", engine={"slug": "client-sites"})
    _site(world, "shop-b", engine={"slug": "client-sites"})
    with tenant.use_site("shop-a"):
        assert ai_provider.gemini_api_key() == "AIza-shared"
        assert ai_provider.scope() == "engine:client-sites"
        assert limits.articles_per_month(tenant.current().settings) == 7
    with tenant.use_site("shop-b"):
        assert ai_provider.scope() == "engine:client-sites"


def test_a_sites_own_key_and_limit_win_over_its_engine(world):
    _create(world)
    world.put("/sdk/v1/engines/client-sites", headers=H,
              json={"settings": {"ai": {"gemini_api_key": "AIza-shared"}, "limits": {"articles_per_month": 7}}})
    _site(world, "vip", engine={"slug": "client-sites"}, ai={"gemini_api_key": "AIza-own"}, limits={"articles_per_month": 100})
    with tenant.use_site("vip"):
        assert ai_provider.gemini_api_key() == "AIza-own"
        assert ai_provider.scope() == "vip"
        assert limits.articles_per_month(tenant.current().settings) == 100


def test_an_own_keys_engine_adds_no_key_and_each_site_brings_its_own(world):
    _create(world, "My sites", "own-keys")
    _site(world, "mine", engine={"slug": "my-sites"}, ai={"gemini_api_key": "AIza-mine"})
    _site(world, "bare", engine={"slug": "my-sites"})
    with tenant.use_site("mine"):
        assert ai_provider.gemini_api_key() == "AIza-mine" and ai_provider.scope() == "mine"
    with tenant.use_site("bare"):
        assert not ai_provider.has_own() and ai_provider.scope() == ""


def test_a_site_cannot_be_put_on_an_engine_that_does_not_exist(world):
    r = world.post("/sdk/v1/sites", headers=H, json={"slug": "x", "name": "x", "settings": {"engine": {"slug": "nope"}}})
    assert "unknown engine" in r.text


def test_an_engine_with_sites_cannot_be_deleted_until_they_move(world):
    _create(world)
    _site(world, "shop-a", engine={"slug": "client-sites"})
    r = world.delete("/sdk/v1/engines/client-sites", headers=H)
    assert r.status_code == 400 and "shop-a" in r.json()["detail"]
    _site(world, "shop-a", engine={"slug": None})
    assert world.delete("/sdk/v1/engines/client-sites", headers=H).status_code == 200
    assert world.get("/sdk/v1/engines", headers=H).json()["engines"] == []


def test_only_the_platform_key_can_manage_engines(world):
    _create(world)
    assert world.get("/sdk/v1/engines").status_code in (401, 403)
    assert world.post("/sdk/v1/engines", json={"name": "z", "kind": "saas"}).status_code in (401, 403)


def test_each_engine_keeps_its_own_tavily_openrouter_and_discord(world, monkeypatch):
    """Shared services are per engine: an own-keys engine can hold them too, a site on it uses them, and a site on
    another engine (or none) falls back to the process default. Stored encrypted and never returned."""
    from lib import services
    monkeypatch.setenv("TAVILY_API_KEY", "process-tavily")
    monkeypatch.setenv("OPENROUTER_API_KEY", "process-or")
    _create(world, "Mine", "own-keys")
    _create(world, "Other", "own-keys")
    r = world.put("/sdk/v1/engines/mine", headers=H, json={"settings": {"services": {
        "tavily_api_key": "mine-tavily", "openrouter_api_key": "mine-or",
        "discord_webhook_url": "https://discord.test/mine"}}})
    assert r.status_code == 200, r.text
    assert "mine-tavily" not in r.text and "mine-or" not in r.text
    eng = next(e for e in r.json()["engines"] if e["slug"] == "mine")
    assert eng["secrets_set"]["services_tavily_api_key"] is True
    _site(world, "a", engine={"slug": "mine"})
    _site(world, "b", engine={"slug": "other"})
    with tenant.use_site("a"):
        assert services.get("TAVILY_API_KEY") == "mine-tavily"
        assert services.get("OPENROUTER_API_KEY") == "mine-or"
        assert services.get("DISCORD_WEBHOOK_URL") == "https://discord.test/mine"
    with tenant.use_site("b"):
        assert services.get("TAVILY_API_KEY") == "process-tavily"
        assert services.get("OPENROUTER_API_KEY") == "process-or"
