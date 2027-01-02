"""The browse interface (``media_controls/_browse.py``) as another program meets
it: the methods run on a loop in a thread of its own, and every argument,
answer and signal has to fit the D-Bus signature it is declared with.

``browse_tree`` has its own tests; here it is about what the methods do around
it. The last test goes over a real bus.
"""

from __future__ import annotations

import asyncio
import shutil
import subprocess
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import unquote, urlparse

import pytest
import requests

pytest.importorskip("dbus_next")

from dbus_next import Message, Variant  # noqa: E402
from dbus_next.aio import MessageBus  # noqa: E402
from dbus_next.service import ServiceInterface  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPixmap  # noqa: E402

from jellytoast import async_io, image_cache, library_selection, queue_manager  # noqa: E402
from jellytoast.media_controls import _browse  # noqa: E402
from jellytoast.player_state import (  # noqa: E402
    NowPlaying,
    PlayerBus,
    QueueKind,
    get_now_playing,
    set_now_playing,
)
from tests.quick_support import _album  # noqa: E402

FIELDS = {
    "id": "s",
    "title": "s",
    "subtitle": "s",
    "kind": "s",
    "playable": "b",
    "browsable": "b",
    "length": "d",
    "cover": "s",
}
NO_SERVER = "Can't reach your music server."


def _over_the_wire(signature, *body):
    """Raises unless the bus could send this."""
    Message("a.b", "/a", "a.b", "C", signature=signature or "", body=list(body))._marshall()


class Screen:
    """The program at the other end. It is also the connection, as far as the
    interface sees one: ``heard`` is what it was told, in order."""

    def __init__(self, app, service):
        self.app = app
        self.interface = service.interface
        self.heard = []
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()

        async def export():
            service.export(self)

        asyncio.run_coroutine_threadsafe(export(), self.loop).result(5)
        service.connect_signals()

    def export(self, path, interface):
        assert (path, interface.name) == (
            "/io/github/wolfgangwarehaus/jellytoast",
            "io.github.wolfgangwarehaus.jellytoast.Browse1",
        )
        ServiceInterface._add_bus(interface, self)

    def _interface_signal_notify(self, _iface, _name, member, signature, body, _fds=None):
        assert threading.current_thread() is self.thread
        _over_the_wire(signature, *body)
        if member == "PropertiesChanged":
            body = [{name: value.value for name, value in body[1].items()}]
        self.heard.append((member, *body))

    def ask(self, name, *args):
        """Call it and go on; ``answer()`` waits for what comes back."""
        method = _browse.BrowseInterface.__dict__[name].__dict__["__DBUS_METHOD"]
        _over_the_wire(method.in_signature, *args)
        asked = asyncio.run_coroutine_threadsafe(method.fn(self.interface, *args), self.loop)
        asked.signature = method.out_signature
        return asked

    def answer(self, asked):
        self.until(asked.done)
        result = asked.result()
        if len(asked.signature) == 0:
            assert result is None
            return None
        several = isinstance(result, list)
        _over_the_wire(asked.signature, *(result if several else [result]))
        return [_plain(value) for value in result] if several else result

    def call(self, name, *args):
        return self.answer(self.ask(name, *args))

    def browse(self, page_id, offset=0, limit=50):
        title, items, more = self.call("Browse", page_id, offset, limit)
        return title, [item["id"] for item in items], more

    def queue(self):
        items, current = self.call("Queue")
        return [item["id"] for item in items], current

    def until(self, true, timeout=10.0):
        end = time.monotonic() + timeout
        while not true():
            assert time.monotonic() < end, "nothing came"
            self.app.processEvents()
            time.sleep(0.001)

    def settle(self):
        """Until everything set off so far has come to its end."""
        for _ in range(6):
            async_io.get_thread_pool().waitForDone(5000)
            asyncio.run_coroutine_threadsafe(asyncio.sleep(0), self.loop).result(5)
            self.app.processEvents()

    def failed(self):
        """The words of every ``Failed`` since the last look."""
        self.settle()
        words = [heard[1] for heard in self.heard if heard[0] == "Failed"]
        self.heard.clear()
        return words

    def close(self):
        self.settle()
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(5)
        self.loop.close()


def _plain(value):
    if not isinstance(value, list):
        return value
    for item in value:  # the whole list of what an item may have
        assert {name: field.signature for name, field in item.items()} == FIELDS
    return [{name: field.value for name, field in item.items()} for item in value]


@pytest.fixture
def library(fake_provider, isolated_settings, monkeypatch):
    """The made-up library, and nothing left of an earlier test."""
    library_selection.reset_after_server_change()
    monkeypatch.setattr(PlayerBus, "_instance", None)
    monkeypatch.setattr(queue_manager, "get_provider", lambda: fake_provider)
    fake_provider.get_audio_stream_url = lambda item_id: f"http://fake/{item_id}?key=SECRET"
    before = get_now_playing()
    set_now_playing(NowPlaying())
    yield fake_provider
    set_now_playing(before)
    library_selection.reset_after_server_change()


@pytest.fixture
def player(qapp, library):
    return queue_manager.QueueManager()


@pytest.fixture
def screen(qapp, player):
    screen = Screen(qapp, _browse.BrowseService(player))
    screen.plays = []  # the queue's context, each time something was played
    PlayerBus.get().queue_play_now.connect(lambda *_: screen.plays.append(player.context))
    yield screen
    screen.close()


class Slow:
    """A provider call that waits until it is let go."""

    def __init__(self, monkeypatch, provider, name):
        self.asked = 0
        self.go = threading.Event()
        real = getattr(provider, name)

        def slow(*args, **kwargs):
            self.asked += 1
            assert self.go.wait(10)
            return real(*args, **kwargs)

        monkeypatch.setattr(provider, name, slow)


def _dead(*_args, **_kwargs):
    raise requests.ConnectionError("http://fake/rest?t=SECRET&s=SALT")


# ── Browse ──────────────────────────────────────────────────────────────────


def test_start_page(screen):
    assert screen.browse("") == (
        "jellytoast",
        ["shuffle", "recent", "added", "playlists", "albums", "artists", "liked"],
        False,
    )


def test_an_item(screen):
    _title, items, _more = screen.call("Browse", "album:al3", 1, 1)
    assert items == [
        {
            "id": "track:al3-t2",
            "title": "Track 2 of Album 003",
            "subtitle": "Caribou",
            "kind": "track",
            "playable": True,
            "browsable": False,
            "length": 170.0,
            "cover": "al3",
        }
    ]


def test_page_after_page(screen, library):
    seen = []
    for offset, more in ((0, True), (50, True), (100, False)):
        title, ids, has_more = screen.browse("albums", offset, 50)
        assert (title, has_more) == ("Albums", more)
        seen += ids
    assert seen == [f"album:al{n}" for n in range(150)]
    assert screen.browse("albums", 150, 50) == ("Albums", [], False)
    assert screen.browse("albums", 2**32 - 1, 50) == ("Albums", [], False)
    # Two requests for all of it: the first brought the second page along.
    assert [call for call in library.calls if call[0] == "get_items"] == [
        ("get_items", "MusicAlbum", 0, 101),
        ("get_items", "MusicAlbum", 101, 101),
    ]


def test_from_anywhere(screen, library):
    assert screen.browse("albums", 120, 10) == (
        "Albums",
        [f"album:al{n}" for n in range(120, 130)],
        True,
    )
    assert library.calls == [("get_items", "MusicAlbum", 120, 101)]


def test_how_many_at_once(screen, library):
    library.albums += [_album(n) for n in range(150, 260)]
    assert len(screen.browse("albums", 0, 0)[1]) == 50
    assert len(screen.browse("albums", 0, 1)[1]) == 1
    _title, ids, more = screen.browse("albums", 0, 2**32 - 1)
    assert (len(ids), more) == (200, True)


def test_larger_pieces_of_a_long_list(screen, library):
    library.albums = [_album(n) for n in range(3000)]
    for offset in range(0, 3000, 200):
        assert len(screen.browse("albums", offset, 200)[1]) == 200
    pieces = [call[3] for call in library.calls]
    assert pieces == [201, 201, 402, 500, 500, 500, 500, 500]


def test_a_page_is_not_fetched_twice_at_once(screen, library, monkeypatch):
    slow = Slow(monkeypatch, library, "get_items")
    asked = [
        screen.ask("Browse", "albums", 0, 50),
        screen.ask("Browse", "albums", 0, 50),
        screen.ask("Browse", "albums", 50, 50),
    ]
    screen.until(lambda: slow.asked)
    slow.go.set()
    first, again, second = map(screen.answer, asked)
    assert first == again
    assert [item["id"] for item in second[1]] == [f"album:al{n}" for n in range(50, 100)]
    assert slow.asked == 1


def test_a_slow_server_holds_up_nothing_else(screen, library, monkeypatch):
    slow = Slow(monkeypatch, library, "get_items")
    waiting = screen.ask("Browse", "albums", 0, 50)
    screen.until(lambda: slow.asked)
    assert screen.browse("artist:ar1", 0, 1)[1] == ["album:al25"]
    assert screen.queue() == ([], -1)
    assert not waiting.done()
    slow.go.set()
    assert len(screen.answer(waiting)[1]) == 50


def test_from_the_top_is_a_new_look(screen, library):
    assert screen.browse("albums", 0, 1)[1] == ["album:al0"]
    library.albums.insert(0, _album(150))
    assert screen.browse("albums", 1, 1)[1] == ["album:al1"]  # the list it saw
    assert screen.browse("albums", 0, 2)[1] == ["album:al150", "album:al0"]


def test_a_page_has_the_name_of_its_row(screen, library):
    screen.browse("playlists")
    library.calls.clear()
    assert screen.browse("playlist:pl2")[0] == "Playlist 2"
    assert library.calls == [("get_playlist_items", "pl2")]


def test_a_dead_server(screen, library, monkeypatch):
    monkeypatch.setattr(library, "get_items", _dead)
    assert screen.browse("albums") == ("Albums", [], False)
    assert screen.failed() == [NO_SERVER]


def test_a_dead_server_in_the_middle(screen, library, monkeypatch):
    screen.browse("albums")
    real = library.get_items
    monkeypatch.setattr(library, "get_items", _dead)
    assert len(screen.browse("albums", 50)[1]) == 50  # that one is here already
    assert screen.browse("albums", 100) == ("Albums", [], False)
    assert screen.failed() == [NO_SERVER]
    monkeypatch.setattr(library, "get_items", real)
    assert len(screen.browse("albums", 100)[1]) == 50


def test_failed_comes_before_the_empty_page(screen, monkeypatch):
    """So a screen that shows the page can show the reason with it."""
    told = []
    monkeypatch.setattr(screen.interface, "Failed", told.append)
    asked = screen.ask("Browse", "nonsense", 0, 50)
    asked.add_done_callback(lambda _f: told.append("answer"))
    screen.answer(asked)
    assert told == ["This isn't in your library any more.", "answer"]


def test_not_signed_in(screen, library):
    library.is_authenticated = False
    assert screen.browse("") == ("jellytoast", [], False)
    assert screen.failed() == ["Sign in to your music server in jellytoast first."]


def test_nothing_private_gets_out(screen, library, monkeypatch, caplog):
    """Not in an answer, not in the words, not into the log."""
    caplog.set_level("DEBUG")

    def broken(*_args, **_kwargs):
        raise RuntimeError("for url: http://fake/?ApiKey=SECRET")

    for album in library.albums:
        album["Path"] = album["MediaSources"] = "SECRET"
    answers = [screen.call("Browse", page, 0, 200) for page in ("albums", "liked", "album:al1")]
    screen.call("Play", "album:al1", 0, False)
    screen.until(lambda: screen.heard)
    answers.append(screen.call("Queue"))
    monkeypatch.setattr(library, "get_items", broken)
    monkeypatch.setattr(library, "get_album_tracks", broken)
    monkeypatch.setattr(library, "get_image_url", broken)
    answers.append(screen.call("Browse", "albums", 0, 200))
    answers.append(screen.call("Browse", "album:al2", 0, 200))
    answers.append(screen.call("Cover", "al1", 100))
    screen.call("Play", "album:al2", 0, False)
    screen.settle()
    assert [words for name, *words in screen.heard if name == "Failed"] == [
        ["Your music server gave no useful answer. Try again."]
    ] * 3
    assert "SECRET" not in repr(answers) + repr(screen.heard) + caplog.text
    assert "http" not in repr(answers) + repr(screen.heard)


def test_a_tag_the_bus_would_hang_up_on(screen, library):
    """A zero byte or half an emoji ends the connection, and MPRIS with it."""
    library.albums[0]["Name"] = "A\0B \ud83d!"
    _title, items, _more = screen.call("Browse", "albums", 0, 1)
    assert items[0]["title"] == "A B ?!"
    assert screen.browse("album:al0", 0, 1)[0] == "A B ?!"


# ── the library changes ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "signal, args",
    [("session_changed", ()), ("offline_mode_changed", (True,)), ("libraries_changed", ())],
)
def test_library_changed(screen, library, signal, args):
    screen.browse("albums", 0, 1)
    library.albums.insert(0, _album(150))
    getattr(PlayerBus.get(), signal).emit(*args)
    screen.settle()
    assert screen.heard == [("LibraryChanged",)]
    # Nothing is left of the old one, not even further down.
    assert screen.browse("albums", 1, 1)[1] == ["album:al0"]


def test_library_changed_while_a_page_was_loading(screen, library, monkeypatch):
    slow = Slow(monkeypatch, library, "get_items")
    asked = screen.ask("Browse", "albums", 0, 1)
    screen.until(lambda: slow.asked)
    PlayerBus.get().session_changed.emit()
    library.albums.insert(0, _album(150))
    screen.until(lambda: screen.heard)
    slow.go.set()
    assert screen.answer(asked)[1][0]["id"] == "album:al150"
    assert slow.asked == 2


def test_offline_mode(screen, library, offline_db, monkeypatch):
    from jellytoast import offline
    from jellytoast.offline import index

    album = library.albums[4]
    index.upsert_node("al4", "album", album, requested=True, state="complete")
    for track in library.get_album_tracks("al4")[:2]:
        index.upsert_node(track["Id"], "track", track, requested=False, state="complete")
        index.link("al4", track["Id"])
    monkeypatch.setattr(offline, "is_offline_mode", lambda: True)
    library.calls.clear()

    assert screen.browse("albums") == ("Albums", ["album:al4"], False)
    assert screen.browse("album:al4") == ("Album 004", ["track:al4-t1", "track:al4-t2"], False)
    screen.call("Play", "albums", 0, False)
    screen.until(lambda: screen.queue()[1] == 0)
    assert screen.queue() == (["track:al4-t1", "track:al4-t2"], 0)
    assert screen.browse("album:al5") == ("", [], False)
    assert screen.failed() == ["This isn't downloaded, and jellytoast is offline."]
    assert not library.calls


# ── Play ────────────────────────────────────────────────────────────────────


def _play(screen, *args):
    """Play, and what the queue is then: ids, current index, context."""
    plays = len(screen.plays)
    screen.call("Play", *args)
    screen.until(lambda: len(screen.plays) > plays)
    screen.settle()
    context = screen.plays[-1]
    return *screen.queue(), (context.kind, context.source_id, context.source_label)


def _songs(*albums):
    return [f"track:{album}-t{n}" for album in albums for n in range(1, 7)]


@pytest.mark.parametrize("index, current", [(-1, 0), (0, 0), (3, 3)])
def test_play_an_album(screen, index, current):
    ids, now, context = _play(screen, "album:al3", index, False)
    assert (ids, now) == (_songs("al3"), current)
    assert context == (QueueKind.ALBUM, "al3", "Album 003")


def test_play_a_playlist(screen):
    ids, now, context = _play(screen, "playlist:pl1", 2, False)
    assert (len(ids), now) == (5, 2)
    assert context == (QueueKind.PLAYLIST, "pl1", "Playlist 1")


def test_play_an_artist(screen):
    """From the album asked for on, in the order the page shows them."""
    albums = [i.partition(":")[2] for i in screen.browse("artist:ar1")[1]]
    ids, now, context = _play(screen, "artist:ar1", 20, False)
    assert (ids, now) == (_songs(*albums[20:]), 0)
    assert context == (QueueKind.ARTIST, "ar1", "Björk")
    assert _play(screen, "artist:ar1", -1, False)[0] == _songs(*albums)


def test_play_a_track(screen, library):
    screen.browse("album:al3")
    ids, now, context = _play(screen, "track:al3-t2", -1, False)
    assert (ids, now, context[0]) == (["track:al3-t2"], 0, QueueKind.MANUAL)
    # One no page had: the server knows it.
    library.get_item = lambda item_id: {"Id": item_id, "Name": "Alone", "Type": "Audio"}
    assert _play(screen, "track:zz", 5, True)[:2] == (["track:zz"], 0)


def test_play_liked_songs(screen, library):
    ids, now, context = _play(screen, "liked", 4, False)
    assert ids == screen.browse("liked", 0, 200)[1]
    assert (len(ids), now) == (30, 4)
    assert context == (QueueKind.MANUAL, "", "Liked songs")


@pytest.mark.parametrize("page", ["recent", "added"])
def test_play_the_latest_albums(screen, page):
    shown = [i.partition(":")[2] for i in screen.browse(page)[1]]
    ids, now, context = _play(screen, page, 1, False)
    assert (ids, now) == (_songs(*shown[1:21]), 0)  # twenty of them will do
    assert context[:2] == (QueueKind.MANUAL, "")


@pytest.mark.parametrize(
    "page, index, kind, source",
    [
        ("albums", 7, QueueKind.ALBUM, "al7"),
        ("playlists", 2, QueueKind.PLAYLIST, "pl2"),
        ("artists", 1, QueueKind.ARTIST, "ar1"),
        ("search:album 01", 1, QueueKind.ALBUM, "al11"),
    ],
)
def test_play_a_row_that_stands_for_itself(screen, page, index, kind, source):
    assert _play(screen, page, index, False)[2][:2] == (kind, source)


def test_play_what_a_search_found(screen):
    found = screen.browse("search:track 1 of album 00")[1]
    assert len(found) == 10
    ids, now, context = _play(screen, "search:track 1 of album 00", 2, False)
    assert (ids, now) == (found, 2)
    # No id: the now-playing page would take the words for something to like.
    assert context == (QueueKind.SEARCH, "", "track 1 of album 00")
    # All of it. The songs, or else the best match.
    assert _play(screen, "search:track 1 of album 00", -1, False)[0] == found
    assert _play(screen, "search:björk", -1, False)[2][:2] == (QueueKind.ARTIST, "ar1")


def test_play_shuffled(screen, monkeypatch):
    seen, switched = [], []
    PlayerBus.get().shuffle_changed.connect(switched.append)
    monkeypatch.setattr(_browse.random, "choice", lambda any_: seen.append(len(any_)) or any_[-1])
    ids, now, _context = _play(screen, "album:al3", -1, True)
    assert (set(ids), now, ids[0]) == (set(_songs("al3")), 0, "track:al3-t6")
    assert seen == [6]
    # A song that was asked for comes first, whatever follows.
    ids, now, _context = _play(screen, "album:al4", 2, True)
    assert (set(ids), now, ids[0]) == (set(_songs("al4")), 0, "track:al4-t3")
    # An album was asked for, but no song of it.
    assert _play(screen, "albums", 5, True)[0][0] == "track:al5-t6"
    assert seen == [6, 6]
    # And in order again.
    assert _play(screen, "album:al3", -1, False)[0] == _songs("al3")
    assert _play(screen, "album:al4", -1, False)[0] == _songs("al4")
    assert switched == [True, False]


def test_shuffle_all(screen, library, isolated_settings, monkeypatch):
    """The start page's first row, as the car taps it."""
    isolated_settings.grey_list = {"track": {}, "album": {"al1": ""}}
    pots = [["al0", "al1"], ["al2"], ["al3"], ["al4"]]
    monkeypatch.setattr(
        library,
        "get_random_audio_items",
        lambda _library, limit: [t for al in pots.pop(0) for t in library.get_album_tracks(al)],
    )
    ids, now, context = _play(screen, "shuffle", -1, False)
    assert (ids, now) == (_songs("al0"), 0)
    assert context == (QueueKind.SHUFFLE, "", "Shuffle all")
    # Tapped again: other songs, not the page as it was read before.
    assert _play(screen, "shuffle", -1, False)[0] == _songs("al2")
    assert screen.failed() == []


def test_the_index_is_the_one_on_the_screen(screen, library):
    """Also when the library has a new album by then."""
    screen.browse("albums")
    library.albums.insert(0, _album(150))
    assert _play(screen, "albums", 1, False)[2][1] == "al1"


def _many_liked(library, count):
    song = library.get_album_tracks("al0")[0]
    library.songs = [{**song, "Id": f"s{n}", "Name": f"{n:04}"} for n in range(count)]
    return [f"track:s{n}" for n in range(count)]


def test_play_a_very_long_list(screen, library):
    """A part of it: from the top, or from a bit above the song picked."""
    shown = _many_liked(library, 1300)
    assert _play(screen, "liked", -1, False)[:2] == (shown[:500], 0)
    assert _play(screen, "liked", 400, False)[:2] == (shown[:500], 400)
    assert _play(screen, "liked", 401, False)[:2] == (shown[301:801], 100)
    assert _play(screen, "liked", 1299, False)[:2] == (shown[1199:], 100)


def test_shuffle_a_very_long_list(screen, library):
    """Any part of it, or the last ones would never come up."""
    shown = _many_liked(library, 1300)
    ids = _play(screen, "liked", -1, True)[0]
    assert len(ids) == len(set(ids)) == 500
    assert set(ids) <= set(shown)
    assert set(ids) & set(shown[1000:])
    ids = _play(screen, "liked", 1000, True)[0]
    assert (ids[0], set(ids)) == ("track:s1000", set(shown[900:]))


def test_play_an_artist_with_many_albums(screen, library):
    for album in library.albums:
        album["AlbumArtists"] = [{"Id": "ar1", "Name": "Björk"}]
    albums = [i.partition(":")[2] for i in screen.browse("artist:ar1", 0, 200)[1]]
    library.calls.clear()
    assert _play(screen, "artist:ar1", -1, False)[0] == _songs(*albums)[:500]
    # Four albums at a time until there are enough songs.
    assert len([call for call in library.calls if call[0] == "get_album_tracks"]) == 84
    ids = _play(screen, "artist:ar1", -1, True)[0]
    assert len(set(ids)) == 500
    assert not set(ids) <= set(_songs(*albums[:84]))


def test_an_album_that_does_not_load_is_left_out(screen, library, monkeypatch):
    real = library.get_album_tracks
    monkeypatch.setattr(
        library, "get_album_tracks", lambda album: _dead() if album == "al25" else real(album)
    )
    ids, _now, _context = _play(screen, "artist:ar1", 0, False)
    assert ids[0].startswith("track:al55-")
    monkeypatch.setattr(library, "get_album_tracks", _dead)
    screen.call("Play", "artist:ar1", 0, False)
    assert screen.failed() == [NO_SERVER]


@pytest.mark.parametrize(
    "page, index, words",
    [
        ("", -1, "There is nothing to play here."),
        ("albums", -1, "There is nothing to play here."),
        ("albums", 150, "There is nothing to play here."),
        ("album:al3", 6, "There is nothing to play here."),
        ("search:nothing like it", -1, "There is nothing to play here."),
        ("album:nope", 0, "Your music server gave no useful answer. Try again."),
        ("track:nope", 0, "This isn't in your library any more."),
        ("nonsense", 0, "This isn't in your library any more."),
    ],
)
def test_what_can_not_be_played(screen, page, index, words):
    screen.call("Play", page, index, False)
    assert screen.failed() == [words]
    assert screen.queue() == ([], -1)


def test_play_answers_at_once_and_the_last_one_wins(screen, library, monkeypatch):
    slow = Slow(monkeypatch, library, "get_playlist_items")
    screen.call("Play", "playlist:pl1", 0, False)
    screen.until(lambda: slow.asked)
    screen.call("Play", "album:al3", 0, False)
    screen.until(lambda: screen.queue()[0] == _songs("al3"))
    slow.go.set()
    screen.settle()
    assert screen.queue()[0] == _songs("al3")

    # Nor does it say that the first one failed.
    slow = Slow(monkeypatch, library, "get_playlist_items")
    screen.call("Play", "playlist:nope", 0, False)
    screen.until(lambda: slow.asked)
    screen.call("Play", "album:al4", 0, False)
    screen.until(lambda: screen.queue()[0] == _songs("al4"))
    slow.go.set()
    assert screen.failed() == []


# ── Queue, JumpTo ───────────────────────────────────────────────────────────


def test_queue_changed_once_for_a_change(screen):
    _play(screen, "album:al3", 0, False)
    assert screen.heard.count(("QueueChanged",)) == 1
    screen.heard.clear()
    PlayerBus.get().next_track.emit()
    screen.settle()
    assert screen.heard.count(("QueueChanged",)) == 1
    assert screen.queue()[1] == 1


def test_no_word_of_the_queue_in_between(screen):
    """Out of a shuffled queue: the old one comes back in order for a moment."""
    _play(screen, "album:al3", -1, True)
    screen.heard.clear()
    _play(screen, "album:al4", 0, False)
    assert screen.heard.count(("QueueChanged",)) == 1
    assert screen.queue() == (_songs("al4"), 0)


def test_the_queue_from_last_time(qapp, library, player):
    """It was restored before the interface was there."""
    PlayerBus.get().queue_play_now.emit(library.get_album_tracks("al3"), 4, None)
    screen = Screen(qapp, _browse.BrowseService(player))
    try:
        assert screen.queue() == (_songs("al3"), 4)
    finally:
        screen.close()


def test_a_radio_station_in_the_queue(screen):
    station = {"Id": "r1", "Name": "KEXP", "Type": "Audio", "streamUrl": "http://x/?key=SECRET"}
    PlayerBus.get().queue_play_now.emit([station], 0, None)
    screen.settle()
    items, current = screen.call("Queue")
    assert [(i["id"], i["title"], i["playable"]) for i in items] == [("radio:r1", "KEXP", False)]
    assert (current, "SECRET" in repr(items)) == (0, False)


def test_jump_to(screen):
    _play(screen, "album:al3", 0, False)
    screen.call("JumpTo", 4)
    screen.until(lambda: screen.queue()[1] == 4)
    assert get_now_playing().item_id == "al3-t5"
    for index in (6, 2**32 - 1):
        screen.heard.clear()
        screen.call("JumpTo", index)
        assert screen.failed() == ["That song isn't in the queue any more."]
    assert screen.queue()[1] == 4


# ── Favourite ───────────────────────────────────────────────────────────────


def _hearts(screen):
    screen.settle()
    hearts = [heard[1]["Favourite"] for heard in screen.heard if heard[0] == "PropertiesChanged"]
    screen.heard.clear()
    return hearts


def test_favourite_follows_the_track(screen):
    assert screen.interface.Favourite is False
    _play(screen, "album:al3", 0, False)  # the first of every album is liked
    assert (_hearts(screen), screen.interface.Favourite) == ([True], True)
    PlayerBus.get().next_track.emit()
    assert (_hearts(screen), screen.interface.Favourite) == ([False], False)
    PlayerBus.get().favorite_toggled.emit("al3-t2", True)  # jellytoast's own heart
    assert (_hearts(screen), screen.interface.Favourite) == ([True], True)
    PlayerBus.get().favorite_toggled.emit("al9-t2", False)  # of another song
    assert (_hearts(screen), screen.interface.Favourite) == ([], True)


def test_like_from_the_screen(screen, library):
    toggled = []
    PlayerBus.get().favorite_toggled.connect(lambda item, on: toggled.append((item, on)))
    screen.browse("album:al3")
    _play(screen, "album:al3", 1, False)
    screen.heard.clear()

    screen.interface.Favourite = True
    assert _hearts(screen) == [True]
    assert toggled == [("al3-t2", True)]  # what the app's own hearts listen to
    assert ("toggle_favorite", "al3-t2", True) in library.calls
    assert get_now_playing().is_favorite

    # The page it came from knows too, though the server isn't asked again.
    _play(screen, "album:al3", 0, False)
    _hearts(screen)
    _play(screen, "album:al3", 1, False)
    assert get_now_playing().is_favorite
    screen.interface.Favourite = False
    assert _hearts(screen)[-1] is False
    assert ("toggle_favorite", "al3-t2", False) in library.calls


def test_like_what_is_liked_already(screen, library):
    """No request, but an answer: the screen may show something else."""
    _play(screen, "album:al3", 0, False)
    _hearts(screen)
    screen.interface.Favourite = True
    assert _hearts(screen) == [True]
    assert not [call for call in library.calls if call[0] == "toggle_favorite"]


def test_a_like_the_server_does_not_take(screen, library, monkeypatch):
    _play(screen, "album:al3", 1, False)
    screen.heard.clear()
    monkeypatch.setattr(library, "toggle_favorite", _dead)
    screen.interface.Favourite = True
    screen.settle()
    assert [heard[1:] for heard in screen.heard] == [
        ({"Favourite": True},),
        ("Couldn't update favorite — check your connection.",),
        ({"Favourite": False},),
    ]
    assert screen.interface.Favourite is False


@pytest.mark.parametrize("station", [False, True])
def test_nothing_to_like(screen, library, station):
    if station:
        raw = {"Id": "r1", "Name": "KEXP", "Type": "Audio", "streamUrl": "http://x/"}
        PlayerBus.get().queue_play_now.emit([raw], 0, None)
        screen.settle()
        screen.heard.clear()
    screen.interface.Favourite = True
    screen.settle()
    assert sorted(screen.heard) == [
        ("Failed", "No song is playing."),
        ("PropertiesChanged", {"Favourite": False}),
    ]
    assert not [call for call in library.calls if call[0] == "toggle_favorite"]


# ── GreyListed ──────────────────────────────────────────────────────────────


def _greys(screen):
    screen.settle()
    said = [h[1]["GreyListed"] for h in screen.heard if "GreyListed" in str(h[1:])]
    screen.heard.clear()
    return said


def test_grey_list_the_song_that_plays(screen, isolated_settings):
    from jellytoast import greylist

    _play(screen, "album:al3", 1, False)
    assert screen.interface.GreyListed is False
    screen.heard.clear()

    screen.interface.GreyListed = True
    assert (_greys(screen), screen.interface.GreyListed) == ([True], True)
    assert greylist.contains("track", "al3-t2")
    assert isolated_settings.grey_list["track"]["al3-t2"] == get_now_playing().title != ""
    assert get_now_playing().item_id == "al3-t2"  # it plays on

    PlayerBus.get().next_track.emit()
    assert (_greys(screen), screen.interface.GreyListed) == ([False], False)
    PlayerBus.get().prev_track.emit()
    assert (_greys(screen), screen.interface.GreyListed) == ([True], True)

    screen.heard.clear()
    screen.interface.GreyListed = True  # as it is already: an answer all the same
    assert _greys(screen) == [True]
    screen.interface.GreyListed = False
    assert _greys(screen) == [False]
    assert not greylist.contains("track", "al3-t2")


def test_grey_listed_in_the_app_shows_on_the_screen(screen, isolated_settings):
    from jellytoast import greylist

    _play(screen, "album:al3", 0, False)
    screen.heard.clear()
    greylist.put("track", "al3-t1", True)
    assert _greys(screen) == [True]
    greylist.put("track", "al9-t1", True)  # another song
    assert _greys(screen) == []


@pytest.mark.parametrize("station", [False, True])
def test_nothing_to_grey_list(screen, isolated_settings, station):
    if station:
        raw = {"Id": "r1", "Name": "KEXP", "Type": "Audio", "streamUrl": "http://x/"}
        PlayerBus.get().queue_play_now.emit([raw], 0, None)
        screen.settle()
        screen.heard.clear()
    screen.interface.GreyListed = True
    screen.settle()
    assert sorted(screen.heard) == [
        ("Failed", "No song is playing."),
        ("PropertiesChanged", {"GreyListed": False}),
    ]
    assert not isolated_settings.grey_list["track"]


# ── LibraryShuffle ──────────────────────────────────────────────────────────


def _shuffles(screen):
    screen.settle()
    said = [h[1]["LibraryShuffle"] for h in screen.heard if "LibraryShuffle" in str(h[1:])]
    screen.heard.clear()
    return said


def test_library_shuffle_is_the_queue_and_not_the_switch(screen):
    assert screen.interface.LibraryShuffle is False
    _play(screen, "shuffle", -1, False)
    assert (_shuffles(screen), screen.interface.LibraryShuffle) == ([True], True)
    PlayerBus.get().next_track.emit()
    assert _shuffles(screen) == []  # the next song is still from there

    _play(screen, "album:al3", -1, True)  # an album, shuffled
    assert (_shuffles(screen), screen.interface.LibraryShuffle) == ([False], False)


# ── Cover ───────────────────────────────────────────────────────────────────


@pytest.fixture
def covers(tmp_path, monkeypatch):
    """An empty cover cache, and a loader that notes what it was ``asked`` for
    and brings a picture in that ``colour`` (None: it fails)."""
    from jellytoast import ui_helpers

    folder = tmp_path / "covers"
    folder.mkdir()
    monkeypatch.setattr(image_cache, "_CACHE_DIR", folder)
    covers = SimpleNamespace(asked=[], colour="red")

    def load(key, url, w, h, callback, rounded_radius=0, on_error=None, priority="normal"):
        assert threading.current_thread() is threading.main_thread()
        covers.asked.append((key, url, w, h))
        if covers.colour is None:
            on_error()
            return
        image = QImage(w, h, QImage.Format.Format_RGB32)
        image.fill(QColor(covers.colour))
        callback(QPixmap.fromImage(image))

    monkeypatch.setattr(ui_helpers, "load_image_async", load)
    return covers


def _file(url):
    assert url.startswith("file:///")
    path = Path(unquote(urlparse(url).path))
    assert path.is_file()
    return path


def test_cover(screen, library, covers):
    library.get_image_url = lambda item_id, kind, size: f"http://fake/{item_id}/{size}?key=SECRET"
    url = screen.call("Cover", "al1@v1", 200)
    picture = QImage(str(_file(url)))
    assert (picture.width(), picture.height()) == (200, 200)
    assert covers.asked == [(covers.asked[0][0], "http://fake/al1/200?key=SECRET", 200, 200)]
    assert "SECRET" not in url
    # Once it is there nobody loads it again.
    assert screen.call("Cover", "al1@v1", 200) == url
    assert len(covers.asked) == 1
    # Another size, another version: other files.
    others = {screen.call("Cover", "al1@v1", 100), screen.call("Cover", "al1@v2", 200)}
    assert len(others | {url}) == 3


def test_cover_sizes(screen, covers):
    screen.call("Cover", "al1", 0)
    screen.call("Cover", "al1", 2**32 - 1)
    assert [asked[2:] for asked in covers.asked] == [(320, 320), (1280, 1280)]


def test_no_cover(screen, covers):
    covers.colour = None
    assert screen.call("Cover", "al1", 200) == ""
    covers.asked.clear()
    for key in ("", "http://x/y.jpg", "../../etc/passwd", "@v1"):
        assert screen.call("Cover", key, 200) == ""
    assert not covers.asked
    assert screen.failed() == []  # a row without a picture is no news


def test_a_smaller_cover_is_better_than_none(screen, covers):
    """Offline: the size asked for can't be had, but the original of another
    one is there."""
    from jellytoast import ui_helpers

    image = QImage(90, 90, QImage.Format.Format_RGB32)
    image.fill(QColor("blue"))
    stem = ui_helpers.art_stem("al1", "v1")
    image_cache.put_raw(stem, image)
    screen.until(lambda: image_cache.raw_file(stem))  # it has a thread of its own
    covers.colour = None
    path = _file(screen.call("Cover", "al1@v1", 400))
    assert QImage(str(path)).width() == 90


# ── over a real bus ─────────────────────────────────────────────────────────

_BUS = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <type>session</type>
  <listen>unix:tmpdir=/tmp</listen>
  <policy context="default">
    <allow send_destination="*"/>
    <allow receive_sender="*"/>
    <allow own="*"/>
  </policy>
</busconfig>
"""


@pytest.fixture
def private_bus(tmp_path, monkeypatch):
    """A bus of its own: the person's session has nothing to do with this."""
    daemon = shutil.which("dbus-daemon")
    if daemon is None:
        pytest.skip("no dbus-daemon")
    config = tmp_path / "bus.conf"
    config.write_text(_BUS)
    bus = subprocess.Popen(
        [daemon, f"--config-file={config}", "--nofork", "--print-address"],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        address = bus.stdout.readline().strip()
        assert address
        monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", address)
        yield address
    finally:
        bus.terminate()
        bus.wait(10)
        bus.stdout.close()


MPRIS = "org.mpris.MediaPlayer2.jellytoast"
PATH = "/io/github/wolfgangwarehaus/jellytoast"


def _while_it_runs(app, player, client):
    """The app's MPRIS service on the private bus, and ``client()`` as the
    other program, on a loop of its own."""
    from jellytoast.media_controls._mpris import MprisService

    service = MprisService()
    service.start(None, player)
    failures = []

    def run():
        try:
            asyncio.run(asyncio.wait_for(client(), 30))
        except BaseException as e:
            failures.append(e)

    thread = threading.Thread(target=run)
    thread.start()
    try:
        while thread.is_alive():
            app.processEvents()
            time.sleep(0.001)
    finally:
        gone = service._dbus.wait_for_disconnect()
        service._dbus.disconnect()
        asyncio.run_coroutine_threadsafe(gone, service._loop).result(5)
        service.stop()
        service._thread.join(5)
        service._loop.close()
    if failures:
        raise failures[0]


async def _mpris_is_there(bus):
    node = await bus.introspect(MPRIS, "/org/mpris/MediaPlayer2")
    names = {interface.name for interface in node.interfaces}
    assert names >= {"org.mpris.MediaPlayer2", "org.mpris.MediaPlayer2.Player"}


def test_over_a_real_bus(qapp, library, player, private_bus, monkeypatch):
    there = []  # what the object had when the name was asked for
    heard = []
    real = MessageBus.request_name

    async def request_name(bus, name, *flags):
        there.extend(interface.name for interface in bus._path_exports.get(PATH, []))
        return await real(bus, name, *flags)

    monkeypatch.setattr(MessageBus, "request_name", request_name)

    async def client():
        bus = await MessageBus(bus_address=private_bus).connect()
        proxy = bus.get_proxy_object(MPRIS, PATH, await bus.introspect(MPRIS, PATH))
        browse = proxy.get_interface(_browse.INTERFACE)
        changed = asyncio.Event()
        browse.on_queue_changed(lambda: (heard.append("queue"), changed.set()))
        browse.on_failed(heard.append)
        proxy.get_interface("org.freedesktop.DBus.Properties").on_properties_changed(
            lambda _interface, properties, _gone: heard.append(properties)
        )

        title, items, more = await browse.call_browse("albums", 148, 1)
        assert (title, more) == ("Albums", True)
        assert {name: field.signature for name, field in items[0].items()} == FIELDS
        await browse.call_play(items[0]["id"].value, 0, False)
        await asyncio.wait_for(changed.wait(), 10)
        queue, current = await browse.call_queue()
        assert [item["id"].value for item in queue] == _songs("al148")
        assert current == 0
        await browse.call_jump_to(1)
        while (await browse.call_queue())[1] != 1:
            await asyncio.sleep(0.01)
        assert await browse.get_favourite() is False
        await browse.set_favourite(True)
        while not await browse.get_favourite():
            await asyncio.sleep(0.01)
        await browse.set_grey_listed(True)
        while not await browse.get_grey_listed():
            await asyncio.sleep(0.01)
        assert await browse.call_cover("nope/nope", 100) == ""
        assert await browse.call_browse("nonsense", 0, 0) == ["", [], False]
        await _mpris_is_there(bus)
        bus.disconnect()

    _while_it_runs(qapp, player, client)
    assert there == [_browse.INTERFACE]
    assert "This isn't in your library any more." in heard
    assert {"Favourite": Variant("b", True)} in heard


@pytest.mark.parametrize("part", ["__init__", "export"])
def test_mpris_does_without_it(qapp, library, player, private_bus, monkeypatch, part):
    def broken(*_args):
        raise RuntimeError("no")

    async def client():
        bus = await MessageBus(bus_address=private_bus).connect()
        await _mpris_is_there(bus)
        bus.disconnect()

    monkeypatch.setattr(_browse.BrowseService, part, broken)
    _while_it_runs(qapp, player, client)


class Speakers:
    """The phone layout's speakers; ``why``: what stands in the way."""

    def __init__(self, why=""):
        self.why, self.asked, self.home = why, [], 0

    def play_on(self, name, then, why_not):
        self.asked.append(name)
        why_not(self.why) if self.why else then()

    def come_home(self):
        self.home += 1


def _speakers(qapp, monkeypatch, *args):
    speakers = Speakers(*args)
    monkeypatch.setattr(qapp, "_jt_cast", speakers, raising=False)
    return speakers


def test_play_on_a_speaker(qapp, screen, monkeypatch):
    speakers = _speakers(qapp, monkeypatch)
    assert screen.call("PlayOn", "album:al1", -1, False, "Küche") == ""
    screen.settle()
    assert speakers.asked == ["Küche"] and screen.queue()[0]
    assert screen.call("PlayOn", "album:al2", -1, False, "") == ""
    assert speakers.home == 1 and speakers.asked == ["Küche"]


def test_play_on_says_why_not(qapp, screen, monkeypatch):
    speakers = _speakers(qapp, monkeypatch, "Couldn't find it.")
    assert screen.call("PlayOn", "album:al1", -1, False, "Attic") == "Couldn't find it."
    # nothing to play: the speaker isn't even looked for
    assert screen.call("PlayOn", "album:none", -1, False, "Attic")
    assert speakers.asked == ["Attic"]
    screen.settle()
    assert screen.queue() == ([], -1)


def test_play_on_a_speaker_that_never_answers(qapp, screen, monkeypatch):
    speakers, late = _speakers(qapp, monkeypatch), []
    speakers.play_on = lambda name, then, why_not: late.append(then)
    monkeypatch.setattr(_browse, "_SPEAKER_WAIT_S", 0.2)
    assert "Attic" in screen.call("PlayOn", "album:al1", -1, False, "Attic")
    late[0]()  # it turns up after all: too late
    screen.settle()
    assert screen.queue() == ([], -1)


def test_play_on_in_the_classic_window(qapp, screen, monkeypatch):
    monkeypatch.setattr(qapp, "_jt_cast", None, raising=False)
    assert screen.call("PlayOn", "album:al1", -1, False, "Attic")
    assert screen.queue() == ([], -1)
    assert screen.call("PlayOn", "album:al1", -1, False, "") == ""
    screen.settle()
    assert screen.queue()[0]


def test_the_speaker_it_plays_on(screen):
    bus = PlayerBus.get()
    screen.heard.clear()
    bus.cast_started.emit("Attic")
    bus.cast_stopped.emit()
    screen.settle()
    told = [body for member, *body in screen.heard if member == "PropertiesChanged"]
    assert told == [[{"Speaker": "Attic"}], [{"Speaker": ""}]]
