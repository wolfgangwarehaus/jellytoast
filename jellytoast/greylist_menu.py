"""The desktop menus' "Add to grey list" / "Remove from grey list" entry
(``greylist``). Like ``playlist_actions`` it acts on its own (``triggered``),
so the calling menu's ``chosen = menu.exec(...)`` needs no branch for it."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QWidget

from jellytoast import greylist


def add_grey_list_action(
    menu: QMenu, kind: str, item_id: str, name: str, *, host: QWidget
) -> QAction:
    """``kind``: ``track`` or ``album``."""
    listed = greylist.contains(kind, item_id)
    act = menu.addAction(
        QCoreApplication.translate("GreyList", "Remove from grey list")
        if listed
        else QCoreApplication.translate("GreyList", "Add to grey list")
    )

    def _toggle() -> None:
        from jellytoast.toast import show_toast

        greylist.put(kind, item_id, not listed, name)
        show_toast(host.window(), toast_text(not listed), bottom_margin=128)

    act.triggered.connect(_toggle)
    return act


def toast_text(on: bool) -> str:
    if on:
        return QCoreApplication.translate("GreyList", "Grey-listed. It won't come up in shuffles.")
    return QCoreApplication.translate("GreyList", "Off the grey list")
