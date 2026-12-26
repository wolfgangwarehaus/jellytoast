"""``take_request_error``: a failed request or an empty library?

Most of ``SubsonicProvider``'s browse calls answer a failed request with an
empty list. That is fine for a grid that has its own "can't reach the server"
banner, but a caller that has only the answer to go by can't tell the two
apart; it asks for the error behind it.
"""

from __future__ import annotations

import threading

import pytest
import requests

from jellytoast.providers.base import MediaProvider
from jellytoast.providers.jellyfin import JellyfinProvider
from jellytoast.providers.subsonic import SubsonicError, SubsonicProvider


class _Resp:
    content = b"{}"

    def __init__(self, body: dict):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return {"subsonic-response": {"status": "ok", **self.body}}


@pytest.fixture
def prov(isolated_settings, monkeypatch):
    p = SubsonicProvider()
    monkeypatch.setattr(p, "_server_url", "http://music.example")
    p.take_request_error()  # whatever this thread's last test left
    return p


def _answers(monkeypatch, prov, answer):
    def get(*_a, **_k):
        if isinstance(answer, Exception):
            raise answer
        return _Resp(answer)

    monkeypatch.setattr(prov.session, "get", get)


def test_a_dead_server_is_told_apart_from_an_empty_library(prov, monkeypatch):
    _answers(monkeypatch, prov, {"albumList2": {}})
    assert prov.get_items("", "MusicAlbum", 10)["Items"] == []
    assert prov.take_request_error() is None

    _answers(monkeypatch, prov, requests.ConnectionError("no route"))
    assert prov.get_items("", "MusicAlbum", 10)["Items"] == []
    assert isinstance(prov.take_request_error(), requests.ConnectionError)


def test_asking_forgets_it(prov, monkeypatch):
    _answers(monkeypatch, prov, requests.ConnectionError("no route"))
    prov.get_artists()
    assert prov.take_request_error() is not None
    assert prov.take_request_error() is None


def test_a_server_that_says_no_counts_too(prov, monkeypatch):
    _answers(monkeypatch, prov, {"status": "failed", "error": {"code": 40, "message": "nope"}})
    prov.get_playlists()
    error = prov.take_request_error()
    assert isinstance(error, SubsonicError)
    assert error.code == 40


def test_each_thread_has_its_own(prov, monkeypatch):
    _answers(monkeypatch, prov, requests.ConnectionError("no route"))
    prov.get_artists()
    seen = []
    other = threading.Thread(target=lambda: seen.append(prov.take_request_error()))
    other.start()
    other.join()
    assert seen == [None]
    assert prov.take_request_error() is not None


def test_jellyfin_has_nothing_to_tell():
    # Its calls raise, so an empty answer is an empty library.
    assert JellyfinProvider.take_request_error is MediaProvider.take_request_error
