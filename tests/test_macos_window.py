"""The Mac window code only touches a window id that really is a Mac view."""

import sys
import types

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QWidget

from jellytoast import macos_window


def _fake_objc(monkeypatch, view):
    asked = []
    objc = types.ModuleType("objc")
    objc.objc_object = lambda c_void_p: asked.append(c_void_p) or view
    monkeypatch.setitem(sys.modules, "objc", objc)
    return asked


def test_a_window_id_that_is_no_mac_view_is_left_alone(qapp, monkeypatch):
    # Offscreen the id is a small number; asking it anything kills the app.
    asked = _fake_objc(monkeypatch, None)
    w = QWidget()
    assert QGuiApplication.platformName() != "cocoa"
    assert macos_window.apply(w) is False
    assert macos_window.ns_view(w) is None and macos_window.ns_window(w) is None
    assert asked == []


def test_a_real_mac_view_gives_its_window(qapp, monkeypatch):
    view = types.SimpleNamespace(window=lambda: "the window")
    asked = _fake_objc(monkeypatch, view)
    monkeypatch.setattr(QGuiApplication, "platformName", staticmethod(lambda: "cocoa"))
    w = QWidget()
    assert macos_window.ns_view(w) is view
    assert macos_window.ns_window(w) == "the window"
    assert asked == [int(w.winId())] * 2
