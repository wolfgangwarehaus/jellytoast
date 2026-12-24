"""QML live reload for UI iteration (dev only: ``JT_QML_RELOAD=1``).

When a file under ``quick/qml`` changes, the engine's component cache is
cleared and ``Main.qml`` is loaded again into a NEW window; the old one goes
away once the new one is up. The player core, queue, cast and every bridge
object live outside the window (context properties on the engine), so
playback carries on through a reload. The section and whether Now Playing
was open come back; deeper navigation (an album page) does not.

A QML error keeps the old window and logs the error, so a half-saved file
never takes the app down. ``reload()`` is also reachable over the test
bridge (``dev/qctl.py reload``)."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer

logger = logging.getLogger(__name__)


class QmlLiveReload(QObject):
    def __init__(self, app, engine, qml_dir: Path, main_qml: Path, on_new_window=None):
        super().__init__(app)
        self._app = app
        self._engine = engine
        self._dir = Path(qml_dir)
        self._main = Path(main_qml)
        self._on_new_window = on_new_window
        self.count = 0
        self._watcher = QFileSystemWatcher(self)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        # Editors and rsync write in bursts (temp file, rename): settle first.
        self._timer.setInterval(250)
        self._timer.timeout.connect(self.reload)
        self._watcher.fileChanged.connect(self._changed)
        self._watcher.directoryChanged.connect(self._changed)
        self._watch_all()
        logger.warning("QML live reload ON: watching %s", self._dir)

    def _watch_all(self) -> None:
        # A save by rename drops the path from the watcher: re-add each time.
        paths = [str(self._dir)] + [str(p) for p in sorted(self._dir.glob("*.qml"))]
        have = set(self._watcher.files()) | set(self._watcher.directories())
        missing = [p for p in paths if p not in have]
        if missing:
            self._watcher.addPaths(missing)

    def _changed(self, _path: str) -> None:
        self._timer.start()

    def reload(self) -> bool:
        """Rebuild the window from the QML on disk. False (old window kept)
        when the new QML doesn't load."""
        self._watch_all()
        engine = self._engine
        roots = [r for r in engine.rootObjects() if r is not None]
        old = roots[-1] if roots else None
        state = {}
        if old is not None:
            try:
                state = {
                    "section": old.property("section"),
                    "np": bool(old.findChild(QObject, "nowPlaying").property("shown")),
                }
            except Exception:
                state = {}
        before = len(roots)
        engine.clearComponentCache()
        engine.load(str(self._main))
        roots = [r for r in engine.rootObjects() if r is not None]
        if len(roots) <= before:
            logger.error("QML live reload: the new QML didn't load (errors above); keeping the old window")
            return False
        new = roots[-1]
        if old is not None:
            new.setGeometry(old.geometry())
        self._restore(new, state)
        new.show()
        if old is not None:
            old.hide()
            old.deleteLater()
        self.count += 1
        logger.warning("QML live reload #%d done", self.count)
        if self._on_new_window is not None:
            self._on_new_window(new)
        return True

    @staticmethod
    def _restore(win, state: dict) -> None:
        from PySide6.QtCore import Q_ARG, QMetaObject

        section = state.get("section")
        if section:
            QMetaObject.invokeMethod(win, "showSection", Q_ARG("QVariant", section))
        if state.get("np"):
            np = win.findChild(QObject, "nowPlaying")
            if np is not None:
                QMetaObject.invokeMethod(np, "open")
