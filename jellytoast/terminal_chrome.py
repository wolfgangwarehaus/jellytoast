"""The desktop window's chrome as blocks, under the terminal look
(docs/redesign/PLAN.md phase 2).

``install(win)`` re-lays the main window: the top bar in a frame, a *nav*
block on the left (the library sections with their key hints), the content
stack in a block titled with the section on screen, the transport in a
*now playing* block, and a status strip along the bottom (``NOR`` ·
``PLAY`` · the path · server and clock). Every widget the window already
owns is reused: this is layout and three small widgets, not a new window.
Off the look nothing here runs.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from PySide6.QtCore import QEvent, QObject, Qt, QTime, QTimer
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from jellytoast import design_tokens as dt
from jellytoast import kit
from jellytoast import ui_helpers as u

# Section rows: (label the nav shows, key hint, how the window gets there).
# The labels are the top bar's tab labels, so `_on_tab_requested` routes them.
SECTIONS: tuple[tuple[str, str, str], ...] = (
    ("home", "g h", "home"),
    ("albums", "g a", "Albums"),
    ("artists", "g r", "Artists"),
    ("songs", "g s", "Songs"),
    ("genres", "g g", "Genres"),
    ("playlists", "g p", "Playlists"),
    ("smart", "g m", "Smart playlists"),
    ("radio", "g d", "Radio"),
    ("downloads", "g w", "Downloads"),
)

# Below this window width the nav block folds away (the top bar's dropdown
# still reaches every section).
NAV_FOLD_WIDTH = 900


class NavRow(QPushButton):
    """One section in the nav block: a key hint, then the name; the active
    row reads in the accent with a ▸."""

    def __init__(self, label: str, hint: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.label = label
        self.hint = hint
        self.active = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFixedHeight(28)
        self.setFont(dt.font(dt.TYPE_BODY))
        self.restyle()

    def setActive(self, on: bool) -> None:  # noqa: N802
        if on != self.active:
            self.active = on
            self.restyle()

    def restyle(self) -> None:
        hint = "▸ " + self.hint.split()[-1] if self.active else self.hint
        self.setText(f"{hint:<4} {self.label}")
        fg = u.ACCENT if self.active else u.TEXT
        bg = u.SELECTED_ROW if self.active else "transparent"
        self.setStyleSheet(
            f"QPushButton{{text-align:left;padding:0 8px;border:0;border-radius:0;"
            f"background:{bg};color:{fg};}}"
            f"QPushButton:hover{{background:{u.HOVER_LIST_ROW};}}"
            f"QPushButton:focus{{border:1px solid {u.ACCENT};}}"
        )


class TerminalChrome(QObject):
    """Owns the blocks and keeps them in step with the window."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        layout = win._chrome_layout
        for w in (win.top_bar, win.content_stack, win.np_bar):
            layout.removeWidget(w)
        layout.setContentsMargins(dt.SPACE_SM, dt.SPACE_SM, dt.SPACE_SM, 6)
        layout.setSpacing(dt.SPACE_SM)

        # Top: the bar in a plain frame (it already carries back · library ·
        # section · search · window buttons; the prompt line is phase 2b).
        self.top_frame = kit.TitledPanel("")
        self.top_frame.body.setContentsMargins(1, 1, 1, 1)
        self.top_frame.body.addWidget(win.top_bar)
        layout.addWidget(self.top_frame)

        # Middle: nav block | content block.
        middle = QHBoxLayout()
        middle.setSpacing(dt.SPACE_SM)
        self.nav = kit.TitledPanel("nav")
        self.nav.setFixedWidth(200)
        self.nav.body.setContentsMargins(dt.SPACE_SM, dt.SPACE_LG + 2, dt.SPACE_SM, dt.SPACE_SM)
        self.nav.body.setSpacing(2)
        self.rows: dict[str, NavRow] = {}
        for key, hint, label in SECTIONS:
            row = NavRow(key, hint)
            row.clicked.connect(lambda _c=False, lbl=label: self._go(lbl))
            self.nav.body.addWidget(row)
            self.rows[label] = row
        self.nav.body.addStretch(1)
        self.facts = kit.FetchBlock(self._fact_rows())
        self.nav.body.addWidget(self.facts)
        middle.addWidget(self.nav)

        self.content = kit.TitledPanel("albums")
        self.content.body.setContentsMargins(1, 12, 1, 1)
        self.content.body.addWidget(win.content_stack)
        middle.addWidget(self.content, 1)
        layout.addLayout(middle, 1)

        # Bottom: the transport in its block, then the strip.
        self.np_frame = kit.TitledPanel("transport")
        self.np_frame.body.setContentsMargins(1, 10, 1, 1)
        self.np_frame.body.addWidget(win.np_bar)
        layout.addWidget(self.np_frame)
        self.strip = kit.StatusStrip()
        self.strip.set(mode="NOR", playback="", crumb="~/albums", readout=self._readout())
        layout.addWidget(self.strip)

        win.content_stack.currentChanged.connect(self._sync_section)
        bus = win.bus
        bus.playback_started.connect(lambda _np: self._playback("PLAY"))
        bus.playback_resumed.connect(lambda: self._playback("PLAY"))
        bus.playback_paused.connect(lambda: self._playback("PAUSE"))
        bus.playback_stopped.connect(lambda: self._playback(""))
        bus.cast_started.connect(lambda name: self._playback(f"CAST {name}"))
        bus.cast_stopped.connect(lambda: self._playback("PLAY"))
        bus.offline_mode_changed.connect(lambda off: self.strip.set(mode="OFF" if off else "NOR"))
        bus.theme_changed.connect(self._restyle)
        self._clock = QTimer(self)
        self._clock.setInterval(30_000)
        self._clock.timeout.connect(lambda: self.strip.set(readout=self._readout()))
        self._clock.start()
        win.installEventFilter(self)
        self._fold(win.width())

    # ── wiring ──
    def _go(self, label: str) -> None:
        if label == "home":
            self.win._on_nav_requested("home")
        else:
            self.win._on_tab_requested(0, label)

    def _sync_section(self, _idx: int = 0) -> None:
        win = self.win
        current = win.content_stack.currentWidget()
        on_np = getattr(win, "np_page", None) is not None and current is win.np_page
        label = "Now playing" if on_np else (win._tab_for_surface(current) or "")
        for lbl, row in self.rows.items():
            row.setActive(lbl == label)
        title = label.lower() if label else "library"
        self.content.setTitle(title)
        self.strip.set(crumb="~/" + title)

    def _playback(self, state: str) -> None:
        self.strip.set(playback=state)

    def _fact_rows(self) -> list[tuple[str, str]]:
        from jellytoast.settings import get_settings

        s = get_settings()
        host = urlsplit(s.server_url or "").hostname or "—"
        kind = "navidrome" if (s.provider_kind or "") == "subsonic" else "jellyfin"
        return [("srv", host), ("via", kind), ("user", s.username or "—")]

    def _readout(self) -> str:
        from jellytoast.settings import get_settings

        host = urlsplit(get_settings().server_url or "").hostname or "—"
        return f"{host}  ·  {QTime.currentTime().toString('HH:mm')}"

    def _restyle(self) -> None:
        for row in self.rows.values():
            row.restyle()
        self.facts.restyle()
        for w in (self.top_frame, self.nav, self.content, self.np_frame, self.strip):
            w.update()

    def _fold(self, width: int) -> None:
        self.nav.setVisible(width >= NAV_FOLD_WIDTH)

    def eventFilter(self, obj, event):  # noqa: N802
        if obj is self.win and event.type() == QEvent.Type.Resize:
            self._fold(event.size().width())
        return False


def install(win) -> TerminalChrome:
    chrome = TerminalChrome(win)
    win._terminal_chrome = chrome
    return chrome
