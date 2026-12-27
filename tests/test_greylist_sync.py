"""One grey list on the server, a copy on every device."""

from __future__ import annotations

import pytest

from jellytoast import greylist, greylist_sync
from jellytoast.greylist_sync import PLAYLIST, GreyListSync, sync
from jellytoast.player_state import PlayerBus, QueueContext, QueueKind
from tests.test_queue_manager import _capture, fresh_bus  # noqa: F401

EMPTY = {"track": {}, "album": {}, "of": {}, "total": {}, "todo": []}


class Server:
    """Two albums, A with 3 songs and B with 1, and the playlists."""

    is_authenticated = supports_playlist_editing = True

    def __init__(self):
        self.albums = {"A": ["A0", "A1", "A2"], "B": ["B0"]}
        self.lists = {}  # id: (name, song ids)
        self.broken = set()  # calls that answer with nothing, like Subsonic's
        self.calls = []
        self._error = None

    def _song(self, sid):
        return {"Id": sid, "Name": f"song {sid}", "AlbumId": sid[0], "Album": f"album {sid[0]}"}

    def _asked(self, call, answer):
        self.calls.append(call)
        if call[0] in self.broken or call in self.broken:
            self._error = OSError("gone")
            return []
        return answer()

    def take_request_error(self):
        error, self._error = self._error, None
        return error

    def get_playlists(self):
        return self._asked(
            ("lists",), lambda: [{"Id": k, "Name": n} for k, (n, _s) in self.lists.items()]
        )

    def get_playlist_items(self, pid):
        return self._asked(("items", pid), lambda: [self._song(s) for s in self.lists[pid][1]])

    def get_album_tracks(self, album):
        return self._asked(("album", album), lambda: [self._song(s) for s in self.albums[album]])

    def add_to_playlist(self, pid, ids):
        if "add" in self.broken:
            raise OSError("gone")
        self.lists[pid][1].extend(ids)

    def create_playlist(self, name, ids, private=False):
        assert private
        pid = f"p{len(self.lists)}"
        self.lists[pid] = (name, list(ids))
        return pid

    def remove_from_playlist(self, pid, entries):
        for pos, _song in sorted(entries, reverse=True, key=lambda e: e[0]):
            del self.lists[pid][1][pos]

    def songs(self):
        return [s for name, songs in self.lists.values() if name == PLAYLIST for s in songs]


@pytest.fixture
def server():
    return Server()


@pytest.fixture
def device(qapp, server, isolated_settings, fresh_bus, monkeypatch):  # noqa: F811
    """``device(name)`` is the one the test goes on with; each has its own
    copy of the list. ``device.sync()`` syncs it."""
    from jellytoast import offline, providers

    def now(fn, *args, on_result=None, on_error=None):
        try:
            result = fn(*args)
        except Exception as e:
            on_error(e)
        else:
            on_result(result)

    monkeypatch.delenv("JT_NO_PLAY_REPORTS", raising=False)
    monkeypatch.setattr(greylist_sync, "run_async", now)
    monkeypatch.setattr(providers, "get_provider", lambda: server)
    monkeypatch.setattr(offline, "is_offline_mode", lambda: False)
    copies = {}
    syncer = GreyListSync()

    class Device:
        name = "phone"

        def __call__(self, name):
            copies[self.name] = isolated_settings._s.value("library/grey_list", "", type=str)
            self.name = name
            isolated_settings._s.setValue("library/grey_list", copies.get(name, ""))

        def sync(self):
            syncer.run()
            return isolated_settings.grey_list

        syncer_ = syncer

    return Device()


# ── two devices ──


def test_a_song_goes_everywhere_and_comes_off_everywhere(device, server):
    greylist.put("track", "A1", True, "One")
    assert greylist.waiting()
    device.sync()
    assert server.songs() == ["A1"] and not greylist.waiting()

    device("desktop")
    assert not greylist.contains("track", "A1")
    device.sync()
    assert greylist.contains("track", "A1") and not greylist.contains("album", "A")
    greylist.put("track", "A1", False)
    device.sync()
    assert server.songs() == []

    device("phone")
    device.sync()
    assert not greylist.contains("track", "A1")
    assert len(server.lists) == 1  # the empty playlist stays and is used again
    greylist.put("track", "B0", True)
    device.sync()
    assert len(server.lists) == 1 and server.songs() == ["B0"]


def test_an_album_goes_as_its_songs(device, server):
    greylist.put("album", "A", True, "album A")
    device.sync()
    assert server.songs() == ["A0", "A1", "A2"]
    assert greylist.contains("album", "A")

    device("desktop")
    device.sync()
    assert greylist.contains("album", "A") and greylist.contains("track", "A2")
    greylist.put("track", "A2", False)  # all of it but this one
    assert not greylist.contains("album", "A") and greylist.contains("track", "A0")
    device.sync()
    assert server.songs() == ["A0", "A1"]

    device("phone")
    device.sync()
    assert not greylist.contains("album", "A")
    greylist.put("album", "A", True)
    device.sync()
    assert sorted(server.songs()) == ["A0", "A1", "A2"]
    greylist.put("album", "A", False)
    assert not greylist.contains("track", "A0")  # here at once
    device.sync()
    assert server.songs() == []


def test_both_change_it_offline(device, server):
    greylist.put("track", "A0", True)
    device("desktop")
    greylist.put("track", "B0", True)
    greylist.put("track", "A2", True)
    greylist.put("track", "A2", False)
    device.sync()
    device("phone")
    device.sync()
    assert server.songs() == ["B0", "A0"]
    device("desktop")
    assert set(device.sync()["track"]) == {"A0", "B0"}


def test_a_song_another_app_put_in(device, server):
    server.lists["x"] = (" grey LIST", ["A1", "A1"])
    device.sync()
    assert greylist.contains("track", "A1")
    greylist.put("track", "A1", False)
    device.sync()
    assert server.lists["x"][1] == []  # both of them


def test_two_playlists_made_at_once_count_as_one(device, server):
    server.lists.update(p1=(PLAYLIST, ["A0"]), p0=(PLAYLIST, ["B0"]), q=("Road trip", ["A2"]))
    assert set(device.sync()["track"]) == {"A0", "B0"}
    greylist.put("track", "A0", False)
    greylist.put("track", "A1", True)
    device.sync()
    assert (server.lists["p0"][1], server.lists["p1"][1]) == (["B0", "A1"], [])
    assert server.lists["q"][1] == ["A2"]


def test_someone_elses_grey_list_is_not_mine(device, server):
    server.lists["p"] = (PLAYLIST, ["A0"])
    real = server.get_playlists
    server.get_playlists = lambda: [{**p, "CanDelete": False} for p in real()]
    assert device.sync()["track"] == {}


# ── what goes wrong ──


@pytest.mark.parametrize("call", ["lists", "items"])
def test_a_failed_request_is_no_empty_list(device, server, call):
    greylist.put("track", "A1", True)
    device.sync()
    server.broken.add(call)
    greylist.put("track", "B0", True)
    device.sync()
    assert greylist.contains("track", "A1") and greylist.contains("track", "B0")
    assert greylist.waiting() and device.syncer_._soon.isActive()  # tries again
    server.broken.clear()
    device.sync()
    assert server.songs() == ["A1", "B0"] and not greylist.waiting()


def test_a_change_the_server_does_not_take_stays_waiting(device, server):
    server.lists["p"] = (PLAYLIST, [])
    server.broken.add("add")
    greylist.put("track", "A1", True)
    device.sync()
    assert greylist.waiting() and greylist.contains("track", "A1")


def test_an_album_that_can_not_be_read_does_not_hold_up_the_rest(device, server):
    server.broken.add(("album", "A"))
    greylist.put("album", "A", True)
    greylist.put("track", "B0", True)
    copy = device.sync()
    assert server.songs() == ["B0"]
    assert [op[:3] for op in copy["todo"]] == [["album", "A", True]]
    assert greylist.contains("album", "A")  # still counts here


def test_a_change_during_the_sync_is_kept(device, server, isolated_settings):
    greylist.put("track", "A0", True)
    account, copy = greylist.snapshot()
    fresh, done, wrote = sync(server, copy)
    greylist.put("track", "B0", True)
    greylist.put("track", "A0", False)
    greylist.take_over(account, fresh, done)
    assert wrote and set(isolated_settings.grey_list["track"]) == {"B0"}
    device.sync()
    assert server.songs() == ["B0"]


def test_each_account_has_its_own(device, server, isolated_settings):
    greylist.put("track", "A0", True)
    account, copy = greylist.snapshot()
    result = sync(server, copy)
    isolated_settings.user_id = "someone else"
    greylist.take_over(account, *result[:2])
    assert isolated_settings.grey_list == EMPTY


# ── when ──


def test_when_it_syncs(device, server, monkeypatch):
    soon = device.syncer_._soon
    assert soon.isActive()  # at the start
    bus = PlayerBus.get()
    told = _capture(bus.playlists_changed)

    device.sync()
    soon.stop()
    bus.queue_context_changed.emit(QueueContext(kind=QueueKind.SHUFFLE))
    assert not soon.isActive()  # just looked
    device.syncer_._looked = float("-inf")
    bus.queue_context_changed.emit(QueueContext(kind=QueueKind.ALBUM))
    assert not soon.isActive()
    bus.queue_context_changed.emit(QueueContext(kind=QueueKind.SHUFFLE))
    assert soon.isActive()

    soon.stop()
    greylist.put("track", "A1", True)
    assert soon.isActive()
    soon.stop()
    device.sync()
    assert len(told) == 1 and not soon.isActive()  # the pages reload, it doesn't go round
    bus.playlists_changed.emit()  # changed in jellytoast's own playlist page
    assert soon.isActive()


def test_not_offline_and_not_signed_out(device, server, monkeypatch):
    from jellytoast import offline

    server.is_authenticated = False
    device.sync()
    server.is_authenticated = True
    monkeypatch.setattr(offline, "is_offline_mode", lambda: True)
    device.sync()
    assert server.calls == []


def test_an_album_is_counted_once(device, server):
    server.lists["p"] = (PLAYLIST, ["A0", "B0"])
    device.sync()
    server.calls.clear()
    device.sync()
    assert server.calls == [("lists",), ("items", "p")]


def test_a_listed_album_shuffled_by_itself_has_its_new_song_and_the_others(device, server):
    server.lists["p"] = (PLAYLIST, ["A0", "A1", "A2"])
    device.sync()
    songs = [{"Id": f"A{i}", "AlbumId": "A"} for i in range(4)]
    assert greylist.shuffle_starts(songs, "A") == [0, 1, 2, 3]
    assert greylist.without(songs) == []
