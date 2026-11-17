"""The active jellytoast theme as properties QML binds to (re-read live on
``PlayerBus.theme_changed``)."""

from __future__ import annotations

from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtGui import QColor

from jellytoast import look as _look
from jellytoast import ui_helpers as _u
from jellytoast.glyphs import GLYPHS as _GLYPHS
from jellytoast.player_state import PlayerBus


def _qcolor(css: str) -> QColor:
    """QML wants a colour, our tokens are CSS strings (``#rrggbb`` or
    ``rgba(r, g, b, a)``)."""
    r, g, b, a = _u._parse_qss_color(css)
    c = QColor(r, g, b)
    c.setAlphaF(a)
    return c


def _with_alpha(c: QColor, a: float) -> QColor:
    c = QColor(c)
    c.setAlphaF(a)
    return c


def _over(top: QColor, bottom: QColor) -> QColor:
    """``top`` composited over an opaque ``bottom``."""
    a = top.alphaF()
    return QColor.fromRgbF(
        top.redF() * a + bottom.redF() * (1 - a),
        top.greenF() * a + bottom.greenF() * (1 - a),
        top.blueF() * a + bottom.blueF() * (1 - a),
    )


def _env_num(name: str, default: float) -> float:
    import os

    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        return default


# Scroll feel, shared by every list (logical px). Lower deceleration = a
# longer glide after a flick; max velocity caps a hard fling. Override with
# JT_SCROLL_DECEL / JT_SCROLL_MAXV to experiment without editing QML.
SCROLL_DECELERATION = 1400.0
SCROLL_MAX_VELOCITY = 7000.0


def _memo(fn):
    """A colour getter computed once per theme: QML reads these per item
    (theme.line, theme.background, …), and each read re-derived the colour
    from the token tables — ~4% of the phone's UI thread while scrolling
    (2026-11-11). Cleared on `changed` (every theme change emits it)."""
    key = fn.__name__ if fn.__name__ != "<lambda>" else id(fn)

    def get(self):
        memo = self._memo
        if key not in memo:
            memo[key] = fn(self)
        return memo[key]

    return get


class Theme(QObject):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._memo: dict = {}
        # Cleared FIRST (slots run in connection order), before QML re-reads.
        self.changed.connect(self._memo.clear)
        PlayerBus.get().theme_changed.connect(self.changed)

    def _bg(self) -> QColor:
        r, g, b, _a = _u.body_color_tuple("main")
        return QColor(r, g, b)  # opaque on a phone

    def _on_accent(self) -> QColor:
        """Text / icon colour that reads on an accent fill."""
        c = _qcolor(_u.ACCENT)
        lum = 0.2126 * c.redF() + 0.7152 * c.greenF() + 0.0722 * c.blueF()
        return QColor("#111111") if lum > 0.6 else QColor("#ffffff")

    background = Property(QColor, _memo(_bg), notify=changed)
    text = Property(QColor, _memo(lambda self: _qcolor(_u.TEXT)), notify=changed)
    textDim = Property(QColor, _memo(lambda self: _qcolor(_u.TEXT_DIM)), notify=changed)
    textFaint = Property(QColor, _memo(lambda self: _qcolor(_u.TEXT_FAINT)), notify=changed)
    accent = Property(QColor, _memo(lambda self: _qcolor(_u.ACCENT)), notify=changed)
    onAccent = Property(QColor, _memo(_on_accent), notify=changed)
    groove = Property(QColor, _memo(lambda self: _qcolor(_u.SLIDER_GROOVE)), notify=changed)

    def _on_danger(self) -> QColor:
        c = _qcolor(_u.ERROR_FG)
        lum = 0.2126 * c.redF() + 0.7152 * c.greenF() + 0.0722 * c.blueF()
        return QColor("#111111") if lum > 0.45 else QColor("#ffffff")

    # Errors and destructive actions (the theme's base08), and the ink on a
    # danger fill (the swipe-to-remove strip).
    danger = Property(QColor, _memo(lambda self: _qcolor(_u.ERROR_FG)), notify=changed)
    onDanger = Property(QColor, _memo(_on_danger), notify=changed)

    # ── The terminal look (docs/redesign/PLAN.md) ──
    # `second` is the cooler accent (fetch keys, PLAY badge); `panel` is a
    # block's fill (one step above the ground); `line` its 1 px border.
    second = Property(QColor, _memo(lambda self: _qcolor(_u.SECOND)), notify=changed)
    panel = Property(QColor, _memo(lambda self: _over(_qcolor(_u.BG_CARD), self._bg())), notify=changed)
    def _line(self) -> QColor:
        """The block border. The terminal look's joined blocks are the only
        structure on a phone screen, so it runs one step brighter there
        (august, 2026-11-11: the boxes vanished at the screen's edges)."""
        c = _qcolor(_u.BORDER)
        if _look.terminal():
            c.setAlphaF(min(1.0, c.alphaF() * 1.75))
        return _over(c, self._bg())

    line = Property(QColor, _memo(_line), notify=changed)
    terminal = Property(bool, lambda self: _look.terminal(), constant=True)
    # Corner radius for the classic parts; the terminal look is square.
    radius = Property(int, lambda self: 0 if _look.terminal() else 12, constant=True)
    # Classic look: one type scale, phone values (desktop's design_tokens
    # scale, one step up): display 28 · title 22 · heading 18 · body 14 ·
    # caption 13 · label 12. The terminal look has TWO sizes only — text (14)
    # and small (12); hierarchy comes from weight and colour, not size.
    sizeDisplay = Property(int, lambda self: 14 if _look.terminal() else 28, constant=True)
    sizeTitle = Property(int, lambda self: 14 if _look.terminal() else 22, constant=True)
    sizeHeading = Property(int, lambda self: 14 if _look.terminal() else 18, constant=True)
    sizeBody = Property(int, lambda self: 14, constant=True)
    glyphs = Property("QVariantMap", lambda self: _GLYPHS, constant=True)
    sizeCaption = Property(int, lambda self: 12 if _look.terminal() else 13, constant=True)
    sizeLabel = Property(int, lambda self: 12, constant=True)

    @Slot(int, result=int)
    def px(self, n: int) -> int:
        """A literal font size, snapped to the terminal look's two sizes
        (>= 13 → text, below → small); unchanged in the classic look."""
        if not _look.terminal():
            return n
        return 14 if n >= 13 else 12
    def _surface(self) -> QColor:
        """Sheets / placeholders: the popup fill laid over the background —
        always opaque (some themes' fill is translucent glass, which let
        Now Playing show through a sheet)."""
        return _over(_qcolor(_u.POPUP_OPAQUE_FILL), self._bg())

    def _raised(self) -> QColor:
        """A card on a sheet: the surface, a touch toward the text colour."""
        return _over(_with_alpha(_qcolor(_u.TEXT), 0.07), self._surface())

    surface = Property(QColor, _memo(_surface), notify=changed)
    raised = Property(QColor, _memo(_raised), notify=changed)
    scrollDeceleration = Property(
        float, lambda self: _env_num("JT_SCROLL_DECEL", SCROLL_DECELERATION), constant=True
    )
    scrollMaxVelocity = Property(
        float, lambda self: _env_num("JT_SCROLL_MAXV", SCROLL_MAX_VELOCITY), constant=True
    )
