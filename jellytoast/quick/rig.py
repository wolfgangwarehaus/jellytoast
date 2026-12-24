"""Drive and inspect the Qt Quick front end — the dev / test rig.

One ``Rig`` wraps a loaded ``QQmlApplicationEngine`` and offers what a
person does with the phone (tap, long-press, drag, swipe, flick, keys) plus
what a developer needs to see (item tree, state snapshot, screenshots,
waiting on a condition). Input is synthesized in-process with QTest, so it
goes through real QML hit-testing, handlers and flick physics, on any
platform plugin (offscreen included).

Used three ways:
- live, over the test bridge (``JT_TEST_BRIDGE=1``; ``dev/qctl.py``),
- from pytest (``tests/quick_rig.py`` builds the app against a fake library),
- from scratch scripts.

Targets are an item, an ``objectName``, ``"text:<visible text>"``, or an
``(x, y)`` window point.
"""

from __future__ import annotations

import time
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

from PySide6.QtCore import QCoreApplication, QObject, QPoint, QPointF, Qt
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtTest import QTest

Target = Union[QQuickItem, str, Tuple[float, float]]

_KEYS = {
    "back": Qt.Key.Key_Back,
    "esc": Qt.Key.Key_Escape,
    "escape": Qt.Key.Key_Escape,
    "enter": Qt.Key.Key_Return,
    "return": Qt.Key.Key_Return,
    "space": Qt.Key.Key_Space,
    "up": Qt.Key.Key_Up,
    "down": Qt.Key.Key_Down,
    "left": Qt.Key.Key_Left,
    "right": Qt.Key.Key_Right,
    "tab": Qt.Key.Key_Tab,
    "backspace": Qt.Key.Key_Backspace,
}


def pump(ms: int = 0) -> None:
    """Run the event loop for ``ms`` (animations, async results, images).

    A real nested QEventLoop, not QTest.qWait: PySide releases the GIL
    inside QEventLoop.exec() (as app.exec() does) but not inside qWait —
    and QML's image-reader thread needs the GIL to call our async cover
    provider while the GUI thread renders, so qWait could deadlock."""
    from PySide6.QtCore import QEventLoop, QTimer

    if ms <= 0:
        QCoreApplication.processEvents()
        return
    loop = QEventLoop()
    QTimer.singleShot(int(ms), loop.quit)
    loop.exec()


class RigError(RuntimeError):
    pass


class Rig:
    def __init__(self, engine):
        self.engine = engine
        self._window: Optional[QQuickWindow] = None

    # ── lookup ────────────────────────────────────────────────────────────
    @property
    def window(self) -> QQuickWindow:
        # Hold ONE wrapper: PySide parents the contentItem() wrapper to the
        # window wrapper it came from, and invalidates it ("already
        # deleted") when that window wrapper is garbage-collected.
        if self._window is not None:
            from shiboken6 import isValid

            if not isValid(self._window):  # replaced by a QML live reload
                self._window = None
        if self._window is None:
            roots = [r for r in self.engine.rootObjects() if r is not None]
            if not roots:
                raise RigError("QML failed to load (no root object)")
            self._window = roots[-1]  # the newest: a live reload adds one
        return self._window

    def items(self) -> List[QQuickItem]:
        """Every QQuickItem in the window, depth-first."""
        out: List[QQuickItem] = []

        def walk(it: QQuickItem) -> None:
            try:
                kids = it.childItems()
            except RuntimeError:  # deleted under us (delegate recycled)
                return
            out.append(it)
            for c in kids:
                walk(c)

        walk(self.window.contentItem())
        return out

    @staticmethod
    def _shown(it: QQuickItem) -> bool:
        while it is not None:
            if not it.isVisible() or it.opacity() <= 0.01:
                return False
            it = it.parentItem()
        return True

    def _on_screen(self, it: QQuickItem) -> bool:
        if not self._shown(it) or it.width() <= 0 or it.height() <= 0:
            return False
        c = it.mapToScene(QPointF(it.width() / 2, it.height() / 2))
        w = self.window
        return 0 <= c.x() < w.width() and 0 <= c.y() < w.height()

    def find(self, target: str, *, visible: bool = True) -> Optional[QQuickItem]:
        """By objectName, or ``text:<substring>`` of a visible text property.
        With several matches the on-screen one wins (stacked pages keep old
        ones alive), then the last (top-most) in tree order."""
        if target.startswith("text:"):
            want = target[5:].lower()

            def match(it):
                t = it.property("text")
                return isinstance(t, str) and want in t.lower()
        else:

            def match(it):
                return it.objectName() == target

        hits = [it for it in self.items() if match(it)]
        if not hits and not target.startswith("text:"):
            # Popups (Menu, Dialog) aren't items — find the open one by name
            # and stand in its content item.
            for obj in self.window.findChildren(QObject, target):
                if obj.inherits("QQuickPopup") and obj.property("opened"):
                    content = obj.property("contentItem")
                    if content is not None:
                        hits.append(content)
        if visible:
            shown = [it for it in hits if self._on_screen(it)]
            # Prefer what a finger would actually reach: the item (or one of
            # its ancestors) is on the hit-test path at its own centre. Rows
            # a view just replaced linger until deleted, still "visible".
            reachable = [it for it in shown if self._reachable(it)]
            hits = reachable or shown or [it for it in hits if self._shown(it)]
        return hits[-1] if hits else None

    def _reachable(self, it: QQuickItem) -> bool:
        """``it`` is what a tap at its centre lands on: it's on the hit-test
        path itself, or the deepest item there lies inside it."""
        import shiboken6

        def ptr(x):
            return shiboken6.getCppPointer(x)[0]

        try:
            c = it.mapToScene(QPointF(it.width() / 2, it.height() / 2))
            chain, node = [], self.window.contentItem()
            while node is not None:
                chain.append(node)
                local = node.mapFromScene(c)
                node = node.childAt(local.x(), local.y())
            target = ptr(it)
            if any(ptr(n) == target for n in chain):
                return True
            x = chain[-1]
            while x is not None:
                if ptr(x) == target:
                    return True
                x = x.parentItem()
        except RuntimeError:
            return False
        return False

    def get(self, target: Target) -> QQuickItem:
        if isinstance(target, QQuickItem):
            return target
        it = self.find(target) if isinstance(target, str) else None
        if it is None:
            raise RigError(f"no visible item {target!r}")
        return it

    def point(self, target: Target) -> QPoint:
        if isinstance(target, (tuple, list)):
            return QPoint(int(target[0]), int(target[1]))
        it = self.get(target)
        c = it.mapToScene(QPointF(it.width() / 2, it.height() / 2))
        return QPoint(int(c.x()), int(c.y()))

    def prop(self, target: Target, name: str) -> Any:
        return self.get(target).property(name)

    # ── input ─────────────────────────────────────────────────────────────
    def next_frame(self, timeout_ms: int = 300) -> None:
        """Wait for the window to render once more. Layouts position new
        items in the polish pass just before a frame — a person never sees
        (or taps) them before that, so neither should the rig."""
        from PySide6.QtCore import QEventLoop, QTimer

        pump(40)  # let running animations advance (they tick per frame)
        w = self.window
        loop = QEventLoop()
        w.frameSwapped.connect(loop.quit)
        QTimer.singleShot(timeout_ms, loop.quit)
        w.update()
        loop.exec()
        try:
            w.frameSwapped.disconnect(loop.quit)
        except (RuntimeError, TypeError):
            pass

    def _settle(self, timeout: float = 3.0) -> None:
        """Wait out page transitions — StackView drops input while busy, so a
        tap mid-slide would silently do nothing (a person waits too)."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            busy = False
            for it in self.items():
                try:
                    if it.inherits("QQuickStackView") and it.property("busy"):
                        busy = True
                        break
                except RuntimeError:
                    continue
            if not busy:
                # Popups (menus, sheets, dialogs) slide / fade in and out —
                # `opened` only turns true once the enter transition ends.
                for obj in self.window.findChildren(QObject):
                    try:
                        if (
                            obj.inherits("QQuickPopup")
                            and obj.property("visible")
                            and not obj.property("opened")
                        ):
                            busy = True
                            break
                    except RuntimeError:
                        continue
            if not busy:
                self.next_frame()
                return
            pump(30)

    def tap(self, target: Target, settle: int = 120) -> None:
        self._settle()
        p = self.point(target)
        QTest.mouseClick(self.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p)
        pump(settle)

    def touch_tap(self, target: Target, hold: int = 60, settle: int = 120) -> None:
        """A finger tap (touch events, not the mouse's): what the phone sends.
        Items that only take mouse input never see it, and a handler's grab
        policy matters — a press that isn't taken also reaches what's behind."""
        from PySide6.QtTest import QTest as _QT

        self._settle()
        p = self.point(target)
        w = self.window
        seq = _QT.touchEvent(w, self._touch_device())
        seq.press(0, p, w)
        seq.commit()
        pump(hold)
        seq.release(0, p, w)
        seq.commit()
        pump(settle)

    def _touch_device(self):
        if getattr(self, "_touch_dev", None) is None:
            from PySide6.QtTest import QTest as _QT

            self._touch_dev = _QT.createTouchDevice()
        return self._touch_dev

    def long_press(self, target: Target, hold: int = 1000, settle: int = 150) -> None:
        self._settle()
        p = self.point(target)
        w = self.window
        QTest.mousePress(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p)
        pump(hold)
        QTest.mouseRelease(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p)
        pump(settle)

    def drag(
        self,
        start: Target,
        end: Union[Target, None] = None,
        *,
        dx: float = 0,
        dy: float = 0,
        ms: int = 300,
        steps: int = 15,
        hold_end: int = 0,
        settle: int = 400,
    ) -> None:
        """Press at ``start``, move to ``end`` (or by dx/dy) over ``ms``,
        release. ``hold_end`` pauses before release (kills flick velocity);
        a short ``ms`` makes it a flick."""
        self._settle()
        a = self.point(start)
        b = self.point(end) if end is not None else QPoint(int(a.x() + dx), int(a.y() + dy))
        w = self.window
        # QTest stamps its mouse events with its own clock, which only
        # advances by the `delay` passed to each call — not by the real
        # time `pump()` sleeps. Without it a 300 ms drag looked like a
        # 15 ms one to the Flickable and released at twenty times the
        # velocity: one "400 px" drag flung a hundred grid rows (2026-11-06).
        step_ms = max(1, ms // steps)
        QTest.mousePress(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, a, step_ms)
        for i in range(1, steps + 1):
            f = i / steps
            QTest.mouseMove(
                w,
                QPoint(int(a.x() + (b.x() - a.x()) * f), int(a.y() + (b.y() - a.y()) * f)),
                step_ms,
            )
            pump(step_ms)
        if hold_end:
            # A still finger before the release: no flick.
            QTest.mouseMove(w, b, hold_end)
            pump(hold_end)
        QTest.mouseRelease(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, b, step_ms)
        pump(settle)

    def swipe(
        self, direction: str, *, on: Optional[Target] = None, frac: float = 0.4, ms: int = 220
    ) -> None:
        """Swipe ``up`` / ``down`` / ``left`` / ``right`` — across ``on`` or
        the middle of the window. Content moves with the finger: ``up``
        scrolls a list down."""
        w = self.window
        if on is not None:
            it = self.get(on)
            c = self.point(it)
            span_x, span_y = it.width() * frac, it.height() * frac
        else:
            c = QPoint(int(w.width() / 2), int(w.height() / 2))
            span_x, span_y = w.width() * frac, w.height() * frac
        d = {
            "up": (0, -span_y),
            "down": (0, span_y),
            "left": (-span_x, 0),
            "right": (span_x, 0),
        }[direction]
        start = (c.x() - d[0] / 2, c.y() - d[1] / 2)
        self.drag(start, dx=d[0], dy=d[1], ms=ms)

    def edge_swipe(self, *, ms: int = 250) -> None:
        """Back gesture: drag in from the window's left edge."""
        w = self.window
        self.drag((2, w.height() / 2), dx=w.width() * 0.5, ms=ms)

    def scroll_to_end(self, target: Target, *, timeout: float = 20.0) -> None:
        """Flick a list / grid down until it stops loading more."""
        it = self.get(target)
        start = time.monotonic()
        deadline = start + timeout
        while time.monotonic() < deadline:
            if it.property("atYEnd") and not self._busy():
                return
            if time.monotonic() - start < timeout / 3:
                self.swipe("up", on=it, frac=0.6, ms=120)
            else:
                # A loaded machine drops flick momentum (a full test run):
                # jump instead — paging follows the position either way.
                # (positionViewAtEnd stops short of the bottom margin, so
                # atYEnd never turns true — set contentY to the real end.)
                end = (it.property("originY") + it.property("contentHeight")
                       + it.property("bottomMargin") - it.height())
                it.setProperty("contentY", max(0.0, end))
            pump(300)
        raise RigError("scroll_to_end timed out")

    def _stacks(self) -> List[QQuickItem]:
        """The page stacks, the front one last: the sections' and (on the
        phone) what was opened from one."""
        found = [self.find(n, visible=False) for n in ("stack", "aside")]
        return [s for s in found if s is not None]

    def _busy(self) -> bool:
        """The page on screen is still loading (pages expose ``loading``)."""
        for stack in self._stacks():
            page = stack.property("currentItem")
            if page is not None and page.property("loading"):
                return True
        albums = self.engine.rootContext().contextProperty("albums")
        return bool(albums is not None and albums.property("loading"))

    def key(self, name: str, settle: int = 150) -> None:
        k = _KEYS.get(name.lower())
        w = self.window
        if k is None and len(name) == 1:
            self.type(name, settle)
            return
        if k is None:
            raise RigError(f"unknown key {name!r}; one of {sorted(_KEYS)}")
        else:
            QTest.keyClick(w, k)
        pump(settle)

    def type(self, text: str, settle: int = 150) -> None:
        """Type into the focused field (QTest.keyClicks is Widgets-only in
        PySide, so post the key events to the window ourselves)."""
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QKeyEvent

        w = self.window
        for ch in text:
            code = ord(ch.upper()) if ch.isascii() and ch.isalnum() else 0
            for typ in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                QCoreApplication.sendEvent(
                    w, QKeyEvent(typ, code, Qt.KeyboardModifier.NoModifier, ch)
                )
        pump(settle)

    # ── waiting ───────────────────────────────────────────────────────────
    def wait_until(self, cond: Callable[[], Any], timeout: float = 10.0, step: int = 50) -> Any:
        deadline = time.monotonic() + timeout
        while True:
            try:
                v = cond()
            except RigError:
                v = None
            if v:
                return v
            if time.monotonic() > deadline:
                raise RigError("wait_until timed out")
            pump(step)

    def wait_for(self, target: str, timeout: float = 10.0) -> QQuickItem:
        return self.wait_until(lambda: self.find(target), timeout)

    def wait_still(self, target: Target, timeout: float = 5.0) -> QQuickItem:
        """Until ``target`` stops moving (a sheet sliding in, a list
        settling) — before computing raw coordinates on it."""
        it = self.get(target)
        deadline = time.monotonic() + timeout
        last, same = None, 0
        while time.monotonic() < deadline:
            pump(60)
            self.next_frame()
            p = self.point(it)
            same = same + 1 if p == last else 0
            if same >= 2:  # unchanged across three looks ~100 ms apart
                return it
            last = p
        raise RigError(f"{target!r} kept moving")

    def reveal(self, target: Target, margin: float = 80) -> QQuickItem:
        """Scroll the nearest scrolling ancestor just enough that ``target``
        is fully on screen (as a person would before tapping it)."""

        it = self.find(target, visible=False) if isinstance(target, str) else self.get(target)
        if it is None:
            raise RigError(f"no item {target!r}")
        flick = it.parentItem()
        while flick is not None and not flick.inherits("QQuickFlickable"):
            flick = flick.parentItem()
        if flick is None:
            return it
        top = it.mapToItem(flick, QPointF(0, 0)).y()
        bottom = top + it.height()
        cy = float(flick.property("contentY"))
        if top < margin:
            cy += top - margin
        elif bottom > flick.height() - margin:
            cy += bottom - (flick.height() - margin)
        else:
            return it
        lo = float(flick.property("originY") or 0)
        hi = lo + max(0.0, float(flick.property("contentHeight")) - flick.height())
        flick.setProperty("contentY", max(lo, min(hi, cy)))
        self.next_frame()
        return it

    def wait_idle(self, timeout: float = 10.0) -> None:
        """Until no model is loading and the page stack has stopped moving."""

        def idle():
            busy = any(s.property("busy") for s in self._stacks())
            return not busy and not self._busy()

        self.wait_until(idle, timeout)
        pump(100)

    # ── seeing ────────────────────────────────────────────────────────────
    def shot(self, path: str) -> str:
        """Save what the window shows now. Offscreen, real covers and rounded
        corners need the GPU path (``QSG_RHI_BACKEND=opengl
        QT_QUICK_BACKEND=rhi``) at scale 1; dev/quick_rig.sh sets that."""
        pump(50)
        img = self.window.grabWindow()
        if not img.save(path):
            raise RigError(f"could not save {path}")
        return path

    def tree(self, *, all_items: bool = False, depth: int = 99) -> str:
        """Readable outline of the on-screen items that matter: named ones
        and ones showing text (or every item with ``all_items``)."""
        lines: List[str] = []

        win_w, win_h = self.window.width(), self.window.height()

        def walk(it: QQuickItem, d: int, indent: int) -> None:
            if d > depth or not self._shown(it):
                return
            if not all_items:
                tl = it.mapToScene(QPointF(0, 0))
                if (
                    tl.x() >= win_w
                    or tl.y() >= win_h
                    or tl.x() + it.width() <= 0
                    or tl.y() + it.height() <= 0
                ):
                    return  # off screen (list cache buffer, parked pages)
            name = it.objectName()
            text = it.property("text")
            text = text if isinstance(text, str) else ""
            interesting = all_items or name or text
            if interesting:
                p = it.mapToScene(QPointF(0, 0))
                cls = it.metaObject().className().split("_QML")[0].replace("QQuick", "")
                bits = [cls]
                if name:
                    bits.append(f"#{name}")
                if text:
                    bits.append(repr(text[:60]))
                bits.append(f"@{int(p.x())},{int(p.y())} {int(it.width())}x{int(it.height())}")
                lines.append("  " * indent + " ".join(bits))
            for c in it.childItems():
                walk(c, d + 1, indent + (1 if interesting else 0))

        walk(self.window.contentItem(), 0, 0)
        return "\n".join(lines)

    def state(self) -> Dict[str, Any]:
        """Snapshot of where the app is: page stack, sheets, player, models."""
        ctx = self.engine.rootContext()
        player = ctx.contextProperty("player")
        albums = ctx.contextProperty("albums")
        stacks = [s for s in self._stacks() if s.property("depth")]
        np = self.find("nowPlaying", visible=False)
        cur = stacks[-1].property("currentItem") if stacks else None
        out: Dict[str, Any] = {
            "depth": sum(s.property("depth") for s in stacks) if stacks else None,
            "page": cur.metaObject().className().split("_QML")[0] if cur is not None else None,
            "title": cur.property("title") if cur is not None else None,
            "nowPlaying": bool(np is not None and np.property("shown")),
            "window": [self.window.width(), self.window.height()],
        }
        if player is not None:
            out["player"] = {
                k: player.property(k)
                for k in (
                    "title",
                    "artist",
                    "album",
                    "itemId",
                    "playing",
                    "position",
                    "duration",
                    "repeat",
                    "shuffle",
                    "favorite",
                    "source",
                )
            }
        if albums is not None:
            out["albums"] = {
                "count": albums.property("count"),
                "loading": albums.property("loading"),
            }
        return out

    def eval(self, js: str) -> Any:
        """Evaluate a QML/JS expression with the window as ``this`` scope
        (ids of Main.qml in scope, plus the context properties)."""
        from PySide6.QtQml import QQmlEngine, QQmlExpression

        ctx = QQmlEngine.contextForObject(self.window) or self.engine.rootContext()
        expr = QQmlExpression(ctx, self.window, js)
        result = expr.evaluate()
        # PySide returns (value, value_is_undefined); errors are separate.
        value = result[0] if isinstance(result, tuple) else result
        if expr.hasError():
            raise RigError(expr.error().toString())
        if isinstance(value, QObject):
            return repr(value)
        return value

    # ── fixtures ──────────────────────────────────────────────────────────
    def fake_now_playing(
        self,
        title: str = "Test Track",
        artist: str = "Test Artist",
        album: str = "Test Album",
        *,
        item_id: str = "fake-track",
        album_id: str = "",
        cover: str = "",
        duration_ms: int = 215_000,
        position_ms: int = 60_000,
        playing: bool = True,
    ) -> None:
        """Fill the now-playing state WITHOUT playing anything — for layout
        work on the mini player / Now Playing with no audio."""
        from jellytoast.player_state import get_now_playing

        np = get_now_playing()
        np.item_id, np.title, np.subtitle, np.album = item_id, title, artist, album
        np.image_id, np.thumb_url, np.duration = "", cover, duration_ms
        np.position = position_ms
        np.raw = {"AlbumId": album_id} if album_id else {}
        player = self.engine.rootContext().contextProperty("player")
        player._duration, player._position, player._playing = duration_ms, position_ms, playing
        player._source = album
        player.changed.emit()
        player.positionChanged.emit()
        player.contextChanged.emit()
        pump(50)
