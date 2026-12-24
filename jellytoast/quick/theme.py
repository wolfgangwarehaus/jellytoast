"""The active jellytoast theme as properties QML binds to (re-read live on
``PlayerBus.theme_changed``)."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtGui import QColor

from jellytoast import look as _look
from jellytoast import ui_helpers as _u
from jellytoast.glyphs import GLYPHS as _GLYPHS
from jellytoast.glyphs import NERD as _NERD
from jellytoast.glyphs import NERD_FAMILIES as _NERD_FAMILIES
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


def _memo(fn, role: str = "", phone: str = ""):
    """A colour getter computed once per theme: QML reads these per item
    (theme.line, theme.background, …), and each read re-derived the colour
    from the token tables — ~4% of the phone's UI thread while scrolling
    (2026-11-11). Cleared on `changed` (every theme change emits it).
    ``role`` names the colour's entry in :func:`system_roles`: under the
    system look that is the answer, not the app's own tokens. ``phone``
    names the phone theme's role (jellytoast.look_follow): while jellytoast
    follows the phone's theme, the theme's own colour for it is the answer."""
    key = fn.__name__ if fn.__name__ != "<lambda>" else id(fn)

    def get(self):
        memo = self._memo
        if key not in memo:
            if role and _look.system():
                memo[key] = self._system()[role]
            elif phone and phone in self._phone()["roles"]:
                memo[key] = QColor(self._phone()["roles"][phone])
            else:
                memo[key] = fn(self)
        return memo[key]

    return get


@lru_cache(maxsize=1)
def _back_swipe() -> bool:
    from jellytoast import look_follow

    return look_follow.back_swipe()


class Theme(QObject):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._memo: dict = {}
        # Cleared FIRST (slots run in connection order), before QML re-reads.
        self.changed.connect(self._memo.clear)
        PlayerBus.get().theme_changed.connect(self.changed)
        # The phone's theme can bring a font (jellytoast.look_follow). A
        # bound method: the connection goes with this object (the engine's).
        PlayerBus.get().theme_changed.connect(self._refont)
        if _look.system():
            # The system look follows the platform: a new system palette
            # (a colour scheme change, light ↔ dark) re-reads every colour.
            from PySide6.QtGui import QGuiApplication

            app = QGuiApplication.instance()
            if app is not None:
                app.paletteChanged.connect(lambda *_: self.changed.emit())

    @Slot()
    def _refont(self) -> None:
        from PySide6.QtGui import QGuiApplication

        from jellytoast.quick import _apply_font

        app = QGuiApplication.instance()
        if app is not None:
            _apply_font(app)

    def _system(self) -> dict:
        """The platform palette as theme roles (the system look), once per
        theme change."""
        memo = self._memo
        if "_system" not in memo:
            from PySide6.QtGui import QGuiApplication

            memo["_system"] = system_roles(QGuiApplication.palette())
        return memo["_system"]

    def _phone(self) -> dict:
        """The phone's theme while jellytoast follows it (roles + look),
        once per theme change; empty tables otherwise."""
        memo = self._memo
        if "_phone" not in memo:
            from jellytoast import look_follow

            memo["_phone"] = (None if _look.system() else look_follow.active()) or {"roles": {}, "look": {}}
        return memo["_phone"]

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

    background = Property(QColor, _memo(_bg, phone="bg"), notify=changed)
    text = Property(QColor, _memo(lambda self: _qcolor(_u.TEXT), "text", "text"), notify=changed)
    textDim = Property(QColor, _memo(lambda self: _qcolor(_u.TEXT_DIM), "textDim", "dim"), notify=changed)
    textFaint = Property(QColor, _memo(_text_faint, "textFaint", "faint"), notify=changed)
    accent = Property(QColor, _memo(lambda self: _qcolor(_u.ACCENT), "accent", "accent"), notify=changed)
    onAccent = Property(QColor, _memo(_on_accent, phone="accent_text"), notify=changed)
    groove = Property(
        QColor, _memo(lambda self: _qcolor(_u.SLIDER_GROOVE), "groove", "line"), notify=changed
    )

    def _danger(self) -> QColor:
        if "danger" in self._phone()["roles"]:
            return QColor(self._phone()["roles"]["danger"])
        return _qcolor(_u.ERROR_FG)

    def _on_danger(self) -> QColor:
        c = self._danger()
        lum = 0.2126 * c.redF() + 0.7152 * c.greenF() + 0.0722 * c.blueF()
        return QColor("#111111") if lum > 0.45 else QColor("#ffffff")

    # Errors and destructive actions (the theme's base08), and the ink on a
    # danger fill (the swipe-to-remove strip).
    danger = Property(QColor, _memo(_danger), notify=changed)
    onDanger = Property(QColor, _memo(_on_danger), notify=changed)

    # ── The terminal look (docs/redesign/PLAN.md) ──
    # `second` is the cooler accent (fetch keys, PLAY badge); `panel` is a
    # block's fill (one step above the ground); `line` its 1 px border.
    second = Property(QColor, _memo(lambda self: _qcolor(_u.SECOND), "second", "second"), notify=changed)
    panel = Property(
        QColor, _memo(lambda self: _over(_qcolor(_u.BG_CARD), self._bg()), "panel", "panel"), notify=changed
    )
    def _line(self) -> QColor:
        """The block border. The terminal look's joined blocks are the only
        structure on a phone screen, so it runs one step brighter there
        (august, 2026-11-11: the boxes vanished at the screen's edges)."""
        c = _qcolor(_u.BORDER)
        if _look.terminal():
            c.setAlphaF(min(1.0, c.alphaF() * 1.75))
        return _over(c, self._bg())

    line = Property(QColor, _memo(_line, "line", "line"), notify=changed)
    terminal = Property(bool, lambda self: _look.terminal(), constant=True)
    # "terminal" | "classic" | "system" (jellytoast.look): what this process
    # runs. `system` is the classic layout in the platform's colours and font.
    look = Property(str, lambda self: _look.name(), constant=True)
    system = Property(bool, lambda self: _look.system(), constant=True)
    def _radius(self) -> int:
        """Corner radius for the classic parts — the phone theme's own while
        following it. The terminal look is square whatever the theme: its
        boxes are joined, sharing their 1 px lines."""
        if _look.terminal():
            return 0
        return int(self._phone()["look"].get("radius", 12))

    def _border(self) -> int:
        """Line width of boxes and outlines: the phone theme's own while
        following it, else 1. Never 0 in the terminal look, where the
        lines are the only structure on the screen."""
        n = int(self._phone()["look"].get("border", 1))
        return max(1, n) if _look.terminal() else n

    radius = Property(int, _radius, notify=changed)
    border = Property(int, _border, notify=changed)

    # ── The layered feel (the phone theme's ``tokens``, 2026-12-14) ──
    # While jellytoast follows a phone theme in the layered feel, the
    # terminal look parts into two layers: the content as round panes and
    # rows on hairlines, apart from the screen's edges; the controls (the
    # bottom bar, the mini player) floating over it as glass capsules with a
    # soft offset shadow. Off (the flat feel, no phone theme, the classic or
    # system look): every value below gives the joined, square boxes.
    def _feel(self) -> dict:
        return self._phone()["look"].get("feel") or {}

    def _layered(self) -> bool:
        return _look.terminal() and bool(self._feel().get("layered"))

    def _feel_num(self, key: str, default):
        return self._feel().get(key, default) if self._layered() else default

    def _hairline(self) -> QColor:
        return _with_alpha(self._line(), 0.45) if self._layered() else self._line()

    def _shadow_color(self) -> QColor:
        if not (self._layered() and self._feel().get("shadows", True)):
            return QColor(0, 0, 0, 0)
        light = self._bg().lightnessF() > 0.5
        a = float(self._feel().get("shadow_opacity", 0.45)) * (0.33 if light else 1.0)
        return QColor.fromRgbF(0, 0, 0, a)

    def _glass_edge(self) -> QColor:
        light = self._bg().lightnessF() > 0.5
        return QColor.fromRgbF(1, 1, 1, 0.55 if light else 0.14)

    layered = Property(bool, _layered, notify=changed)
    # a pane's or sheet's corner; a floating bar's; a control's in it (no capsules)
    radiusLarge = Property(int, lambda self: int(self._feel_num("radius_large", 0)), notify=changed)
    radiusBar = Property(int, lambda self: int(self._feel_num("radius_bar", 0)), notify=changed)
    radiusControl = Property(int, lambda self: int(self._feel_num("radius_control", 0)), notify=changed)
    # the outline round a pane, bar, sheet or button: none in the layered feel
    # (fill and shadow part them), the look's border otherwise
    outline = Property(
        int, lambda self: int(self._feel_num("outline", 0)) if self._layered() else self._border(), notify=changed
    )
    # the glass's wash: the panel at this opacity over the blur (1 = solid)
    glassTint = Property(
        float,
        lambda self: float(self._feel_num("glass_tint", 0.7)) if self._feel().get("glass", True) else 1.0,
        notify=changed,
    )
    glassEdge = Property(QColor, _memo(_glass_edge), notify=changed)
    # the line between rows in the layered feel: the line at 45 %
    hairline = Property(QColor, _memo(_hairline), notify=changed)
    shadowColor = Property(QColor, _memo(_shadow_color), notify=changed)
    shadowY = Property(int, lambda self: int(self._feel_num("shadow_y", 0)), notify=changed)
    shadowBlur = Property(int, lambda self: int(self._feel_num("shadow_blur", 0)), notify=changed)
    # floating controls sit this far in from the sides and up from the foot
    floatInset = Property(int, lambda self: 10 if self._layered() else 0, notify=changed)
    floatFoot = Property(int, lambda self: 14 if self._layered() else 0, notify=changed)

    @Slot(float, result=int)
    def pictureCorner(self, size: float) -> int:
        """A cover's or tile's corner by its size: a rounded square at a
        third of it, at most the panes' radius (layered); the look's radius
        otherwise."""
        if self._layered():
            return int(min(self._feel_num("radius_large", 0), round(size / 3)))
        return self._radius()

    # ── The phone's own controls (sizzlin-fajita's DESIGN.md, 2026-12-22) ──
    # While the terminal look follows a phone theme that brings its tokens,
    # jellytoast is one of the phone's apps: a read-only header, a bar of
    # glyph buttons with the page's one action at its right end, the places in
    # a sidebar, sheets with their glyphs at the right, `on` / `off`, dot
    # meters. In both of the phone's feels. Everywhere else (no phone theme,
    # an older fajita-look) the terminal look draws its characters as before.
    def _kit(self) -> dict:
        return self._phone()["look"].get("kit") or {}

    def _is_phone(self) -> bool:
        return _look.terminal() and bool(self._kit())

    def _nerd_family(self) -> str:
        """The installed font with the phone's glyphs; "" without one (the
        app's own icons stand in)."""
        if not self._is_phone():
            return ""
        memo = self._memo
        if "_nerd" not in memo:
            from PySide6.QtGui import QFontDatabase

            memo["_nerd"] = next((f for f in _NERD_FAMILIES if QFontDatabase.hasFamily(f)), "")
        return memo["_nerd"]

    def _role(self, name: str, fallback: QColor) -> QColor:
        c = self._phone()["roles"].get(name)
        return QColor(c) if c and self._is_phone() else fallback

    def _side_press(self) -> QColor:
        return _over(_with_alpha(self.text, 0.08), self.side)

    def _scrim(self) -> QColor:
        if self._is_phone():
            return _with_alpha(self._bg_now(), float(self._kit().get("scrim", 0.7)))
        return QColor(0, 0, 0, 128)

    def _bg_now(self) -> QColor:
        """The ground as shown (``background``: the phone theme's while following it)."""
        return QColor(self.background)

    def _step(self, key: str, default: float) -> int:
        """A type size in px: a step of the phone's body size (pt at 96 dpi)."""
        kit = self._kit()
        body = float(kit.get("font_size", 9)) * 96 / 72
        return max(8, round(body * (float(kit.get(key, default)) if key else 1.0)))

    phone = Property(bool, _is_phone, notify=changed)
    # the edge swipe goes back here: no back button, no button for the sidebar
    backSwipe = Property(bool, lambda self: self._is_phone() and _back_swipe(), notify=changed)
    glyphFamily = Property(str, _nerd_family, notify=changed)
    nerd = Property("QVariantMap", lambda self: _NERD if self._nerd_family() else {}, notify=changed)
    side = Property(QColor, _memo(lambda self: self._role("side", self.panel)), notify=changed)
    sidePress = Property(QColor, _memo(_side_press), notify=changed)
    # a meter's value: brighter than its fill; its buffered part; the caret
    accentBright = Property(
        QColor, _memo(lambda self: self._role("accent_bright", _mix(self.accent, self.text, 0.35))), notify=changed
    )
    cursor = Property(QColor, _memo(lambda self: self._role("cursor", self.accent)), notify=changed)
    selection = Property(QColor, _memo(lambda self: self._role("selection_bg", self.accent)), notify=changed)
    selectionText = Property(QColor, _memo(lambda self: self._role("selection_fg", self.onAccent)), notify=changed)
    # what darkens the page behind a sheet
    scrim = Property(QColor, _memo(_scrim), notify=changed)
    # one row; a press or what goes away; a sheet or the sidebar coming in
    # where a page's words start: the floating bars' inset and their own 12 px
    listInset = Property(int, lambda self: (22 if self.layered else 12) if self._is_phone() else 0, notify=changed)
    pitch = Property(int, lambda self: round(self._kit().get("pitch", 40)), notify=changed)
    quick = Property(int, lambda self: round(self._kit().get("quick", 120)), notify=changed)
    slow = Property(int, lambda self: round(self._kit().get("slow", 220)), notify=changed)

    # Classic look: one type scale, phone values (desktop's design_tokens
    # scale, one step up): display 28 · title 22 · heading 18 · body 14 ·
    # caption 13 · label 12. The terminal look has TWO sizes only — text (14)
    # and small (12); hierarchy comes from weight and colour, not size. As one
    # of the phone's apps it takes the phone's body size and its steps.
    def _size(self, step: str, factor: float, classic: int, terminal: int) -> int:
        if self._is_phone():
            return self._step(step, factor)
        return terminal if _look.terminal() else classic

    sizeDisplay = Property(int, lambda self: self._size("type_title", 1.6, 28, 14), notify=changed)
    sizeTitle = Property(int, lambda self: self._size("type_title", 1.6, 22, 14), notify=changed)
    sizeHeading = Property(int, lambda self: self._size("type_heading", 1.25, 18, 14), notify=changed)
    sizeBody = Property(int, lambda self: self._size("", 1.0, 14, 14), notify=changed)
    sizeCaption = Property(int, lambda self: self._size("type_label", 0.9, 13, 12), notify=changed)
    sizeLabel = Property(int, lambda self: self._size("type_label", 0.9, 12, 12), notify=changed)
    sizeGlyph = Property(int, lambda self: self._size("type_glyph", 1.4, 20, 14), notify=changed)
    glyphs = Property("QVariantMap", lambda self: _GLYPHS, constant=True)

    @Slot(int, result=int)
    def px(self, n: int) -> int:
        """A literal font size, snapped to the terminal look's two sizes
        (>= 13 → text, below → small); unchanged in the classic look."""
        if not _look.terminal():
            return n
        return self.sizeBody if n >= 13 else self.sizeLabel

    def _surface(self) -> QColor:
        """Sheets / placeholders: the popup fill laid over the background —
        always opaque (some themes' fill is translucent glass, which let
        Now Playing show through a sheet)."""
        return _over(_qcolor(_u.POPUP_OPAQUE_FILL), self._bg())

    def _raised(self) -> QColor:
        """A card on a sheet: the surface, a touch toward the text colour."""
        return _over(_with_alpha(_qcolor(_u.TEXT), 0.07), self._surface())

    # The phone theme has no sheet colour of its own: sheets are panels there.
    surface = Property(QColor, _memo(_surface, "surface", "panel"), notify=changed)
    raised = Property(QColor, _memo(_raised, "raised", "raised"), notify=changed)
    scrollDeceleration = Property(
        float, lambda self: _env_num("JT_SCROLL_DECEL", SCROLL_DECELERATION), constant=True
    )
    scrollMaxVelocity = Property(
        float, lambda self: _env_num("JT_SCROLL_MAXV", SCROLL_MAX_VELOCITY), constant=True
    )
