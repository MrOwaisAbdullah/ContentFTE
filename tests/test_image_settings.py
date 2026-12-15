"""Per-site image settings (plan CON-05): the console-saved Image group must
reach the engine, and concurrent sites must not see each other's values."""
from __future__ import annotations

from types import SimpleNamespace

from lib import image_settings, image_vision
from tools import tools


def test_defaults_when_no_site_is_active():
    assert image_settings.preference() == "stock_first"
    assert image_settings.stock_threshold(0.30) == 0.30
    assert image_settings.vlm_model("default/model") == "default/model"
    assert image_settings.max_revisions(3) == 3
    assert image_settings.featured_ai_allowed() is True


def test_values_come_from_the_active_group_and_do_not_leak():
    with image_settings.using({
        "image_preference": "ai_first",
        "stock_relevancy_threshold": 65,
        "vlm_model": "site/vlm",
        "max_revisions": 2,
    }):
        assert image_settings.preference() == "ai_first"
        assert image_settings.stock_threshold(0.30) == 0.65
        assert image_settings.vlm_model("default/model") == "site/vlm"
        assert image_settings.max_revisions(3) == 2
    assert image_settings.preference() == "stock_first"
    assert image_settings.vlm_model("default/model") == "default/model"


def test_bad_values_fall_back_and_clamp():
    with image_settings.using({
        "image_preference": "made-up",
        "stock_relevancy_threshold": "not-a-number",
        "vlm_model": "   ",
        "max_revisions": 99,
    }):
        assert image_settings.preference() == "stock_first"
        assert image_settings.stock_threshold(0.35) == 0.35
        assert image_settings.vlm_model("default/model") == "default/model"
        assert image_settings.max_revisions(3) == 10
    with image_settings.using({"stock_relevancy_threshold": 0}):
        assert image_settings.stock_threshold(0.35) == 0.35


def test_site_scoped_decorator_reads_the_image_group():
    art = SimpleNamespace(site=SimpleNamespace(settings={
        "image": {"image_preference": "stock_only"},
    }))

    @image_settings.site_scoped(lambda a: a.site.settings)
    def stage(a):
        return image_settings.preference()

    assert stage(art) == "stock_only"
    assert image_settings.preference() == "stock_first"


def test_vlm_uses_the_site_model_first(tmp_path, monkeypatch):
    img = tmp_path / "a.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 32)
    tried = []

    def fake(model, data_uri, prompt):
        tried.append(model)
        return None

    monkeypatch.setattr(image_vision, "_vlm_request", fake)
    with image_settings.using({"vlm_model": "site/vlm"}):
        out = image_vision.describe_image_vlm(str(img), "title", "summary")
    assert out["fallback"] is True
    assert tried[0] == "site/vlm"


def test_max_revisions_limits_the_generation_loop(tmp_path, monkeypatch):
    img = tmp_path / "gen.jpg"
    img.write_bytes(b"\xff\xd8\xff\xe0" + b"0" * 32)
    calls = []

    monkeypatch.setattr(tools, "log_image_usage", lambda *a, **k: True)
    monkeypatch.setattr(tools, "image_quota_active", lambda: False)
    monkeypatch.setattr(
        tools, "_generate_image_cloudflare",
        lambda prompt, keyword, **kw: (calls.append(1) or
                                       {"image_url": str(img), "model": "m", "cost_usd": 0.0}),
    )
    monkeypatch.setattr(
        image_vision, "validate_thumbnail",
        lambda *a, **k: {"passed": False, "matches_blog": 0.4, "matches_style": 0.4,
                         "clean": 0.4, "theme_fit": 0.4, "issues": [], "fallback": False},
    )
    monkeypatch.setattr(image_vision, "revision_guidance", lambda *a, **k: "fix it")

    with image_settings.using({"max_revisions": 2}):
        out = tools._generate_image("topic", "Title", "summary", slot="featured")

    assert len(calls) == 2
    assert out["qa"]["max_revisions"] == 2


def test_ai_first_generates_before_looking_at_stock(monkeypatch):
    monkeypatch.setattr(tools, "log_image_usage", lambda *a, **k: True)
    seen = {}

    def fetch(topic, slot):
        seen["stock"] = True
        return {"image_url": "stock.jpg"}

    out = tools._select_inpost_image(
        "topic", "summary", "",
        fetch_stock=fetch,
        score=lambda *a: {"score": 99, "passed": True},
        generate=lambda **k: {"image_url": "ai.jpg", "source": "AI"},
    )
    # default preference: stock wins, AI is never generated
    assert out["image_url"] == "stock.jpg"
    assert "stock" in seen

    seen.clear()
    with image_settings.using({"image_preference": "ai_first"}):
        out = tools._select_inpost_image(
            "topic", "summary", "",
            fetch_stock=fetch,
            score=lambda *a: {"score": 99, "passed": True},
            generate=lambda **k: {"image_url": "ai.jpg", "source": "AI"},
        )
    assert out["image_url"] == "ai.jpg"
    assert out["gate"]["decision"] == "ai_generated_first"
    assert "stock" not in seen


def test_stock_only_never_generates(monkeypatch):
    monkeypatch.setattr(tools, "log_image_usage", lambda *a, **k: True)
    generated = []
    with image_settings.using({"image_preference": "stock_only"}):
        out = tools._select_inpost_image(
            "topic", "summary", "",
            fetch_stock=lambda t, s: {},
            score=lambda *a: {"score": 5, "passed": False},
            generate=lambda **k: generated.append(1) or {"image_url": "ai.jpg"},
        )
    assert generated == []
    assert out["gate"]["decision"] == "stock_only_unavailable"
    assert "error" in out
