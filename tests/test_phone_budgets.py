"""The phone UI's memory budgets and defaults (2026-11-11): smaller raw-cover
and mpv caches, the visualizer's songs held in files, and frosted glass
off unless already chosen. The desktop keeps its own values."""

from __future__ import annotations


def test_phone_budgets_shrink_the_caches(qapp, isolated_settings, monkeypatch):
    from jellytoast import ui_helpers
    from jellytoast.player_backend import MpvController
    from jellytoast.quick import _apply_phone_budgets
    from jellytoast.visualizer import QtDecodeTap

    # Desktop values first (and restore them after: class / module state).
    monkeypatch.setattr(ui_helpers, "_RAW_CACHE_BUDGET_BYTES", ui_helpers._RAW_CACHE_BUDGET_BYTES)
    monkeypatch.setattr(MpvController, "DEMUXER_MAX_BYTES", MpvController.DEMUXER_MAX_BYTES)
    monkeypatch.setattr(MpvController, "DEMUXER_MAX_BACK_BYTES", MpvController.DEMUXER_MAX_BACK_BYTES)
    monkeypatch.setattr(QtDecodeTap, "SPOOL_DIR", QtDecodeTap.SPOOL_DIR)
    assert ui_helpers._RAW_CACHE_BUDGET_BYTES == 48 * 1024 * 1024
    assert MpvController.DEMUXER_MAX_BYTES == "100MiB"
    assert QtDecodeTap.SPOOL_DIR is None  # desktop: bodies in RAM

    _apply_phone_budgets()
    assert ui_helpers._RAW_CACHE_BUDGET_BYTES == 16 * 1024 * 1024
    assert MpvController.DEMUXER_MAX_BYTES == "32MiB"
    assert MpvController.DEMUXER_MAX_BACK_BYTES == "8MiB"
    assert QtDecodeTap.SPOOL_DIR and QtDecodeTap.SPOOL_DIR.endswith("visualizer")


def test_frosted_glass_starts_off_on_a_phone_but_a_choice_stays(qapp, isolated_settings):
    from jellytoast.quick import _apply_phone_frost_default
    from jellytoast.settings import get_settings

    st = get_settings()
    st._s.remove("ui/frosted")
    assert st.frosted is True  # the desktop default
    _apply_phone_frost_default()
    assert st.frosted is False  # a phone starts without the blur

    st.frosted = True  # chosen in Settings
    _apply_phone_frost_default()
    assert st.frosted is True  # stays


import os

import pytest


@pytest.fixture
def render_env(monkeypatch, tmp_path):
    from jellytoast import boot_env

    for var in ("JT_RENDER", "QSG_RHI_BACKEND", "QT_QUICK_BACKEND", "PLASMA_PLATFORM",
                "QT_QUICK_CONTROLS_MOBILE", "XDG_CURRENT_DESKTOP"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    return boot_env


def _phone(monkeypatch, be, drm="msm_dpu", icds=("freedreno_icd.aarch64.json",)):
    monkeypatch.setenv("PLASMA_PLATFORM", "phone:handset")
    monkeypatch.setattr(be, "_gpu_drivers", lambda: [drm])
    monkeypatch.setattr(be, "_vulkan_icd_names", lambda: list(icds))


def _clear_qt_env():
    os.environ.pop("QSG_RHI_BACKEND", None)
    os.environ.pop("QT_QUICK_BACKEND", None)


def test_render_switch_overrides(render_env, monkeypatch):
    """JT_RENDER picks Qt Quick's renderer; an exported Qt variable wins."""
    be = render_env
    monkeypatch.setenv("JT_RENDER", "vulkan")
    assert be._apply_render_backend() == "vulkan"
    assert os.environ["QSG_RHI_BACKEND"] == "vulkan"
    _clear_qt_env()
    monkeypatch.setenv("JT_RENDER", "software")
    assert be._apply_render_backend() == "software"
    assert os.environ["QT_QUICK_BACKEND"] == "software"
    monkeypatch.setenv("JT_RENDER", "vulkan")  # QT_QUICK_BACKEND already set
    assert be._apply_render_backend() == "env"
    _clear_qt_env()


def test_auto_is_qts_default_off_a_phone(render_env, monkeypatch):
    be = render_env
    monkeypatch.setattr(be, "_gpu_drivers", lambda: ["msm_dpu"])
    monkeypatch.setattr(be, "_vulkan_icd_names", lambda: ["freedreno_icd.json"])
    assert be._apply_render_backend() == "default"
    assert "QSG_RHI_BACKEND" not in os.environ


def test_auto_prefers_vulkan_on_a_phone_with_a_driver_for_its_gpu(render_env, monkeypatch):
    be = render_env
    _phone(monkeypatch, be)
    assert be._apply_render_backend() == "vulkan"
    _clear_qt_env()
    # A GPU Mesa has no Vulkan driver for, or only lavapipe (software): no.
    _phone(monkeypatch, be, drm="lima", icds=("freedreno_icd.json", "lvp_icd.json"))
    assert be._apply_render_backend() == "default"
    _phone(monkeypatch, be, drm="msm_dpu", icds=("lvp_icd.json",))
    assert be._apply_render_backend() == "default"


def test_a_start_that_never_drew_steps_down_for_good(render_env, monkeypatch):
    be = render_env
    _phone(monkeypatch, be)
    assert be._apply_render_backend() == "vulkan"
    be.mark_render_attempt()  # …and it dies before the first frame
    _clear_qt_env()
    assert be._apply_render_backend() == "opengl"  # stepped down
    be.mark_render_attempt()
    be.render_started()  # OpenGL works
    _clear_qt_env()
    assert be._apply_render_backend() == "opengl"  # and stays
    be.mark_render_attempt()  # OpenGL dies too
    _clear_qt_env()
    assert be._apply_render_backend() == "software"
    _clear_qt_env()


def test_a_normal_start_leaves_no_marker(render_env, monkeypatch, tmp_path):
    be = render_env
    _phone(monkeypatch, be)
    be._apply_render_backend()
    be.mark_render_attempt()
    assert (tmp_path / "jellytoast" / "render-pending").exists()
    be.render_started()
    assert not (tmp_path / "jellytoast" / "render-pending").exists()
    _clear_qt_env()
    assert be._apply_render_backend() == "vulkan"
    _clear_qt_env()


def test_visualizer_feeds_the_shader_directly(qapp, monkeypatch):
    """The bridge sets the shader's uniforms and restarts its glide itself
    each frame (no JS per frame); a destroyed shader is let go."""
    from types import SimpleNamespace

    from PySide6.QtCore import QObject, Slot

    import jellytoast.quick.visualizer as qv
    from jellytoast.quick.visualizer import Visualizer

    # Band frames a 30 fps frame apart, as from the engine: back to back,
    # the second frame came microseconds after the first, eased the bars
    # by less than the "nothing visible changed" step and was skipped.
    clock = {"t": 100.0}

    def _tick():
        clock["t"] += 1 / 30
        return clock["t"]

    monkeypatch.setattr(qv, "time", SimpleNamespace(monotonic=_tick))

    class _Glide(QObject):
        def __init__(self):
            super().__init__()
            self.n = 0

        @Slot()
        def restart(self):
            self.n += 1

    v = Visualizer()
    v._wanted = True  # as if the bars were on screen (no engine needed)
    fx, glide = QObject(), _Glide()
    v.attachShader(fx, glide)
    v._on_bands([0.9] * 32)
    first = fx.property("n0")
    assert first is not None and first.x() > 0 and glide.n == 1
    v._on_bands([0.9] * 32)
    assert fx.property("p0") == first and glide.n == 2  # glides from the last
    v.detachShader(fx)
    v._on_bands([0.1] * 32)
    assert glide.n == 2  # let go
