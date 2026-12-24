"""QML live reload (JT_QML_RELOAD=1, dev only): a rebuilt window, the same
engine and bridge objects, the section back, and a broken file keeps the
old window."""

from __future__ import annotations

import shutil

from jellytoast.quick import QML_DIR
from jellytoast.quick.live_reload import QmlLiveReload


def test_reload_rebuilds_the_window_and_keeps_the_section(quick, qapp, tmp_path):
    qml = tmp_path / "qml"
    shutil.copytree(QML_DIR, qml)
    reloader = QmlLiveReload(qapp, quick.engine, qml, qml / "Main.qml")
    old = quick.window
    quick.eval("win.showSection('artist')")
    quick.wait_idle()

    assert reloader.reload() is True
    quick._window = None
    assert quick.window is not old
    quick.wait_idle()
    assert quick.eval("win.section") == "artist"
    assert reloader.count == 1

    # A broken file: the window stays, nothing new is made.
    (qml / "Main.qml").write_text("garbage {")
    keep = quick.window
    assert reloader.reload() is False
    assert quick.window is keep
    for r in quick.engine.rootObjects()[:-1]:
        r.deleteLater()
