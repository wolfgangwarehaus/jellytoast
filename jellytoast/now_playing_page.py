"""
Full-window now-playing / queue page.

Two-pane layout:
- Left:  cover art + title + artist · album + lyrics (scrollable, lazy-
         fetched per track with a small LRU).
- Right: track list. Renders the queue's `original_items` for ALBUM /
         PLAYLIST contexts (so the user always sees the source's
         natural order, regardless of shuffle), and the play-order
         items for SHUFFLE / MANUAL / SEARCH / ARTIST / INSTANT_MIX
         contexts. The currently-playing track is highlighted; clicking
         a row jumps to it via `bus.track_jumped`.

The page is swapped in/out of the main window's content stack — it
covers the WebEngine but leaves the top bar and bottom now-playing bar
visible.
"""

from typing import Dict, List, Optional

from PySide6.QtCore import (
    QCoreApplication,
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    QSize,
    Qt,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QPalette,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from jellytoast import disk_cache, greylist
from jellytoast import kit as _kit
from jellytoast import look as _look_mod
from jellytoast.async_io import run_async
from jellytoast.design_tokens import (
    BTN_ICON,
    BTN_PRIMARY,
    SPACE_LG,
    SPACE_MD,
    SPACE_SM,
    TYPE_BODY,
    TYPE_CAPTION,
    TYPE_MICRO,
    TYPE_TITLE,
    button_qss,
    font,
    rad,
    type_qss,
)
from jellytoast.download_button import _DownloadButton
from jellytoast.icon_button import IconButton
from jellytoast.icons import accent_icon, icon
from jellytoast.np_left_pane import _LeftPaneMixin
from jellytoast.np_lyrics import _LyricsCache, _LyricsMixin, _ScrollbarFader
from jellytoast.np_phone import _PhonePlayerMixin
from jellytoast.np_track_list import _TrackDelegate, _TracksListView, _TracksModel
from jellytoast.platform_compat import is_mobile_shell
from jellytoast.player_state import (
    NowPlaying,
    PlayerBus,
    QueueContext,
    QueueKind,
    get_now_playing,
)
from jellytoast.providers import get_provider
from jellytoast.ui_helpers import (
    ACCENT,
    IDLE_TEXT,
    CoverOverlayButton,
    EmptyState,
    art_stem,
    classical_work_line,
    dpr_bucket,
    ink_alpha,
    load_image_async,
    np_art_stem,
    scale_pixmap_for_dpr,
    screen_dpr,
)

# Right-pane behavior per queue context kind. ALBUM/PLAYLIST want
# source order (so the user can see "track 1, 2, 3..."); everything
# else wants the actual play sequence.
_SOURCE_ORDER_KINDS = {QueueKind.ALBUM, QueueKind.PLAYLIST}


def _lyrics_caption_btn_qss() -> str:
    """QSS for the small faint caption buttons above the lyrics scroll
    (the "Hide lyrics" toggle + the "● Live" re-snap). Reads the live
    ``ui_helpers`` ink tokens so a dark↔light flip re-stamps to the
    new family — bare ``TEXT_FAINT``/``TEXT`` imports freeze at module
    load. Shared by construction and ``_reapply_theme``."""
    from jellytoast import ui_helpers as _u

    return f"""
        QPushButton {{
            background: transparent; color: {_u.TEXT_FAINT};
            border: none; padding: 4px 8px;
            {type_qss(TYPE_CAPTION)}
        }}
        QPushButton:hover {{ color: {_u.TEXT}; }}
    """


# ── Track list: model + delegate + view ─────────────────────────────────
#
# Replaces the widget-based _TrackRow / _QueueDropTarget / _DiscDivider
# stack with the same model/view/delegate scaffolding used by every
# other big list in the app (SongsView, LibraryGrid, GenresView,
# HorizontalRail). Drag-to-reorder uses Qt's InternalMove (default
# drop-indicator line) instead of the previous custom grabMouse-based
# animated row-shift; the polished animation is gone but the move
# semantics are identical and the rendering scaffolding now matches
# the rest of the surfaces. Multi-disc album dividers preserved via
# heterogeneous model rows ("track" vs "disc" entries).


def _stamp_fav(btn, on) -> None:
    """The heart on the cover; characters under the terminal look."""
    if _look_mod.terminal():
        _kit.stamp(btn, "favorite_filled" if on else "favorite_outline", accent=bool(on))
    else:
        btn.setIcon(accent_icon("favorite_filled") if on else icon("favorite_outline"))


def _cc(text: str) -> str:
    from jellytoast.kit import chrome_case

    return chrome_case(text)

class NowPlayingPage(_PhonePlayerMixin, _LeftPaneMixin, _LyricsMixin, QWidget):
    """Full-screen now-playing view. Owned by JellytoastWindow; swapped
    into the content stack when the user clicks the now-playing pill
    in the transport bar."""

    # Emitted when the user wants to dismiss the page (back button).
    dismiss_requested = Signal()
    artist_browse_requested = Signal(str)  # artist_id → host's _show_artist_page
    # The phone player (np_phone) took over / gave back the page — the host
    # hides the transport bar while it's up (the page has the transport).
    phone_player_changed = Signal(bool)
    # Emitted whenever the page enters / leaves preview mode. The host
    # uses this to keep the bottom-transport-bar's left cluster (cover +
    # title + artist + heart) visible while the user browses (so the
    # currently-playing track stays surfaced) and hide it again when
    # the page returns to live mode (the page itself displays the
    # active track in large).
    preview_changed = Signal(bool)  # True = entering preview, False = leaving
    # Internal — fires from the lyrics worker thread; the auto-routed
    # queued connection delivers it on the main thread so we can touch
    # widgets safely. Without this we'd be calling QTimer.singleShot
    # from a thread that has no event loop and the callback would never
    # fire.
    _lyrics_loaded = Signal(str, object)
    # Async preview-fetch results land on the GUI thread via these.
    _preview_meta_loaded = Signal(str, object)  # (preview_id, meta or None)
    _preview_tracks_loaded = Signal(str, object)  # (preview_id, list or None)

    # Panes split 50/50; cover sits at the top of the left pane and the
    # lyrics column owns the visual weight underneath. Apple Music's
    # macOS lyrics view is the reference — the cover anchors, lyrics
    # are the focal point.
    COVER_SIZE = 200  # square art

    def __init__(self, queue_mgr, parent=None):
        super().__init__(parent)
        self.bus = PlayerBus.get()
        self.api = get_provider()
        self.queue_mgr = queue_mgr
        self._lyrics_cache = _LyricsCache()
        self._lyrics_loading_for: str = ""  # in-flight item_id
        self._cover_orig: Optional[QPixmap] = None
        self._displayed_items_kind: str = ""  # "source" | "play"

        # Preview mode — when set, the page browses an album/playlist
        # without taking over the live queue. Click Play (or any track)
        # to install + play, which transitions back to live mode.
        # _preview_kind drives the right fetch endpoint and the
        # QueueKind installed when the user converts preview to live.
        self._preview_id: str = ""
        self._preview_kind: QueueKind = QueueKind.ALBUM
        self._preview_meta: Dict = {}
        self._preview_tracks: List[Dict] = []

        # Authoritative favourite state of the LIVE queue source
        # (the album / playlist the CTA favourites — NOT the active
        # track). _preview_meta is {} outside preview mode, so the
        # CTA can't read live-source fav state from it; this field is
        # the single source of truth in live mode. Seeded on every queue
        # source change by an async get_item fetch (_on_context_changed →
        # _apply_live_source_fav) so an already-favourited source loads
        # with a filled heart, and kept current by the favorite_toggled
        # bus signal (which the CTA itself emits) so external favourites
        # (phone, web) and our own toggle both land here.
        self._live_source_fav: bool = False

        # Left-pane mode — tri-state persisted via
        # ``settings.np_left_pane_mode``. ``cover`` shows just the
        # art + meta; ``lyrics`` shows the scrolling-lyrics pane
        # (the historical default); ``visualizer`` shows the
        # spectrum-bar widget. The legacy ``_show_lyrics`` bool used
        # to live here — we keep a derived view so existing call sites
        # like ``_update_lyrics_visibility`` don't have to be re-wired
        # all at once.
        try:
            from jellytoast.settings import get_settings

            self._np_left_pane_mode: str = get_settings().np_left_pane_mode
        except Exception:
            self._np_left_pane_mode = "lyrics"
        # Lazy-built visualizer widget — only constructed when the
        # user first switches into visualizer mode so the FFT bus
        # subscriptions don't fire for users who never look at it.
        # ``_visualizer_engine`` co-builds with the widget — see
        # ``_build_visualizer_widget``.
        self._visualizer_widget = None
        self._visualizer_engine = None

        # Auto-scroll vs user-scroll detection for the lyrics pane. The
        # "Live" pill button appears when the user has manually scrolled
        # away from the active line; clicking it re-snaps. The flag is
        # raised before each programmatic scroll and lowered when the
        # animation finishes — valueChanged callbacks check it to tell
        # which kind of scroll fired the signal.
        self._lyric_scroll_is_auto: bool = False
        self._user_off_live: bool = False

        # Synced lyrics state. `_lyrics_lines` parallels `_lyrics_widgets`
        # 1:1 — each entry is the line's start in *milliseconds* (0 for
        # unsynced lines). `_lyrics_starts_ms` is the same starts list,
        # cached because bisect over a list-of-tuples is awkward; we
        # search this and use the index into `_lyrics_widgets` to
        # highlight. `_active_line_idx` is the most recently highlighted
        # entry — the position-update handler bails early when the
        # active line hasn't changed, so 4Hz position pings don't cause
        # 4Hz repaints.
        self._lyrics_widgets: List[QLabel] = []
        self._lyrics_starts_ms: List[int] = []
        self._lyrics_synced: bool = False
        self._active_line_idx: int = -1
        self._reset_karaoke()

        self.setObjectName("npPage")
        # The host window paints its translucent body (with KWin blur
        # behind it) underneath; we want the frosted look to continue
        # all the way through this page. The descendant rule clears the
        # opaque QWidget background that GLOBAL_STYLE paints on every
        # QWidget so panes, scroll areas, labels, and frames let the
        # body show through. Per-widget styles on QPushButton / QSlider
        # / QScrollBar still take precedence because they're more
        # specific than this descendant selector.
        #
        # Scrollbar override: GLOBAL_STYLE colors the handle in the
        # accent (Jellyfin blue / purple, depending on theme). On this
        # page we want a quiet dim-white track that recedes when the
        # user isn't actively scrolling — the scrollbar isn't part of
        # the visual story here, it's a fallback affordance. Hover
        # state brightens it so it's still discoverable.
        self.setStyleSheet(f"""
            QWidget#npPage,
            QWidget#npPage QWidget,
            QWidget#npPage QFrame,
            QWidget#npPage QLabel,
            QWidget#npPage QScrollArea,
            QWidget#npPage QScrollArea > QWidget,
            QWidget#npPage QScrollArea > QWidget > QWidget {{
                background: transparent;
            }}
            QWidget#npPage QScrollBar:vertical {{
                background: transparent;
                width: 8px;
                margin: 4px 2px 4px 0;
                border: none;
            }}
            QWidget#npPage QScrollBar::handle:vertical {{
                background: {ink_alpha(0.12)};
                border-radius: {rad(3)}px;
                min-height: 28px;
            }}
            QWidget#npPage QScrollBar::handle:vertical:hover,
            QWidget#npPage QScrollBar::handle:vertical:pressed {{
                background: {ink_alpha(0.32)};
            }}
            QWidget#npPage QScrollBar::add-line:vertical,
            QWidget#npPage QScrollBar::sub-line:vertical {{
                height: 0;
                background: transparent;
                border: none;
            }}
            QWidget#npPage QScrollBar::add-page:vertical,
            QWidget#npPage QScrollBar::sub-page:vertical {{
                background: transparent;
            }}
            QWidget#npPage QScrollBar:horizontal {{ height: 0; }}
        """)

        root = QVBoxLayout(self)
        from jellytoast import look as _lk

        # Terminal look: the modules sit flush in the block frame's gap.
        root.setContentsMargins(0, 0, 0, 0) if _lk.terminal() else root.setContentsMargins(20, 12, 20, 12)
        root.setSpacing(SPACE_SM)
        self._root_layout = root
        # Phone width: one pane at a time behind a Playing | Tracks switch
        # (hidden at regular width, where the panes sit side by side).
        self._compact_tabs = self._build_compact_tabs()
        root.addWidget(self._compact_tabs)

        outer = QHBoxLayout()
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(20)
        root.addLayout(outer, 1)

        # Equal stretch factors give the panes a 50/50 split. The cover
        # column gets pushed left and the track listing gets meaningfully
        # more horizontal room, so longer track titles stop truncating.
        self._left_pane = self._build_left_pane()
        self._right_pane = self._build_right_pane()
        from jellytoast import look as _look

        if _look.terminal():
            # The terminal look (docs/redesign/PLAN.md): the page is four
            # modules — now playing (art + info), up next, lyrics, cava —
            # each a block; art + info on the left, the rest stacked on the
            # right, with splitters between them so they can be resized.
            # terminal_chrome registers them with the block host (move,
            # float, hide, presets). The lyrics scroll leaves the left pane
            # for its own block; the visualizer is kit.CavaView.
            from PySide6.QtWidgets import QSplitter

            from jellytoast import kit

            self._left_v.removeWidget(self._lyrics_scroll)
            lyrics_block = kit.wrap_in_block(self._lyrics_scroll, "", margins=(4, 8, 4, 8))
            self._cava = kit.CavaView()
            cava_block = kit.TitledPanel("")
            cava_block.body.setContentsMargins(8, 8, 8, 8)
            cava_block.body.addWidget(self._cava)
            self._np_blocks = {
                "now playing": kit.wrap_in_block(self._left_pane, "", margins=(12, 12, 12, 12)),
                "up next": kit.wrap_in_block(self._right_pane, "", margins=(8, 10, 8, 8)),
                "lyrics": lyrics_block,
                "cava": cava_block,
            }
            self._left_block = self._np_blocks["now playing"]
            self._right_block = self._np_blocks["up next"]
            self._vsplit = QSplitter(Qt.Orientation.Vertical)
            self._vsplit.setChildrenCollapsible(False)
            for name in ("up next", "lyrics", "cava"):
                self._vsplit.addWidget(self._np_blocks[name])
            self._vsplit.setStretchFactor(0, 3)
            self._vsplit.setStretchFactor(1, 2)
            self._vsplit.setStretchFactor(2, 1)
            self._hsplit = QSplitter(Qt.Orientation.Horizontal)
            self._hsplit.setChildrenCollapsible(False)
            # The left column is a splitter too, so a block moved left stacks
            # under whatever is already there (it splits it) rather than
            # opening a new column.
            self._lsplit = QSplitter(Qt.Orientation.Vertical)
            self._lsplit.setChildrenCollapsible(False)
            self._lsplit.addWidget(self._left_block)
            self._hsplit.addWidget(self._lsplit)
            self._hsplit.addWidget(self._vsplit)
            self._hsplit.setStretchFactor(0, 1)
            self._hsplit.setStretchFactor(1, 1)
            # First-run proportions (the saved sizes come back through the
            # block host): art | column, and up next over lyrics over cava.
            self._hsplit.setSizes([500, 500])
            self._vsplit.setSizes([500, 300, 220])
            for block in self._np_blocks.values():
                block.setJoined()
            for sp in (self._hsplit, self._lsplit, self._vsplit):
                # No gap between the modules; Qt keeps a few pixels of grab
                # area around a handle this thin.
                sp.setHandleWidth(0)
                sp.setStyleSheet("QSplitter::handle { background: transparent; }")
            outer.addWidget(self._hsplit, 1)
            self._left_pane.setMinimumHeight(0)
        else:
            outer.addWidget(self._left_pane, 1)
            outer.addWidget(self._right_pane, 1)
        self._outer = outer
        # Phone: one-surface player (np_phone); hidden until it applies.
        outer.addWidget(self._build_phone_pane(), 1)
        self.preview_changed.connect(lambda _p: self._sync_phone_mode())
        from jellytoast import responsive

        self._apply_width_class(responsive.current())

        self._connect_bus()
        # Render whatever's currently playing the first time the page
        # is shown — caller may already have a queue installed.
        self._refresh_now_playing(get_now_playing())
        self._refresh_track_list()
        # Initial chrome state: hide the lyrics toggle (no lyrics yet),
        # the Live button, and the preview-only Play CTA.
        self._update_lyrics_visibility()
        self._update_live_btn_visibility()
        self._update_cta_visibility()

        # Auto-hide scrollbars on both panes — they appear dim white on
        # scroll/hover and fade out after ~1s idle. The track-list
        # view (now a QListView, not a QScrollArea) uses the shared
        # install_autofade_scrollbars helper from ui_helpers instead
        # — same fade behavior, applied at view-construction time.
        self._lyrics_fader = _ScrollbarFader(self._lyrics_scroll)

    # ── Compact (phone-width) layout ────────────────────────────────────────

    def _build_compact_tabs(self) -> QWidget:
        bar = QWidget()
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACE_SM)
        row.addStretch(1)
        self._tab_playing = QPushButton(self.tr("Playing"))
        self._tab_tracks = QPushButton(self.tr("Tracks"))
        for i, btn in enumerate((self._tab_playing, self._tab_tracks)):
            btn.setCheckable(True)
            btn.setAutoExclusive(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setMinimumHeight(48 if is_mobile_shell() else 36)  # touch target
            btn.toggled.connect(lambda on, idx=i: on and self._show_compact_pane(idx))
            row.addWidget(btn)
        row.addStretch(1)
        self._tab_playing.setChecked(True)
        self._restyle_compact_tabs()
        self.preview_changed.connect(self._label_compact_tabs)
        bar.setVisible(False)
        # Phone: swipe between the two panes; swipe down on Playing closes
        # the page (the Tracks list scrolls vertically, so it keeps that).
        from jellytoast import touch

        touch.on_swipe(
            self,
            self._on_compact_swipe,
            ("left", "right", "down"),
            when=lambda: getattr(self, "_is_compact", False),
        )
        return bar

    def _on_compact_swipe(self, direction: str) -> None:
        on_playing = self._tab_playing.isChecked()
        if direction == "left" and on_playing:
            self._tab_tracks.setChecked(True)
        elif direction == "right" and not on_playing:
            self._tab_playing.setChecked(True)
        elif direction == "down" and on_playing:
            self.dismiss_requested.emit()

    def _label_compact_tabs(self, previewing: bool):
        """Browsing an album / playlist isn't "Playing": name the first tab
        for what it shows, and open on it (cover + Play) rather than
        whichever tab the live queue was left on."""
        self._sync_stepped_row()
        if previewing:
            label = (
                self.tr("Playlist")
                if self._preview_kind == QueueKind.PLAYLIST
                else self.tr("Album")
            )
            self._tab_playing.setText(label)
            self._tab_playing.setChecked(True)
        else:
            self._tab_playing.setText(self.tr("Playing"))
        self._fit_compact_cover()

    def _restyle_compact_tabs(self):
        from jellytoast import look
        from jellytoast import ui_helpers as _u

        if look.terminal():
            # Lowercase words like the sidebar, the open one in the accent;
            # no underline bar and no dark slab behind them.
            qss = (
                f"QPushButton {{ background: transparent; border: none; color: {_u.TEXT_DIM}; "
                f"{type_qss(TYPE_BODY)} padding: 4px 14px; }} "
                f"QPushButton:checked {{ color: {_u.ACCENT}; }}"
            )
            for btn in (self._tab_playing, self._tab_tracks):
                btn.setStyleSheet(qss)
                f = btn.font()
                f.setCapitalization(QFont.Capitalization.AllLowercase)
                btn.setFont(f)
            bar = self._tab_playing.parentWidget()
            if bar is not None:
                # A strip of the panel fill with a line under it, joined to
                # the blocks below (the flat page shows the bare window
                # ground here otherwise — the black slab).
                from jellytoast import kit

                bar.setObjectName("jtCompactTabs")
                bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
                def rgba(c):  # keeps a glass fill's alpha
                    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {c.alpha()})"

                bar.setStyleSheet(
                    f"QWidget#jtCompactTabs {{ background: {rgba(kit.panel_fill())}; "
                    f"border-bottom: 1px solid {rgba(kit.bezel_color())}; }}"
                )
            return
        qss = (
            f"QPushButton {{ background: transparent; border: none; "
            f"border-bottom: 2px solid transparent; color: {ink_alpha(0.55)}; "
            f"{type_qss(TYPE_BODY)} font-weight: 600; padding: 4px 14px; }} "
            f"QPushButton:checked {{ color: {ink_alpha(0.95)}; "
            f"border-bottom-color: {_u.ACCENT}; }}"
        )
        for btn in (self._tab_playing, self._tab_tracks):
            btn.setStyleSheet(qss)

    def _show_compact_pane(self, idx: int):
        # A flag, not _compact_tabs.isVisible(): the page is often hidden in
        # the content stack when the width class flips, and isVisible() is
        # False for every child of a hidden page.
        if not getattr(self, "_is_compact", False) or self._phone_on:
            return
        self._left_pane.setVisible(idx == 0)
        self._right_pane.setVisible(idx == 1)

    def attach_transport_bar(self, bar) -> None:
        """Mirror the transport bar's stepped-out controls (phone width).
        Clicks drive the bar's own buttons — they own the shuffle / repeat
        / sleep logic — and the icons follow the bus like the bar's do."""
        self._transport_bar = bar
        if self._phone_built:
            self._phone_restyle()
            self._phone_refresh_info()
        bar.stepped_out_changed.connect(self._sync_stepped_row)
        self.bus.shuffle_changed.connect(lambda _on: self._refresh_stepped_icons())
        self.bus.repeat_changed.connect(lambda _m: self._refresh_stepped_icons())
        for sig in (
            self.bus.sleep_timer_started,
            self.bus.sleep_timer_cancelled,
            self.bus.sleep_timer_fired,
            self.bus.cast_started,
            self.bus.cast_stopped,
        ):
            sig.connect(lambda *_a: self._refresh_stepped_icons())
        self._sync_stepped_row()

    def _on_stepped_clicked(self, key: str) -> None:
        bar = self._transport_bar
        if bar is None:
            return
        if key == "shuffle":
            bar.shuffle_btn.click()
        elif key == "repeat":
            bar.repeat_btn.click()
        elif key == "cast":
            bar.cast_requested.emit()
        else:
            bar._open_sleep_menu(anchor=self._stepped_btns["sleep"])
        self._refresh_stepped_icons()

    def _refresh_stepped_icons(self) -> None:
        bar = getattr(self, "_transport_bar", None)
        if bar is None:
            return
        shuffle_on = bar.shuffle_btn.isChecked()
        self._stepped_btns["shuffle"].setIcon(
            accent_icon("shuffle") if shuffle_on else icon("shuffle")
        )
        mode = getattr(bar, "_repeat_state", "off")
        self._stepped_btns["repeat"].setIcon(
            icon("repeat")
            if mode == "off"
            else accent_icon("repeat_one" if mode == "one" else "repeat")
        )
        armed = getattr(bar, "_sleep_deadline", None) is not None
        self._stepped_btns["sleep"].setIcon(accent_icon("moon") if armed else icon("moon"))
        casting = getattr(bar, "_casting", False)
        self._stepped_btns["cast"].setIcon(accent_icon("cast") if casting else icon("cast"))

    def _sync_stepped_row(self) -> None:
        bar = getattr(self, "_transport_bar", None)
        hidden = bar.stepped_out() if bar is not None else {}
        # Not while browsing an album / playlist: they control the live queue.
        show_row = (
            getattr(self, "_is_compact", False)
            and any(hidden.values())
            and not self._preview_id
        )
        for key, btn in self._stepped_btns.items():
            btn.setVisible(bool(hidden.get(key)))
        self._stepped_row.setVisible(show_row)
        if show_row:
            self._refresh_stepped_icons()

    def _apply_width_class(self, width_class: str):
        """Side by side at regular width; one pane at a time (switchable)
        at compact width — the 50/50 split crushed both on a phone."""
        from jellytoast import responsive

        compact = width_class == responsive.COMPACT
        self._is_compact = compact
        self._sync_stepped_row()
        self._compact_tabs.setVisible(compact)
        margin = 12 if compact else 20
        from jellytoast import look as _lk

        if _lk.terminal():
            self._root_layout.setContentsMargins(0, 0, 0, 0)  # blocks fill the frame
        else:
            self._root_layout.setContentsMargins(margin, 12, margin, 12)
        if hasattr(self, "_tracks_delegate"):
            self._tracks_delegate.set_compact(compact)
            self._right_kicker.setContentsMargins(self._tracks_delegate.text_left(), 4, 12, 0)
            self._list_container.viewport().update()
        if compact:
            self._show_compact_pane(0 if self._tab_playing.isChecked() else 1)
        else:
            self._left_pane.setVisible(True)
            self._right_pane.setVisible(True)
        self._fit_compact_cover()
        self._sync_phone_mode()

    # Phone width: the cover grows toward the screen width when it is the
    # Playing tab's main content, and stays moderate while lyrics or the
    # visualizer share the pane (they need the height).
    _COMPACT_COVER_MAX = 360
    _COMPACT_COVER_SHARED = 240

    def _fit_compact_cover(self):
        if not hasattr(self, "_lyrics_scroll"):  # mid-construction
            return
        if self._phone_on:
            # The phone player owns which surface shows and the cover size
            # (also re-asserts its surface after a lyrics / mode update).
            self._phone_apply_surface()
            return
        side = type(self).COVER_SIZE
        if hasattr(self, "_hsplit") and not getattr(self, "_is_compact", False):
            # Terminal look: the art fills its block (august: bigger art),
            # within what the block's height leaves for the info below.
            block = self._left_block
            avail_w = block.width() - 2 * 12 - 2 * 20
            # What sits under the cover (title, artist, spacing) is measured
            # from the layout, not guessed, so the art only gives way when
            # the block really runs out of height.
            below = max(0, self._left_v.sizeHint().height() - self._cover.height())
            avail_h = block.height() - 2 * 12 - below
            side = max(side, min(560, avail_w, avail_h))
        elif getattr(self, "_is_compact", False):
            sharing = self._lyrics_scroll.isVisibleTo(self._left_pane) or (
                self._visualizer_widget is not None
                and self._visualizer_widget.isVisibleTo(self._left_pane)
            )
            cap = self._COMPACT_COVER_SHARED if sharing else self._COMPACT_COVER_MAX
            avail = self.width() - 2 * 12 - 24
            side = max(side, min(cap, int(avail * 0.85)))
        if side == self._cover.width():
            return
        # Instance attribute shadows the class default, so every fetch /
        # rescale path that reads self.COVER_SIZE follows the new size.
        self.COVER_SIZE = side
        self._cover.setFixedSize(side, side)
        orig = getattr(self, "_cover_orig", None)
        if orig is not None and not orig.isNull():
            self._on_cover_loaded(orig)

    def resizeEvent(self, e):  # noqa: N802 — Qt override
        super().resizeEvent(e)
        self._fit_compact_cover()

    # ── Left pane (cover + metadata + lyrics) ───────────────────────────────

    # Index of the leading stretch item in the left pane's vbox (after
    # the 6px top spacer). Claimed only when there are no lyrics on
    # screen — see _update_lyrics_visibility.
    _LEFT_TOP_STRETCH_IDX = 1

    def _build_left_pane(self) -> QWidget:
        pane = QWidget()
        v = QVBoxLayout(pane)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self._left_v = v
        # Lock the cover + header block at its natural minimum height so a
        # squeezed window can't collapse the title up into the album art.
        # Cover (COVER_SIZE) + spacing (20) + title row (~30) + subtitle
        # (~20) + meta (~16) + SPACE_MD + Play CTA (~36) + toggle/buffer
        # (~30). When the window goes below the resulting outer minimum
        # the bottom of the page tucks under the transport bar instead of
        # the inner widgets fighting for the same pixels.
        pane.setMinimumHeight(self.COVER_SIZE + 160)

        # No in-page back button — the top-bar's chrome back arrow is
        # the single source of "go back" and dismiss_requested is fired
        # via the top-bar nav stack (see jellytoast.app._dismiss_now_playing).

        # Small breathing room from the window chrome. The cover/header
        # block stays pinned to the top regardless of lyrics state — the
        # leading stretch (_LEFT_TOP_STRETCH_IDX) is a permanent 0 so the
        # block doesn't bounce when lyrics flip on/off or when preview
        # mode swaps in/out the Play CTA below. Lyrics scroll (stretch
        # 100) takes all the slack underneath.
        v.addSpacing(6)
        v.addStretch(0)

        # Cover — square, soft drop-shadow. The shadow is what reads
        # as "this is a real album object" against the frosted body;
        # without it the cover looks flat-pasted.
        self._cover = QLabel()
        self._cover.setFixedSize(self.COVER_SIZE, self.COVER_SIZE)
        self._cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # No background / border-radius — the pixmap itself carries the
        # rounded corners from load_image_async, and a transparent label
        # means there's no visible frame around it on a fractional-DPR
        # screen where the pixmap can fall a hair short of COVER_SIZE.
        self._cover.setStyleSheet("background: transparent;")
        if not _look_mod.terminal():  # the terminal look: flat, square art
            shadow = QGraphicsDropShadowEffect(self._cover)
            shadow.setBlurRadius(32)
            shadow.setColor(QColor(0, 0, 0, 115))  # ≈ rgba(0,0,0,0.45)
            shadow.setOffset(0, 12)
            self._cover.setGraphicsEffect(shadow)

        # Heart + download are hover-revealed corner overlays on the
        # cover itself — BR is the favorite heart, BL is the download
        # control (which auto-promotes to always-visible while a job
        # is in flight so the progress ring is legible without forcing
        # the user to hover). Matches the library tile pattern from
        # library_grid._paint_corner_button.
        self._fav_cta = CoverOverlayButton(
            self._cover,
            size=32,
            margin=10,
            bordered=False,
        )
        _stamp_fav(self._fav_cta, False)
        self._fav_cta.setIconSize(QSize(16, 16))
        self._fav_cta.setToolTip(self.tr("Favorite"))

        self._download_cta = _DownloadButton(self._cover)

        cover_row = QHBoxLayout()
        cover_row.setSpacing(SPACE_MD)
        cover_row.addStretch(1)
        cover_row.addWidget(self._cover)
        cover_row.addStretch(1)
        v.addLayout(cover_row)
        self._left_cover_row = cover_row  # np_phone hands the cover back here
        v.addSpacing(20)

        # Lyrics own the moment; title is the label.
        # Pin title and subtitle to their natural height — without this
        # QLabel's default Preferred vertical policy lets them grow into
        # any unclaimed space (e.g. when lyrics are hidden), pulling
        # them away from the cover and away from the CTAs below them.
        self._title = QLabel(self.tr("Nothing playing"))
        self._title.setFont(font(TYPE_TITLE))
        # Idle styling — TEXT_DIM-equivalent so the placeholder reads
        # as inactive. _refresh_now_playing swaps to the bright
        # color when a real track lands.
        self._title.setStyleSheet(f"color: {IDLE_TEXT};")
        self._title.setWordWrap(True)
        self._title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._title.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

        self._subtitle = QLabel("")
        self._subtitle.setFont(font(TYPE_CAPTION))
        self._subtitle.setStyleSheet(f"color: {ink_alpha(0.62)};")
        self._subtitle.setTextFormat(Qt.TextFormat.RichText)
        # An album preview's artist is a link to their page (_artist_link).
        self._subtitle.linkActivated.connect(self.artist_browse_requested)
        self._subtitle.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._subtitle.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

        # Classical work / movement (OpenSubsonic works + movements) —
        # live tracks only, hidden when the track carries none.
        self._work_line = QLabel("")
        self._work_line.setFont(font(TYPE_CAPTION))
        self._work_line.setStyleSheet(f"color: {ink_alpha(0.50)};")
        self._work_line.setWordWrap(True)
        self._work_line.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._work_line.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self._work_line.setVisible(False)

        # Tertiary line under the subtitle — track count + total
        # runtime, only shown in preview mode where the page
        # represents a whole album / playlist rather than a single
        # active track. Uses the MICRO tier with all-caps + a wider
        # letter-spacing so it reads as metadata rather than a
        # header.
        self._meta_line = QLabel("")
        self._meta_line.setFont(font(TYPE_MICRO))
        self._meta_line.setStyleSheet(f"color: {ink_alpha(0.42)}; letter-spacing: 0.6px;")
        self._meta_line.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._meta_line.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Fixed,
        )
        self._meta_line.setVisible(False)
        # Build the bare info column here so the CTA-row construction
        # below can flank it with download (left) + heart (right). Wiring
        # the flankers into the same row leaves the vertical band under
        # the cover for lyrics rather than a 3-button strip.
        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 0, 0, 0)
        info_col.setSpacing(0)
        info_col.addWidget(self._title)
        info_col.addSpacing(4)
        info_col.addWidget(self._subtitle)
        info_col.addWidget(self._work_line)
        info_col.addWidget(self._meta_line)
        self._info_col = info_col

        # ── CTAs ────────────────────────────────────────────────────────
        # Heart and download flank the title/artist info row, freeing
        # the vertical strip for lyrics. Play button visible *only in
        # preview mode* — clicking it installs the previewed album as
        # the live queue and starts playback (the page transitions back
        # to live mode automatically on playback_started). In live mode
        # there's no Play here — the bottom transport bar already plays.
        self._play_cta = QPushButton(self.tr(" Play"))
        self._play_cta.setIconSize(QSize(16, 16))
        self._stamp_play_cta()
        self._play_cta.setCursor(Qt.CursorShape.PointingHandCursor)
        # StrongFocus so keyboard users who arrive at this page via
        # Enter-on-album-tile land here — pressing Enter again then
        # starts playback. button_qss(BTN_PRIMARY) renders a visible
        # focus state via Qt's default focus rect on top of the fill.
        self._play_cta.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        from jellytoast import touch as _touch

        if _touch.phone_ui():  # no keyboard nav on a phone: no focus outline
            self._play_cta.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._play_cta.clicked.connect(self._on_play_preview)
        self._play_cta.hide()  # shown by _update_cta_visibility in preview mode
        # Down arrow on the focused Play CTA dives into the track
        # list — keyboard parity for the visual layout (Play above
        # the track rows). Focus then sits on the first track and
        # arrow keys step row-to-row from there.
        self._play_cta.keyPressEvent = self._on_play_cta_key

        # Heart + download are constructed up by the cover row (they
        # flank the art there). Wire their click handlers here so the
        # ordering of slots stays grouped with the rest of the CTAs.
        self._fav_cta.clicked.connect(self._on_favorite_cta)
        self._download_cta.clicked.connect(self._on_download_cta)

        # Info row holds just the title/subtitle/meta column — heart and
        # download have moved up to flank the cover, so this row stays
        # naturally centered under the art.
        info_row = QHBoxLayout()
        info_row.setSpacing(SPACE_SM)
        info_row.setContentsMargins(0, 0, 0, 0)
        info_row.addStretch(1)
        info_row.addLayout(self._info_col)
        info_row.addStretch(1)
        v.addLayout(info_row)
        v.addSpacing(SPACE_MD)

        # Phone width: the transport bar steps shuffle / repeat / the sleep
        # timer out (it has no room); this row carries whichever it hid.
        # The buttons drive the bar's own (hidden) controls, so there is one
        # source of truth — see attach_transport_bar.
        self._stepped_row = QWidget()
        stepped = QHBoxLayout(self._stepped_row)
        stepped.setContentsMargins(0, 0, 0, 0)
        stepped.setSpacing(SPACE_MD)
        stepped.addStretch(1)
        self._stepped_btns = {}
        for key, glyph, tip in (
            ("shuffle", "shuffle", self.tr("Shuffle")),
            ("repeat", "repeat", self.tr("Repeat")),
            ("sleep", "moon", self.tr("Sleep timer")),
            ("cast", "cast", self.tr("Cast")),
        ):
            btn = IconButton()
            btn.setIcon(icon(glyph))
            btn.setIconSize(QSize(20, 20))
            btn.setFixedSize(44, 44)  # comfortable touch target
            btn.setToolTip(tip)
            btn.setStyleSheet(button_qss(BTN_ICON))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, k=key: self._on_stepped_clicked(k))
            stepped.addWidget(btn)
            self._stepped_btns[key] = btn
        # Long-press / right-click: the bar's quick cast menu, as on its own
        # cast button.
        cast_copy = self._stepped_btns["cast"]
        cast_copy.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        cast_copy.customContextMenuRequested.connect(
            lambda pos: self._transport_bar is not None
            and self._transport_bar.cast_context_requested.emit(cast_copy.mapToGlobal(pos))
        )
        stepped.addStretch(1)
        self._stepped_row.setVisible(False)
        self._transport_bar = None
        v.addWidget(self._stepped_row)

        # Play CTA gets its own centered row below the info — only the
        # purple primary button lives here in preview mode, with no
        # flankers crowding it.
        cta_row = QHBoxLayout()
        cta_row.setSpacing(SPACE_MD)
        cta_row.setContentsMargins(0, 0, 0, 0)
        cta_row.addStretch(1)
        cta_row.addWidget(self._play_cta)
        cta_row.addStretch(1)
        v.addLayout(cta_row)
        v.addSpacing(SPACE_SM)

        # ── Lyrics toggle row ───────────────────────────────────────────
        # Small text button right-above the lyrics scroll. Hidden in
        # preview mode (lyrics aren't relevant when not listening) and
        # when the active track has no lyrics at all.
        toggle_row = QHBoxLayout()
        toggle_row.setContentsMargins(SPACE_LG, 0, SPACE_LG, 0)
        toggle_row.setSpacing(0)
        toggle_row.addStretch(1)
        self._lyrics_toggle_btn = QPushButton(self.tr("Hide lyrics"))
        self._lyrics_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._lyrics_toggle_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._lyrics_toggle_btn.setStyleSheet(_lyrics_caption_btn_qss())
        if is_mobile_shell():
            self._lyrics_toggle_btn.setMinimumHeight(44)  # touch target
        self._lyrics_toggle_btn.clicked.connect(self._toggle_lyrics)
        toggle_row.addWidget(self._lyrics_toggle_btn)
        v.addLayout(toggle_row)
        # Hover-only visibility — eligibility (live mode + has lyrics)
        # comes from _refresh_lyrics_visibility; this layer adds a hover
        # gate so the toggle stays out of the way when the user isn't
        # interacting with the lyrics area. Default state is hidden.
        self._lyrics_toggle_btn.hide()
        self._lyrics_toggle_eligible = False
        self._lyrics_toggle_hovered = False
        self._lyrics_toggle_hide_timer = QTimer(self)
        self._lyrics_toggle_hide_timer.setSingleShot(True)
        self._lyrics_toggle_hide_timer.setInterval(150)
        self._lyrics_toggle_hide_timer.timeout.connect(self._on_lyrics_hover_grace_done)

        # Live button row — sits just under the lyrics toggle, same
        # subtle styling so the two read as a stacked control cluster.
        # Visible only when the user has manually scrolled away from
        # the auto-tracked active line; click → re-snap.
        live_row = QHBoxLayout()
        live_row.setContentsMargins(SPACE_LG, 0, SPACE_LG, 0)
        live_row.setSpacing(0)
        live_row.addStretch(1)
        self._live_btn = QPushButton(self.tr("● Live"))
        self._live_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._live_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._live_btn.setStyleSheet(_lyrics_caption_btn_qss())
        self._live_btn.clicked.connect(self._resnap_to_live)
        self._live_btn.hide()
        live_row.addWidget(self._live_btn)
        v.addLayout(live_row)
        self._left_live_row = live_row

        # Lyrics scroll area — fills the remaining vertical space.
        self._lyrics_scroll = QScrollArea(self)
        self._lyrics_scroll.setWidgetResizable(True)
        self._lyrics_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._lyrics_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        # Flatten viewport first-paint — see feedback_wayland_flash_diagnostics.
        _vp = self._lyrics_scroll.viewport()
        _vp.setAutoFillBackground(False)
        _vp.setBackgroundRole(QPalette.ColorRole.NoRole)
        self._lyrics_container = QWidget()
        self._lyrics_container.setStyleSheet("background: transparent;")
        self._lyrics_layout = QVBoxLayout(self._lyrics_container)
        # Generous left padding so the active line breathes; we
        # left-align the lyrics like Apple Music macOS rather than
        # center, which reads better as verse on a wide pane.
        self._lyrics_layout.setContentsMargins(24, 8, 24, 24)
        self._lyrics_layout.setSpacing(0)
        self._lyrics_layout.addStretch(1)
        self._lyrics_scroll.setWidget(self._lyrics_container)
        # Hover gate for the toggle button + lyrics-area Enter/Leave —
        # mouse inside ANY left-pane content surface (scroll, cover,
        # visualizer when built) OR the toggle button itself counts as
        # hovered. The cover + visualizer wires break the chicken-and-
        # egg in cover/visualizer mode where the scroll is hidden and
        # the button starts invisible.
        self._lyrics_scroll.installEventFilter(self)
        self._lyrics_toggle_btn.installEventFilter(self)
        self._cover.installEventFilter(self)
        # High stretch so the lyrics scroll dominates available vertical
        # space when visible, plus a low-stretch trailing absorber that
        # claims the leftover when lyrics is hidden. This keeps the
        # widgets above (cover, title, subtitle, CTAs, toggle, live)
        # at stable y-positions across toggle — without the trailing
        # stretch, hiding the lyrics removes the only stretch claimer
        # and Qt redistributes the leftover space among the remaining
        # widgets, sliding everything around.
        v.addWidget(self._lyrics_scroll, 100)
        self._lyrics_home_idx = v.indexOf(self._lyrics_scroll)
        v.addStretch(1)

        # Smooth-scroll animation on the lyrics scrollbar — used by the
        # synced-lyrics auto-scroll. 300ms ease-out per the design pass.
        self._lyrics_anim = QPropertyAnimation(
            self._lyrics_scroll.verticalScrollBar(), b"value", self
        )
        self._lyrics_anim.setDuration(300)
        self._lyrics_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        # When the smooth scroll finishes, drop the auto-scroll flag so
        # the next valueChanged event is correctly attributed to the user.
        self._lyrics_anim.finished.connect(lambda: setattr(self, "_lyric_scroll_is_auto", False))
        # Watch the scrollbar to detect manual user scrolls — if the
        # user grabs the bar (or wheels in the viewport), we surface the
        # "Live" button so they can re-snap to the active line.
        self._lyrics_scroll.verticalScrollBar().valueChanged.connect(self._on_lyrics_scrolled)

        return pane

    # ── Right pane (track list / queue) ─────────────────────────────────────

    def _build_right_pane(self) -> QWidget:
        pane = QWidget()
        v = QVBoxLayout(pane)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        # Single small ALL-CAPS kicker. The left pane already carries
        # the title/artist; a redundant big "Album / 19" header on the
        # right just clutters. The kicker tells the user *what kind* of
        # context they're looking at and what its source is — see the
        # text built in _refresh_track_list().
        # type_qss(TYPE_MICRO) (rather than font(TYPE_MICRO)) so that the
        # kind/source-label concatenation in _refresh_track_list ("ALBUM ·
        # Currents") keeps its mixed casing — QFont's AllUppercase would
        # force-uppercase the source label too.
        self._right_kicker = QLabel(_cc(self.tr("UP NEXT")))
        # Bumped from TYPE_MICRO (11px) to 13px bold so the kicker
        # reads as a real heading at glance distance, brighter color
        # (0.55 → 0.78) so it doesn't disappear against the frosted
        # background. Letter-spacing stays out of QSS — Qt stylesheets
        # ignore that property; the all-caps source strings carry the
        # visual rhythm without it.
        self._right_kicker.setStyleSheet(
            f"color: {ink_alpha(0.78)}; {type_qss(TYPE_BODY)} font-weight: 700;"
        )
        # Left-align with the row's title column. _TrackRow's layout
        # is contentsMargins(12, 0, 12, 0) + 32 wide index + 14 spacing
        # = 58px from the row's left edge to the title text. Match that
        # so the kicker sits directly above where titles start, not
        # centered above the whole pane.
        self._right_kicker.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self._right_kicker.setContentsMargins(58, 4, 12, 0)
        v.addWidget(self._right_kicker)
        v.addSpacing(16)

        # Track list — model/view/delegate. The view's own scroll bar
        # replaces the legacy QScrollArea wrapper; install_autofade_
        # scrollbars handles the fade behavior. _list_container is
        # kept as an attribute name (== the view) so existing call
        # sites that reference it stay valid.
        from jellytoast.ui_helpers import install_autofade_scrollbars

        self._tracks_model = _TracksModel(self)
        self._tracks_delegate = _TrackDelegate(self)
        self._list_container = _TracksListView(
            self._tracks_model,
            self._tracks_delegate,
            self,
        )
        install_autofade_scrollbars(self._list_container)
        # Click on a row → jump to that play index.
        self._list_container.track_clicked.connect(self._on_row_clicked)
        # Drag start/end → flip the kicker to "QUEUE" during drag.
        self._list_container.drag_state_changed.connect(self._on_drag_state_changed)
        # Right-click → context menu (Play next / Add to queue /
        # Remove from queue).
        self._list_container.track_context_menu.connect(self._on_track_context_menu)
        # Drag-reorder → commit to the queue (the page maps source-order
        # display rows back to play-order by Id; see _on_reorder_requested).
        self._list_container.reorder_requested.connect(self._on_reorder_requested)
        # Live-accent: delegate re-reads ACCENT on every paint, so a
        # theme change just needs viewport().update().
        self.bus.theme_changed.connect(self._list_container.viewport().update)
        # Stack the track list with an empty-state surface so a queue
        # that resolves to zero tracks (no current playback yet,
        # cleared "Up Next") reads as "nothing queued — go browse"
        # instead of a silent blank.
        self._tracks_empty_state = EmptyState(
            glyph="♪",
            headline=self.tr("Nothing queued"),
            sub=self.tr("Pick an album, playlist, or song to start the queue."),
            parent=self,
        )
        self._tracks_stack = QStackedWidget()
        self._tracks_stack.setStyleSheet("background: transparent;")
        self._tracks_stack.addWidget(self._list_container)
        self._tracks_stack.addWidget(self._tracks_empty_state)
        v.addWidget(self._tracks_stack, 1)

        return pane

    # ── Bus wiring ──────────────────────────────────────────────────────────

    def _connect_bus(self):
        self.bus.width_class_changed.connect(self._apply_width_class)
        self.bus.playback_started.connect(self._on_playback_started)
        self.bus.playback_stopped.connect(self._on_playback_stopped)
        # Settings → "Refresh album art" — re-fetch the current track's
        # cover so server-side art changes appear without a track skip.
        self.bus.image_cache_cleared.connect(
            self._on_image_cache_cleared,
        )
        self.bus.queue_changed.connect(self._on_queue_changed)
        self.bus.queue_context_changed.connect(self._on_context_changed)
        # Unified radio rendering — see jellytoast/radio_state.py. One
        # handler drives the whole page's radio render (cover, title,
        # subtitle, LIVE · station meta line) from a single dataclass.
        self.bus.radio_state_changed.connect(self._on_radio_state)
        self._is_radio: bool = False
        self._radio_station_name: str = ""
        # Seed from the current snapshot so a page constructed
        # mid-session (user opens NowPlayingPage after radio started)
        # picks up the in-flight state without waiting for the next
        # bus event.
        from jellytoast import radio_state as _radio_state

        seed = _radio_state.current()
        if seed is not None:
            self._on_radio_state(seed)
        self.bus.position_updated.connect(self._on_position_updated)
        self.bus.favorite_toggled.connect(self._on_favorite_toggled)
        self.bus.lyrics_font_size_changed.connect(self._on_lyrics_font_size_changed)
        # Download progress for the album-view download CTA — filtered
        # to the previewed item in the handler.
        self.bus.download_progress.connect(self._on_download_progress)
        # Cover-art prefetch for the next-up track — same pattern as
        # the bar / mini player. See feedback_now_playing_cover_pipeline.
        self.bus.queue_prefetch_request.connect(self._prefetch_cover)
        # Live-accent: walk every visible track row and refresh the
        # active-row tint, plus restamp the heart CTA from current
        # state. The track-row CSS staticmethods now re-read ACCENT
        # at call time so a fresh _reapply_styling() picks up the new
        # colour.
        self.bus.theme_changed.connect(self._reapply_theme)
        # Cross-DPR cover refresh — re-issue the main cover load when
        # the user moves the window to a different-scale monitor so
        # the result is sized for the new physical target.
        self.bus.dpr_changed.connect(self._on_dpr_changed)
        # Internal async-result signals — preview meta / tracks land on
        # the GUI thread via these. Wired here (one-time) so the slots
        # are connected before the first load_preview() can fire.
        self._lyrics_loaded.connect(self._on_lyrics_loaded)
        self._preview_meta_loaded.connect(self._on_preview_meta_loaded)
        self._preview_tracks_loaded.connect(self._on_preview_tracks_loaded)

    def _on_dpr_changed(self):
        # If we're showing a preview, re-fire the preview cover load;
        # otherwise re-fire the live now-playing cover load. Either
        # path goes through load_image_async at the new physical
        # target so the resulting pixmap is correctly sized.
        if self._preview_id:
            # Re-issue ONLY the preview cover at the new physical target.
            # Going back through load_preview() is dead here: its
            # early-return guard fires on the unchanged id+kind+meta, so
            # the cover never re-fetched at the new DPR (and it would also
            # incur wasted get_item/get_tracks round-trips). Replicate the
            # cover-load block from _on_preview_meta_loaded directly.
            if self._preview_meta:
                dpr = dpr_bucket(screen_dpr(self))
                target_phys = max(self.COVER_SIZE, int(round(self.COVER_SIZE * dpr)))
                radius_phys = int(round((0 if _look_mod.terminal() else 12) * dpr))
                server_px = max(512, target_phys)
                cover_url = self.api.get_image_url(self._preview_id, "Primary", server_px)
                if cover_url:
                    load_image_async(
                        f"{art_stem(self._preview_id, (self._preview_meta.get('ImageTags') or {}).get('Primary', ''))}"
                        f"|nppage",
                        cover_url,
                        target_phys,
                        target_phys,
                        self._on_cover_loaded,
                        rounded_radius=radius_phys,
                        on_error=lambda: None,
                    )
            return
        np = get_now_playing()
        if np.item_id:
            self._refresh_now_playing(np)

    def _reapply_theme(self):
        """Full theme re-stamp on theme_changed.

        The track-list delegate re-reads tokens every paint, so a
        viewport invalidate (wired in _connect_bus) covers the rows.
        This handler covers the chrome the delegate doesn't: the
        favourite / play CTAs and the metadata text whose colour QSS
        is baked at construction."""
        from jellytoast import ui_helpers as _u

        # Favourite + play state — from preview meta if previewing,
        # otherwise the live SOURCE-collection fav state (the CTA
        # favourites the album/playlist, not the active track, so this
        # tracks _live_source_fav rather than np.is_favorite).
        if self._preview_id:
            cur_fav = bool((self._preview_meta.get("UserData") or {}).get("IsFavorite", False))
            has_track = True
        else:
            np = get_now_playing()
            cur_fav = self._live_source_fav
            has_track = bool(np.item_id)
        _stamp_fav(self._fav_cta, cur_fav)
        # Play CTA — re-issue the glyph in the new tint + re-stamp the
        # accent button QSS.
        self._stamp_play_cta()
        # Metadata text — colour QSS is baked at construction, so a
        # theme switch with no track change otherwise leaves it stale.
        self._subtitle.setStyleSheet(f"color: {ink_alpha(0.62)};")
        self._work_line.setStyleSheet(f"color: {ink_alpha(0.50)};")
        self._restyle_compact_tabs()
        if self._phone_built:
            self._phone_restyle()
        for btn in self._stepped_btns.values():
            btn.setStyleSheet(button_qss(BTN_ICON))
        self._refresh_stepped_icons()
        self._meta_line.setStyleSheet(
            f"color: {ink_alpha(0.42)}; letter-spacing: 0.6px;"
        )
        self._title.setStyleSheet(
            f"color: {ink_alpha(0.95) if has_track else _u.IDLE_TEXT};"
        )
        # Right-pane kicker ("ALBUM · 19") — colour QSS baked at
        # construction, same staleness as the metadata text above.
        self._right_kicker.setStyleSheet(
            f"color: {ink_alpha(0.78)}; {type_qss(TYPE_BODY)} font-weight: 700;"
        )
        # Lyrics caption buttons ("Hide lyrics" / "● Live") — faint-ink
        # QSS baked at construction, so re-stamp to the live family.
        self._lyrics_toggle_btn.setStyleSheet(_lyrics_caption_btn_qss())
        self._live_btn.setStyleSheet(_lyrics_caption_btn_qss())
        # Lyrics body — unsynced lines + the status fallback label bake
        # ink at build time (synced lines self-correct on the next
        # position tick). _LyricsMixin handles the re-stamp.
        self._restamp_lyrics_theme()

    @Slot(object)
    def _prefetch_cover(self, np):
        if np is None:
            return
        image_id = getattr(np, "image_id", "") or getattr(np, "item_id", "")
        if not image_id:
            return
        # HiDPI: target physical pixels for the cache + rounded radius
        # so the live load (which uses identical keying) lands on the
        # same slot. _on_cover_loaded tags the result with raw DPR.
        # dpr_bucket here so the disk-cache key doesn't fragment across
        # Wayland fractional-scale jitter.
        dpr = dpr_bucket(screen_dpr(self))
        target_phys = max(self.COVER_SIZE, int(round(self.COVER_SIZE * dpr)))
        radius_phys = int(round((0 if _look_mod.terminal() else 12) * dpr))
        server_px = max(512, target_phys)
        url = self.api.get_image_url(image_id, "Primary", server_px)
        if not url:
            return
        load_image_async(
            f"{np_art_stem(np)}|nppage",
            url,
            target_phys,
            target_phys,
            lambda _pix: None,
            rounded_radius=radius_phys,
            on_error=lambda: None,
        )

    @Slot(object)
    def _on_playback_started(self, np: NowPlaying):
        # In preview mode the page is showing a different album — only
        # update the now-playing data when we're in live mode.
        if self._preview_id:
            return
        self._refresh_now_playing(np)

    def _on_image_cache_cleared(self):
        # Same logic as a playback-start: re-render the current track's
        # cover. Preview mode shows a different album, so its art
        # comes back on the next preview navigation rather than now.
        if self._preview_id:
            return
        np = get_now_playing()
        if np.item_id or np.image_id:
            self._refresh_now_playing(np)

    @Slot()
    def _on_playback_stopped(self):
        if self._preview_id:
            return
        from jellytoast import ui_helpers as _u

        self._title.setText(self.tr("Nothing playing"))
        # Re-dim the title to the idle styling (the active-track
        # path in _refresh_now_playing brightens it back). Read the live
        # ui_helpers token so a dark↔light flip while idle re-stamps it.
        self._title.setStyleSheet(f"color: {_u.IDLE_TEXT};")
        self._subtitle.setText("")
        self._set_work_line("")
        self._cover.clear()
        self._cover_orig = None
        self._set_lyrics_text("")

    def _on_drag_state_changed(self, dragging: bool):
        """Called by the track list view on begin/end drag. The right-
        pane kicker should read "QUEUE" the moment the user starts
        dragging — even before the drop completes — because a drag-in-
        progress conceptually breaks the source ordering. On drag end
        the regular logic in _refresh_track_list picks the correct
        label (ALBUM / PLAYLIST / QUEUE if modified)."""
        if dragging:
            self._right_kicker.setText(_cc(self.tr("QUEUE")))
        elif not self._preview_id:
            self._refresh_track_list()

    @Slot(list, int)
    def _on_queue_changed(self, _items: list, _index: int):
        # Preview mode is browsing a different list — ignore live-queue
        # mutations until the user exits preview.
        if self._preview_id:
            return
        # Defer if a drag is in flight. ``move_item`` runs synchronously
        # inside ``dropEvent`` and re-emits ``queue_changed`` before
        # the drag fully unwinds — re-rendering here would delete the
        # source row mid-drag, stranding our _ghost_row reference and
        # leaving the new rows in an inconsistent state.
        # ``_on_drag_state_changed`` re-renders unconditionally on drag end.
        if self._list_container.is_dragging():
            return
        self._refresh_track_list()

    @Slot(object)
    def _on_context_changed(self, ctx: QueueContext):
        # The live queue source changed — drop the cached source-fav
        # state so a new album/playlist doesn't inherit the previous
        # one's filled heart. QueueContext carries no fav flag, so the
        # conservative default is unfavourited; an external favourite
        # event (favorite_toggled) re-fills it if warranted. Done before
        # the preview/drag short-circuits because the live source's
        # identity changed regardless of which surface is on screen.
        self._live_source_fav = False
        # Fetch the new source's REAL favourite state so the heart is
        # correct on load — an already-favourited album/playlist must
        # show a filled heart without waiting for the user to interact or
        # for an external favorite_toggled event. The async result is
        # staleness-guarded in _apply_live_source_fav against a later
        # source change. Fires regardless of preview/drag (so the live
        # state is right the moment the user returns to live).
        src = ctx.source_id if ctx else ""
        if src:
            run_async(
                self.api.get_item,
                src,
                on_result=lambda meta, sid=src: self._apply_live_source_fav(sid, meta),
                on_error=lambda _e: None,
            )
        # The radio-specific rendering lives in _on_radio_state below;
        # this slot only needs to refresh the track list (which is
        # gated on preview mode + drag state).
        if self._preview_id:
            return
        if self._list_container.is_dragging():
            return
        self._refresh_track_list()

    def _apply_live_source_fav(self, source_id: str, meta: Optional[Dict]):
        """Apply a fetched live-source favourite state to the page.

        Staleness-guarded: a fetch for a source the user has since moved
        off (a new album/playlist became the live source while this was
        in flight) is dropped, so a slow reply can't clobber the current
        source's heart."""
        if source_id != self.queue_mgr.context.source_id:
            return
        self._live_source_fav = bool(
            ((meta or {}).get("UserData") or {}).get("IsFavorite", False)
        )
        self._refresh_fav_cta_icon()

    def _refresh_fav_cta_icon(self):
        """Re-stamp the favourite CTA glyph from the authoritative
        source-fav state — ``_preview_meta`` while previewing, otherwise
        ``_live_source_fav``. One reader so every entry point (theme
        reapply, context change, external toggle, preview exit) stays
        consistent."""
        if self._preview_id:
            cur_fav = bool((self._preview_meta.get("UserData") or {}).get("IsFavorite", False))
        else:
            cur_fav = self._live_source_fav
        _stamp_fav(self._fav_cta, cur_fav)

    @Slot(object)
    def _on_radio_state(self, state):
        """Unified radio renderer — receives a ``radio_state.RadioState``
        snapshot (or ``None`` to clear). Same render contract as the
        NP bar + mini player: title = song-or-station, subtitle =
        artist, meta-line = LIVE · station, cover = per-track art or
        station logo. Preview mode short-circuits since the user is
        browsing a different surface."""
        if state is None:
            self._is_radio = False
            self._radio_station_name = ""
            self._refresh_meta_line()
            return

        self._is_radio = True
        self._radio_station_name = state.station_name
        if self._preview_id:
            # Preview is browsing a different album — keep the radio
            # state internally (so a future toggle back to live mode
            # picks up correctly) but don't repaint over the preview.
            self._refresh_meta_line()
            return

        # Title + subtitle.
        self._title.setText(state.display_title or self.tr("Unknown"))
        self._title.setStyleSheet(f"color: {ink_alpha(0.95)};")
        if state.display_subtitle:
            self._subtitle.setText(state.display_subtitle)
        else:
            self._subtitle.setText("")
        self._set_work_line("")

        # Cover.
        cover_url = state.display_cover_url
        if cover_url:
            self._load_radio_cover(cover_url)

        # LIVE · station badge in the meta line.
        self._refresh_meta_line()

    def _load_radio_cover(self, url: str) -> None:
        if not url:
            return
        dpr = dpr_bucket(screen_dpr(self))
        target_phys = max(self.COVER_SIZE, int(round(self.COVER_SIZE * dpr)))
        radius_phys = int(round((0 if _look_mod.terminal() else 12) * dpr))
        load_image_async(
            f"radio:{url}|nppage",
            url,
            target_phys,
            target_phys,
            self._on_cover_loaded,
            rounded_radius=radius_phys,
            on_error=lambda: None,
            priority="high",
        )

    @Slot(str, bool)
    def _on_favorite_toggled(self, item_id: str, fav: bool):
        # Sync the heart icon when the live queue's source (album /
        # playlist) is favorited from another client (a phone app,
        # Jellyfin Web in a browser, another machine) — or by our own
        # CTA, which re-emits through here so the live-source fav state
        # stays authoritative.
        live_source = self.queue_mgr.context.source_id
        if item_id and item_id == live_source:
            # Keep the live-source authority current even while a
            # preview is open, so toggling back to live reads right.
            self._live_source_fav = fav
        target = self._preview_id or live_source
        if item_id == target:
            _stamp_fav(self._fav_cta, fav)

    # ── Updaters ────────────────────────────────────────────────────────────

    def _refresh_now_playing(self, np: NowPlaying):
        if not np.item_id:
            return
        # Radio mode is owned entirely by ``_on_radio_state``. Skip the
        # rest of this method so a subsequent playback_started (which
        # carries the synthetic station id + np.title=station name)
        # can't clobber the song / artist / per-track art we just
        # rendered. The radio state's own emissions repaint when ICY
        # / cover-lookup events land.
        if getattr(self, "_is_radio", False):
            return
        self._title.setText(np.title or self.tr("Unknown"))
        # Brighten the title — _on_playback_stopped dims it for the
        # "Nothing playing" idle state; an active track needs the
        # full-weight color.
        self._title.setStyleSheet(f"color: {ink_alpha(0.95)};")
        bits = []
        if np.subtitle:
            bits.append(np.subtitle)
        if np.album:
            bits.append(np.album)
        # Render the bullet at lower opacity so the eye reads "Artist · Album"
        # as a single phrase. setTextFormat(RichText) is set in _build.
        if bits:
            sep = f'<span style="color: {ink_alpha(0.40)};"> · </span>'
            self._subtitle.setText(sep.join(bits))
        else:
            self._subtitle.setText("")
        self._set_work_line(classical_work_line(np.raw or {}, np.title))

        image_id = np.image_id or np.item_id
        if image_id and not getattr(self, "_is_radio", False):
            # Build our own URL at the page's target size — see the
            # bar's _on_started for why we don't reuse np.thumb_url.
            # Radio mode skips this entirely — _on_context_changed
            # owns the cover (station logo + per-track MusicBrainz
            # art); the synthetic station id has no provider image.
            # 512 covers a 200-logical cover at 2× DPR with headroom;
            # at 3+× we bump the server request past 512 so the source
            # stays larger than the physical render target.
            dpr = dpr_bucket(screen_dpr(self))
            target_phys = max(self.COVER_SIZE, int(round(self.COVER_SIZE * dpr)))
            radius_phys = int(round((0 if _look_mod.terminal() else 12) * dpr))
            server_px = max(512, target_phys)
            url = self.api.get_image_url(image_id, "Primary", server_px)
            load_image_async(
                f"{np_art_stem(np)}|nppage",
                url,
                target_phys,
                target_phys,
                self._on_cover_loaded,
                rounded_radius=radius_phys,
                on_error=lambda: None,
                priority="high",
            )
        self._fetch_lyrics(np.item_id)

    def _set_work_line(self, text: str):
        self._work_line.setText(text)
        self._work_line.setVisible(bool(text))

    def _on_cover_loaded(self, pix: QPixmap):
        self._cover_orig = pix
        if pix.isNull():
            return
        # load_image_async fetched at the bucketed DPR (cache-friendly).
        # scale_pixmap_for_dpr re-scales to the *actual* screen DPR so
        # the pixmap fills COVER_SIZE logical points exactly — without
        # this, fractional-DPR screens would leave a few logical pixels
        # short and reveal whatever sits behind the cover.
        pix = scale_pixmap_for_dpr(pix, self.COVER_SIZE, screen_dpr(self))
        self._cover.setPixmap(pix)
        if self._phone_built:
            self._phone_refresh_thumb()

    def _refresh_track_list(self):
        # Preview mode short-circuits the queue-driven path: we render
        # the previewed item's tracks in source order and only highlight
        # a row if it matches the live now-playing track (which can
        # happen when the user previews the same album they're listening
        # to).
        if self._preview_id:
            label = self._preview_meta.get("Name", "") or self.tr("Loading…")
            # Kind-specific kicker (ALBUM / PLAYLIST / ARTIST) — the
            # "browsing vs now-playing" distinction lives in the top
            # bar now, so the kicker focuses on *what kind of content*
            # the user is looking at.
            preview_kicker = {
                "album": _cc(self.tr("ALBUM")),
                "playlist": _cc(self.tr("PLAYLIST")),
                "artist": self.tr("ARTIST"),
            }.get(self._preview_kind, self.tr("BROWSING"))
            self._right_kicker.setText(f"{preview_kicker}  ·  {label}")
            self._displayed_items_kind = "source"
            highlight_index = self._preview_current_highlight_index()
            # Album previews are by-definition single-artist; playlists
            # only show artists if they actually span more than one.
            is_album = self._preview_kind == QueueKind.ALBUM
            self._populate_rows(
                self._preview_tracks,
                show_artist=(
                    False if is_album else self._items_span_multiple_artists(self._preview_tracks)
                ),
                highlight_index=highlight_index,
                multi_disc_enabled=is_album,
            )
            return

        ctx = self.queue_mgr.context
        # Single ALL-CAPS kicker. When there's a human-readable source
        # (album / playlist name) we append it after the kind label —
        # "ALBUM · 19", "PLAYLIST · Coffeehouse" — so the user has the
        # full context in one glance without a separate big title.
        # Once the queue diverges from its source (user added a track,
        # dragged a row, removed an item) the queue is no longer a
        # faithful reflection of the source — the kicker collapses to
        # "QUEUE" so the label can't lie.
        is_modified = getattr(self.queue_mgr._q, "is_modified", False)
        if is_modified:
            self._right_kicker.setText(_cc(self.tr("QUEUE")))
        else:
            kind_label, default_label = {
                QueueKind.ALBUM: (_cc(self.tr("ALBUM")), "Album"),
                QueueKind.PLAYLIST: (_cc(self.tr("PLAYLIST")), "Playlist"),
                QueueKind.ARTIST: (self.tr("ARTIST"), "Artist"),
                QueueKind.SHUFFLE: (self.tr("LIBRARY SHUFFLE"), "Library shuffle"),
                QueueKind.SEARCH: (self.tr("SEARCH RESULTS"), "Search"),
                QueueKind.MANUAL: (_cc(self.tr("QUEUE")), "Up next"),
                QueueKind.INSTANT_MIX: (self.tr("INSTANT MIX"), "Instant mix"),
            }.get(ctx.kind, (_cc(self.tr("QUEUE")), "Up next"))
            if ctx.source_label and ctx.source_label != default_label:
                self._right_kicker.setText(f"{kind_label}  ·  {ctx.source_label}")
            else:
                self._right_kicker.setText(kind_label)

        # Pick the right items list per the context's natural ordering.
        # Source-order rendering (album / playlist track list) is only
        # honored while the queue is *pristine* — once the user has
        # added a track, dragged a row, or removed an item the queue
        # has diverged from the source and we render in play-order so
        # the drag visibly takes effect.
        if ctx.kind in _SOURCE_ORDER_KINDS and not is_modified:
            items = self.queue_mgr.original_items
            self._displayed_items_kind = "source"
            # In source-order mode the highlighted row is the
            # original_items index of the currently-playing track.
            current_orig_idx = self._current_original_index()
            highlight_index = current_orig_idx
        else:
            items = self.queue_mgr.queue  # play-order
            self._displayed_items_kind = "play"
            highlight_index = self.queue_mgr.current_index

        # Show the artist sub-line only when the queue actually spans
        # more than one artist. Previously this flipped on any
        # modified queue (drag-reorder, add-to-queue), which lit up
        # the sub-line under every track even when the user was just
        # reordering tracks within a single-artist album. Data-driven
        # check fires only when the queue genuinely crosses artists.
        show_artist = self._items_span_multiple_artists(items)
        # Disc dividers only apply to a *pristine* ALBUM context — once
        # the queue is reordered they no longer correspond to discs.
        multi_disc_enabled = ctx.kind == QueueKind.ALBUM and not is_modified

        self._populate_rows(items, show_artist, highlight_index, multi_disc_enabled)

    @staticmethod
    def _items_span_multiple_artists(items: List[Dict]) -> bool:
        """True iff the given track list contains tracks attributed to
        more than one AlbumArtist. Used to decide whether to render
        the per-row artist sub-line — single-artist queues hide it as
        redundant chrome."""
        seen = set()
        for t in items:
            artist = t.get("AlbumArtist") or ""
            if not artist:
                artists = t.get("Artists") or []
                if artists:
                    artist = artists[0] or ""
            seen.add((artist or "").strip().lower())
            if len(seen) > 1:
                return True
        return False

    def _preview_current_highlight_index(self) -> int:
        """If the live now-playing track happens to be in the previewed
        item's track list, return that row's index so we can highlight
        it. -1 if the previewed item doesn't contain the live track."""
        np = get_now_playing()
        cur_id = (np.item_id or "").lower() if np else ""
        if not cur_id or not self._preview_tracks:
            return -1
        for i, t in enumerate(self._preview_tracks):
            if (t.get("Id") or "").lower() == cur_id:
                return i
        return -1

    def _current_original_index(self) -> int:
        """Index into `original_items` of the currently-playing track —
        what the right pane should highlight when it's rendering source
        order. -1 if nothing is playing."""
        cur = self.queue_mgr.current_item
        if not cur:
            return -1
        target = (cur.get("Id") or "").lower()
        for i, it in enumerate(self.queue_mgr.original_items):
            if (it.get("Id") or "").lower() == target:
                return i
        return -1

    def _populate_rows(
        self,
        items: List[Dict],
        show_artist: bool,
        highlight_index: int,
        multi_disc_enabled: bool = False,
    ):
        """Drop the previous rendering and rebuild the model with the
        new items. Disc dividers only show in pristine multi-disc
        ALBUM context (caller flips multi_disc_enabled accordingly)
        and only when more than one disc is actually represented in
        the items."""
        # Multi-disc detection — only meaningful for ALBUM contexts. In
        # PLAYLIST / SHUFFLE / SEARCH views every track comes from a
        # different album with its own ParentIndexNumber, so grouping
        # by disc would produce an absurd "Disc 1, Disc 2, Disc 1, …"
        # interleave. Caller flips multi_disc_enabled only for ALBUM.
        disc_numbers = {int(t.get("ParentIndexNumber") or 1) for t in items}
        multi_disc = multi_disc_enabled and (
            len(disc_numbers) > 1 or any(d > 1 for d in disc_numbers)
        )
        drag_enabled = not bool(self._preview_id)
        self._tracks_model.set_state(
            items,
            highlight_index,
            show_artist,
            drag_enabled,
            multi_disc=multi_disc,
        )
        # Flip the track-list ↔ empty-state surface. Preview mode
        # with no tracks reads as "this album has no tracks here yet"
        # (likely mid-fetch — we don't show empty until the load
        # actually returns nothing). Live mode with no tracks is the
        # "nothing queued" empty state.
        if not items:
            if self._preview_id:
                # Preview-mode empty: still loading or genuinely
                # empty source. Keep the list page so the rest of
                # the page (cover, lyrics) reads correctly while
                # tracks land.
                self._tracks_stack.setCurrentIndex(0)
            else:
                self._tracks_empty_state.set_state(
                    headline=self.tr("Nothing queued"),
                    sub=self.tr("Pick an album, playlist, or song to start the queue."),
                )
                self._tracks_stack.setCurrentIndex(1)
        else:
            self._tracks_stack.setCurrentIndex(0)
        # Scroll the highlighted row into view (if any). Deferred a
        # tick so QListView has computed cell rects post-reset.
        if highlight_index >= 0:

            def _scroll_to_target(h=highlight_index):
                try:
                    row = self._tracks_model.row_for_play_index(h)
                    if row >= 0:
                        idx = self._tracks_model.index(row, 0)
                        self._list_container.scrollTo(
                            idx,
                            QAbstractItemView.ScrollHint.PositionAtCenter,
                        )
                except RuntimeError:
                    pass

            QTimer.singleShot(0, _scroll_to_target)

    @Slot(int)
    def _on_row_clicked(self, displayed_index: int):
        # Preview mode: clicking any row installs the previewed item as
        # the live queue and starts from that index. The page transitions
        # back to live mode automatically once playback_started fires.
        if self._preview_id:
            if not (0 <= displayed_index < len(self._preview_tracks)):
                return
            # Snapshot, then drop preview state *before* emitting so the
            # sync-fired playback_started / queue_changed handlers see
            # live mode (same race as _on_play_preview).
            tracks = list(self._preview_tracks)
            ctx = QueueContext(
                kind=self._preview_kind,
                source_id=self._preview_id,
                source_label=self._preview_meta.get("Name", ""),
            )
            self._preview_id = ""
            self._preview_meta = {}
            self._preview_tracks = []
            self._update_cta_visibility()
            self.preview_changed.emit(False)
            self.bus.queue_play_now.emit(tracks, displayed_index, ctx)
            return
        # The displayed index is into either `original_items` (source
        # order) or `queue` (play order). track_jumped wants a play-order
        # index, so map source → play when needed.
        if self._displayed_items_kind == "source":
            orig = self.queue_mgr.original_items
            if not (0 <= displayed_index < len(orig)):
                return
            target_id = (orig[displayed_index].get("Id") or "").lower()
            for play_idx, it in enumerate(self.queue_mgr.queue):
                if (it.get("Id") or "").lower() == target_id:
                    self.bus.track_jumped.emit(play_idx)
                    return
            # Grey-listed, so this shuffle left it out. Picked now: play it,
            # and the shuffle goes on from there.
            self.bus.queue_play_now.emit(orig, displayed_index, self.queue_mgr.context)
        else:
            self.bus.track_jumped.emit(displayed_index)

    @Slot(int, QPoint)
    def _on_track_context_menu(self, play_idx: int, global_pos: QPoint):
        """Right-click on a track row → Play next / Add to queue /
        Remove from queue. Resolve the item dict from the appropriate
        list given the current display mode (source-order vs play-order
        vs preview)."""
        # Resolve the item dict from the right source.
        if self._preview_id:
            tracks = self._preview_tracks
        elif self._displayed_items_kind == "source":
            tracks = self.queue_mgr.original_items
        else:
            tracks = self.queue_mgr.queue
        if not (0 <= play_idx < len(tracks)):
            return
        item = tracks[play_idx]
        # Remove from queue is only meaningful in live mode (the
        # queue is the displayed list); preview mode has no concept
        # of "remove" since the user isn't editing a queue.
        from jellytoast.ui_helpers import opaque_menu

        menu = opaque_menu(self._list_container)
        play_next = menu.addAction(self.tr("Play next"))
        add_end = menu.addAction(self.tr("Add to queue"))
        if item.get("Id"):
            from jellytoast import playlist_actions

            playlist_actions.add_playlist_submenu(
                menu, lambda sid=item["Id"]: [sid], host=self
            )
            from jellytoast.greylist_menu import add_grey_list_action

            add_grey_list_action(menu, "track", item["Id"], item.get("Name") or "", host=self)
        remove_act = None
        # (Not on a song the shuffle left out: it's shown, but not in line.)
        if not self._preview_id and any(it.get("Id") == item.get("Id") for it in self.queue_mgr.queue):
            menu.addSeparator()
            remove_act = menu.addAction(self.tr("Remove from queue"))
        chosen = menu.exec(global_pos)
        if chosen is play_next:
            self.bus.queue_add_next.emit([item])
        elif chosen is add_end:
            self.bus.queue_add_end.emit([item])
        elif chosen is not None and chosen is remove_act:
            # `play_idx` indexes the DISPLAYED list. In source-order display
            # it's an original_items index, but queue_remove_at →
            # QueueManager.remove_at expects a PLAY-ORDER index. A shuffled
            # album stays in source display (shuffle permutes play_order
            # without setting is_modified), so the two diverge — map by Id
            # like _on_row_clicked does, or the wrong track gets removed.
            remove_idx = play_idx
            if self._displayed_items_kind == "source":
                target_id = (item.get("Id") or "").lower()
                remove_idx = next(
                    (
                        i
                        for i, it in enumerate(self.queue_mgr.queue)
                        if (it.get("Id") or "").lower() == target_id
                    ),
                    -1,
                )
                if remove_idx < 0:
                    return
            self.bus.queue_remove_at.emit(remove_idx)

    def _on_reorder_requested(self, src_play_orig, dest_play, src_id, anchor_id):
        """Commit a drag-reorder to the queue.

        In PLAY-order display the view's play_index values are already the
        real play-order indices — pass them straight through (identical to
        the pre-fix behaviour, incl. its exact-index duplicate handling).

        In SOURCE-order display (a pristine shuffled album/playlist), the
        play_index values are SOURCE indices, so feeding them to
        ``QueueManager.move_item`` (which treats them as play-order) moved
        the WRONG track. Re-map by Id — same fix as the context-menu
        remove path: ``src`` by its own Id, and the destination by the
        track the drop landed AFTER (``anchor_id``; empty = dropped at the
        very top → play-order 0). move_item pops src then inserts, so to
        land src right after the anchor we use the anchor's index (when src
        was above it and shifts down on the pop) or anchor+1 (when below).
        """
        if self._displayed_items_kind != "source":
            src, dest = src_play_orig, dest_play
        else:
            play = self.queue_mgr.queue  # play-order item dicts

            def _pidx(item_id: str) -> int:
                t = (item_id or "").lower()
                return next(
                    (i for i, it in enumerate(play) if (it.get("Id") or "").lower() == t),
                    -1,
                )

            src = _pidx(src_id)
            if src < 0:
                return
            if not anchor_id:
                dest = 0
            else:
                anchor = _pidx(anchor_id)
                if anchor < 0:
                    return
                dest = anchor if src < anchor else anchor + 1
        if src == dest:
            return
        self.bus.queue_move_item.emit(src, dest)
        # Drop-at-top = play that track now.
        if dest == 0:
            self.bus.track_jumped.emit(0)

    # ── Heart + Play CTAs ──────────────────────────────────────────────

    def _update_cta_visibility(self):
        # Play CTA only shows in preview mode (live mode has Play in the
        # bottom transport bar). Heart is a hover overlay on the cover
        # itself — it manages its own visibility, no setVisible needed.
        in_preview = bool(self._preview_id)
        was_visible = self._play_cta.isVisible()
        self._play_cta.setVisible(in_preview)
        # First transition from "live → preview" auto-focuses the Play
        # button so a keyboard user who arrived here via Enter on an
        # album tile can tap Enter once more to start playback. Skip
        # if focus is already on a meaningful target (e.g. the track
        # list — user tabbed past the Play CTA on purpose) to avoid
        # yanking focus away.
        if in_preview and not was_visible:
            from PySide6.QtWidgets import QApplication

            focused = QApplication.focusWidget()
            if focused is None or not self.isAncestorOf(focused):
                self._play_cta.setFocus()

        # Download CTA — preview mode only (it acts on the previewed
        # album/playlist). Seed its state from the index; an in-flight
        # download corrects itself on the next download_progress tick.
        self._download_cta.set_enabled(in_preview)
        if in_preview:
            try:
                from jellytoast import offline

                downloaded = offline.is_downloaded(self._preview_id)
            except Exception:
                downloaded = False
            # Don't stomp a live "downloading" arc with a stale "idle".
            if self._download_cta.state() not in ("downloading", "pending"):
                self._download_cta.set_state("complete" if downloaded else "idle")

    def _on_download_cta(self):
        """Download / remove / cancel the previewed album. The action
        is read off the button's current state."""
        item_id = self._preview_id
        if not item_id:
            return
        from jellytoast import offline

        state = self._download_cta.state()
        if state == "complete":
            # Mirror the library grid's confirm for a cascade removal.
            from jellytoast.frosted_dialog import frosted_confirm

            name = self._preview_meta.get("Name") or self.tr("this album")
            if not frosted_confirm(
                self,
                self.tr("Remove download"),
                self.tr("Remove the downloaded copy of “{0}”?").format(name),
                confirm_text=self.tr("Remove"),
                destructive=True,
            ):
                return
            offline.remove(item_id)
            self._download_cta.set_state("idle")
        elif state in ("downloading", "pending"):
            # Click during a download cancels it (remove reaps the
            # partial node graph).
            offline.remove(item_id)
            self._download_cta.set_state("idle")
        else:  # idle / failed → start a download
            meta = dict(self._preview_meta or {})
            meta.setdefault("Id", item_id)
            offline.download(meta)
            self._download_cta.set_state("pending")

    @Slot(str, str, float)
    def _on_download_progress(self, item_id: str, state: str, fraction: float):
        """download_progress bus hook — only the previewed item drives
        the CTA. 'removed' falls back to idle."""
        if not self._preview_id or item_id != self._preview_id:
            return
        from jellytoast.offline import DownloadState as _DS

        # The CTA widget keeps its own UI-only "idle" state, distinct from
        # the DownloadState lifecycle; a "removed" lifecycle event maps to it.
        self._download_cta.set_state("idle" if state == _DS.REMOVED else state, fraction)

    def _stamp_play_cta(self) -> None:
        """Classic: the filled accent button. Terminal look: just ``> play``,
        text that goes accent on hover and keyboard focus."""
        btn = self._play_cta
        if not _look_mod.terminal():
            btn.setIcon(icon("play"))
            btn.setStyleSheet(button_qss(BTN_PRIMARY))
            return
        from jellytoast import ui_helpers as _u

        btn.setText("> " + self.tr(" Play").strip().lower())
        btn.setStyleSheet(
            f"QPushButton{{background:transparent;border:0;padding:4px;color:{_u.TEXT};}}"
            f"QPushButton:hover,QPushButton:focus{{color:{_u.ACCENT};}}"
        )

    def _on_play_cta_key(self, e):
        """Down arrow on the Play CTA hops focus into the track list,
        seeding its keyboard cursor on row 0 (or the active track if
        already playing). The keyboard parity for the visual layout:
        Play sits above the rows, so Down naturally walks into the
        first row from there.

        Enter/Return activates the button — a plain QPushButton only
        fires on Space (or Enter as a dialog default button), so
        without this an Enter press on the focused Play CTA does
        nothing. The keyboard user arrives here via Enter on an album
        tile and expects a second Enter to start the album."""
        if e.key() == Qt.Key.Key_Down and not e.modifiers():
            if self._list_container is not None:
                self._list_container.setFocus()
                e.accept()
                return
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not e.modifiers():
            self._play_cta.animateClick()
            e.accept()
            return
        QPushButton.keyPressEvent(self._play_cta, e)

    def _on_play_preview(self):
        if not self._preview_id or not self._preview_tracks:
            return
        # Snapshot before clearing — we drop preview state *before*
        # emitting queue_play_now so the synchronously-fired
        # playback_started / queue_changed handlers see live mode and
        # refresh the page (kicker, active-track highlight, lyrics).
        tracks = list(self._preview_tracks)
        ctx = QueueContext(
            kind=self._preview_kind,
            source_id=self._preview_id,
            source_label=self._preview_meta.get("Name", ""),
        )
        self._preview_id = ""
        self._preview_meta = {}
        self._preview_tracks = []
        self._update_cta_visibility()
        self.preview_changed.emit(False)
        self.bus.queue_play_now.emit(tracks, greylist.first_song(tracks, ctx.source_id), ctx)

    def _on_favorite_cta(self):
        # Favorite the current source item (album/playlist), not the
        # active track — the bottom transport bar already favorites the
        # track. This CTA is for the broader collection.
        #
        # In preview mode the authoritative state is _preview_meta's
        # IsFavorite (the freshly-fetched album/playlist meta). In LIVE
        # mode _preview_meta is {}, so we read+write self._live_source_fav
        # — the page's source-collection fav state, kept current by the
        # favorite_toggled bus signal (incl. external clients).
        if self._preview_id:
            target_id = self._preview_id
            cur_fav = bool((self._preview_meta.get("UserData") or {}).get("IsFavorite", False))
        else:
            target_id = self.queue_mgr.context.source_id
            cur_fav = self._live_source_fav
        if not target_id:
            return
        new_state = not cur_fav
        # Central dispatch with rollback (#234 finding 8): this surface
        # keeps its own authoritative flag (preview meta vs live source),
        # so the rollback closure restores whichever one we flip below.
        from jellytoast.ui_helpers import toggle_favorite_async

        def _restore():
            if self._preview_id == preview_id_at_flip and preview_id_at_flip:
                self._preview_meta.setdefault("UserData", {})["IsFavorite"] = cur_fav
            elif not preview_id_at_flip:
                self._live_source_fav = cur_fav

        preview_id_at_flip = self._preview_id
        toggle_favorite_async(target_id, new_state, on_rollback=_restore)
        # Persist the new state to the authoritative source so a
        # subsequent read flips correctly.
        if self._preview_id:
            self._preview_meta.setdefault("UserData", {})["IsFavorite"] = new_state
        else:
            self._live_source_fav = new_state
        # Broadcast so the other surfaces (and our own
        # _on_favorite_toggled) reflect the change — mirrors the
        # transport bar's _toggle_favorite contract.
        self.bus.favorite_toggled.emit(target_id, new_state)
        _stamp_fav(self._fav_cta, new_state)

    # ── Preview mode ───────────────────────────────────────────────────

    PREVIEW_CACHE_NAME = "preview"

    def load_preview(self, item_id: str, kind: str = "album"):
        """Show this album/playlist's tracks in preview mode without
        installing as the active queue. Click Play / a track to install.
        `kind` is "album" or "playlist" — controls the fetch endpoint
        and the QueueKind installed when preview becomes live.

        Two-phase: render from disk cache instantly if we've shown
        this item before, then refresh from the server in the
        background. New albums (no cache) still hit the network on
        first open, but every subsequent open of an already-seen
        album is instant — even across app launches."""
        if not item_id:
            return
        new_kind = QueueKind.PLAYLIST if kind == "playlist" else QueueKind.ALBUM
        if item_id == self._preview_id and new_kind == self._preview_kind and self._preview_meta:
            return  # already loaded
        # Preview target changed — drop the stale cover immediately so
        # the user doesn't see the previously-playing album's artwork
        # under the new album's "Loading…" text. The new cover lands
        # via _on_preview_meta_loaded → load_image_async once the
        # meta fetch resolves.
        self._cover.clear()
        self._cover_orig = None
        self._preview_id = item_id
        self._preview_kind = new_kind
        self._preview_meta = {}
        self._preview_tracks = []
        # Stop any active-track lyric chase while previewing.
        self._user_off_live = False
        self._update_lyrics_visibility()
        self._update_live_btn_visibility()
        self._update_cta_visibility()
        self.preview_changed.emit(True)
        # Try the disk cache for this album/playlist before showing
        # placeholders. A cache hit means the user has previewed this
        # item in a previous session — render meta + tracks
        # immediately and let the background refresh confirm.
        scope = {"kind": kind, "item_id": item_id}
        cached = disk_cache.load(self.PREVIEW_CACHE_NAME, scope)
        if cached and cached.get("meta") and cached.get("tracks") is not None:
            # Render the cached snapshot synchronously so the user
            # sees the album immediately. The fresh fetches still
            # fire below — server data wins on conflict.
            self._on_preview_meta_loaded(item_id, cached["meta"])
            self._on_preview_tracks_loaded(item_id, cached["tracks"])
        else:
            # Cold path. If a grid / rail showed this item, render its title,
            # artist and cover NOW (the cover comes straight from the shared
            # image cache) — a slow server (a Navidrome mid-scan) otherwise
            # left a blank "Loading…" page for many seconds. The fetch below
            # still replaces it with the full metadata.
            from jellytoast.library_grid import known_item

            seed = known_item(item_id)
            if seed:
                self._on_preview_meta_loaded(item_id, dict(seed))
            else:
                self._title.setText(self.tr("Loading…"))
                self._subtitle.setText("")
                self._set_work_line("")
            self._refresh_track_list()
            self._refresh_meta_line()
        # Async fetches dispatch back to the GUI thread via signals.
        # Different endpoint per kind — playlists pull AlbumId per track
        # (cover art resolves per track, not per playlist).
        fetch_tracks = (
            self.api.get_playlist_items
            if new_kind == QueueKind.PLAYLIST
            else self.api.get_album_tracks
        )
        run_async(
            self.api.get_item,
            item_id,
            on_result=lambda meta, iid=item_id: self._preview_meta_loaded.emit(iid, meta),
            on_error=lambda _e, iid=item_id: self._preview_meta_loaded.emit(iid, None),
        )
        run_async(
            fetch_tracks,
            item_id,
            on_result=lambda tracks, iid=item_id: self._preview_tracks_loaded.emit(iid, tracks),
            on_error=lambda _e, iid=item_id: self._preview_tracks_loaded.emit(iid, []),
        )

    def keyPressEvent(self, e):
        """Esc on the NP page is a two-stage dismiss: in preview
        mode it backs out to the live queue; on the live view it
        dismisses the whole page back to the previous surface
        (the host wires dismiss_requested to navigate back)."""
        if e.key() == Qt.Key.Key_Escape and not e.modifiers():
            if self._preview_id:
                self.clear_preview()
                e.accept()
                return
            self.dismiss_requested.emit()
            e.accept()
            return
        super().keyPressEvent(e)

    def clear_preview(self):
        """Drop preview state — show the live queue + active track."""
        if not self._preview_id:
            return
        self._preview_id = ""
        self._preview_meta = {}
        self._preview_tracks = []
        self._refresh_now_playing(get_now_playing())
        self._refresh_track_list()
        self._refresh_meta_line()
        self._update_lyrics_visibility()
        self._update_cta_visibility()
        # Returning to live with no context change: re-stamp the heart
        # from the live-source fav state (preview may have left it
        # showing the previewed item's glyph).
        self._refresh_fav_cta_icon()
        self.preview_changed.emit(False)

    def _artist_link(self, meta: Dict, artist: str) -> str:
        """The subtitle text for a previewed album: the artist as a link to
        their page when we know their id (playlists keep plain text — their
        subtitle is a curator, not an artist)."""
        if self._preview_kind != QueueKind.ALBUM or not artist:
            return artist
        artist_id = next(
            (
                str(a["Id"])
                for a in (meta.get("AlbumArtists") or meta.get("ArtistItems") or [])
                if isinstance(a, dict) and a.get("Id")
            ),
            "",
        )
        if not artist_id:
            return artist
        from html import escape

        from jellytoast import ui_helpers as _u

        return (
            f'<a href="{escape(artist_id, quote=True)}" '
            f'style="color:{_u.ACCENT}; text-decoration:none;">{escape(artist)}</a>'
        )

    @Slot(str, object)
    def _on_preview_meta_loaded(self, item_id: str, meta: Optional[Dict]):
        # Stale callback if user has moved on to a different preview.
        if item_id != self._preview_id:
            return
        if meta is None:
            # Only show the "Couldn't load" placeholder if we don't
            # already have something on screen — a cached render
            # that's followed by a network failure should keep the
            # cached snapshot up.
            if not self._preview_meta:
                self._title.setText(self.tr("Couldn't load"))
            return
        self._preview_meta = meta
        # Render preview header — title is the album/playlist name,
        # subtitle is the artist (or curator for playlists).
        self._title.setText(meta.get("Name") or self.tr("Unknown"))
        # AlbumArtists is a list of {Id, Name} dicts (both providers) — a
        # bare ", ".join would raise TypeError on dicts; extract Name.
        artist = meta.get("AlbumArtist") or ", ".join(
            a.get("Name", "")
            for a in (meta.get("AlbumArtists") or [])
            if isinstance(a, dict) and a.get("Name")
        )
        self._subtitle.setText(self._artist_link(meta, artist))
        self._set_work_line("")
        # Cover load via the standard image URL helper. Match the
        # live-mode load size + DPR-scaling so this preview shares the
        # cache slot the live now-playing flow would populate for the
        # same album.
        dpr = dpr_bucket(screen_dpr(self))
        target_phys = max(self.COVER_SIZE, int(round(self.COVER_SIZE * dpr)))
        radius_phys = int(round((0 if _look_mod.terminal() else 12) * dpr))
        server_px = max(512, target_phys)
        cover_url = self.api.get_image_url(item_id, "Primary", server_px)
        if cover_url:
            load_image_async(
                f"{art_stem(item_id, (meta.get('ImageTags') or {}).get('Primary', ''))}"
                f"|nppage",
                cover_url,
                target_phys,
                target_phys,
                self._on_cover_loaded,
                rounded_radius=radius_phys,
                on_error=lambda: None,
            )
        # Reflect favorited state in the heart icon.
        cur_fav = bool((meta.get("UserData") or {}).get("IsFavorite", False))
        _stamp_fav(self._fav_cta, cur_fav)
        self._maybe_save_preview_cache()

    @Slot(str, object)
    def _on_preview_tracks_loaded(self, item_id: str, tracks: Optional[List[Dict]]):
        if item_id != self._preview_id:
            return
        self._preview_tracks = tracks or []
        self._refresh_track_list()
        self._refresh_meta_line()
        self._maybe_save_preview_cache()

    def _refresh_meta_line(self):
        """Update the "12 tracks · 47 min" line under the subtitle.
        Three radio-mode variants + preview album-header + hidden:
          • playing radio → accent ● LIVE · station
          • paused radio  → dim PAUSED · station
          • stopped radio → dim {station} (queued but inactive)
          • preview mode w/ tracks → uppercase album-header style
          • otherwise → hidden"""
        # Radio takes priority — even in live mode it owns the meta line
        # so the user always sees what station's playing while ICY
        # metadata cycles through tracks above it.
        if getattr(self, "_is_radio", False) and not self._preview_id:
            from jellytoast import radio_state as _radio_state

            cur = _radio_state.current()
            station = (self._radio_station_name or "").strip()
            if cur is not None and cur.is_live:
                text = (
                    self.tr("●  LIVE  ·  {0}").format(station)
                    if station
                    else self.tr("●  LIVE")
                )
                color = ACCENT
            elif cur is not None and cur.playback_state == "paused":
                text = (
                    self.tr("PAUSED  ·  {0}").format(station)
                    if station
                    else self.tr("PAUSED")
                )
                color = ink_alpha(0.42)
            else:
                text = station
                color = ink_alpha(0.42)
            self._meta_line.setText(text)
            self._meta_line.setStyleSheet(
                f"color: {color}; letter-spacing: 1px; font-weight: 700;"
            )
            self._meta_line.setVisible(True)
            return
        # Restore preview-mode styling (in case we just exited radio).
        self._meta_line.setStyleSheet(
            f"color: {ink_alpha(0.42)}; letter-spacing: 0.6px;"
        )
        tracks = self._preview_tracks
        if not (self._preview_id and tracks):
            self._meta_line.setVisible(False)
            return
        count = len(tracks)
        total_ticks = sum(int(t.get("RunTimeTicks") or 0) for t in tracks)
        # Compose like Apple Music's album header: "12 SONGS · 47 MIN".
        # Use SONG / TRACKS depending on kind for accuracy.
        if self._preview_kind != QueueKind.PLAYLIST:
            unit = self.tr("song") if count == 1 else self.tr("songs")
        else:
            unit = self.tr("track") if count == 1 else self.tr("tracks")
        count_part = f"{count} {unit}"
        if total_ticks <= 0:
            self._meta_line.setText(_cc(count_part.upper()))
        else:
            self._meta_line.setText(_cc(f"{count_part}  ·  {self._format_runtime(total_ticks)}".upper()))
        self._meta_line.setVisible(True)

    @staticmethod
    def _format_runtime(ticks: int) -> str:
        """Album-runtime formatter: short and human. Sub-hour reads as
        minutes ("47 min"); hour-plus reads as hours+minutes ("1 hr
        23 min"). Matches the convention iTunes / Apple Music use in
        their album headers."""
        total_seconds = ticks // 10_000_000
        hours, rem = divmod(total_seconds, 3600)
        minutes = rem // 60
        if hours <= 0:
            # Round up to 1 min for any non-zero runtime so a
            # 12-second sample album doesn't read as "0 min".
            return QCoreApplication.translate("NowPlayingPage", "{0} min").format(
                max(1, minutes)
            )
        if minutes == 0:
            return QCoreApplication.translate("NowPlayingPage", "{0} hr").format(hours)
        return QCoreApplication.translate("NowPlayingPage", "{0} hr {1} min").format(
            hours, minutes
        )

    def _maybe_save_preview_cache(self):
        """Persist the (meta, tracks) pair once both halves have landed
        from the server. Called from both _on_preview_*_loaded handlers
        — whichever fires second triggers the save. Subsequent opens
        of the same item across app launches render from this snapshot
        instantly while the fresh fetch verifies in the background."""
        if not (self._preview_id and self._preview_meta and self._preview_tracks):
            return
        kind = "playlist" if self._preview_kind == QueueKind.PLAYLIST else "album"
        scope = {"kind": kind, "item_id": self._preview_id}
        disk_cache.save(
            self.PREVIEW_CACHE_NAME,
            scope,
            {
                "meta": self._preview_meta,
                "tracks": self._preview_tracks,
            },
        )
