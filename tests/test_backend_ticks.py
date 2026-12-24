"""Per-tick playback work kept cheap (2026-11-11, phone CPU): mpv's time-pos
is passed on per 100 ms of movement (or a backward jump), the crossfade
check is cached until a setting changes, the resume position is saved every
30 s plus on pause / stop / quit, and the radio fallback fetch runs on the
worker, not the GUI thread."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock


class _Sig:
    def __init__(self):
        self.calls = []

    def emit(self, *a):
        self.calls.append(a)

    def connect(self, *a, **k):
        pass


class _Handle:
    """Records the observers _attach_handle_observers registers."""

    def __init__(self):
        self.obs = {}

    def property_observer(self, name):
        def deco(fn):
            self.obs[name] = fn
            return fn

        return deco

    def event_callback(self, name):
        def deco(fn):
            self.obs[name] = fn
            return fn

        return deco


def _controller():
    from jellytoast.player_backend import MpvController

    ctrl = MpvController.__new__(MpvController)
    for name in (
        "_emit_position", "_emit_duration", "_emit_paused", "_emit_ended",
        "_emit_play_error", "_emit_bitrate", "_emit_streaming_info", "_emit_radio_title",
    ):
        setattr(ctrl, name, _Sig())
    return ctrl


def test_time_pos_is_passed_on_per_100ms_or_on_a_backward_jump(qapp):
    ctrl = _controller()
    handle = _Handle()
    ctrl._mpv = handle
    try:
        ctrl._attach_handle_observers(handle)
    except AttributeError:
        pass  # observers after time-pos may want signals this stub lacks
    on_time = handle.obs["time-pos"]
    for i in range(50):  # mpv ticking every 20 ms for a second
        on_time("time-pos", 10.0 + i * 0.02)
    sent = [c[0] for c in ctrl._emit_position.calls]
    assert 9 <= len(sent) <= 11  # ~10 per second, not 50
    on_time("time-pos", 3.0)  # a seek back: through at once
    assert ctrl._emit_position.calls[-1] == (3000,)
    on_time("time-pos", 3.05)  # 50 ms later: held
    assert ctrl._emit_position.calls[-1] == (3000,)
    on_time("time-pos", None)  # mpv's "no value": ignored
    assert ctrl._emit_position.calls[-1] == (3000,)


def test_crossfade_check_is_cached_until_a_setting_changes(qapp):
    from jellytoast.player_backend import MpvController

    ctrl = MpvController.__new__(MpvController)
    reads = []

    class _S:
        @property
        def crossfade_enabled(self):
            reads.append("cf")
            return False

        audio_output_device = "auto"

    ctrl.settings = _S()
    for _ in range(20):
        assert ctrl._crossfade_possible() is False
    assert reads == ["cf"]  # read once, not per tick
    ctrl._forget_crossfade_possible(True)  # bus.crossfade_changed
    ctrl._crossfade_possible()
    assert reads == ["cf", "cf"]


def test_resume_position_saved_every_30s_and_on_pause(qapp, monkeypatch):
    import jellytoast.player_backend as pb
    from jellytoast.player_backend import MpvController

    np = SimpleNamespace(item_id="t1", duration=600_000, position=0, is_paused=False)
    monkeypatch.setattr(pb, "get_now_playing", lambda: np)
    writes = []

    class _S:
        def __setattr__(self, k, v):
            writes.append((k, v))

    ctrl = MpvController.__new__(MpvController)
    ctrl.settings = _S()
    ctrl.bus = SimpleNamespace(position_updated=_Sig())
    ctrl._current_duration_ms = 600_000
    ctrl._sleep_pending_eot = False
    ctrl._arm_sleep_eot_fade_if_due = lambda ms, n: None
    ctrl._ensure_crossfader = lambda: None
    ctrl._report_progress = MagicMock()
    ctrl._last_reported_position_ms = -1

    for ms in range(0, 60_001, 100):  # a minute of ticks
        np.position = ms
        ctrl._on_position(ms)
    saved = [v for k, v in writes if k == "saved_position_ms"]
    assert saved == [0, 30_000, 60_000]  # not every 5 s
    np.position = 61_234
    ctrl._persist_position()  # what pause / stop / quit call
    assert [v for k, v in writes if k == "saved_position_ms"][-1] == 61_234


def test_radio_fallback_fetch_is_not_in_the_gui_callback():
    """An empty radio batch falls back to random library items inside the
    worker that fetched it (_maybe_refill_radio's _fetch); the GUI-thread
    result callback must not call the provider (a blocking network call)."""
    import inspect

    import jellytoast.queue_manager as qm_mod

    assert "get_random_audio_items" in inspect.getsource(qm_mod.QueueManager._maybe_refill_radio)
    assert "get_random_audio_items" not in inspect.getsource(qm_mod.QueueManager._on_refill_result)
