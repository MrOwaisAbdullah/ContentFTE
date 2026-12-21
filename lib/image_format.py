"""Detect an image's real format from its bytes.

Cloudflare Workers AI returns JPEG for the flux-2 family regardless of the
requested output, so writing that response into a ``.png`` temp file made
every downstream consumer trust an extension that did not match the bytes:
Sanity uploaded the asset with ``Content-Type: image/png``, and the vision
call wrapped JPEG data in ``data:image/png;base64,``. Sniff the magic bytes
instead of guessing from the path.
"""

from __future__ import annotations

MIME_BY_FORMAT = {
    "png": "image/png",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "gif": "image/gif",
    "bmp": "image/bmp",
}

EXT_BY_FORMAT = {
    "png": ".png",
    "jpeg": ".jpg",
    "webp": ".webp",
    "gif": ".gif",
    "bmp": ".bmp",
}

_SNIFF_BYTES = 16


def sniff_image_format(data: bytes) -> str:
    """Return one of png/jpeg/webp/gif/bmp, or ``"unknown"``."""
    if not data:
        return "unknown"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:2] == b"BM":
        return "bmp"
    return "unknown"


def sniff_mime(data: bytes, fallback: str = "image/png") -> str:
    return MIME_BY_FORMAT.get(sniff_image_format(data), fallback)


def sniff_ext(data: bytes, fallback: str = ".png") -> str:
    return EXT_BY_FORMAT.get(sniff_image_format(data), fallback)


def sniff_file(path: str, fallback: str = "image/png") -> str:
    """MIME type for a local file, decided by content rather than extension."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(_SNIFF_BYTES)
    except OSError:
        return fallback
    return sniff_mime(head, fallback)


def sniff_file_ext(path: str, fallback: str = ".png") -> str:
    try:
        with open(path, "rb") as fh:
            head = fh.read(_SNIFF_BYTES)
    except OSError:
        return fallback
    return sniff_ext(head, fallback)


# ---------------------------------------------------------------------------
# Image dimensions (seo-pack C8) — PIL-free header parsing, fail-open.
# ---------------------------------------------------------------------------
_MAX_DIM_SCAN_BYTES = 512 * 1024


def _jpeg_dimensions(data: bytes) -> tuple[int, int] | None:
    if data[:2] != b"\xff\xd8":
        return None
    i, n = 2, len(data)
    sof_markers = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                   0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
    while i + 1 < n:
        if data[i] != 0xFF:
            i += 1
            continue
        while i < n and data[i] == 0xFF:
            i += 1
        if i >= n:
            return None
        marker = data[i]
        i += 1
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            continue
        if marker == 0xD9 or marker == 0xDA:
            return None
        if i + 2 > n:
            return None
        seg_len = int.from_bytes(data[i:i + 2], "big")
        if seg_len < 2 or i + seg_len > n:
            return None
        if marker in sof_markers:
            if seg_len < 7:
                return None
            height = int.from_bytes(data[i + 3:i + 5], "big")
            width = int.from_bytes(data[i + 5:i + 7], "big")
            return (width, height) if width > 0 and height > 0 else None
        i += seg_len
    return None


def _webp_dimensions(data: bytes) -> tuple[int, int] | None:
    if len(data) < 30:
        return None
    chunk = data[12:16]
    if chunk == b"VP8X":
        w = int.from_bytes(data[24:27], "little") + 1
        h = int.from_bytes(data[27:30], "little") + 1
        return (w, h) if w > 0 and h > 0 else None
    if chunk == b"VP8L":
        if data[20] != 0x2F:
            return None
        bits = int.from_bytes(data[21:25], "little")
        w = (bits & 0x3FFF) + 1
        h = ((bits >> 14) & 0x3FFF) + 1
        return (w, h) if w > 0 and h > 0 else None
    if chunk == b"VP8 ":
        if data[23:26] != b"\x9d\x01\x2a":
            return None
        w = int.from_bytes(data[26:28], "little") & 0x3FFF
        h = int.from_bytes(data[28:30], "little") & 0x3FFF
        return (w, h) if w > 0 and h > 0 else None
    return None


def dimensions_from_bytes(data: bytes) -> dict | None:
    """{"width", "height"} from image header bytes, or None when unreadable/unsupported."""
    try:
        if not data:
            return None
        fmt = sniff_image_format(data)
        dims: tuple[int, int] | None = None
        if fmt == "png":
            if len(data) >= 24 and data[12:16] == b"IHDR":
                dims = (int.from_bytes(data[16:20], "big"),
                        int.from_bytes(data[20:24], "big"))
        elif fmt == "gif":
            if len(data) >= 10:
                dims = (int.from_bytes(data[6:8], "little"),
                        int.from_bytes(data[8:10], "little"))
        elif fmt == "bmp":
            if len(data) >= 26:
                dib = int.from_bytes(data[14:18], "little")
                if dib >= 40:
                    w = int.from_bytes(data[18:22], "little", signed=True)
                    h = int.from_bytes(data[22:26], "little", signed=True)
                    dims = (abs(w), abs(h))
                elif dib == 12:
                    dims = (int.from_bytes(data[18:20], "little"),
                            int.from_bytes(data[20:22], "little"))
        elif fmt == "webp":
            dims = _webp_dimensions(data)
        elif fmt == "jpeg":
            dims = _jpeg_dimensions(data)
        if not dims:
            return None
        w, h = int(dims[0]), int(dims[1])
        if w <= 0 or h <= 0:
            return None
        return {"width": w, "height": h}
    except Exception:  # noqa: BLE001 — dimension parsing is best-effort metadata
        return None


def dimensions_from_path(path: str) -> dict | None:
    """{"width", "height"} for a local image path, or None when unreadable/unsupported."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(_MAX_DIM_SCAN_BYTES)
    except OSError:
        return None
    return dimensions_from_bytes(head)
