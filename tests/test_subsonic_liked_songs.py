"""SubsonicProvider: the liked songs (``get_items("Audio", filters="IsFavorite")``).

The all-songs feed is ``search3``, which has no "starred" filter, and
``get_items`` dropped ``filters`` for songs: "Liked songs" on Navidrome
listed the whole library. They come from ``getStarred2`` now, which returns
all of them at once, so the provider sorts and pages them itself. Mocks the
HTTP layer at ``SubsonicProvider._request``: no network, no Qt.
"""

from __future__ import annotations

import pytest

from jellytoast.providers.subsonic import SubsonicProvider


def _song(sid: str, title: str, album: str = "", **extra) -> dict:
    return {"id": sid, "title": title, "album": album, "artist": "Someone", **extra}


class _Server:
    """Two liked songs per folder out of a bigger library."""

    def __init__(self):
        self.calls: list = []
        self.starred = [
            _song("s3", "The Cure for It", starred="2026-01-03T00:00:00Z"),
            _song("s1", "Zebra", starred="2026-01-02T00:00:00Z"),
            _song("s2", "apple"),  # some servers leave the date out here
            _song("s5", "Again", "Second"),
            _song("s4", "Again", "First"),
        ]

    def __call__(self, path, params=None, server_url=None):
        self.calls.append((path, dict(params or {})))
        if path == "getStarred2":
            return {"starred2": {"song": self.starred}}
        if path == "search3":
            return {"searchResult3": {"song": [_song("x1", "Not liked")]}}
        return {}


@pytest.fixture
def server(monkeypatch):
    prov = SubsonicProvider()
    srv = _Server()
    monkeypatch.setattr(prov, "_request", srv)
    return prov, srv


def _liked(prov, limit=100, start=0, order="Ascending", lib="", **kw):
    return prov.get_items(lib, "Audio", limit, start, "SortName", order, True, filters="IsFavorite", **kw)


def test_only_the_starred_songs(server):
    prov, srv = server
    out = _liked(prov)
    assert [c[0] for c in srv.calls] == ["getStarred2"]
    assert {it["Id"] for it in out["Items"]} == {"s1", "s2", "s3", "s4", "s5"}
    assert all(it["UserData"]["IsFavorite"] for it in out["Items"])


def test_by_name_then_album_without_the_article(server):
    prov, _ = server
    assert [it["Id"] for it in _liked(prov)["Items"]] == ["s4", "s5", "s2", "s3", "s1"]
    down = _liked(prov, order="Descending")["Items"]
    assert [it["Name"] for it in down] == ["Zebra", "The Cure for It", "apple", "Again", "Again"]


def test_pages_line_up(server):
    prov, _ = server
    whole = [it["Id"] for it in _liked(prov)["Items"]]
    pages = [[it["Id"] for it in _liked(prov, 2, n)["Items"]] for n in (0, 2, 4, 6)]
    assert [len(p) for p in pages] == [2, 2, 1, 0]
    assert sum(pages, []) == whole


def test_stays_in_the_chosen_library(server):
    prov, srv = server
    _liked(prov, lib="7")
    assert srv.calls[-1] == ("getStarred2", {"musicFolderId": "7"})
    _liked(prov)
    assert srv.calls[-1] == ("getStarred2", {})


def test_a_genre_narrows_them_too(server):
    prov, srv = server
    srv.starred[1]["genre"] = "Rock"
    assert [it["Id"] for it in _liked(prov, genre_ids="Rock")["Items"]] == ["s1"]


def test_a_failed_request_is_an_empty_page(server, monkeypatch):
    prov, _ = server

    def boom(*_a, **_k):
        raise RuntimeError("network")

    monkeypatch.setattr(prov, "_request", boom)
    assert _liked(prov) == {"Items": [], "TotalRecordCount": 0}


def test_all_songs_still_come_from_search3(server):
    prov, srv = server
    out = prov.get_items("", "Audio", 100, 0)
    assert [c[0] for c in srv.calls] == ["search3"]
    assert [it["Id"] for it in out["Items"]] == ["x1"]
