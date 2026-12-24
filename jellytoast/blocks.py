"""Blocks you can dock, hide or float (docs/redesign/PLAN.md phase 3).

Every block the terminal chrome builds is a ``kit.TitledPanel`` in a layout
slot. ``BlockHost`` remembers each block's slot and lets it leave: *float*
lifts the block into its own frameless window (a ``FloatingBlock``, which
is the same titled frame as a top-level), *dock* puts it back where it
was, *hide* takes it off screen until it's shown again. Right-click a
block's frame for its menu; right-click the status strip for every block
and *Reset layout*. The arrangement persists in ``settings.block_layout``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QPainter
from PySide6.QtWidgets import QBoxLayout, QSplitter, QWidget

from jellytoast import kit
from jellytoast.ui_helpers import opaque_menu

DOCKED, FLOATING, HIDDEN = "docked", "floating", "hidden"


class FloatingBlock(kit.TitledPanel):
    """A block as its own window: frameless, stays over the app (a tool
    window), draggable by its frame. Double-click the frame, or the block
    menu's *Dock*, sends it home."""

    dock_requested = Signal()

    _EDGE = 5  # px of frame that grabs a resize (inside the blocks' padding)

    def __init__(self, title: str, inner: QWidget, label: str = ""):
        # ``title`` is the block's own (usually empty: docked blocks carry no
        # label), so a floating one looks like the docked one, just loose.
        super().__init__(title, None)
        from jellytoast.platform_compat import is_wayland

        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        if is_wayland():
            flags |= Qt.WindowType.Tool
        self.setWindowFlags(flags)
        self.setWindowTitle(f"jellytoast · {label or title}")
        # The block's own carrier takes the place of this frame's empty one.
        self.take_inner().deleteLater()
        self.put_inner(inner)
        self._press: QPoint | None = None
        self._resize: tuple[Qt.Edge, QRect, QPoint] | None = None
        # Same material as the docked blocks: a translucent surface with the
        # compositor's blur behind it, so the block's own glass fill reads
        # the same as inside the main window.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.layout().setContentsMargins(0, 0, 0, 0)
        # The frame's edge is ours (not the children's): grab it to resize.
        # The blocks' own padding is wider than the grab zone, so a plain
        # filter on this window's mouse events (below) is enough.
        self.setMouseTracking(True)
        self.inner.setMouseTracking(True)
        self.setMinimumSize(160, 120)

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        QTimer.singleShot(0, self._apply_blur)

    def _apply_blur(self) -> None:
        from jellytoast import blur
        from jellytoast.theme import get_active_theme

        blur.apply(self, get_active_theme().blur, 0)

    def paintEvent(self, e):  # noqa: N802
        # Clear first (no ghosting on a translucent surface), then the
        # block paints its glass fill and hairline like a docked one.
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.fillRect(self.rect(), Qt.GlobalColor.transparent)
        p.end()
        super().paintEvent(e)

    def _edges_at(self, pos: QPoint) -> Qt.Edge:
        e, edges = self._EDGE, Qt.Edge(0)
        if pos.x() < e:
            edges |= Qt.Edge.LeftEdge
        elif pos.x() >= self.width() - e:
            edges |= Qt.Edge.RightEdge
        if pos.y() < e:
            edges |= Qt.Edge.TopEdge
        elif pos.y() >= self.height() - e:
            edges |= Qt.Edge.BottomEdge
        return edges

    @staticmethod
    def _cursor_for(edges: Qt.Edge) -> Qt.CursorShape:
        h = bool(edges & (Qt.Edge.LeftEdge | Qt.Edge.RightEdge))
        v = bool(edges & (Qt.Edge.TopEdge | Qt.Edge.BottomEdge))
        if h and v:
            diag = (Qt.Edge.LeftEdge in edges) == (Qt.Edge.TopEdge in edges)
            return Qt.CursorShape.SizeFDiagCursor if diag else Qt.CursorShape.SizeBDiagCursor
        if h:
            return Qt.CursorShape.SizeHorCursor
        if v:
            return Qt.CursorShape.SizeVerCursor
        return Qt.CursorShape.ArrowCursor

    def release(self) -> QWidget:
        """Hand the carrier back (parentless) and close."""
        inner = self.take_inner()
        self.close()
        return inner

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            handle = self.windowHandle()
            edges = self._edges_at(e.position().toPoint())
            if edges:
                if handle is not None and handle.startSystemResize(edges):
                    return
                self._resize = (edges, self.geometry(), e.globalPosition().toPoint())
                return
            if handle is not None and handle.startSystemMove():
                return
            self._press = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):  # noqa: N802
        if self._resize is not None and e.buttons() & Qt.MouseButton.LeftButton:
            edges, g0, p0 = self._resize
            d = e.globalPosition().toPoint() - p0
            g = QRect(g0)
            if Qt.Edge.LeftEdge in edges:
                g.setLeft(min(g0.left() + d.x(), g0.right() - self.minimumWidth() + 1))
            if Qt.Edge.RightEdge in edges:
                g.setRight(max(g0.right() + d.x(), g0.left() + self.minimumWidth() - 1))
            if Qt.Edge.TopEdge in edges:
                g.setTop(min(g0.top() + d.y(), g0.bottom() - self.minimumHeight() + 1))
            if Qt.Edge.BottomEdge in edges:
                g.setBottom(max(g0.bottom() + d.y(), g0.top() + self.minimumHeight() - 1))
            self.setGeometry(g)
            return
        if self._press is not None and e.buttons() & Qt.MouseButton.LeftButton:
            self.move(e.globalPosition().toPoint() - self._press)
        elif not e.buttons():
            self.setCursor(self._cursor_for(self._edges_at(e.position().toPoint())))
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):  # noqa: N802
        self._press = None
        self._resize = None
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):  # noqa: N802
        self.dock_requested.emit()

    def closeEvent(self, e):  # noqa: N802
        # Closing the window (the WM, Alt+F4) docks rather than loses it.
        if self.inner is not None and self.inner.parent() is not None:
            self.dock_requested.emit()
        super().closeEvent(e)


def _remove(holder, w: QWidget) -> None:
    """Take ``w`` out of a box layout or a splitter (a splitter has no
    removeWidget: reparenting is how a widget leaves one)."""
    if isinstance(holder, QSplitter):
        if w.parent() is holder:
            w.setParent(None)
    else:
        holder.removeWidget(w)


def _insert(holder, index: int, w: QWidget, stretch: int = 0) -> None:
    if isinstance(holder, QSplitter):
        holder.insertWidget(min(index, holder.count()), w)
        if stretch:
            holder.setStretchFactor(holder.indexOf(w), stretch)
    else:
        holder.insertWidget(min(index, holder.count()), w, stretch)


@dataclass
class _Slot:
    name: str
    block: kit.TitledPanel
    layout: QBoxLayout | QSplitter
    index: int
    stretch: int
    state: str = DOCKED
    window: FloatingBlock | None = None
    geom: list[int] = field(default_factory=list)
    # Named places the block can dock at → the layout index to insert at
    # (computed when moving, since neighbours shift), or ``(holder, index
    # callable)`` for a place in another layout / splitter. The first is home.
    positions: dict = field(default_factory=dict)
    pos: str = ""
    # Optional "can't show right now" check (a folded nav: window too narrow).
    unavailable: object = None

    def where(self, pos: str):
        """``(holder, index)`` for a named position."""
        target = self.positions[pos]
        if isinstance(target, tuple):
            holder, at = target
            return holder, int(at())
        return self.layout, int(target())


class BlockHost(QObject):
    """Owns the blocks' states and the menus that change them."""

    changed = Signal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._slots: dict[str, _Slot] = {}
        self._restored = False

    # ── registry ──
    def add(
        self,
        name: str,
        block: kit.TitledPanel,
        layout: QBoxLayout,
        index: int,
        stretch: int = 0,
        positions: dict | None = None,
        unavailable=None,
    ) -> None:
        """Register a block. ``positions`` names where it can dock
        (``{"left": lambda: 0, "right": lambda: row.count()}``); the first
        is home. One registered after ``restore`` ran (the Now Playing
        page's, built lazily) gets its saved state at once."""
        if name in self._slots:
            return
        slot = _Slot(name, block, layout, index, stretch, positions=positions or {})
        slot.pos = next(iter(slot.positions), "")
        slot.unavailable = unavailable
        self._slots[name] = slot
        block.context_requested.connect(lambda pos, n=name: self.menu_for(n, pos))
        if self._restored:
            self._apply_saved(name)

    def names(self) -> list[str]:
        return list(self._slots)

    def state(self, name: str) -> str:
        return self._slots[name].state

    def position(self, name: str) -> str:
        return self._slots[name].pos

    def move(self, name: str, pos: str) -> None:
        """Dock the block at one of its named positions."""
        slot = self._slots[name]
        if pos not in slot.positions:
            return
        if slot.state != DOCKED:
            self.dock(name)
        holder, target = slot.where(pos)
        _remove(slot.layout, slot.block)
        _insert(holder, target, slot.block, slot.stretch)
        slot.layout = holder
        slot.pos = pos
        self._tidy()
        self._save()

    # ── the three moves ──
    def dock(self, name: str) -> None:
        slot = self._slots[name]
        if slot.state == FLOATING and slot.window is not None:
            self._put_back(slot, self._land(slot))
        elif slot.state == HIDDEN:
            slot.block.setVisible(True)
        slot.state = DOCKED
        self._tidy()
        self._save()

    def float(self, name: str) -> None:
        slot = self._slots[name]
        if slot.state == FLOATING:
            return
        if slot.state == HIDDEN:
            slot.block.setVisible(True)
        inner = self._take_out(slot)
        win = FloatingBlock(slot.block.title(), inner, name)
        win.dock_requested.connect(lambda n=name: self.dock(n))
        if len(slot.geom) == 4:
            win.setGeometry(QRect(*slot.geom))
        else:
            hint = inner.sizeHint()
            win.resize(max(hint.width() + 8, 320), max(hint.height() + 8, 240))
        slot.window = win
        slot.state = FLOATING
        win.show()
        self._tidy()
        self._save()

    def hide(self, name: str) -> None:
        slot = self._slots[name]
        if slot.state == FLOATING and slot.window is not None:
            self._put_back(slot, self._land(slot))
        slot.block.setVisible(False)
        slot.state = HIDDEN
        self._tidy()
        self._save()

    def reset(self) -> None:
        for name, slot in self._slots.items():
            self.dock(name)
            home = next(iter(slot.positions), "")
            if home and slot.pos != home:
                self.move(name, home)
        from jellytoast.settings import get_settings

        get_settings().block_layout = {}
        self.changed.emit()

    def _tidy(self) -> None:
        """A column with nothing visible in it gives its width back."""
        seen = {}
        for s in self._slots.values():
            seen[id(s.layout)] = s.layout
            for t in s.positions.values():
                if isinstance(t, tuple):
                    seen[id(t[0])] = t[0]
        for sp in seen.values():
            if isinstance(sp, QSplitter) and sp.parentWidget() is not None:
                empty = not any(not sp.widget(i).isHidden() for i in range(sp.count()))
                sp.setVisible(not empty)

    # ── slots ──
    def _take_out(self, slot: _Slot) -> QWidget:
        """The block's carrier, lifted out of its frame; the frame itself
        hides in place so the slot keeps its index."""
        inner = slot.block.take_inner()
        slot.block.setVisible(False)
        return inner

    def _land(self, slot: _Slot) -> QWidget:
        """Close the block's window, remembering where it was; the inner
        widget comes back parentless."""
        win = slot.window
        slot.window = None
        slot.geom = list(win.geometry().getRect())
        inner = win.release()
        win.deleteLater()
        return inner

    def _put_back(self, slot: _Slot, inner: QWidget) -> None:
        slot.block.put_inner(inner)
        slot.block.setVisible(True)

    # ── splitters: a block's size in a row / column persists too ──
    def bind_splitter(self, key: str, splitter: QSplitter) -> None:
        """Remember ``splitter``'s sizes under ``key`` (``"_split:<key>"`` in
        the saved layout) and put the saved sizes back now."""
        from jellytoast.settings import get_settings

        self._splitters = getattr(self, "_splitters", {})
        self._splitters[key] = splitter
        saved = (get_settings().block_layout or {}).get(f"_split:{key}")
        if isinstance(saved, list) and len(saved) == splitter.count() and all(isinstance(v, int) for v in saved):
            splitter.setSizes(saved)
        splitter.splitterMoved.connect(lambda *_a: self._save(quiet=True))

    # ── persistence ──
    def _save(self, quiet: bool = False) -> None:
        from jellytoast.settings import get_settings

        layout = {}
        for name, slot in self._slots.items():
            geom = slot.geom
            if slot.state == FLOATING and slot.window is not None:
                geom = list(slot.window.geometry().getRect())
            layout[name] = {"state": slot.state, "geom": geom, "pos": slot.pos}
        for key, sp in getattr(self, "_splitters", {}).items():
            layout[f"_split:{key}"] = [int(v) for v in sp.sizes()]
        get_settings().block_layout = layout
        if not quiet:
            self.changed.emit()

    def restore(self) -> None:
        self._restored = True
        for name in list(self._slots):
            self._apply_saved(name)

    def _apply_saved(self, name: str) -> None:
        from jellytoast.settings import get_settings

        saved = get_settings().block_layout
        entry = saved.get(name) if isinstance(saved, dict) else None
        if not isinstance(entry, dict):
            return
        slot = self._slots[name]
        geom = entry.get("geom")
        if isinstance(geom, list) and len(geom) == 4:
            slot.geom = [int(v) for v in geom]
        pos = entry.get("pos")
        if isinstance(pos, str) and pos in slot.positions and pos != slot.pos:
            self.move(name, pos)
        state = entry.get("state")
        if state == HIDDEN:
            self.hide(name)
        elif state == FLOATING:
            self.float(name)

    # ── presets ──
    # Named arrangements (PLAN.md §5 phase 3): what's docked, hidden, floating.
    PRESETS: dict[str, dict[str, str]] = {
        "Everything": {},
        "Just music": {"nav": HIDDEN},
        "Rice": {"nav": HIDDEN, "now playing": FLOATING, "up next": FLOATING},
    }

    def apply_preset(self, name: str) -> None:
        wanted = self.PRESETS.get(name, {})
        for block in self._slots:
            state = wanted.get(block, DOCKED)
            {DOCKED: self.dock, HIDDEN: self.hide, FLOATING: self.float}[state](block)

    # ── menus ──
    def menu_for(self, name: str, pos) -> None:
        slot = self._slots[name]
        menu = opaque_menu(slot.block)
        if slot.state == FLOATING:
            menu.addAction(QAction(self.tr("Dock"), menu, triggered=lambda: self.dock(name)))
        else:
            menu.addAction(QAction(self.tr("Float"), menu, triggered=lambda: self.float(name)))
        menu.addAction(QAction(self.tr("Hide"), menu, triggered=lambda: self.hide(name)))
        if len(slot.positions) > 1:
            move = menu.addMenu(self.tr("Move"))
            for where in slot.positions:
                act = QAction(where, move)
                act.setCheckable(True)
                act.setChecked(where == slot.pos)
                act.triggered.connect(lambda _c=False, n=name, w=where: self.move(n, w))
                move.addAction(act)
        menu.addSeparator()
        self.fill_menu(menu)
        menu.popup(pos)

    def menu_all(self, pos, parent: QWidget | None = None) -> None:
        menu = opaque_menu(parent)
        self.fill_menu(menu)
        menu.popup(pos)

    def fill_menu(self, menu) -> None:
        """Every block (checkable: shown / hidden), the presets, Reset layout —
        the strip menu and the tray share it."""
        for name, slot in self._slots.items():
            folded = bool(slot.unavailable and slot.unavailable()) and slot.state == DOCKED
            act = QAction(self.tr("{0} (window too narrow)").format(name) if folded else name, menu)
            act.setCheckable(True)
            act.setChecked(slot.state != HIDDEN and not folded)
            act.setEnabled(not folded)
            act.triggered.connect(lambda on, n=name: self.dock(n) if on else self.hide(n))
            menu.addAction(act)
        menu.addSeparator()
        presets = menu.addMenu(self.tr("Presets"))
        for preset in self.PRESETS:
            presets.addAction(QAction(preset, presets, triggered=lambda _c=False, p=preset: self.apply_preset(p)))
        menu.addAction(QAction(self.tr("Reset layout"), menu, triggered=self.reset))


class StripMenuFilter(QObject):
    """Right-click on the status strip → the blocks menu."""

    def __init__(self, host: BlockHost, strip: QWidget):
        super().__init__(strip)
        self.host = host
        strip.installEventFilter(self)

    def eventFilter(self, obj, event):  # noqa: N802
        if event.type() == QEvent.Type.ContextMenu:
            self.host.menu_all(event.globalPos(), obj)
            return True
        return False
