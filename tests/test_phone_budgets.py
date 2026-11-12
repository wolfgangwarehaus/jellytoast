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
