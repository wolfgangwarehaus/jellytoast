"""Tests for MpvController — auto-advance handoff, toggle_pause cold-
launch promotion, _on_paused path-gate, and prefetch lifecycle.

mpv is replaced with a `FakeMpv` that mimics python-mpv's surface:
attribute-style property reads/writes (`mpv.path`), `[]` for option
lookup, `play(url)` / `command(...)` methods. Construction is gated
on MPV_AVAILABLE=False so `_init_mpv` is skipped — we inject the fake
and call `_connect_bus` manually.
"""

from typing import Any, Dict, List

import pytest

from jellytoast.player_state import (
    NowPlaying,
    PlayerBus,
    set_now_playing,
)

# ── Test doubles ────────────────────────────────────────────────────────────


class FakeMpv:
    """Stand-in for `mpv.MPV`. Backs property reads with attributes,
    option reads/writes with a dict (so `mpv["start"] = "12.5"` is
    inspectable in tests). `play()` records the URL and updates the
    state attributes the way real mpv would (path set, idle cleared)."""

    def __init__(self):
        self.path: Any = None
        self.idle_active: bool = True
        self.core_idle: bool = True
        self.pause: bool = False
        self.playlist_count: int = 0
        self.playlist_pos: int = -1
        self.options: Dict[str, Any] = {}
        self.commands: List[tuple] = []
        self.play_calls: List[str] = []
        # Value of the ``pause`` option captured AT play() time — lets tests
        # assert a track was loaded already-paused (pause set BEFORE play).
        self.pause_at_play: Any = None

    def __getitem__(self, key):
        return self.options.get(key)

    def __setitem__(self, key, value):
        self.options[key] = value

    def play(self, url):
        self.play_calls.append(url)
        self.pause_at_play = self.options.get("pause")
        self.path = url
        self.idle_active = False
        self.core_idle = False
        # Real mpv would replace the playlist with the new entry; reset
        # playlist tracking so a "play after prefetch" looks right.
        self.playlist_count = 1
        self.playlist_pos = 0

    def command(self, *args):
        self.commands.append(args)
        if args[0] == "loadfile" and len(args) >= 3 and args[2] == "append":
            self.playlist_count += 1
        elif args[0] == "playlist-remove":
            self.playlist_count = max(0, self.playlist_count - 1)

    def stop(self):
        self.path = None
        self.idle_active = True
        self.core_idle = True
        self.playlist_count = 0
        self.playlist_pos = -1

    def terminate(self):
        pass


class FakeProvider:
    kind = "fake"

    def get_audio_stream_url(self, item_id):
        return f"stream://{item_id}"

    def get_video_stream_url(self, item_id):
        return f"stream://{item_id}"

    def get_image_url(self, item_id, image_type, width):
        return f"img://{item_id}"

    def report_playback_start(self, *a, **kw): ...
    def report_playback_progress(self, *a, **kw): ...
    def report_playback_stopped(self, *a, **kw): ...
    def get_audio_transcode_url(self, *a, **kw):
        return ""


# ── Fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture
def fake_provider(monkeypatch):
    fp = FakeProvider()
    import jellytoast.providers as providers_mod

    monkeypatch.setattr(providers_mod, "_PROVIDER", fp)
    yield fp
    monkeypatch.setattr(providers_mod, "_PROVIDER", None)


@pytest.fixture
def isolated_settings_singleton(isolated_settings):
    # Canonical tmp_path-backed Settings pinned as the get_settings()
    # singleton with QSettings cleared — see tests/conftest.py.
    return isolated_settings


@pytest.fixture
def fresh_bus():
    PlayerBus._instance = None
    yield
    PlayerBus._instance = None


@pytest.fixture
def controller(qapp, fake_provider, isolated_settings_singleton, fresh_bus, monkeypatch):
    """Build an MpvController with a FakeMpv injected. MPV_AVAILABLE is
    flipped off so `_init_mpv` (which would try to spawn a real mpv
    process) is skipped; the fake is wired in manually and `_connect_bus`
    is called explicitly."""
    import jellytoast.player_backend as backend_mod

    monkeypatch.setattr(backend_mod, "MPV_AVAILABLE", False)
    # _MPV_ERROR is only defined when the mpv import itself failed; on
    # a normal install where mpv is present, the constructor's
    # "mpv unavailable" branch references an undefined name. Set a
    # placeholder so MpvController.__init__ can print + return cleanly.
    monkeypatch.setattr(backend_mod, "_MPV_ERROR", "test mode", raising=False)
    from jellytoast.player_backend import MpvController

    c = MpvController()
    c._mpv = FakeMpv()
    c._connect_bus()
    return c


def _capture(signal) -> List:
    out: List = []
    signal.connect(lambda *args: out.append(args))
    return out


def _np(item_id="x", url=None, position=0, item_type="Audio"):
    return NowPlaying(
        item_id=item_id,
        title=f"Track {item_id}",
        stream_url=url if url is not None else f"stream://{item_id}",
        position=position,
        item_type=item_type,
    )


# ── toggle_pause cold-launch promotion ──────────────────────────────────────


class TestTogglePauseColdLaunch:
    def test_idle_with_now_playing_promotes_to_play(self, controller):
        # mpv has no media loaded, but NowPlaying carries a saved-position
        # restore. The press should promote to play_requested(np).
        controller._mpv.path = None
        controller._mpv.idle_active = True
        np = _np(item_id="abc", position=27488)
        set_now_playing(np)

        plays = _capture(controller.bus.play_requested)
        controller.toggle_pause()

        assert len(plays) == 1
        assert plays[0][0].item_id == "abc"
        assert plays[0][0].position == 27488

    def test_idle_with_no_now_playing_is_noop(self, controller):
        controller._mpv.path = None
        controller._mpv.idle_active = True
        # Empty NowPlaying — no track to resume
        set_now_playing(NowPlaying())

        plays = _capture(controller.bus.play_requested)
        controller.toggle_pause()
        assert plays == []

    def test_loaded_toggles_pause(self, controller):
        controller._mpv.path = "stream://abc"
        controller._mpv.idle_active = False
        controller._mpv.pause = False

        controller.toggle_pause()
        assert controller._mpv.pause is True

        controller.toggle_pause()
        assert controller._mpv.pause is False


# ── _on_paused path-gate ────────────────────────────────────────────────────


class TestOnPausedGate:
    def test_no_path_suppresses_emits(self, controller):
        """The pause property observer fires once on registration with
        mpv's default pause=False. Without a path-gate that would emit
        playback_resumed at boot and lie to the UI."""
        controller._mpv.path = None

        resumes = _capture(controller.bus.playback_resumed)
        pauses = _capture(controller.bus.playback_paused)
        controller._on_paused(False)
        controller._on_paused(True)

        assert resumes == []
        assert pauses == []

    def test_boot_fire_leaves_a_restored_track_paused(self, controller):
        """Nothing loaded, nothing played yet: the observer's first fire
        (pause=False) must not turn the restored, paused track into a
        playing one — the phone then hid the app on close instead of
        quitting."""
        controller._mpv.path = None
        np = NowPlaying(item_id="t1", is_paused=True)
        set_now_playing(np)
        controller._on_paused(False)
        assert np.is_paused is True

    def test_no_path_mid_load_still_follows_mpv(self, controller):
        controller._mpv.path = None
        np = NowPlaying(item_id="t1", is_paused=False)
        set_now_playing(np)
        controller._begin_play_session(np)
        controller._on_paused(True)
        assert np.is_paused is True
        controller._on_paused(False)
        assert np.is_paused is False

    def test_with_path_emits_resumed(self, controller):
        controller._mpv.path = "stream://x"
        resumes = _capture(controller.bus.playback_resumed)
        controller._on_paused(False)
        assert len(resumes) == 1

    def test_with_path_emits_paused(self, controller):
        controller._mpv.path = "stream://x"
        pauses = _capture(controller.bus.playback_paused)
        controller._on_paused(True)
        assert len(pauses) == 1


# ── Auto-advance handoff (gapless) ──────────────────────────────────────────


class TestAutoAdvanceHandoff:
    def test_handoff_skips_loadfile_when_item_id_matches(self, controller):
        """The Subsonic gapless fix: mpv is already on the prefetched URL,
        and play() is called with a NowPlaying for the same item_id. The
        URL strings differ (rotating salt) but the handoff should still
        be recognized — no loadfile-replace."""
        # Simulate the post-handoff state: mpv has advanced gaplessly
        # to the prefetched entry, so its `path` matches what we
        # prefetched (URL_v1).
        prefetched_url = "stream://B?u=qauser&t=v1_token&s=v1_salt"
        controller._mpv.path = prefetched_url
        controller._mpv.idle_active = False
        controller._mpv.core_idle = False
        controller._prefetched_url = prefetched_url
        controller._prefetched_item_id = "B"

        # play() is called with a freshly-built URL (rotated salt).
        np = _np(item_id="B", url="stream://B?u=qauser&t=v2_token&s=v2_salt")
        plays_before = len(controller._mpv.play_calls)
        controller.play(np)
        assert len(controller._mpv.play_calls) == plays_before
        # State cleared after handoff
        assert controller._prefetched_url is None
        assert controller._prefetched_item_id is None

    def test_no_handoff_when_item_id_differs(self, controller):
        """Different item_id from what we prefetched — must reload."""
        controller._mpv.path = "stream://B?t=v1"
        controller._mpv.idle_active = False
        controller._mpv.core_idle = False
        controller._prefetched_url = "stream://B?t=v1"
        controller._prefetched_item_id = "B"

        np = _np(item_id="C", url="stream://C?t=fresh")
        controller.play(np)
        assert controller._mpv.play_calls == ["stream://C?t=fresh"]

    def test_no_handoff_when_mpv_idle(self, controller):
        """Even if item_id matches, an idle mpv must reload."""
        controller._mpv.path = None
        controller._mpv.idle_active = True
        controller._mpv.core_idle = True
        controller._prefetched_url = "stream://B?t=v1"
        controller._prefetched_item_id = "B"

        np = _np(item_id="B", url="stream://B?t=v2")
        controller.play(np)
        assert controller._mpv.play_calls == ["stream://B?t=v2"]

    def test_jellyfin_stable_url_still_handoffs(self, controller):
        """Jellyfin URLs are stable across calls — the handoff should
        still recognize the gapless transition because _prefetched_url
        equals np.stream_url AND item_id matches."""
        url = "http://jf/Audio/B/stream?ApiKey=K&MediaSourceId=B"
        controller._mpv.path = url
        controller._mpv.idle_active = False
        controller._mpv.core_idle = False
        controller._prefetched_url = url
        controller._prefetched_item_id = "B"

        np = _np(item_id="B", url=url)
        controller.play(np)
        assert controller._mpv.play_calls == []  # no reload


# ── Prefetch lifecycle ──────────────────────────────────────────────────────


class TestPrefetchLifecycle:
    def test_prefetch_appends_and_records_state(self, controller):
        """When prefetch fires while mpv is playing, append the next
        URL and remember the item_id so the handoff check can match."""
        controller._mpv.path = "stream://A"
        controller._mpv.idle_active = False
        controller._mpv.core_idle = False

        np = _np(item_id="B", url="stream://B?t=v1")
        controller._on_prefetch_request(np)
        # loadfile-append issued
        assert any(cmd[:2] == ("loadfile", "stream://B?t=v1") for cmd in controller._mpv.commands)
        assert controller._prefetched_url == "stream://B?t=v1"
        assert controller._prefetched_item_id == "B"

    def test_prefetch_skips_when_mpv_idle(self, controller):
        """No point queueing two cold starts back-to-back."""
        controller._mpv.path = None
        controller._mpv.idle_active = True
        np = _np(item_id="B")
        controller._on_prefetch_request(np)
        assert controller._prefetched_url is None
        assert controller._mpv.commands == []

    def test_prefetch_skips_same_url(self, controller):
        """RepeatMode.ONE case — mpv would gaplessly re-play the same
        track natively if we set a loop, but we don't want a duplicate
        playlist entry."""
        controller._mpv.path = "stream://A"
        controller._mpv.idle_active = False
        controller._mpv.core_idle = False

        np = _np(item_id="A", url="stream://A")
        controller._on_prefetch_request(np)
        # No append issued
        assert not any(cmd[0] == "loadfile" for cmd in controller._mpv.commands)

    def test_prefetch_none_clears_state(self, controller):
        """An end-of-queue peek emits None — should drop any prior
        prefetch."""
        controller._mpv.path = "stream://A"
        controller._mpv.idle_active = False
        controller._mpv.playlist_count = 2
        controller._mpv.playlist_pos = 0
        controller._prefetched_url = "stream://B"
        controller._prefetched_item_id = "B"

        controller._on_prefetch_request(None)
        assert controller._prefetched_url is None
        assert controller._prefetched_item_id is None

    def test_play_clears_prefetch_state(self, controller):
        """Explicit play() does loadfile-replace, wiping mpv's playlist.
        Our prefetch tracking must follow."""
        controller._prefetched_url = "stream://stale"
        controller._prefetched_item_id = "stale"

        np = _np(item_id="X", url="stream://X")
        controller.play(np)
        assert controller._prefetched_url is None
        assert controller._prefetched_item_id is None

    def test_crossfade_started_clears_active_prefetch(self, controller):
        """#12: when a crossfade arms, the outgoing handle's gapless
        prefetch entry must be dropped so its real EOF mid-fade can't
        gaplessly advance INTO the next track (which the sibling is
        already playing) and double it."""
        controller._mpv.idle_active = False
        controller._mpv.playlist_count = 2
        controller._mpv.playlist_pos = 0
        controller._prefetched_url = "stream://B"
        controller._prefetched_item_id = "B"

        controller.bus.crossfade_started.emit()

        assert controller._prefetched_url is None
        assert controller._prefetched_item_id is None
        assert ("playlist-remove", "1") in controller._mpv.commands


class _ObservableHandle:
    """mpv-handle fake that records property observers + event callbacks
    so a test can fire them — unlike ``FakeMpv``, and the controller
    fixture skips ``_init_mpv`` where real observers get attached."""

    def __init__(self):
        self.options: Dict[str, Any] = {"volume": 80}
        self.path: Any = None
        self.idle_active: bool = False
        self.audio_codec_name = "flac"
        self._props: Dict[str, List] = {}
        self._events: Dict[str, List] = {}

    def __getitem__(self, k):
        return self.options.get(k)

    def __setitem__(self, k, v):
        self.options[k] = v

    def property_observer(self, name):
        def deco(fn):
            self._props.setdefault(name, []).append(fn)
            return fn

        return deco

    def event_callback(self, name):
        def deco(fn):
            self._events.setdefault(name, []).append(fn)
            return fn

        return deco

    def fire_prop(self, name, value):
        for fn in self._props.get(name, []):
            fn(name, value)

    def fire_event(self, name, event):
        for fn in self._events.get(name, []):
            fn(event)


class _EofEvent:
    class data:
        reason = "eof"


class TestCrossfadeObserverReattach:
    """#1 (critical): a crossfade SWAP left the new active handle with NO
    property observers, so the seek bar froze and the queue stalled at EOF
    on the first cross-album fade. _swap_active_handle must re-attach (and
    gate) observers so events follow the active handle."""

    def test_swap_reattaches_observers_and_gates_dormant(self, controller):
        controller._crossfader = None  # _swap reads next_np off it; None is fine
        h1 = _ObservableHandle()
        controller._mpv = h1
        controller._attach_handle_observers(h1)

        pos = _capture(controller._emit_position)
        ended = _capture(controller._emit_ended)

        # h1 is the active handle → its time-pos propagates.
        h1.fire_prop("time-pos", 5.0)
        assert pos[-1] == (5000,)

        # Swap to a fresh sibling (minted with no observers in production).
        h2 = _ObservableHandle()
        controller._swap_active_handle(h2)
        assert id(h2) in controller._observed_handle_ids

        # h2 is now active → it drives position + EOF.
        pos.clear()
        h2.fire_prop("time-pos", 7.0)
        assert pos[-1] == (7000,)
        h2.fire_event("end-file", _EofEvent())
        assert len(ended) == 1

        # h1 is now the dormant sibling → its events are gated off.
        pos.clear()
        h1.fire_prop("time-pos", 99.0)
        h1.fire_event("end-file", _EofEvent())
        assert pos == []
        assert len(ended) == 1  # unchanged — dormant handle can't advance the queue


class TestEofDuringCrossfade:
    """_on_ended must route to the crossfader's complete_now() when a fade
    is in progress (so the swap finishes at full volume), instead of the
    normal advance — which would restart the next track on the faded-down
    outgoing handle and leave it near-silent (the live-found EOF race)."""

    def test_on_ended_during_fade_completes_swap(self, controller):
        from jellytoast.playback.crossfade import CrossfadeState

        calls = []

        class _FakeCf:
            state = CrossfadeState.CROSSFADING

            def complete_now(self):
                calls.append("complete_now")

        controller._crossfader = _FakeCf()
        ended = _capture(controller.bus.playback_ended)
        controller._on_ended()
        assert calls == ["complete_now"]
        assert ended == []  # did NOT take the normal advance path

    def test_on_ended_without_fade_takes_normal_path(self, controller):
        controller._crossfader = None
        ended = _capture(controller.bus.playback_ended)
        controller._on_ended()
        assert ended  # normal playback_ended fired


# ── Cast → local handback (volume-spike fix) ────────────────────────────────


class TestCastHandbackPausedLoad:
    """Disconnecting a cast hands the track back to mpv ALREADY PAUSED. Pausing
    only AFTER play() left a brief async window between loadfile and the pause
    taking effect, during which mpv emitted a fraction of a second of audio at
    the restored local volume — the intermittent 'volume spike on disconnect'.
    The fix sets pause BEFORE play()."""

    def test_handback_loads_track_already_paused(self, controller):
        set_now_playing(_np(item_id="abc", url="stream://abc", position=5000))
        controller._on_cast_stopped()
        fake = controller._mpv
        # The track was handed back…
        assert fake.play_calls == ["stream://abc"]
        # …and pause was ALREADY True at the moment play() ran (loaded paused),
        # so there is no audible window at the restored volume.
        assert fake.pause_at_play is True
        # …and it stays paused afterward (belt-and-suspenders set).
        assert fake.options.get("pause") is True

    def test_handback_with_no_now_playing_stops_cleanly(self, controller):
        # No real item to hand back → playback_stopped, no play(), no crash.
        set_now_playing(NowPlaying())
        stopped = _capture(controller.bus.playback_stopped)
        controller._on_cast_stopped()
        assert controller._mpv.play_calls == []
        assert stopped


class _FakeCastManager:
    def __init__(self):
        self.active_cast = object()
        self.stop_cast_called = False

    def stop_cast(self):
        self.stop_cast_called = True


class TestStopWhileCasting:
    """stop() while a cast is active must emit cast_stopped — the signal
    that restores local volume + reloads mpv, clears the "Casting to
    <device>" label/_casting flag, and resets bus.cast_active. Regression
    for the bug where the cast branch emitted only playback_stopped, so all
    three cleanup paths were skipped and the UI stayed stuck mid-cast."""

    def test_stop_while_casting_emits_cast_stopped(self, controller):
        # Something was playing on the cast device, so the cast_stopped
        # handback reloads mpv (doesn't itself emit playback_stopped).
        set_now_playing(_np(item_id="abc", url="stream://abc", position=5000))
        cm = _FakeCastManager()
        controller.set_cast_manager(cm)
        cast_stopped = _capture(controller.bus.cast_stopped)
        playback_stopped = _capture(controller.bus.playback_stopped)

        controller.stop()

        assert cm.stop_cast_called
        assert len(cast_stopped) == 1, "cast_stopped must fire on Stop-while-casting"
        assert len(playback_stopped) == 1

    def test_stop_local_does_not_emit_cast_stopped(self, controller):
        # No active cast → the local stop path must NOT emit cast_stopped.
        cast_stopped = _capture(controller.bus.cast_stopped)
        playback_stopped = _capture(controller.bus.playback_stopped)

        controller.stop()

        assert cast_stopped == []
        assert len(playback_stopped) == 1


# ── _abort_crossfade volume restore (regression: 2026-06-08 review P0-1) ─────


class TestAbortCrossfadeRestoresVolume:
    """Pressing Next / seeking / stopping mid-crossfade aborts the fade,
    which leaves the active handle alone — but that handle was ramped DOWN
    by the fade and mpv's ``volume`` is a persistent property a bare
    play() does not reset. ``_abort_crossfade`` must restore it to the
    user's target so the next (and every later) local track isn't silent."""

    def _fake_cf(self, state):
        from jellytoast.playback.crossfade import CrossfadeState

        class _CF:
            def __init__(self):
                self.state = state
                self.aborted = False

            def abort(self):
                self.aborted = True
                self.state = CrossfadeState.IDLE

        return _CF()

    def test_restores_target_volume_when_fade_was_live(self, controller):
        from jellytoast.playback.crossfade import CrossfadeState

        controller.bus.bit_perfect_active = False
        controller._muted_volume = None
        controller._crossfader = self._fake_cf(CrossfadeState.CROSSFADING)
        controller.settings.volume = 73
        controller._mpv["volume"] = 11  # ramped down mid-fade

        controller._abort_crossfade()

        assert controller._crossfader.aborted
        assert controller._mpv["volume"] == 73

    def test_leaves_volume_untouched_when_no_fade(self, controller):
        from jellytoast.playback.crossfade import CrossfadeState

        controller.bus.bit_perfect_active = False
        controller._muted_volume = None
        controller._crossfader = self._fake_cf(CrossfadeState.IDLE)
        controller.settings.volume = 73
        controller._mpv["volume"] = 11

        controller._abort_crossfade()

        # No live fade → the controller must not clobber the live volume.
        assert controller._mpv["volume"] == 11

    def test_muted_restores_zero(self, controller):
        from jellytoast.playback.crossfade import CrossfadeState

        controller.bus.bit_perfect_active = False
        controller._crossfader = self._fake_cf(CrossfadeState.CROSSFADING)
        controller.settings.volume = 73
        controller._muted_volume = 73  # user muted (mute modelled as vol 0)
        controller._mpv["volume"] = 11

        controller._abort_crossfade()

        assert controller._mpv["volume"] == 0

    def test_bit_perfect_pins_hundred(self, controller):
        from jellytoast.playback.crossfade import CrossfadeState

        controller._muted_volume = None
        controller.bus.bit_perfect_active = True
        controller._crossfader = self._fake_cf(CrossfadeState.CROSSFADING)
        controller.settings.volume = 73
        controller._mpv["volume"] = 11

        controller._abort_crossfade()

        assert controller._mpv["volume"] == 100

    def test_no_crossfader_is_noop(self, controller):
        controller._crossfader = None
        controller._mpv["volume"] = 11
        controller._abort_crossfade()  # must not raise
        assert controller._mpv["volume"] == 11


# ── playback_started must carry is_paused=False ─────────────────────────────
# Surfaces render the play/pause glyph from np.is_paused inside their
# playback_started handlers. play() flips mpv's pause property, but the
# observer that mirrors it into the model is async AND its no-path gate
# can swallow the fire mid-load — so play() must reset the flag itself.
# Regression: pause a track, press Next → bar showed "play" while the
# next track audibly played (seen on Linux + Windows, 2026-06-12).


class TestPlaybackStartedPauseFlag:
    def test_play_resets_stale_is_paused(self, controller):
        np = _np(item_id="A")
        np.is_paused = True  # carried over from a paused previous track
        out = _capture(controller.bus.playback_started)

        controller.play(np)

        assert np.is_paused is False
        assert out and out[-1][0].is_paused is False

    def test_gapless_handoff_resets_stale_is_paused(self, controller):
        controller._mpv.path = "stream://B?t=v1"
        controller._mpv.idle_active = False
        controller._mpv.core_idle = False
        controller._prefetched_url = "stream://B?t=v1"
        controller._prefetched_item_id = "B"

        np = _np(item_id="B", url="stream://B?t=v1")
        np.is_paused = True
        out = _capture(controller.bus.playback_started)

        controller.play(np)

        assert np.is_paused is False
        assert out and out[-1][0].is_paused is False


# ── Offline mode suppresses playback reporting ──────────────────────────────
# Offline mode's contract is "leave the network alone", and the 0.2.0 Windows
# QA crash showed the fire-and-forget play-state reports still hitting the
# server mid-track-transition while offline (jellytoast-ops docs/qa-archive/WINDOWS_TEST_FINDINGS_0.2.0.md).
# These pin: no dispatch when offline; session bookkeeping unaffected.


class TestOfflineSuppressesReporting:
    @pytest.fixture
    def dispatches(self, monkeypatch):
        """Record run_in_order dispatches from player_backend; never run them."""
        import jellytoast.player_backend as backend_mod

        calls = []
        monkeypatch.setattr(
            backend_mod, "run_in_order", lambda *a, **k: calls.append((a, k))
        )
        return calls

    @pytest.fixture
    def offline_on(self, monkeypatch):
        from jellytoast import offline as offline_mod

        monkeypatch.setattr(offline_mod, "is_offline_mode", lambda: True)

    def _arm_session(self, controller):
        controller._session_item_id = "abc"
        controller._session_id = "sess-1"
        controller._session_play_method = "DirectStream"
        set_now_playing(_np(item_id="abc", position=5000))

    def test_progress_report_skipped_offline(self, controller, dispatches, offline_on):
        self._arm_session(controller)
        controller._report_progress()
        assert dispatches == []

    def test_progress_report_fires_online(self, controller, dispatches):
        self._arm_session(controller)
        controller._report_progress()
        assert len(dispatches) == 1

    def test_session_start_skipped_offline(self, controller, dispatches, offline_on):
        controller._session_id = "sess-1"
        controller._report_session_start(_np(item_id="abc"))
        assert dispatches == []

    def test_stop_report_skipped_offline_but_session_still_clears(
        self, controller, dispatches, offline_on
    ):
        # The network dispatch is suppressed, but the session bookkeeping —
        # clearing the ids so the NEXT track can mint a fresh session — must
        # still run, or the first online track after offline mode would
        # inherit a stale session id.
        self._arm_session(controller)
        controller._end_play_session_if_active()
        assert dispatches == []
        assert controller._session_item_id == ""
        assert controller._session_id == ""

    def test_stop_report_fires_online(self, controller, dispatches):
        self._arm_session(controller)
        controller._end_play_session_if_active()
        assert len(dispatches) == 1
        assert controller._session_item_id == ""


# ── Playback reports reach the server in order ──────────────────────────────


class _SlowServer:
    """Notes each report when it is done; holds them while ``gate`` is shut."""

    def __init__(self):
        import threading

        self.gate, self.done = threading.Event(), []
        self.gate.set()

    def _note(self, what, item_id):
        self.gate.wait(5)
        self.done.append((what, item_id))

    def report_playback_start(self, item_id, *_a, **_k):
        self._note("start", item_id)

    def report_playback_progress(self, item_id, *_a, **_k):
        self._note("progress", item_id)

    def report_playback_stopped(self, item_id, *_a, **_k):
        self._note("stop", item_id)


def _reporter(monkeypatch):
    from types import SimpleNamespace

    import jellytoast.player_backend as pb

    np = SimpleNamespace(item_id="", position_ticks=0, duration_ticks=0, is_paused=False)
    monkeypatch.setattr(pb, "get_now_playing", lambda: np)
    ctrl = pb.MpvController.__new__(pb.MpvController)
    server = _SlowServer()
    monkeypatch.setattr(pb.MpvController, "api", server, raising=False)
    ctrl._offline_suppresses_reporting = lambda: False
    ctrl._schedule_audio_health_check = lambda: None
    ctrl._session_item_id = ctrl._session_id = ""

    def play(item_id):
        np.item_id = item_id
        ctrl._begin_play_session(np)
        ctrl._report_session_start(np)
        ctrl._report_progress()

    def settle():
        import threading

        from jellytoast.async_io import run_in_order

        end = threading.Event()
        run_in_order(end.set)
        assert end.wait(5)

    return ctrl, server, play, settle


def test_reports_arrive_in_the_order_they_were_made(qapp, monkeypatch):
    ctrl, server, play, settle = _reporter(monkeypatch)
    play("a")
    settle()
    play("b")
    settle()
    ctrl._end_play_session_if_active()
    settle()
    assert server.done == [
        ("start", "a"), ("progress", "a"), ("stop", "a"),
        ("start", "b"), ("progress", "b"), ("stop", "b"),
    ]  # fmt: skip


def test_a_slow_server_gets_no_backlog_of_progress(qapp, monkeypatch):
    # Every start and stop still counts; only outdated positions are dropped.
    ctrl, server, play, settle = _reporter(monkeypatch)
    server.gate.clear()
    play("a")
    for _ in range(10):
        ctrl._report_progress()
    play("b")
    server.gate.set()
    settle()
    assert server.done == [("start", "a"), ("stop", "a"), ("start", "b"), ("progress", "b")]


def test_position_updates_add_up_to_what_was_heard(controller, monkeypatch):
    # The real path from the player's position to "was it a play".
    sent = []
    monkeypatch.setattr(
        FakeProvider, "report_playback_stopped", lambda self, i, *a, **kw: sent.append((i, kw["is_play"]))
    )
    monkeypatch.setattr(controller, "_send_report", lambda send, **_k: send())
    for item_id, until in (("a", 8_000), ("b", 110_000), ("c", 0)):
        np = _np(item_id=item_id)
        np.duration = 200_000
        set_now_playing(np)
        controller.play(np)
        for ms in range(0, until + 1, 1000):
            controller._on_position(ms)
    assert sent == [("a", False), ("b", True)]
