"""CON-05: the console's Notifications + Image groups must reach the engine.

The legacy single-site pipeline (scripts/run_stage.py) reads its webhook and
its three switches from `Site.settings["notifications"]`, and a scheduled
`_stage_images_for` run must honour that site's Image group instead of the
process env.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from lib import image_settings, site_notifications
from sdk import service


@pytest.fixture
def engine_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'notifications.db'}")
    import lib.db as db

    if db._engine is not None:
        db._engine.dispose()
    db._engine = None
    db._SessionLocal = None
    service.init()
    yield service
    if db._engine is not None:
        db._engine.dispose()
    db._engine = None
    db._SessionLocal = None


# --------------------------------------------------------------- notifications
def test_site_webhook_and_switches_win_over_env(engine_db, monkeypatch):
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://env.test/hook")
    engine_db.upsert_site(
        "site-a", "Site A", "wordpress", "https://a.test",
        {"notifications": {
            "discord_webhook_url": "https://site.test/hook",
            "notify_on_draft": False,
            "notify_on_publish": False,
        }},
    )
    assert site_notifications.discord_webhook_url() == "https://site.test/hook"
    assert site_notifications.notification_enabled(site_notifications.DRAFT) is False
    assert site_notifications.notification_enabled(site_notifications.PUBLISH) is False
    # Absent switch means on (the console default), not off.
    assert site_notifications.notification_enabled(
        site_notifications.APPROVAL_NEEDED) is True


def test_env_is_the_fallback_without_a_site(engine_db, monkeypatch):
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://env.test/hook")
    assert site_notifications.discord_webhook_url() == "https://env.test/hook"
    assert site_notifications.notification_enabled(site_notifications.DRAFT) is True


# --------------------------------------------------------------------- images
def _article(settings: dict) -> SimpleNamespace:
    return SimpleNamespace(
        id=1,
        title="A title",
        content_md=(
            "## First section\nBody text for the first section.\n\n"
            "## Second section\nBody text for the second section.\n"
        ),
        site=SimpleNamespace(settings=settings),
    )


def test_stage_images_uses_the_sites_image_group(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "test-token")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "test-account")
    seen = {}

    def fake_select(**kwargs):
        seen["preference"] = image_settings.preference()
        return {"error": "no stock today"}

    def fake_generate(**kwargs):
        seen["featured_generated"] = True
        return {"image_url": "generated.jpg"}

    monkeypatch.setattr("tools.tools._select_inpost_image", fake_select)
    monkeypatch.setattr("tools.tools._generate_image", fake_generate)

    art = _article({"image": {"image_preference": "stock_only"}})
    meta = {"keyword": "topic", "summary": "summary"}
    out = service._stage_images_for(art, meta, reason="schedule")

    assert seen["preference"] == "stock_only"
    assert "featured_generated" not in seen
    assert out["featured"] is False
    assert any("stock_only" in e for e in out["errors"])
    # Scope is cleaned up after the stage.
    assert image_settings.preference() == "stock_first"


def test_an_encrypted_site_webhook_is_decrypted_not_posted_to_as_ciphertext(engine_db, monkeypatch):
    from cryptography.fernet import Fernet
    monkeypatch.setenv("SECRETS_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://env.test/hook")
    engine_db.upsert_site("site-enc", "Enc", "wordpress", "https://e.test",
                          {"notifications": {"discord_webhook_url": "https://site.test/secret-hook"}})
    raw = (engine_db.get_site_settings_raw("site-enc") or {})["notifications"]["discord_webhook_url"]
    assert raw != "https://site.test/secret-hook"                      # stored encrypted
    assert site_notifications.discord_webhook_url() == "https://site.test/secret-hook"


def test_the_pipeline_default_site_wins_over_the_lowest_id_site(engine_db, monkeypatch):
    monkeypatch.setenv("DEFAULT_SITE_SLUG", "pipeline-site")
    engine_db.upsert_site("other-tenant", "Other", "custom", "https://o.test",
                          {"notifications": {"notify_on_publish": False}})
    engine_db.upsert_site("pipeline-site", "Mine", "custom", "https://m.test",
                          {"notifications": {"notify_on_publish": True}})
    assert site_notifications.notification_enabled(site_notifications.PUBLISH) is True
