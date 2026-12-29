"""OpenSubsonic ``playbackReport``: the server hears about pause, resume,
jumps and stop, and a play is still counted exactly once. A server without
the extension gets what it always got."""

from __future__ import annotations

import pytest
import requests

import jellytoast.providers.subsonic as sub
from jellytoast.providers.subsonic import SubsonicError, SubsonicProvider

S = 10_000_000  # ticks in a second


class _Server:
    def __init__(self, monkeypatch, extensions=("playbackReport",)):
        self.now, self.calls, self.fail, self.extensions = 1000.0, [], {}, extensions
        monkeypatch.setattr(sub.time, "monotonic", lambda: self.now)
        self.p = SubsonicProvider()
        self.p._server_url = "http://nd.local"
        self.p._request = self._request

    def _request(self, method, params=None, **_kw):
        self.calls.append((method, dict(params or {})))
        if method in self.fail:
            raise self.fail[method]
        if method == "getOpenSubsonicExtensions":
            return {"openSubsonicExtensions": [{"name": n, "versions": [1]} for n in self.extensions]}
        return {}

    @property
    def states(self):
        return [(c["state"], c["positionMs"]) for m, c in self.calls if m == "reportPlayback"]

    def count(self, method):
        return [m for m, _ in self.calls].count(method)

    def progress(self, after, position, paused=False):
        self.now += after
        self.p.report_playback_progress("a", int(position * S), paused)


@pytest.fixture
def server(monkeypatch):
    return _Server(monkeypatch)


def test_steady_playing_is_told_once(server):
    server.p.report_playback_start("a")
    for i in range(20):
        server.progress(5 if i else 0, i * 5)
    assert server.states == [("starting", 0), ("playing", 0)]
    assert server.count("getOpenSubsonicExtensions") == 1
    assert server.count("scrobble") == 0


def test_pause_resume_and_stop(server):
    server.p.report_playback_start("a")
    server.progress(0, 0)
    server.progress(12, 12, paused=True)
    server.progress(600, 12, paused=True)  # a long pause: nothing new to say
    server.progress(1, 12)
    server.p.report_playback_stopped("a", 20 * S)
    assert server.states == [
        ("starting", 0), ("playing", 0), ("paused", 12_000), ("playing", 12_000), ("stopped", 20_000),
    ]  # fmt: skip


@pytest.mark.parametrize("to", [120, 2])
def test_a_jump_is_told(server, to):
    server.progress(0, 0)  # before any start: nothing is known, nothing is sent
    assert server.calls == []
    server.p.report_playback_start("a", 30 * S)
    server.progress(0, 30)
    server.progress(5, to)
    assert server.states[-1] == ("playing", to * 1000)


def test_a_play_counts_once(server):
    server.p.report_playback_start("a")
    server.progress(0, 0)
    server.p.report_playback_stopped("a", 200 * S)
    submissions = [c for m, c in server.calls if m == "scrobble"]
    assert submissions == [{"id": "a", "submission": "true"}]
    reports = [c for m, c in server.calls if m == "reportPlayback"]
    assert all(c["ignoreScrobble"] == "true" and c["mediaType"] == "song" for c in reports)


def test_the_stop_is_told_when_the_play_count_fails(server):
    server.fail["scrobble"] = requests.ConnectionError()
    server.p.report_playback_start("a")
    server.p.report_playback_stopped("a", 0)
    assert server.states[-1] == ("stopped", 0)


@pytest.mark.parametrize("answer", [(), SubsonicError(0, "unknown method"), requests.ConnectionError()])
def test_without_the_extension_nothing_changes(monkeypatch, answer):
    server = _Server(monkeypatch, () if isinstance(answer, Exception) else answer)
    if isinstance(answer, Exception):
        server.fail["getOpenSubsonicExtensions"] = answer
    server.p.report_playback_start("a")
    asked = server.count("getOpenSubsonicExtensions")
    server.progress(0, 0)
    server.progress(5, 5, paused=True)
    assert server.count("getOpenSubsonicExtensions") == asked
    server.p.report_playback_stopped("a", 5 * S)
    assert [c for m, c in server.calls if m == "scrobble"] == [
        {"id": "a", "submission": "false"}, {"id": "a", "submission": "true"},
    ]  # fmt: skip
    assert server.states == []


def test_a_report_that_got_lost_is_sent_again(server):
    server.p.report_playback_start("a")
    server.progress(0, 0)
    server.fail["reportPlayback"] = requests.ConnectionError()
    server.progress(3, 3, paused=True)
    del server.fail["reportPlayback"]
    server.progress(5, 3, paused=True)
    assert server.states[-2:] == [("paused", 3000), ("paused", 3000)]


def test_a_refused_report_is_not_repeated(server):
    server.fail["reportPlayback"] = SubsonicError(70, "not found")
    server.p.report_playback_start("a")
    for i in range(5):
        server.progress(5 if i else 0, i * 5)
    assert server.states == [("starting", 0), ("playing", 0)]


def test_a_skip_ends_the_session_without_a_play(server):
    server.p.report_playback_start("a")
    server.p.report_playback_stopped("a", 8 * S, is_play=False)
    assert server.count("scrobble") == 0
    assert server.states[-1] == ("stopped", 8000)
