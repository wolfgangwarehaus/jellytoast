"""The sign-in page stays readable: in a short window, and after a theme change."""

from PySide6.QtWidgets import QLabel

from jellytoast import ui_helpers
from jellytoast.login_view import LoginView
from jellytoast.player_state import PlayerBus


def test_a_short_window_scrolls_and_keeps_the_fields_whole(qapp, isolated_settings):
    view = LoginView()
    view.resize(720, 400)
    view.show()
    qapp.processEvents()
    assert view.height() == 400
    for field in (view._server_field, view._username_field, view._password_field):
        assert field.height() >= field.sizeHint().height()
    assert view._scroll.verticalScrollBar().maximum() > 0
    view.hide()


def test_a_theme_change_recolours_the_text(qapp, isolated_settings, monkeypatch):
    view = LoginView()
    for name in ("TEXT", "TEXT_DIM", "TEXT_FAINT"):
        monkeypatch.setattr(ui_helpers, name, "#123456")
    PlayerBus.get().theme_changed.emit()
    labels = [w for w in view._card.findChildren(QLabel) if w is not view._error_label]
    assert len(labels) >= 6
    for w in [*labels, view._server_field, view._demo_btn, view._alt_urls_btn]:
        assert "#123456" in w.styleSheet(), w.text()
