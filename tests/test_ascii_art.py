"""The ASCII album art engine and its switch in the cover pipeline."""

import pytest
from PySide6.QtGui import QColor, QImage

np = pytest.importorskip("numpy")

from jellytoast import ascii_art, ui_helpers  # noqa: E402


def _cover(w=400, h=400):
    """Left half red, right half black."""
    img = QImage(w, h, QImage.Format.Format_RGB32)
    img.fill(QColor("black"))
    for y in range(h):
        for x in range(w // 2):
            img.setPixelColor(x, y, QColor(220, 30, 30))
    return img


@pytest.mark.parametrize("style", ascii_art.STYLES)
@pytest.mark.parametrize("px", [96, 132, 336, 401, 1024])
def test_fills_exactly_the_size_asked(qapp, style, px):
    art = ascii_art.render(_cover(), px=px, style=style)
    assert (art.width(), art.height()) == (px, px)


def test_keeps_the_covers_colour_where_it_was(qapp):
    art = ascii_art.render(_cover(), px=400, style="shape")
    reds = [art.pixelColor(x, y).red() for y in range(0, 400, 3) for x in range(0, 180, 3)]
    rights = [art.pixelColor(x, y).red() for y in range(0, 400, 3) for x in range(220, 400, 3)]
    assert max(reds) > 200
    assert max(rights) < 60


def test_palette_style_only_inks_in_the_palette(qapp):
    palette = ["#ff0000", "#00ff00"]
    art = ascii_art.render(_cover(), px=400, style="palette", palette=palette, background=(0, 0, 0))
    pixels = [art.pixelColor(x, y) for y in range(0, 400, 2) for x in range(0, 200, 2)]
    assert max(c.red() for c in pixels) > 150
    assert max(c.green() for c in pixels) == 0


def test_non_square_cover_is_centre_cropped(qapp):
    art = ascii_art.render(_cover(800, 400), px=200, style="block")
    assert art.width() == art.height() == 200


def test_off_by_default(qapp, monkeypatch):
    monkeypatch.delenv("JT_ASCII_ART", raising=False)
    img = _cover()
    assert ui_helpers._ascii_art_if_on(img) is img
    assert ui_helpers._image_cache_key("a", 10, 10, 0) == "a|10x10|r=0"


def test_on_changes_the_image_and_the_cache_key(qapp, monkeypatch):
    monkeypatch.setenv("JT_ASCII_ART", "tint")
    img = _cover()
    assert ui_helpers._ascii_art_if_on(img) is not img
    assert "|ascii=tint|" in ui_helpers._image_cache_key("a", 10, 10, 0)


def test_small_and_unknown_are_left_alone(qapp, monkeypatch):
    monkeypatch.setenv("JT_ASCII_ART", "tint")
    tiny = _cover(64, 64)
    assert ascii_art.maybe_apply(tiny) is tiny
    monkeypatch.setenv("JT_ASCII_ART", "nonsense")
    img = _cover()
    assert ascii_art.maybe_apply(img) is img
    assert ascii_art.cache_salt() == ""


def test_the_setting_turns_it_on_and_the_env_wins(qapp, monkeypatch, isolated_settings):
    from jellytoast.settings import get_settings

    monkeypatch.delenv("JT_ASCII_ART", raising=False)
    s = get_settings()
    assert s.ascii_art == ""
    assert ascii_art.active_style() == ""
    s.ascii_art = "block"
    assert ascii_art.active_style() == "block"
    assert "|ascii=block|" in ui_helpers._image_cache_key("a", 10, 10, 0)
    monkeypatch.setenv("JT_ASCII_ART", "braille")
    assert ascii_art.active_style() == "braille"
    s.ascii_art = ""
