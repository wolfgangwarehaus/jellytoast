"""When a play counts on a server that leaves the counting to the client:
half the song or 4 minutes, really heard. A skip doesn't count, and one
listen never counts twice."""

from __future__ import annotations

import threading

import pytest

from jellytoast.player_state import NowPlaying, get_now_playing, set_now_playing


@pytest.fixture
def player(qapp, monkeypatch):
    import jellytoast.player_backend as pb
    from jellytoast.async_io import run_in_order

    ctrl = pb.MpvController.__new__(pb.MpvController)
    plays = []

    class _Server:
        def report_playback_start(self, *_a, **_k): ...

        def report_playback_stopped(self, item_id, *_a, is_play=True, **_k):
            plays.append((item_id, is_play))

    monkeypatch.setattr(pb.MpvController, "api", _Server(), raising=False)
    ctrl._offline_suppresses_reporting = lambda: False
    ctrl._schedule_audio_health_check = lambda: None
    ctrl._resolve_play_method = lambda: "DirectStream"
    ctrl._session_item_id = ctrl._session_id = ""

    class P:
        def start(self, item_id, seconds=200, at=0):
            # As the queue does it: now-playing is the new song before the
            # old one's session closes.
            set_now_playing(NowPlaying(item_id=item_id, duration=seconds * 1000, position=at * 1000))
            ctrl._begin_play_session(get_now_playing())

        def hear(self, start, end):
            for ms in range(int(start * 1000), int(end * 1000) + 1, 500):
                get_now_playing().position = ms
                ctrl._note_heard(ms)

        def handed_back(self):
            ctrl._begin_play_session(get_now_playing())

        def stop(self):
            ctrl._end_play_session_if_active()

        def finish(self):
            ctrl._end_play_session_if_active(force_finished=True)

        @property
        def plays(self):
            end = threading.Event()
            run_in_order(end.set)
            assert end.wait(5)
            return plays

    yield P()
    set_now_playing(NowPlaying())


def test_a_skip_does_not_count(player):
    player.start("a")
    player.hear(0, 8)
    player.start("b")
    assert player.plays == [("a", False)]


def test_next_after_half_the_song_counts(player):
    player.start("a")
    player.hear(0, 101)
    player.start("b")
    assert player.plays == [("a", True)]


def test_four_minutes_of_a_long_song_count(player):
    player.start("a", seconds=1800)
    player.hear(0, 241)
    player.stop()
    player.start("b", seconds=1800)
    player.hear(0, 200)
    player.stop()
    assert player.plays == [("a", True), ("b", False)]


def test_jumping_ahead_is_not_listening(player):
    player.start("a")
    player.hear(0, 5)
    player.hear(150, 160)
    player.stop()
    assert player.plays == [("a", False)]


def test_a_song_played_to_its_end_counts_even_without_positions(player):
    player.start("a")
    player.finish()
    assert player.plays == [("a", True)]


def test_a_cast_handing_back_is_one_listen(player):
    player.start("a")
    player.hear(0, 60)
    player.handed_back()
    player.hear(60, 110)  # half the song, over both parts
    player.handed_back()
    player.hear(110, 200)
    player.finish()
    assert player.plays == [("a", False), ("a", True), ("a", False)]


@pytest.mark.parametrize(("at", "counts"), [(150, False), (60, True)])
def test_a_song_picked_up_again_after_a_restart(player, at, counts):
    # From 150 s of 200 the first part counted when the app closed.
    player.start("a", at=at)
    player.hear(at, 200)
    player.finish()
    assert player.plays == [("a", counts)]


def test_the_same_song_again_is_a_new_play(player):
    for _ in range(2):
        player.start("a")
        player.hear(0, 200)
        player.finish()
    assert player.plays == [("a", True)] * 2


def test_the_length_may_come_late(player):
    player.start("a", seconds=0)
    player.hear(0, 101)
    get_now_playing().duration = 200_000
    player.stop()
    assert player.plays == [("a", True)]
