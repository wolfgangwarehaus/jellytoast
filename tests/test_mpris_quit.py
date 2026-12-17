"""MPRIS Quit arrives on the D-Bus thread. Quitting from there directly
deadlocked with the window thread (GIL against the window-system flush), so
it has to reach the main thread as a queued call."""

from __future__ import annotations

import subprocess
import sys
import textwrap

import pytest

pytest.importorskip("dbus_next")


def test_quit_from_another_thread_ends_the_app():
    # A process of its own: the failure is a hang, and quit() would end the
    # test session's event loop.
    code = textwrap.dedent(
        """
        import threading
        from PySide6.QtCore import QThread, QTimer
        from PySide6.QtGui import QWindow
        from PySide6.QtWidgets import QApplication
        from jellytoast.media_controls._mpris import MprisRoot

        app = QApplication([])
        win = QWindow()
        win.show()
        seen = []
        app.aboutToQuit.connect(
            lambda: seen.append(QThread.currentThread() is app.thread())
        )
        quit_ = getattr(MprisRoot.Quit, "__wrapped__", MprisRoot.Quit)
        QTimer.singleShot(50, lambda: threading.Thread(target=quit_, args=(None,)).start())
        app.exec()
        assert seen == [True], seen
        print("ended")
        """
    )
    out = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=20,
        env={**__import__("os").environ, "QT_QPA_PLATFORM": "offscreen"},
    )
    assert out.returncode == 0 and "ended" in out.stdout, out.stderr
