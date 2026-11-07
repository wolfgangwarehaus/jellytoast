"""ASCII album art: a cover goes in, a picture made of coloured characters
comes out (prototype for the terminal look, docs/redesign/PLAN.md).

Settings → Display → Album art (``settings.ascii_art``) turns it on in both
front ends, ``JT_ASCII_ART=<style>`` overrides for a run: the art is made where
the shared image pipeline finishes a cover (``ui_helpers``), so every tile,
list row and Now Playing gets it and the result lives in the existing caches.
The raw source stays untouched, so turning it off brings the real art back.

The output is a plain QImage rather than text. A cover then needs no new
widget, delegate or QML item, and characters can be coloured per cell at no
cost to scrolling. Glyphs come from the bundled JetBrains Mono, drawn once
into an atlas per cell size, which is also what the matching compares against.

Styles:

* ``shape``: picks the printable ASCII glyph whose ink best fits the cell's
  light and dark areas, so edges follow the artwork. Dark background.
* ``tint``: ``shape`` over a dim copy of the cell's colour. Easiest to
  recognise.
* ``ramp``: the classic brightness ramp, for comparison.
* ``braille``: 2x4 dots per cell with ordered dithering.
* ``block``: half blocks, one colour above and one below. Sharpest, but it
  reads as pixel art rather than text.
* ``palette``: ``shape`` limited to the theme's base16 accents, so the art
  sits in the rice.
"""

from __future__ import annotations

import os
from typing import Optional, Sequence

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QImage, QPainter

STYLES = ("shape", "tint", "ramp", "braille", "block", "palette")

_ASCII = " " + "".join(chr(c) for c in range(33, 127))
_RAMP = " .:-=+*#%@"
_SUPERSAMPLE = 4
# JetBrains Mono: advance 0.6 em, line height 1.32 em — a real terminal cell.
_ADVANCE_EM = 0.6
_CELL_ASPECT = 2.2  # height / width
# The shape vector: a cell's (and a glyph's) light measured on this grid.
_SUB_X, _SUB_Y = 3, 5
# Below this a cover is too small to carry even the widest cells.
MIN_PX = 96
_BG = (0x1F, 0x17, 0x12)  # Autumn base00
# Autumn's non-background slots (base04..base0F).
AUTUMN = (
    "#b89e82", "#e8d6bd", "#f0e2cc", "#f8ecd8", "#d47a66", "#d9683a",
    "#e0a458", "#9fb88a", "#7aa39a", "#8fb0d8", "#b8a0e0", "#c98a7a",
)  # fmt: skip

_BAYER = (
    np.array(
        [
            [0, 32, 8, 40, 2, 34, 10, 42],
            [48, 16, 56, 24, 50, 18, 58, 26],
            [12, 44, 4, 36, 14, 46, 6, 38],
            [60, 28, 52, 20, 62, 30, 54, 22],
            [3, 35, 11, 43, 1, 33, 9, 41],
            [51, 19, 59, 27, 49, 17, 57, 25],
            [15, 47, 7, 39, 13, 45, 5, 37],
            [63, 31, 55, 23, 61, 29, 53, 21],
        ],
        dtype=np.float32,
    )
    + 0.5
) / 64.0

_font_family: Optional[str] = None
_atlases: dict = {}


def active_style() -> str:
    """The style in use: ``JT_ASCII_ART`` when set, else the setting ("" when
    off or unknown)."""
    style = os.environ.get("JT_ASCII_ART", "").strip().lower()
    if not style:
        try:
            from jellytoast.settings import get_settings

            style = (get_settings().ascii_art or "").strip().lower()
        except Exception:
            style = ""
    return style if style in STYLES else ""


def wanted() -> bool:
    """Cheap pre-check for the cover pipeline: is anything asking for art?
    (Doesn't import numpy or build anything.)"""
    if os.environ.get("JT_ASCII_ART"):
        return True
    try:
        from jellytoast.settings import get_settings

        return bool(get_settings().ascii_art)
    except Exception:
        return False


def cache_salt() -> str:
    """Goes in the pipeline's cache keys so art and real covers never mix.
    The art is drawn on the theme's colours, so the theme is part of it."""
    style = active_style()
    if not style:
        return ""
    preset = _active_preset()
    return f"|ascii={style}|{preset.name if preset else ''}"


def maybe_apply(img: QImage) -> QImage:
    """``img`` as ASCII art when the switch is on and it's big enough."""
    style = active_style()
    if not style or min(img.width(), img.height()) < MIN_PX:
        return img
    preset = _active_preset()
    if preset is None:
        return render(img, style=style)
    b16 = preset.base16
    return render(
        img,
        style=style,
        palette=[b16[f"base0{c}"] for c in "456789ABCDEF"],
        background=QColor(b16["base00"]).getRgb()[:3],
    )


def _active_preset():
    """The theme preset in use, or None on the built-in theme (Autumn colours
    stand in)."""
    try:
        from jellytoast.settings import get_settings
        from jellytoast.theme_presets import PRESET_BY_NAME

        s = get_settings()
        return PRESET_BY_NAME.get(s.last_preset_name) if s.theme_family else None
    except Exception:
        return None


def default_cols(px: int) -> int:
    """Characters across for a ``px`` cover: about 8 px per character, where
    the album is still recognisable and the type still reads as type."""
    return max(20, min(96, px // 8))


def render(
    src: QImage,
    px: Optional[int] = None,
    style: str = "shape",
    cols: Optional[int] = None,
    palette: Optional[Sequence[str]] = None,
    background: tuple = _BG,
) -> QImage:
    """``src`` drawn in characters, as a ``px`` square (default: its width)."""
    px = px or src.width()
    cols = cols or default_cols(px)
    rows = max(1, round(cols / _CELL_ASPECT))
    cw, ch = max(2, px // cols), max(2, px // rows)

    sub_x, sub_y = {"braille": (2, 4), "block": (1, 2)}.get(style, (_SUB_X, _SUB_Y))
    cells = _sample(src, cols, rows, sub_x, sub_y)
    luma = cells @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    luma = _levels(luma)
    mean = cells.mean(axis=(2, 3))
    bg_rgb = np.array(background, dtype=np.float32)
    bg = np.broadcast_to(bg_rgb, mean.shape)

    if style == "block":
        atlas = _block_atlas(cw, ch)
        index = np.ones((rows, cols), dtype=np.intp)
        fg, bg = cells[:, :, 0, 0], cells[:, :, 1, 0]
    elif style == "braille":
        atlas = _braille_atlas(cw, ch)
        index = _braille_index(luma**0.7)
        fg = _ink(mean, luma.mean(axis=(2, 3)), 0.30)
    elif style == "ramp":
        atlas = _glyph_atlas(_RAMP, cw, ch)
        steps = len(_RAMP) - 1
        index = np.clip(luma.mean(axis=(2, 3)) * steps + 0.5, 0, steps).astype(np.intp)
        fg = _ink(mean, luma.mean(axis=(2, 3)), 0.35)
    else:
        atlas = _glyph_atlas(_ASCII, cw, ch)
        index = _match_shapes(luma, _shape_vectors(atlas))
        fg = _ink(mean, luma.mean(axis=(2, 3)), 0.35)
        if style == "tint":
            bg = bg_rgb * 0.25 + mean * 0.5
        elif style == "palette":
            fg = _to_palette(mean, palette or AUTUMN)
    return _compose(atlas, index, fg, bg, px, cols, rows)


# ── sampling ────────────────────────────────────────────────────────────────


def _sample(src: QImage, cols: int, rows: int, sub_x: int, sub_y: int) -> np.ndarray:
    """The centre square of ``src`` as (rows, cols, sub_y, sub_x, rgb) floats."""
    w, h = cols * sub_x, rows * sub_y
    side = min(src.width(), src.height())
    square = src.copy((src.width() - side) // 2, (src.height() - side) // 2, side, side)
    small = square.scaled(
        w, h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation
    ).convertToFormat(QImage.Format.Format_RGB888)
    raw = np.frombuffer(small.constBits(), dtype=np.uint8).reshape(h, small.bytesPerLine())
    rgb = raw[:, : w * 3].reshape(h, w, 3).astype(np.float32)
    return rgb.reshape(rows, sub_y, cols, sub_x, 3).transpose(0, 2, 1, 3, 4)


def _levels(luma: np.ndarray) -> np.ndarray:
    """0..255 luma stretched to 0..1 between the cover's 2nd and 98th
    percentile, so a murky cover still uses every density of type."""
    low, high = np.percentile(luma, (2, 98))
    return np.clip((luma - low) / max(high - low, 1.0), 0.0, 1.0)


# ── glyph choice ────────────────────────────────────────────────────────────


def _shape_vectors(atlas: np.ndarray) -> np.ndarray:
    """Each glyph's ink on the sampling grid, scaled so the inkiest area of
    the whole set is 1: glyphs cover ~30 % of a cell at most, so raw coverage
    would map every bright cell to the densest few characters."""
    n, ch, cw = atlas.shape
    ys = np.minimum(np.arange(ch) * _SUB_Y // ch, _SUB_Y - 1)
    xs = np.minimum(np.arange(cw) * _SUB_X // cw, _SUB_X - 1)
    out = np.zeros((n, _SUB_Y, _SUB_X), dtype=np.float32)
    np.add.at(out, (slice(None), ys[:, None], xs[None, :]), atlas.astype(np.float32))
    counts = np.zeros((_SUB_Y, _SUB_X), dtype=np.float32)
    np.add.at(counts, (ys[:, None], xs[None, :]), 1.0)
    out /= counts
    return (out / max(out.max(), 1.0)).reshape(n, -1)


def _match_shapes(luma: np.ndarray, shapes: np.ndarray) -> np.ndarray:
    """The nearest glyph for each cell. Light within a cell is pushed apart
    first, so an edge through a cell picks a glyph with an edge in it instead
    of a mid-grey average."""
    rows, cols = luma.shape[:2]
    v = luma.reshape(rows * cols, -1)
    peak = np.maximum(v.max(axis=1, keepdims=True), 1e-3)
    v = (v / peak) ** 1.6 * peak
    d = ((v[:, None, :] - shapes[None, :, :]) ** 2).sum(axis=2)
    return d.argmin(axis=1).reshape(rows, cols)


def _braille_index(luma: np.ndarray) -> np.ndarray:
    """A dot pattern (0..255) per cell, thresholded against a Bayer matrix."""
    rows, cols = luma.shape[:2]
    yy = (np.arange(rows)[:, None, None, None] * 4 + np.arange(4)[None, None, :, None]) % 8
    xx = (np.arange(cols)[None, :, None, None] * 2 + np.arange(2)[None, None, None, :]) % 8
    on = luma > _BAYER[yy, xx]
    weights = 1 << np.arange(8).reshape(4, 2)
    return (on * weights).sum(axis=(2, 3)).astype(np.intp)


# ── colour ──────────────────────────────────────────────────────────────────


def _ink(mean: np.ndarray, level: np.ndarray, coverage: float) -> np.ndarray:
    """The colour to draw a cell's character in. Only part of a cell is ink,
    so its colour must be brighter than the cell's, or the art comes out dim
    and muddy. Saturation gets a push for the same reason."""
    grey = mean.mean(axis=2, keepdims=True)
    vivid = np.clip(grey + (mean - grey) * 1.3, 0.0, 255.0)
    peak = np.maximum(vivid.max(axis=2, keepdims=True), 1.0)
    lift = 1.0 + (255.0 / peak - 1.0) * (0.45 + coverage)
    lift = np.minimum(lift, 6.0)
    out = np.clip(vivid * lift, 0.0, 255.0)
    # Near-black cells stay quiet instead of being lifted into visible noise.
    return out * (0.35 + 0.65 * np.clip(level[..., None] * 3.0, 0.0, 1.0))


def _srgb_to_oklab(rgb: np.ndarray) -> np.ndarray:
    c = rgb / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    lms = lin @ np.array(
        [[0.4122, 0.5363, 0.0514], [0.2119, 0.6807, 0.1074], [0.0883, 0.2817, 0.6300]],
        dtype=np.float32,
    )
    lms = np.cbrt(lms)
    return lms @ np.array(
        [[0.2105, 0.7936, -0.0041], [1.9780, -2.4286, 0.4506], [0.0259, 0.7828, -0.8087]],
        dtype=np.float32,
    )


def _to_palette(mean: np.ndarray, palette: Sequence[str]) -> np.ndarray:
    """Each cell's colour snapped to the theme's nearest, in OKLab. Lightness
    counts for less than hue: the glyph's density already carries lightness,
    and hue is what keeps a red cover red once it's on the palette."""
    colours = np.array(
        [QColor(c).getRgb()[:3] for c in palette], dtype=np.float32
    )  # (n, 3)
    weight = np.array([0.35, 1.0, 1.0], dtype=np.float32)
    grey = mean.mean(axis=2, keepdims=True)
    vivid = np.clip(grey + (mean - grey) * 1.5, 0.0, 255.0)
    a = _srgb_to_oklab(vivid)[:, :, None, :] * weight
    b = _srgb_to_oklab(colours)[None, None, :, :] * weight
    return colours[((a - b) ** 2).sum(axis=3).argmin(axis=2)]


# ── atlases ─────────────────────────────────────────────────────────────────


def _family() -> str:
    global _font_family
    if _font_family is None:
        _font_family = "monospace"
        path = os.path.join(os.path.dirname(__file__), "assets", "fonts", "JetBrainsMono-Medium.ttf")
        fid = QFontDatabase.addApplicationFont(path)
        families = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
        if families:
            _font_family = families[0]
    return _font_family


def _gray_array(img: QImage, h: int) -> np.ndarray:
    raw = np.frombuffer(img.constBits(), dtype=np.uint8).reshape(h, img.bytesPerLine())
    return raw[:, : img.width()].copy()


def _glyph_atlas(chars: str, cw: int, ch: int) -> np.ndarray:
    """(n, ch, cw) uint8 ink coverage, one layer per character. Drawn at 4x
    and averaged down, unhinted, so glyphs hold their shape in small cells."""
    key = ("glyphs", chars, cw, ch)
    atlas = _atlases.get(key)
    if atlas is not None:
        return atlas
    ss = _SUPERSAMPLE
    font = QFont(_family())
    font.setPixelSize(max(4, round(ss * cw / _ADVANCE_EM)))
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    img = QImage(cw * ss, ch * ss, QImage.Format.Format_Grayscale8)
    atlas = np.zeros((len(chars), ch, cw), dtype=np.uint8)
    for i, c in enumerate(chars):
        img.fill(0)
        p = QPainter(img)
        p.setFont(font)
        p.setPen(QColor(255, 255, 255))
        p.drawText(QRectF(0, 0, cw * ss, ch * ss), Qt.AlignmentFlag.AlignCenter, c)
        p.end()
        big = _gray_array(img, ch * ss).astype(np.float32)
        atlas[i] = big.reshape(ch, ss, cw, ss).mean(axis=(1, 3)).astype(np.uint8)
    _atlases[key] = atlas
    return atlas


def _block_atlas(cw: int, ch: int) -> np.ndarray:
    """Layer 0 empty, layer 1 the upper half (``▀``)."""
    atlas = np.zeros((2, ch, cw), dtype=np.uint8)
    atlas[1, : ch // 2] = 255
    return atlas


def _braille_atlas(cw: int, ch: int) -> np.ndarray:
    """All 256 patterns of round dots, indexed by bit (row * 2 + column)."""
    key = ("braille", cw, ch)
    atlas = _atlases.get(key)
    if atlas is not None:
        return atlas
    ss = _SUPERSAMPLE
    dots = np.zeros((8, ch, cw), dtype=np.uint8)
    radius = min(cw / 2, ch / 4) * 0.36 * ss
    for bit in range(8):
        img = QImage(cw * ss, ch * ss, QImage.Format.Format_Grayscale8)
        img.fill(0)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255))
        centre = QPointF((bit % 2 + 0.5) * cw * ss / 2, (bit // 2 + 0.5) * ch * ss / 4)
        p.drawEllipse(centre, radius, radius)
        p.end()
        big = _gray_array(img, ch * ss).astype(np.float32)
        dots[bit] = big.reshape(ch, ss, cw, ss).mean(axis=(1, 3)).astype(np.uint8)
    atlas = np.zeros((256, ch, cw), dtype=np.uint8)
    for pattern in range(256):
        for bit in range(8):
            if pattern >> bit & 1:
                atlas[pattern] = np.maximum(atlas[pattern], dots[bit])
    _atlases[key] = atlas
    return atlas


# ── drawing ─────────────────────────────────────────────────────────────────


def _compose(
    atlas: np.ndarray,
    index: np.ndarray,
    fg: np.ndarray,
    bg: np.ndarray,
    px: int,
    cols: int,
    rows: int,
) -> QImage:
    """Lay the cells out over exactly ``px`` pixels. ``px`` rarely divides by
    the grid, so columns and rows take the slack a pixel at a time; a glyph
    never gets resampled and stays crisp, and there's no margin to fill."""
    ch, cw = atlas.shape[1:]
    row_of = np.arange(px) * rows // px
    col_of = np.arange(px) * cols // px
    dy = np.minimum(np.arange(px) - (row_of * px + rows - 1) // rows, ch - 1)
    dx = np.minimum(np.arange(px) - (col_of * px + cols - 1) // cols, cw - 1)
    ry, cx = row_of[:, None], col_of[None, :]
    alpha = atlas[index[ry, cx], dy[:, None], dx[None, :]][..., None].astype(np.float32) / 255.0
    out = bg[ry, cx] * (1.0 - alpha) + fg[ry, cx] * alpha
    rgb = np.clip(out + 0.5, 0, 255).astype(np.uint8)
    # QImage only borrows the buffer; copy() gives it its own.
    return QImage(rgb.tobytes(), px, px, px * 3, QImage.Format.Format_RGB888).copy()
