"""Settings under the terminal look (docs/redesign/PLAN.md §6g): the pages
keep their builders, and this pass re-dresses what they built.

- each section becomes a box with a 1 px outline and its name set into the
  top border (``kit.TitledPanel``), so a page reads as a stack of modules;
- text buttons read ``[ sign out ]``;
- sliders are drawn in characters (``xxxx>····``, a column for the EQ);
- smaller headers inside a section become a quiet lowercase label.

Classic never calls any of this.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import (
    QBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStyle,
    QStyledItemDelegate,
    QWidget,
)

from jellytoast import design_tokens as dt
from jellytoast import kit
from jellytoast import ui_helpers as u

SECTION_PROP = "_jt_section"  # set on every section header label

# Box spacing: the gap between two boxes, and each box's inner padding
# (left, top — under the title —, right, bottom).
BOX_GAP = 0
BOX_MARGINS = (14, 14, 14, 12)


def mark_header(label: QLabel) -> QLabel:
    label.setProperty(SECTION_PROP, True)
    return label


def _is_header(w: QWidget | None) -> bool:
    return isinstance(w, QLabel) and bool(w.property(SECTION_PROP))


def _first_item(lay: QLayout):
    for i in range(lay.count()):
        it = lay.itemAt(i)
        if it.spacerItem() is not None:
            continue
        return it
    return None


def _leading_header(item) -> QLabel | None:
    """The header a layout item opens with: the item itself, or the first
    thing inside a container / sub-layout that opens with one."""
    w = item.widget()
    if _is_header(w):
        return w
    lay = item.layout() if w is None else w.layout()
    if lay is None:
        return None
    first = _first_item(lay)
    return _leading_header(first) if first is not None else None


class _HeaderFollower(QObject):
    """The box takes its header's place: shown and hidden with it, and
    retitled when the page renames it."""

    def __init__(self, box: kit.TitledPanel, header: QLabel):
        super().__init__(box)
        self.box = box
        header.installEventFilter(self)

    def eventFilter(self, obj, event):  # noqa: N802
        t = event.type()
        if t in (QEvent.Type.Hide, QEvent.Type.HideToParent) and obj.isHidden():
            self.box.setVisible(False)
        elif t in (QEvent.Type.Show, QEvent.Type.ShowToParent) and not obj.isHidden():
            self.box.setVisible(True)
        return False


class _TitleButtons(QObject):
    """Small buttons that shared a row with the header (the ⓘ help) ride
    in the border, just after the title."""

    def __init__(self, box: kit.TitledPanel, buttons: list[QWidget]):
        super().__init__(box)
        self.box = box
        self.buttons = buttons
        for b in buttons:
            b.setParent(box)
            b.show()
        box.installEventFilter(self)

    def eventFilter(self, obj, event):  # noqa: N802
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.place()
        return False

    def place(self) -> None:
        box = self.box
        fm = QFontMetrics(box.font())
        full = fm.horizontalAdvance(box._title_text()) + 12
        x = (box.width() - full + 12) // 2 + fm.horizontalAdvance(f"\u2524 {box.title().rstrip()} ")
        for b in self.buttons:
            b.move(x, SectionBox.TITLE_TOP)
            x += b.width() + fm.horizontalAdvance(" ")


def _lift_header_row(box: kit.TitledPanel, items: list, head: QLabel) -> None:
    """When the section opens with a row of [header, small buttons…], the
    buttons go into the border and the row leaves the flow."""
    if not items or items[0][0] != "item":
        return
    it = items[0][1][0]
    row = it.layout()
    if row is None:
        return
    widgets = [row.itemAt(i).widget() for i in range(row.count())]
    widgets = [w for w in widgets if w is not None]
    if head not in widgets:
        return
    extras = [w for w in widgets if w is not head]
    if not all(isinstance(w, QPushButton) and len(QPushButton.text(w).strip()) <= 3 for w in extras):
        return
    for w in extras:
        row.removeWidget(w)
    if extras:
        fm = QFontMetrics(box.font())
        space = max(1, fm.horizontalAdvance(" "))
        width = 0
        for w in extras:
            w.setFixedSize(fm.horizontalAdvance(QPushButton.text(w) or "?") + 6, fm.height())
            w.setFont(box.font())
            width += w.width() + space
        # Room for them in the title gap, in spaces.
        box.setTitle(box.title() + " " * (width // space + 1))
        _TitleButtons(box, extras)


def _any_shown(item) -> bool:
    """Whether a layout item holds anything not explicitly hidden."""
    w = item.widget()
    if w is not None:
        return not w.isHidden()
    lay = item.layout()
    if lay is None:
        return False
    return any(_any_shown(lay.itemAt(i)) for i in range(lay.count()))


def _section_title(header: QLabel) -> str:
    return header.text().strip().lower()


class SectionBox(kit.TitledPanel):
    """A settings section. The page is one panel cut into sections
    (august, 2026-11-08): sections touch, each draws only the divider
    under it, the dialog paints the panel's fill behind them all
    (``paint_chrome``), and the title sits just inside, centred."""

    TITLE_TOP = 6  # from the outline to the title's top

    def title_height(self) -> int:
        return self.TITLE_TOP + QFontMetrics(self.font()).height() if self._title else 0

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.fillRect(QRect(0, self.height() - 1, self.width(), 1), kit.bezel_color())
        if self._title:
            fm = QFontMetrics(self.font())
            p.setPen(kit._qc(u.TEXT_DIM))
            p.drawText(
                QRect(0, self.TITLE_TOP, self.width(), fm.height()),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                self._title_text(),
            )
        p.end()


class _GutterDividers(QObject):
    """A scrolling page keeps a gutter for its fading scrollbar; the
    sections' dividers carry on across it to the dialog's edge. Painted
    under the bar's own handle, on every bar repaint (a scroll included)."""

    def __init__(self, area: QScrollArea):
        super().__init__(area)
        self.area = area
        area.verticalScrollBar().installEventFilter(self)

    def eventFilter(self, bar, event):  # noqa: N802
        if event.type() == QEvent.Type.Paint and self.area.widget() is not None:
            p = QPainter(bar)
            line = kit.bezel_color()
            for box in self.area.widget().findChildren(SectionBox):
                if not box.isVisible():
                    continue
                y = box.mapTo(bar.window(), QPoint(0, box.height() - 1)).y()
                y -= bar.mapTo(bar.window(), QPoint(0, 0)).y()
                if 0 <= y < bar.height():
                    p.fillRect(QRect(0, y, bar.width(), 1), line)
            p.end()
        return False


def extend_dividers(area: QScrollArea) -> None:
    if not area.property("_jt_gutter"):
        area.setProperty("_jt_gutter", True)
        _GutterDividers(area)


def _new_box(title: str, spacing: int, compact: bool = False) -> kit.TitledPanel:
    box = SectionBox(title)
    left, top, right, bottom = BOX_MARGINS
    if compact:  # a phone-width page has no room to spare
        left = right = 8
    box.body.setContentsMargins(left, (box.title_height() + 4) if title else bottom, right, bottom)
    box.body.setSpacing(spacing)
    box.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
    return box


def boxify(content: QWidget, compact: bool = False) -> None:
    """Regroup a built page: every run of items that starts at a section
    header goes into one box titled with it. Items before the first header
    get an untitled box; stretches stay on the page, under the boxes."""
    lay = content.layout()
    if isinstance(lay, QBoxLayout) and lay.count() == 1:
        # A page that scrolls itself (Downloads): dress what it scrolls.
        only = lay.itemAt(0).widget()
        if isinstance(only, QScrollArea) and only.widget() is not None:
            content = only.widget()
            lay = content.layout()
    if not isinstance(lay, QBoxLayout) or lay.count() == 0:
        return
    spacing = max(6, lay.spacing())
    taken = []
    while lay.count():
        idx = 0
        stretch = lay.stretch(idx)
        it = lay.takeAt(idx)
        taken.append((it, stretch))

    rows: list[tuple[QLabel | None, list]] = []
    tail_stretch = 0
    for it, stretch in taken:
        sp = it.spacerItem()
        if sp is not None:
            if sp.expandingDirections() & Qt.Orientation.Vertical:
                tail_stretch = max(tail_stretch, stretch or 1)
            elif rows:
                rows[-1][1].append(("space", sp.sizeHint().height()))
            continue
        head = _leading_header(it)
        if head is not None or not rows:
            rows.append((head, []))
        rows[-1][1].append(("item", (it, stretch)))

    lay.setSpacing(BOX_GAP)
    for head, items in rows:
        # Fixed spacing that only separated this section from the last one
        # — the box gap does that now.
        while items and items[-1][0] == "space":
            items.pop()
        if not items:
            continue
        if head is None and not any(_any_shown(v[0]) for k, v in items if k == "item"):
            # Only things that show up later (the restart notice): they
            # stay on the page, above the boxes, rather than in an empty one.
            for kind, val in items:
                if kind == "item":
                    it, stretch = val
                    if it.widget() is not None:
                        lay.addWidget(it.widget(), stretch, it.alignment())
                    elif it.layout() is not None:
                        lay.addLayout(it.layout(), stretch)
            continue
        box = _new_box(_section_title(head) if head is not None else "", spacing, compact)
        if head is not None:
            _lift_header_row(box, items, head)
            # The title lives in the border now; the label stays (pages
            # keep references to it) but takes no room.
            head.setMaximumHeight(0)
            head.setMinimumHeight(0)
            head.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
            _HeaderFollower(box, head)
            if head.isHidden():
                box.hide()
        for kind, val in items:
            if kind == "space":
                box.body.addSpacing(val)
                continue
            it, stretch = val
            w = it.widget()
            if w is not None:
                box.body.addWidget(w, stretch, it.alignment())
            elif it.layout() is not None:
                box.body.addLayout(it.layout(), stretch)
        lay.addWidget(box)
    if tail_stretch:
        lay.addStretch(tail_stretch)


def subheaders(content: QWidget) -> None:
    """Headers still showing inside a box (Accent color, Palette, Glass
    opacity…) read as a quiet lowercase label, not a second title."""
    for lbl in content.findChildren(QLabel):
        if not _is_header(lbl) or lbl.maximumHeight() == 0:
            continue
        f = dt.font(dt.TYPE_CAPTION)
        f.setCapitalization(QFont.Capitalization.MixedCase)
        lbl.setFont(f)
        lbl.setText(lbl.text().lower())
        lbl.setStyleSheet(f"color: {u.TEXT_DIM};")


# ── buttons ────────────────────────────────────────────────────────────

_SKIP_BUTTON_NAMES = {"jtSelector"}


def bracket(btn: QPushButton) -> None:
    """``[ label ]``, lowercase, and kept that way when the page relabels
    it later (``setText`` / ``text`` see the bare label)."""
    if btn.property("_jt_bracketed"):
        return
    btn.setProperty("_jt_bracketed", True)

    def set_text(text: str, _b=btn) -> None:
        QPushButton.setText(_b, f"[ {text.lower()} ]" if text else "")

    def text(_b=btn) -> str:
        t = QPushButton.text(_b)
        return t[2:-2] if t.startswith("[ ") and t.endswith(" ]") else t

    plain = QPushButton.text(btn)
    btn.setText = set_text  # type: ignore[method-assign]
    btn.text = text  # type: ignore[method-assign]
    set_text(plain)
    # A row that lines buttons up gives them one fixed width; the brackets
    # must still fit in it.
    if btn.minimumWidth() == btn.maximumWidth() and btn.minimumWidth() > 0:
        need = btn.fontMetrics().horizontalAdvance(QPushButton.text(btn)) + 16
        if need > btn.minimumWidth():
            btn.setFixedWidth(need)


def _wants_bracket(btn: QPushButton) -> bool:
    if btn.objectName() in _SKIP_BUTTON_NAMES or isinstance(btn, kit.SquareButton):
        return False
    if btn.property("_jt_icon") or not btn.icon().isNull():
        return False
    t = QPushButton.text(btn).strip()
    # Glyph buttons ("?", "x", "re") stay as they are.
    return len(t) > 3


def bracket_dialog_buttons(dialog: QWidget) -> None:
    """Every text button in a dialog reads ``[ save ]`` (OK too — the
    settings rule skips 3-letter glyph buttons, a dialog has none); close
    glyphs, icon buttons and dropdowns stay as they are. Once per dialog."""
    if dialog.property("_jt_dialog_bracketed"):
        return
    dialog.setProperty("_jt_dialog_bracketed", True)
    for b in dialog.findChildren(QPushButton):
        t = QPushButton.text(b).strip()
        if not t or t in ("x", "\u2715", "\u00d7") or len(t) == 1:
            continue
        if not b.icon().isNull() or b.property("_jt_icon") or b.objectName() in _SKIP_BUTTON_NAMES:
            continue
        if isinstance(b, kit.SquareButton):
            continue
        bracket(b)
        # Widths set for the bare word clip the brackets off both sides.
        need = b.fontMetrics().horizontalAdvance(QPushButton.text(b)) + 24
        if b.maximumWidth() < need:
            b.setMaximumWidth(16777215)
        if b.minimumWidth() < need:
            b.setMinimumWidth(need)


def bracket_buttons(content: QWidget) -> None:
    for btn in content.findChildren(QPushButton):
        if _wants_bracket(btn):
            bracket(btn)


# ── sliders ────────────────────────────────────────────────────────────


class CharSliderFace(QObject):
    """Paints a stock QSlider in characters and leaves its behaviour alone.
    Horizontal: the transport's ``xxxx>····`` meter. Vertical (the EQ): a
    column of rows; when the range spans zero it fills from the middle
    (``x`` toward the value, ``-`` at zero, ``·`` elsewhere)."""

    def eventFilter(self, obj, event):  # noqa: N802
        if event.type() != QEvent.Type.Paint or not isinstance(obj, QSlider):
            return False
        p = QPainter(obj)
        try:
            span = max(1, obj.maximum() - obj.minimum())
            frac = (obj.sliderPosition() - obj.minimum()) / span
            live = obj.isEnabled()
            fill = u.ACCENT if live else u.TEXT_FAINT
            if obj.orientation() == Qt.Orientation.Horizontal:
                kit.paint_char_meter(p, obj.rect(), frac, fill)
            else:
                self._column(p, obj, frac, fill)
        finally:
            p.end()
        return True

    @staticmethod
    def _column(p: QPainter, s: QSlider, frac: float, fill: str) -> None:
        font = dt.font(dt.TYPE_TINY)
        p.setFont(font)
        fm = QFontMetrics(font)
        rows = max(3, s.height() // max(1, fm.height()))
        rh = s.height() / rows
        on = kit._qc(fill)
        off = kit.line_color().lighter(140)
        flags = Qt.AlignmentFlag.AlignCenter
        bipolar = s.minimum() < 0 < s.maximum()
        if bipolar:
            zero = round((0 - s.minimum()) / max(1, s.maximum() - s.minimum()) * (rows - 1))
            at = round(frac * (rows - 1))
            lo, hi = min(zero, at), max(zero, at)
        else:
            lit = round(frac * rows)
        for i in range(rows):  # 0 = bottom
            r = QRectF(0, s.height() - (i + 1) * rh, s.width(), rh).toRect()
            if bipolar:
                if i == at:
                    ch, pen = "+", on
                elif lo <= i <= hi and i != zero:
                    ch, pen = "x", on
                elif i == zero:
                    ch, pen = "-", off
                else:
                    ch, pen = "·", off
            elif i < lit:
                ch, pen = ("+" if i == lit - 1 and lit < rows else "x"), on
            else:
                ch, pen = "·", off
            p.setPen(pen)
            p.drawText(r, flags, ch)


_face: CharSliderFace | None = None


def char_sliders(content: QWidget) -> None:
    global _face
    if _face is None:
        _face = CharSliderFace()
    for s in content.findChildren(QSlider):
        if not s.property("_jt_charface"):
            s.setProperty("_jt_charface", True)
            s.installEventFilter(_face)
            s.update()


FIELD_LABEL_CHARS = 18  # the key column, in characters, on every page
FIELD_W = 185  # a labelled dropdown is at least this wide, so the * lines up


def _field_labels(content: QWidget) -> list[QLabel]:
    """The page's ``key`` labels: the ones pages mark, plus a form's own
    row labels (Lyrics font size, Font…), which nothing marks."""
    from PySide6.QtWidgets import QFormLayout

    found = [lbl for lbl in content.findChildren(QLabel) if lbl.property("_jt_field")]
    for form in content.findChildren(QFormLayout):
        for r in range(form.rowCount()):
            it = form.itemAt(r, QFormLayout.ItemRole.LabelRole)
            w = it.widget() if it is not None else None
            if isinstance(w, QLabel) and w not in found:
                found.append(w)
    return [lbl for lbl in found if not lbl.wordWrap()]


def align_fields(content: QWidget) -> None:
    """One key column for every page, fastfetch-style: "quality" / "font"
    / "user token" labels lose their colon and share a fixed width in
    characters, so a control starts at the same x whichever page you're
    on; labelled dropdowns share a width, so the restart mark after them
    lines up too."""
    labels = _field_labels(content)
    if not labels:
        return
    for lbl in labels:
        t = lbl.text()
        if t.rstrip().endswith(":"):
            lbl.setText(t.rstrip()[:-1].rstrip())
    fm = QFontMetrics(labels[0].font())
    column = fm.horizontalAdvance("x" * FIELD_LABEL_CHARS)
    width = max([column] + [lbl.sizeHint().width() for lbl in labels])
    from jellytoast.selector import Selector

    for lbl in labels:
        lbl.setMinimumWidth(width)
        lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        parent = lbl.parentWidget()
        lay = parent.layout() if parent is not None else None
        row = _row_of(lay, lbl)
        if row is None:
            continue
        if isinstance(row, QBoxLayout):
            # Same key → value gap as the forms (tidy_rows), so a slider
            # row's control starts where a dropdown's does.
            row.setSpacing(10)
        for i in range(row.count()):
            w = row.itemAt(i).widget()
            if isinstance(w, Selector):
                if w.minimumWidth() == w.maximumWidth() > 0:
                    w.setFixedWidth(FIELD_W)
                elif w.minimumWidth() < FIELD_W:
                    w.setMinimumWidth(FIELD_W)


ROW_H = 28  # an outlined control's height; the old 36 left rows airy


def tidy_rows(content: QWidget) -> None:
    """Same gap between a label and its control on every page, and no
    36 px controls leaving a row with air above and below it."""
    from PySide6.QtWidgets import QFormLayout

    for form in content.findChildren(QFormLayout):
        form.setHorizontalSpacing(10)
    for btn in content.findChildren(QPushButton):
        if btn.minimumHeight() == btn.maximumHeight() > ROW_H:
            btn.setFixedHeight(ROW_H)


def _row_of(lay, lbl):
    """The box layout (or form) directly holding ``lbl``, searched down."""
    if lay is None:
        return None
    for i in range(lay.count()):
        it = lay.itemAt(i)
        if it.widget() is lbl:
            return lay
        sub = it.layout()
        if sub is not None:
            found = _row_of(sub, lbl)
            if found is not None:
                return found
        w = it.widget()
        if w is not None and w is not lbl and w.layout() is not None:
            found = _row_of(w.layout(), lbl)
            if found is not None:
                return found
    return None


def dress(content: QWidget, compact: bool = False) -> None:
    """Every pass, in order, on a freshly built page."""
    boxify(content, compact)
    for area in [content.parentWidget(), *content.findChildren(QScrollArea)]:
        # The page's own scroller (content → wrapper → viewport → area)
        # and any it scrolls itself (Downloads).
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if area is not None:
            extend_dividers(area)
    subheaders(content)
    bracket_buttons(content)
    char_sliders(content)
    align_fields(content)
    tidy_rows(content)


def notice_qss(accent: bool = False) -> str:
    """A page notice (restart needed, no blur here): a thin outlined box,
    no fill, like the sections; ``accent`` for one that asks for action."""
    fg, line = (u.TEXT, u.ACCENT) if accent else (u.TEXT_DIM, kit.line_color().name())
    return (
        f"color: {fg}; background: transparent; border: 1px solid {line};"
        f"border-radius: 0; padding: 8px 12px; {dt.type_qss(dt.TYPE_CAPTION)}"
    )


def nav_text(title: str, row: int, active: bool) -> str:
    """A sidebar row: ``  1  general``; the open page ``▸ 1  general``."""
    mark = "▸" if active else " "
    return f"{mark} {row + 1}  {title.lower()}"


class NavDelegate(QStyledItemDelegate):
    """Paints the sidebar rows as ``nav_text`` (the items keep their page
    titles, which deep links and tests look pages up by): the open page in
    the accent, a hovered one too, the rest in the text colour."""

    PAD_X, ROW_H = 8, 26

    def paint(self, p, option, index):
        active = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        p.save()
        p.setFont(option.font)
        p.setPen(kit._qc(u.ACCENT if active or hover else u.TEXT))
        r = option.rect.adjusted(self.PAD_X, 0, -self.PAD_X, 0)
        flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        p.drawText(r, flags, nav_text(index.data() or "", index.row(), active))
        p.restore()

    def sizeHint(self, option, index):  # noqa: N802
        fm = QFontMetrics(option.font)
        text = nav_text(index.data() or "", index.row(), True)
        return QSize(fm.horizontalAdvance(text) + 2 * self.PAD_X, self.ROW_H)


def paint_chrome(dialog: QWidget, p: QPainter, titlebar: QWidget, nav: QWidget | None) -> None:
    """The dialog as joined blocks, like the main window: a square body, a
    1 px outline, a line under the title bar and one beside the sidebar."""
    line = kit.bezel_color()
    w, h = dialog.width(), dialog.height()
    p.fillRect(QRect(0, 0, w, 1), line)
    p.fillRect(QRect(0, h - 1, w, 1), line)
    p.fillRect(QRect(0, 0, 1, h), line)
    p.fillRect(QRect(w - 1, 0, 1, h), line)
    ty = titlebar.geometry().bottom() + 1
    p.fillRect(QRect(0, ty, w, 1), line)
    x = 0
    if nav is not None and nav.isVisible():
        x = nav.mapTo(dialog, nav.rect().topRight()).x() + 1
        p.fillRect(QRect(x, ty, 1, h - ty), line)
    # The pages' panel: the sections sit on it, divided by their lines.
    p.fillRect(QRect(x + 1, ty + 1, w - x - 2, h - ty - 2), kit.panel_fill())
