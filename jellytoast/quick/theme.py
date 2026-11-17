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


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    """``a`` moved ``t`` of the way to ``b`` (both opaque)."""
    return QColor.fromRgbF(
        a.redF() + (b.redF() - a.redF()) * t,
        a.greenF() + (b.greenF() - a.greenF()) * t,
        a.blueF() + (b.blueF() - a.blueF()) * t,
    )


def system_roles(pal) -> dict[str, QColor]:
    """The system look (jellytoast.look): a platform ``QPalette`` mapped onto
    the theme's roles. The ground, text and accent are the palette's own
    (Window, WindowText, Highlight — Accent where Qt has it — and Link for
    the second accent); the steps between them (panels, lines, dim and faint
    text) are mixed from the ground and the text, so they hold on any
    palette, light or dark. Dim text is a solid colour at 4.5:1 or better."""
    from PySide6.QtGui import QPalette

    from jellytoast.theme_presets import FAINT_MIN_CONTRAST, contrast_ratio, lift_to_contrast

    role = QPalette.ColorRole
    bg = QColor(pal.color(role.Window))
    bg.setAlphaF(1.0)
    text = _over(QColor(pal.color(role.WindowText)), bg)
    if contrast_ratio(text.name(), bg.name()) < 4.5:
        # a palette whose text doesn't read on its own window: plain ink
        text = max((QColor("#111111"), QColor("#ffffff")), key=lambda c: contrast_ratio(c.name(), bg.name()))
    accent = _over(QColor(pal.color(role.Highlight)), bg)
    on_accent = _over(QColor(pal.color(role.HighlightedText)), accent)
    if contrast_ratio(on_accent.name(), accent.name()) < 4.5:
        # a palette whose selected-text colour doesn't read on its highlight
        black, white = QColor("#111111"), QColor("#ffffff")
        on_accent = max((black, white), key=lambda c: contrast_ratio(c.name(), accent.name()))
    second = _over(QColor(pal.color(role.Link)), bg)

    def lifted(c: QColor) -> QColor:
        return QColor(lift_to_contrast(c.name(), text.name(), (bg.name(),), FAINT_MIN_CONTRAST))

    return {
        "background": bg,
        "text": text,
        "textDim": lifted(_mix(bg, text, 0.7)),
        "textFaint": lifted(_mix(bg, text, 0.45)),
        "accent": accent,
        "onAccent": on_accent,
        "second": second,
        "groove": _mix(bg, text, 0.2),
        "panel": _mix(bg, text, 0.05),
        "line": _mix(bg, text, 0.2),
        "surface": _mix(bg, text, 0.06),
        "raised": _mix(bg, text, 0.12),
    }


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


def _memo(fn, role: str = ""):
    """A colour getter computed once per theme: QML reads these per item
    (theme.line, theme.background, …), and each read re-derived the colour
    from the token tables — ~4% of the phone's UI thread while scrolling
    (2026-11-11). Cleared on `changed` (every theme change emits it).
    ``role`` names the colour's entry in :func:`system_roles`: under the
    system look that is the answer, not the app's own tokens."""
    key = fn.__name__ if fn.__name__ != "<lambda>" else id(fn)

    def get(self):
        memo = self._memo
        if key not in memo:
            memo[key] = self._system()[role] if role and _look.system() else fn(self)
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
        if _look.system():
            # The system look follows the platform: a new system palette
            # (a colour scheme change, light ↔ dark) re-reads every colour.
            from PySide6.QtGui import QGuiApplication

            app = QGuiApplication.instance()
            if app is not None:
                app.paletteChanged.connect(lambda *_: self.changed.emit())

    def _system(self) -> dict:
        """The platform palette as theme roles (the system look), once per
        theme change."""
        memo = self._memo
        if "_system" not in memo:
            from PySide6.QtGui import QGuiApplication

            memo["_system"] = system_roles(QGuiApplication.palette())
        return memo["_system"]

    def _bg(self) -> QColor:
        if _look.system():
            return self._system()["background"]
        r, g, b, _a = _u.body_color_tuple("main")
        return QColor(r, g, b)  # opaque on a phone

    def _text_faint(self) -> QColor:
        """The faint text role, solid and readable: the token laid over the
        ground, then moved toward the text colour until it reaches 4.5:1
        there. Presets already ship it that way; the built-in themes and
        imported palettes keep a translucent token, which gave a different
        colour on every fill and failed the ratio."""
        from jellytoast.theme_presets import FAINT_MIN_CONTRAST, lift_to_contrast

        bg = self._bg()
        faint = _over(_qcolor(_u.TEXT_FAINT), bg)
        text = _over(_qcolor(_u.TEXT), bg)
        return QColor(
            lift_to_contrast(
                faint.name(), text.name(), (bg.name(),), FAINT_MIN_CONTRAST
            )
        )

    def _on_accent(self) -> QColor:
        """Text / icon colour that reads on an accent fill."""
        if _look.system():
            return self._system()["onAccent"]
        c = _qcolor(_u.ACCENT)
        lum = 0.2126 * c.redF() + 0.7152 * c.greenF() + 0.0722 * c.blueF()
        return QColor("#111111") if lum > 0.6 else QColor("#ffffff")

    background = Property(QColor, _memo(_bg), notify=changed)
    text = Property(QColor, _memo(lambda self: _qcolor(_u.TEXT), "text"), notify=changed)
    textDim = Property(QColor, _memo(lambda self: _qcolor(_u.TEXT_DIM), "textDim"), notify=changed)
    textFaint = Property(QColor, _memo(_text_faint, "textFaint"), notify=changed)
    accent = Property(QColor, _memo(lambda self: _qcolor(_u.ACCENT), "accent"), notify=changed)
    onAccent = Property(QColor, _memo(_on_accent), notify=changed)
    groove = Property(QColor, _memo(lambda self: _qcolor(_u.SLIDER_GROOVE), "groove"), notify=changed)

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
    second = Property(QColor, _memo(lambda self: _qcolor(_u.SECOND), "second"), notify=changed)
    panel = Property(QColor, _memo(lambda self: _over(_qcolor(_u.BG_CARD), self._bg()), "panel"), notify=changed)
    def _line(self) -> QColor:
        """The block border. The terminal look's joined blocks are the only
        structure on a phone screen, so it runs one step brighter there
        (august, 2026-11-11: the boxes vanished at the screen's edges)."""
        c = _qcolor(_u.BORDER)
        if _look.terminal():
            c.setAlphaF(min(1.0, c.alphaF() * 1.75))
        return _over(c, self._bg())

    line = Property(QColor, _memo(_line, "line"), notify=changed)
    terminal = Property(bool, lambda self: _look.terminal(), constant=True)
    # "terminal" | "classic" | "system" (jellytoast.look): what this process
    # runs. `system` is the classic layout in the platform's colours and font.
    look = Property(str, lambda self: _look.name(), constant=True)
    system = Property(bool, lambda self: _look.system(), constant=True)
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

    surface = Property(QColor, _memo(_surface, "surface"), notify=changed)
    raised = Property(QColor, _memo(_raised, "raised"), notify=changed)
    scrollDeceleration = Property(
        float, lambda self: _env_num("JT_SCROLL_DECEL", SCROLL_DECELERATION), constant=True
    )
    scrollMaxVelocity = Property(
        float, lambda self: _env_num("JT_SCROLL_MAXV", SCROLL_MAX_VELOCITY), constant=True
    )
