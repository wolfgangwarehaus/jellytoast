"""
Native album library grid — Phase 4 of the native-UI pivot.

Replaces JF Web's Music → Albums browse view with a PySide6 grid of
album tiles. Each tile clicks two ways:

- Edge / cover / text → browse_requested(album_id): host swaps to
  NowPlayingPage in preview mode (current track keeps playing).
- Centered hover-revealed play overlay → play_requested(album_id):
  host installs the album as the live queue and starts from track 0.

The two-click split mirrors how Spotify / Apple Music / Plexamp tile
grids behave and matches the same pattern we use elsewhere — the
tile's "intent" is browse; play is the explicit secondary action.

Why this exists: replacing JF Web for browse views removes the entire
brittle bridge layer (URL interception, intent_detected, silence_jfweb,
queue_state attribution, AlbumId-uniformity heuristics, JS click
capture). A native tile's play button calls bus.queue_play_now
directly with the right QueueContext — no round-trip, no inference.
"""

from collections import OrderedDict
from typing import Dict, List

from PySide6.QtCore import (
    QAbstractListModel,
    QCoreApplication,
    QEasingCurve,
    QEvent,
    QModelIndex,
    QPoint,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListView,
    QPushButton,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

# Hot-path import: paint loops read TEXT / ACCENT via this module ref
# so they pick up live-theme / live-accent changes without paying
# Python's full `from jellytoast.ui_helpers import …` machinery on every
# tile paint. Attribute access (``_u.TEXT``) is a single sys.modules
# lookup; ``from X import Y`` inside a paint runs the IMPORT_NAME +
# IMPORT_FROM opcodes every call.
from jellytoast import disk_cache, look, touch
from jellytoast import ui_helpers as _u
from jellytoast.design_tokens import (
    RADIUS_LG,
    RADIUS_SM,
    SPACE_LG,
    SPACE_SM,
    SPACE_XL,
    TYPE_BODY,
    TYPE_CAPTION,
    rad,
    type_qss,
)
from jellytoast.keyboard_focus import (
    keyboard_arrow_press,
    keyboard_focus_in,
    keyboard_focus_out,
)
from jellytoast.library_paginator import _PaginatorMixin
from jellytoast.providers import get_provider
from jellytoast.sort_utils import (
    article_stripped_key,
    first_letter,
)
from jellytoast.theme import ink_rgb
from jellytoast.ui_helpers import (
    EmptyState,
    art_stem,
    install_autofade_scrollbars,
    load_image_async,
    overlay_disc_qcolor,
    scale_pixmap_for_dpr,
    screen_dpr,
)

# ── Alphabet index ──────────────────────────────────────────────────────


class _AlphabetIndex(QWidget):
    """Vertical A–Z strip on the right edge of the grid. Letters are
    subtle by default; the current letter (first character of the
    top-most visible album) renders bright. Clicking a letter emits
    jump_requested(letter) — the grid scrolls the first matching tile
    into view.

    Mirrors the iOS Music app / Jellyfin Web pattern. Inert until the
    grid wires its scroll bar + jump handlers."""

    LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"

    jump_requested = Signal(str)
    visibility_changed = Signal(bool)

    # Touch: a wider strip to land a finger on (the letters stay put).
    TOUCH_WIDTH = 30
    # Phone: at rest the strip draws a faint A / Z, a hairline track between
    # them and a soft pill at the scroll position instead of 26 letters; the letters
    # come back while a finger is on it (or the mouse, docked) and linger
    # this long after. Only the look changes — the touch strip is the same.
    REVEAL_HOLD_MS = 700

    def __init__(self, parent=None):
        super().__init__(parent)
        from jellytoast.platform_compat import is_mobile_shell

        self.setFixedWidth(self.TOUCH_WIDTH if is_mobile_shell() else 20)
        self._quiet = is_mobile_shell()
        self._revealed = not self._quiet
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(self.REVEAL_HOLD_MS)
        self._hide_timer.timeout.connect(lambda: self._set_revealed(False))
        # 0 = resting line, 1 = letters. Animated so the swap cross-fades:
        # quick in (a touch must feel instant), slower settle back out.
        self._amt = 0.0 if self._quiet else 1.0
        self._anim = QVariantAnimation(self)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)
        self.setStyleSheet("background: transparent;")
        self._current = ""
        self._buttons = {}
        # Touch scrubbing: the strip takes the touch itself (the letter
        # buttons don't accept touch, so it lands here), jumps to the letter
        # under the finger as it slides, and shows that letter in a bubble.
        # Mouse input still reaches the buttons unchanged.
        self.setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents, True)
        self._scrub_letter = ""
        self._bubble = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, SPACE_LG, 4, SPACE_LG)
        layout.setSpacing(0)
        for ch in self.LETTERS:
            btn = QPushButton(ch)
            btn.setFlat(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setStyleSheet(self._btn_style(active=False, hidden=self._quiet))
            # stretch=1 so the 26 letters distribute evenly across the
            # available height — keeps the strip readable on tall and
            # short windows alike, no fixed per-letter height needed.
            btn.clicked.connect(lambda _checked=False, c=ch: self.jump_requested.emit(c))
            layout.addWidget(btn, 1)
            self._buttons[ch] = btn

    @staticmethod
    def _btn_style(active: bool, hidden: bool = False) -> str:
        if hidden:
            # Quiet phone rail: the button keeps its slot (letter_at reads its
            # geometry, a click still jumps) but paints nothing — paintEvent
            # draws the letters / track so the swap can animate.
            return (
                "QPushButton { background: transparent; color: transparent; "
                "border: none; padding: 0; font-size: 9px; }"
            )
        # Read TEXT / ink_alpha live off ui_helpers — these flip between dark
        # and light, so a dark↔light switch must be able to re-stamp with the
        # current palette (see _reapply_theme). ink_alpha already resolves
        # live; TEXT is read via _u to match.
        if active:
            return (
                f"QPushButton {{ background: transparent; color: {_u.TEXT}; "
                f"border: none; padding: 0; font-size: 9px; font-weight: 700; }}"
                f"QPushButton:hover {{ color: {_u.TEXT}; }}"
            )
        return (
            # 0.45 (was 0.30): the muted-gray inactive letters read as
            # low-contrast over the frosted body — bumped for legibility while
            # the active letter (full TEXT) still stands clearly above (#197).
            f"QPushButton {{ background: transparent; color: {_u.ink_alpha(0.45)}; "
            f"border: none; padding: 0; font-size: 9px; }}"
            f"QPushButton:hover {{ color: {_u.TEXT}; }}"
        )

    def _reapply_theme(self):
        """Re-stamp every letter with the current palette. The 26 inactive
        letters otherwise keep the old theme's ink (near-invisible contrast)
        after a dark↔light switch until the user clicks one."""
        for ch, btn in self._buttons.items():
            btn.setStyleSheet(self._btn_style(active=(ch == self._current), hidden=self._quiet))
        self.update()

    def setVisible(self, visible: bool) -> None:  # noqa: N802 — Qt naming
        super().setVisible(visible)
        self.visibility_changed.emit(bool(visible))

    def _set_revealed(self, revealed: bool) -> None:
        if not self._quiet:
            return
        if revealed:
            self._hide_timer.stop()
        if revealed == self._revealed:
            return
        self._revealed = revealed
        self._anim.stop()
        self._anim.setDuration(self.REVEAL_IN_MS if revealed else self.REVEAL_OUT_MS)
        self._anim.setStartValue(self._amt)
        self._anim.setEndValue(1.0 if revealed else 0.0)
        self._anim.start()

    REVEAL_IN_MS = 120
    REVEAL_OUT_MS = 280

    def _on_anim(self, value) -> None:
        self._amt = float(value)
        self.update()

    def enterEvent(self, e):  # noqa: N802
        # Docked mode / a mouse on the phone: hovering reveals the letters.
        if not touch.last_input_was_touch():
            self._set_revealed(True)
        super().enterEvent(e)

    def leaveEvent(self, e):  # noqa: N802
        if self._quiet and self._revealed and not self._scrub_letter:
            self._hide_timer.start()
        super().leaveEvent(e)

    def paintEvent(self, e):  # noqa: N802
        super().paintEvent(e)
        if not self._quiet:
            return
        first, last = self._buttons[self.LETTERS[0]], self._buttons[self.LETTERS[-1]]
        if first.height() <= 0:
            return
        amt = self._amt  # 0 resting line … 1 letters
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx = first.geometry().center().x() + 0.5
        f = QFont(p.font())
        f.setPixelSize(9)
        rest = 1.0 - amt
        if rest > 0.01:
            # Faint A / Z capping a hairline track and a soft pill at the
            # scroll position — just enough to say "A–Z scrubber here".
            p.setFont(f)
            p.setPen(QColor(*ink_rgb(), int(80 * rest)))
            p.drawText(first.geometry(), Qt.AlignmentFlag.AlignCenter, self.LETTERS[0])
            p.drawText(last.geometry(), Qt.AlignmentFlag.AlignCenter, self.LETTERS[-1])
            top = first.geometry().center().y() + 9
            bottom = last.geometry().center().y() - 9
            if bottom > top:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(*ink_rgb(), int(32 * rest)))
                p.drawRoundedRect(QRectF(cx - 1, top, 2, bottom - top), 1, 1)
                # Sized like a scroll thumb (on screen vs the whole list).
                span = bottom - top
                if self._page_frac < 1.0:
                    pill_h = max(18.0, min(span, span * self._page_frac))
                    y = top + (span - pill_h) * self._scroll_frac
                    pill = QColor(_u.ACCENT)
                    pill.setAlpha(int(150 * rest))
                    p.setBrush(pill)
                    p.drawRoundedRect(QRectF(cx - 2, y, 4, pill_h), 2, 2)
        if amt > 0.01:
            # The letters, drifting in from (and back out to) a few px right
            # as they fade, so the swap reads as one motion.
            dx = round((1.0 - amt) * 4)
            bold = QFont(f)
            bold.setWeight(QFont.Weight.Bold)
            for ch, btn in self._buttons.items():
                active = ch == self._current
                p.setFont(bold if active else f)
                p.setPen(QColor(*ink_rgb(), int((255 if active else 115) * amt)))
                p.drawText(
                    btn.geometry().translated(dx, 0), Qt.AlignmentFlag.AlignCenter, ch
                )
        p.end()

    _scroll_frac = 0.0
    _page_frac = 1.0

    def set_scroll(self, value: int, minimum: int, maximum: int, page: int) -> None:
        """Feed the resting rail's position pill from the grid's scroll bar."""
        rng = maximum - minimum
        self._scroll_frac = (value - minimum) / rng if rng > 0 else 0.0
        self._page_frac = page / (rng + page) if rng > 0 and page > 0 else 1.0
        if self._quiet and self._amt < 1.0:
            self.update()

    def letter_at(self, y: float) -> str:
        """The letter under ``y`` (strip coordinates), clamped to A / Z
        above and below the strip so a finger overshooting still lands."""
        buttons = [self._buttons[ch] for ch in self.LETTERS]
        if y < buttons[0].geometry().top():
            return self.LETTERS[0]
        for ch, btn in zip(self.LETTERS, buttons, strict=True):
            if y <= btn.geometry().bottom():
                return ch
        return self.LETTERS[-1]

    def event(self, e):
        et = e.type()
        if et in (QEvent.Type.TouchBegin, QEvent.Type.TouchUpdate):
            self._set_revealed(True)
            points = e.points()
            if points:
                pos = points[0].position()
                letter = self.letter_at(pos.y())
                if letter != self._scrub_letter:
                    self._scrub_letter = letter
                    self.jump_requested.emit(letter)
                self._show_bubble(letter, pos.y())
            e.accept()
            return True
        if et in (QEvent.Type.TouchEnd, QEvent.Type.TouchCancel):
            self._scrub_letter = ""
            if self._bubble is not None:
                self._bubble.hide()
            if self._quiet:
                self._hide_timer.start()
            e.accept()
            return True
        return super().event(e)

    def _show_bubble(self, letter: str, y: float) -> None:
        host = self.parentWidget()
        if host is None:
            return
        if self._bubble is None:
            self._bubble = _LetterBubble(host)
        b = self._bubble
        b.set_letter(letter)
        # Left of the strip (clear of the finger), centred on it vertically.
        at = self.mapTo(host, QPoint(0, int(y)))
        x = at.x() - b.width() - 16
        top = max(0, min(host.height() - b.height(), at.y() - b.height() // 2))
        b.move(x, top)
        b.show()
        b.raise_()

    def set_current_letter(self, letter: str):
        letter = (letter or "").upper()
        if letter == self._current:
            return
        if self._current and self._current in self._buttons:
            self._buttons[self._current].setStyleSheet(
                self._btn_style(active=False, hidden=self._quiet)
            )
        self._current = letter
        if letter and letter in self._buttons:
            self._buttons[letter].setStyleSheet(
                self._btn_style(active=True, hidden=self._quiet)
            )
        if self._quiet:
            self.update()  # the painted letters follow the current one


class _LetterBubble(QWidget):
    """The big letter shown beside the strip while a finger scrubs it —
    the finger covers the strip's own tiny letters."""

    SIZE = 64

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._letter = ""
        self.hide()

    def set_letter(self, letter: str) -> None:
        if letter != self._letter:
            self._letter = letter
            self.update()

    def letter(self) -> str:
        return self._letter

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(_u.ACCENT))
        p.drawEllipse(self.rect())
        f = QFont(self.font())
        f.setPixelSize(30)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("white"))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._letter)
        p.end()


# ── Model ────────────────────────────────────────────────────────────────


# Every item a library grid / rail has shown, by Id — so a page opened from a
# tile (the album page) can render the title, artist and cover the grid
# already has instead of a blank "Loading…" while the server answers (a
# Navidrome mid-scan can take 15 s). Bounded LRU; dicts are shared, not
# copied.
_KNOWN_ITEMS: "OrderedDict[str, Dict]" = OrderedDict()
_KNOWN_ITEMS_MAX = 20000


def _remember_items(items: List[Dict]) -> None:
    for it in items:
        iid = it.get("Id") if isinstance(it, dict) else None
        if iid:
            _KNOWN_ITEMS[iid] = it
            _KNOWN_ITEMS.move_to_end(iid)
    while len(_KNOWN_ITEMS) > _KNOWN_ITEMS_MAX:
        _KNOWN_ITEMS.popitem(last=False)


def known_item(item_id: str) -> "Dict | None":
    """The item dict a grid / rail last showed for ``item_id``, if any."""
    return _KNOWN_ITEMS.get(item_id)


class _LibraryItemsModel(QAbstractListModel):
    """Items + sparse cover cache for the album/playlist/artist grid.
    Delegates paint from four custom roles — ItemRole returns the source
    dict, CoverRole returns the loaded pixmap (None until it lands),
    DownloadedRole returns True for items whose id is in the downloads
    index in state ``complete``, and IsFavoriteRole reads the item's
    ``UserData.IsFavorite``. Single-shot ``set_items`` replaces the
    chunked widget-build the old implementation needed; ``append_items``
    powers paginated tails."""

    ItemRole = Qt.ItemDataRole.UserRole + 1
    CoverRole = Qt.ItemDataRole.UserRole + 2
    DownloadedRole = Qt.ItemDataRole.UserRole + 3
    IsFavoriteRole = Qt.ItemDataRole.UserRole + 4
    # Returns -1.0 when the item isn't downloading; 0.0..<1.0 when it
    # is. Used by _TileDelegate to swap the BL hover-button for an
    # always-visible determinate progress ring.
    DownloadFractionRole = Qt.ItemDataRole.UserRole + 5

    # Decoded-cover LRU bound — in BYTES, not entries (audit #234 finding
    # 9): a QPixmap's memory scales with its physical pixels, so a fixed
    # entry count ballooned ~4× on a 2×-DPR screen (and the app hosts up
    # to three grid instances). 64 MiB ≈ the old 512-entry behaviour at
    # 1× DPR and a proportionally shorter (but memory-safe) scroll-back
    # at HiDPI. Eviction is LRU-by-paint-access (see data() / set_cover):
    # a painted tile is bumped to the MRU end, so eviction only ever
    # drops an off-screen cover — a re-scroll reloads from the persistent
    # disk cache (~30 ms), not the network.
    _COVER_CACHE_BUDGET_BYTES = 64 * 1024 * 1024

    @staticmethod
    def _pix_bytes(pix: QPixmap) -> int:
        # Physical pixels × 4 (ARGB32) — QPixmap.width()/height() report
        # device pixels, so a 2×-DPR cover correctly costs 4× here.
        return pix.width() * pix.height() * 4

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items: List[Dict] = []
        self._covers: "OrderedDict[int, QPixmap]" = OrderedDict()
        self._covers_bytes = 0
        # Item ids whose download is in state ``complete``. Seeded from
        # offline.downloaded_item_ids() on set/append and patched off
        # the bus's download_progress signal so badges flip live without
        # a per-paint DB hit.
        self._downloaded: set = set()
        # item_id → fraction in [0, 1) for items currently downloading
        # (either a single track or a cascade root). Mirrors the
        # ``"downloading"`` / ``"pending"`` events on the bus; entries
        # are dropped on ``complete`` / ``failed`` / ``removed``.
        self._progress: Dict[str, float] = {}
        # Bus subscription: the model lives on the GUI thread and
        # download_progress is emitted via Qt's queued connection, so
        # the slot fires on the GUI thread regardless of the emitter.
        try:
            from jellytoast.player_state import PlayerBus

            bus = PlayerBus.get()
            bus.download_progress.connect(self._on_download_progress)
            # Mirror favorite flips emitted by the NP bar / mini player /
            # tile-corner heart so an item favorited anywhere repaints
            # everywhere it's showing.
            bus.favorite_toggled.connect(self._on_favorite_toggled)
        except Exception:
            pass

    def rowCount(self, parent=QModelIndex()):
        if parent.isValid():
            return 0
        return len(self._items)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = index.row()
        if not (0 <= row < len(self._items)):
            return None
        if role == self.ItemRole:
            return self._items[row]
        if role == self.CoverRole:
            pix = self._covers.get(row)
            if pix is not None:
                # LRU touch: a painted (visible) cover becomes most-recently
                # used, so set_cover's eviction below can never drop a tile
                # that's currently on screen.
                self._covers.move_to_end(row)
            return pix
        if role == self.DownloadedRole:
            item_id = self._items[row].get("Id") or ""
            return bool(item_id) and item_id in self._downloaded
        if role == self.IsFavoriteRole:
            ud = self._items[row].get("UserData") or {}
            return bool(ud.get("IsFavorite", False))
        if role == self.DownloadFractionRole:
            item_id = self._items[row].get("Id") or ""
            if not item_id:
                return -1.0
            return float(self._progress.get(item_id, -1.0))
        return None

    def items(self) -> List[Dict]:
        return self._items

    def set_items(self, items: List[Dict]):
        self.beginResetModel()
        self._items = list(items)
        _remember_items(self._items)
        self._covers = OrderedDict()
        self._covers_bytes = 0
        self._reseed_downloaded()
        self.endResetModel()

    def append_items(self, new_items: List[Dict]):
        if not new_items:
            return
        first = len(self._items)
        last = first + len(new_items) - 1
        self.beginInsertRows(QModelIndex(), first, last)
        self._items.extend(new_items)
        self.endInsertRows()
        _remember_items(new_items)
        # Pull in any rows that flipped while paging was in flight.
        self._reseed_downloaded(emit=True)

    # ── Downloaded-badge cache ────────────────────────────────────────

    def _reseed_downloaded(self, emit: bool = False) -> None:
        """Re-read the full ``complete`` set from the offline index.
        Called on every set_items/append_items so a row's badge is
        accurate the moment it lays out. With ``emit=True`` also emits
        dataChanged for any row whose downloaded-state actually flipped,
        so paginated appends pick up changes that arrived mid-fetch."""
        try:
            from jellytoast import offline

            new = offline.downloaded_item_ids()
        except Exception:
            new = set()
        if not emit:
            self._downloaded = new
            return
        flipped = new ^ self._downloaded
        self._downloaded = new
        if not flipped or not self._items:
            return
        for row, item in enumerate(self._items):
            if (item.get("Id") or "") in flipped:
                idx = self.index(row, 0)
                self.dataChanged.emit(idx, idx, [self.DownloadedRole])

    def _on_download_progress(self, item_id: str, state: str, fraction: float):
        """Bus slot — maintain the downloaded-id set and the in-flight
        progress map so tiles can paint a check (complete), a download
        icon (idle), or a determinate progress ring (in-flight)."""
        if not item_id:
            return
        from jellytoast.offline import DownloadState as _DS

        roles: "list" = []
        if state in (_DS.DOWNLOADING, _DS.PENDING):
            self._progress[item_id] = max(0.0, min(0.999, float(fraction)))
            roles.append(self.DownloadFractionRole)
            # Mid-flight items are not "complete" yet — make sure the
            # downloaded-set doesn't shadow the ring (paint priority is
            # ring > check > download, but we still want a clean state).
            if item_id in self._downloaded:
                self._downloaded.discard(item_id)
                roles.append(self.DownloadedRole)
        elif state == _DS.COMPLETE:
            if item_id in self._progress:
                self._progress.pop(item_id, None)
                roles.append(self.DownloadFractionRole)
            if item_id not in self._downloaded:
                self._downloaded.add(item_id)
                roles.append(self.DownloadedRole)
        elif state == _DS.REMOVED:
            if item_id in self._progress:
                self._progress.pop(item_id, None)
                roles.append(self.DownloadFractionRole)
            if item_id in self._downloaded:
                self._downloaded.discard(item_id)
                roles.append(self.DownloadedRole)
        elif state == _DS.FAILED:
            if item_id in self._progress:
                self._progress.pop(item_id, None)
                roles.append(self.DownloadFractionRole)
        else:
            return
        if not roles:
            return
        for row, item in enumerate(self._items):
            if (item.get("Id") or "") == item_id:
                idx = self.index(row, 0)
                self.dataChanged.emit(idx, idx, roles)

    def _on_favorite_toggled(self, item_id: str, fav: bool):
        """Bus slot — patch the matching row's ``UserData.IsFavorite``
        in place and refresh. Mirrors the NP bar / mini player's
        optimistic flip pattern: the toggle was already applied on the
        server (or queued for it); our job here is to keep every
        surface that's showing the item visually in sync."""
        if not item_id:
            return
        for row, item in enumerate(self._items):
            if (item.get("Id") or "") != item_id:
                continue
            ud = item.get("UserData")
            if not isinstance(ud, dict):
                ud = {}
                item["UserData"] = ud
            if bool(ud.get("IsFavorite", False)) == bool(fav):
                continue
            ud["IsFavorite"] = bool(fav)
            idx = self.index(row, 0)
            self.dataChanged.emit(idx, idx, [self.IsFavoriteRole])

    def set_cover(self, row: int, pix: QPixmap):
        if not (0 <= row < len(self._items)):
            return
        if pix is None or pix.isNull():
            return
        prev = self._covers.get(row)
        if prev is not None:
            self._covers_bytes -= self._pix_bytes(prev)
        self._covers[row] = pix
        self._covers_bytes += self._pix_bytes(pix)
        self._covers.move_to_end(row)  # newest / just-updated → MRU end
        # Evict the least-recently-painted cover(s) over the byte budget.
        # Because data() bumps every visible tile to the MRU end, the LRU
        # front is always an off-screen row — so this never drops a cover
        # that's currently showing, and it scrolls back in from the disk
        # cache if revisited. (len > 1 guard: a single pathological pixmap
        # over budget must stay resident rather than evict itself.)
        while self._covers_bytes > self._COVER_CACHE_BUDGET_BYTES and len(self._covers) > 1:
            _, evicted = self._covers.popitem(last=False)
            self._covers_bytes -= self._pix_bytes(evicted)
        idx = self.index(row, 0)
        self.dataChanged.emit(idx, idx, [self.CoverRole])

    def has_cover(self, row: int) -> bool:
        """True if a decoded pixmap is currently resident for ``row``.
        A plain membership check — it does NOT bump LRU order (that's
        reserved for an actual paint via data()). The grid uses this to
        notice a cover that was loaded but later EVICTED from the LRU, so
        a visible pass can re-arm and reload it instead of leaving a
        permanent placeholder."""
        return row in self._covers

    def clear_covers(self):
        if not self._covers:
            return
        self._covers = OrderedDict()
        self._covers_bytes = 0
        if self._items:
            top = self.index(0, 0)
            bot = self.index(len(self._items) - 1, 0)
            self.dataChanged.emit(top, bot, [self.CoverRole])


# ── Tile delegate (IconMode) ─────────────────────────────────────────────


# Hover-revealed corner button: 28-px circle anchored to a corner of
# the cover, with a 16-px SVG glyph centred inside. Constants live at
# module scope so the view's hit-tester can compute the same rects
# without instantiating a delegate.
_CORNER_BTN_SIZE = 28
_CORNER_BTN_GLYPH = 16
_CORNER_BTN_MARGIN = 8


def _corner_rect(cover_rect: QRect, corner: str) -> QRect:
    """Geometry for one of the two corner buttons. ``corner`` is "br"
    (heart) or "bl" (download/check). Returned as an integer QRect so
    the view's mousePressEvent can hit-test it with ``contains(pos)``."""
    by = cover_rect.bottom() - _CORNER_BTN_SIZE - _CORNER_BTN_MARGIN
    if corner == "br":
        bx = cover_rect.right() - _CORNER_BTN_SIZE - _CORNER_BTN_MARGIN
    else:
        bx = cover_rect.left() + _CORNER_BTN_MARGIN
    return QRect(bx, by, _CORNER_BTN_SIZE, _CORNER_BTN_SIZE)


# Slack around a corner button defining the zone in which it reveals on
# hover. The heart / download only paint while the cursor is reaching for
# that corner (button + this slack, out to the cover's corner edge) — a
# general hover anywhere over the cover shows just the centred play disc,
# keeping the artwork uncluttered.
_CORNER_HOVER_SLACK = 16


def _corner_hover_rect(cover_rect: QRect, corner: str) -> QRect:
    """Zone in which the ``corner`` button ("br" heart / "bl" download)
    reveals: the button inflated by ``_CORNER_HOVER_SLACK`` toward the
    cover interior, extended out to the cover's own corner edges. Anchored
    at the cover corner so the user sweeps into it naturally."""
    btn = _corner_rect(cover_rect, corner)
    top = btn.top() - _CORNER_HOVER_SLACK
    bottom = cover_rect.bottom()
    if corner == "br":
        left = btn.left() - _CORNER_HOVER_SLACK
        right = cover_rect.right()
    else:
        left = cover_rect.left()
        right = btn.right() + _CORNER_HOVER_SLACK
    return QRect(left, top, right - left, bottom - top)


def _paint_corner_chars(painter: QPainter, btn: QRect, text: str, color: str) -> None:
    """A cover's corner control under the terminal look: characters on a strip."""
    from jellytoast import design_tokens as dt

    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(overlay_disc_qcolor())
    painter.drawRect(btn)
    painter.setFont(dt.font(dt.TYPE_CAPTION))
    painter.setPen(QColor(color))
    painter.drawText(btn, int(Qt.AlignmentFlag.AlignCenter), text)
    painter.restore()


def _paint_progress_ring(
    painter: QPainter,
    cover_rect: QRect,
    fraction: float,
) -> None:
    """Paint a determinate accent-coloured progress ring in the cover's
    bottom-left corner. Replaces the BL download button while a job is
    in flight so the user gets at-a-glance progress without hovering.

    Visual: same dark circular backdrop as the corner buttons (so the
    transition reads as the same control state-changing, not a new
    widget appearing), a dim 2-px track ring, and an accent-coloured
    arc that sweeps clockwise from 12-o'clock as fraction climbs."""
    from jellytoast.icons import ICON_ACCENT

    btn = _corner_rect(cover_rect, "bl")
    if look.terminal():
        _paint_corner_chars(painter, btn, f"{int(fraction * 100)}%", _u.ACCENT)
        return
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    # Backdrop — matches _paint_corner_button so the swap reads as a
    # state change of the same control, not a new widget. Theme-aware:
    # light disc on a light theme.
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(overlay_disc_qcolor())
    painter.drawEllipse(QRectF(btn))

    # Ring geometry — inset so the stroke sits fully inside the
    # backdrop circle. Width tuned so the track + arc read at small
    # sizes without looking heavy.
    stroke_w = 2.4
    inset = stroke_w / 2.0 + 3.0
    ring_rect = QRectF(btn).adjusted(inset, inset, -inset, -inset)

    # Dim track underneath — ink-toned so it reads on the disc in
    # either theme (dark track on a light disc, light on a dark one).
    pen = QPen(QColor(*ink_rgb(), 64))
    pen.setWidthF(stroke_w)
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(ring_rect)

    # Accent arc — Qt's drawArc takes 16ths of a degree, 0° is at 3
    # o'clock and positive sweeps counter-clockwise. We want 12 o'clock
    # start (= 90°) and a clockwise sweep, hence the negative span.
    frac = max(0.0, min(1.0, float(fraction)))
    span_deg = -360.0 * frac
    pen = QPen(QColor(ICON_ACCENT))
    pen.setWidthF(stroke_w)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.drawArc(ring_rect, int(90 * 16), int(span_deg * 16))
    painter.restore()


def _paint_corner_button(
    painter: QPainter,
    cover_rect: QRect,
    corner: str,
    *,
    filled: bool,
    filled_glyph: str,
    outline_glyph: str,
) -> None:
    """Paint a hover-revealed corner button: dark circular backdrop and
    a centred SVG glyph. ``filled`` switches the glyph (filled name
    when True) and tints it accent; ``filled=False`` paints the outline
    glyph in bright white. Mirrors ``CoverOverlayButton`` in style so
    the tile and NP-bar surfaces read as the same control."""
    from jellytoast.icons import ICON_ACCENT, ICON_BRIGHT, _svg_pix

    btn = _corner_rect(cover_rect, corner)
    if look.terminal():
        from jellytoast import kit

        name = filled_glyph if filled else outline_glyph
        _paint_corner_chars(painter, btn, kit.glyph(name), _u.ACCENT if filled else _u.TEXT)
        return
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    # Backdrop — matches CoverOverlayButton's disc so the two surfaces
    # look identical. Theme-aware: light disc on a light theme. No rim:
    # the cover supplies the border.
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(overlay_disc_qcolor())
    painter.drawEllipse(QRectF(btn))
    painter.restore()

    name = filled_glyph if filled else outline_glyph
    color = ICON_ACCENT if filled else ICON_BRIGHT
    pix = _svg_pix(name, color, _CORNER_BTN_GLYPH)
    gx = btn.center().x() - _CORNER_BTN_GLYPH // 2 + 1
    gy = btn.center().y() - _CORNER_BTN_GLYPH // 2 + 1
    painter.drawPixmap(gx, gy, pix)


def _paint_cover_placeholder(painter, rect, radius, kind):
    """Fill the cover slot for a tile/row whose artwork is missing or not yet
    loaded: a faint rounded wash PLUS a centered fallback glyph (a person for
    artists, a music note otherwise) so art-less items read as an intentional
    placeholder instead of a blank dark square — consistent across the grids,
    the home shelves (same delegate), and the song rows. The glyph rides the
    live theme ink at a low alpha, so it stays subtle and flips dark/light."""
    from jellytoast.icons import _svg_pix

    path = QPainterPath()
    path.addRoundedRect(QRectF(rect), radius, radius)
    painter.fillPath(path, QColor(*ink_rgb(), 10))
    gsize = max(14, int(min(rect.width(), rect.height()) * 0.32))
    r, g, b = ink_rgb()
    # Solid hex for the glyph — Qt's QSvgRenderer doesn't parse rgba(); the faint
    # placeholder look comes from the painter opacity below.
    pix = _svg_pix(
        "user" if kind == "artist" else "music_note",
        f"#{r:02x}{g:02x}{b:02x}",
        gsize,
    )
    if pix is not None and not pix.isNull():
        gx = rect.x() + (rect.width() - gsize) // 2
        gy = rect.y() + (rect.height() - gsize) // 2
        painter.save()
        painter.setOpacity(0.34)
        painter.drawPixmap(int(gx), int(gy), pix)
        painter.restore()


def _tile_play_label() -> str:
    """The terminal look's play overlay: ``> play``."""
    return "> " + QCoreApplication.translate("_LibraryListView", "Play").lower()


def _tile_play_font():
    from jellytoast import design_tokens as dt

    return dt.font(dt.TYPE_BODY)


class _TileDelegate(QStyledItemDelegate):
    """Paints one library item in IconMode: cover + title + (year for
    albums) + subtitle. All draw operations — no child widgets, no per-
    row stylesheets. Hover state comes from option.state (the view's
    mouseTracking feeds State_MouseOver automatically); the play
    overlay paints on hover and is hit-tested via :meth:`overlay_rect_for`
    in the view's mousePressEvent. Album-tile subtitle (artist line)
    and year line each have their own click hit-test sub-rect."""

    COVER_SIZE = 180
    OVERLAY_SIZE = 56
    CELL_W = 196  # COVER_SIZE + 16 horizontal gap
    COVER_RADIUS = RADIUS_LG
    # Cell-height presets — picked based on which text lines the
    # delegate is configured to paint. `show_year=True` adds 22px for
    # the year row; `show_subtitle=True` adds 22px for the artist /
    # track-count row. Bottom margin (~12px) baked into the base.
    _CELL_H_BASE = 224  # cover + title + bottom margin
    _CELL_H_YEAR = 22
    _CELL_H_SUBTITLE = 22

    def __init__(self, kind: str, parent=None, show_year: bool = True, show_subtitle: bool = True):
        super().__init__(parent)
        self._kind = kind
        self._show_play_overlay = kind != "artist"
        # Cursor position in viewport coords, pushed by the view on mouse
        # move. The corner buttons (heart / download) only reveal while the
        # cursor is in their corner zone (see _corner_hover_rect); the play
        # overlay still reveals on a general tile hover. None until the
        # first move — corners stay hidden.
        self._hover_pos: "QPoint | None" = None
        # Year line only meaningful for albums; flag is effectively
        # always False for playlists / artists.
        self._show_year = show_year and (kind == "album")
        self._show_subtitle = show_subtitle
        # Pre-scaled cover cache keyed by (cover.cacheKey, logical
        # size, dpr). The cover bitmap is rescaled here once per
        # discrete (cover_size, dpr) pair instead of every paint —
        # otherwise drawPixmap(rect, cover) does an internal scale
        # on every paint, which is the visible shimmer during a
        # drag-resize. Cap keeps memory bounded; eviction is FIFO.
        self._scaled_cover_cache: Dict[tuple, "QPixmap"] = {}
        self._scaled_cover_cache_cap = 256
        self._build_fonts()
        # Theme/font-scale changes can in principle shift TYPE_BODY.size_px
        # at runtime — in jellytoast today font scale needs a restart but
        # wiring this signal future-proofs the cache and matches the
        # contract in [[architecture_live_accent]].
        from jellytoast.player_state import PlayerBus

        PlayerBus.get().theme_changed.connect(self._build_fonts)

    def _build_fonts(self):
        title_font = QFont()
        title_font.setPixelSize(TYPE_BODY.size_px)
        title_font.setBold(True)
        self._title_font = title_font
        self._fm_title = QFontMetrics(title_font)
        caption_font = QFont()
        caption_font.setPixelSize(TYPE_CAPTION.size_px)
        caption_font.setBold(False)
        self._caption_font = caption_font
        self._fm_caption = QFontMetrics(caption_font)

    @property
    def CELL_H(self) -> int:
        h = self._CELL_H_BASE
        if self._show_year:
            h += self._CELL_H_YEAR
        if self._show_subtitle:
            h += self._CELL_H_SUBTITLE
        return h

    def sizeHint(self, option, index):
        return QSize(self.CELL_W, self.CELL_H)

    def paint(self, painter, option, index):
        item = index.data(_LibraryItemsModel.ItemRole)
        if item is None:
            return
        cover = index.data(_LibraryItemsModel.CoverRole)
        rect = option.rect

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        # Re-read theme constants on every paint so live-accent /
        # live-theme changes flow through without per-delegate caches —
        # via the module ref (single attribute lookup) rather than
        # re-running the import machinery per tile.
        _TEXT = _u.TEXT

        # Cover size adapts to the cell — see _effective_cover_size.
        cover_size = self._effective_cover_size(rect)
        content_x = rect.x() + (rect.width() - cover_size) // 2
        cover_rect = QRect(content_x, rect.y(), cover_size, cover_size)

        # Cover paint — rounded square. Placeholder rect for items that
        # haven't loaded artwork yet, or have no artwork available.
        if cover is not None and not cover.isNull():
            scaled = self._scaled_cover(cover, cover_size)
            path = QPainterPath()
            path.addRoundedRect(QRectF(cover_rect), self.COVER_RADIUS, self.COVER_RADIUS)
            painter.save()
            painter.setClipPath(path)
            # drawPixmap(point, pixmap) — no rescale on the paint
            # thread; the bitmap was pre-scaled into the cache.
            painter.drawPixmap(content_x, rect.y(), scaled)
            painter.restore()
        else:
            _paint_cover_placeholder(
                painter, cover_rect, self.COVER_RADIUS, self._kind
            )

        # Keyboard-focus ring — accent-colored 2 px stroke around the
        # cover. Painted ONLY when the owning view's _keyboard_mode
        # flag is set (i.e. focus arrived via Tab / Shortcut, not a
        # mouse click). Qt's State_HasFocus + view.hasFocus() alone
        # weren't enough — clicks on a tile leave focus on the view
        # with currentIndex set, which without this gate would paint
        # the ring as a click feedback (not what we want).
        view_widget = getattr(option, "widget", None)
        kb_mode = bool(getattr(view_widget, "_keyboard_mode", False))
        if (option.state & QStyle.StateFlag.State_HasFocus) and kb_mode:
            ring = QColor(_u.ACCENT)
            ring.setAlpha(220)
            pen = QPen(ring)
            pen.setWidth(2)
            painter.save()
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            # Inset by 1 so the 2 px stroke draws fully inside the
            # cover's bounding rect — otherwise the outer half of
            # the line lands beyond the cover and clips against the
            # cell's edge in tight grids.
            painter.drawRoundedRect(
                QRectF(cover_rect).adjusted(1, 1, -1, -1),
                self.COVER_RADIUS,
                self.COVER_RADIUS,
            )
            painter.restore()

        # Hover overlay: a single translucent disc with the play
        # glyph — matches the tile's corner buttons (no rim). The disc
        # is theme-aware (light on a light theme, dark on dark) and the
        # glyph is theme-ink. Skipped for artists ("play an artist"
        # has no canonical meaning).
        # Hover affordances stay hidden after a touch: Qt's touch→mouse
        # emulation sets the hover state, but a tap there won't fire them.
        hover_ui = touch.hover_affordances()
        if (
            hover_ui
            and self._show_play_overlay
            and option.state & QStyle.StateFlag.State_MouseOver
        ):
            ov_rect = self.overlay_rect_for(rect)
            painter.save()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(overlay_disc_qcolor())
            if look.terminal():
                # Text, not a button: ``> play`` on a strip that keeps it
                # readable over any cover.
                over = self._hover_pos is not None and ov_rect.contains(self._hover_pos)
                painter.drawRect(ov_rect)
                painter.setFont(_tile_play_font())
                painter.setPen(QColor(_u.ACCENT if over else _u.TEXT))
                painter.drawText(ov_rect, int(Qt.AlignmentFlag.AlignCenter), _tile_play_label())
            else:
                painter.drawEllipse(ov_rect)
                # Play triangle — drawn directly with a QPainterPath so we
                # don't depend on QIcon.pixmap() (which intermittently
                # returns a null pixmap when the icon was registered at a
                # different size than requested). Geometry is hand-tuned
                # to look balanced inside the 56px circle.
                cx = ov_rect.center().x()
                cy = ov_rect.center().y()
                tri_w = 14
                tri_h = 16
                # Optical-center nudge — the triangle's visual mass sits
                # slightly left of its bounding-box center, so shift right.
                left = cx - tri_w // 2 + 2
                top = cy - tri_h // 2
                tri = QPainterPath()
                tri.moveTo(left, top)
                tri.lineTo(left + tri_w, cy)
                tri.lineTo(left, top + tri_h)
                tri.closeSubpath()
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(*ink_rgb()))
                painter.drawPath(tri)
            painter.restore()

        # Bottom-left state machine:
        #   • mid-download → always-visible determinate progress ring
        #   • else, cursor in the BL corner zone → check (downloaded) or
        #     download (idle)
        # Bottom-right (heart) reveals only while the cursor is in the BR
        # corner zone. Both corner buttons are gated on the cursor being in
        # their corner (not a general tile hover) so the artwork stays
        # clean — the play overlay alone reveals on a plain hover. The
        # progress RING stays unconditional (it's a status indicator, not a
        # reach-for-it button).
        dl_fraction = float(index.data(_LibraryItemsModel.DownloadFractionRole) or -1.0)
        is_hovered = hover_ui and bool(option.state & QStyle.StateFlag.State_MouseOver)

        def _in_corner(corner: str) -> bool:
            return (
                is_hovered
                and self._hover_pos is not None
                and _corner_hover_rect(cover_rect, corner).contains(self._hover_pos)
            )

        if dl_fraction >= 0.0:
            _paint_progress_ring(painter, cover_rect, dl_fraction)
        elif _in_corner("bl"):
            _paint_corner_button(
                painter,
                cover_rect,
                "bl",
                filled=bool(index.data(_LibraryItemsModel.DownloadedRole)),
                filled_glyph="check_filled",
                outline_glyph="download",
            )
        if _in_corner("br"):
            _paint_corner_button(
                painter,
                cover_rect,
                "br",
                filled=bool(index.data(_LibraryItemsModel.IsFavoriteRole)),
                filled_glyph="favorite_filled",
                outline_glyph="favorite_outline",
            )

        # Title — bold body, centered, eliding. Font + metrics are
        # cached on the delegate via ``_build_fonts()`` and rebound on
        # ``PlayerBus.theme_changed`` — see ``__init__`` for the wiring.
        title_y = cover_rect.bottom() + SPACE_SM + 1
        title_h = 22
        title_rect = QRect(rect.x(), title_y, rect.width(), title_h)
        painter.setFont(self._title_font)
        fm_title = self._fm_title
        painter.setPen(QColor(_TEXT))
        title = item.get("Name") or self.tr("Unknown")
        painter.drawText(
            title_rect,
            int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
            fm_title.elidedText(title, Qt.TextElideMode.ElideRight, title_rect.width() - 8),
        )

        # Caption font for year + subtitle.
        painter.setFont(self._caption_font)
        fm_cap = self._fm_caption

        # Year — albums only, sits between title and subtitle.
        year_y = title_rect.bottom() + 2
        year_h = 18
        year_text = _year_text(item) if self._show_year else ""
        if year_text:
            year_rect = QRect(rect.x(), year_y, rect.width(), year_h)
            painter.setPen(QColor(_TEXT))
            painter.drawText(
                year_rect,
                int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
                year_text,
            )
            subtitle_y = year_rect.bottom() + 2
        else:
            subtitle_y = year_y

        # Subtitle — kind-dependent. Albums show the artist; playlists
        # show track count; artists show first genre.
        subtitle = _compute_subtitle(item, self._kind) if self._show_subtitle else ""
        if subtitle:
            subtitle_rect = QRect(rect.x(), subtitle_y, rect.width(), year_h)
            painter.setPen(QColor(_TEXT))
            painter.drawText(
                subtitle_rect,
                int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
                fm_cap.elidedText(subtitle, Qt.TextElideMode.ElideRight, subtitle_rect.width() - 8),
            )

        painter.restore()

    _fine_steps = False

    def _effective_cover_size(self, cell_rect: QRect) -> int:
        """Cell width minus 8 px breathing room, capped at the
        delegate's natural COVER_SIZE. Used in paint + hit-tests
        so the cover and its overlay scale together when the
        view's adaptive grid produces narrow cells.

        Quantized to 12-px steps in the shrink range so the cover
        bitmap doesn't re-scale on every pixel of resize — the
        scaled-cover cache stays warm across small width deltas
        and the only thing that changes per pixel is the cover's
        center position within the cell."""
        max_cover = max(48, cell_rect.width() - 8)
        if max_cover >= self.COVER_SIZE:
            return self.COVER_SIZE
        # A phone barely resizes (rotation, docking), so the coarse steps
        # only cost cover size there — 12 px steps left up to 11 px of dead
        # space around every cover. Fine steps on a phone.
        step = 4 if self._fine_steps else 12
        return max(48, (max_cover // step) * step)

    def _scaled_cover(self, cover, target_logical: int):
        """Return `cover` scaled to `target_logical` logical pixels,
        from a per-delegate cache. drawPixmap(point, scaled) blits
        without any rescale on the paint thread — that's what
        makes resize smooth instead of shimmery."""
        from PySide6.QtGui import QPixmap  # local: keep top-of-file lean

        try:
            dpr = cover.devicePixelRatioF() or 1.0
        except Exception:
            dpr = 1.0
        # Round dpr so float jitter doesn't bust the cache key.
        dpr_key = round(dpr * 100)
        key = (cover.cacheKey(), target_logical, dpr_key)
        cached = self._scaled_cover_cache.get(key)
        if cached is not None:
            return cached
        target_phys = max(1, int(round(target_logical * dpr)))
        scaled: QPixmap = cover.scaled(
            target_phys,
            target_phys,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        scaled.setDevicePixelRatio(dpr)
        self._scaled_cover_cache[key] = scaled
        if len(self._scaled_cover_cache) > self._scaled_cover_cache_cap:
            # Drop the oldest quarter — dict preserves insertion order.
            drop_n = self._scaled_cover_cache_cap // 4
            for k in list(self._scaled_cover_cache.keys())[:drop_n]:
                del self._scaled_cover_cache[k]
        return scaled

    def overlay_rect_for(self, cell_rect: QRect) -> QRect:
        """Center the play overlay over the cover's center."""
        cover_size = self._effective_cover_size(cell_rect)
        content_x = cell_rect.x() + (cell_rect.width() - cover_size) // 2
        cover_cx = content_x + cover_size // 2
        cover_cy = cell_rect.y() + cover_size // 2
        if look.terminal():  # as big as its text: ``> play``
            fm = QFontMetrics(_tile_play_font())
            w = fm.horizontalAdvance(_tile_play_label()) + 16
            h = fm.height() + 8
            return QRect(cover_cx - w // 2, cover_cy - h // 2, w, h)
        return QRect(
            cover_cx - self.OVERLAY_SIZE // 2,
            cover_cy - self.OVERLAY_SIZE // 2,
            self.OVERLAY_SIZE,
            self.OVERLAY_SIZE,
        )

    def _cover_rect_for(self, cell_rect: QRect) -> QRect:
        """Geometry of the cover square inside the cell. Shared helper
        for the corner-button hit-tests so the view doesn't recompute
        the cover layout."""
        cover_size = self._effective_cover_size(cell_rect)
        content_x = cell_rect.x() + (cell_rect.width() - cover_size) // 2
        return QRect(content_x, cell_rect.y(), cover_size, cover_size)

    def heart_rect_for(self, cell_rect: QRect) -> QRect:
        """Hit-test rect for the bottom-right favorite corner button."""
        return _corner_rect(self._cover_rect_for(cell_rect), "br")

    def download_rect_for(self, cell_rect: QRect) -> QRect:
        """Hit-test rect for the bottom-left download/check corner."""
        return _corner_rect(self._cover_rect_for(cell_rect), "bl")

    def subtitle_rect_for(self, cell_rect: QRect, item: Dict) -> QRect:
        """Sub-rect of the subtitle line. Mirrors :meth:`paint`'s
        vertical math so the view can hit-test artist clicks against
        this rect. Returns empty rect when subtitle is suppressed."""
        if not self._show_subtitle:
            return QRect()
        cover_size = self._effective_cover_size(cell_rect)
        title_y = cell_rect.y() + cover_size + SPACE_SM + 1
        title_bottom = title_y + 22
        year_text = _year_text(item) if self._show_year else ""
        if year_text:
            year_y = title_bottom + 2
            subtitle_y = year_y + 18 + 2
        else:
            subtitle_y = title_bottom + 2
        return QRect(cell_rect.x(), subtitle_y, cell_rect.width(), 18)

    def year_rect_for(self, cell_rect: QRect, item: Dict) -> QRect:
        if not self._show_year:
            return QRect()
        cover_size = self._effective_cover_size(cell_rect)
        title_y = cell_rect.y() + cover_size + SPACE_SM + 1
        title_bottom = title_y + 22
        year_y = title_bottom + 2
        return QRect(cell_rect.x(), year_y, cell_rect.width(), 18)


# ── Row delegate (ListMode) ──────────────────────────────────────────────


class _RowDelegate(QStyledItemDelegate):
    """Paints one library item as a single horizontal row: thumb +
    title + subtitle stack + right-aligned year (album only). Shares
    the cover cache with _TileDelegate via _LibraryItemsModel — the
    180×180 pixmap downscales to a 36×36 thumb at paint via
    scale_pixmap_for_dpr so list mode reuses grid-mode cache slots."""

    THUMB_SIZE = 36
    ROW_HEIGHT = 48
    LEFT_PAD = SPACE_SM
    RIGHT_PAD = SPACE_SM
    GAP = SPACE_SM
    YEAR_W = 60
    THUMB_RADIUS = RADIUS_SM

    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        self._kind = kind
        # Pre-scaled thumb cache keyed by (cover.cacheKey, logical size,
        # dpr). Mirrors _TileDelegate._scaled_cover_cache: the 180×180
        # cover bitmap is rescaled (+ centre-cropped) to the 36px thumb
        # once per discrete (size, dpr) pair instead of every paint —
        # scale_pixmap_for_dpr ran a SmoothTransformation downscale plus
        # a .copy() crop on each repaint otherwise. Cap keeps memory
        # bounded; eviction is FIFO via insertion order.
        self._scaled_cover_cache: Dict[tuple, "QPixmap"] = {}
        self._scaled_cover_cache_cap = 256
        self._build_fonts()
        from jellytoast.player_state import PlayerBus

        PlayerBus.get().theme_changed.connect(self._build_fonts)

    def _build_fonts(self):
        title_font = QFont()
        title_font.setPixelSize(TYPE_BODY.size_px)
        title_font.setBold(True)
        self._title_font = title_font
        self._fm_title = QFontMetrics(title_font)
        sub_font = QFont()
        sub_font.setPixelSize(TYPE_CAPTION.size_px)
        sub_font.setBold(False)
        self._sub_font = sub_font
        self._fm_sub = QFontMetrics(sub_font)
        # Year column uses the same caption tier as the subtitle but
        # doesn't elide — own reference for clarity at paint time.
        self._year_font = sub_font

    def sizeHint(self, option, index):
        w = option.rect.width() if option.rect.width() > 0 else 200
        return QSize(w, self.ROW_HEIGHT)

    def _scaled_thumb(self, cover, target_logical: int):
        """Return `cover` downscaled + centre-cropped to a `target_logical`
        square thumb, from a per-delegate cache. Wraps
        scale_pixmap_for_dpr so visual output is byte-identical to the
        un-cached path, but the SmoothTransformation scale + crop runs
        once per (cacheKey, size, dpr) instead of every paint."""
        dpr = screen_dpr()
        # Round dpr so float jitter doesn't bust the cache key.
        dpr_key = round(dpr * 100)
        key = (cover.cacheKey(), target_logical, dpr_key)
        cached = self._scaled_cover_cache.get(key)
        if cached is not None:
            return cached
        scaled = scale_pixmap_for_dpr(cover, target_logical, dpr)
        self._scaled_cover_cache[key] = scaled
        if len(self._scaled_cover_cache) > self._scaled_cover_cache_cap:
            # Drop the oldest quarter — dict preserves insertion order.
            drop_n = self._scaled_cover_cache_cap // 4
            for k in list(self._scaled_cover_cache.keys())[:drop_n]:
                del self._scaled_cover_cache[k]
        return scaled

    def paint(self, painter, option, index):
        item = index.data(_LibraryItemsModel.ItemRole)
        if item is None:
            return
        cover = index.data(_LibraryItemsModel.CoverRole)
        rect = option.rect

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        _TEXT = _u.TEXT

        # Hover backdrop — faint highlight so the row reads as
        # interactive without committing to a heavy selection chip.
        # Keyboard-focus wash a touch heavier than hover so arrow-
        # key users can see which row Enter would activate.
        if option.state & QStyle.StateFlag.State_HasFocus:
            inset = rect.adjusted(2, 2, -2, -2)
            path = QPainterPath()
            path.addRoundedRect(QRectF(inset), rad(4), rad(4))
            painter.fillPath(path, QColor(*ink_rgb(), 22))
        elif option.state & QStyle.StateFlag.State_MouseOver:
            if look.terminal():  # accent text, no wash
                _TEXT = _u.ACCENT
            else:
                inset = rect.adjusted(2, 2, -2, -2)
                path = QPainterPath()
                path.addRoundedRect(QRectF(inset), rad(4), rad(4))
                painter.fillPath(path, QColor(*ink_rgb(), 13))

        # Thumb cell — centered vertically inside the row.
        thumb_y = rect.y() + (rect.height() - self.THUMB_SIZE) // 2
        thumb_rect = QRect(
            rect.x() + self.LEFT_PAD,
            thumb_y,
            self.THUMB_SIZE,
            self.THUMB_SIZE,
        )
        if cover is not None and not cover.isNull():
            scaled = self._scaled_thumb(cover, self.THUMB_SIZE)
            path = QPainterPath()
            path.addRoundedRect(QRectF(thumb_rect), self.THUMB_RADIUS, self.THUMB_RADIUS)
            painter.save()
            painter.setClipPath(path)
            painter.drawPixmap(thumb_rect, scaled)
            painter.restore()
        else:
            _paint_cover_placeholder(
                painter, thumb_rect, self.THUMB_RADIUS, self._kind
            )

        # Text columns — title + subtitle stacked, year right-aligned.
        year_text = _year_text(item) if self._kind == "album" else ""

        text_x = thumb_rect.right() + self.GAP
        text_right = rect.right() - self.RIGHT_PAD
        if year_text:
            text_right -= self.YEAR_W + self.GAP
        text_w = max(0, text_right - text_x)

        # Font + metrics are cached on the delegate (`_build_fonts`)
        # and refreshed on `PlayerBus.theme_changed`.
        title_font = self._title_font
        fm_title = self._fm_title

        subtitle = _compute_subtitle(item, self._kind)
        if subtitle:
            title_h = 20
            sub_h = 16
            title_y = rect.y() + (rect.height() - (title_h + sub_h)) // 2
            sub_y = title_y + title_h
            title_rect = QRect(text_x, title_y, text_w, title_h)
            sub_rect = QRect(text_x, sub_y, text_w, sub_h)
        else:
            title_rect = QRect(text_x, rect.y(), text_w, rect.height())
            sub_rect = QRect(text_x, rect.y(), 0, 0)

        painter.setFont(title_font)
        painter.setPen(QColor(_TEXT))
        title = item.get("Name") or self.tr("Unknown")
        painter.drawText(
            title_rect,
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            fm_title.elidedText(title, Qt.TextElideMode.ElideRight, title_rect.width()),
        )

        if subtitle:
            painter.setFont(self._sub_font)
            painter.setPen(QColor(_TEXT))
            painter.drawText(
                sub_rect,
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                self._fm_sub.elidedText(subtitle, Qt.TextElideMode.ElideRight, sub_rect.width()),
            )

        if year_text:
            painter.setFont(self._year_font)
            painter.setPen(QColor(_TEXT))
            year_rect = QRect(
                rect.right() - self.RIGHT_PAD - self.YEAR_W,
                rect.y(),
                self.YEAR_W,
                rect.height(),
            )
            painter.drawText(
                year_rect,
                int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                year_text,
            )

        painter.restore()

    def subtitle_rect_for(self, cell_rect: QRect, item: Dict) -> QRect:
        """Sub-rect of the subtitle line. Mirrors :meth:`paint`'s
        vertical math so the view can hit-test artist clicks here."""
        subtitle = _compute_subtitle(item, self._kind)
        if not subtitle:
            return QRect()
        year_text = _year_text(item) if self._kind == "album" else ""
        text_x = cell_rect.x() + self.LEFT_PAD + self.THUMB_SIZE + self.GAP
        text_right = cell_rect.right() - self.RIGHT_PAD
        if year_text:
            text_right -= self.YEAR_W + self.GAP
        text_w = max(0, text_right - text_x)
        title_h = 20
        sub_h = 16
        title_y = cell_rect.y() + (cell_rect.height() - (title_h + sub_h)) // 2
        sub_y = title_y + title_h
        return QRect(text_x, sub_y, text_w, sub_h)

    def year_rect_for(self, cell_rect: QRect, item: Dict) -> QRect:
        if self._kind != "album":
            return QRect()
        year_text = _year_text(item)
        if not year_text:
            return QRect()
        return QRect(
            cell_rect.right() - self.RIGHT_PAD - self.YEAR_W,
            cell_rect.y(),
            self.YEAR_W,
            cell_rect.height(),
        )


# ── Helpers shared by both delegates ─────────────────────────────────────


def _compute_subtitle(item: Dict, kind: str) -> str:
    if kind == "playlist":
        count = item.get("ChildCount") or 0
        return (
            QCoreApplication.translate("LibraryGrid", "{0} tracks").format(count)
            if count != 1
            else QCoreApplication.translate("LibraryGrid", "1 track")
        )
    if kind == "artist":
        genres = [g for g in (item.get("Genres") or []) if g]
        return genres[0] if genres else ""
    # Default (album): artist line. AlbumArtists is a list of {Id, Name}
    # dicts (both providers) — a bare ", ".join would raise TypeError on
    # dicts, so extract Name and skip non-dict entries.
    return item.get("AlbumArtist") or ", ".join(
        a.get("Name", "")
        for a in (item.get("AlbumArtists") or [])
        if isinstance(a, dict) and a.get("Name")
    )


def _artist_id_for_album(item: Dict) -> str:
    """First album-artist id from the album item's metadata, if any.
    Both Jellyfin and SubsonicProvider's _adapt_album emit an
    ``AlbumArtists`` list of {Id, Name}; ``ArtistItems`` is a
    Jellyfin-only sibling field."""
    for field in ("AlbumArtists", "ArtistItems"):
        arr = item.get(field) or []
        if arr and isinstance(arr, list):
            first = arr[0] or {}
            aid = first.get("Id") if isinstance(first, dict) else ""
            if aid:
                return aid
    return ""


def _year_text(item: Dict) -> str:
    """Album year as a display string: ProductionYear if present, else the
    leading 4 digits of PremiereDate, else ''. Single source of truth for the
    paint + rect sites so they can't drift."""
    y = item.get("ProductionYear")
    if y:
        return str(y)
    pd = (item.get("PremiereDate") or "").strip()
    if pd[:4].isdigit():
        return pd[:4]
    return ""


def _year_int(item: Dict) -> int:
    """Album year as an int for the year-filter click, 0 when absent. Derived
    from ``_year_text`` so a year shown from PremiereDate (Subsonic albums +
    some Jellyfin items) is clickable too, not just a plain ProductionYear."""
    txt = _year_text(item)
    return int(txt) if txt.isdigit() else 0


# ── View ─────────────────────────────────────────────────────────────────


class _LibraryListView(QListView):
    """QListView tuned for the library grid surface. Swaps between
    IconMode (multi-column tile grid) and ListMode (single-column row
    stack) via :meth:`set_mode`. Hit-tests the delegate sub-rects so
    the play overlay, subtitle (artist link), and year (year-filter
    link) each route to their own signal.

    Grid layout uses a FIXED cell size (set once via setGridSize on
    construction and on mode switch). Qt's setResizeMode(Adjust)
    handles the column count automatically as the window resizes —
    items wrap to a new row whenever they cross the viewport edge,
    no client-side recompute required. The result: dragging the
    window edge within a column band is completely free (no
    relayouts, no repaints), and crossing into a new band reflows
    once via Qt's built-in path."""

    play_requested = Signal(str)  # item_id
    browse_requested = Signal(str)  # item_id
    artist_browse_requested = Signal(str)  # artist_id
    year_browse_requested = Signal(int)  # year

    def __init__(self, tile_delegate: _TileDelegate, row_delegate: _RowDelegate, parent=None):
        super().__init__(parent)
        self._tile_delegate = tile_delegate
        self._row_delegate = row_delegate
        self._mode = "grid"
        self.setItemDelegate(tile_delegate)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setSpacing(0)
        # Viewport transparency — same trick as library_grid's old
        # scroll area: prevents the default-palette base colour from
        # flashing under the body QSS cascade on first show.
        vp = self.viewport()
        vp.setAutoFillBackground(False)
        vp.setBackgroundRole(QPalette.ColorRole.NoRole)
        self.setStyleSheet("QListView { background: transparent; border: none; }")
        # Hover → prewarm: matches the old LibraryTile.enterEvent
        # path. Mouse moves over an item → fire background fetches
        # for get_item + get_album_tracks so that a subsequent click
        # resolves from cache instead of waiting on the network.
        # Idempotent — each item is prewarmed at most once per view
        # lifetime via the _prewarmed set.
        self._prewarmed: set = set()
        self.entered.connect(self._on_entered)
        # Tracks whether focus arrived via keyboard (Tab / Shortcut)
        # or mouse. The delegate paints the focus ring ONLY in
        # keyboard mode so a click doesn't leave a lingering accent
        # ring on the clicked tile.
        self._keyboard_mode = False
        from jellytoast.keyboard_focus import register_keyboard_mode_view

        register_keyboard_mode_view(self)
        # Layout is recomputed once at construction and then again
        # only after the user pauses resizing (settle timer below).
        # During an active drag, setGridSize / setViewportMargins
        # are NOT called — items stay rock-still while the right
        # edge briefly opens a gap, then reflow once the drag
        # ends. This is what makes the resize visually smooth:
        # items aren't shifting per pixel of viewport width.
        self._last_grid_size = QSize()
        # Tracked alongside _last_grid_size because cell_w can repeat
        # across a column-count band boundary (735//3 == 980//4 == 245)
        # — a pure size-equality cache would then skip the relayout.
        self._last_cols = -1
        self._settle_timer = QTimer(self)
        self._settle_timer.setSingleShot(True)
        self._settle_timer.setInterval(120)
        self._settle_timer.timeout.connect(self._apply_grid_size)
        self._apply_grid_size()

    # Spotify-style grid: column count comes from breakpoints below
    # (so 3-col density holds across a wide span of widths instead
    # of flipping every ~200 px) and the cells grow to fill the
    # viewport. The cover stays at COVER_SIZE (180 px) whenever
    # the cell is wide enough; below that, _effective_cover_size
    # shrinks the cover to fit — but it quantizes to coarse steps
    # so the cover bitmap only re-scales at those discrete steps,
    # not every pixel of resize. Combined with the delegate's
    # pre-scaled pixmap cache, this is what eliminates the shimmer.
    MIN_TILE_WIDTH = 110
    _BASE_HMARGIN = 24
    # Tighter right margin so covers sit closer to the A–Z rail (the left keeps
    # 24px breathing room from the window edge). Trims the "pinch too much"
    # gap between the grid and the alphabet index.
    _RIGHT_HMARGIN = 16

    # (avail_upper_exclusive_logical_px, col_count). Tuned so a
    # narrow ~450-px viewport still holds 3 columns; default
    # 920-px window opens at 4 columns; wider windows step up
    # one column at each band edge.
    _COL_BANDS = (
        (200, 1),
        (400, 2),
        (760, 3),
        (1100, 4),
        (1460, 5),
        (1840, 6),
        (2240, 7),
        (2660, 8),
    )

    def _cols_for_width(self, available: int) -> int:
        for upper, cols in self._COL_BANDS:
            if available < upper:
                return cols
        return self._COL_BANDS[-1][1]

    # Phone: the A–Z rail floats over the view's right margin (it isn't a
    # layout column), so equal side margins centre the columns on the screen
    # without spending the rail's width twice. The scroll bar is hidden while
    # the rail shows — it would sit on top of the rail's track.
    _side_rail = 0
    _PHONE_HMARGIN = 24

    def set_side_rail(self, width: int) -> None:
        width = max(0, int(width))
        if width == self._side_rail:
            return
        self._side_rail = width
        self.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            if width
            else Qt.ScrollBarPolicy.ScrollBarAlwaysOn
        )
        self._last_cols = -1  # force the relayout
        self._apply_grid_size()

    def _hmargins(self) -> "tuple[int, int]":
        if self._side_rail:
            return self._PHONE_HMARGIN, self._PHONE_HMARGIN
        return self._BASE_HMARGIN, self._RIGHT_HMARGIN

    def _available_width(self) -> int:
        """Logical px left for tiles after the scrollbar + side margins
        — the input to both the column-band lookup and cell sizing."""
        sb = self.verticalScrollBar()
        sb_w = sb.sizeHint().width() if sb is not None and not self._side_rail else 0
        left, right = self._hmargins()
        return max(self.MIN_TILE_WIDTH, self.width() - sb_w - left - right)

    def _apply_grid_size(self):
        """Cells fill the viewport; column count comes from the
        breakpoint table. setGridSize fires only when the cell size
        OR the column count changed, but the cover bitmap is quantized
        + pre-scaled by the delegate so the shimmer is avoided."""
        if self._mode != "grid":
            return
        cell_h = self._tile_delegate.CELL_H
        available = self._available_width()
        cols = self._cols_for_width(available)
        # Guard against an exact divide: `available // cols` can make
        # `cols * cell_w == available` exactly, which leaves QListView's
        # IconMode wrap logic zero headroom — it then fits one fewer
        # column and wraps the last tile. Shaving ~2 px per column keeps
        # the cells filling the viewport (the gap is sub-1%) while
        # guaranteeing the intended column count always fits.
        cell_w = max(self.MIN_TILE_WIDTH, (available - 2 * cols) // cols)
        new_grid = QSize(cell_w, cell_h)
        # Re-apply when either the cell size or the column count changed.
        # The column-count guard matters because cell_w can repeat across
        # a band boundary — a pure size cache would skip the relayout.
        if new_grid == self._last_grid_size and cols == self._last_cols:
            return
        self._last_grid_size = new_grid
        self._last_cols = cols
        self.setGridSize(new_grid)
        left, right = self._hmargins()
        self.setViewportMargins(left, 0, right, 0)
        # A column-count change is a structural reflow; force it so the
        # view never sits at a stale density after a coincidental
        # cell_w match.
        self.scheduleDelayedItemsLayout()

    def showEvent(self, event):
        super().showEvent(event)
        # __init__'s _apply_grid_size ran against the pre-layout default
        # width (~100 px), so the grid opens at 1 column until something
        # corrects it. On a quiet launch the first resizeEvent's settle
        # timer handles that — but a boot-time race (deferred show, a
        # screen/DPR re-evaluation right after map) can leave the grid
        # stuck at the stale density. Re-apply once geometry is real;
        # singleShot(0) defers past the current event batch so
        # self.width() reflects the laid-out size.
        if self._mode == "grid":
            QTimer.singleShot(0, self._apply_grid_size)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._mode != "grid":
            return
        # A column-count change is a coarse, intentional band-boundary
        # event — apply it promptly so the grid never sits at the wrong
        # density (the launch / screen-change race). Sub-band width
        # changes still defer to the settle timer so drag-resize stays
        # smooth: items hold their last-settled positions, a right-edge
        # gap briefly opens, then they reflow once the user pauses.
        if self._cols_for_width(self._available_width()) != self._last_cols:
            self._apply_grid_size()
        else:
            self._settle_timer.start()

    def set_mode(self, mode: str):
        if mode == self._mode:
            return
        self._mode = mode
        if mode == "list":
            self.setItemDelegate(self._row_delegate)
            self.setViewMode(QListView.ViewMode.ListMode)
            self.setFlow(QListView.Flow.TopToBottom)
            self.setWrapping(False)
            self.setViewportMargins(
                self._BASE_HMARGIN,
                0,
                self._RIGHT_HMARGIN,
                0,
            )
            # Drop the grid-size override so list rows use the
            # row-delegate's natural sizeHint. Invalidate the cache
            # too — next switch back to grid must re-apply.
            self.setGridSize(QSize())
            self._last_grid_size = QSize()
            self._last_cols = -1
        else:
            self.setItemDelegate(self._tile_delegate)
            self.setViewMode(QListView.ViewMode.IconMode)
            self.setFlow(QListView.Flow.LeftToRight)
            self.setWrapping(True)
            self._apply_grid_size()
        self.setResizeMode(QListView.ResizeMode.Adjust)
        # Force a re-layout so uniform item sizes pick up the new
        # delegate's sizeHint immediately. Without this, the first
        # paint after a mode switch can use the stale cell metrics.
        self.scheduleDelayedItemsLayout()


    def mouseMoveEvent(self, e):
        # Track the cursor so the tile delegate can reveal the heart /
        # download corner buttons only while the cursor is in their corner
        # zone (the play overlay still reveals on a plain tile hover). Qt
        # repaints a cell when the *hover index* changes, but NOT for
        # movement WITHIN one cell — so we repaint the hovered cell here as
        # the cursor crosses a corner-zone boundary. Grid mode only; list
        # rows have no corner buttons.
        if self._mode == "grid":
            pos = e.position().toPoint()
            self._tile_delegate._hover_pos = pos
            idx = self.indexAt(pos)
            if idx.isValid():
                self.viewport().update(self.visualRect(idx))
        super().mouseMoveEvent(e)

    def leaveEvent(self, e):
        # Drop the cached cursor position so corner buttons can't linger if
        # the pointer leaves the viewport between move events. Qt also
        # clears State_MouseOver on leave, so the hovered cell repaints
        # without the buttons regardless; this keeps the state honest.
        self._tile_delegate._hover_pos = None
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        # Mouse interaction drops keyboard mode so the focus ring
        # stops painting on whichever tile was last keyboard-focused.
        if self._keyboard_mode:
            self._keyboard_mode = False
            self.viewport().update()
        if e.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(e)
            return
        pos = e.position().toPoint()
        idx = self.indexAt(pos)
        if not idx.isValid():
            super().mousePressEvent(e)
            return
        item = idx.data(_LibraryItemsModel.ItemRole) or {}
        item_id = item.get("Id", "")
        cell = self.visualRect(idx)

        if self._mode == "grid":
            # Hit-test order: heart → download → overlay → year → subtitle
            # → fall through. Corner buttons sit on top of the cover
            # so they outrank the play overlay; they're hover-revealed
            # but Qt's underMouse state implies hover anyway.
            # Corner buttons + the play disc are revealed by mouse HOVER;
            # a finger never hovers, so on touch a tap anywhere on the tile
            # opens it (play / favorite / download live in its long-press
            # menu and on the album page instead).
            hover_live = not touch.is_touch_event(e) and touch.hover_affordances()
            heart_rect = self._tile_delegate.heart_rect_for(cell)
            if hover_live and heart_rect.contains(pos) and item_id:
                self._toggle_favorite(item, item_id)
                e.accept()
                return
            dl_rect = self._tile_delegate.download_rect_for(cell)
            if hover_live and dl_rect.contains(pos) and item_id:
                # During an in-flight download the BL slot is the
                # progress ring — clicks fall through to the normal
                # browse so the user doesn't accidentally cancel by
                # poking a moving target.
                dl_fraction = float(idx.data(_LibraryItemsModel.DownloadFractionRole) or -1.0)
                if dl_fraction < 0.0:
                    self._toggle_download(item, item_id)
                    e.accept()
                    return
            ov_rect = self._tile_delegate.overlay_rect_for(cell)
            if (
                hover_live
                and self._tile_delegate._show_play_overlay
                and ov_rect.contains(pos)
                and item_id
            ):
                self.play_requested.emit(item_id)
                e.accept()
                return
            year_rect = self._tile_delegate.year_rect_for(cell, item)
            if year_rect.contains(pos):
                year_int = _year_int(item)
                if year_int:
                    self.year_browse_requested.emit(year_int)
                    e.accept()
                    return
            sub_rect = self._tile_delegate.subtitle_rect_for(cell, item)
            if sub_rect.contains(pos):
                aid = _artist_id_for_album(item) if self._kind_of(item) == "album" else ""
                if aid:
                    self.artist_browse_requested.emit(aid)
                    e.accept()
                    return
        else:
            year_rect = self._row_delegate.year_rect_for(cell, item)
            if year_rect.contains(pos):
                year_int = _year_int(item)
                if year_int:
                    self.year_browse_requested.emit(year_int)
                    e.accept()
                    return
            sub_rect = self._row_delegate.subtitle_rect_for(cell, item)
            if sub_rect.contains(pos):
                aid = _artist_id_for_album(item) if self._kind_of(item) == "album" else ""
                if aid:
                    self.artist_browse_requested.emit(aid)
                    e.accept()
                    return

        # Fall through — primary click on the cell is a browse.
        if item_id:
            self.browse_requested.emit(item_id)
            e.accept()
            return
        super().mousePressEvent(e)

    # ── Corner-button click handlers ────────────────────────────────────
    #
    # Both follow the same optimistic pattern as the NP bar / mini player:
    # we mutate the item dict in place, fire the bus signal so other
    # surfaces (mini player, bar) re-paint, and dispatch the actual
    # server / offline call asynchronously. The model's
    # ``favorite_toggled`` / ``download_progress`` subscriptions also
    # listen to the signal so the tile updates without us touching the
    # model directly.

    def _toggle_favorite(self, item: Dict, item_id: str) -> None:
        toggle_tile_favorite(item, item_id)

    def _toggle_download(self, item: Dict, item_id: str) -> None:
        """BL-corner click: download if idle, remove (with cascade
        confirmation for parents) if already on disk."""
        from jellytoast import offline

        if not offline.is_downloaded(item_id):
            offline.download(item)
            return

        # Already downloaded — same cascade-confirm flow as the
        # right-click menu so a stray click doesn't nuke an album's
        # worth of files.
        from jellytoast.frosted_dialog import frosted_confirm

        kind = self._tile_delegate._kind
        cascade_kinds = ("album", "playlist", "artist")
        if kind in cascade_kinds:
            name = item.get("Name") or self.tr("this {0}").format(kind)
            if not frosted_confirm(
                self,
                self.tr("Remove download"),
                self.tr("Remove the downloaded files for “{0}”?").format(name),
                confirm_text=self.tr("Remove"),
                destructive=True,
            ):
                return
        offline.remove(item_id)

    def contextMenuEvent(self, e):
        """Right-click (or long-press, on touch) a tile → the shared tile
        menu (see :func:`show_tile_context_menu`)."""
        idx = self.indexAt(e.pos())
        item = idx.data(_LibraryItemsModel.ItemRole) if idx.isValid() else None
        if not item or not item.get("Id"):
            super().contextMenuEvent(e)
            return
        show_tile_context_menu(
            self,
            item,
            self._tile_delegate._kind,
            e.globalPos(),
            on_play=self.play_requested.emit if self._tile_delegate._show_play_overlay else None,
        )

    def first_visible_row(self) -> int:
        """Top-left row currently on screen, from cell math — the hook
        ``keyboard_focus._seed_first_index`` prefers over ``indexAt``,
        which is unreliable in IconMode + Wrapping + UniformItemSizes
        (it hit-tests a layout index that goes stale after batched
        appends). Without this, pressing Down after scrolling deep into
        the library seeded the cursor at row 0 instead of the tile the
        user is looking at. Returns -1 when the geometry isn't known."""
        model = self.model()
        if model is None or model.rowCount() == 0:
            return -1
        cell_h = getattr(getattr(self, "_tile_delegate", None), "CELL_H", 0)
        if self._mode == "list":
            rd = getattr(self, "_row_delegate", None)
            cell_h = getattr(rd, "ROW_HEIGHT", 0)
            cols = 1
        else:
            cols = max(1, getattr(self, "_last_cols", 1) or 1)
        if not cell_h:
            return -1
        y = max(0, self.verticalScrollBar().value())
        row = (y // cell_h) * cols
        return min(row, model.rowCount() - 1)

    def focusInEvent(self, e):
        """Flip into "keyboard mode" when focus arrived by KEYBOARD; stay
        out of it for a mouse click. Mode toggles whether the delegate
        paints the accent focus ring — the ring is a keyboard affordance,
        not click feedback.

        Delegates to the shared ``keyboard_focus`` helpers rather than
        keeping its own copy of the rule. This view is where the recipe
        was first proven and the helpers were extracted FROM it, but it
        was never migrated — so it kept an independent reasons list that
        still counted Qt's OtherFocusReason as keyboard. That is the
        reason clicking Home out of the now-playing page lit a ring on
        the first album: hiding the focused page makes Qt hand this view
        focus with exactly that reason. The helper now gates it on the
        user's last input being a key."""
        keyboard_focus_in(self, e)
        super().focusInEvent(e)

    def focusOutEvent(self, e):
        keyboard_focus_out(self, e)
        super().focusOutEvent(e)

    def keyPressEvent(self, e):
        """Arrow keys engage keyboard mode + seed the focus cursor
        to the first visible tile if nothing's selected yet. Enter
        opens the focused tile (browse, not play — keyboard users
        commit twice to start playback)."""
        # Arrow keys engage keyboard mode and seed the cursor to the
        # top-left VISIBLE tile (Qt's default Down would just scroll).
        # Shared helper — same rule as every other list surface.
        if keyboard_arrow_press(self, e):
            e.accept()
            return
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            idx = self.currentIndex()
            if idx.isValid():
                item = idx.data(_LibraryItemsModel.ItemRole) or {}
                item_id = item.get("Id", "")
                if item_id:
                    self.browse_requested.emit(item_id)
                    e.accept()
                    return
        super().keyPressEvent(e)

    def _kind_of(self, item: Dict) -> str:
        # Trust the active delegate's kind — the model only holds one
        # kind at a time (the grid switches model on kind change).
        return self._tile_delegate._kind

    @Slot(QModelIndex)
    def _on_entered(self, idx: QModelIndex):
        """Hover prewarm: fire the get_item + get_tracks fetches that
        a subsequent click on this item will need, so the click
        resolves from the api's in-memory cache instead of waiting on
        the network. Mirrors LibraryTile.enterEvent's prewarm_detail
        for the widget-based path. Skipped for artists (they route
        to ArtistPage, which has its own preload). Idempotent — each
        item is warmed once per view lifetime."""
        if not idx.isValid():
            return
        item = idx.data(_LibraryItemsModel.ItemRole) or {}
        item_id = item.get("Id", "")
        if not item_id or item_id in self._prewarmed:
            return
        kind = self._kind_of(item)
        if kind == "artist":
            self._prewarmed.add(item_id)
            return
        self._prewarmed.add(item_id)
        from jellytoast.async_io import run_async

        api = get_provider()
        fetch_tracks = api.get_playlist_items if kind == "playlist" else api.get_album_tracks
        run_async(
            api.get_item,
            item_id,
            on_result=lambda _r: None,
            on_error=lambda _e: None,
        )
        run_async(
            fetch_tracks,
            item_id,
            on_result=lambda _r: None,
            on_error=lambda _e: None,
        )
        # Album tiles also prewarm the now-playing-bar cover slot
        # so a click → play resolves the bar's cover from cache.
        if kind == "album":
            url = api.get_image_url(item_id, "Primary", 256)
            if url:
                from jellytoast.ui_helpers import load_image_async

                load_image_async(
                    f"{item_id}|npbar",
                    url,
                    256,
                    256,
                    lambda _pix: None,
                    rounded_radius=0,
                    on_error=lambda: None,
                    priority="high",
                )


# ── Grid ────────────────────────────────────────────────────────────────


class LibraryGrid(_PaginatorMixin, QWidget):
    """Responsive grid of library items. QListView + QAbstractListModel
    + QStyledItemDelegate under the hood — no per-row widgets, so a
    1000-album browse renders in a single model reset and cover-loading
    + scroll stay on the cheap delegate-paint path.

    ``kind`` controls what's fetched and how each item is rendered:
      "album"    → IncludeItemTypes=MusicAlbum, subtitle = artist
      "playlist" → IncludeItemTypes=Playlist,   subtitle = track count
      "artist"   → IncludeItemTypes=MusicArtist, subtitle = first genre
    """

    play_requested = Signal(str)
    browse_requested = Signal(str)
    artist_browse_requested = Signal(str)
    year_browse_requested = Signal(int)

    _items_loaded = Signal(object)
    _refresh_loaded = Signal(object)

    # PAGE_SIZE is a default; load_items overrides it per-instance with the
    # canonical 100-per-page value (see library_paginator.load_items). Kept as
    # a class attr at the same value so a pre-load read can't AttributeError.
    PAGE_SIZE = 100
    SCROLL_NEAR_BOTTOM = 0.8
    # A cover load that errors (cold/slow server right after login,
    # QNAM concurrency cap, transient timeout) is retried by the idle
    # prefetch pass rather than waiting for the user to scroll it back
    # into view. Capped so a genuinely offline grid stops eventually.
    COVER_RETRY_LIMIT = 4
    # How long a capped row stays benched before a visible pass gives it
    # a fresh retry budget (see _cover_retry_wall).
    COVER_RETRY_FORGIVE_SEC = 60.0

    # On a first cold load, fire cover requests for the top-of-grid
    # rows immediately (before the QListView has computed its visible
    # range). The main window pairs this with a short reveal delay so
    # the first paint shows tiles already populated instead of a flash
    # of empty cells. 16 ≈ 4 cols × 4 rows, the typical above-the-fold
    # surface on a default-size window.
    _INITIAL_PRELOAD_ROWS = 16

    # How far PAST the visible window the idle prefetch prewarms covers.
    # The prefetch used to walk the ENTIRE library, which on a large one
    # (~5,200 albums, first external user) kept the server saturated
    # generating thumbnails and churned the bounded cover caches. Bounding
    # it to a viewport-following window (re-anchored on scroll) keeps
    # scroll-ahead instant while never requesting/holding more than a few
    # hundred covers at once. A library smaller than this prewarms fully.
    _PREFETCH_AHEAD = 240

    # Covers are fetched from the server at one fixed physical size,
    # independent of the current display DPR. The cache identity in
    # load_image_async's L2 raw tier is keyed by semantic id (the
    # album id), so a fixed source size means a cover fetched once
    # serves every DPR forever — the tile delegate rescales to the
    # exact DPR-correct size at paint time (_scaled_cover) anyway.
    # Baking the live DPR into the request instead (the old
    # `max(COVER_SIZE, COVER_SIZE * dpr)`) fragmented the cache:
    # every distinct DPR the app ever ran at — 1.25, 1.8, 2.0 all
    # show up on a fractional-scaled Wayland session — got its own
    # cache slot, so scrolling a library that was "fully loaded"
    # under a different DPR re-hit the network. 540 = COVER_SIZE×3
    # covers up to a 3× display sharply; higher just upscales a
    # thumbnail at paint, imperceptible.
    _COVER_SOURCE_PX = _TileDelegate.COVER_SIZE * 3

    _ITEM_TYPE = {"album": "MusicAlbum", "playlist": "Playlist", "artist": "MusicArtist"}
    # Per-kind cache file. Sharing a single "library.json" across all
    # kinds means every swap (Albums → Playlists → Artists) invalidates
    # the previous one's cache; per-kind files let each kind retain its
    # cached browse independently.
    CACHE_NAME = "library"

    def __init__(self, kind: str = "album", parent=None):
        super().__init__(parent)
        self.api = get_provider()
        self.kind = kind
        # Per-instance cache name so album / playlist / artist grids
        # each persist to their own file.
        self._cache_name = f"{self.CACHE_NAME}_{kind}"
        from jellytoast.settings import get_settings

        s = get_settings()
        # Raw scope as given to load_items — a single parent id (str) or
        # a multi-library fetch plan (list[str]); _parent_ids holds the
        # normalized plan (see _PaginatorMixin.load_items).
        self._parent_id = ""
        self._parent_ids: list = [""]
        self._genre_id: str = ""
        self._year: str = ""
        self._sort_by: str = s.library_sort_by or "SortName"
        self._sort_order: str = (
            "Descending" if s.library_sort_order == "descending" else "Ascending"
        )
        self._view_mode: str = s.library_view_mode

        # Pagination state.
        self._loaded_count: int = 0
        self._has_more: bool = False
        self._loading_more: bool = False
        self._auto_paginate: bool = False
        # Set by the cache-hit path when the cache was partial
        # (`complete: False`). Triggers a background page-by-page
        # pagination to fill out the rest of the library, so the next
        # cold launch renders everything from cache without paging.
        # Cleared when the tail is reached (_has_more flips False).
        self._completing_partial_cache: bool = False
        # Set by the cache-hit path to whether the loaded disk cache was
        # a *complete* multi-page browse. Gates the tail-growth probe in
        # _on_refresh_loaded: a complete cache that hasn't grown needs no
        # rebuild, but a complete cache can hide an album added PAST the
        # first page (the page-1 refresh signature can't see it), so we
        # probe the tail. Partial caches already self-heal via the
        # buffered backfill, so they don't need the probe.
        self._cache_was_complete: bool = False
        # Silent backfill buffer — when a cache hit lands a partial
        # cache we treat it as complete for the UI (no scroll
        # pagination, no "Loading more…" footer) and fetch the
        # remaining pages here. Items accumulate WITHOUT touching
        # the rendered model, so the user just sees their cached
        # items. When the tail is reached we save the combined
        # payload back to disk with complete=True — next launch
        # renders everything in one paint.
        self._partial_cache_buffer: List[Dict] = []
        # The silent full-list rebuild's own buffer (from offset 0). Kept
        # apart from the top-up buffer above, which scrolling drains onto
        # the grid's tail — sharing it appended the whole list again.
        self._rebuild_buffer: List[Dict] = []
        # True while a silent fill/rebuild is in flight. Gates the
        # two paths so a cache-hit-triggered top-up doesn't try to
        # share the buffer with a refresh-triggered full rebuild.
        self._silent_fetch_in_flight: bool = False
        # Monotonic load-generation token. Every load_items() bumps it;
        # async result handlers + the auto-paginate cascade capture the
        # value live at dispatch and bail when it no longer matches, so a
        # second load_items() (e.g. _route_home AND _retry_empty_native_views
        # both firing on sign-in) cleanly supersedes the first instead of
        # running two concurrent pagination cascades that double-append every
        # page and corrupt the shared pagination offset (which both doubled
        # albums AND truncated the grid mid-library). See
        # session_active_dup_albums_bug memory.
        self._load_gen: int = 0

        # Cover-loading bookkeeping.
        self._covers_loaded: set = set()
        self._prefetch_idx: int = 0
        # Per-row cover-load failure count, so a flaky cover gets a
        # bounded number of idle-prefetch retries (COVER_RETRY_LIMIT)
        # before we give up on it.
        self._cover_retries: dict = {}
        # row → monotonic() of its LAST failure. A row at the retry cap
        # is forgiven once its last failure is COVER_RETRY_FORGIVE_SEC
        # old AND it's visible again — so a transient server hiccup
        # (Navidrome mid-scan 500s, a restart) doesn't blank tiles for
        # the whole session (2026-07 art audit, F4).
        self._cover_retry_wall: dict = {}
        # Rows whose cover load was DEFERRED because we were (auto-)
        # offline when it fired — the image gate short-circuits to a
        # synchronous error without touching the network. Kept marked
        # "loaded" so the normal passes skip them, but remembered here so
        # the offline→online transition re-fetches them instead of
        # leaving the tile permanently blank after a connectivity flap.
        self._cover_failed: set = set()

        # Refresh scope tracked across the cache hit → background
        # refresh round-trip so the refresh callback knows what scope
        # to validate against and persist to.
        self._refresh_scope: dict = {}

        # Letter → first-matching-row map for the alphabet jump.
        self._letter_to_row: Dict[str, int] = {}

        self.setObjectName("libraryGrid")
        self.setStyleSheet("""
            QWidget#libraryGrid,
            QWidget#libraryGrid QWidget,
            QWidget#libraryGrid QListView {
                background: transparent;
                border: none;
            }
        """)

        outer = QVBoxLayout(self)
        # Terminal look: rows run up into the block's line, top as at the bottom.
        outer.setContentsMargins(0, 0 if look.terminal() else SPACE_LG, 0, 0)
        outer.setSpacing(0)

        # Model + delegates + view.
        self._model = _LibraryItemsModel(self)
        # Year line stays off for the main Albums browse — keeps
        # the grid quieter; artist-page still passes show_year=True
        # on its own _TileDelegate instance so the year is visible
        # there where it adds context.
        self._tile_delegate = _TileDelegate(
            kind,
            self,
            show_year=False,
        )
        self._row_delegate = _RowDelegate(kind, self)
        self._view = _LibraryListView(
            self._tile_delegate,
            self._row_delegate,
            self,
        )
        self._view.setModel(self._model)
        # Outer padding so the first row of tiles doesn't crowd the
        # window chrome and the last row doesn't slam into the bottom
        # bar. Matches the old grid's SPACE_XL horizontal padding.
        self._view.setViewportMargins(SPACE_XL, 0, SPACE_XL, SPACE_XL)
        install_autofade_scrollbars(self._view)
        # Focus proxy so Tab cycling into the content-section anchor
        # (the LibraryGrid itself) lands on the inner QListView —
        # which is where arrow nav + Enter + the focus ring live.
        self.setFocusProxy(self._view)

        # Restore the persisted view mode now that the view exists.
        if self._view_mode == "list":
            self._view.set_mode("list")

        # Signal forwarding from the view to host-level signals.
        self._view.play_requested.connect(self.play_requested.emit)
        self._view.browse_requested.connect(self.browse_requested.emit)
        self._view.artist_browse_requested.connect(self.artist_browse_requested.emit)
        self._view.year_browse_requested.connect(self.year_browse_requested.emit)

        # Body row: view + alphabet index sit side-by-side. Wrapped
        # in a QStackedWidget so the empty-state view can take over
        # the same slot when the load resolves to zero items.
        body_widget = QWidget()
        body_widget.setStyleSheet("background: transparent;")
        body = QHBoxLayout(body_widget)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self._view, 1)
        self._alphabet = _AlphabetIndex()
        self._alphabet.jump_requested.connect(self._on_alphabet_jump)
        if self._alphabet._quiet:
            # Phone: floats over the view's right margin (see set_side_rail).
            self._alphabet.setParent(body_widget)
            self._body_widget = body_widget
            body_widget.installEventFilter(self)
            self._tile_delegate._fine_steps = True
            sb = self._view.verticalScrollBar()

            def _feed_rail(*_):
                self._alphabet.set_scroll(
                    sb.value(), sb.minimum(), sb.maximum(), sb.pageStep()
                )

            sb.valueChanged.connect(_feed_rail)
            sb.rangeChanged.connect(_feed_rail)
            self._alphabet.visibility_changed.connect(
                lambda shown: (
                    self._view.set_side_rail(self._alphabet.width() if shown else 0),
                    self._place_floating_rail(),
                )
            )
        else:
            body.addWidget(self._alphabet)

        # Empty-state surface — shown whenever the model is empty
        # AFTER an initial load has completed. Copy is refreshed per
        # scope in _show_empty_state so genre/year filters get a
        # specific "no albums in this genre" headline instead of the
        # generic "library is empty" one.
        self._empty_state = EmptyState(
            glyph="♪",
            headline=self._empty_default_headline(),
            sub="",
            action_label=self.tr("Refresh"),
            parent=self,
        )
        self._empty_state.action_clicked.connect(
            self._on_empty_state_refresh,
        )
        self._initial_load_complete = False
        # Marks the grid dirty when offline mode flips while we're not
        # the currently-visible kind. ``showEvent`` consumes the flag
        # on next navigation so we refresh exactly once at view time.
        self._refresh_after_offline_toggle: bool = False

        self._content_stack = QStackedWidget(self)
        self._content_stack.setStyleSheet("background: transparent;")
        self._content_stack.addWidget(body_widget)
        self._content_stack.addWidget(self._empty_state)
        # Page 2: spinner while a cold fetch (no disk cache — e.g. the
        # first sign-in) is in flight, so a slow server doesn't read as a
        # failed login. Items or the empty state replace it on landing.
        from jellytoast.busy_spinner import LoadingState

        self._loading_state = LoadingState(self._loading_caption(), self)
        self._content_stack.addWidget(self._loading_state)
        outer.addWidget(self._content_stack, 1)

        # "Loading more…" footer surfaces while a paginated next-page
        # fetch is in flight. Centered + caption-tier so it reads as
        # status info, not a tile. Hidden by default.
        self._loading_more_label = QLabel(self.tr("Loading more…"), self)
        self._loading_more_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._loading_more_label.setStyleSheet(self._loading_more_qss())
        self._loading_more_label.setVisible(False)
        outer.addWidget(self._loading_more_label)

        # Background prefetch trickle — fills covers outside the
        # viewport once the visible-cover pass is done.
        self._prefetch_timer = QTimer(self)
        self._prefetch_timer.setInterval(30)
        self._prefetch_timer.timeout.connect(self._prefetch_tick)

        # Single coalesced scroll handler. Trailing-edge debounce at
        # 16ms (~60Hz) so a kinetic scroll's 60-120Hz valueChanged
        # firehose doesn't fan out into three per-pixel handlers
        # (alphabet highlight, pagination, visible-cover load).
        self._scroll_coalesce = QTimer(self)
        self._scroll_coalesce.setSingleShot(True)
        self._scroll_coalesce.setInterval(16)
        self._scroll_coalesce.timeout.connect(self._on_scroll_coalesced)
        self._view.verticalScrollBar().valueChanged.connect(self._on_scroll_raw)

        # First viewport resize kicks an initial cover load — the
        # viewport's height is 0 until first show, and without this
        # the initial batch lands to an empty visible range.
        self._view.viewport().installEventFilter(self)

        # Async result handlers — items land on the GUI thread.
        self._items_loaded.connect(self._on_items_loaded)
        self._refresh_loaded.connect(self._on_refresh_loaded)

        # Live-accent: delegates re-read TEXT on every paint, so a
        # theme change just needs to invalidate the viewport.
        from jellytoast.player_state import PlayerBus

        PlayerBus.get().theme_changed.connect(self._view.viewport().update)
        # The A-Z rail + the "Loading more…" footer bake their ink into QSS
        # (not delegate-painted), so they need an explicit re-stamp on a
        # dark↔light switch or they keep the old palette's contrast.
        PlayerBus.get().theme_changed.connect(self._alphabet._reapply_theme)
        PlayerBus.get().theme_changed.connect(self._reapply_chrome_theme)
        # Cross-DPR refresh — clear cover cache and rerun visible load.
        PlayerBus.get().dpr_changed.connect(self._on_dpr_changed)
        # Back in front → re-check the visible covers. Paint is what keeps
        # on-screen covers resident in the LRU, and an app sitting behind
        # another (a phone task switch, a launch in the background) paints
        # nothing, so the prefetcher can evict exactly the tiles on screen;
        # nothing else re-arms them until a scroll. Idempotent — resident
        # rows are skipped.
        app = QApplication.instance()
        if app is not None:
            app.applicationStateChanged.connect(self._on_app_state_changed)
        # Re-render when offline mode flips — the grid swaps between
        # server-backed and downloads-only sources. QueuedConnection so
        # the heavy refetch lands on the next event-loop tick instead
        # of stalling the GUI thread inside the bus emit chain.
        PlayerBus.get().offline_mode_changed.connect(
            self._on_offline_mode_changed,
            Qt.ConnectionType.QueuedConnection,
        )
        # Settings → "Refresh album art" → drop the per-row loaded set
        # so visible tiles re-issue their fetches against the (now
        # cleared) caches and pick up server-side art changes.
        PlayerBus.get().image_cache_cleared.connect(
            self._on_image_cache_cleared,
        )
        # A playlist was created / added to (#238): the Playlists grid's
        # cached counts + covers are stale — refetch like the Refresh button.
        if self.kind == "playlist":
            PlayerBus.get().playlists_changed.connect(self._on_playlists_changed)

    # ── Backwards-compatible accessors ────────────────────────────────

    @property
    def _tiles(self) -> List[Dict]:
        """jellytoast/app.py reads this to gate re-loads on emptiness.
        Old implementation exposed a list of tile widgets; the new
        one returns the model's item dicts. Same shape (a list,
        truthy when loaded) — call sites only check truthiness."""
        return self._model.items()

    # ── Scroll plumbing ───────────────────────────────────────────────

    def _place_floating_rail(self) -> None:
        body = getattr(self, "_body_widget", None)
        if body is None:
            return
        w = self._alphabet.width()
        self._alphabet.setGeometry(body.width() - w, 0, w, body.height())
        self._alphabet.raise_()

    def eventFilter(self, obj, event):
        if obj is getattr(self, "_body_widget", None) and event.type() == QEvent.Type.Resize:
            self._place_floating_rail()
        if obj is self._view.viewport():
            if event.type() == QEvent.Type.Resize:
                if not self._scroll_coalesce.isActive():
                    self._scroll_coalesce.start()
        return super().eventFilter(obj, event)

    def _on_scroll_raw(self, *_):
        if not self._scroll_coalesce.isActive():
            self._scroll_coalesce.start()

    def _on_scroll_coalesced(self):
        bar = self._view.verticalScrollBar()
        self._update_alphabet_highlight()
        self._maybe_load_more(bar.value())
        self._load_visible_covers()
        # Re-anchor the bounded prefetch to the new viewport so it prewarms
        # the window around where the user now is (an A-Z rail jump can land
        # far from where prefetch left off) and restart it if it had stopped
        # at a previous window's ceiling. The tick skips already-loaded rows.
        if self._model.rowCount() > 0:
            first, _ = self._visible_row_range()
            self._prefetch_idx = max(0, first)
            if not self._prefetch_timer.isActive():
                self._prefetch_timer.start()

    def _on_app_state_changed(self, state):
        if state == Qt.ApplicationState.ApplicationActive and self._model.rowCount() > 0:
            QTimer.singleShot(0, self._load_visible_covers)

    def _on_dpr_changed(self):
        if self._model.rowCount() == 0:
            return
        self._model.clear_covers()
        self._covers_loaded.clear()
        self._cover_retries.clear()
        self._cover_retry_wall.clear()
        self._cover_failed.clear()
        self._prefetch_idx = 0
        self._load_visible_covers()
        if not self._prefetch_timer.isActive():
            self._prefetch_timer.start()

    def _on_image_cache_cleared(self):
        # Mirror the DPR-change reset: drop our per-row "already
        # loaded" tracking + the model's cached pixmaps, then re-issue
        # the visible-window fetches against the now-cleared caches.
        if self._model.rowCount() == 0:
            return
        self._model.clear_covers()
        self._covers_loaded.clear()
        self._cover_retries.clear()
        self._cover_retry_wall.clear()
        self._cover_failed.clear()
        self._prefetch_idx = 0
        self._load_visible_covers()
        if not self._prefetch_timer.isActive():
            self._prefetch_timer.start()

    def focus_first_item(self):
        """Drop keyboard focus on the inner view's first visible
        tile and engage keyboard mode. Called by the app-level
        Down filter when the user presses Down with focus on
        chrome (Home button, etc.) — keyboard parity with the
        suggestions surface's same-named method."""
        if self._view is None or self._model.rowCount() == 0:
            return
        seed = self._view.indexAt(self._view.viewport().rect().topLeft())
        if not seed.isValid():
            seed = self._model.index(0, 0)
        self._view._keyboard_mode = True
        self._view.setCurrentIndex(seed)
        self._view.setFocus(Qt.FocusReason.OtherFocusReason)
        self._view.viewport().update()

    def _rearm_failed_covers(self):
        """Re-arm covers deferred during an offline window (see
        ``_on_err``). Mirrors the ``_on_dpr_changed`` /
        ``_on_image_cache_cleared`` reset, but only for the rows that
        were stranded: drop them back to eligible, clear their retry
        tally, and re-issue the visible-window fetches; the idle prefetch
        fills the rest."""
        if not self._cover_failed:
            return
        for r in self._cover_failed:
            self._covers_loaded.discard(r)
            self._cover_retries.pop(r, None)
            self._cover_retry_wall.pop(r, None)
        self._cover_failed.clear()
        if self._model.rowCount() == 0:
            return
        self._prefetch_idx = 0
        self._load_visible_covers()
        if not self._prefetch_timer.isActive():
            self._prefetch_timer.start()

    def showEvent(self, event):
        """Drain the deferred offline-mode refresh on first navigation
        back to a hidden grid. The inner ``_LibraryListView`` has its
        own showEvent for layout work; this one runs on the outer
        widget where the dirty flag lives."""
        super().showEvent(event)
        if self._refresh_after_offline_toggle:
            self._refresh_after_offline_toggle = False
            self.load_items(self._parent_id, self._genre_id, self._year)
        # Re-arm the visible-cover pass on every show. Idempotent (rows
        # with resident pixmaps are skipped) and load-bearing after a
        # clear-while-hidden: a DevicePixelRatioChange delivered while
        # the window sat in the tray drops every decoded cover, the
        # hidden reload can't see any rows, and without this the grid
        # showed placeholders until a resize/scroll happened to fire
        # the coalesced pass. singleShot(0): let the view finish laying
        # out this show first so the visible range is real.
        if self._model.rowCount() > 0:
            QTimer.singleShot(0, self._load_visible_covers)

    def set_view_mode(self, mode: str):
        """Switch between "grid" (multi-column tile grid) and "list"
        (single-column row stack). Persists the choice and rerenders
        the currently-loaded items in the new mode without re-fetching
        from the server. No-op when the mode is unchanged."""
        if mode not in ("grid", "list") or mode == self._view_mode:
            return
        self._view_mode = mode
        from jellytoast.settings import get_settings as _gs

        _gs().library_view_mode = mode
        self._view.set_mode(mode)
        # Visible-row count changes with the new cell height — recompute
        # the cover-load window.
        if self._model.rowCount() > 0:
            QTimer.singleShot(0, self._load_visible_covers)

    # ── Empty-state surface ───────────────────────────────────────────

    def _empty_default_headline(self) -> str:
        if self.kind == "playlist":
            return self.tr("No playlists yet")
        if self.kind == "artist":
            return self.tr("No artists yet")
        return self.tr("No albums yet")

    def _empty_copy_for_scope(self) -> "tuple[str, str]":
        """Headline + sub-line tuned to the current filter scope. A
        genre/year browse with no matches needs a different framing
        ('try another genre') than the root browse ('library is
        empty')."""
        kind = self.kind
        if self._genre_id:
            return (
                self.tr("No {0}s in this genre").format(kind),
                self.tr("Try a different genre or refresh the library."),
            )
        if self._year:
            return (
                self.tr("No {0}s from {1}").format(kind, self._year),
                self.tr("Try a different year or refresh the library."),
            )
        return (
            self._empty_default_headline(),
            self.tr(
                "Your library may still be loading, or it's empty. Refresh to retry."
            ),
        )

    def _loading_caption(self) -> str:
        if self.kind == "artist":
            return self.tr("Loading artists…")
        if self.kind == "playlist":
            return self.tr("Loading playlists…")
        return self.tr("Loading albums…")

    def _show_loading_state(self):
        self._loading_state.set_text(self._loading_caption())
        self._content_stack.setCurrentIndex(2)
        self._alphabet.setVisible(False)
        self._loading_more_label.setVisible(False)

    def _show_empty_state(self):
        headline, sub = self._empty_copy_for_scope()
        self._empty_state.set_state(headline=headline, sub=sub)
        self._content_stack.setCurrentIndex(1)
        self._alphabet.setVisible(False)
        self._loading_more_label.setVisible(False)

    def _on_playlists_changed(self):
        try:
            disk_cache.clear(self._cache_name)
        except Exception:
            pass
        if self._initial_load_complete:  # never loaded → the next show loads
            self._on_empty_state_refresh()

    def _on_empty_state_refresh(self):
        """User clicked Refresh on the empty-state — drop the disk
        cache for this kind and re-trigger the load with the current
        scope. Clearing the cache means a legitimately-empty cached
        result can't lock us out of a retry."""
        try:
            disk_cache.clear(self._cache_name)
        except Exception:
            pass
        self._initial_load_complete = False
        self._content_stack.setCurrentIndex(0)
        self.load_items(self._parent_id, self._genre_id, self._year)

    # ── Cover loading ─────────────────────────────────────────────────

    def _cell_metrics(self) -> "tuple[int, int]":
        """``(cell_h, cols)`` for the active view mode — the geometry
        both the cover-window math and the alphabet-rail highlight run
        on, shared so the two can never drift out of lockstep. Returns
        ``(0, 1)`` when the cell height isn't known yet (before first
        layout), which callers treat as "geometry not ready"."""
        cols = max(1, getattr(self._view, "_last_cols", 1) or 1)
        if self._view_mode == "list":
            # List mode is a fixed-height single-column row delegate;
            # _last_grid_size is empty here, so read the row delegate.
            cols = 1
            rd = getattr(self._view, "_row_delegate", None)
            cell_h = rd.ROW_HEIGHT if rd is not None else 0
        else:
            td = getattr(self._view, "_tile_delegate", None)
            cell_h = td.CELL_H if td is not None else 0
        return int(cell_h or 0), cols

    def _visible_row_range(self) -> "tuple[int, int]":
        """Inclusive-exclusive [first, last) row indices currently in
        (or near) the viewport. A small over-fetch buffer means a
        moderate kinetic-scroll fling stays ahead of the loader.

        Computed from CELL MATH (scroll offset ÷ cell height × cols),
        NOT ``QListView.indexAt()`` — the same reason
        ``_update_alphabet_highlight`` does it this way: indexAt() in
        IconMode + Wrapping + UniformItemSizes is unreliable on Wayland
        Qt 6, because it hit-tests the view's internal layout index
        (which goes stale after batched appends) while ``visualRect``
        and painting stay correct arithmetic.

        That unreliability WAS the 2026-07 "album art stops loading at
        the same album every time" field report: scrolled deep into the
        library BOTH corner probes returned invalid, so this returned
        the empty range, so every cover trigger downstream went dead.
        The only art that ever loaded was whatever the prefetch ceiling
        (``_INITIAL_PRELOAD_ROWS + _PREFETCH_AHEAD``) happened to reach
        — a fixed row count, hence the identical stall point each run.

        Still returns ``(0, 0)`` when the geometry genuinely isn't known
        yet (zero-size viewport, or cell height unavailable before the
        first layout); callers treat that as "retry later". It must
        never fall back to ``(0, rc)`` — treating unknown as "all rows"
        fired a cover load for every item in the library (~6 s of
        GUI-thread blocking on an offline-mode toggle)."""
        rc = self._model.rowCount()
        if rc == 0:
            return 0, 0
        vp = self._view.viewport()
        h = vp.height()
        w = vp.width()
        if h <= 0 or w <= 0:
            return 0, 0
        cell_h, cols = self._cell_metrics()
        if cell_h <= 0:
            return 0, 0
        # Scroll offset is in pixels (ScrollPerPixel — set on the view);
        # item 0's top sits at content y=0, so line = offset // cell_h.
        y = max(0, self._view.verticalScrollBar().value())
        first = (y // cell_h) * cols
        last = min(rc - 1, ((y + h - 1) // cell_h) * cols + cols - 1)
        if first >= rc:
            # Scrolled past the last row (over-scroll / stale range):
            # clamp to the tail so the final screenful still loads.
            first = max(0, rc - cols)
            last = rc - 1
        # Buffer rows on each side so off-screen tiles warm just
        # before they reach the viewport.
        buf = 6 if self._view_mode == "list" else 12
        first = max(0, first - buf)
        last = min(rc - 1, last + buf)
        if first > last:
            return 0, 0
        return first, last + 1

    @Slot()
    def _load_visible_covers(self):
        rc = self._model.rowCount()
        if rc == 0:
            return
        if not self.isVisible():
            # Hidden (tray, minimized): the visible range is empty, so
            # retrying here just burns the retry budget. Mark the pass
            # dirty and let showEvent re-run it — this is the restore-
            # from-tray blank-art bug: a DPR change while hidden cleared
            # every cover, the reload found no visible rows, and nothing
            # re-armed on show (only a resize/scroll did).
            self._covers_dirty_while_hidden = True
            return
        first, last = self._visible_row_range()
        if first >= last:
            # Layout not ready (just after a model reset) — retry at
            # a slightly larger delay so QListView has time to compute
            # cell positions. Bounded so we don't loop forever if the
            # view stays empty for some reason; the prefetch timer is
            # the safety net once we give up.
            tries = getattr(self, "_visible_retry_tries", 0)
            if tries < 4:
                self._visible_retry_tries = tries + 1
                QTimer.singleShot(50, self._load_visible_covers)
            return
        self._visible_retry_tries = 0
        self._covers_dirty_while_hidden = False
        for row in range(first, last):
            # Skip a row only if it's loaded AND its pixmap is still resident.
            # A row marked loaded whose cover the model LRU later EVICTED (or
            # that was abandoned after online retries) would otherwise sit as a
            # permanent placeholder; re-arm it here so a visible tile always
            # reloads (from the disk cache, usually). Art-less / retry-exhausted
            # rows carry _cover_retries >= cap and are left alone; offline-
            # deferred rows (_cover_failed) wait for the reconnect re-arm.
            if row in self._covers_loaded and self._model.has_cover(row):
                continue
            if row in self._cover_failed:
                continue
            if self._cover_retries.get(row, 0) >= self.COVER_RETRY_LIMIT:
                # Benched — but forgive a capped row whose last failure is
                # old: the server may have recovered (mid-scan 500s, a
                # restart), and a visible tile deserves the fresh chance.
                # Rows with NO art at all re-bench immediately (their
                # _fire_cover_load short-circuits without a fetch).
                import time as _time

                wall = self._cover_retry_wall.get(row)
                if wall is None or (_time.monotonic() - wall) < self.COVER_RETRY_FORGIVE_SEC:
                    continue
                self._cover_retries.pop(row, None)
                self._cover_retry_wall.pop(row, None)
            self._covers_loaded.discard(row)
            self._fire_cover_load(row)

    def _fire_cover_load(self, row: int, priority: str = "normal"):
        items = self._model.items()
        if not (0 <= row < len(items)):
            return
        item = items[row]
        cover_id = item.get("Id", "")
        tags = item.get("ImageTags")
        if isinstance(tags, dict) and not tags.get("Primary"):
            # The server says this item has no image (Jellyfin's ImageTags,
            # Subsonic's missing coverArt): show the placeholder, don't ask —
            # a request would 404 (and burn the retry budget) or fetch the
            # server's own generic stand-in.
            cover_id = ""
        if not cover_id:
            # No art id at all — mark exhausted so the visible re-arm pass
            # (which retries rows missing a cover) doesn't spin on it.
            self._covers_loaded.add(row)
            self._cover_retries[row] = self.COVER_RETRY_LIMIT
            return
        dpr = screen_dpr(self)
        target = max(
            _TileDelegate.COVER_SIZE,
            int(round(_TileDelegate.COVER_SIZE * dpr)),
        )
        radius_phys = int(round(_TileDelegate.COVER_RADIUS * dpr))
        # Fetch at the fixed DPR-independent source size — see
        # _COVER_SOURCE_PX. load_image_async still renders the
        # pixmap at the DPR-correct `target`, but the raw source it
        # caches (keyed by album id, DPR-independent) is now big
        # enough to derive any DPR's variant locally, so a DPR
        # change never re-hits the network.
        cover_url = self.api.get_image_url(
            cover_id,
            "Primary",
            self._COVER_SOURCE_PX,
        )
        if not cover_url:
            self._covers_loaded.add(row)
            self._cover_retries[row] = self.COVER_RETRY_LIMIT
            return
        self._covers_loaded.add(row)

        art_key = (
            f"{art_stem(cover_id, (item.get('ImageTags') or {}).get('Primary', ''))}"
            f"|{self.kind}tile"
        )

        def _still_at_row(r: int) -> bool:
            # A reload (login, scope change, refresh) can replace the items
            # while this fetch is in flight; landing it by row alone painted
            # the old album's art onto whatever album now sits there.
            rows = self._model.items()
            return 0 <= r < len(rows) and rows[r].get("Id", "") == cover_id

        def _on_pix(pix, r=row):
            if not _still_at_row(r):
                return
            self._model.set_cover(r, pix)
            # Loaded cleanly — clear any retry tally so that if this cover
            # is later EVICTED from the model LRU and re-armed on scroll-back,
            # it gets a fresh retry budget instead of inheriting old failures.
            self._cover_retries.pop(r, None)
            self._cover_retry_wall.pop(r, None)

        def _on_err(r=row):
            # A cover load failed. Distinguish two cases:
            #   • We're (auto-)offline → the image gate short-circuited
            #     synchronously without hitting the network. This isn't a
            #     real failure, just a deferral, so DON'T spend the retry
            #     budget (a single connectivity flap fires this gate for
            #     every uncached cover and would otherwise burn all the
            #     retries in one tick). Remember it for re-fetch when we
            #     come back online; leave it marked loaded for now so the
            #     normal passes don't spin on it.
            #   • We're online → a genuine fetch failure. Up to
            #     COVER_RETRY_LIMIT times, drop the index from the loaded
            #     set and nudge the idle prefetch pass to revisit it — so
            #     a grid sitting open with blank covers (cold server right
            #     after login) keeps filling in without the user having to
            #     scroll. Past the cap we leave it marked loaded and stop.
            from jellytoast import offline as _offline

            if not _still_at_row(r):
                return  # stale: the row holds a different item now
            if _offline.is_offline_mode():
                self._cover_failed.add(r)
                return
            from jellytoast.ui_helpers import image_known_missing

            if image_known_missing(art_key):
                # The server has no art for it — final, not worth a retry.
                self._cover_retries[r] = self.COVER_RETRY_LIMIT
                return
            tries = self._cover_retries.get(r, 0) + 1
            self._cover_retries[r] = tries
            if tries >= self.COVER_RETRY_LIMIT:
                # Bench with a timestamp — the visible pass forgives the
                # row after COVER_RETRY_FORGIVE_SEC (server recovery).
                import time as _time

                self._cover_retry_wall[r] = _time.monotonic()
                return
            self._covers_loaded.discard(r)
            self._prefetch_idx = min(self._prefetch_idx, r)
            if not self._prefetch_timer.isActive():
                self._prefetch_timer.start()

        load_image_async(
            # Versioned stem: new art on the server lands on a fresh cache
            # slot instead of showing the old cover forever.
            art_key,
            cover_url,
            target,
            target,
            _on_pix,
            rounded_radius=radius_phys,
            on_error=_on_err,
            priority=priority,
        )

    @Slot()
    def _prefetch_tick(self):
        rc = self._model.rowCount()
        if rc == 0:
            self._prefetch_timer.stop()
            return
        # Only prewarm a bounded window ahead of the viewport — see
        # _PREFETCH_AHEAD. On a small library the ceiling is the whole list
        # so it fully prewarms; on a huge one it stops at the window edge and
        # _on_scroll_coalesced re-anchors + restarts it as the user moves.
        _, vis_last = self._visible_row_range()
        ceiling = min(rc, max(vis_last, self._INITIAL_PRELOAD_ROWS) + self._PREFETCH_AHEAD)
        while self._prefetch_idx < ceiling and self._prefetch_idx in self._covers_loaded:
            self._prefetch_idx += 1
        if self._prefetch_idx >= ceiling:
            self._prefetch_timer.stop()
            return
        i = self._prefetch_idx
        self._prefetch_idx += 1
        self._fire_cover_load(i, priority="low")

    # ── Alphabet jump + scroll-driven highlight ───────────────────────

    def _resort_items_by_article(self, items: "List[Dict]") -> "List[Dict]":
        first_key = (self._effective_sort() or "").split(",", 1)[0]
        descending = self._sort_order == "Descending"
        if first_key == "AlbumArtist":

            def key(it: dict) -> str:
                v = it.get("AlbumArtist", "") or ""
                if isinstance(v, list):
                    v = v[0] if v else ""
                return article_stripped_key(v)

            return sorted(items, key=key, reverse=descending)
        if first_key == "SortName":

            def key2(it: dict) -> str:
                v = it.get("SortName") or it.get("Name") or ""
                return article_stripped_key(v)

            return sorted(items, key=key2, reverse=descending)
        return items

    @staticmethod
    def _loading_more_qss() -> str:
        # Read TEXT_FAINT live so a dark↔light switch re-stamps correctly.
        return f"color: {_u.TEXT_FAINT}; {type_qss(TYPE_CAPTION)} padding: {SPACE_SM}px 0;"

    def _reapply_chrome_theme(self):
        """Re-stamp the QSS-baked chrome (the 'Loading more…' footer) that
        the delegate-repaint theme path doesn't reach."""
        self._loading_more_label.setStyleSheet(self._loading_more_qss())

    @staticmethod
    def _alphabet_field_for_sort(sort_by: str):
        first_key = (sort_by or "").split(",", 1)[0]
        if first_key == "SortName":
            return ""
        if first_key == "AlbumArtist":
            return "AlbumArtist"
        return None

    def _index_letter_for(self, item: dict) -> str:
        return self._index_letter_for_field(
            item, self._alphabet_field_for_sort(self._effective_sort())
        )

    @staticmethod
    def _index_letter_for_field(item: dict, field) -> str:
        """Hot-loop variant: the caller passes the precomputed alphabet
        ``field`` (constant across a whole load) so per-item callers don't
        re-run ``_effective_sort`` + two ``str.split`` for every row. ``field``
        is the result of ``_alphabet_field_for_sort`` — ``None`` (no alphabet),
        ``""`` (sort by SortName/Name), or a field name like ``AlbumArtist``."""
        if field is None:
            return ""
        if field:
            val = item.get(field, "") or ""
            if isinstance(val, list):
                val = val[0] if val else ""
        else:
            val = item.get("SortName") or item.get("Name") or ""
        return first_letter(val)

    @Slot(str)
    def _on_alphabet_jump(self, letter: str):
        alphabet = _AlphabetIndex.LETTERS
        target = (letter or "").upper()
        if target not in alphabet:
            return
        row = None
        for i in range(alphabet.index(target), -1, -1):
            cand = self._letter_to_row.get(alphabet[i])
            if cand is not None and 0 <= cand < self._model.rowCount():
                row = cand
                break
        if row is None:
            return
        idx = self._model.index(row, 0)
        # A flick still gliding would carry the view straight past the jump
        # (it keeps writing the scroll bar); stop it first.
        from PySide6.QtWidgets import QScroller

        if QScroller.hasScroller(self._view.viewport()):
            QScroller.scroller(self._view.viewport()).stop()
        # Set the scrollbar value directly via cell-math rather than
        # going through scrollTo(). In IconMode + Wayland, scrollTo can
        # leave the scrollbar value lagging the visual position, and the
        # app-level `SmoothScrollFilter` reads `bar.value()` as its
        # source of truth — direct setValue keeps them in lockstep.
        # Also invalidate any in-flight wheel animation: the filter
        # caches its current animation target per-bar and computes new
        # wheel targets relative to it, so a stale target would animate
        # the view straight back to the pre-click position on the next
        # wheel notch.
        sb = self._view.verticalScrollBar()
        cols = max(1, getattr(self._view, "_last_cols", 1) or 1)
        if self._view_mode == "list":
            # List mode is a fixed-height, single-column row delegate;
            # _last_grid_size is empty here (cell_h would be 0), so derive it
            # from the row delegate's ROW_HEIGHT with cols=1 — otherwise the
            # highlight stops tracking + the jump falls back to flaky scrollTo.
            cols = 1
            rd = getattr(self._view, "_row_delegate", None)
            cell_h = rd.ROW_HEIGHT if rd is not None else 0
        else:
            cell_h = self._view._tile_delegate.CELL_H
        if cell_h > 0:
            target_y = min((row // cols) * cell_h, sb.maximum())
            sb.setValue(target_y)
        else:
            self._view.scrollTo(idx, QAbstractItemView.ScrollHint.PositionAtTop)
        # Clear any cached wheel-animation target on this bar so the
        # next wheel notch computes its delta from the new bar value.
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        sf = getattr(app, "_smooth_scroll", None)
        if sf is not None:
            sf.invalidate(sb)

    def _update_alphabet_highlight(self):
        """Highlight the rail letter for the top-visible item.

        We compute the top row from cell-math (scrollbar.value() //
        cell_h × cols), NOT from QListView.indexAt(). Reason:
        indexAt() in IconMode + Wrapping + UniformItemSizes is
        unreliable on Wayland Qt 6 — it can return invalid for points
        that visually fall inside a tile, especially in the centre
        column. Cell-math is also the inverse of what
        `_on_alphabet_jump` uses to convert (row, cols, cell_h) → y,
        so the two stay in lockstep by construction."""
        if not self._alphabet.isVisible():
            return
        if self._model.rowCount() == 0:
            return
        sb = self._view.verticalScrollBar()
        y = sb.value()
        # Shared with _visible_row_range so the rail highlight and the
        # cover window can't drift apart (list mode reads the row
        # delegate's ROW_HEIGHT with cols=1; grid reads the tile cell).
        cell_h, cols = self._cell_metrics()
        if cell_h <= 0:
            return
        top_row_idx = (y // cell_h) * cols
        if top_row_idx >= self._model.rowCount():
            return
        item = self._model._items[top_row_idx] if top_row_idx < len(self._model._items) else None
        if not item:
            return
        letter = self._index_letter_for(item)
        if letter:
            self._alphabet.set_current_letter(letter)



# ── Shared tile menu (grid, horizontal rails, artist page) ──────────────


def toggle_tile_favorite(item: Dict, item_id: str) -> None:
    """Optimistically flip a tile item's favorite and dispatch it. Central
    dispatch WITH rollback (#234 finding 8): on a failed server write the
    helper restores this item dict via the closure, re-broadcasts the old
    state, and toasts."""
    from jellytoast.player_state import PlayerBus
    from jellytoast.ui_helpers import toggle_favorite_async

    ud = item.get("UserData")
    if not isinstance(ud, dict):
        ud = {}
        item["UserData"] = ud
    new_state = not bool(ud.get("IsFavorite", False))
    ud["IsFavorite"] = new_state
    toggle_favorite_async(
        item_id,
        new_state,
        on_rollback=lambda: ud.__setitem__("IsFavorite", not new_state),
    )
    PlayerBus.get().favorite_toggled.emit(item_id, new_state)


def show_tile_context_menu(parent, item: Dict, kind: str, global_pos, on_play=None) -> None:
    """The album / playlist / artist tile menu: play / favorite / radio /
    smart playlist / download. Shared by every surface that shows tiles
    (library grid, horizontal rails, artist page), so right-click and
    touch long-press offer the same actions everywhere. Play and favorite
    repeat the hover-revealed tile buttons a finger can't reach.
    ``on_play(item_id)`` is omitted where "play" has no meaning (artists).
    The only entry point for cascade downloads of albums / playlists /
    artists; removal of a parent is confirmed first — it cascades (design
    doc §5.7)."""
    from PySide6.QtCore import QCoreApplication

    from jellytoast import offline
    from jellytoast.ui_helpers import (
        opaque_menu,
        open_create_smart_playlist,
        start_seed_radio,
    )

    # The _LibraryListView context these strings always had, so existing
    # translations still match. Spelled out per call: lupdate takes the
    # context only from a literal translate("ctx", "text").
    _q = QCoreApplication

    item_id = item.get("Id", "")
    if not item_id:
        return
    downloaded = offline.is_downloaded(item_id)
    item_name = item.get("Name") or ""

    menu = opaque_menu(parent)
    play_act = None
    if on_play is not None:
        play_act = menu.addAction(_q.translate("_LibraryListView", "Play"))
    fav_on = bool((item.get("UserData") or {}).get("IsFavorite"))
    fav_act = menu.addAction(
        _q.translate("_LibraryListView", "Remove from favorites")
        if fav_on
        else _q.translate("_LibraryListView", "Favorite")
    )
    if kind in ("album", "playlist"):
        from jellytoast import playlist_actions

        playlist_actions.add_playlist_submenu(
            menu,
            playlist_actions.album_track_ids(item_id)
            if kind == "album"
            else playlist_actions.playlist_track_ids(item_id),
            host=parent,
        )
    if kind == "album":
        from jellytoast.greylist_menu import add_grey_list_action

        add_grey_list_action(menu, "album", item_id, item_name, host=parent)
    menu.addSeparator()
    # Album / artist tiles seed an INSTANT_MIX radio queue; the RadioFeeder
    # auto-extends from the stamped seed_kind. Playlist tiles have no radio
    # entry point (a playlist is already a curated set).
    radio_act = None
    if kind == "album":
        radio_act = menu.addAction(_q.translate("_LibraryListView", "Start album radio"))
    elif kind == "artist":
        radio_act = menu.addAction(_q.translate("_LibraryListView", "Start artist radio"))
    # Create smart playlist from this album / artist — pre-fills the editor
    # with a from_album / from_artist recipe ("More like X" / "Deep Cuts: X").
    sp_act = None
    if item_name and kind in ("album", "artist"):
        sp_act = menu.addAction(
            (
                _q.translate("_LibraryListView", "Create smart playlist: More like {0}")
                if kind == "album"
                else _q.translate("_LibraryListView", "Create smart playlist: Deep Cuts: {0}")
            ).format(item_name)
        )
    if radio_act is not None or sp_act is not None:
        menu.addSeparator()
    act = menu.addAction(
        _q.translate("_LibraryListView", "Remove download")
        if downloaded
        else _q.translate("_LibraryListView", "Download")
    )
    delete_act = None
    if kind == "playlist":
        from jellytoast import playlist_actions

        if playlist_actions.can_delete(item):
            menu.addSeparator()
            delete_act = menu.addAction(_q.translate("_LibraryListView", "Delete playlist…"))
    chosen = menu.exec(global_pos)
    if delete_act is not None and chosen is delete_act:
        from jellytoast import playlist_actions

        playlist_actions.confirm_delete(parent, item)
        return
    if play_act is not None and chosen is play_act:
        on_play(item_id)
        return
    if chosen is fav_act:
        toggle_tile_favorite(item, item_id)
        return
    if radio_act is not None and chosen is radio_act:
        start_seed_radio("album" if kind == "album" else "artist", item_id, item_name)
        return
    if sp_act is not None and chosen is sp_act:
        # The full item dict lets from_album read Genres + ProductionYear for
        # the era-vibe recipe (falls back to name-only without them).
        open_create_smart_playlist(parent, kind, item_name, item=item)
        return
    if chosen is not act:
        return
    if not downloaded:
        offline.download(item)
        return
    # Removing a parent cascades to its tracks — confirm first.
    from jellytoast.frosted_dialog import frosted_confirm

    name = item.get("Name") or _q.translate("_LibraryListView", "this {0}").format(kind)
    if frosted_confirm(
        parent,
        _q.translate("_LibraryListView", "Remove download"),
        _q.translate("_LibraryListView", "Remove the downloaded files for “{0}”?").format(name),
        confirm_text=_q.translate("_LibraryListView", "Remove"),
        destructive=True,
    ):
        offline.remove(item_id)
