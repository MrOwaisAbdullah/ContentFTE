"""TEN-02 / ENG-05 / PIPE-06: site identity, prompts and stage runs follow a per-run TenantContext."""
import asyncio

import pytest


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'tenant.db'}")
    monkeypatch.setenv("SDK_ALLOW_UNAUTHENTICATED", "1")
    monkeypatch.delenv("SITE_BASE_URL", raising=False)
    monkeypatch.delenv("DEFAULT_SITE_SLUG", raising=False)
    import lib.db as d
    from lib import tenant
    if d._engine is not None:
        d._engine.dispose()
    d._engine = None
    d._SessionLocal = None
    tenant.clear_brand_cache()
    d.init_db()
    s = d.get_session()
    a = d.Site(slug="acme", name="Acme", base_url="https://acme.test",
               settings={"sheets": {"spreadsheet": "Acme Sheet"},
                         "indexing": {"search_console_property": "sc-domain:acme.test"}})
    b = d.Site(slug="beta", name="Beta", base_url="https://www.beta.test")
    s.add_all([a, b])
    s.commit()
    from lib.brand_dna import save_profile
    save_profile(s, a.id, {"pov": "first", "banned_phrases": ["synergy"]})
    s.close()
    yield d
    tenant.clear_brand_cache()
    if d._engine is not None:
        d._engine.dispose()
    d._engine = None
    d._SessionLocal = None


def test_identity_is_read_at_call_time_from_the_env_when_unscoped(monkeypatch):
    from lib import site_env, tenant
    monkeypatch.setenv("SITE_BASE_URL", "https://one.test/")
    assert site_env.site_host() == "one.test" and site_env.SITE_PREFIX == "https://one.test/blog/"
    monkeypatch.setenv("SITE_BASE_URL", "https://two.test")
    assert site_env.site_host() == "two.test"                      # no import-time snapshot
    assert tenant.is_scoped() is False


def test_use_site_switches_identity_spreadsheet_and_search_console(db):
    from lib import search_console, site_env, store, tenant
    from tools import sheet_tool
    with tenant.use_site("acme"):
        assert site_env.site_host() == "acme.test"
        assert site_env.site_prefix() == "https://acme.test/blog/"
        assert search_console.SITE_URL == "sc-domain:acme.test"
        assert sheet_tool.spreadsheet_name() == "Acme Sheet"
        assert store.default_site_slug() == "acme"
        with tenant.use_site("beta"):
            assert site_env.site_host() == "www.beta.test"
            assert sheet_tool.spreadsheet_name() == "ContentSpark"     # isolated mode: inherits the env default
        assert site_env.site_host() == "acme.test"
    assert site_env.site_host() == "owaisabdullah.dev"


def test_unknown_site_is_refused(db):
    from lib import tenant
    with pytest.raises(tenant.UnknownSite):
        with tenant.use_site("nope"):
            pass


def test_prompts_render_each_tenants_host_and_brand_dna(db):
    from lib import tenant
    p = tenant.TenantPrompt("Write for owaisabdullah.dev readers.", brand=True)
    with tenant.use_site("acme"):
        text = str(p)
        assert "acme.test readers" in text and text.startswith("[BRAND DNA") and "synergy" in text
    with tenant.use_site("beta"):
        text = str(p)
        assert "www.beta.test readers" in text and "[BRAND DNA" not in text    # beta has no stored profile
    assert tenant.TenantPrompt("x", brand=False)(None, None) == "x"


def test_contexts_do_not_leak_between_concurrent_tasks(db):
    from lib import site_env, tenant

    async def one(slug):
        with tenant.use_site(slug):
            await asyncio.sleep(0.01)
            return site_env.site_host()

    async def both():
        return await asyncio.gather(one("acme"), one("beta"))

    assert asyncio.run(both()) == ["acme.test", "www.beta.test"]


def test_a_stage_run_is_scoped_to_its_site_and_locked_per_site(db, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from lib import site_env
    from scripts import run_stage as run_stage_mod
    from sdk import stage_runner
    from sdk.server import router

    seen = []

    async def stub():
        seen.append(site_env.site_host())

    monkeypatch.setattr(run_stage_mod, "STAGE_HANDLERS", {"research": stub})
    app = FastAPI()
    app.include_router(router)
    c = TestClient(app)

    r = c.post("/sdk/v1/run/research", json={"site_slug": "acme"})
    assert r.status_code == 202 and r.json()["site_slug"] == "acme" and "warning" not in r.json()
    assert seen == ["acme.test"]
    assert c.post("/sdk/v1/run/research", json={"site_slug": "ghost"}).status_code == 404

    # acme's research running does not block beta's, but does block a second acme run
    key, _ = stage_runner.begin("research", "acme")
    try:
        assert c.post("/sdk/v1/run/research", json={"site_slug": "acme"}).status_code == 409
        assert c.post("/sdk/v1/run/research", json={"site_slug": "beta"}).status_code == 202
        assert stage_runner.running("acme") == ["research"] and stage_runner.running("beta") == []
    finally:
        stage_runner.end(key)
    assert seen == ["acme.test", "www.beta.test"]


def test_apply_brand_dna_marks_per_run_prompts_instead_of_pinning_a_profile(db):
    from agents import Agent

    from lib.brand_dna import apply_brand_dna_for_site
    from lib.tenant import TenantPrompt
    a = Agent(name="Draft", instructions=TenantPrompt("Write.", brand=False))
    assert apply_brand_dna_for_site([a], "acme") == ["Draft"]
    assert isinstance(a.instructions, TenantPrompt) and a.instructions.brand is True
    assert apply_brand_dna_for_site([a], "acme") == []                    # idempotent


def test_persona_follows_tenant(monkeypatch):
    from lib import tenant
    tenant.clear_brand_cache()
    other = tenant.TenantContext(slug="acme", base_url="https://acme.example")
    monkeypatch.setattr(tenant, "brand_profile", lambda ctx=None: {"brand_name": "Acme Co"})
    prompt = tenant.TenantPrompt("Write for Owais Abdullah at owaisabdullah.dev.")
    with tenant.use(other):
        assert prompt.render() == "Write for Acme Co at acme.example."
    monkeypatch.setattr(tenant, "brand_profile", lambda ctx=None: None)
    tenant.clear_brand_cache()
    assert tenant.persona_name(tenant.TenantContext(slug="nosuch-site", base_url="https://n.example")) == "n.example"
