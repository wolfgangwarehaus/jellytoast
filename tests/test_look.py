"""The terminal look's ground (docs/redesign/PLAN.md, phase 0): the switch,
the tokens it changes, the Autumn / Paper presets, the bundled font, and
the kit — desktop widgets and their QML twins — in the gallery."""

from __future__ import annotations

import pytest


def test_switch_reads_the_env(monkeypatch):
    from jellytoast import look

    monkeypatch.setenv("JT_LOOK", "classic")  # terminal is the default now
    assert not look.terminal()
    assert look.font_families()[0] == "Inter"
    monkeypatch.setenv("JT_LOOK", "terminal")
    assert look.terminal()
    assert look.font_families()[0] == "JetBrains Mono"


def test_terminal_look_is_square_with_its_own_scale(monkeypatch):
    from jellytoast import design_tokens as dt

    monkeypatch.setenv("JT_LOOK", "terminal")
    assert dt._load_square_corners() is True
    tiers = {t.name: t for t in dt._make_type_tokens()}
    # Two sizes only: text 13, small 11.
    assert {t.size_px for t in tiers.values()} == {13, 11}
    assert tiers["display"].weight == 600
    assert tiers["body"].size_px == 13 and tiers["micro"].lowercase and not tiers["micro"].uppercase
    monkeypatch.setenv("JT_LOOK", "classic")
    classic = {t.name: t for t in dt._make_type_tokens()}
    assert classic["display"].size_px == 22  # main's scale untouched


def test_font_stack_follows_the_look(monkeypatch, isolated_settings):
    from jellytoast import ui_helpers as u

    monkeypatch.setenv("JT_LOOK", "terminal")
    assert u._ui_font_family_stack().startswith("'JetBrains Mono'")
    monkeypatch.setenv("JT_LOOK", "classic")
    assert u._ui_font_family_stack().startswith("'Inter'")


def test_second_accent_is_a_registered_token():
    from jellytoast import color_tokens as ct
    from jellytoast import ui_helpers as u
    from jellytoast.theme import FROSTED_DARK, FROSTED_LIGHT
    from jellytoast.theme_presets import EMITTED_TOKENS, PRESET_PALETTES

    assert ct.TOKENS["SECOND"].default == FROSTED_DARK.second
    assert FROSTED_LIGHT.second != FROSTED_DARK.second
    assert isinstance(u.SECOND, str) and u.SECOND.startswith("#")
    assert "SECOND" in EMITTED_TOKENS
    for name, pal in PRESET_PALETTES:
        assert pal["tokens"]["SECOND"].startswith("#"), name
    assert "SECOND" in u._PROPAGATED_TOKENS


def test_autumn_is_the_first_family_with_a_paper_twin():
    from jellytoast.theme_presets import FAMILY_ORDER, PRESET_BY_NAME, THEME_FAMILIES

    fam = THEME_FAMILIES["autumn"]
    assert fam.dark.name == "jellytoast Autumn" and fam.light.name == "jellytoast Paper"
    assert fam.has_both and FAMILY_ORDER[0] == "autumn"
    assert PRESET_BY_NAME["jellytoast Autumn"].base16["base09"] == "#d9683a"
    assert PRESET_BY_NAME["jellytoast Paper"].variant == "light"


def test_bundled_fonts_register(qapp):
    from PySide6.QtGui import QFontDatabase

    from jellytoast import boot_env

    assert boot_env.register_bundled_fonts() >= 3
    assert "JetBrains Mono" in QFontDatabase.families()


def test_desktop_kit_builds_and_paints(qapp, monkeypatch):
    from PySide6.QtGui import QImage

    from jellytoast import kit
    from jellytoast.gallery import GalleryWindow

    monkeypatch.setenv("JT_LOOK", "terminal")
    panel = kit.TitledPanel("now playing")
    assert panel._title_text() == "┤ now playing ├"
    meter = kit.BlockMeter(0.5, 40, interactive=True)
    meter.resize(400, 10)
    got = []
    meter.picked.connect(got.append)
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    meter.mousePressEvent(QMouseEvent(
        QMouseEvent.Type.MouseButtonPress, QPointF(100, 5), Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
    ))
    assert got and abs(got[0] - 0.25) < 0.01
    strip = kit.StatusStrip()
    strip.set(mode="OFF", playback="PAUSE", crumb="albums", readout="piserver")
    transport = kit.TransportRow()
    hits = []
    transport.play_pause.connect(lambda: hits.append(1))
    transport.play.click()
    assert hits == [1]
    gallery = GalleryWindow()
    gallery.resize(1280, 800)
    img = gallery.grab().toImage()
    assert img.width() == 1280 and img.format() != QImage.Format.Format_Invalid
    gallery.deleteLater()


def test_qml_kit_gallery_loads(quick):
    """Every QML part instantiates in the live engine (the same context the
    app runs with) and the gallery's meter answers a tap."""
    from PySide6.QtCore import QObject, QUrl
    from PySide6.QtQml import QQmlComponent

    from jellytoast.quick import QML_DIR

    comp = QQmlComponent(quick.engine, QUrl.fromLocalFile(str(QML_DIR / "Gallery.qml")))
    assert not comp.isError(), [e.toString() for e in comp.errors()]
    win = comp.create()
    assert win is not None
    try:
        meter = win.findChild(QObject, "galleryMeter")
        assert meter is not None
        assert meter.property("lit") == 18  # 0.5 of 36 segments
        assert win.findChild(QObject, "transportPlay") is not None
        assert win.findChild(QObject, "stripMode") is not None
    finally:
        win.close()
        win.deleteLater()


@pytest.mark.parametrize("name", ["Panel", "SquareButton", "PromptBar", "BlockMeter", "TransportRow", "StatusStrip", "FetchBlock", "Cava", "Gallery"])
def test_every_qml_part_exists(name):
    from jellytoast.quick import QML_DIR

    assert (QML_DIR / f"{name}.qml").is_file()


def test_desktop_chrome_lays_the_window_out_as_blocks(qapp, monkeypatch, isolated_settings):
    """terminal_chrome.install on a stand-in window: the rows route to the
    window's navigation, the section syncs the content block's title and
    the strip, playback drives the badge, and the nav folds when narrow."""
    from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

    from jellytoast import terminal_chrome
    from jellytoast.player_state import PlayerBus

    monkeypatch.setenv("JT_LOOK", "terminal")

    class Win(QWidget):
        def __init__(self):
            super().__init__()
            self._chrome_layout = QVBoxLayout(self)
            self.top_bar = QWidget()
            self.content_stack = QStackedWidget()
            self.albums = QWidget()
            self.songs = QWidget()
            self.content_stack.addWidget(self.albums)
            self.content_stack.addWidget(self.songs)
            self.np_bar = QWidget()
            for w in (self.top_bar, self.content_stack, self.np_bar):
                self._chrome_layout.addWidget(w)
            self.np_page = None
            self.bus = PlayerBus.get()
            self.calls = []

        def _tab_for_surface(self, w):
            return {self.albums: "Albums", self.songs: "Songs"}.get(w, "")

        def _on_tab_requested(self, idx, label):
            self.calls.append(("tab", label))

        def _on_nav_requested(self, action):
            self.calls.append(("nav", action))

    win = Win()
    win.resize(1280, 800)
    chrome = terminal_chrome.install(win)
    assert win._terminal_chrome is chrome
    assert set(chrome.rows) == {s[2] for s in terminal_chrome.SECTIONS}
    chrome.rows["Songs"].click()
    chrome.rows["home"].click()
    assert win.calls == [("tab", "Songs"), ("nav", "home")]
    win.content_stack.setCurrentWidget(win.songs)
    assert chrome.content.title() == ""  # no labels on the blocks (august)
    assert chrome._prompt_path == "songs"  # the path itself sits in the top bar's picker
    assert chrome.rows["Songs"].active and not chrome.rows["Albums"].active
    # The server facts follow a sign-in (they stayed "—" until a restart).
    assert [v.text() for _k, v in chrome.facts._labels] == ["—", "jellyfin", "—"]
    isolated_settings.server_url = "http://music.test:8096"
    isolated_settings.username = "ana"
    win.content_stack.setCurrentWidget(win.albums)
    assert [v.text() for _k, v in chrome.facts._labels] == ["music.test", "jellyfin", "ana"]
    win.content_stack.setCurrentWidget(win.songs)
    from jellytoast import ui_helpers as u

    assert f"background:transparent;color:{u.ACCENT}" in chrome.rows["Songs"].styleSheet()  # no box
    win.bus.playback_paused.emit()
    assert chrome._playback_state == "PAUSE"
    win.bus.playback_stopped.emit()
    assert chrome._playback_state == ""
    win.bus.offline_mode_changed.emit(True)
    assert chrome.mode == "OFF" and "off" in chrome.prompt.text()
    assert not hasattr(chrome, "strip")
    win.show()
    qapp.processEvents()
    assert chrome.nav.isVisible()
    win.resize(800, 600)
    qapp.processEvents()
    assert not chrome.nav.isVisible()
    win.close()
    win.deleteLater()


def test_desktop_chrome_key_chords(qapp, monkeypatch, isolated_settings):
    """`g` then a letter picks a section, `/` is search; neither fires while
    a text field has focus."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit, QStackedWidget, QVBoxLayout, QWidget

    from jellytoast import terminal_chrome
    from jellytoast.player_state import PlayerBus

    monkeypatch.setenv("JT_LOOK", "terminal")

    class Win(QWidget):
        def __init__(self):
            super().__init__()
            self._chrome_layout = QVBoxLayout(self)
            self.top_bar = QWidget()
            self.content_stack = QStackedWidget()
            self.content_stack.addWidget(QWidget())
            self.np_bar = QWidget()
            self.field = QLineEdit(self)
            for w in (self.top_bar, self.content_stack, self.np_bar, self.field):
                self._chrome_layout.addWidget(w)
            self.np_page = None
            self.bus = PlayerBus.get()
            self.calls = []

        def _tab_for_surface(self, w):
            return "Albums"

        def _on_tab_requested(self, idx, label):
            self.calls.append(("tab", label))

        def _on_nav_requested(self, action):
            self.calls.append(("nav", action))

    win = Win()
    win.resize(1280, 800)
    chrome = terminal_chrome.install(win)
    win.show()
    qapp.setActiveWindow(win)
    win.content_stack.setFocus()
    qapp.processEvents()
    QTest.keyClick(win.content_stack, Qt.Key.Key_G)
    assert chrome.mode == "g…"
    QTest.keyClick(win.content_stack, Qt.Key.Key_S)
    assert win.calls == [("tab", "Songs")] and chrome.mode == "NOR"
    QTest.keyClick(win.content_stack, Qt.Key.Key_Slash)
    assert win.calls[-1] == ("nav", "search")
    # Typing in a field is left alone.
    win.field.setFocus()
    qapp.processEvents()
    QTest.keyClick(win.field, Qt.Key.Key_G)
    QTest.keyClick(win.field, Qt.Key.Key_A)
    assert win.field.text() == "ga" and len(win.calls) == 2
    win.close()
    win.deleteLater()


def test_blocks_float_hide_dock_and_persist(qapp, monkeypatch, isolated_settings):
    from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

    from jellytoast import kit
    from jellytoast.blocks import DOCKED, FLOATING, HIDDEN, BlockHost, FloatingBlock
    from jellytoast.settings import get_settings

    monkeypatch.setenv("JT_LOOK", "terminal")
    host_w = QWidget()
    lay = QVBoxLayout(host_w)
    nav = kit.TitledPanel("nav")
    inner = QLabel("sections")
    nav.body.addWidget(inner)
    other = kit.TitledPanel("transport")
    lay.addWidget(nav)
    lay.addWidget(other)
    host_w.show()
    host = BlockHost()
    host.add("nav", nav, lay, 0)
    host.add("transport", other, lay, 1)
    assert host.state("nav") == DOCKED

    host.float("nav")
    assert host.state("nav") == FLOATING
    win = host._slots["nav"].window
    assert isinstance(win, FloatingBlock) and win.isVisible()
    assert inner.window() is win and not nav.isVisible()
    assert get_settings().block_layout["nav"]["state"] == FLOATING

    host.dock("nav")
    assert host.state("nav") == DOCKED and nav.isVisible()
    assert inner.window() is host_w and inner.parent() is nav.inner and host._slots["nav"].window is None
    assert len(get_settings().block_layout["nav"]["geom"]) == 4

    host.hide("transport")
    assert host.state("transport") == HIDDEN and not other.isVisible()
    assert get_settings().block_layout["transport"]["state"] == HIDDEN

    # A fresh host restores the saved arrangement.
    host2 = BlockHost()
    host2.add("nav", nav, lay, 0)
    host2.add("transport", other, lay, 1)
    host2.restore()
    assert host2.state("transport") == HIDDEN and host2.state("nav") == DOCKED
    host2.reset()
    assert other.isVisible() and get_settings().block_layout == {}
    host_w.close()


def test_block_presets_and_late_registration(qapp, monkeypatch, isolated_settings):
    from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

    from jellytoast import kit
    from jellytoast.blocks import DOCKED, FLOATING, HIDDEN, BlockHost
    from jellytoast.settings import get_settings

    monkeypatch.setenv("JT_LOOK", "terminal")
    host_w = QWidget()
    lay = QVBoxLayout(host_w)
    blocks = {}
    for name in ("nav", "transport", "now playing", "up next"):
        b = kit.TitledPanel(name)
        b.body.addWidget(QLabel(name))
        lay.addWidget(b)
        blocks[name] = b
    host_w.show()
    host = BlockHost()
    host.add("nav", blocks["nav"], lay, 0)
    host.add("transport", blocks["transport"], lay, 1)
    host.restore()
    # The Now Playing page's blocks arrive later and take the saved state.
    get_settings().block_layout = {"now playing": {"state": FLOATING, "geom": [10, 10, 300, 200]}}
    host.add("now playing", blocks["now playing"], lay, 2, 1)
    assert host.state("now playing") == FLOATING
    assert host._slots["now playing"].window.geometry().width() == 300
    host.add("up next", blocks["up next"], lay, 3, 1)
    host.apply_preset("Rice")
    assert host.state("nav") == HIDDEN and host.state("up next") == FLOATING
    assert host.state("transport") == DOCKED
    host.apply_preset("Everything")
    assert all(host.state(n) == DOCKED for n in host.names())
    host_w.close()


def test_blocks_move_between_named_positions(qapp, monkeypatch, isolated_settings):
    from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

    from jellytoast import kit
    from jellytoast.blocks import BlockHost
    from jellytoast.settings import get_settings

    monkeypatch.setenv("JT_LOOK", "terminal")
    host_w = QWidget()
    row = QHBoxLayout(host_w)
    nav = kit.TitledPanel("nav")
    nav.body.addWidget(QLabel("nav"))
    content = QLabel("content")
    row.addWidget(nav)
    row.addWidget(content, 1)
    host_w.show()
    host = BlockHost()
    host.add("nav", nav, row, 0, positions={"left": lambda: 0, "right": lambda: row.count()})
    assert host.position("nav") == "left" and row.indexOf(nav) == 0
    host.move("nav", "right")
    assert row.indexOf(nav) == 1 and host.position("nav") == "right"
    assert get_settings().block_layout["nav"]["pos"] == "right"
    # A new host reads the position back; reset sends it home.
    host2 = BlockHost()
    host2.add("nav", nav, row, 0, positions={"left": lambda: 0, "right": lambda: row.count()})
    host2.restore()
    assert host2.position("nav") == "right" and row.indexOf(nav) == 1
    host2.reset()
    assert row.indexOf(nav) == 0 and host2.position("nav") == "left"
    host_w.close()


def test_the_look_is_a_setting_the_env_overrides(monkeypatch, isolated_settings):
    from jellytoast import look
    from jellytoast.settings import get_settings

    monkeypatch.delenv("JT_LOOK", raising=False)
    look.reset_cache()
    # Terminal is the default look (august, 2026-11-08); Classic is the option.
    assert get_settings().look == "terminal" and look.terminal()
    get_settings().look = "classic"
    look.reset_cache()
    assert not look.terminal()
    get_settings().look = "terminal"
    look.reset_cache()
    assert look.terminal()
    monkeypatch.setenv("JT_LOOK", "classic")
    assert not look.terminal()  # the env wins either way
    monkeypatch.setenv("JT_LOOK", "terminal")
    get_settings().look = "classic"
    look.reset_cache()
    assert look.terminal()
    get_settings().look = "nonsense"
    assert get_settings().look == "terminal"
    look.reset_cache()


def test_terminal_top_bar_is_just_the_section_and_a_v(qapp, isolated_settings, monkeypatch):
    """No divider, no ``❯ ~/`` (august, 2026-11-07): back · fwd · home · albums v."""
    from jellytoast import look
    from jellytoast.top_bar import JtTopBar

    monkeypatch.setattr(look, "terminal", lambda: True)
    bar = JtTopBar()
    try:
        bar.show()
        qapp.processEvents()
        assert not bar._separator.isVisible()
        bar._separator.setVisible(True)  # compact mode toggles it
        assert not bar._separator.isVisible()
        fm = bar.view_btn.fontMetrics()
        assert bar.view_btn.sizeHint().width() == fm.horizontalAdvance("albums v") + 2 * bar.view_btn._PAD
    finally:
        bar.deleteLater()


def test_hover_is_accent_text_not_a_box(qapp, monkeypatch):
    """Terminal look: everything hovers the same way (august, 2026-11-07)."""
    from jellytoast import look
    from jellytoast import ui_helpers as u

    monkeypatch.setattr(look, "terminal", lambda: False)
    assert u.hover_css("#123") == "background: #123;"
    assert u.item_hover_css("#123", "#fff") == "background: #123; color: #fff;"

    monkeypatch.setattr(look, "terminal", lambda: True)
    assert u.hover_css("#123", "#fff") == f"color: {u.ACCENT};"
    assert u.item_hover_css("#123") == f"color: {u.ACCENT}; background: transparent;"
    assert "#123" not in u.hover_css("#123")


def _rendered(widget, hovered):
    from PySide6.QtCore import Qt

    widget.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, hovered)
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    return widget.grab().toImage()


def test_section_picker_hovers_with_accent_text_and_no_fill(qapp, isolated_settings, monkeypatch):
    from PySide6.QtGui import QColor

    from jellytoast import look
    from jellytoast import ui_helpers as u
    from jellytoast.top_bar import _PromptButton

    monkeypatch.setattr(look, "terminal", lambda: True)
    btn = _PromptButton("Albums")
    btn.resize(btn.sizeHint().width(), 34)
    img = _rendered(btn, True)
    colors = {img.pixelColor(x, y).name() for x in range(img.width()) for y in range(img.height())}
    assert QColor(u.ACCENT).name() in colors
    corner = img.pixelColor(0, 0)
    assert corner == _rendered(btn, False).pixelColor(0, 0)  # no box


def test_tile_play_overlay_is_text_sized_to_its_label(qapp, monkeypatch):
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QFontMetrics

    from jellytoast import library_grid as lg
    from jellytoast import look

    d = lg._TileDelegate("album")
    cell = QRect(0, 0, 200, 260)
    monkeypatch.setattr(look, "terminal", lambda: False)
    assert d.overlay_rect_for(cell).width() == d.OVERLAY_SIZE

    monkeypatch.setattr(look, "terminal", lambda: True)
    assert lg._tile_play_label() == "> play"
    term = d.overlay_rect_for(cell)
    assert term.width() >= QFontMetrics(lg._tile_play_font()).horizontalAdvance("> play")
    assert term.height() < d.OVERLAY_SIZE


def test_album_play_is_plain_text_under_the_terminal_look(qapp, monkeypatch):
    from types import SimpleNamespace

    from PySide6.QtWidgets import QPushButton

    from jellytoast import look
    from jellytoast import now_playing_page as npp

    monkeypatch.setattr(look, "terminal", lambda: True)
    btn = QPushButton(" Play")
    page = SimpleNamespace(_play_cta=btn, tr=lambda s: s)
    npp.NowPlayingPage._stamp_play_cta(page)
    assert btn.text() == "> play"
    assert btn.icon().isNull()
    assert "background:transparent" in btn.styleSheet()
    assert "border:0" in btn.styleSheet()


def test_flat_buttons_are_plain_text_in_every_state(qapp, monkeypatch):
    from jellytoast import look
    from jellytoast import ui_helpers as u

    qss = "QPushButton#ghost { background: red; border: 1px solid red; }"
    monkeypatch.setattr(look, "terminal", lambda: False)
    assert u.flat_buttons(qss) == qss

    monkeypatch.setattr(look, "terminal", lambda: True)
    flat = u.flat_buttons(qss)
    assert flat.startswith(qss)
    tail = flat[len(qss) :]
    assert "QPushButton#ghost:hover" in tail and "QPushButton#ghost:pressed" in tail
    assert "red" not in tail and "background:transparent" in tail


def test_terminal_icons_and_indicators_are_characters(qapp, monkeypatch, tmp_path):
    from PySide6.QtCore import QStandardPaths

    from jellytoast import icons, look
    from jellytoast import ui_helpers as u
    from jellytoast.glyphs import glyph

    assert glyph("info") == "?" and glyph("chevron_down") == "v"
    QStandardPaths.setTestModeEnabled(True)
    monkeypatch.setattr(look, "terminal", lambda: True)
    pix = icons._svg_pix("info", "#ffffff", 16)
    assert not pix.isNull() and pix.toImage().pixelColor(8, 8).isValid()
    arrow = icons.icon_svg_path("chevron_down", "#ffffff")
    assert arrow.endswith(".png")

    flat = u.flat_buttons("QCheckBox::indicator { width: 16px; }")
    assert "QCheckBox::indicator:checked" in flat and "QRadioButton::indicator" in flat
    assert ".png" in flat
    QStandardPaths.setTestModeEnabled(False)


def test_ascii_icons_read_rgba_theme_colours(qapp):
    """``rgba(...)`` text tokens came out black on the unchecked ``[ ]``."""
    from jellytoast import icons

    c = icons._qss_qcolor("rgba(255,255,255,0.5)")
    assert (c.red(), c.green(), c.blue()) == (255, 255, 255) and 120 <= c.alpha() <= 135
    assert icons._qss_qcolor("#967de1").name() == "#967de1"


def test_no_painter_hands_an_rgba_token_to_qcolor():
    """QColor("rgba(…)") is invalid and paints black: the Songs headings and
    the equalizer's grid were black on the dark themes."""
    import re
    from pathlib import Path

    import jellytoast
    from jellytoast import ui_helpers as u

    names = {n for n, v in vars(u).items() if n.isupper() and str(v).startswith("rgba")}
    names |= {n.lower() for n in names}
    assert "TEXT_DIM" in names
    pat = re.compile(r"QColor\(\s*(?:\w+\.)*_?(?:%s)\s*\)" % "|".join(sorted(names)))
    hits = [
        f"{p.name}: {m.group(0)}"
        for p in Path(jellytoast.__file__).parent.rglob("*.py")
        for m in pat.finditer(p.read_text(encoding="utf-8"))
    ]
    assert hits == []


def test_visualizer_captions_are_readable(qapp, monkeypatch):
    # The same mistake through a variable, which the check above can't see.
    from PySide6.QtGui import QImage, QPainter

    from jellytoast import ui_helpers as u
    from jellytoast.visualizer_widget import VisualizerWidget

    w = VisualizerWidget()
    w._cast_device = "Kitchen"
    for paint in (w._paint_pre_signal_caption, w._paint_cast_placeholder):
        img = QImage(400, 120, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0xFF000000)
        p = QPainter(img)
        paint(p, 400, 120, "rgba(255, 255, 255, 0.6)")
        p.end()
        lit = max(img.pixelColor(x, y).lightness() for y in range(60, 90) for x in range(400))
        assert lit > 80, paint.__name__
    assert u.TEXT_DIM.startswith("rgba")


def test_a_meters_track_shows_on_light_and_dark(monkeypatch):
    from jellytoast import kit
    from jellytoast import ui_helpers as u

    for bg, border in (("#e9e9eb", "rgba(0, 0, 0, 0.09)"), ("#1b1b1b", "rgba(255, 255, 255, 0.09)")):
        monkeypatch.setattr(u, "BG", bg)
        monkeypatch.setattr(u, "BORDER", border)
        ground, line, track = kit._qc(bg), kit.line_color(), kit.track_color()
        assert abs(track.lightness() - ground.lightness()) > abs(line.lightness() - ground.lightness())


def test_system_is_a_third_look(monkeypatch, isolated_settings):
    """``system``: the platform's own look — a setting like the others, and
    ``JT_LOOK=system``; it is neither the terminal look nor a font of ours."""
    from jellytoast import look
    from jellytoast.settings import get_settings

    assert ("system", "System") in look.LOOKS
    assert "system" not in dict(look.DESKTOP_LOOKS)  # the desktop window has none
    monkeypatch.delenv("JT_LOOK", raising=False)
    get_settings().look = "system"
    look.reset_cache()
    assert get_settings().look == "system"
    assert look.name() == "system" and look.system() and not look.terminal()
    monkeypatch.setenv("JT_LOOK", "terminal")
    assert look.name() == "terminal" and not look.system()  # the env still wins
    monkeypatch.setenv("JT_LOOK", "system")
    get_settings().look = "classic"
    look.reset_cache()
    assert look.system() and not look.terminal()
    monkeypatch.setenv("JT_LOOK", "nonsense")
    assert look.name() == "classic"
    look.reset_cache()


def test_system_roles_come_from_the_platform_palette(qapp):
    """The system look's colours: the palette's ground, text and highlight,
    with the steps between mixed from them — readable on a light palette
    and a dark one."""
    from PySide6.QtGui import QColor, QPalette

    from jellytoast.quick.theme import system_roles
    from jellytoast.theme_presets import contrast_ratio

    for window, ink, highlight in (("#fcfcfc", "#232629", "#3daee9"), ("#202326", "#fcfcfc", "#3daee9")):
        pal = QPalette()
        pal.setColor(QPalette.ColorRole.Window, QColor(window))
        pal.setColor(QPalette.ColorRole.WindowText, QColor(ink))
        pal.setColor(QPalette.ColorRole.Highlight, QColor(highlight))
        pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
        roles = system_roles(pal)
        assert roles["background"].name() == window
        assert roles["text"].name() == ink
        assert roles["accent"].name() == highlight
        for key in ("text", "textDim", "textFaint"):
            assert contrast_ratio(roles[key].name(), window) >= 4.5, (window, key)
        assert all(c.alpha() == 255 for c in roles.values())  # solid, every one
        assert contrast_ratio(roles["onAccent"].name(), highlight) >= 4.5
        assert roles["line"].name() not in (window, ink) and roles["panel"].name() != ink


def test_system_look_keeps_a_platform_style_it_can_load(monkeypatch):
    """Basic is forced, except under the system look when the environment
    names a Controls style this Qt can import."""
    from jellytoast import quick

    monkeypatch.setenv("QT_QUICK_CONTROLS_STYLE", "Fusion")
    monkeypatch.setenv("JT_LOOK", "classic")
    assert quick._controls_style() == "Basic"
    monkeypatch.setenv("JT_LOOK", "system")
    assert quick._controls_style() == ""  # left to the environment
    monkeypatch.setenv("QT_QUICK_CONTROLS_STYLE", "org.example.not.installed")
    assert quick._controls_style() == "Basic"  # can't load: don't fail the UI
    monkeypatch.delenv("QT_QUICK_CONTROLS_STYLE")
    assert quick._controls_style() == "Basic"


def test_faint_text_is_a_solid_colour_that_reads():
    """TEXT_FAINT is real text (format lines, hints, empty meter steps):
    solid, and 4.5:1 on every preset's ground (PLAN.md §2: base03 lifted)."""
    from jellytoast.theme_presets import (
        BUILTIN_PRESETS,
        _base16_to_palette,
        contrast_ratio,
        faint_text,
    )

    for p in BUILTIN_PRESETS:
        token = _base16_to_palette(p)["tokens"]["TEXT_FAINT"]
        assert token.startswith("rgba(") and token.endswith(",1.0)"), (p.name, token)
        faint = faint_text(p.base16)
        assert contrast_ratio(faint, p.base16["base00"]) >= 4.5, (p.name, faint)
        # still the quiet one: never louder than the text itself
        assert contrast_ratio(faint, p.base16["base00"]) <= contrast_ratio(p.base16["base05"], p.base16["base00"])


def test_kit_square_button_is_bracketed_under_the_look(qapp, monkeypatch):
    from jellytoast import kit, look

    monkeypatch.setattr(look, "terminal", lambda: True)
    assert kit.SquareButton("play", "play", filled=True).text() == "[ > play ]"
    assert kit.SquareButton("more", ghost=True).text() == "[ more ]"
    assert kit.SquareButton(icon_name="download").text() == "[ dl ]"
    row = kit.TransportRow()  # the transport's words stay bare (PLAN.md §6h)
    assert row.prev.text() == "|<"
    monkeypatch.setattr(look, "terminal", lambda: False)
    assert kit.SquareButton("play", "play").text() == "play"
