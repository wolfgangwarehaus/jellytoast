"""Native sign-in surface — boot-time authentication entry point.

A centered card with server URL / username / password fields and a
Sign In button. On submit it hands them to ``server_connect.sign_in`` via
``run_async`` (address clean-up, server-kind detection, authentication —
the path the Qt Quick sign-in shares) and emits ``signed_in`` on success. Jellyfin servers
also offer Quick Connect: show a code, the user approves it from a
device that's already signed in, no password typed here. The host shows
this view in the content stack whenever the API isn't authenticated;
on success the host swaps to the user's home destination."""

import time

import requests
from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtGui import QKeyEvent, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from jellytoast import ui_helpers as _u
from jellytoast.async_io import run_async
from jellytoast.demo_servers import demo_for_kind
from jellytoast.design_tokens import (
    RADIUS_WINDOW,
    SPACE_LG,
    SPACE_MD,
    SPACE_SM,
    SPACE_XS,
    TYPE_BODY,
    TYPE_CAPTION,
    TYPE_DISPLAY,
    rad,
    type_qss,
)
from jellytoast.providers import get_provider, reset_provider
from jellytoast.selector import Selector, selector_qss
from jellytoast.settings import get_settings
from jellytoast.ui_helpers import (
    flat_buttons,
    ink_alpha,
    install_autofade_scrollbars,
)

CARD_WIDTH = 420
CARD_MIN_WIDTH = 280


class _QuickConnectOff(Exception):
    """The server is Jellyfin but Quick Connect is disabled on it."""


class _NotJellyfin(Exception):
    """Nothing Jellyfin answered at the URL."""



def _cc(text: str) -> str:
    from jellytoast.kit import chrome_case

    return chrome_case(text)

class _LoginCard(QFrame):
    """Login card whose body is painted in the same style the
    settings dialog uses for its window body: a rounded rect filled
    with the active theme's ``popup_paint_qcolor`` token (translucent
    on frosted themes, opaque on solid). No 1-px border — the border
    on top of a translucent fill reads as a hard chip against the
    blurred backdrop; the lifted fill alone is the separation. Same
    ``RADIUS_WINDOW`` corner radius the settings dialog uses, so the
    two surfaces feel like peers of one design language.

    Repaints itself on ``PlayerBus.theme_changed`` so an accent /
    theme swap re-pulls ``popup_paint_qcolor()`` and the card retints
    without rebuilding the LoginView.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        # WA_StyledBackground off so Qt's style engine doesn't paint
        # the QFrame's default background under us — we own the
        # whole surface.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        try:
            from jellytoast.player_state import PlayerBus

            PlayerBus.get().theme_changed.connect(self.update)
        except Exception:
            pass

    def paintEvent(self, _e):  # noqa: N802 — Qt naming
        from jellytoast import look
        from jellytoast.ui_helpers import popup_paint_qcolor

        if look.terminal():
            self._paint_terminal()
            return
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            path = QPainterPath()
            path.addRoundedRect(
                0.0,
                0.0,
                float(self.width()),
                float(self.height()),
                RADIUS_WINDOW,
                RADIUS_WINDOW,
            )
            p.setBrush(popup_paint_qcolor())
            p.setPen(Qt.PenStyle.NoPen)
            p.drawPath(path)
        finally:
            p.end()

    def _paint_terminal(self) -> None:
        """Terminal look: a block like every other — the panel fill, a 1 px
        bezel, and ``┤ sign in ├`` set into the top border, centred."""
        from PySide6.QtCore import QRect
        from PySide6.QtGui import QFontMetrics

        from jellytoast import kit
        from jellytoast import ui_helpers as _u

        p = QPainter(self)
        try:
            w, h = self.width(), self.height()
            p.fillRect(QRect(0, 0, w, h), kit.panel_fill())
            line = kit.bezel_color()
            for r in (QRect(0, 0, w, 1), QRect(0, h - 1, w, 1), QRect(0, 0, 1, h), QRect(w - 1, 0, 1, h)):
                p.fillRect(r, line)
            title = "\u2524 " + kit.chrome_case(self.tr("Sign in")) + " \u251c"
            fm = QFontMetrics(self.font())
            tw = fm.horizontalAdvance(title) + 12
            # Just inside the top line, centred — like a settings section.
            p.setPen(kit._qc(_u.TEXT_DIM))
            p.drawText(QRect((w - tw) // 2, 6, tw, fm.height()), Qt.AlignmentFlag.AlignCenter, title)
        finally:
            p.end()


# Shared line-edit QSS for the alternate-URL dialog rows — a trimmed
# version of LoginView._build_field's style (no focus/submit wiring).
# A function (not a module constant) so it re-reads the live ink/border
# tokens on each call and the rows can re-stamp on a theme flip.
def _dialog_field_qss() -> str:
    from jellytoast import look
    from jellytoast import ui_helpers as _u

    if look.terminal():
        return _terminal_field_qss(TYPE_CAPTION, "7px 10px")
    return f"""
        QLineEdit {{
            background: {ink_alpha(0.06)};
            color: {_u.TEXT};
            border: 1px solid {_u.BORDER};
            border-radius: {rad(6)}px;
            padding: 7px 10px;
            {type_qss(TYPE_CAPTION)}
        }}
        QLineEdit:focus {{ border-color: {ink_alpha(0.32)}; }}
    """


def _terminal_field_qss(tier, padding: str) -> str:
    """Terminal look: a square outlined field, no fill — the line goes to
    the accent on focus (settings and the phone use the same)."""
    from jellytoast import kit
    from jellytoast import ui_helpers as _u

    return f"""
        QLineEdit {{
            background: transparent;
            color: {_u.TEXT};
            border: 1px solid {kit.line_color().name()};
            border-radius: 0;
            padding: {padding};
            {type_qss(tier)}
            selection-background-color: {ink_alpha(0.20)};
        }}
        QLineEdit:focus {{ border-color: {_u.ACCENT}; }}
    """


class _UrlRow(QWidget):
    """One alternate-URL entry — a URL field, an optional label field,
    and a remove button. Owned by ``_AlternateUrlsDialog``."""

    def __init__(self, on_remove, url: str = "", label: str = "", parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACE_XS)

        self.url_edit = QLineEdit(url)
        self.url_edit.setPlaceholderText("http://alt.address:8096")
        self.url_edit.setStyleSheet(_dialog_field_qss())
        self.label_edit = QLineEdit(label)
        self.label_edit.setPlaceholderText(self.tr("Label (optional)"))
        self.label_edit.setMaximumWidth(150)
        self.label_edit.setStyleSheet(_dialog_field_qss())

        self._remove_btn = QPushButton("×")
        self._remove_btn.setFixedSize(28, 28)
        self._remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._remove_btn.setStyleSheet(self._remove_btn_qss())
        self._remove_btn.clicked.connect(lambda: on_remove(self))

        row.addWidget(self.url_edit, 1)
        row.addWidget(self.label_edit)
        row.addWidget(self._remove_btn)

    @staticmethod
    def _remove_btn_qss() -> str:
        from jellytoast import ui_helpers as _u

        return (
            f"QPushButton {{ background: transparent; border: none; "
            f"color: {_u.TEXT_DIM}; font-size: 18px; }} "
            f"QPushButton:hover {{ color: {_u.TEXT}; }}"
        )

    def reapply_theme(self) -> None:
        """Re-stamp the row's field + remove-button QSS on a theme flip."""
        self.url_edit.setStyleSheet(_dialog_field_qss())
        self.label_edit.setStyleSheet(_dialog_field_qss())
        self._remove_btn.setStyleSheet(self._remove_btn_qss())


class _AlternateUrlsDialog(QDialog):
    """Manage ``settings.server_hostnames`` — alternate addresses for
    the *same* account that the connectivity engine fails over to (in
    list order) when the primary URL goes unreachable."""

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self._settings = settings
        self.setWindowTitle(self.tr("Alternate server URLs"))
        self.setModal(True)
        self.setMinimumWidth(480)
        self.setStyleSheet(self._dialog_qss())

        outer = QVBoxLayout(self)
        outer.setContentsMargins(SPACE_LG, SPACE_LG, SPACE_LG, SPACE_LG)
        outer.setSpacing(SPACE_SM)

        self._intro = QLabel(
            self.tr(
                "Extra addresses for the same account — handy for a Tailscale "
                "name vs. a LAN IP. jellytoast probes these in order when the "
                "main Server URL stops responding, and switches back when it "
                "recovers."
            )
        )
        self._intro.setWordWrap(True)
        self._intro.setStyleSheet(f"color: {_u.TEXT_DIM}; {type_qss(TYPE_CAPTION)}")
        outer.addWidget(self._intro)
        outer.addSpacing(SPACE_XS)

        self._rows_box = QVBoxLayout()
        self._rows_box.setSpacing(SPACE_XS)
        outer.addLayout(self._rows_box)
        self._rows: list[_UrlRow] = []

        self._add_btn = QPushButton(self.tr("+ Add URL"))
        self._add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_btn.setStyleSheet(self._add_btn_qss())
        self._add_btn.clicked.connect(lambda: self._add_row())
        outer.addWidget(self._add_btn, 0, Qt.AlignmentFlag.AlignLeft)
        outer.addStretch(1)

        from jellytoast.frosted_dialog import DialogButtons

        # Cancel then Save, like every other dialog (not the desktop's order).
        buttons = DialogButtons(self.tr("Save"))
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

        for entry in self._settings.server_hostnames:
            self._add_row(entry.get("url", ""), entry.get("label", ""))

        # Live theme re-stamp — the dialog bg + intro/add-button + every
        # row's field/remove QSS bake ink at construction; an OS-driven
        # dark↔light flip while this (modal) dialog is open would leave
        # them in the old palette. Bound-method slot auto-disconnects on
        # dialog destroy.
        from jellytoast.player_state import PlayerBus

        PlayerBus.get().theme_changed.connect(self._reapply_theme)

    @staticmethod
    def _dialog_qss() -> str:
        from jellytoast import ui_helpers as _u

        return f"QDialog {{ background: {_u.BG}; }}"

    @staticmethod
    def _add_btn_qss() -> str:
        from jellytoast import ui_helpers as _u

        return (
            f"QPushButton {{ background: transparent; border: none; "
            f"color: {_u.ACCENT}; {type_qss(TYPE_CAPTION)} text-align: left; }} "
            f"QPushButton:hover {{ color: {_u.TEXT}; }}"
        )

    def _reapply_theme(self) -> None:
        from jellytoast import ui_helpers as _u

        self.setStyleSheet(self._dialog_qss())
        self._intro.setStyleSheet(f"color: {_u.TEXT_DIM}; {type_qss(TYPE_CAPTION)}")
        self._add_btn.setStyleSheet(self._add_btn_qss())
        for row in self._rows:
            row.reapply_theme()

    def _add_row(self, url: str = "", label: str = "") -> None:
        row = _UrlRow(self._remove_row, url, label)
        self._rows.append(row)
        self._rows_box.addWidget(row)

    def _remove_row(self, row: _UrlRow) -> None:
        if row in self._rows:
            self._rows.remove(row)
            self._rows_box.removeWidget(row)
            row.deleteLater()

    def _on_accept(self) -> None:
        # Priority = list position; the connectivity engine walks the
        # list in this order. Blank URL rows are dropped. The settings
        # setter re-validates / normalizes, so this just gathers.
        cleaned = []
        for row in self._rows:
            url = row.url_edit.text().strip()
            if not url:
                continue
            cleaned.append(
                {
                    "url": url,
                    "label": row.label_edit.text().strip(),
                    "priority": len(cleaned),
                }
            )
        self._settings.server_hostnames = cleaned
        self.accept()


class LoginView(QWidget):
    """Centered sign-in card. Emits ``signed_in`` on successful
    ``api.authenticate`` round-trip; host listens to swap to the
    music landing surface."""

    signed_in = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        # Talk to the backend through the provider abstraction so a
        # future Subsonic / Navidrome provider can plug in here
        # without LoginView changes.
        self.provider = get_provider()
        self._settings = get_settings()
        self._submitting = False
        # True while a "Try a demo" attempt is in flight, so the probe-failure
        # message can explain it's a public server we don't control.
        self._pending_demo = False
        # Quick Connect: a generation counter fences off late replies from a
        # cancelled / superseded attempt; the timer drives the approval poll.
        self._qc_gen = 0
        self._qc_server = ""
        self._qc_secret = ""
        self._qc_deadline = 0.0
        self._qc_inflight = False
        self._qc_timer = QTimer(self)
        self._qc_timer.setInterval(self.QC_POLL_MS)
        self._qc_timer.timeout.connect(self._qc_poll)

        self.setObjectName("loginView")
        self._refresh_loginview_qss()
        self._styled: list = []  # (widget, its stylesheet's builder)

        # A window too short for the card scrolls it. Left to the layout, the
        # text fields gave up their height and cut their text in half.
        page = QWidget()
        self._scroll = QScrollArea(self)
        self._scroll.setWidget(page)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        # Only the height may give: never narrower than the card and its gutters.
        self._scroll.setMinimumWidth(CARD_MIN_WIDTH + 32)
        install_autofade_scrollbars(self._scroll)
        around = QVBoxLayout(self)
        around.setContentsMargins(0, 0, 0, 0)
        around.addWidget(self._scroll)

        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addStretch(1)

        # Center column: card flanked by horizontal stretches so it
        # stays centered regardless of window width.
        center_row = QHBoxLayout()
        center_row.setContentsMargins(16, 0, 16, 0)  # gutter on a phone
        center_row.addStretch(1)

        self._card = _LoginCard()
        self._card.setObjectName("loginCard")
        # Fluid up to CARD_WIDTH: on a phone (360 px) a fixed 420 card ran
        # off-screen — and, as a page in the main content stack, its minimum
        # held the WHOLE window at 420 even while hidden. The heavy stretch
        # factor below lets it claim width up to the cap before the centering
        # stretches take the rest.
        self._card.setMinimumWidth(CARD_MIN_WIDTH)
        self._card.setMaximumWidth(CARD_WIDTH)
        # Background + corner radius now live on _LoginCard.paintEvent
        # so the card matches the settings dialog body byte-for-byte.

        card_layout = QVBoxLayout(self._card)
        # Tightened padding/spacing — the card was sized like a
        # full-bleed onboarding panel; this brings it closer to a
        # standard sign-in card so the form doesn't dominate the
        # window on smaller screens.
        card_layout.setContentsMargins(
            SPACE_LG + 4,
            SPACE_LG + 4,
            SPACE_LG + 4,
            SPACE_LG + 4,
        )
        card_layout.setSpacing(SPACE_SM)
        from jellytoast import look as _look

        if _look.terminal():
            # Room for the ``┤ sign in ├`` title painted inside the top line.
            m = card_layout.contentsMargins()
            card_layout.setContentsMargins(m.left(), m.top() + 18, m.right(), m.bottom())

        title = QLabel("jellytoast")
        self._style(title, lambda: f"color: {_u.TEXT}; {type_qss(TYPE_DISPLAY)} font-weight: 600;")
        card_layout.addWidget(title)

        self._subtitle = QLabel(self.tr("Sign in to your music server"))
        self._style(self._subtitle, lambda: f"color: {_u.TEXT_DIM}; {type_qss(TYPE_BODY)}")
        card_layout.addWidget(self._subtitle)
        card_layout.addSpacing(SPACE_MD)

        # Server-type picker. The user picks which backend protocol
        # they're signing in to BEFORE typing credentials so the
        # probe + authenticate calls go through the right provider.
        # Default to whatever was used last (persisted in
        # provider_kind) so re-login is one-click.
        from jellytoast import look
        from jellytoast.kit import chrome_case

        kind_cap = QLabel(chrome_case(self.tr("SERVER TYPE")))
        self._style(kind_cap, lambda: (
            f"color: {_u.TEXT_FAINT}; {type_qss(TYPE_CAPTION)}"
            + ("" if look.terminal() else " letter-spacing: 0.6px;")
        ))
        card_layout.addWidget(kind_cap)
        # Selector (jellytoast/selector.py) is the same dropdown surface
        # the settings dialog uses — self-styling QPushButton + QMenu
        # popup, accent-aware, theme_changed-aware. Drops in 100 lines
        # of QSS + QStyledItemDelegate + popup-view restyling that the
        # old QComboBox path needed to escape KDE Breeze's hard-coded
        # selection colour. See docs (or settings_dialog history) for
        # the QComboBox rabbit hole.
        self._kind_combo = Selector()
        self._kind_combo.addItem("Jellyfin", "jellyfin")
        self._kind_combo.addItem("Subsonic / Navidrome", "subsonic")
        saved_kind = (self._settings.provider_kind or "jellyfin").lower()
        idx = self._kind_combo.findData(saved_kind)
        if idx >= 0:
            self._kind_combo.setCurrentIndex(idx)
        self._kind_combo.currentIndexChanged.connect(self._on_kind_changed)
        card_layout.addWidget(self._kind_combo)
        card_layout.addSpacing(SPACE_XS)

        # Field labels are small captions above the inputs — Material-
        # style "floating label" would need extra widget code; this
        # is simpler and just as clear.
        self._server_field = self._build_field(
            self.tr("Server URL"),
            "http://your.server:8096",
            initial=self._settings.server_url,
        )
        self._username_field = self._build_field(
            self.tr("Username"),
            "",
            initial=self._settings.username,
        )
        self._password_field = self._build_field(
            self.tr("Password"),
            "",
            password=True,
        )

        def _add_field(label: str, field: QWidget) -> QLabel:
            from jellytoast.kit import chrome_case

            cap = QLabel(chrome_case(label.upper()))
            self._style(cap, self._caption_qss)
            card_layout.addWidget(cap)
            card_layout.addWidget(field)
            card_layout.addSpacing(SPACE_XS)
            return cap

        _add_field(self.tr("Server URL"), self._server_field)

        # Alternate-URL affordance — sits right under Server URL since
        # it's the same concept (where to reach the server). Opens the
        # failover-list manager; the label reflects how many are set.
        self._alt_urls_btn = QPushButton(_cc(self._alt_urls_label()))
        self._alt_urls_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        # :focus mirrors :hover — these flat links are in the tab chain,
        # and without a visible focus state Tab appears to swallow a stop.
        self._style(self._alt_urls_btn, lambda: self._link_qss(" text-align: left;"))
        self._alt_urls_btn.clicked.connect(self._open_alt_urls)
        card_layout.addWidget(self._alt_urls_btn, 0, Qt.AlignmentFlag.AlignLeft)
        card_layout.addSpacing(SPACE_XS)

        # Kept so Quick Connect can hide the credential rows it doesn't use.
        self._credential_rows = (
            _add_field(self.tr("Username"), self._username_field),
            self._username_field,
            _add_field(self.tr("Password"), self._password_field),
            self._password_field,
        )

        # Error message — hidden until a sign-in attempt fails.
        self._error_label = QLabel("")
        self._style(self._error_label, lambda: f"color: {_u.ERROR_FG}; {type_qss(TYPE_CAPTION)}")
        self._error_label.setWordWrap(True)
        self._error_label.setVisible(False)
        card_layout.addWidget(self._error_label)

        # Quick Connect code panel — shown while a request is pending.
        self._qc_panel = QWidget()
        qc_layout = QVBoxLayout(self._qc_panel)
        qc_layout.setContentsMargins(0, SPACE_XS, 0, SPACE_XS)
        qc_layout.setSpacing(SPACE_XS)
        qc_cap = QLabel(self.tr("QUICK CONNECT CODE"))
        self._style(qc_cap, self._caption_qss)
        qc_layout.addWidget(qc_cap)
        self._qc_code = QLabel("")
        self._style(self._qc_code, lambda: (
            f"color: {_u.TEXT}; {type_qss(TYPE_DISPLAY)} font-weight: 600; letter-spacing: 6px;"
        ))
        self._qc_code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        qc_layout.addWidget(self._qc_code, 0, Qt.AlignmentFlag.AlignHCenter)
        qc_hint = QLabel(
            self.tr(
                "On a device that's already signed in to this server, open "
                "your profile → Quick Connect and enter this code. Waiting…"
            )
        )
        qc_hint.setWordWrap(True)
        self._style(qc_hint, lambda: f"color: {_u.TEXT_DIM}; {type_qss(TYPE_CAPTION)}")
        qc_layout.addWidget(qc_hint)
        self._qc_cancel_btn = QPushButton(self.tr("Cancel"))
        self._qc_cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._style(self._qc_cancel_btn, self._link_qss)
        self._qc_cancel_btn.clicked.connect(self._cancel_quick_connect)
        qc_layout.addWidget(self._qc_cancel_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        self._qc_panel.setVisible(False)
        card_layout.addWidget(self._qc_panel)
        card_layout.addSpacing(SPACE_SM)

        self._submit_btn = QPushButton(self.tr("Sign in"))
        self._submit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._submit_btn.setFixedHeight(40)
        self._style(self._submit_btn, self._submit_btn_qss)
        self._submit_btn.clicked.connect(self._submit)
        card_layout.addWidget(self._submit_btn)

        # Jellyfin only (the selected type's provider decides): sign in by
        # approving a code elsewhere instead of typing the password here.
        self._qc_btn = QPushButton(self.tr("Sign in with Quick Connect"))
        self._qc_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._style(self._qc_btn, self._link_qss)
        self._qc_btn.clicked.connect(self._start_quick_connect)
        card_layout.addWidget(self._qc_btn, 0, Qt.AlignmentFlag.AlignHCenter)

        # "Try a demo" — no server of your own? Explore against a public,
        # read-only demo run by the Navidrome / Jellyfin projects. It fills the
        # form for the SELECTED server type (so the existing picker doubles as
        # the demo selector) and submits through the normal auth path.
        card_layout.addSpacing(SPACE_XS)
        self._demo_btn = QPushButton(self.tr("No server? Try a demo →"))
        self._demo_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._style(self._demo_btn, self._link_qss)
        self._demo_btn.clicked.connect(self._try_demo)
        card_layout.addWidget(self._demo_btn, 0, Qt.AlignmentFlag.AlignHCenter)

        if look.terminal():
            # The primary action reads ``[ sign in ]``; the quieter links
            # stay links, in the look's lowercase.
            from jellytoast.settings_terminal import bracket

            bracket(self._submit_btn)
            bracket(self._qc_cancel_btn)
            for b in (self._qc_btn, self._demo_btn):
                b.setText(chrome_case(b.text()))
            self._subtitle.setText(chrome_case(self._subtitle.text()))

        # Live-accent: re-stamp the submit-button QSS + combo
        # accents on PlayerBus.theme_changed. The form bakes both
        # at construction; without this, picking a new accent
        # leaves the Sign in button stuck on the previous color.
        from jellytoast.player_state import PlayerBus

        PlayerBus.get().theme_changed.connect(self._reapply_accent)

        center_row.addWidget(self._card, 1000)
        center_row.addStretch(1)
        outer.addLayout(center_row)
        outer.addStretch(1)

        # Explicit tab order: type → URL → username → password → Sign in,
        # with the secondary text links (demo, alternate URLs) after the
        # primary path. The default chain follows construction order, which
        # detours through "+ Add alternate URL" between the URL and
        # username fields — with no visible focus on that flat link, Tab
        # appeared to go nowhere.
        QWidget.setTabOrder(self._kind_combo, self._server_field)
        QWidget.setTabOrder(self._server_field, self._username_field)
        QWidget.setTabOrder(self._username_field, self._password_field)
        QWidget.setTabOrder(self._password_field, self._submit_btn)
        QWidget.setTabOrder(self._submit_btn, self._qc_btn)
        QWidget.setTabOrder(self._qc_btn, self._demo_btn)
        QWidget.setTabOrder(self._demo_btn, self._alt_urls_btn)

        self._refresh_qc_btn()

        # Initial focus: password if username is already filled in,
        # username if not, server URL if neither — first empty field.
        # Not on a phone shell: focusing a field there pops the on-screen
        # keyboard over the form before the user has touched anything.
        from jellytoast.platform_compat import is_mobile_shell

        if not is_mobile_shell():
            if not self._server_field.text():
                self._server_field.setFocus()
            elif not self._username_field.text():
                self._username_field.setFocus()
            else:
                self._password_field.setFocus()

    def _style(self, widget: QWidget, qss) -> None:
        """Style ``widget`` with ``qss()``, again on every theme change: the
        page outlives the theme it was built in (sign out after a switch from
        dark to light and white text sat on a light page)."""
        self._styled.append((widget, qss))
        widget.setStyleSheet(qss())

    @staticmethod
    def _caption_qss() -> str:
        return f"color: {_u.TEXT_FAINT}; {type_qss(TYPE_CAPTION)} letter-spacing: 0.6px;"

    @staticmethod
    def _link_qss(extra: str = "") -> str:
        return (
            f"QPushButton {{ background: transparent; border: none; "
            f"color: {_u.TEXT_DIM}; {type_qss(TYPE_CAPTION)}{extra} }} "
            f"QPushButton:hover, QPushButton:focus {{ color: {_u.ACCENT}; }}"
        )

    def _submit_btn_qss(self) -> str:
        """QSS for the Sign in button, built from the CURRENT accent
        so a fresh accent pick in Settings re-stamps cleanly. Was
        baked at construction time; _reapply_accent calls this on
        theme_changed to refresh."""
        from jellytoast import look
        from jellytoast.ui_helpers import ACCENT as _ACCENT

        if look.terminal():
            # ``[ sign in ]`` in the accent, like every terminal action.
            return (
                f"QPushButton {{ background: transparent; border: none; color: {_ACCENT}; "
                f"{type_qss(TYPE_BODY)} font-weight: 600; }} "
                f"QPushButton:hover, QPushButton:focus {{ color: {_u.TEXT}; }} "
                f"QPushButton:disabled {{ color: {_u.TEXT_FAINT}; }}"
            )
        return flat_buttons(f"""
            QPushButton {{
                background: {_ACCENT};
                color: white;
                border: none;
                border-radius: {rad(8)}px;
                {type_qss(TYPE_BODY)}
                font-weight: 600;
            }}
            QPushButton:hover {{ background: {_ACCENT}; opacity: 0.92; }}
            QPushButton:pressed {{ background: {_ACCENT}; }}
            QPushButton:focus {{ border: 2px solid {ink_alpha(0.45)}; }}
            QPushButton:disabled {{
                background: {ink_alpha(0.10)};
                color: {ink_alpha(0.50)};
            }}
        """)

    def _refresh_loginview_qss(self) -> None:
        """LoginView-level stylesheet: the descendant transparency
        sweep (so the card sits cleanly over the body color) PLUS
        the Selector rule for ``#jtSelector``. Both live here so the
        specificity of the Selector rule matches the transparency
        sweep — passing ``"QWidget#loginView"`` as the host selector
        to ``selector_qss`` gives the Selector rule the same parent-
        id weight so its ``background: ink_alpha(0.06)`` wins over
        the transparency sweep. Without that match, the descendant
        rule beats the bare ``QPushButton#jtSelector`` selector and
        leaves the dropdown see-through.

        Called on init and re-called on ``PlayerBus.theme_changed``
        so accent / theme swaps re-stamp the Selector's border tint
        + chevron colour live."""
        self.setStyleSheet(
            """
            QWidget#loginView,
            QWidget#loginView QWidget {
                background: transparent;
            }
            """
            + selector_qss("QWidget#loginView")
        )

    def _reapply_accent(self):
        """Re-stamp every surface in this view whose stylesheet baked
        its colours at construction. Wired to PlayerBus.theme_changed.

        The login card repaints itself via paintEvent reading the live
        ``popup_paint_qcolor`` token. The Selector rule lives in
        LoginView's parent stylesheet (see ``_refresh_loginview_qss``)
        so theme changes re-stamp it from here. Text, fields and buttons
        have their own (see ``_style``)."""
        self._refresh_loginview_qss()
        for widget, qss in self._styled:
            widget.setStyleSheet(qss())

    def _build_field(
        self, label: str, placeholder: str, initial: str = "", password: bool = False
    ) -> QLineEdit:
        edit = QLineEdit()
        edit.setPlaceholderText(placeholder)
        edit.setText(initial or "")
        if password:
            edit.setEchoMode(QLineEdit.EchoMode.Password)
        from jellytoast import look

        if look.terminal():
            self._style(edit, lambda: _terminal_field_qss(TYPE_BODY, "8px 12px"))
            edit.returnPressed.connect(self._submit)
            return edit
        self._style(edit, lambda: f"""
            QLineEdit {{
                background: {ink_alpha(0.06)};
                color: {_u.TEXT};
                border: 1px solid {_u.BORDER};
                border-radius: {rad(8)}px;
                padding: 10px 14px;
                {type_qss(TYPE_BODY)}
                selection-background-color: {ink_alpha(0.20)};
            }}
            QLineEdit:focus {{
                border-color: {ink_alpha(0.32)};
                background: {ink_alpha(0.08)};
            }}
        """)
        # Submit on Return from any field — the typical "fill out the
        # form, hit Enter" UX.
        edit.returnPressed.connect(self._submit)
        return edit

    def _alt_urls_label(self) -> str:
        """Affordance text — a count when alternates exist, an invite
        to add one when the list is empty."""
        count = len(self._settings.server_hostnames)
        if count:
            return self.tr("Alternate URLs · {0}").format(count)
        return self.tr("+ Add alternate URL")

    def _open_alt_urls(self):
        dlg = _AlternateUrlsDialog(self._settings, self)
        dlg.exec()
        self._alt_urls_btn.setText(_cc(self._alt_urls_label()))

    @Slot()
    def _submit(self):
        self._do_submit(demo=False)

    @Slot()
    def _try_demo(self):
        """Fill the form for the selected server type from the public demo list
        and submit through the normal auth path (no special-case code, so the
        demo behaves exactly like a real login)."""
        if self._submitting:
            return
        kind = self._kind_combo.currentData() or "jellyfin"
        demo = demo_for_kind(kind)
        if demo is None:
            self._show_error(
                self.tr("No demo server is available for this server type.")
            )
            return
        # Reflect the demo in the form so the user SEES what they're connecting
        # to (and can tweak or sign in normally afterwards).
        self._server_field.setText(demo.url)
        self._username_field.setText(demo.username)
        self._password_field.setText(demo.password)
        self._do_submit(demo=True)

    def _do_submit(self, demo: bool = False):
        if self._submitting:
            return
        self._pending_demo = demo
        server = self._server_field.text().strip()
        username = self._username_field.text().strip()
        password = self._password_field.text()
        if not server or not username:
            self._show_error(self.tr("Please fill in the server URL and username."))
            return

        self._set_submitting(True)
        self._error_label.setVisible(False)
        # One shared path (jellytoast/server_connect.py): clean up the address,
        # find the server — either kind; the dropdown only breaks a tie —
        # then authenticate. The password is sent only to an address that
        # answered as a server.
        from jellytoast import server_connect

        preferred = self._kind_combo.currentData() or None
        run_async(
            server_connect.sign_in,
            server,
            username,
            password,
            preferred,
            on_result=lambda found: self._on_signed_in(found, username, password),
            on_error=self._on_sign_in_err,
        )

    def _on_signed_in(self, found, username: str, password: str):
        # The server may have turned out to be the other kind, or at a
        # cleaned-up address: show what was actually used.
        self.provider = get_provider()
        i = self._kind_combo.findData(found.kind)
        if i >= 0 and i != self._kind_combo.currentIndex():
            self._kind_combo.setCurrentIndex(i)
        self._server_field.setText(found.url)
        self._on_auth_ok(found.url, username, password, found.product)

    def _on_sign_in_err(self, err: Exception):
        from jellytoast import server_connect

        self._set_submitting(False)
        code = getattr(err, "code", "")
        if getattr(self, "_pending_demo", False) and code in (
            server_connect.ConnectError.UNREACHABLE,
            server_connect.ConnectError.TIMEOUT,
            server_connect.ConnectError.NOT_SERVER,
        ):
            # The user typed nothing — the public demo itself is down.
            self._show_error(
                self.tr(
                    "The public demo looks offline right now — it's a shared server "
                    "run by the Navidrome / Jellyfin projects, not by jellytoast. "
                    "Try again later, or sign in to your own server above."
                )
            )
            return
        self._show_error(server_connect.message_for(err))
        if code == server_connect.ConnectError.WRONG_CREDENTIALS:
            # Almost certainly a mistyped password: clear it and put the
            # cursor back so the next keystroke replaces it.
            self._password_field.clear()
            self._password_field.setFocus(Qt.FocusReason.OtherFocusReason)

    def _normalized_server(self) -> str:
        """The URL field, with a scheme added — both Jellyfin and Subsonic
        404 on bare hosts. Writes the fix back so the user sees it."""
        server = self._server_field.text().strip()
        if server and "://" not in server:
            server = "http://" + server
            self._server_field.setText(server)
        return server

    def _ensure_provider(self):
        """Make sure the active provider matches the dropdown selection.
        The user might have signed out as a Jellyfin user and is now
        signing in to Subsonic (or vice-versa); the provider singleton was
        built from the persisted provider_kind which is now stale."""
        chosen_kind = self._kind_combo.currentData() or "jellyfin"
        if chosen_kind != self.provider.kind:
            self._settings.provider_kind = chosen_kind
            reset_provider()
            self.provider = get_provider()

    def _refresh_qc_btn(self):
        kind = self._kind_combo.currentData() or "jellyfin"
        self._qc_btn.setVisible(kind == "jellyfin" and not self._qc_panel.isVisible())

    # ── Quick Connect ──────────────────────────────────────────────────

    QC_POLL_MS = 3000
    # Jellyfin forgets an unapproved request after ~10 minutes; give up
    # well before so a forgotten login card doesn't poll forever.
    QC_TIMEOUT_S = 300

    @Slot()
    def _start_quick_connect(self):
        if self._submitting:
            return
        server = self._normalized_server()
        if not server:
            self._show_error(self.tr("Please fill in the server URL."))
            return
        self._ensure_provider()
        self._qc_gen += 1
        gen = self._qc_gen
        provider = self.provider
        self._pending_demo = False
        self._set_submitting(True)
        self._error_label.setVisible(False)

        def _start():
            if provider.probe(server) is None:
                raise _NotJellyfin()
            if not provider.quick_connect_available(server):
                raise _QuickConnectOff()
            return provider.quick_connect_start(server)

        run_async(
            _start,
            on_result=lambda res, g=gen: self._on_qc_started(g, server, res),
            on_error=lambda e, g=gen: self._on_qc_failed(g, e),
        )

    def _on_qc_started(self, gen: int, server: str, result):
        if gen != self._qc_gen:
            return
        secret, code = result
        self._qc_server, self._qc_secret = server, secret
        self._qc_code.setText(code)
        self._show_qc_panel(True)
        self._submit_btn.setText(self.tr("Waiting for approval…"))
        self._qc_deadline = time.monotonic() + self.QC_TIMEOUT_S
        self._qc_inflight = False
        self._qc_timer.start()

    @Slot()
    def _qc_poll(self):
        if self._qc_inflight:
            return
        gen = self._qc_gen
        if time.monotonic() > self._qc_deadline:
            self._on_qc_failed(gen, TimeoutError())
            return
        self._qc_inflight = True
        run_async(
            self.provider.quick_connect_approved,
            self._qc_server,
            self._qc_secret,
            on_result=lambda ok, g=gen: self._on_qc_polled(g, ok),
            on_error=lambda e, g=gen: self._on_qc_failed(g, e),
        )

    def _on_qc_polled(self, gen: int, approved: bool):
        if gen != self._qc_gen:
            return
        self._qc_inflight = False
        if not approved:
            return
        self._qc_timer.stop()
        server = self._qc_server
        run_async(
            self.provider.quick_connect_finish,
            server,
            self._qc_secret,
            on_result=lambda result, g=gen: self._on_qc_done(g, server, result),
            on_error=lambda e, g=gen: self._on_qc_failed(g, e),
        )

    def _on_qc_done(self, gen: int, server: str, result):
        if gen != self._qc_gen:
            return
        self._qc_stop()
        if getattr(result, "username", ""):
            self._username_field.setText(result.username)
        self._on_auth_ok(server)

    def _on_qc_failed(self, gen: int, err: Exception):
        if gen != self._qc_gen:
            return
        self._qc_stop()
        self._set_submitting(False)
        status = getattr(getattr(err, "response", None), "status_code", None)
        if isinstance(err, _QuickConnectOff):
            msg = self.tr(
                "Quick Connect is turned off on this server. An admin can turn "
                "it on in Dashboard → General, or sign in with your password."
            )
        elif isinstance(err, _NotJellyfin):
            msg = self.tr("Couldn't find a Jellyfin server at that URL.")
        elif isinstance(err, TimeoutError) or status == 404:
            msg = self.tr("That code expired. Start Quick Connect again to get a new one.")
        elif status == 401:
            msg = self.tr("The Quick Connect request wasn't approved.")
        elif isinstance(err, requests.exceptions.ConnectionError):
            msg = self.tr("Couldn't reach the server. Check the URL and your network.")
        else:
            msg = self.tr("Quick Connect didn't work: {0}").format(
                str(err) or err.__class__.__name__
            )
        self._show_error(msg)

    @Slot()
    def _cancel_quick_connect(self):
        self._qc_gen += 1  # late replies from this attempt are now stale
        self._qc_stop()
        self._set_submitting(False)

    def _qc_stop(self):
        self._qc_timer.stop()
        self._qc_inflight = False
        self._qc_secret = ""
        self._show_qc_panel(False)

    def _show_qc_panel(self, show: bool):
        """Swap the credential rows for the code panel — Quick Connect
        doesn't use them, and the card doesn't have room for both on a
        short window."""
        for w in self._credential_rows:
            w.setVisible(not show)
        self._qc_panel.setVisible(show)
        self._refresh_qc_btn()

    def _on_kind_changed(self, _idx: int):
        kind = self._kind_combo.currentData() or "jellyfin"
        if kind == "subsonic":
            self._subtitle.setText(_cc(self.tr("Sign in to your Subsonic / Navidrome server")))
            self._server_field.setPlaceholderText("http://your.server:4533")
        else:
            self._subtitle.setText(_cc(self.tr("Sign in to your Jellyfin server")))
            self._server_field.setPlaceholderText("http://your.server:8096")
        self._refresh_qc_btn()

    def _on_auth_ok(
        self, server: str = "", username: str = "", password: str = "", product_name: str = ""
    ):
        self._set_submitting(False)
        # Clear the password field on success so it doesn't sit in the
        # form if the user signs out and lands here again.
        self._password_field.clear()
        # Server-side scrobble detection — only on Subsonic logins, and
        # only when ping reported a Navidrome server. Non-Navidrome
        # Subsonic-compatible servers (Airsonic, Gonic, etc.) don't
        # expose the native API we'd need, so we just clear the flags
        # so a stale "server is scrobbling" banner from an older login
        # to a different server doesn't carry over.
        self._sync_server_scrobble_flags(server, username, password, product_name)
        self.signed_in.emit()

    def _sync_server_scrobble_flags(
        self, server: str, username: str, password: str, product_name: str
    ):
        """Record whether the server looks like Navidrome (for the badge
        wording) and re-run double-scrobble detection.

        The detection no longer reads the server config — Navidrome simply
        doesn't expose per-user scrobble linkage (its ``/api/user/{id}``
        record carries no LB/Last.fm field, and the Subsonic API has nothing
        either). Instead it inspects the user's own recent ListenBrainz
        listens for a non-jellytoast ``submission_client`` (the server stamps
        its own name). Best-effort + async; see
        ``jellytoast.scrobble.refresh_server_scrobble_flags`` /
        ``server_scrobble_detect``. The manager gates its in-app scrobbling on
        the resulting ``server_scrobbles_listenbrainz`` flag, so no auto-flip
        of ``listenbrainz_enabled`` here — the user's intent stays intact and
        the override (``scrobble_in_app_anyway``) can re-enable it."""
        self._settings.server_is_navidrome = "navidrome" in (product_name or "").lower()
        from jellytoast.scrobble import refresh_server_scrobble_flags

        refresh_server_scrobble_flags()

    def _show_error(self, msg: str):
        self._error_label.setText(msg)
        self._error_label.setVisible(True)

    def _set_submitting(self, submitting: bool):
        self._submitting = submitting
        self._submit_btn.setText(
            self.tr("Signing in…") if submitting else self.tr("Sign in")
        )
        self._submit_btn.setEnabled(not submitting)
        self._demo_btn.setEnabled(not submitting)
        self._qc_btn.setEnabled(not submitting)
        for f in (self._server_field, self._username_field, self._password_field):
            f.setEnabled(not submitting)

    def keyPressEvent(self, event: QKeyEvent):
        # Esc on the login surface is a no-op — there's nothing to
        # dismiss to without authentication.
        if event.key() == Qt.Key.Key_Escape:
            return
        super().keyPressEvent(event)
