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
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTextEdit,
    QWidget,
)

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

# The g-key chords the nav rows promise: `g` then one of these. `/` is
# search. Both only outside text fields, and only while no popup is up.
CHORDS: dict[str, str] = {hint.split()[-1]: label for _key, hint, label in SECTIONS}
CHORD_WINDOW_MS = 1500

_TEXT_WIDGETS = (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox, QComboBox)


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
        # The prompt line: `❯ ~/section` ahead of the library title in the
        # bar's left cluster (the bar's own controls stay where they are).
        self.prompt = QLabel("")
        self.prompt.setFont(dt.font(dt.TYPE_BODY))
        self.prompt.setTextFormat(Qt.TextFormat.RichText)
        self.prompt.setStyleSheet("background: transparent; padding: 0 6px 0 2px;")
        bar_left = win.top_bar.title_label.parentWidget().layout() if hasattr(win.top_bar, "title_label") else None
        if bar_left is not None:
            bar_left.insertWidget(bar_left.indexOf(win.top_bar.title_label), self.prompt)
        self._set_prompt("albums")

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

        # Blocks: nav and transport can float, hide and come back (the
        # content block stays; the strip is where hidden ones are found).
        from jellytoast.blocks import BlockHost, StripMenuFilter

        self.blocks = BlockHost(self)
        self.middle = middle
        self.blocks.add("nav", self.nav, middle, 0,
                        positions={"left": lambda: 0, "right": lambda: middle.count()})
        self.blocks.add("transport", self.np_frame, layout, layout.indexOf(self.np_frame),
                        positions={"bottom": lambda: layout.indexOf(self.strip), "top": lambda: 1})
        StripMenuFilter(self.blocks, self.strip)
        self.blocks.changed.connect(self._after_blocks_changed)
        self.blocks.restore()

        win.content_stack.currentChanged.connect(self._sync_section)
        bus = win.bus
        bus.playback_started.connect(lambda _np: self._playback("PLAY"))
        bus.playback_resumed.connect(lambda: self._playback("PLAY"))
        bus.playback_paused.connect(lambda: self._playback("PAUSE"))
        bus.playback_stopped.connect(lambda: self._playback(""))
        bus.cast_started.connect(lambda name: self._playback(f"CAST {name}"))
        bus.cast_stopped.connect(lambda: self._playback("PLAY"))
        self._mode = "NOR"  # what the strip shows when no chord is pending
        bus.offline_mode_changed.connect(self._offline)
        bus.theme_changed.connect(self._restyle)
        self._clock = QTimer(self)
        self._clock.setInterval(30_000)
        self._clock.timeout.connect(lambda: self.strip.set(readout=self._readout()))
        self._clock.start()
        # Key chords: `g` arms for a moment (the strip reads `g…`), the next
        # letter picks the section; `/` is search. App-level, like Space.
        self._chord = QTimer(self)
        self._chord.setSingleShot(True)
        self._chord.setInterval(CHORD_WINDOW_MS)
        self._chord.timeout.connect(self._disarm)
        win.installEventFilter(self)
        QApplication.instance().installEventFilter(self)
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
        if on_np and hasattr(win.np_page, "_left_block"):
            # The page is built lazily: its blocks join the host when it first shows.
            outer = win.np_page._outer
            sides = {"left": lambda: 0, "right": lambda: 1}
            self.blocks.add("now playing", win.np_page._left_block, outer, 0, 1, positions=sides)
            self.blocks.add("up next", win.np_page._right_block, outer, 1, 1, positions=sides)
        label = "Now playing" if on_np else (win._tab_for_surface(current) or "")
        for lbl, row in self.rows.items():
            row.setActive(lbl == label)
        title = label.lower() if label else "library"
        # The Now Playing page brings its own blocks: the frame stays bare.
        self.content.setTitle("" if on_np else title)
        self.strip.set(crumb="~/" + title)
        self._set_prompt(title)

    def _set_prompt(self, path: str) -> None:
        self.prompt.setText(
            f'<span style="color:{u.ACCENT}">❯</span> '
            f'<span style="color:{u.TEXT_DIM}">~/</span><span style="color:{u.TEXT}">{path}</span>'
        )
        self._prompt_path = path

    def _playback(self, state: str) -> None:
        self.strip.set(playback=state)

    def _after_blocks_changed(self) -> None:
        """Both Now Playing blocks floating (the *Rice* arrangement) leaves
        the page an empty frame: show the library in the window instead,
        and come back to the page once one of them docks."""
        from jellytoast.blocks import FLOATING

        win = self.win
        page = getattr(win, "np_page", None)
        if page is None or "now playing" not in self.blocks.names():
            return
        both_out = all(self.blocks.state(n) == FLOATING for n in ("now playing", "up next"))
        on_np = win.content_stack.currentWidget() is page
        if both_out and on_np:
            self._np_parked = True
            win._route_home()
        elif not both_out and getattr(self, "_np_parked", False):
            self._np_parked = False
            win._show_now_playing()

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
        self._set_prompt(getattr(self, "_prompt_path", "albums"))
        for w in (self.top_frame, self.nav, self.content, self.np_frame, self.strip):
            w.update()

    def _fold(self, width: int) -> None:
        self.nav.setVisible(width >= NAV_FOLD_WIDTH)

    def _offline(self, off: bool) -> None:
        self._mode = "OFF" if off else "NOR"
        if not self._chord.isActive():
            self.strip.set(mode=self._mode)

    def _disarm(self) -> None:
        self._chord.stop()
        self.strip.set(mode=self._mode)

    def _typing(self) -> bool:
        """A text field (or a popup) has the keys: the chords stand down."""
        if QApplication.activePopupWidget() is not None:
            return True
        focused = QApplication.focusWidget()
        if focused is None or focused.window() is not self.win:
            return focused is not None
        return isinstance(focused, _TEXT_WIDGETS)

    def _key(self, event) -> bool:
        """True when the chord filter consumed the key."""
        if event.modifiers() & ~Qt.KeyboardModifier.ShiftModifier or self._typing():
            return False
        text = event.text()
        if self._chord.isActive():
            self._disarm()
            label = CHORDS.get(text)
            if label is not None:
                self._go(label)
            return label is not None
        if text == "g":
            self._chord.start()
            self.strip.set(mode="g…")
            return True
        if text == "/":
            self.win._on_nav_requested("search")
            return True
        return False

    def eventFilter(self, obj, event):  # noqa: N802
        if obj is self.win and event.type() == QEvent.Type.Resize:
            self._fold(event.size().width())
        elif event.type() == QEvent.Type.KeyPress and self.win.isActiveWindow():
            return self._key(event)
        return False


def install(win) -> TerminalChrome:
    chrome = TerminalChrome(win)
    win._terminal_chrome = chrome
    return chrome
