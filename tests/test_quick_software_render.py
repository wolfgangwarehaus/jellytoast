"""Without a GPU (Qt Quick's software renderer) the phone UI falls back
instead of losing things: the visualizer draws plain bars (its shader can't
run there) and frosted panes go solid (no blur). Runs in a subprocess — the
scene graph backend is fixed once per process, and the other tests use the
GPU path."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

QML_DIR = Path(__file__).resolve().parents[1] / "jellytoast" / "quick" / "qml"

SCRIPT = textwrap.dedent(
    r"""
    import json, sys
    from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
    from PySide6.QtGui import QColor, QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickItem

    class Vis(QObject):
        levelsChanged = Signal()
        def __init__(self):
            super().__init__()
            self._l = [0.5] * 20
            self.acquired = 0
        levels = Property("QVariantList", lambda s: s._l, notify=levelsChanged)
        count = Property(int, lambda s: 20, constant=True)
        available = Property(bool, lambda s: True, constant=True)
        wanted = Property(bool, lambda s: s.acquired > 0, constant=True)
        @Slot()
        def acquire(self): self.acquired += 1
        @Slot()
        def release(self): self.acquired -= 1
        @Slot(QObject, QObject)
        def attachShader(self, fx, glide): self.attached = fx
        @Slot(QObject)
        def detachShader(self, fx): pass

    class Theme(QObject):
        c = Signal()
        accent = Property(QColor, lambda s: QColor("#c7a0ff"), constant=True)
        background = Property(QColor, lambda s: QColor("#202030"), constant=True)
        textDim = Property(QColor, lambda s: QColor("#888888"), constant=True)
        sizeCaption = Property(int, lambda s: 12, constant=True)

    class Prefs(QObject):
        frosted = Property(bool, lambda s: True, constant=True)

    app = QGuiApplication(sys.argv)
    eng = QQmlApplicationEngine()
    ctx = eng.rootContext()
    vis, theme, prefs = Vis(), Theme(), Prefs()
    for n, o in (("visualizer", vis), ("theme", theme), ("prefs", prefs)):
        ctx.setContextProperty(n, o)
    eng.addImportPath(sys.argv[1])
    qml = '''
    import QtQuick
    import QtQuick.Window
    import "file:%s"
    Window {
        visible: true; width: 400; height: 300
        property alias api: probe.api
        Item { id: probe; property int api: GraphicsInfo.api }
        Item { id: under; objectName: "under"; anchors.fill: parent }
        TerminalVisualizer { objectName: "vis"; width: 400; height: 140; running: true }
        FrostedPane { objectName: "pane"; behind: under; y: 200; width: 400; height: 60; radius: 6 }
    }
    ''' % sys.argv[1]
    eng.loadData(qml.encode(), QUrl.fromLocalFile(sys.argv[1] + "/_probe.qml"))
    win = eng.rootObjects()[0]

    def report():
        vis_item = win.findChild(QQuickItem, "vis")
        shader = win.findChild(QQuickItem, "visBars")
        bars = [i for i in vis_item.childItems() if i.objectName() == "visBarRect"]
        pane = win.findChild(QQuickItem, "pane")
        print(json.dumps({
            "api": win.property("api"),
            "gpu": vis_item.property("gpu"),
            "shader_visible": shader.isVisible(),
            "rect_bars": len(bars),
            "pane_live": pane.property("live"),
            "engine_wanted": vis.acquired > 0,
        }))
        app.quit()

    QTimer.singleShot(500, report)
    app.exec()
    """
)


def _probe(tmp_path, backend_env: dict) -> dict:
    script = tmp_path / "probe.py"
    script.write_text(SCRIPT)
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    env.pop("QSG_RHI_BACKEND", None)
    env.pop("QT_QUICK_BACKEND", None)
    env.update(backend_env)
    out = subprocess.run(
        [sys.executable, str(script), str(QML_DIR)],
        env=env, capture_output=True, text=True, timeout=60,
    )
    lines = [ln for ln in out.stdout.splitlines() if ln.startswith("{")]
    if not lines and "QRhiGles2: Failed to create context" in out.stderr:
        pytest.skip("no OpenGL on this machine (GitHub's runners have none)")
    assert lines, out.stderr[-2000:]
    return json.loads(lines[-1])


def test_without_a_gpu_the_visualizer_and_frost_fall_back(tmp_path):
    r = _probe(tmp_path, {"QT_QUICK_BACKEND": "software"})
    assert r["gpu"] is False
    assert r["shader_visible"] is False  # the shader can't run here…
    assert r["rect_bars"] == 20  # …so plain bars stand in
    assert r["engine_wanted"] is True  # and they still get levels
    assert r["pane_live"] is False  # frost goes solid: no blur without a GPU


def test_with_a_gpu_the_shader_and_frost_are_used(tmp_path):
    r = _probe(tmp_path, {"QT_QUICK_BACKEND": "rhi", "QSG_RHI_BACKEND": "opengl"})
    assert r["gpu"] is True
    assert r["shader_visible"] is True
    assert r["rect_bars"] == 0
    assert r["pane_live"] is True
