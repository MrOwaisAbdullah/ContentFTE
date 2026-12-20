"""Per-site AI connection (lib/ai_provider.py), per-site circuit breaker, and per-site plan limits (lib/limits.py)."""
from __future__ import annotations

import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from blog_agent import custom_runner as cr
from lib import ai_provider, limits, secretbox, tenant
from sdk import keys
from sdk.server import router

MASTER = "master-secret-key"


def _ctx(slug, ai=None):
    settings = {"ai": ai} if ai is not None else {}
    return tenant.TenantContext(slug=slug, base_url=f"https://{slug}.test", settings=settings)


@pytest.fixture
def pooled_env(monkeypatch):
    monkeypatch.setenv("GFR_BASE_URL", "http://pool-router:8787/v1")
    monkeypatch.setenv("GEMINI_API_KEY", "pool-key")
    monkeypatch.delenv("GFR_TOKEN", raising=False)
    monkeypatch.delenv("SECRETS_KEY", raising=False)


# --------------------------------------------------------------------------------------- the resolver
def test_a_site_without_ai_settings_uses_the_pool(pooled_env):
    with tenant.use(_ctx("pooled")):
        assert not ai_provider.has_own()
        assert ai_provider.scope() == ""
        assert ai_provider.gemini_base_url() == "http://pool-router:8787/v1"
        assert ai_provider.gemini_api_key() == "pool-key"


def test_a_site_with_its_own_router_uses_it_and_gets_its_own_bucket(pooled_env):
    ai = {"gemini_base_url": "http://router-2:8787/v1/", "router_token": "tok"}
    with tenant.use(_ctx("blog-two", ai)):
        assert ai_provider.scope() == "blog-two"
        assert ai_provider.gemini_base_url() == "http://router-2:8787/v1"
        assert ai_provider.router_token() == "tok"


def test_a_site_with_only_its_own_key_goes_direct_and_never_through_the_pools_router(pooled_env):
    with tenant.use(_ctx("direct", {"gemini_api_key": "site-key"})):
        assert ai_provider.gemini_base_url() == ""
        assert ai_provider.gemini_api_key() == "site-key"
        assert ai_provider.scope() == "direct"


def test_the_stored_key_is_decrypted(pooled_env, monkeypatch):
    from cryptography.fernet import Fernet
    monkeypatch.setenv("SECRETS_KEY", Fernet.generate_key().decode())
    stored = secretbox.encrypt_settings({"ai": {"gemini_api_key": "enc-me"}})
    assert stored["ai"]["gemini_api_key"] != "enc-me"
    with tenant.use(tenant.TenantContext(slug="s", base_url="", settings=stored)):
        assert ai_provider.gemini_api_key() == "enc-me"


def test_unscoped_work_is_the_env_exactly(pooled_env):
    assert ai_provider.scope() == "" and ai_provider.gemini_api_key() == "pool-key"


# ---------------------------------------------------------------------------------------- the runner
def _runner(monkeypatch):
    monkeypatch.setattr(cr.FallbackAgentRunner, "_seed_usage_from_sheet", lambda self: None)
    return cr.FallbackAgentRunner()


def test_the_runner_builds_each_sites_client_from_its_own_settings(pooled_env, monkeypatch):
    r = _runner(monkeypatch)
    with tenant.use(_ctx("pooled")):
        assert str(r.get_gemini_client().base_url).startswith("http://pool-router:8787")
    with tenant.use(_ctx("own", {"gemini_base_url": "http://router-9:8787/v1"})):
        assert str(r.get_gemini_client().base_url).startswith("http://router-9:8787")
    with tenant.use(_ctx("direct", {"gemini_api_key": "site-key"})):
        c = r.get_gemini_client()
        assert "generativelanguage.googleapis.com" in str(c.base_url) and c.api_key == "site-key"


def test_one_sites_rate_limit_does_not_pause_another_sites_gemini(pooled_env, monkeypatch):
    r = _runner(monkeypatch)
    model = next(m["name"] for m in r.LLM_MODELS if m["provider"] == "gemini")
    with tenant.use(_ctx("own-a", {"gemini_base_url": "http://router-a:8787/v1"})):
        a = r._breaker_key(model)
    with tenant.use(_ctx("own-b", {"gemini_base_url": "http://router-b:8787/v1"})):
        b = r._breaker_key(model)
    with tenant.use(_ctx("p1")):
        p1 = r._breaker_key(model)
    with tenant.use(_ctx("p2")):
        p2 = r._breaker_key(model)
    assert len({a, b, p1}) == 3
    assert p1 == p2 == model, "sites on the pooled key share its quota, so they share the breaker"
    other = next(m["name"] for m in r.LLM_MODELS if m["provider"] != "gemini")
    with tenant.use(_ctx("own-a", {"gemini_base_url": "http://router-a:8787/v1"})):
        assert r._breaker_key(other) == other


def test_router_quota_ownership_follows_the_site(monkeypatch):
    monkeypatch.delenv("GFR_BASE_URL", raising=False)
    assert not cr.router_owns_quota("gemini")
    with tenant.use(_ctx("own", {"gemini_base_url": "http://router-9:8787/v1"})):
        assert cr.router_owns_quota("gemini")


# ---------------------------------------------------------------------------------------- the limits
def test_the_rate_window_slides_and_a_refusal_is_not_counted():
    limits.reset()
    assert [limits.check_rate("k", 2, now=t) for t in (0, 1)] == [0, 0]
    wait = limits.check_rate("k", 2, now=2)
    assert 58 <= wait <= 60
    assert limits.check_rate("k", 2, now=2.5) > 0
    assert limits.check_rate("k", 2, now=61) == 0          # the first call aged out
    assert limits.check_rate("k", 0, now=0) == 0           # 0 = unlimited
    assert limits.check_rate("other", 2, now=2) == 0       # buckets are independent


def test_limit_defaults_come_from_env_and_an_explicit_value_wins(monkeypatch):
    monkeypatch.setenv("SITE_DEFAULT_ARTICLES_PER_MONTH", "30")
    monkeypatch.setenv("SDK_KEY_RATE_LIMIT_PER_MIN", "120")
    assert limits.articles_per_month({}) == 30 and limits.requests_per_minute({}) == 120
    assert limits.articles_per_month({"limits": {"articles_per_month": 5}}) == 5
    assert limits.articles_per_month({"limits": {"articles_per_month": 0}}) == 0     # explicit 0 = unlimited
    assert limits.requests_per_minute({"limits": {"requests_per_minute": "oops"}}) == 0
    monkeypatch.delenv("SITE_DEFAULT_ARTICLES_PER_MONTH")
    assert limits.articles_per_month({}) == 0


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'limits.db'}")
    monkeypatch.setenv("SDK_MASTER_KEY", MASTER)
    monkeypatch.delenv("SDK_ALLOW_UNAUTHENTICATED", raising=False)
    monkeypatch.setenv("TENANCY_MODE", "shared")
    import lib.db as db
    if db._engine is not None:
        db._engine.dispose()
    db._engine = None
    db._SessionLocal = None
    limits.reset()
    limits._settings_cache.clear()
    from sdk import service
    service.init()
    app = FastAPI()
    app.include_router(router)
    yield {"service": service, "client": TestClient(app, raise_server_exceptions=False)}
    if db._engine is not None:
        db._engine.dispose()
    db._engine = None
    db._SessionLocal = None


def _article(svc, slug, kw):
    from lib.db import Article, get_session
    aid = svc.submit_article(slug, keyword=kw)["id"]
    s = get_session()
    try:
        a = s.get(Article, aid)
        a.status = "briefed"
        s.commit()
    finally:
        s.close()
    return aid


def _mark_written(aid, site_slug):
    from lib.db import Article, AuditLog, Site, get_session
    from sqlalchemy import select
    s = get_session()
    try:
        site_id = s.execute(select(Site.id).where(Site.slug == site_slug)).scalar_one()
        s.add(AuditLog(article_id=aid, site_id=site_id, action="article.generate", payload={}))
        s.commit()
    finally:
        s.close()


def test_the_monthly_article_limit_stops_a_new_article_but_not_a_rewrite(world):
    svc = world["service"]
    svc.upsert_site("saas", "Saas", "custom", "https://saas.test", {"limits": {"articles_per_month": 1}})
    first, second = _article(svc, "saas", "kw one"), _article(svc, "saas", "kw two")
    _mark_written(first, "saas")

    out = asyncio.run(svc.generate_content(second))
    assert out["code"] == "article_limit_reached" and out["usage"]["articles_used"] == 1

    from lib.db import Article, get_session
    s = get_session()
    try:
        assert svc._article_limit_block(s, s.get(Article, first)) is None      # already counted: a rewrite is fine
        usage = svc.usage_status(s, s.get(Article, second).site)
        assert usage["articles_limit"] == 1 and usage["articles_remaining"] == 0
    finally:
        s.close()


def test_a_site_with_no_limit_is_never_blocked(world):
    svc = world["service"]
    svc.upsert_site("free", "Free", "custom", "https://free.test", {})
    for i in range(3):
        _mark_written(_article(svc, "free", f"kw {i}"), "free")
    from lib.db import Article, get_session
    s = get_session()
    try:
        last = _article(svc, "free", "kw last")
        assert svc._article_limit_block(s, s.get(Article, last)) is None
    finally:
        s.close()


def test_a_site_key_is_rate_limited_but_the_platform_key_is_not(world):
    svc, client = world["service"], world["client"]
    svc.upsert_site("rl", "RL", "custom", "https://rl.test", {"limits": {"requests_per_minute": 2}})
    key = keys.create_site_key("rl", label="t", scopes=["read"])["key"]
    codes = [client.get("/sdk/v1/articles", headers={"X-Site-Key": key}).status_code for _ in range(4)]
    assert codes[:2] == [200, 200] and codes[2:] == [429, 429]
    refused = client.get("/sdk/v1/articles", headers={"X-Site-Key": key})
    assert int(refused.headers["Retry-After"]) >= 1
    for _ in range(5):
        assert client.get("/sdk/v1/articles", headers={"X-Site-Key": MASTER}).status_code == 200
