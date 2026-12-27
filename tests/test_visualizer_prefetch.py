"""Hidden visualizer prefetches the track body (no decode); show decodes from it."""

import pytest

pytest.importorskip("numpy")
pytest.importorskip("PySide6.QtMultimedia")

from jellytoast.visualizer import QtDecodeTap  # noqa: E402


@pytest.fixture
def tap(qapp):
    t = QtDecodeTap(sample_rate=44100)
    calls = []
    t._begin_decode = lambda ms: calls.append(ms)
    return t, calls


def test_stopped_tap_prefetches_http_only_when_enabled(tap):
    t, calls = tap
    t.set_source("http://x/a.flac")
    assert calls == []  # prefetch off: stopped tap does nothing
    t.prefetch = True
    t.set_source("http://x/b.flac", start_ms=5)
    assert calls == [5]
    t.set_source("file:///tmp/c.flac")
    assert calls == [5]  # local files have nothing to prefetch


def test_start_does_not_double_fetch_in_flight(tap):
    t, calls = tap
    t._source = "http://x/a.flac"
    t._reply = object()  # prefetch in flight
    t.start()
    assert calls == []


def test_the_bars_wait_until_the_player_has_enough(qapp, monkeypatch):
    # The same song a second time, and the next one, on a slow line: silence.
    asked = []

    class Net:
        def get(self, req):
            asked.append(req.url().toString())
            raise RuntimeError("far enough")

    monkeypatch.setattr("jellytoast.async_io.get_qnam", lambda: Net())
    filling = [True]
    monkeypatch.setattr(QtDecodeTap, "HOLD", staticmethod(lambda: filling[0]))
    t = QtDecodeTap(sample_rate=44100)
    t.prefetch = True
    t.set_source("http://x/a.flac")
    t.prefetch_next("http://x/b.flac")
    assert asked == [] and t._hold_timer.isActive()
    t._after_hold()
    assert asked == []
    filling[0] = False
    with pytest.raises(RuntimeError):
        t._after_hold()
    assert asked == ["http://x/a.flac"]
