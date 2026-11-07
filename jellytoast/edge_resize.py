"""Resize a borderless window from its edges and corners."""

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QAbstractButton, QApplication


class ResizeEdgeFilter(QObject):
    """Edge + corner resize for a borderless window (main window, Settings).

    The borderless window is still server-side-decorated (KWin owns the
    real window rect — a `noborder` rule just strips the visible
    chrome), so `startSystemResize` works directly. KWin no longer
    draws resize borders, though, so this filter re-supplies the hit
    detection + cursor feedback the missing decoration would have given.

    Installed on the QApplication so it catches mouse events whatever
    child widget they land on — a content-filling window leaves no
    uncovered edge strip for the window's own handlers to see.
    """

    MARGIN = 6  # single-edge band thickness, logical px
    CORNER = 16  # corner zones are fatter — forgiving diagonal grab

    def __init__(self, window):
        super().__init__(window)
        self._window = window
        self._cursor_on = False

    def eventFilter(self, obj, event):
        et = event.type()
        if et not in (QEvent.Type.MouseMove, QEvent.Type.MouseButtonPress):
            return False
        win = self._window
        if (
            QApplication.activePopupWidget() is not None  # a combo list over the edge
            or win.isMaximized()
            or win.isFullScreen()
            or not win.isVisible()
            or not win.isActiveWindow()
        ):
            self._clear_cursor()
            return False
        local = win.mapFromGlobal(event.globalPosition().toPoint())
        if not win.rect().contains(local):
            self._clear_cursor()
            return False
        edges = self._edges_at(local, win.width(), win.height())
        if edges == Qt.Edge(0):
            self._clear_cursor()
            return False
        # A press/hover landing on an interactive control near the edge
        # — the titlebar's window-control buttons — is a click, not a
        # resize. Let it through.
        if isinstance(win.childAt(local), QAbstractButton):
            self._clear_cursor()
            return False
        if et == QEvent.Type.MouseMove:
            win.setCursor(self._cursor_for(edges))
            self._cursor_on = True
            return False
        if event.button() == Qt.MouseButton.LeftButton:
            handle = win.windowHandle()
            # False where the platform can't (macOS): leave the click alone.
            if handle is not None and handle.startSystemResize(edges):
                return True  # consume — the child under it must not also react
        return False

    def _clear_cursor(self):
        if self._cursor_on:
            self._window.unsetCursor()
            self._cursor_on = False

    def _edges_at(self, pos, w, h):
        m, c = self.MARGIN, self.CORNER
        x, y = pos.x(), pos.y()
        near_l, near_r = x <= c, x >= w - c
        near_t, near_b = y <= c, y >= h - c
        # Corner zones first — generous c-sized boxes for the diagonal.
        if near_l and near_t:
            return Qt.Edge.LeftEdge | Qt.Edge.TopEdge
        if near_r and near_t:
            return Qt.Edge.RightEdge | Qt.Edge.TopEdge
        if near_l and near_b:
            return Qt.Edge.LeftEdge | Qt.Edge.BottomEdge
        if near_r and near_b:
            return Qt.Edge.RightEdge | Qt.Edge.BottomEdge
        # Single edges — tighter m-sized band away from the corners.
        if x <= m:
            return Qt.Edge.LeftEdge
        if x >= w - m:
            return Qt.Edge.RightEdge
        if y <= m:
            return Qt.Edge.TopEdge
        if y >= h - m:
            return Qt.Edge.BottomEdge
        return Qt.Edge(0)

    @staticmethod
    def _cursor_for(edges):
        left, right = Qt.Edge.LeftEdge, Qt.Edge.RightEdge
        top, bottom = Qt.Edge.TopEdge, Qt.Edge.BottomEdge
        if edges in (left | top, right | bottom):
            return Qt.CursorShape.SizeFDiagCursor
        if edges in (right | top, left | bottom):
            return Qt.CursorShape.SizeBDiagCursor
        if edges in (left, right):
            return Qt.CursorShape.SizeHorCursor
        return Qt.CursorShape.SizeVerCursor
