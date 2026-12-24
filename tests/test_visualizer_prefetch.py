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
