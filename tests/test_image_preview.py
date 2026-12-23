"""Test pictures from unsaved settings, and pictures judged against the look the site chose."""
import base64
import io

import pytest

from lib import image_look, image_settings, image_vision


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 't.db').as_posix()}")
    for k in ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "PEXELS_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    import lib.db as d

    def reset():
        if d._engine is not None:
            d._engine.dispose()
        d._engine = d._SessionLocal = None

    reset()
    d.init_db()
    s = d.get_session()
    s.add(d.Site(slug="shop", name="Shop", site_type="custom", base_url="https://shop.test",
                 settings={"image": {"background": "ai"}}))
    s.commit()
    s.close()
    yield d
    reset()


def _picture(out):
    from PIL import Image
    head, data = out["image"].split(",", 1)
    assert head == "data:image/jpeg;base64"
    return Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB")


def test_preview_uses_the_unsaved_settings_and_saves_nothing(db):
    from sdk import service
    out = service.preview_image("shop", {"background": "gradient", "look_base_color": "#FF0000",
                                         "look_accent_color": "#FF0000", "image_size": "square", "look_notes": None})
    assert (out["width"], out["height"], out["background"], out["cost_usd"]) == (1080, 1080, "gradient", 0.0)
    r, g, b = _picture(out).getpixel((500, 500))
    assert r > 230 and g < 30 and b < 30
    s = db.get_session()
    assert s.query(db.Site).one().settings == {"image": {"background": "ai"}}
    assert s.query(db.AuditLog).filter_by(action="site.image_preview").count() == 1
    s.close()


def test_preview_says_what_is_missing_and_stops_at_the_daily_limit(db, monkeypatch):
    from sdk import service, service_media
    assert "Cloudflare" in service.preview_image("shop")["error"]        # the saved settings ask for an AI picture
    assert "not found" in service.preview_image("nope")["error"]
    monkeypatch.setattr(service_media, "PREVIEWS_PER_DAY", 1)
    assert service.preview_image("shop", {"background": "gradient"})["left_today"] == 0
    assert "last 24 hours" in service.preview_image("shop", {"background": "gradient"})["error"]


def test_ai_preview_sends_the_site_look_to_the_model(db, monkeypatch, tmp_path):
    from PIL import Image

    from sdk import service
    from tools import tools
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "t")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    monkeypatch.setattr(tools, "image_quota_active", lambda: False)
    seen = {}

    def fake(prompt, keyword, model=None, slot="", **kw):
        seen.update(prompt=prompt, model=model)
        p = tmp_path / "x.jpg"
        Image.new("RGB", (1280, 720), (1, 2, 3)).save(p)
        return {"image_url": str(p), "model": model, "source": "Cloudflare", "cost_usd": 0.0012}

    monkeypatch.setattr(tools, "_generate_image_cloudflare", fake)
    out = service.preview_image("shop", {"background": "ai", "look_style": "photo", "look_avoid": "Avoid: robots, brains."},
                                title="Clean offices")
    assert out["background"] == "ai" and out["title"] == "Clean offices"
    assert "Clean offices" in seen["prompt"] and "Photorealistic" in seen["prompt"]
    assert "- Never include: robots, brains." in seen["prompt"]
    assert not (tmp_path / "x.jpg").exists()


def test_preview_is_platform_only():
    from sdk import authz
    rule = next(v for k, v in vars(authz).items() if isinstance(v, dict)
                and ("POST", f"{authz.P}/sites/{{site_slug}}/image-preview") in v)
    assert rule[("POST", f"{authz.P}/sites/{{site_slug}}/image-preview")] == (authz.PLATFORM, "admin")


def test_picture_only_never_asks_the_model_for_words():
    from tools import tools
    with image_settings.using({"text_overlay": "off"}):
        assert [tools._image_plan(n, "featured")[1] for n in (1, 2, 3)] == ["none"] * 3
    with image_settings.using({}):
        assert not image_look.picture_only()


def test_a_site_look_replaces_the_house_look_in_the_check():
    with image_settings.using({"look_style": "photo", "look_base_color": "#0d0d0d", "look_notes": "soft\nlight"}):
        asked = image_vision._style_instructions()
        assert "Photorealistic" in asked and "#0D0D0D" in asked and "soft light" in asked and "deep-navy" not in asked
        guidance = image_vision.revision_guidance({"matches_blog": 1.0, "matches_style": 0.1})
        assert "Photorealistic" in guidance and "navy" not in guidance
    with image_settings.using({}):
        assert "deep-navy" in image_vision._style_instructions()
        assert "navy" in image_vision.revision_guidance({"matches_blog": 1.0, "matches_style": 0.1})


def test_pictures_lost_with_the_container_are_made_again(tmp_path):
    from sdk.service_media import _images_lost, why_no_images
    kept = tmp_path / "a.jpg"
    kept.write_bytes(b"x")
    assert _images_lost([{"slot": "featured", "path": str(tmp_path / "gone.jpg")}])
    assert not _images_lost([{"path": str(tmp_path / "gone.jpg")}, {"path": str(kept)}])
    assert not _images_lost([{"url": "https://images.test/a.jpg"}])
    assert why_no_images({"images": 2, "errors": ["inpost[A]: timeout"]}) == ""
    assert why_no_images({"images": 0, "skipped": "no image provider credentials"}) == "no image provider credentials"
    assert why_no_images({"images": 0, "errors": ["featured: quota"]}) == "featured: quota"


def test_the_production_stack_keeps_pictures_on_a_volume():
    from pathlib import Path
    text = (Path(__file__).resolve().parents[1] / "deploy" / "compose.production.yml").read_text(encoding="utf-8")
    assert "IMAGE_STAGING_DIR: /home/user/app/data/images" in text and "engine-data:/home/user/app/data" in text
