"""The desktop kit for the terminal look (docs/redesign/PLAN.md §3): the
painted widgets QSS can't express — a title set into a border, a segmented
meter, a prompt line, a badge strip. Each reads the live theme tokens from
``ui_helpers`` on every paint, so a theme change re-stamps them for free.

Every part has a QML twin in ``jellytoast/quick/qml`` with the same name
and the same knobs.
"""

from __future__ import annotations

from typing import Callable, Iterable

from PySide6.QtCore import QEvent, QObject, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from jellytoast import design_tokens as dt
from jellytoast import icons
from jellytoast import ui_helpers as u


def _qc(css: str) -> QColor:
    """A token string (``#rrggbb`` / ``rgba(...)``) as a QColor."""
    r, g, b, a = u._parse_qss_color(css)
    c = QColor(r, g, b)
    c.setAlphaF(a)
    return c


def _over(top: QColor, bottom: QColor) -> QColor:
    a = top.alphaF()
    return QColor.fromRgbF(
        top.redF() * a + bottom.redF() * (1 - a),
        top.greenF() * a + bottom.greenF() * (1 - a),
        top.blueF() * a + bottom.blueF() * (1 - a),
    )


def panel_fill() -> QColor:
    """A block's fill: the card tone over the window ground, opaque."""
    return _over(_qc(u.BG_CARD), _qc(u.BG))


def line_color() -> QColor:
    return _over(_qc(u.BORDER), _qc(u.BG))


def _radius() -> int:
    return dt.RADIUS_LG


class TitledPanel(QFrame):
    """A block: 1 px border, the title centred in the top border, children
    in ``body`` (a QVBoxLayout). Set ``title`` to "" for a plain frame.
    A right-click on the frame itself (border, title, padding — not the
    children) emits ``context_requested`` for the block menu."""

    context_requested = Signal(object)  # the global QPoint

    def __init__(self, title: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self._title = title
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        # One carrier widget holds everything (so a block can float as a
        # whole — jellytoast/blocks.py); `body` is the carrier's layout.
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.inner = QWidget(self)
        self.inner.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        # The app's global stylesheet fills every QWidget; this one must
        # stay clear or it paints over the frame's border and title.
        self.inner.setObjectName("jtBlockInner")
        self.inner.setStyleSheet("QWidget#jtBlockInner { background: transparent; }")
        outer.addWidget(self.inner)
        self.body = QVBoxLayout(self.inner)
        self.body.setContentsMargins(dt.SPACE_MD, dt.SPACE_LG + 2, dt.SPACE_MD, dt.SPACE_MD)
        self.body.setSpacing(dt.SPACE_SM)
        self.setFont(dt.font(dt.TYPE_TINY))

    def take_inner(self) -> QWidget:
        """Lift the carrier out (parentless) — the frame stays, empty."""
        self.layout().removeWidget(self.inner)
        self.inner.setParent(None)
        return self.inner

    def put_inner(self, inner: QWidget) -> None:
        self.inner = inner
        self.layout().addWidget(inner)

    def title(self) -> str:
        return self._title

    def setTitle(self, title: str) -> None:  # noqa: N802 — Qt naming
        self._title = title
        self.update()

    def _title_text(self) -> str:
        from jellytoast import look

        return f"┤ {self._title} ├" if look.terminal() else self._title

    def contextMenuEvent(self, event):  # noqa: N802
        self.context_requested.emit(event.globalPos())
        event.accept()

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, _radius() > 0)
        fill = panel_fill()
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(line_color(), 1))
        p.setBrush(fill)
        if _radius() > 0:
            p.drawRoundedRect(r, _radius(), _radius())
        else:
            p.drawRect(r)
        if self._title:
            text = self._title_text()
            fm = QFontMetrics(self.font())
            tw = fm.horizontalAdvance(text) + 12
            th = fm.height()
            x = (self.width() - tw) // 2
            # The label sits on the border line: a fill-coloured box behind it
            # hides the line under the text.
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fill)
            p.drawRect(QRect(x, 0, tw, th))
            p.setPen(_qc(u.TEXT_DIM))
            p.drawText(QRect(x, 0, tw, th), Qt.AlignmentFlag.AlignCenter, text)
        p.end()


class SquareButton(QPushButton):
    """The kit's button: square, bordered; ``filled`` = the accent tier,
    ``ghost`` = no border. 32 px tall on the desktop."""

    def __init__(
        self,
        text: str = "",
        icon_name: str = "",
        *,
        filled: bool = False,
        ghost: bool = False,
        parent: QWidget | None = None,
    ):
        super().__init__(text, parent)
        self._icon_name = icon_name
        self.filled = filled
        self.ghost = ghost
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setMinimumHeight(dt.BTN_PRIMARY.height_px)
        self.setFont(dt.font(dt.TYPE_BODY))
        self.restyle()

    def restyle(self) -> None:
        if self._icon_name:
            ink = u.TEXT if not self.filled else self._on_accent()
            self.setIcon(icons.icon(self._icon_name, ink, ink, 18))
        rad = _radius() and 6
        if self.filled:
            bg, fg, border = u.ACCENT, self._on_accent(), u.ACCENT
        elif self.ghost:
            bg, fg, border = "transparent", u.TEXT_DIM, "transparent"
        else:
            bg, fg, border = "transparent", u.TEXT, line_color().name()
        pad = "0 12px" if self.text() else "0 8px"
        self.setStyleSheet(
            f"QPushButton{{background:{bg};color:{fg};border:1px solid {border};"
            f"border-radius:{rad}px;padding:{pad};}}"
            f"QPushButton:pressed{{background:{u.ACCENT_DEEP if self.filled else u.WASH_PRESSED};}}"
            f"QPushButton:focus{{border:1px solid {u.ACCENT};}}"
        )

    @staticmethod
    def _on_accent() -> str:
        c = _qc(u.ACCENT)
        lum = 0.2126 * c.redF() + 0.7152 * c.greenF() + 0.0722 * c.blueF()
        return "#111111" if lum > 0.6 else "#ffffff"


class PromptBar(QWidget):
    """``❯ ~/path`` + a frameless search field + trailing buttons."""

    submitted = Signal(str)

    def __init__(self, path: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setFixedHeight(34)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 2, 0)
        lay.setSpacing(8)
        self.prompt = QLabel("❯")
        self.path = QLabel(path)
        self.field = QLineEdit()
        self.field.setFrame(False)
        self.field.setPlaceholderText("search")
        self.field.returnPressed.connect(lambda: self.submitted.emit(self.field.text()))
        for w in (self.prompt, self.path, self.field):
            w.setFont(dt.font(dt.TYPE_BODY))
        lay.addWidget(self.prompt)
        lay.addWidget(self.path)
        lay.addWidget(self.field, 1)
        self._trail = QHBoxLayout()
        self._trail.setContentsMargins(0, 0, 0, 0)
        self._trail.setSpacing(2)
        lay.addLayout(self._trail)
        self.restyle()

    def add_action(self, widget: QWidget) -> None:
        self._trail.addWidget(widget)

    def setPath(self, path: str) -> None:  # noqa: N802
        self.path.setText(path)

    def restyle(self) -> None:
        self.prompt.setStyleSheet(f"color:{u.ACCENT};background:transparent;")
        self.path.setStyleSheet(f"color:{u.TEXT_DIM};background:transparent;")
        self.field.setStyleSheet(
            f"QLineEdit{{background:transparent;border:0;color:{u.TEXT};}}"
            f"QLineEdit:focus{{border-bottom:1px solid {u.ACCENT};}}"
        )

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(line_color(), 1))
        p.setBrush(panel_fill())
        if _radius() > 0:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.drawRoundedRect(r, _radius(), _radius())
        else:
            p.drawRect(r)
        p.end()


class BlockMeter(QWidget):
    """A segmented meter: ``segments`` cells, the first ``value`` share lit.
    ``interactive`` meters emit ``picked(frac)`` on click / drag."""

    picked = Signal(float)

    def __init__(
        self,
        value: float = 0.0,
        segments: int = 32,
        *,
        fill: Callable[[], str] | None = None,
        interactive: bool = False,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._value = value
        self.segments = max(1, segments)
        self._fill = fill or (lambda: u.ACCENT)
        self.interactive = interactive
        self.setFixedHeight(10)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        if interactive:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def value(self) -> float:
        return self._value

    def setValue(self, v: float) -> None:  # noqa: N802
        v = min(1.0, max(0.0, float(v)))
        lit_before = round(self._value * self.segments)
        self._value = v
        # Repaint only when a cell changes — a position tick shouldn't.
        if round(v * self.segments) != lit_before:
            self.update()

    def _pick(self, x: int) -> None:
        if self.interactive and self.width() > 0:
            self.picked.emit(min(1.0, max(0.0, x / self.width())))

    def mousePressEvent(self, e):  # noqa: N802
        self._pick(int(e.position().x()))

    def mouseMoveEvent(self, e):  # noqa: N802
        if e.buttons() & Qt.MouseButton.LeftButton:
            self._pick(int(e.position().x()))

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        gap = 2
        w = self.width()
        cell = (w - (self.segments - 1) * gap) / self.segments
        lit = round(self._value * self.segments)
        fill = _qc(self._fill())
        track = line_color()
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(self.segments):
            p.setBrush(fill if i < lit else track)
            p.drawRect(QRectF(i * (cell + gap), 0, cell, self.height()))
        p.end()


class _FollowVisibility(QObject):
    """Keeps a block shown / hidden with the pane inside it (a page that
    hides a pane for a narrow layout must take the block with it)."""

    def __init__(self, block: QWidget, pane: QWidget):
        super().__init__(block)
        self.block = block
        pane.installEventFilter(self)

    def eventFilter(self, obj, event):  # noqa: N802
        # Only while the pane still lives in this block's window: a pane
        # that floated away (jellytoast/blocks.py) shows in its own window
        # and must not drag the empty frame back on screen.
        if obj.window() is not self.block.window():
            return False
        # Only the pane's OWN hide / show (isHidden: the explicit flag). A
        # page going off screen hides the pane along with it; mirroring that
        # would hide the block explicitly, and the pane — a child of a hidden
        # block — would never get the show that brings it back.
        if event.type() in (QEvent.Type.Hide, QEvent.Type.HideToParent):
            if obj.isHidden():
                self.block.setVisible(False)
        elif event.type() in (QEvent.Type.Show, QEvent.Type.ShowToParent):
            if not obj.isHidden():
                self.block.setVisible(True)
        return False


def wrap_in_block(pane: QWidget, title: str, *, margins: tuple[int, int, int, int] = (8, 18, 8, 8)) -> TitledPanel:
    """A pane the page already built, inside a titled block that follows
    the pane's visibility. The caller swaps the block into the layout."""
    block = TitledPanel(title)
    block.body.setContentsMargins(*margins)
    block.body.addWidget(pane)
    _FollowVisibility(block, pane)
    return block


class BlockSlider(u.ScrubbableSlider):
    """A QSlider that paints as a block meter: the transport bar's seek and
    volume keep every slider behaviour (click to jump, drag, the
    sliderPressed / sliderReleased gate) and only change their face."""

    def __init__(self, *args, segments: int = 48, fill: Callable[[], str] | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.segments = max(1, segments)
        self._fill = fill or (lambda: u.ACCENT)
        self.setFixedHeight(12)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        span = max(1, self.maximum() - self.minimum())
        frac = (self.sliderPosition() - self.minimum()) / span
        gap = 2
        cell = (self.width() - (self.segments - 1) * gap) / self.segments
        lit = round(frac * self.segments)
        fill, track = _qc(self._fill()), line_color()
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(self.segments):
            p.setBrush(fill if i < lit else track)
            p.drawRect(QRectF(i * (cell + gap), 1, cell, self.height() - 2))
        p.end()


class TransportRow(QWidget):
    """Shuffle · prev · play/pause (accent, 2×) · next · repeat."""

    shuffle_clicked = Signal()
    previous = Signal()
    play_pause = Signal()
    next = Signal()
    repeat_clicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.shuffle = SquareButton(icon_name="shuffle", ghost=True)
        self.prev = SquareButton(icon_name="prev")
        self.play = SquareButton(icon_name="pause", filled=True)
        self.nxt = SquareButton(icon_name="next")
        self.repeat = SquareButton(icon_name="repeat", ghost=True)
        for b, stretch in ((self.shuffle, 1), (self.prev, 1), (self.play, 2), (self.nxt, 1), (self.repeat, 1)):
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            lay.addWidget(b, stretch)
        self.shuffle.clicked.connect(self.shuffle_clicked)
        self.prev.clicked.connect(self.previous)
        self.play.clicked.connect(self.play_pause)
        self.nxt.clicked.connect(self.next)
        self.repeat.clicked.connect(self.repeat_clicked)

    def setPlaying(self, playing: bool) -> None:  # noqa: N802
        self.play._icon_name = "pause" if playing else "play"
        self.play.restyle()


class StatusStrip(QWidget):
    """``NOR`` · ``PLAY`` · breadcrumb … right readout."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.mode = "NOR"
        self.playback = ""
        self.crumb = ""
        self.readout = ""
        self.setFixedHeight(24)
        self.setFont(dt.font(dt.TYPE_CAPTION))

    def set(self, *, mode: str | None = None, playback: str | None = None,
            crumb: str | None = None, readout: str | None = None) -> None:
        if mode is not None:
            self.mode = mode
        if playback is not None:
            self.playback = playback
        if crumb is not None:
            self.crumb = crumb
        if readout is not None:
            self.readout = readout
        self.update()

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(line_color(), 1))
        p.setBrush(panel_fill())
        p.drawRect(r)
        fm = QFontMetrics(self.font())
        x = 1
        h = self.height() - 2
        p.setPen(Qt.PenStyle.NoPen)
        if self.mode:
            w = fm.horizontalAdvance(self.mode) + 20
            p.setBrush(_qc(u.ACCENT))
            p.drawRect(QRect(x, 1, w, h))
            p.setPen(_qc(SquareButton._on_accent()))
            p.drawText(QRect(x, 1, w, h), Qt.AlignmentFlag.AlignCenter, self.mode)
            p.setPen(Qt.PenStyle.NoPen)
            x += w
        if self.playback:
            w = fm.horizontalAdvance(self.playback) + 20
            sec = _qc(u.SECOND)
            wash = QColor(sec)
            wash.setAlphaF(0.22)
            p.setBrush(wash)
            p.drawRect(QRect(x, 1, w, h))
            p.setPen(sec)
            p.drawText(QRect(x, 1, w, h), Qt.AlignmentFlag.AlignCenter, self.playback)
            p.setPen(Qt.PenStyle.NoPen)
            x += w
        p.setPen(_qc(u.TEXT_DIM))
        if self.crumb:
            p.drawText(QRect(x + 12, 1, self.width() - x - 24, h), Qt.AlignmentFlag.AlignVCenter, self.crumb)
        if self.readout:
            p.drawText(
                QRect(0, 1, self.width() - 12, h),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                self.readout,
            )
        p.end()


class FetchBlock(QWidget):
    """key : value facts in two columns, keys in the second accent."""

    def __init__(self, rows: Iterable[tuple[str, str]] = (), parent: QWidget | None = None):
        super().__init__(parent)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(10)
        self._grid.setVerticalSpacing(2)
        self._labels: list[tuple[QLabel, QLabel]] = []
        self.setRows(rows)

    def setRows(self, rows: Iterable[tuple[str, str]]) -> None:  # noqa: N802
        while self._grid.count():
            item = self._grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._labels.clear()
        for i, (k, v) in enumerate(rows):
            kl = QLabel(k)
            vl = QLabel(v)
            for lab in (kl, vl):
                lab.setFont(dt.font(dt.TYPE_CAPTION))
            self._grid.addWidget(kl, i, 0)
            self._grid.addWidget(vl, i, 1)
            self._labels.append((kl, vl))
        self._grid.setColumnStretch(1, 1)
        self.restyle()

    def restyle(self) -> None:
        for kl, vl in self._labels:
            kl.setStyleSheet(f"color:{u.SECOND};background:transparent;")
            vl.setStyleSheet(f"color:{u.TEXT};background:transparent;")


class CavaBars(QWidget):
    """Block bars from levels (0..1): dim ink, second accent, accent by height.
    The live feed comes from ``visualizer.py``'s bands (phase 2)."""

    def __init__(self, levels: Iterable[float] = (), parent: QWidget | None = None):
        super().__init__(parent)
        self.levels = list(levels)
        self.gap = 3
        self.setMinimumHeight(32)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def setLevels(self, levels: Iterable[float]) -> None:  # noqa: N802
        self.levels = list(levels)
        self.update()

    def paintEvent(self, event):  # noqa: N802
        if not self.levels:
            return
        p = QPainter(self)
        p.setPen(Qt.PenStyle.NoPen)
        n = len(self.levels)
        cell = (self.width() - (n - 1) * self.gap) / n
        low, mid, high = _qc(u.TEXT_DIM), _qc(u.SECOND), _qc(u.ACCENT)
        for i, lv in enumerate(self.levels):
            lv = min(1.0, max(0.0, float(lv)))
            h = max(2, round(lv * self.height()))
            p.setBrush(high if lv > 0.7 else mid if lv > 0.4 else low)
            p.drawRect(QRectF(i * (cell + self.gap), self.height() - h, cell, h))
        p.end()
