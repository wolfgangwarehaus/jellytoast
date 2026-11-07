"""Settings opened from a narrow window (august, 2026-10-26): at 360 px,
Playback, Display, Hotkeys and Casting were wider than the dialog and
scrolled sideways (the EQ, a long button label, fixed combo widths,
one-line labels). Every page must fit its viewport with no horizontal
scroll; the desktop dialog keeps its full layout."""

import pytest
from PySide6.QtWidgets import QScrollArea

from jellytoast import responsive


def _page_scroll(dlg):
    areas = [
        s
        for s in dlg.findChildren(QScrollArea)
        if s.isVisible() and s.widget() is not None and s.widget().isVisible()
    ]
    return max(areas, key=lambda s: s.widget().height()) if areas else None


@pytest.fixture
def narrow_dialog(qapp, isolated_settings, monkeypatch):
    monkeypatch.setattr(responsive, "is_compact", lambda: True)
    monkeypatch.setattr("jellytoast.platform_compat.is_mobile_shell", lambda: True)
    from jellytoast.settings_dialog import SettingsDialog

    dlg = SettingsDialog()
    dlg.resize(360, 720)
    dlg.show()
    yield dlg
    dlg.close()
    dlg.deleteLater()


def test_every_settings_page_fits_360px(qapp, narrow_dialog):
    dlg = narrow_dialog
    too_wide = {}
    for i in range(dlg.nav.count()):
        dlg.nav.setCurrentRow(i)
        for _ in range(3):
            qapp.processEvents()
        area = _page_scroll(dlg)
        if area is None:
            continue
        over = area.horizontalScrollBar().maximum()
        if over > 0:
            too_wide[dlg.nav.item(i).text()] = over
    assert not too_wide, f"pages scroll sideways at 360 px: {too_wide}"


def test_narrow_settings_uses_the_short_bit_perfect_label(qapp, narrow_dialog):
    dlg = narrow_dialog
    dlg.nav.setCurrentRow(1)  # Playback
    btn = getattr(dlg, "_pw_install_btn", None)
    if btn is None:
        pytest.skip("no PipeWire bit-perfect row on this platform")
    assert "PipeWire" not in btn.text()


def test_narrow_main_window_on_a_desktop_opens_settings_normally(qapp, isolated_settings, monkeypatch):
    """A main window under 720 px used to open Settings filling the screen."""
    monkeypatch.setattr(responsive, "is_compact", lambda: True)
    monkeypatch.setattr("jellytoast.platform_compat.is_mobile_shell", lambda: False)
    monkeypatch.setattr("jellytoast.settings_dialog.SettingsDialog._MIN_DESKTOP_SCREEN_W", 0)
    from jellytoast.settings_dialog import SettingsDialog

    dlg = SettingsDialog()
    try:
        assert not dlg._compact
        assert not dlg.nav.isHidden()
        w, h = dlg._adaptive_dialog_size()
        assert (dlg.width(), dlg.height()) == (w, h)
        assert dlg.minimumWidth() == w and dlg.minimumHeight() < h
        assert dlg.maximumWidth() > w and dlg.maximumHeight() > h
    finally:
        dlg.deleteLater()


def test_settings_corner_starts_a_system_resize(qapp, isolated_settings, monkeypatch):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent, QWindow

    from jellytoast.settings_dialog import SettingsDialog

    dlg = SettingsDialog()
    dlg.show()
    qapp.processEvents()
    edges = []
    monkeypatch.setattr(dlg, "isActiveWindow", lambda: True)
    monkeypatch.setattr(QWindow, "startSystemResize", lambda self, e: edges.append(e) or True)
    try:
        corner = dlg.mapToGlobal(dlg.rect().bottomRight())
        press = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            QPointF(0, 0),
            QPointF(corner),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        assert dlg._resize_filter.eventFilter(dlg, press) is True
        assert edges == [Qt.Edge.RightEdge | Qt.Edge.BottomEdge]
    finally:
        dlg.close()
        dlg.deleteLater()
