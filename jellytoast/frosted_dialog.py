"""Frosted, frameless dialog chrome — the app-styled replacement for native
system dialogs so in-app dialogs (cast-failed alerts, the AutoEQ import
paste-area, …) match the main window + settings/cast dialogs instead of
popping a near-black native box against a light theme.

:class:`FrostedDialog` is the reusable base: a titlebar (optional icon + title
+ ✕) over a rounded, blurred, status-aware body, with a ``content_layout`` that
callers fill with their own widgets. :class:`FrostedMessageDialog` is the thin
message-box subclass (see :func:`frosted_warning` / :func:`frosted_info`).

Mirrors ``CastDialog``'s scaffold: frameless everywhere EXCEPT KDE Wayland,
where it stays a decorated ``Window`` stripped by the app-wide KWin
``noborder`` rule (KWin drops the blur effect on undecorated windows, so the
decorated+noborder route is what keeps it frosted). Body colour is
status-aware (``body_color_tuple`` — glass when blur is verified, near-opaque
otherwise) so it is never see-through; compositor blur is applied once the
surface is mapped, matching the other frosted surfaces.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QCoreApplication, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from jellytoast.design_tokens import RADIUS_WINDOW, rad


class FrostedDialog(QDialog):
    """Reusable frameless, frosted dialog chrome.

    Provides the titlebar (optional icon + title + ✕), the rounded
    status-aware body paint, compositor blur, KWin-noborder handling, and
    Esc-to-dismiss. Subclasses (or callers) add their widgets to
    :attr:`content_layout`.
    """

    BODY_RADIUS = RADIUS_WINDOW

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        title: str = "",
        icon_name: str = "",
        min_width: int = 360,
    ) -> None:
        super().__init__(parent)
        from jellytoast.platform_compat import is_kde_wayland
        from jellytoast.ui_helpers import GLOBAL_STYLE, body_color_tuple

        # Frameless off KDE Wayland; on KDE the decorated window + the app-wide
        # KWin noborder rule keeps the blur effect (see module docstring).
        flags = Qt.WindowType.Window
        if not is_kde_wayland():
            flags |= Qt.WindowType.FramelessWindowHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setObjectName("jtFrostedDialog")
        self.setModal(True)
        self.setMinimumWidth(min_width)
        # Status-aware body: glass when blur is verified, near-opaque frosted
        # panel otherwise — never see-through. Shared with the main window +
        # the cast/settings dialogs via ui_helpers.body_color_tuple.
        self._dialog_body_color = body_color_tuple("dialog")
        self.setStyleSheet(GLOBAL_STYLE)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._build_titlebar(title, icon_name))

        # Transparent body host so the rounded paint shows through; callers
        # add their widgets to content_layout.
        body = QWidget()
        body.setStyleSheet("background: transparent;")
        self.content_layout = QVBoxLayout(body)
        self.content_layout.setContentsMargins(20, 4, 20, 18)
        self.content_layout.setSpacing(16)
        outer.addWidget(body, 1)

    def _build_titlebar(self, title: str, icon_name: str) -> QWidget:
        from jellytoast.design_tokens import TYPE_BODY, TYPE_CAPTION, TYPE_SUBHEAD, type_qss
        from jellytoast.ui_helpers import TEXT, TEXT_DIM, WASH_HOVER, hover_css

        tb = QWidget()
        tb.setFixedHeight(46)
        tb.setObjectName("jtFrostedTitle")
        tb.setStyleSheet(
            "QWidget#jtFrostedTitle { background: transparent; }"
            "QWidget#jtFrostedTitle QLabel { background: transparent; }"
        )
        h = QHBoxLayout(tb)
        h.setContentsMargins(20, 0, 8, 0)
        h.setSpacing(10)

        if icon_name:
            from jellytoast.icons import icon

            glyph = QLabel()
            glyph.setPixmap(icon(icon_name).pixmap(QSize(18, 18)))
            h.addWidget(glyph)

        from jellytoast import look

        term = look.terminal()
        lbl = QLabel(title.lower() if term else title)
        # Terminal look: the settings dialog's title bar — a lowercase name
        # at body size, an ``x`` close, a line under the bar (paintEvent).
        lbl.setStyleSheet(
            f"color: {TEXT}; {type_qss(TYPE_BODY if term else TYPE_SUBHEAD)}"
        )
        h.addWidget(lbl)
        h.addStretch(1)

        close_btn = QPushButton("x" if term else "✕")
        close_btn.setFixedSize(36, 28)
        close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        close_btn.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {TEXT_DIM}; "
            f"border: none; border-radius: {rad(6)}px; {type_qss(TYPE_CAPTION)} }}"
            f"QPushButton:hover {{ {hover_css(WASH_HOVER, TEXT)} }}"
        )
        close_btn.clicked.connect(self.reject)
        h.addWidget(close_btn)

        tb.mousePressEvent = self._titlebar_press
        self._titlebar = tb
        return tb

    def _titlebar_press(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            handle = self.windowHandle()
            if handle is not None:
                handle.startSystemMove()

    def keyPressEvent(self, e):
        # Esc dismisses; the frameless + WA_TranslucentBackground combo on KDE
        # Wayland doesn't reliably route the key to QDialog's default handler.
        if e.key() == Qt.Key.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(e)

    def showEvent(self, e):
        super().showEvent(e)
        from jellytoast import look

        if look.terminal():
            from jellytoast.settings_terminal import bracket_dialog_buttons

            bracket_dialog_buttons(self)
        # A word-wrapped message needs more height than the first layout
        # pass gave it at this width (DeviceBusyDialog's text was cut off
        # top and bottom): grow to the layout's height-for-width.
        lay = self.layout()
        if lay is not None and lay.hasHeightForWidth():
            need = lay.totalHeightForWidth(self.width())
            if need > self.height():
                self.resize(self.width(), need)
        QTimer.singleShot(0, self._apply_blur)

    def _apply_blur(self):
        from jellytoast import blur
        from jellytoast.theme import get_active_theme

        blur.apply(self, get_active_theme().blur, corner_radius=self.BODY_RADIUS)

    def paintEvent(self, e):
        from jellytoast import look

        if look.terminal():
            self._paint_terminal()
            return
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            # Source-replace clears the surface, then paint the rounded body so
            # the corners stay transparent for the compositor blur region.
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            p.fillRect(self.rect(), Qt.GlobalColor.transparent)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            path = QPainterPath()
            path.addRoundedRect(
                0.0,
                0.0,
                float(self.width()),
                float(self.height()),
                self.BODY_RADIUS,
                self.BODY_RADIUS,
            )
            p.setBrush(QColor(*self._dialog_body_color))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawPath(path)
        finally:
            p.end()


    def _paint_terminal(self) -> None:
        from jellytoast import kit

        kit.paint_block_window(self, getattr(self, "_titlebar", None))


class DialogButtons(QWidget):
    """A dialog's footer in the app's one order: Cancel, then the main
    action in accent, right-aligned — what FrostedConfirmDialog and the
    smart-playlist editor already do. QDialogButtonBox follows the desktop's
    order instead (KDE puts Save before Cancel), so dialogs disagreed (QA
    2026-10-26). Drop-in for the box: ``accepted`` / ``rejected`` and
    ``button(QDialogButtonBox.StandardButton.Save | Ok | Cancel)``."""

    accepted = Signal()
    rejected = Signal()

    def __init__(self, accept_text: str, cancel_text: str = "", parent=None):
        super().__init__(parent)
        from jellytoast.design_tokens import BTN_PRIMARY, button_qss
        from jellytoast.player_state import PlayerBus

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addStretch(1)
        self.cancel_button = QPushButton(
            cancel_text or QCoreApplication.translate("DialogButtons", "Cancel")
        )
        self.cancel_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_button.clicked.connect(self.rejected.emit)
        row.addWidget(self.cancel_button)
        self.accept_button = QPushButton(accept_text)
        self.accept_button.setObjectName("accent")
        # Per-widget too, like FrostedMessageDialog's OK: the #accent rule
        # alone loses to Breeze's native default-button paint.
        self.accept_button.setStyleSheet(button_qss(BTN_PRIMARY))
        self.accept_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.accept_button.setDefault(True)
        self.accept_button.clicked.connect(self.accepted.emit)
        row.addWidget(self.accept_button)
        from jellytoast import look

        if look.terminal():
            from jellytoast.settings_terminal import bracket

            bracket(self.cancel_button)
            bracket(self.accept_button)
        PlayerBus.get().theme_changed.connect(self._restamp)

    def _restamp(self, *_a) -> None:
        from jellytoast.design_tokens import BTN_PRIMARY, button_qss

        self.accept_button.setStyleSheet(button_qss(BTN_PRIMARY))

    def button(self, which):
        sb = QDialogButtonBox.StandardButton
        if which == sb.Cancel:
            return self.cancel_button
        if which in (sb.Save, sb.Ok, sb.Apply, sb.Yes):
            return self.accept_button
        return None


class FrostedMessageDialog(FrostedDialog):
    """A frameless, frosted alert with a titlebar (icon + title + ✕), a
    word-wrapped message, and one accent OK button. Use the module helpers
    (:func:`frosted_warning` / :func:`frosted_info`) for the common case."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        title: str = "",
        text: str = "",
        icon_name: str = "",
        ok_text: str = "OK",
    ) -> None:
        super().__init__(parent, title=title, icon_name=icon_name)
        from jellytoast.design_tokens import (
            BTN_PRIMARY,
            TYPE_BODY,
            button_qss,
            type_qss,
        )
        from jellytoast.ui_helpers import TEXT

        self._msg = QLabel(text)
        self._msg.setWordWrap(True)
        # Selectable so copy-paste-ready content (e.g. the Casting-page
        # firewall rule) can actually be copied out of the dialog.
        self._msg.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        self._msg.setStyleSheet(
            f"color: {TEXT}; {type_qss(TYPE_BODY)} background: transparent;"
        )
        self.content_layout.addWidget(self._msg)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        ok = QPushButton(ok_text)
        ok.setObjectName("accent")
        # Accent ALSO stamped per-widget — the #accent object-name rule alone
        # loses to KDE Breeze's native default-button paint (white fill +
        # invisible label in light themes) for the dialog's default button.
        ok.setStyleSheet(button_qss(BTN_PRIMARY))
        ok.setCursor(Qt.CursorShape.PointingHandCursor)
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        btn_row.addWidget(ok)
        self.content_layout.addLayout(btn_row)


class FrostedConfirmDialog(FrostedDialog):
    """A frameless, frosted Yes/No confirmation — the app-styled replacement
    for ``QMessageBox.question``. A word-wrapped message over a cancel
    (ghost) + confirm (accent) button pair. Use :func:`frosted_confirm`."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        title: str = "",
        text: str = "",
        icon_name: str = "",
        confirm_text: str = "OK",
        cancel_text: str = "Cancel",
        destructive: bool = False,
    ) -> None:
        super().__init__(parent, title=title, icon_name=icon_name)
        from jellytoast.design_tokens import (
            BTN_PRIMARY,
            TYPE_BODY,
            button_qss,
            type_qss,
        )
        from jellytoast.ui_helpers import TEXT

        self._msg = QLabel(text)
        self._msg.setWordWrap(True)
        self._msg.setStyleSheet(
            f"color: {TEXT}; {type_qss(TYPE_BODY)} background: transparent;"
        )
        self.content_layout.addWidget(self._msg)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel = QPushButton(cancel_text)
        cancel.setObjectName("ghost")
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.clicked.connect(self.reject)
        btn_row.addWidget(cancel)
        confirm = QPushButton(confirm_text)
        confirm.setObjectName("accent")
        # Accent ALSO stamped per-widget — see FrostedInfoDialog's OK button.
        confirm.setStyleSheet(button_qss(BTN_PRIMARY))
        confirm.setCursor(Qt.CursorShape.PointingHandCursor)
        confirm.clicked.connect(self.accept)
        btn_row.addWidget(confirm)
        # Safe default focus: a destructive action defaults to Cancel so a
        # stray Enter can't nuke anything; otherwise confirm is the default.
        (cancel if destructive else confirm).setDefault(True)
        self.content_layout.addLayout(btn_row)


class FrostedInputDialog(FrostedDialog):
    """A frameless, frosted one-line text prompt — the app-styled
    replacement for ``QInputDialog.getText``. Use :func:`frosted_text_input`."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        title: str = "",
        label: str = "",
        text: str = "",
        placeholder: str = "",
        icon_name: str = "",
        confirm_text: str = "OK",
        cancel_text: str = "Cancel",
    ) -> None:
        super().__init__(parent, title=title, icon_name=icon_name)
        from PySide6.QtWidgets import QLineEdit

        from jellytoast.design_tokens import BTN_PRIMARY, TYPE_BODY, button_qss, type_qss
        from jellytoast.ui_helpers import TEXT

        if label:
            lab = QLabel(label)
            lab.setWordWrap(True)
            lab.setStyleSheet(f"color: {TEXT}; {type_qss(TYPE_BODY)} background: transparent;")
            self.content_layout.addWidget(lab)
        self.edit = QLineEdit(text)
        self.edit.setPlaceholderText(placeholder)
        self.content_layout.addWidget(self.edit)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel = QPushButton(cancel_text)
        cancel.setObjectName("ghost")
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.clicked.connect(self.reject)
        btn_row.addWidget(cancel)
        self._confirm = QPushButton(confirm_text)
        self._confirm.setObjectName("accent")
        self._confirm.setStyleSheet(button_qss(BTN_PRIMARY))
        self._confirm.setCursor(Qt.CursorShape.PointingHandCursor)
        self._confirm.setDefault(True)
        self._confirm.clicked.connect(self.accept)
        btn_row.addWidget(self._confirm)
        self.content_layout.addLayout(btn_row)
        # Nothing to confirm until there's text.
        self.edit.textChanged.connect(lambda t: self._confirm.setEnabled(bool(t.strip())))
        self._confirm.setEnabled(bool(text.strip()))
        self.edit.setFocus()

    def value(self) -> str:
        return self.edit.text().strip()


def frosted_text_input(
    parent: Optional[QWidget],
    title: str,
    label: str = "",
    *,
    text: str = "",
    placeholder: str = "",
    icon_name: str = "",
    confirm_text: str = "OK",
    cancel_text: str = "Cancel",
) -> Optional[str]:
    """Ask for one line of text in the app's frosted chrome; return the
    stripped text, or ``None`` if cancelled."""
    dlg = FrostedInputDialog(
        parent,
        title=title,
        label=label,
        text=text,
        placeholder=placeholder,
        icon_name=icon_name,
        confirm_text=confirm_text,
        cancel_text=cancel_text,
    )
    return dlg.value() if dlg.exec() == QDialog.DialogCode.Accepted else None


def frosted_warning(
    parent: Optional[QWidget],
    title: str,
    text: str,
    *,
    icon_name: str = "info",
    ok_text: str = "OK",
) -> None:
    """Show an app-styled (frosted, frameless) alert and block until dismissed
    — the drop-in for ``QMessageBox.warning`` where matching the app chrome
    matters."""
    FrostedMessageDialog(
        parent, title=title, text=text, icon_name=icon_name, ok_text=ok_text
    ).exec()


# Alias — same surface, different intent at the call site.
frosted_info = frosted_warning


def frosted_confirm(
    parent: Optional[QWidget],
    title: str,
    text: str,
    *,
    icon_name: str = "info",
    confirm_text: str = "OK",
    cancel_text: str = "Cancel",
    destructive: bool = False,
) -> bool:
    """Show an app-styled (frosted, frameless) Yes/No confirmation and block
    until dismissed; return ``True`` iff the user confirmed — the drop-in for
    ``QMessageBox.question`` where matching the app chrome matters. Set
    ``destructive`` for irreversible actions (defaults focus to Cancel)."""
    dlg = FrostedConfirmDialog(
        parent,
        title=title,
        text=text,
        icon_name=icon_name,
        confirm_text=confirm_text,
        cancel_text=cancel_text,
        destructive=destructive,
    )
    return dlg.exec() == QDialog.DialogCode.Accepted
