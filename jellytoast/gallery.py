"""The desktop kit gallery (``JT_GALLERY=1``): every part of ``kit.py`` with
sample data in the live theme, at the window size the redesign targets. The
QA rig screenshots it per preset; ``tests/test_look.py`` builds it offscreen.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from jellytoast import design_tokens as dt
from jellytoast import kit
from jellytoast import ui_helpers as u


class GalleryWindow(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("gallery")
        self.setWindowTitle("jellytoast · kit")
        self.resize(1280, 800)
        self.setStyleSheet(f"QWidget#gallery, QScrollArea, QWidget#galleryBody{{background:{u.BG};}}")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(scroll.Shape.NoFrame)
        outer.addWidget(scroll)
        body = QWidget()
        body.setObjectName("galleryBody")
        scroll.setWidget(body)
        col = QVBoxLayout(body)
        col.setContentsMargins(dt.SPACE_LG, dt.SPACE_LG, dt.SPACE_LG, dt.SPACE_LG)
        col.setSpacing(dt.SPACE_XL)

        prompt = kit.PromptBar("~/albums")
        prompt.add_action(kit.SquareButton(icon_name="cast", ghost=True))
        prompt.add_action(kit.SquareButton(icon_name="settings", ghost=True))
        col.addWidget(prompt)

        grid = QGridLayout()
        grid.setHorizontalSpacing(dt.SPACE_LG)
        grid.setVerticalSpacing(dt.SPACE_XL)
        col.addLayout(grid)

        buttons = kit.TitledPanel("buttons")
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(kit.SquareButton("play", "play", filled=True))
        row.addWidget(kit.SquareButton("shuffle", "shuffle"))
        row.addWidget(kit.SquareButton("more", ghost=True))
        row.addWidget(kit.SquareButton(icon_name="download"))
        row.addStretch(1)
        buttons.body.addLayout(row)
        grid.addWidget(buttons, 0, 0)

        meters = kit.TitledPanel("meters")
        self.seek = kit.BlockMeter(0.5, 40, interactive=True)
        self.seek.setObjectName("galleryMeter")
        meters.body.addWidget(self.seek)
        vol = kit.BlockMeter(0.64, 20, fill=lambda: u.SECOND)
        vol.setFixedHeight(8)
        meters.body.addWidget(vol)
        times = QHBoxLayout()
        for text, align in (("2:56", Qt.AlignmentFlag.AlignLeft), ("──── 50% ────", Qt.AlignmentFlag.AlignCenter), ("5:54", Qt.AlignmentFlag.AlignRight)):
            lab = QLabel(text)
            lab.setFont(dt.font(dt.TYPE_CAPTION))
            lab.setStyleSheet(f"color:{u.TEXT_DIM};background:transparent;")
            lab.setAlignment(align)
            times.addWidget(lab, 1)
        meters.body.addLayout(times)
        grid.addWidget(meters, 0, 1)

        transport = kit.TitledPanel("transport")
        self.transport = kit.TransportRow()
        transport.body.addWidget(self.transport)
        grid.addWidget(transport, 1, 0)

        playing = kit.TitledPanel("now playing")
        np_row = QHBoxLayout()
        art = QWidget()
        art.setFixedSize(96, 96)
        art.setStyleSheet(f"background:{kit.line_color().name()};")
        np_row.addWidget(art)
        np_row.addWidget(kit.FetchBlock([
            ("artist", "B.L. Underwood"),
            ("album", "Geo-Sync Deluxe"),
            ("year", "2012"),
            ("codec", "flac · 44.1k"),
            ("out", "local"),
        ]), 1)
        playing.body.addLayout(np_row)
        grid.addWidget(playing, 1, 1)

        cava = kit.TitledPanel("cava")
        cava.body.addWidget(kit.CavaBars([
            0.1, 0.25, 0.4, 0.6, 0.5, 0.75, 1.0, 0.85, 0.45, 0.65, 0.9, 0.55, 0.3, 0.2,
            0.4, 0.7, 0.35, 0.2, 0.3, 0.5, 0.45, 0.15, 0.25, 0.6, 0.8, 0.5, 0.3, 0.15,
        ]))
        cava.setMinimumHeight(110)
        grid.addWidget(cava, 2, 0)

        type_panel = kit.TitledPanel("type")
        for text, tier, tok in (
            ("Voyager", dt.TYPE_DISPLAY, u.TEXT),
            ("Geo-Sync Deluxe", dt.TYPE_TITLE, u.TEXT),
            ("Recently added", dt.TYPE_HEADING, u.TEXT),
            ("B.L. Underwood · 9 songs · 58:12", dt.TYPE_BODY, u.TEXT),
            ("flac · 44.1k · 16bit", dt.TYPE_CAPTION, u.TEXT_DIM),
            ("now playing · 6/9", dt.TYPE_MICRO, u.TEXT_DIM),
        ):
            lab = QLabel(text)
            dt.apply_type(lab, tier)
            lab.setStyleSheet(f"color:{tok};background:transparent;")
            type_panel.body.addWidget(lab)
        grid.addWidget(type_panel, 2, 1)

        roles = kit.TitledPanel("colour roles")
        swatches = QHBoxLayout()
        swatches.setSpacing(6)
        for name, css in (
            ("bg", u.BG), ("panel", kit.panel_fill().name()), ("line", kit.line_color().name()),
            ("dim", u.TEXT_DIM), ("text", u.TEXT), ("accent", u.ACCENT), ("second", u.SECOND),
        ):
            sw = QLabel(name)
            sw.setFixedSize(72, 28)
            sw.setAlignment(Qt.AlignmentFlag.AlignCenter)
            sw.setFont(dt.font(dt.TYPE_TINY))
            sw.setStyleSheet(f"background:{css};color:{u.TEXT_DIM};border:1px solid {kit.line_color().name()};")
            swatches.addWidget(sw)
        swatches.addStretch(1)
        roles.body.addLayout(swatches)
        grid.addWidget(roles, 3, 0, 1, 2)

        self.strip = kit.StatusStrip()
        self.strip.set(mode="NOR", playback="PLAY", crumb="albums", readout="navidrome @ piserver · 12 ms")
        col.addWidget(self.strip)
        col.addStretch(1)
