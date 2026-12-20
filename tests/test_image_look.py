"""Per-site image look (lib/image_look.py): size, gradient background, headline drawn by us, prompt lines."""
from __future__ import annotations

import os

import pytest
from PIL import Image

from lib import image_look, image_settings


@pytest.fixture(autouse=True)
def _clean():
    paths = []
    yield paths
    for p in paths:
        if os.path.exists(p):
            os.remove(p)


def test_nothing_set_changes_nothing():
    with image_settings.using({}):
        assert image_look.gen_dims() == (1280, 720) and image_look.out_dims() is None
        assert image_look.background() == "ai" and not image_look.overlay_on()
        assert image_look.look_block() == ""


def test_sizes_generate_at_the_same_shape_in_multiples_of_16():
    for key, (ow, oh, gw, gh) in image_look.SIZES.items():
        assert gw % 16 == 0 and gh % 16 == 0, key
        assert abs(ow / oh - gw / gh) < 0.01, key


def test_look_block_carries_colours_style_notes_avoid_and_calm_area(_clean):
    g = {"look_base_color": "0b1f3a", "look_accent_color": "#7c3aed", "look_style": "flat", "look_notes": "friendly",
         "look_avoid": "robots", "text_overlay": "title", "overlay_position": "top", "look_base_bogus": "x"}
    with image_settings.using(g):
        block = image_look.look_block()
        assert "#0B1F3A" in block and "#7C3AED" in block and "Flat vector" in block
        assert "friendly" in block and "robots" in block and "upper third" in block
        assert "upper third" not in image_look.look_block(inpost=True)  # body images carry no headline


def test_invalid_colour_is_ignored():
    with image_settings.using({"look_base_color": "javascript:1"}):
        assert image_look.look_block() == ""


def test_gradient_image_has_the_site_size_and_a_visible_headline(_clean):
    with image_settings.using({"image_size": "social", "text_overlay": "title", "look_base_color": "#000000",
                               "look_accent_color": "#000000", "overlay_text_from": "#FFFFFF", "overlay_text_to": "#FFFFFF"}):
        p = image_look.gradient_image("A headline that is drawn by us")
        _clean.append(p)
    img = Image.open(p).convert("RGB")
    assert img.size == (1200, 630)
    bright = sum(1 for px in img.crop((0, 400, 1200, 630)).getdata() if sum(px) > 600)
    assert bright > 500, "white text pixels expected in the bottom band of a black picture"
    assert max(img.crop((0, 0, 1200, 100)).getdata()) == (0, 0, 0), "top stays clear"


def test_finish_resizes_without_stretching_and_is_a_noop_when_nothing_is_set(_clean, tmp_path):
    src = tmp_path / "a.jpg"
    Image.new("RGB", (1280, 720), (200, 30, 30)).save(src)
    with image_settings.using({}):
        assert image_look.finish(str(src), "x") == str(src)
    with image_settings.using({"image_size": "square"}):
        out = image_look.finish(str(src), "x")
        _clean.append(out)
    assert out != str(src) and Image.open(out).size == (1080, 1080)
    assert not src.exists(), "the replaced temp file is removed"


def test_finish_keeps_the_original_when_it_cannot_decode(tmp_path):
    bad = tmp_path / "bad.jpg"
    bad.write_bytes(b"not an image")
    with image_settings.using({"image_size": "wide"}):
        assert image_look.finish(str(bad), "t") == str(bad)


def test_overlay_makes_the_ai_use_the_cheap_model_and_no_text(monkeypatch):
    from tools import tools
    with image_settings.using({"text_overlay": "title"}):
        for attempt in (1, 2, 3):
            assert tools._image_plan(attempt, "featured") == (tools.CLOUDFLARE_IMAGE_MODEL, "none")


def test_gradient_background_skips_the_ai_entirely(monkeypatch, _clean):
    from tools import tools
    monkeypatch.setattr(tools, "_generate_image_cloudflare", lambda *a, **k: pytest.fail("AI was called"))
    with image_settings.using({"background": "gradient", "text_overlay": "title"}):
        res = tools._generate_image("kw", "My title", "sum", slot="featured")
        _clean.append(res["image_url"])
    assert res["cost_usd"] == 0.0 and res["source"] == "Generated gradient" and res["qa"]["passed"] is True
    assert os.path.isfile(res["image_url"])


def test_hook_line_is_short_and_never_just_the_title():
    t = "How to Write SEO Blog Posts That Actually Rank in 2026"
    assert image_look.clean_hook('"Rank higher, write less."', t) == "Rank higher, write less"
    assert image_look.clean_hook(t, t) == "", "a hook equal to the title is no hook"
    assert image_look.clean_hook("word " * 40, t) == "", "too long to be a hook"
    # no hook of its own: the keyword, else the part before a colon, else the first words
    assert image_look.fallback_hook("seo blog writing", t) == "Seo Blog Writing"
    assert image_look.fallback_hook("a very long target keyword phrase that goes on and on forever", "Rank Fast: a long subtitle here") == "Rank Fast"
    with image_settings.using({}):
        assert image_look.overlay_line("Rank higher", "kw", t) == "Rank higher"
        assert image_look.overlay_line("", "seo blog writing", t) == "Seo Blog Writing"
    with image_settings.using({"overlay_text_source": "title"}):
        assert image_look.overlay_line("Rank higher", "kw", t) == t


def _text_pixels(path, dark):
    img = Image.open(path).convert("RGB").crop((0, 380, 1200, 630))
    px = list(img.getdata())
    return sum(1 for p in px if (sum(p) < 90 if dark else sum(p) > 700))


def test_text_colour_modes(_clean):
    base = {"image_size": "social", "text_overlay": "title", "look_base_color": "#FFFFFF", "look_accent_color": "#FFFFFF"}
    # a white picture: auto must choose black text, with a light fade (so no dark smudge)
    for mode, dark in (("auto", True), ("black", True), ("white", False)):
        with image_settings.using({**base, "overlay_text_color": mode}):
            p = image_look.gradient_image("Hook line here")
            _clean.append(p)
        if mode == "white":
            # white text on a white picture still gets the dark fade, so it stays readable
            assert _text_pixels(p, dark=False) > 300
        else:
            assert _text_pixels(p, dark=True) > 300, mode
    # a dark picture: auto must choose white text
    with image_settings.using({**base, "look_base_color": "#000000", "look_accent_color": "#000000"}):
        p = image_look.gradient_image("Hook line here")
        _clean.append(p)
    assert _text_pixels(p, dark=False) > 300


def test_featured_image_uses_the_posts_hook_not_the_title(monkeypatch, _clean):
    from tools import tools
    seen = {}
    real = image_look.gradient_image
    monkeypatch.setattr(image_look, "gradient_image", lambda text: seen.setdefault("text", text) and real(text))
    with image_settings.using({"background": "gradient", "text_overlay": "title"}):
        res = tools._generate_image("kw", "A very long article title that repeats the heading", "s", slot="featured",
                                    hook="Rank higher, write less")
        _clean.append(res["image_url"])
    assert seen["text"] == "Rank higher, write less"
