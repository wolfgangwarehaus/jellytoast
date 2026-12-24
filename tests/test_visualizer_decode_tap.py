"""QtDecodeTap — THE visualizer audio source (all platforms).

An in-process QtMultimedia decode of the playing stream, consumer-paced
against mpv's position clock with wall-time extrapolation between
ticks. Serves every output mode — shared, bit-perfect, ALSA-direct —
identically. The Qt plumbing (download-complete body, QBuffer source)
is exercised live; these tests feed PCM straight into the hand-off
queue and pin the windowing + pacing + seek-signalling contract.
"""

from __future__ import annotations

import pytest

np = pytest.importorskip("numpy")

from jellytoast.visualizer import (  # noqa: E402
    _FFT_WINDOW,
    QtDecodeTap,
    _pcm_to_mono_float,
)

QtMultimedia = pytest.importorskip("PySide6.QtMultimedia")
_SF = QtMultimedia.QAudioFormat.SampleFormat


def _fake_np(url="http://srv/stream.flac?x=1", pos=42_000, duration=180_000):
    from types import SimpleNamespace

    return SimpleNamespace(stream_url=url, position=pos, duration=duration)


def test_engine_owns_single_parallel_tap(qapp, isolated_settings, monkeypatch):
    """One tap, every platform: the engine's only owned source is the
    parallel decode, fed directly to the FFT worker."""
    import jellytoast.visualizer as vis

    monkeypatch.setattr(vis, "get_now_playing", lambda: _fake_np())
    monkeypatch.setattr(vis.QtDecodeTap, "_begin_decode", lambda self, ms: None)
    engine = vis.VisualizerEngine()
    try:
        assert engine._owned_tap is engine._parallel_tap
        assert engine._tap is engine._parallel_tap
    finally:
        engine.stop(fast=True)


def test_engine_seeds_inflight_track_and_serves_on_start(
    qapp, isolated_settings, monkeypatch
):
    """Engine is lazy-built mid-track (visualizer opened during
    playback): it must seed source state from the live session and feed
    the tap at start(), or bars stay flat until the next track change."""
    import jellytoast.visualizer as vis

    fake = _fake_np()
    monkeypatch.setattr(vis, "get_now_playing", lambda: fake)
    monkeypatch.setattr(vis.QtDecodeTap, "_begin_decode", lambda self, ms: None)
    engine = vis.VisualizerEngine()
    try:
        assert engine._last_np is fake
        assert engine._last_pos_ms == 42_000
        engine.start()
        assert engine._parallel_tap._source == fake.stream_url
        assert engine._parallel_tap._target_ms == 42_000
    finally:
        engine.stop(fast=True)


# ── QtDecodeTap — the in-process default tap ────────────────────────────────
# Same pacing contract as the ffmpeg tap; the decode plumbing is Qt-side
# (covered by the live app), so these tests feed PCM straight into the
# hand-off queue and exercise windowing + pacing + seek signalling.


def _qtap(qapp, *, start_ms=0):

    clock = {"t": 100.0}
    t = QtDecodeTap(sample_rate=44100, now_fn=lambda: clock["t"])
    t._clock = clock  # test hook
    t._started = True
    t._source = "http://srv/stream"
    t._target_ms = start_ms
    t._anchor_samples = int(start_ms * 44.1)
    return t


def _feed(t, n_samples):
    arr = np.zeros(n_samples, dtype=np.float32)
    with t._lock:
        t._chunks.append(arr)
        t._buffered += n_samples


def test_qt_tap_assembles_windows_across_chunks(qapp):
    t = _qtap(qapp, start_ms=10_000)
    for n in (1000, 1000, 1000):  # 3000 samples in odd-sized chunks
        _feed(t, n)
    out = t()
    assert out is not None and len(out) == _FFT_WINDOW
    assert t._consumed == _FFT_WINDOW
    # remainder (3000 - 2048 = 952) must survive as the pending head
    assert t._pending is not None and t._pending.size == 952


def test_qt_tap_insufficient_buffer_returns_none(qapp):
    t = _qtap(qapp, start_ms=10_000)
    _feed(t, 100)
    assert t() is None


def test_qt_tap_holds_last_window_when_ahead(qapp):
    t = _qtap(qapp, start_ms=10_000)
    _feed(t, _FFT_WINDOW * 2)
    first = t()
    assert first is not None
    t._consumed = _FFT_WINDOW * 10  # force ahead-of-clock
    assert t() is first  # hold while playing
    t.set_paused(True)
    assert t() is None  # decay while paused


def test_qt_tap_extrapolates_clock(qapp):
    t = _qtap(qapp, start_ms=10_000)
    t.set_target_ms(10_000)
    _feed(t, _FFT_WINDOW * 20)
    t._consumed = _FFT_WINDOW * 10  # ahead of the frozen tick
    assert t() is None  # nothing cached, clock frozen
    t._clock["t"] = 100.6  # wall time advances, no position tick
    assert t() is not None


def test_qt_tap_seek_emits_single_restart_request(qapp):
    t = _qtap(qapp, start_ms=10_000)
    fired = []
    t._restart_requested.connect(lambda: fired.append(1))
    _feed(t, _FFT_WINDOW)
    assert t() is not None  # deliver once — arms the seek heuristic
    t.set_target_ms(90_000)  # a real forward seek, decode far behind
    t()
    t()
    t()
    # queued connection → the GUI slot hasn't run, so the pending guard
    # must keep this to ONE emission across repeated worker ticks
    assert t._restart_pending is True
    qapp.processEvents()  # deliver the queued signal
    assert len(fired) == 1


def test_qt_tap_forward_gap_before_first_delivery_does_not_restart(qapp):
    """A fresh decode that hasn't delivered yet is (probably) still
    downloading — the behind-the-clock gap is the download running
    long, and restarting would re-download from scratch in a loop."""
    t = _qtap(qapp, start_ms=0)
    t.set_target_ms(10_000)  # clock far ahead, nothing delivered yet
    assert t() is None
    assert t._restart_pending is False


def test_qt_tap_backward_seek_restarts_even_before_delivery(qapp):
    """An AHEAD gap can only be a genuine backward seek (a download
    lag always shows behind) — and it must restart, not hold: the hold
    branch would freeze the bars for the length of the jump."""
    t = _qtap(qapp, start_ms=120_000)  # decode anchored at 2:00
    t.set_target_ms(5_000)  # user seeks back to 0:05
    _feed(t, _FFT_WINDOW)
    t()
    assert t._restart_pending is True


def test_qt_tap_set_source_resets_state(qapp):
    t = _qtap(qapp, start_ms=0)
    _feed(t, _FFT_WINDOW * 3)
    assert t() is not None
    t._started = False  # block _begin_decode from touching Qt plumbing
    t.set_source("http://srv/next", start_ms=5_000)
    assert t._buffered == 0 and t._pending is None
    assert t._last_window is None
    assert t._target_ms == 5_000
    assert t._target_set_s > 0  # clock armed at push


# ── PCM byte-buffer → mono float32 (format-aware, partial-buffer safe) ───────
# Some backends (notably Windows WMF) re-negotiate the requested Float/mono
# to Int16/Int32/UInt8 and/or stereo; reading those as float32 = blank bars.
# And a torn buffer (24-bit re-negotiation, short final read) must not crash
# the bufferReady GUI slot. These pin both — pure numpy, no Qt needed at run.


class TestPcmToMonoFloat:
    def test_int16_normalises_to_unit_range(self, qapp):
        raw = np.array([0, 16384, -16384, 32767], dtype="<i2").tobytes()
        out = _pcm_to_mono_float(raw, _SF.Int16, 1)
        assert out.dtype == np.float32 and out.size == 4
        assert abs(out[1] - 0.5) < 1e-3 and abs(out[2] + 0.5) < 1e-3

    def test_int32_and_uint8_paths(self, qapp):
        i32 = np.array([0, 2**30], dtype="<i4").tobytes()  # 2**30 = half of 2**31
        out = _pcm_to_mono_float(i32, _SF.Int32, 1)
        assert out.size == 2 and abs(out[1] - 0.5) < 1e-3
        # UInt8 is centred at 128.
        u8 = np.array([128, 255, 0], dtype=np.uint8).tobytes()
        out = _pcm_to_mono_float(u8, _SF.UInt8, 1)
        assert out.size == 3 and abs(out[0]) < 1e-3 and out[1] > 0 and out[2] < 0

    def test_float_passthrough_is_unscaled(self, qapp):
        raw = np.array([0.0, 0.25, -1.0], dtype=np.float32).tobytes()
        out = _pcm_to_mono_float(raw, _SF.Float, 1)
        assert out.size == 3 and abs(out[1] - 0.25) < 1e-6 and abs(out[2] + 1.0) < 1e-6

    def test_stereo_downmix_to_mono(self, qapp):
        # L/R pairs: (1.0, 0.0) → 0.5, (0.5, 0.5) → 0.5.
        raw = np.array([1.0, 0.0, 0.5, 0.5], dtype=np.float32).tobytes()
        out = _pcm_to_mono_float(raw, _SF.Float, 2)
        assert out.size == 2
        assert abs(out[0] - 0.5) < 1e-6 and abs(out[1] - 0.5) < 1e-6

    def test_truncated_buffer_is_trimmed_not_raised(self, qapp):
        # 7 bytes is not a whole multiple of int32's 4-byte sample (a 24-bit
        # WMF re-negotiation / torn final buffer). Must trim, never raise.
        out = _pcm_to_mono_float(b"\x00\x01\x02\x03\x04\x05\x06", _SF.Int32, 1)
        assert out.dtype == np.float32 and out.size == 1  # trailing 3 bytes dropped

    def test_sub_itemsize_buffer_returns_empty(self, qapp):
        # Fewer bytes than one sample → empty array, so _drain skips it.
        out = _pcm_to_mono_float(b"\x00\x01\x02", _SF.Int32, 1)
        assert out.size == 0


def test_engine_default_tap_is_qt(qapp, isolated_settings, monkeypatch):
    import jellytoast.visualizer as vis

    monkeypatch.setattr(vis, "get_now_playing", lambda: _fake_np())
    monkeypatch.setattr(vis.QtDecodeTap, "_begin_decode", lambda self, ms: None)
    engine = vis.VisualizerEngine()
    try:
        assert isinstance(engine._parallel_tap, vis.QtDecodeTap)
        assert engine._tap is engine._parallel_tap
    finally:
        engine.stop(fast=True)


def test_qt_tap_extrapolation_freezes_while_paused(qapp):
    t = _qtap(qapp, start_ms=10_000)
    t.set_target_ms(10_000)
    t.set_paused(True)
    _feed(t, _FFT_WINDOW * 20)
    t._consumed = _FFT_WINDOW * 10
    t._clock["t"] = 100.6
    assert t() is None  # paused: target frozen at the last tick


def test_qt_tap_extrapolation_is_capped(qapp):
    """A stalled position feed (not paused) must not run away — the
    extrapolated clock stops _EXTRAPOLATE_CAP_S past the last tick."""
    t = _qtap(qapp, start_ms=10_000)
    t.set_target_ms(10_000)
    _feed(t, _FFT_WINDOW)
    assert t() is not None  # deliver once so the seek heuristic arms
    t._consumed = int(3.0 * 44100)  # ~3s ahead; cap is 2s
    t._clock["t"] = 100.0 + 120.0
    out = t()
    assert out is t._last_window  # held, never read past the cap
    assert t._restart_pending is False  # ahead-but-capped isn't a seek


def test_qt_tap_resume_reanchors_extrapolation(qapp):
    """Pause wall-time must not count as playback progress."""
    t = _qtap(qapp, start_ms=10_000)
    t.set_target_ms(10_000)
    t.set_paused(True)
    t._clock["t"] = 100.0 + 60.0  # a minute paused
    t.set_paused(False)  # re-anchors at t=160
    _feed(t, _FFT_WINDOW * 20)
    t._consumed = _FFT_WINDOW * 10  # ~0.46s ahead
    held = t()
    assert held is None or held is t._last_window  # no fresh read yet
    t._clock["t"] = 160.6
    assert t() is not None  # 600ms after resume → aligned again


def test_qt_tap_live_mode_skips_sync(qapp):
    t = _qtap(qapp, start_ms=0)
    t._live = True
    t._target_ms = -1
    _feed(t, _FFT_WINDOW)
    assert t() is not None


def test_qt_tap_clear_drops_source(qapp):
    t = _qtap(qapp, start_ms=0)
    _feed(t, _FFT_WINDOW)
    t.clear()
    assert t._source == ""
    assert t() is None


# ── Track-change consistency (the "fade-out / won't spin up" fixes) ──────────


def test_qt_tap_set_source_dedups_identical_url(qapp, monkeypatch):
    """Track-change fires playback_started twice → set_source twice with the
    SAME url. The second call must NOT teardown + refetch the in-flight body
    (doubled time-to-first-bars); it collapses to a target update."""
    t = _qtap(qapp, start_ms=0)
    t._started = False  # keep _begin_decode off the Qt plumbing
    t._source = "http://srv/stream"
    t._reply = object()  # pretend a body download is in flight
    teardowns = []
    monkeypatch.setattr(t, "_teardown_decode", lambda: teardowns.append(1))
    # Same url while a download is live → dedup: no teardown, target updated.
    t.set_source("http://srv/stream", start_ms=5_000)
    assert teardowns == []
    assert t._reply is not None  # in-flight download preserved
    assert t._target_ms == 5_000  # target still advanced
    # A genuinely different url falls through to a full teardown.
    t.set_source("http://srv/other", start_ms=0)
    assert teardowns == [1]


def test_qt_tap_set_source_relive_flag_breaks_dedup(qapp, monkeypatch):
    """A same-url re-source that flips the live flag (radio) must re-source,
    not no-op — the live/timed decode paths differ."""
    t = _qtap(qapp, start_ms=0)
    t._started = False
    t._source = "http://srv/stream"
    t._body = object()
    t._live = False
    teardowns = []
    monkeypatch.setattr(t, "_teardown_decode", lambda: teardowns.append(1))
    t.set_source("http://srv/stream", start_ms=0, live=True)
    assert teardowns == [1]


def test_qt_tap_no_restart_while_body_download_in_flight(qapp):
    """During the per-track download window the stale anchor makes `lead`
    huge — but a restart only no-ops against the live reply, so the seek
    heuristic must stay quiet until the body lands (reply is None)."""
    t = _qtap(qapp, start_ms=0)
    t._delivered_since_begin = True
    t._consumed = _FFT_WINDOW * 100  # stale, far ahead of the new target
    t.set_target_ms(0)
    t._reply = object()  # body download in flight
    fired = []
    t._restart_requested.connect(lambda: fired.append(1))
    _feed(t, _FFT_WINDOW)
    t()
    t()
    t()
    assert t._restart_pending is False
    qapp.processEvents()
    assert fired == []


def test_qt_tap_retry_begin_drops_superseded_source(qapp, monkeypatch):
    """A retry scheduled for a track that has since changed must be dropped,
    not decode a stale url over the current track."""
    t = _qtap(qapp, start_ms=0)
    t._source = "http://srv/new"
    t._dec = None
    t._reply = None
    began = []
    monkeypatch.setattr(t, "_begin_decode", lambda ms: began.append(ms))
    t._retry_begin("http://srv/old")  # superseded
    assert began == []
    t._retry_begin("http://srv/new")  # still current
    assert began == [0]
    t._retry_begin()  # zero-arg back-compat still works
    assert began == [0, 0]


def test_qt_tap_body_fetch_sets_transfer_timeout(qapp, monkeypatch):
    """The body GET must carry a transfer timeout so a stalled socket aborts
    (→ finished(error) → retry) instead of hanging the tap forever."""
    import jellytoast.async_io as aio

    captured = {}

    class _FakeSig:
        def connect(self, *a, **k):
            pass

    class _FakeReply:
        def __init__(self):
            self.readyRead = _FakeSig()
            self.finished = _FakeSig()

    class _FakeQNAM:
        def get(self, req):
            captured["timeout"] = req.transferTimeout()
            return _FakeReply()

    monkeypatch.setattr(aio, "get_qnam", lambda: _FakeQNAM())
    t = _qtap(qapp, start_ms=0)
    t._source = "http://srv/stream.flac"
    t._body = None
    t._begin_decode(0)
    assert captured.get("timeout") == 15000


def test_engine_skips_tap_push_while_casting_and_rearms_on_uncast(
    qapp, isolated_settings, monkeypatch
):
    """While casting the local decode is wasted (output is zeroed), so the
    engine skips the push; uncast re-arms the held track so local bars snap
    back instead of staying flat until the next track change."""
    import jellytoast.visualizer as vis

    monkeypatch.setattr(vis.QtDecodeTap, "_begin_decode", lambda self, ms: None)
    monkeypatch.setattr(vis, "get_now_playing", lambda: None)
    pushes = []
    monkeypatch.setattr(
        vis.VisualizerEngine,
        "_push_source",
        staticmethod(lambda tap, np_obj, pos: pushes.append(np_obj)),
    )
    engine = vis.VisualizerEngine()
    engine._started = True  # _on_cast_stopped's re-arm is gated on this
    engine._cast_active = True

    np_obj = _fake_np()
    engine._on_vis_playback_started(np_obj)
    assert pushes == []  # no decode while casting

    engine._on_cast_stopped()
    assert pushes == [np_obj]  # re-armed from the held track


def test_engine_natural_track_end_keeps_next_tracks_source(
    qapp, isolated_settings, monkeypatch
):
    """A natural track end: the queue manager's playback_ended slot (connected
    first) advances and emits playback_started for the NEXT track before the
    engine sees playback_ended. That ended must not clear the new source, or
    the bars go flat after every gapless advance."""
    import jellytoast.visualizer as vis
    from jellytoast.player_state import PlayerBus

    monkeypatch.setattr(vis.QtDecodeTap, "_begin_decode", lambda self, ms: None)
    monkeypatch.setattr(vis, "get_now_playing", lambda: None)
    engine = vis.VisualizerEngine()
    try:
        engine.start()
        nxt = _fake_np(url="http://srv/next.flac", pos=0)
        bus = PlayerBus.get()
        bus.playback_started.emit(nxt)
        bus.playback_ended.emit()
        assert engine._parallel_tap._source == nxt.stream_url
        bus.playback_stopped.emit()  # a real stop still silences it
        assert engine._parallel_tap._source == ""
    finally:
        engine.stop(fast=True)


def test_engine_watchdog_resyncs_to_playing_track(qapp, isolated_settings, monkeypatch):
    """Position ticks arriving for a track the tap doesn't know about (a
    missed signal) → the watchdog points the tap at it."""
    import jellytoast.visualizer as vis

    playing = _fake_np(url="http://srv/playing.flac")
    monkeypatch.setattr(vis.QtDecodeTap, "_begin_decode", lambda self, ms: None)
    monkeypatch.setattr(vis, "get_now_playing", lambda: None)
    engine = vis.VisualizerEngine()
    try:
        engine.start()
        assert engine._parallel_tap._source == ""
        monkeypatch.setattr(vis, "get_now_playing", lambda: playing)
        engine._on_vis_position(50_000)
        engine._on_watchdog()
        assert engine._parallel_tap._source == playing.stream_url
    finally:
        engine.stop(fast=True)


def test_engine_watchdog_heals_a_stalled_tap_only_while_playing(
    qapp, isolated_settings, monkeypatch
):
    import jellytoast.visualizer as vis

    playing = _fake_np()
    monkeypatch.setattr(vis.QtDecodeTap, "_begin_decode", lambda self, ms: None)
    monkeypatch.setattr(vis, "get_now_playing", lambda: playing)
    heals = []
    monkeypatch.setattr(vis.QtDecodeTap, "heal", lambda self: heals.append(1))
    engine = vis.VisualizerEngine()
    try:
        engine.start()
        tap = engine._parallel_tap
        tap._last_progress_s = tap._now() - 10.0  # quiet for 10 s
        engine._on_watchdog()
        assert heals == []  # no position ticks → not playing → leave it
        engine._on_vis_position(50_000)
        engine._on_watchdog()
        assert heals == [1]
        engine._on_watchdog()
        assert heals == [1]  # cooldown
    finally:
        engine.stop(fast=True)


def test_qt_tap_stop_keeps_body_for_a_quick_return(qapp):
    """Hiding the visualizer drops the decoder but keeps the downloaded body,
    so coming back decodes from RAM instead of re-fetching the file."""
    from PySide6.QtCore import QByteArray

    t = _qtap(qapp)
    t._body = QByteArray(b"flac")
    t.stop()
    assert t._body is not None and not t._started
    t.set_source("http://srv/other")  # a new track while hidden drops it
    assert t._body is None


# ── next-track body (fetched ahead so a track change decodes from RAM) ──


class _Sig:
    def __init__(self):
        self.slots = []

    def connect(self, f, *a, **k):
        self.slots.append(f)

    def fire(self):
        for f in list(self.slots):
            f()


class _Reply:
    def __init__(self, url):
        from PySide6.QtNetwork import QNetworkReply

        self.url = url
        self.readyRead = _Sig()
        self.finished = _Sig()
        self.data = b""
        self.aborted = False
        self._err = QNetworkReply.NetworkError.NoError

    def readAll(self):
        d, self.data = self.data, b""
        return d

    def error(self):
        return self._err

    def errorString(self):
        return ""

    def abort(self):
        from PySide6.QtNetwork import QNetworkReply

        self.aborted = True
        self._err = QNetworkReply.NetworkError.OperationCanceledError

    def deleteLater(self):
        pass

    def finish(self, body=b"FLACDATA"):
        self.data = body
        self.finished.fire()


@pytest.fixture
def fake_net(monkeypatch):
    import jellytoast.async_io as aio

    replies = []

    class _QNAM:
        def get(self, req):
            r = _Reply(req.url().toString())
            replies.append(r)
            return r

    monkeypatch.setattr(aio, "get_qnam", lambda: _QNAM())
    return replies


def _tap_with_body(qapp, monkeypatch, url="http://srv/a.flac"):
    from PySide6.QtCore import QByteArray

    t = QtDecodeTap()
    starts = []
    monkeypatch.setattr(t, "_start_decoder", lambda ms: starts.append((t._source, ms)))
    t._started = True
    t._source = url
    t._body = QByteArray(b"CURRENT")
    return t, starts


def test_next_body_is_fetched_ahead_and_adopted_on_change(qapp, monkeypatch, fake_net):
    t, starts = _tap_with_body(qapp, monkeypatch)
    t.prefetch_next("http://srv/b.flac")
    assert [r.url for r in fake_net] == ["http://srv/b.flac"]  # link free: fetch now
    fake_net[0].finish(b"NEXT")
    assert t._next_body is not None
    t.set_source("http://srv/b.flac", start_ms=0)
    # No new download: the held body decodes straight away.
    assert len(fake_net) == 1
    assert bytes(t._body.data()) == b"NEXT"
    assert starts == [("http://srv/b.flac", 0)]
    assert t._next_url == "" and t._next_body is None


def test_next_body_in_flight_hands_over_when_it_lands(qapp, monkeypatch, fake_net):
    t, starts = _tap_with_body(qapp, monkeypatch)
    t.prefetch_next("http://srv/b.flac")
    t.set_source("http://srv/b.flac", start_ms=0)
    assert len(fake_net) == 1 and starts == []  # waits for the fetch already going
    # The queue announces the track after next straight away: that must
    # not cancel the fetch the playing track is waiting on (it did: no
    # bars after a change made mid-fetch).
    t.prefetch_next("http://srv/c.flac")
    assert not fake_net[0].aborted
    # The duplicate playback_started (same np) mustn't restart anything.
    t.set_source("http://srv/b.flac", start_ms=0)
    assert not fake_net[0].aborted and len(fake_net) == 1
    t.set_target_ms(3000)
    fake_net[0].finish(b"NEXT")
    assert bytes(t._body.data()) == b"NEXT"
    assert starts == [("http://srv/b.flac", 3000)]  # decodes at the live spot
    # …and then the link is free for c.
    assert [r.url for r in fake_net] == ["http://srv/b.flac", "http://srv/c.flac"]


def test_promoted_fetch_failing_falls_back_to_a_normal_fetch(qapp, monkeypatch, fake_net):
    t, starts = _tap_with_body(qapp, monkeypatch)
    t.prefetch_next("http://srv/b.flac")
    t.set_source("http://srv/b.flac", start_ms=0)
    fake_net[0].abort()
    fake_net[0].finish(b"")
    assert [r.url for r in fake_net] == ["http://srv/b.flac", "http://srv/b.flac"]


def test_skipping_elsewhere_drops_the_next_fetch(qapp, monkeypatch, fake_net):
    t, starts = _tap_with_body(qapp, monkeypatch)
    t.prefetch_next("http://srv/b.flac")
    t.set_source("http://srv/c.flac", start_ms=0)
    assert fake_net[0].aborted
    assert t._next_url == ""
    assert [r.url for r in fake_net] == ["http://srv/b.flac", "http://srv/c.flac"]


def test_next_fetch_waits_for_the_current_body(qapp, monkeypatch, fake_net):
    t, _starts = _tap_with_body(qapp, monkeypatch)
    t._body = None
    t._reply = object()  # the current body is still downloading
    t.prefetch_next("http://srv/b.flac")
    assert fake_net == []  # doesn't compete with the current track's download


def test_next_body_matches_by_track_id_not_url(qapp, monkeypatch, fake_net):
    """Each built Subsonic stream URL carries a fresh salt/token, so the URL
    announced as next never equals the one that then plays: match by id."""
    t, starts = _tap_with_body(qapp, monkeypatch)
    t.prefetch_next("http://srv/stream?id=b&s=salt1", key="b")
    t.prefetch_next("http://srv/stream?id=b&s=salt2", key="b")  # re-announced
    assert len(fake_net) == 1  # same track: no second fetch
    fake_net[0].finish(b"NEXT")
    t.set_source("http://srv/stream?id=b&s=salt3", start_ms=0, key="b")
    assert len(fake_net) == 1
    assert bytes(t._body.data()) == b"NEXT"
    assert starts == [("http://srv/stream?id=b&s=salt3", 0)]


@pytest.mark.parametrize("hz", [30, 50, 60])
def test_qt_tap_keeps_pace_with_the_clock_at_any_tick_rate(qapp, hz):
    """Every tick analyses the audio at the play position: a fresh frame
    each time (no held repeats from racing ahead) and no drift — the old
    one-window-per-tick consumed 1.4x realtime at 30 Hz and stuttered."""
    t = _qtap(qapp, start_ms=10_000)
    t.set_target_ms(10_000)
    _feed(t, 44100 * 5)
    held = 0
    last = None
    for i in range(hz * 3):  # three seconds of ticks
        t._clock["t"] += 1.0 / hz
        if i % (hz // 4) == 0:  # position ticks ~4x a second, like mpv's
            t.set_target_ms(10_000 + int((t._clock["t"] - 100.0) * 1000))
        out = t()
        assert out is not None and len(out) == _FFT_WINDOW
        held += out is last
        last = out
    assert held == 0
    target = int((10_000 + 3_000) * 44.1)
    have = t._anchor_samples + t._consumed
    assert abs(have - (target + _FFT_WINDOW)) < 44100 * 0.05  # within 50 ms


def test_engine_watchdog_leaves_a_fresh_pause_alone(qapp, isolated_settings, monkeypatch):
    """The last position tick lands just after a pause: the watchdog must
    not read that as a missed resume and un-pause the tap (bars held up
    while paused)."""
    import jellytoast.visualizer as vis

    playing = _fake_np()
    monkeypatch.setattr(vis.QtDecodeTap, "_begin_decode", lambda self, ms: None)
    monkeypatch.setattr(vis, "get_now_playing", lambda: playing)
    engine = vis.VisualizerEngine()
    try:
        engine.start()
        tap = engine._parallel_tap
        engine._on_vis_position(50_000)
        playing.is_paused = True
        tap.set_paused(True)
        engine._on_vis_position(50_100)  # the straggler tick
        engine._on_watchdog()
        assert tap._paused is True
    finally:
        engine.stop(fast=True)


def test_drain_skips_whole_buffers_without_converting_them(qapp, monkeypatch):
    """A restart decodes from the top and discards up to the play position:
    whole buffers before it are dropped by frame count, never converted."""
    from PySide6.QtCore import QByteArray
    from PySide6.QtMultimedia import QAudioBuffer, QAudioFormat

    import jellytoast.visualizer as vis

    fmt = QAudioFormat()
    fmt.setSampleRate(44100)
    fmt.setChannelCount(1)
    fmt.setSampleFormat(QAudioFormat.SampleFormat.Float)

    def buf(vals):
        return QAudioBuffer(QByteArray(np.asarray(vals, dtype=np.float32).tobytes()), fmt)

    class _Dec:
        def __init__(self, bufs):
            self.bufs = bufs

        def bufferAvailable(self):  # noqa: N802
            return bool(self.bufs)

        def read(self):
            return self.bufs.pop(0)

    converted = []
    real = vis._pcm_to_mono_float
    monkeypatch.setattr(vis, "_pcm_to_mono_float", lambda *a: converted.append(1) or real(*a))
    t = _qtap(qapp)
    t._dec = _Dec([buf([0] * 8), buf([0] * 8), buf([1, 2, 3, 4, 5, 6, 7, 8])])
    t._skip_remaining = 19  # two whole buffers, then 3 samples into the third
    t._drain()
    assert len(converted) == 1  # only the buffer holding the play position
    assert t._skip_remaining == 0
    assert t._buffered == 5
    assert list(t._chunks[0]) == [4, 5, 6, 7, 8]


def test_bodies_can_live_in_files_not_ram(qapp, monkeypatch, fake_net, tmp_path):
    """The phone UI holds downloaded bodies in files (SPOOL_DIR): the next
    track's lands in a file, is adopted on the change, the decoder reads it
    from disk, and the file goes when the body is dropped."""
    import gc

    import jellytoast.visualizer as vis

    monkeypatch.setattr(vis.QtDecodeTap, "SPOOL_DIR", str(tmp_path))
    t, starts = _tap_with_body(qapp, monkeypatch)
    t.prefetch_next("http://srv/b.flac")
    fake_net[0].finish(b"NEXT-AUDIO")
    body = t._next_body
    assert isinstance(body, vis._FileBody) and body.size() == 10
    assert open(body.path, "rb").read() == b"NEXT-AUDIO"
    path = body.path
    del body
    t.set_source("http://srv/b.flac", start_ms=0)
    assert isinstance(t._body, vis._FileBody) and t._body.path == path
    assert starts == [("http://srv/b.flac", 0)]
    t.set_source("http://srv/c.flac", start_ms=0)  # moves on: body dropped
    gc.collect()
    assert not (tmp_path / path.split("/")[-1]).exists()


def test_decoder_reads_a_file_body_from_disk(qapp, monkeypatch, tmp_path):
    import jellytoast.visualizer as vis

    f = tmp_path / "vis-x.audio"
    f.write_bytes(b"x" * 16)
    # Not real audio: the decoder errors at once — keep it around to inspect.
    monkeypatch.setattr(vis.QtDecodeTap, "_on_decode_error", lambda self, *a: None)
    t = _qtap(qapp)
    t._body = vis._FileBody(str(f), 16)
    t._start_decoder(0)
    try:
        assert t._dec.source().toLocalFile() == str(f)
        assert t._srcbuf is None
    finally:
        t._teardown_decoder()
        t._body = None


def test_spool_clears_leftovers_and_cleans_up_failed_downloads(tmp_path):
    import jellytoast.visualizer as vis

    (tmp_path / "vis-old.audio").write_bytes(b"stale")
    vis._Spool._cleaned.discard(str(tmp_path))
    sp = vis._Spool(str(tmp_path))
    assert not (tmp_path / "vis-old.audio").exists()  # a crashed run's file
    sp.extend(b"part")
    path = sp.path
    sp.discard()  # a failed download
    import os

    assert not os.path.exists(path)


def test_fetch_ahead_limit_is_larger_for_file_bodies(qapp, monkeypatch, fake_net, tmp_path):
    """In RAM a body fetched ahead stops at 48 MB; held in files (the phone)
    a hi-res track still gets fetched ahead."""
    import jellytoast.visualizer as vis

    monkeypatch.setattr(vis, "_PREFETCH_MAX_BYTES", 10)
    monkeypatch.setattr(vis, "_PREFETCH_MAX_FILE_BYTES", 100)
    t, _starts = _tap_with_body(qapp, monkeypatch)
    t.prefetch_next("http://srv/b.flac")
    fake_net[0].finish(b"x" * 50)  # over the RAM cap
    assert t._next_body is None

    monkeypatch.setattr(vis.QtDecodeTap, "SPOOL_DIR", str(tmp_path))
    t2, _ = _tap_with_body(qapp, monkeypatch)
    t2.prefetch_next("http://srv/c.flac")
    fake_net[-1].finish(b"x" * 50)  # under the file cap
    assert isinstance(t2._next_body, vis._FileBody) and t2._next_body.size() == 50
