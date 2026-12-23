"""The desktop kit for the terminal look (docs/redesign/PLAN.md §3): the
painted widgets QSS can't express — a title set into a border, a segmented
meter, a prompt line, a badge strip. Each reads the live theme tokens from
``ui_helpers`` on every paint, so a theme change re-stamps them for free.

Every part has a QML twin in ``jellytoast/quick/qml`` with the same name
and the same knobs.
"""

from __future__ import annotations

from typing import Callable, Iterable

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QPainter, QPen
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
from jellytoast.glyphs import GLYPHS, glyph  # noqa: F401 — re-exported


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


def _glass() -> "tuple | None":
    """The dialog body tint when a frosted theme rides real blur, else None
    (solid themes and no-blur fallbacks keep opaque blocks)."""
    try:
        from jellytoast import blur
        from jellytoast.theme import get_active_theme

        t = get_active_theme()
        if t.blur and blur.status() is blur.BlurStatus.ACTIVE:
            return u.body_color_tuple("dialog")
    except Exception:
        pass
    return None


def panel_fill() -> QColor:
    """A block's fill. On real glass it is the settings dialog's tint,
    translucent, so the blur reaches through each block (the same material
    as the settings dialog); otherwise the card tone over the window ground,
    opaque."""
    g = _glass()
    if g is not None:
        return QColor(*g)
    return _over(_qc(u.BG_CARD), _qc(u.BG))


def line_color() -> QColor:
    return _over(_qc(u.BORDER), _qc(u.BG))


def track_color() -> QColor:
    """The part of a meter still to come: the line colour, a step further
    from the ground (``lighter`` alone turned it white on a light theme)."""
    line = line_color()
    return line.darker(140) if _qc(u.BG).lightness() > 127 else line.lighter(140)


def bezel_color() -> QColor:
    """A block's frame line: on glass, a light edge brighter than the block
    it encloses (white on dark themes, black on light), so the bezel stands
    out from the fill."""
    g = _glass()
    if g is not None:
        light = (g[0] + g[1] + g[2]) / 3 > 128
        return QColor(0, 0, 0, 90) if light else QColor(255, 255, 255, 70)
    return line_color()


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
        self._flat = False
        self._joined = False
        self.setObjectName("jtBlock")
        self.setStyleSheet("QFrame#jtBlock { background: transparent; border: 0; }")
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
        self.body.setContentsMargins(dt.SPACE_MD, dt.SPACE_LG + 2 if title else dt.SPACE_MD, dt.SPACE_MD, dt.SPACE_MD)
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

    def setFlat(self, flat: bool) -> None:  # noqa: N802 — Qt naming
        """Paint nothing: the children are the only layer (Now Playing's
        modules are blocks of their own, so the page needs no frame)."""
        if flat != self._flat:
            self._flat = flat
            self.update()

    def setJoined(self, joined: bool = True) -> None:  # noqa: N802 — Qt naming
        """This block touches its neighbours and shares one hairline with
        each (see ``paintEvent``) instead of drawing a whole outline."""
        if joined != self._joined:
            self._joined = joined
            self.update()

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
        if self._flat:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, _radius() > 0)
        fill = panel_fill()
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self._joined:
            # Touching blocks would double a full outline, so each one draws
            # its right and bottom edges, plus the left and top only where
            # the window ends and no neighbour draws them.
            p.fillRect(self.rect(), fill)
            line = bezel_color()
            w, h = self.width(), self.height()
            p.fillRect(QRect(w - 1, 0, 1, h), line)
            p.fillRect(QRect(0, h - 1, w - 1, 1), line)
            at = self.mapTo(self.window(), QPoint(0, 0))
            if at.x() == 0:
                p.fillRect(QRect(0, 0, 1, h - 1), line)
            if at.y() == 0:
                p.fillRect(QRect(1 if at.x() == 0 else 0, 0, w - 1, 1), line)
            p.end()
            return
        p.setPen(QPen(bezel_color(), 1))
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


def stamp(btn: QPushButton, name: str, *, accent: bool = False, size: int = 18) -> None:
    """Give ``btn`` icon ``name``: the app's icon off the look, its glyph
    in characters on it (``accent`` lights it in the accent colour). Every
    place that sets an icon on a control goes through here, so a live
    theme change re-stamps the same way."""
    from jellytoast import look

    btn.setProperty("_jt_icon", name)
    btn.setProperty("_jt_accent", accent)
    if not look.terminal():
        btn.setIcon(icons.accent_icon(name) if accent else icons.icon(name))
        return
    btn.setIcon(QIcon())
    btn.setText(glyph(name))
    btn.setFont(dt.font(dt.TYPE_BODY))
    fg = u.ACCENT if accent else u.TEXT
    # Sitting on a cover: a strip behind the characters keeps them readable.
    bg = u.overlay_disc_colors()[0] if isinstance(btn, u.CoverOverlayButton) else "transparent"
    btn.setStyleSheet(
        f"QPushButton{{background:{bg};color:{fg};border:1px solid transparent;"
        f"border-radius:0;padding:0 4px;}}"
        f"QPushButton:hover{{color:{u.ACCENT};}}"
        f"QPushButton:pressed{{background:{u.WASH_PRESSED};}}"
        f"QPushButton:focus{{border:1px solid {u.ACCENT};}}"
        f"QPushButton:checked{{color:{u.ACCENT};}}"
    )


class SquareButton(QPushButton):
    """The kit's button: square, bordered; ``filled`` = the accent tier,
    ``ghost`` = no border. 32 px tall on the desktop. Under the terminal
    look it is text in the one button spelling — ``[ > play ]`` — no border,
    the filled tier in the accent. ``bracket=False`` leaves the words bare
    (the transport row's ``rnd |< > >| rpt``, PLAN.md §6h)."""

    def __init__(
        self,
        text: str = "",
        icon_name: str = "",
        *,
        filled: bool = False,
        ghost: bool = False,
        bracket: bool = True,
        parent: QWidget | None = None,
    ):
        super().__init__(text, parent)
        self._icon_name = icon_name
        self.bracket = bracket
        self.filled = filled
        self.ghost = ghost
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setMinimumHeight(dt.BTN_PRIMARY.height_px)
        self.setFont(dt.font(dt.TYPE_BODY))
        self.restyle()

    def restyle(self) -> None:
        from jellytoast import look

        if look.terminal():
            self._restyle_ascii()
            return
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

    def _restyle_ascii(self) -> None:
        self.setIcon(QIcon())
        label = self._label if hasattr(self, "_label") else self.text()
        self._label = label
        inner = glyph(self._icon_name) if self._icon_name else label
        if self._icon_name and label:
            inner = f"{glyph(self._icon_name)} {label}"
        QPushButton.setText(self, f"[ {inner} ]" if self.bracket and inner else inner)
        fg = u.ACCENT if self.filled else (u.TEXT_DIM if self.ghost else u.TEXT)
        weight = "font-weight:600;" if self.filled else ""
        self.setStyleSheet(
            f"QPushButton{{background:transparent;color:{fg};border:1px solid transparent;"
            f"border-radius:0;padding:0 4px;{weight}}}"
            f"QPushButton:hover{{color:{u.ACCENT};}}"
            f"QPushButton:pressed{{background:{u.WASH_PRESSED};}}"
            f"QPushButton:focus{{border:1px solid {u.ACCENT};}}"
        )

    def setText(self, text: str) -> None:  # noqa: N802
        self._label = text
        super().setText(text)
        from jellytoast import look

        if look.terminal():
            self._restyle_ascii()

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
        p.setPen(QPen(bezel_color(), 1))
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
        self.setFixedHeight(16)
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
        if paint_char_meter(p, self.rect(), self._value, self._fill()):
            p.end()
            return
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


MeterChars = tuple[str, str, str]
METER_CHARS: MeterChars = ("x", ">", "·")  # played, head, to come


def paint_block_window(w: QWidget, titlebar: QWidget | None = None) -> None:
    """A top-level window (dialog, picker) in the terminal look: a joined
    block — square, the panel fill, a 1 px bezel, and a line under its
    title bar when it has one. Call from ``paintEvent``."""
    p = QPainter(w)
    try:
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.fillRect(w.rect(), panel_fill())
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        line = bezel_color()
        ww, hh = w.width(), w.height()
        for r in (QRect(0, 0, ww, 1), QRect(0, hh - 1, ww, 1), QRect(0, 0, 1, hh), QRect(ww - 1, 0, 1, hh)):
            p.fillRect(r, line)
        if titlebar is not None and titlebar.isVisible():
            y = titlebar.mapTo(w, QPoint(0, titlebar.height())).y()
            p.fillRect(QRect(0, y, ww, 1), line)
    finally:
        p.end()


def chrome_case(text: str) -> str:
    """The terminal look writes its own words (labels, kickers, status
    lines) in lowercase (august, 2026-11-08); Classic keeps the text as
    given. Music names and other content never go through this."""
    from jellytoast import look

    return text.lower() if look.terminal() else text


def paint_char_meter(p: QPainter, rect: QRect, value: float, fill_css: str) -> bool:
    """The terminal look's meter: a run of ``x`` for what's played, ``>``
    at the head, ``·`` for what's left, one character per cell. False off
    the look (the caller paints its blocks)."""
    from jellytoast import look

    if not look.terminal():
        return False
    font = dt.font(dt.TYPE_BODY)
    p.setFont(font)
    fm = QFontMetrics(font)
    adv = max(1, fm.horizontalAdvance(METER_CHARS[2]))
    n = max(1, rect.width() // adv)
    v = min(1.0, max(0.0, float(value)))
    lit = round(v * n)
    done, head, rest = METER_CHARS
    text_done = done * max(0, lit - 1) + (head if lit > 0 else "")
    text_rest = rest * (n - lit)
    flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    p.setPen(_qc(fill_css))
    p.drawText(rect, flags, text_done)
    p.setPen(track_color())
    p.drawText(QRect(rect.x() + lit * adv, rect.y(), rect.width() - lit * adv, rect.height()), flags, text_rest)
    return True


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
        self.setFixedHeight(16)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        span = max(1, self.maximum() - self.minimum())
        frac = (self.sliderPosition() - self.minimum()) / span
        if paint_char_meter(p, self.rect(), frac, self._fill()):
            p.end()
            return
        gap = 2
        cell = (self.width() - (self.segments - 1) * gap) / self.segments
        lit = round(frac * self.segments)
        fill, track = _qc(self._fill()), line_color()
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(self.segments):
            p.setBrush(fill if i < lit else track)
            p.drawRect(QRectF(i * (cell + gap), 1, cell, self.height() - 2))
        p.end()


class VCharSlider(u.ScrubbableSlider):
    """The volume popup's slider in characters: a column of ``x`` (level),
    ``+`` at the head and ``·`` above it, one character per row. Same slider
    underneath (click to jump, drag, wheel); only its face changes."""

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        font = dt.font(dt.TYPE_TINY)
        p.setFont(font)
        fm = QFontMetrics(font)
        rows = max(2, self.height() // max(1, fm.height()))
        span = max(1, self.maximum() - self.minimum())
        frac = (self.sliderPosition() - self.minimum()) / span
        lit = round(frac * rows)
        live = self.isEnabled()
        on = _qc(u.ACCENT if live else u.TEXT_FAINT)
        off = track_color()
        rh = self.height() / rows
        flags = Qt.AlignmentFlag.AlignCenter
        for i in range(rows):  # i = 0 is the bottom row
            y = self.height() - (i + 1) * rh
            r = QRectF(0, y, self.width(), rh).toRect()
            if i < lit:
                p.setPen(on)
                p.drawText(r, flags, "+" if i == lit - 1 and lit < rows else "x")
            else:
                p.setPen(off)
                p.drawText(r, flags, "\u00b7")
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
        self.shuffle = SquareButton(icon_name="shuffle", ghost=True, bracket=False)
        self.prev = SquareButton(icon_name="prev", bracket=False)
        self.play = SquareButton(icon_name="pause", filled=True, bracket=False)
        self.nxt = SquareButton(icon_name="next", bracket=False)
        self.repeat = SquareButton(icon_name="repeat", ghost=True, bracket=False)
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
        p.setPen(QPen(bezel_color(), 1))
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


class CavaView(QWidget):
    """The Now Playing *cava* module: ``CavaBars`` fed by the player's
    FFT bands (``PlayerBus.visualizer_bands_changed``). The engine — an
    in-process decode of the stream, ~12 %/core — runs only while the view
    is on screen, so a hidden or floated-then-closed block costs nothing."""

    # The FFT is too coarse for the lowest bands at 50 Hz: bands 0 and 2
    # hold no bin at 44.1/48 kHz and sit at zero forever. Don't draw them.
    _KEEP = tuple(i for i in range(32) if i not in (0, 2))

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.bars = CavaBars([0.0] * len(self._KEEP))
        self.bars.gap = 2
        lay.addWidget(self.bars)
        self._engine = None
        self._shown: list[float] = [0.0] * len(self._KEEP)
        from jellytoast.player_state import PlayerBus

        PlayerBus.get().visualizer_bands_changed.connect(self._on_bands)

    def _on_bands(self, bands) -> None:
        if not bands or not self.isVisible():
            return
        raw = [min(1.0, max(0.0, float(bands[i]))) if i < len(bands) else 0.0 for i in self._KEEP]
        # Eased rise, slow fall: alive but calm (50 Hz feed, so these are
        # per-20 ms steps).
        self._shown = [
            s + (r - s) * 0.35 if r > s else s + (r - s) * 0.06
            for r, s in zip(raw, self._shown, strict=True)
        ]
        self.bars.setLevels(self._shown)

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        if self._engine is None:
            try:
                from jellytoast.visualizer import VisualizerEngine

                self._engine = VisualizerEngine(parent=self)
            except Exception:
                self._engine = False  # no audio tap here (tests, no numpy)
        if self._engine:
            self._engine.start()

    def hideEvent(self, e):  # noqa: N802
        super().hideEvent(e)
        if self._engine:
            self._engine.stop()
            self._shown = [0.0] * len(self._shown)
            self.bars.setLevels(self._shown)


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
