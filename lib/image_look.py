"""What a site's featured image looks like: size, background, colours, style and a headline we draw ourselves.

All of it comes from the site's `image` settings group (the same group image_settings.py reads), so a site that sets
nothing renders exactly as before. Nothing here calls a network service; the AI model is still called by
tools/tools.py, which asks this module for the size and the extra prompt lines.

  image_size          wide | social | square | portrait | story   (unset = the old 1280x720, no resize)
  background          ai (default) | stock | gradient
  look_style          cinematic-3d (default, no override) | flat | photo | minimal | isometric | abstract
  look_base_color,
  look_accent_color   "#RRGGBB"; steer the AI palette, and are the two ends of the gradient background
  look_notes          free text added to the prompt
  look_avoid          things to keep out of the picture
  text_overlay        off (default) | title    the headline is drawn by us, so it is never misspelled
  overlay_position    bottom (default) | center | top
  overlay_text_source hook (default: the short line written with the post) | title
  overlay_text_color  auto (default) | white | black | gradient
                      auto picks white or black from how bright the picture is where the text sits
  overlay_text_from,
  overlay_text_to     "#RRGGBB" ends of the colour gradient (text colour "gradient")
  overlay_scrim       "#RRGGBB" of the transparent fade behind the text, "off" for none. Unset = the opposite of
                      the text (dark behind light text, white behind dark text)
"""
from __future__ import annotations

import logging
import os
import re
import tempfile
from typing import Any, Dict, Optional, Tuple

from lib import image_settings

logger = logging.getLogger(__name__)

# key -> (output w, output h, generation w, generation h). Generation sizes are multiples of 16 (FLUX.2) with the
# same aspect as the output, so the final resize is a plain scale, not a crop of a wrong-shaped picture.
SIZES: Dict[str, Tuple[int, int, int, int]] = {
    "wide": (1600, 900, 1280, 720),
    "social": (1200, 630, 1280, 672),
    "square": (1080, 1080, 1024, 1024),
    "portrait": (1080, 1350, 1024, 1280),
    "story": (1080, 1920, 720, 1280),
}
DEFAULT_GEN = (1280, 720)
BACKGROUNDS = ("ai", "stock", "gradient")
STYLES: Dict[str, str] = {
    "cinematic-3d": "",
    "flat": "Flat vector illustration: clean geometric shapes, solid colour fills, no 3D rendering, no photo textures.",
    "photo": "Photorealistic editorial photograph: natural lighting, shallow depth of field, real materials, no CGI or cartoon look.",
    "minimal": "Minimal composition: one simple subject, generous empty space, soft shapes, very few details.",
    "isometric": "Isometric illustration: clean 30-degree geometry, tidy objects, flat lighting, crisp edges.",
    "abstract": "Abstract editorial artwork: layered shapes, smooth gradients and subtle texture, no literal scenes.",
}
POSITIONS = ("bottom", "center", "top")
DEFAULT_BASE = "#0B1F3A"
DEFAULT_ACCENT = "#2563EB"
DEFAULT_TEXT_FROM = "#FFFFFF"
DEFAULT_TEXT_TO = "#BAE6FD"
DARK_SCRIM = "#050B16"
LIGHT_SCRIM = "#FFFFFF"
TEXT_COLORS = ("auto", "white", "black", "gradient")
HOOK_MAX_CHARS = 60
NOTES_MAX = 1000
AVOID_MAX = 500
_HEX = re.compile(r"^#?([0-9a-fA-F]{6})$")


def _cfg() -> Dict[str, Any]:
    return image_settings.current()


def hex_color(value: Any, default: str = "") -> str:
    """'#RRGGBB' (upper case) or `default` when `value` is not a 6-digit hex colour."""
    m = _HEX.match(str(value or "").strip())
    return "#" + m.group(1).upper() if m else default


def _rgb(value: str) -> Tuple[int, int, int]:
    v = value.lstrip("#")
    return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)


def size_key() -> str:
    k = str(_cfg().get("image_size") or "").strip().lower()
    return k if k in SIZES else ""


def gen_dims() -> Tuple[int, int]:
    k = size_key()
    return (SIZES[k][2], SIZES[k][3]) if k else DEFAULT_GEN


def out_dims() -> Optional[Tuple[int, int]]:
    k = size_key()
    return (SIZES[k][0], SIZES[k][1]) if k else None


def background() -> str:
    v = str(_cfg().get("background") or "ai").strip().lower()
    return v if v in BACKGROUNDS else "ai"


def overlay_on() -> bool:
    return str(_cfg().get("text_overlay") or "off").strip().lower() == "title"


def picture_only() -> bool:
    """The site saved "no headline", so the AI must not write one into the picture either. False when never set."""
    return str(_cfg().get("text_overlay") or "").strip().lower() == "off"


def look_words() -> str:
    """The look this site asked for, in one line, for the check that judges a finished picture. "" = the house look."""
    c = _cfg()
    base, accent = hex_color(c.get("look_base_color")), hex_color(c.get("look_accent_color"))
    parts = [STYLES.get(str(c.get("look_style") or "").strip().lower(), ""),
             f"Main colour {base}." if base else "", f"Accent colour {accent}." if accent else "",
             " ".join(str(c.get("look_notes") or "").split())[:NOTES_MAX]]
    return " ".join(p for p in parts if p)


def text_color_mode() -> str:
    c = _cfg()
    v = str(c.get("overlay_text_color") or "").strip().lower()
    if v in TEXT_COLORS:
        return v
    # Nothing chosen: a gradient the site already picked colours for, else automatic.
    return "gradient" if (hex_color(c.get("overlay_text_from")) or hex_color(c.get("overlay_text_to"))) else "auto"


def clean_hook(text: Any, title: str = "") -> str:
    """A hook line fit for the picture: one short line, no quotes or end punctuation, never just the title."""
    s = " ".join(str(text or "").replace("\n", " ").split()).strip(" \"'`“”‘’.!;:,-–—")
    if len(s) > HOOK_MAX_CHARS:
        return ""  # too long to be a hook; cutting it mid-thought reads worse than the fallback
    return "" if s.casefold() == " ".join(str(title or "").split()).casefold() else s


def fallback_hook(keyword: str, title: str) -> str:
    """A short line for posts that have no hook of their own (written before hooks existed, or a model that skipped
    it): the target keyword, else the part of the title before a colon or dash, else its first five words."""
    kw = clean_hook(keyword, title)
    if kw and len(kw.split()) <= 7:
        return kw.title() if kw.islower() else kw
    head = re.split(r"\s[:|\-–—]\s|:\s", str(title or ""), maxsplit=1)[0]
    head = clean_hook(head)
    if head and len(head.split()) <= 7 and head.casefold() != " ".join(str(title or "").split()).casefold():
        return head
    return clean_hook(" ".join(str(title or "").split()[:5]))


def overlay_line(hook: str, keyword: str, title: str) -> str:
    """What is written on the picture: the post's own hook line, else a short fallback; the full title only when the
    site chose "title" as the text source."""
    if str(_cfg().get("overlay_text_source") or "hook").strip().lower() == "title":
        return " ".join(str(title or keyword or "").split())[:140]
    return clean_hook(hook, title) or fallback_hook(keyword, title)


def _position() -> str:
    v = str(_cfg().get("overlay_position") or "bottom").strip().lower()
    return v if v in POSITIONS else "bottom"


def look_block(inpost: bool = False) -> str:
    """Extra prompt lines for the AI. Empty when the site set no look, so the house prompt is unchanged."""
    c = _cfg()
    lines = []
    base, accent = hex_color(c.get("look_base_color")), hex_color(c.get("look_accent_color"))
    if base or accent:
        parts = [f"main colour {base}" if base else "", f"accent colour {accent}" if accent else ""]
        lines.append("- Colours: " + ", ".join(p for p in parts if p)
                     + ". Use these instead of the palette above; keep the rest of the image harmonious with them.")
    style = STYLES.get(str(c.get("look_style") or "").strip().lower(), "")
    if style:
        lines.append(f"- Style: {style} This replaces the style described above.")
    notes = str(c.get("look_notes") or "").strip()[:NOTES_MAX]
    if notes:
        lines.append(f"- Extra direction: {notes}")
    # People often paste "Avoid: robots, ..." into the field; the line below already says it.
    avoid = re.sub(r"^\s*(?:avoid|never|no|keep out)\s*:\s*", "", " ".join(str(c.get("look_avoid") or "").split()),
                   flags=re.IGNORECASE)[:AVOID_MAX].rstrip(" .")
    if avoid:
        lines.append(f"- Never include: {avoid}.")
    if overlay_on() and not inpost:
        where = {"bottom": "lower third", "top": "upper third", "center": "centre band"}[_position()]
        lines.append(f"- Keep the {where} of the frame calm and low in detail. A headline is added there later, "
                     "so draw no text of any kind.")
    if not lines:
        return ""
    return "**Site look for this image (these lines win over anything above):**\n" + "\n".join(lines)


# --- drawing ---------------------------------------------------------------------------------------------------
def _font(size: int):
    from PIL import ImageFont
    for name in ("DejaVuSans-Bold.ttf", "arialbd.ttf", "segoeuib.ttf", "LiberationSans-Bold.ttf",
                 "Helvetica-Bold.ttf", "Arial Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow older than 10.1 has one fixed size
        return ImageFont.load_default()


def _gradient(size: Tuple[int, int], c1: Tuple[int, int, int], c2: Tuple[int, int, int], angle: float = 35.0):
    from PIL import Image
    w, h = size
    s = w + h
    mask = Image.linear_gradient("L").resize((s, s)).rotate(angle, resample=Image.BICUBIC)
    left, top = (s - w) // 2, (s - h) // 2
    mask = mask.crop((left, top, left + w, top + h))
    return Image.composite(Image.new("RGB", size, c2), Image.new("RGB", size, c1), mask)


def _cover(img, size: Tuple[int, int]):
    """Scale to fill `size`, then crop the centre, so nothing is stretched."""
    from PIL import Image
    w, h = img.size
    tw, th = size
    scale = max(tw / w, th / h)
    nw, nh = max(tw, round(w * scale)), max(th, round(h * scale))
    img = img.resize((nw, nh), Image.LANCZOS)
    left, top = (nw - tw) // 2, (nh - th) // 2
    return img.crop((left, top, left + tw, top + th))


def _wrap(draw, text: str, font, max_w: int) -> list:
    lines, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        if draw.textlength(trial, font=font) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _luma(img, box) -> float:
    """Mean brightness (0-255) of `box` in `img`."""
    from PIL import ImageStat
    return ImageStat.Stat(img.convert("L").crop(box)).mean[0]


def _draw_headline(img, title: str):
    from PIL import Image, ImageDraw, ImageFilter
    c = _cfg()
    w, h = img.size
    text = " ".join(str(title or "").split())[:140]
    if not text:
        return img
    pos = _position()
    margin = round(w * 0.07)
    max_w = w - 2 * margin
    band_h = round(h * (0.34 if h <= w else 0.30))
    probe = ImageDraw.Draw(Image.new("L", (8, 8)))
    size = max(18, round(min(w, h) * 0.10))
    while True:  # shrink until it fits the band in at most 4 lines
        font = _font(size)
        lines = _wrap(probe, text, font, max_w)
        line_h = round(size * 1.18)
        if (len(lines) <= 4 and len(lines) * line_h <= band_h) or size <= 18:
            break
        size -= 2
    block_h = len(lines) * line_h
    if pos == "top":
        y0 = margin
    elif pos == "center":
        y0 = (h - block_h) // 2
    else:
        y0 = h - margin - block_h

    # Text colour: white, black, the site's gradient, or (auto) whichever contrasts with the picture under the text.
    mode = text_color_mode()
    if mode == "auto":
        box = (0, max(0, y0 - margin), w, min(h, y0 + block_h + margin))
        mode = "black" if _luma(img, box) > 140 else "white"
    if mode == "gradient":
        c1 = _rgb(hex_color(c.get("overlay_text_from"), DEFAULT_TEXT_FROM))
        c2 = _rgb(hex_color(c.get("overlay_text_to"), DEFAULT_TEXT_TO))
    elif mode == "black":
        c1 = c2 = (10, 10, 10)
    else:
        c1 = c2 = (255, 255, 255)
    dark_text = mode == "black"

    base = img.convert("RGBA")
    raw_scrim = c.get("overlay_scrim")
    scrim_off = raw_scrim is not None and str(raw_scrim).strip().lower() in ("", "off", "none")
    # The transparent fade behind the text is the opposite of the text, unless the site picked a colour.
    scrim = hex_color(raw_scrim, LIGHT_SCRIM if dark_text else DARK_SCRIM)
    if not scrim_off:
        reach = min(h, block_h + margin * 2 + round(h * 0.18))
        if pos == "center":
            band = Image.new("L", (w, h), 0)
            band.paste(Image.linear_gradient("L").resize((w, h // 2)), (0, 0))
            band.paste(Image.linear_gradient("L").resize((w, h - h // 2)).transpose(Image.FLIP_TOP_BOTTOM),
                       (0, h // 2))
            alpha = band.point(lambda v: round(v * 0.62))
            alpha = alpha.filter(ImageFilter.GaussianBlur(2))
        else:
            alpha = Image.new("L", (w, h), 0)
            strip = Image.linear_gradient("L").resize((w, reach))  # transparent at the top -> opaque at the bottom
            if pos == "top":
                strip = strip.transpose(Image.FLIP_TOP_BOTTOM)
            alpha.paste(strip, (0, h - reach if pos == "bottom" else 0))
            alpha = alpha.point(lambda v: round(v * 0.82))
        base = Image.alpha_composite(base, Image.merge("RGBA", (*Image.new("RGB", (w, h), _rgb(scrim)).split(), alpha)))

    mask = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(mask)
    for i, line in enumerate(lines):
        lw = md.textlength(line, font=font)
        md.text(((w - lw) / 2, y0 + i * line_h), line, font=font, fill=255)
    shadow = mask.filter(ImageFilter.GaussianBlur(max(2, size // 16))).point(lambda v: round(v * (0.4 if dark_text else 0.55)))
    shadow_layer = Image.new("RGBA", (w, h), (255, 255, 255, 0) if dark_text else (0, 0, 0, 0))
    shadow_layer.putalpha(shadow)
    base = Image.alpha_composite(base, shadow_layer)
    fill = _gradient((w, h), c1, c2, angle=90.0)
    out = base.convert("RGB")
    out.paste(fill, (0, 0), mask)
    return out


MAX_EDGE = 1920             # longest side of a picture that goes on a page; stock photos arrive at 6000 px and more


def shrink(path: str, max_edge: int = MAX_EDGE) -> bool:
    """Scale a picture down in place when it is larger than any page needs. Its format and its AI label are kept.
    True when the file was changed; any problem leaves the original untouched."""
    try:
        from PIL import Image, ImageOps
        from lib import image_provenance
        with Image.open(path) as src:
            kind = src.format
            if max(src.size) <= max_edge or kind not in ("JPEG", "PNG", "WEBP") or getattr(src, "is_animated", False):
                return False
            img = ImageOps.exif_transpose(src)
            icc = src.info.get("icc_profile")
            img.thumbnail((max_edge, max_edge), Image.LANCZOS)
        with open(path, "rb") as fh:
            labelled = image_provenance.has_trained_algorithmic_media(fh.read())
        extra = {"PNG": {"optimize": True}, "JPEG": {"quality": 86, "optimize": True, "progressive": True},
                 "WEBP": {"quality": 86}}[kind]
        small = f"{path}.small"
        if kind == "JPEG" and img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        img.save(small, kind, **extra, **({"icc_profile": icc} if icc else {}))
        if labelled:
            image_provenance.tag_trained_algorithmic_media(small)
        os.replace(small, path)
        return True
    except Exception as exc:  # noqa: BLE001 - a large picture is better than none
        logger.warning("could not shrink a picture, keeping the original: %s", exc)
        return False


def _save(img, ai: bool) -> str:
    with tempfile.NamedTemporaryFile(delete=False, suffix=".jpg") as tmp:
        path = tmp.name
    img.convert("RGB").save(path, "JPEG", quality=90, optimize=True)
    if ai:
        try:
            from lib import image_provenance
            image_provenance.tag_trained_algorithmic_media(path)
        except Exception:  # noqa: BLE001 - tagging must never lose a finished image
            pass
    return path


def finish(path: str, text: str, *, ai: bool = True) -> str:
    """Resize/crop the picture at `path` to the site's size and draw `text` (the hook line) on it. Returns the new file's path
    (the old temp file is removed), or `path` unchanged when there is nothing to do or anything goes wrong."""
    if not out_dims() and not overlay_on():
        shrink(path)
        return path
    try:
        from PIL import Image
        img = Image.open(path)
        img.load()
        img = img.convert("RGB")
        dims = out_dims()
        if dims and img.size != dims:
            img = _cover(img, dims)
        if overlay_on():
            img = _draw_headline(img, text)
        new = _save(img, ai)
    except Exception as exc:  # noqa: BLE001 - a finishing problem must not cost the article its image
        logger.warning("image finishing failed, keeping the original: %s", exc)
        return path
    if new != path:
        try:
            os.remove(path)
        except OSError:
            pass
    return new


def gradient_image(text: str) -> str:
    """A finished featured image with no AI: the base-to-accent gradient, plus the headline when it is on."""
    c = _cfg()
    w, h = out_dims() or DEFAULT_GEN
    img = _gradient((w, h), _rgb(hex_color(c.get("look_base_color"), DEFAULT_BASE)),
                    _rgb(hex_color(c.get("look_accent_color"), DEFAULT_ACCENT)))
    if overlay_on():
        img = _draw_headline(img, text)
    return _save(img, ai=False)
