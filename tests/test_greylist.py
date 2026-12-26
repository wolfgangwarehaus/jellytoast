"""The grey list: a song or album on it stays in the library, but no shuffle,
smart playlist or radio picks it. Picked by hand it plays."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QMenu, QWidget

from jellytoast import greylist
from jellytoast.player_state import QueueContext, QueueKind
from tests.test_queue_manager import (  # noqa: F401  (fixtures)
    _capture,
    fake_provider,
    fresh_bus,
    isolated_settings_singleton,
    qm,
)
from tests.test_smart_playlist_evaluator import _jf_audio, jellyfin_provider  # noqa: F401
from tests.test_subsonic_smart_playlist import _song
from tests.test_subsonic_smart_playlist import provider as subsonic_provider  # noqa: F401

ALBUM = QueueContext(kind=QueueKind.ALBUM, source_id="A")


def _songs(n, album="A"):
    return [{"Id": f"{album}{i}", "Type": "Audio", "AlbumId": album} for i in range(n)]


def _ids(items):
    return {it["Id"] for it in items}


# ── the list ──


def test_on_and_off(fresh_bus, isolated_settings):  # noqa: F811
    from jellytoast.player_state import PlayerBus

    told = _capture(PlayerBus.get().grey_list_changed)
    greylist.put("track", "A1", True, "One")
    greylist.put("track", "A1", True, "One")  # nothing new
    greylist.put("artist", "x", True)  # not something it takes
    assert greylist.contains("track", "A1") and not greylist.contains("album", "A1")
    copy = isolated_settings.grey_list
    assert (copy["track"], copy["album"]) == ({"A1": "One"}, {})
    greylist.put("track", "A1", False)
    assert not greylist.contains("track", "A1")
    assert len(told) == 2


def test_a_broken_setting_is_an_empty_list(isolated_settings):
    for raw in ("{nope", "[]", '{"track": 3}'):
        isolated_settings._s.setValue("library/grey_list", raw)
        assert not any(isolated_settings.grey_list.values())


def test_songs_go_by_themselves_or_by_their_album(isolated_settings):
    songs = _songs(3) + _songs(2, "B")
    assert greylist.without(songs) == songs
    greylist.put("track", "A1", True)
    greylist.put("album", "B", True)
    assert _ids(greylist.without(songs)) == {"A0", "A2"}
    assert greylist.shuffle_starts(songs) == [0, 2]
    assert greylist.shuffle_starts(songs, "B") == [0, 2, 3, 4]
    assert greylist.shuffle_starts(songs[3:]) == [0, 1]  # nothing but those


def test_a_library_shuffle_is_as_long_as_it_should_be(isolated_settings):
    greylist.put("album", "B", True)
    batches = [_songs(3) + _songs(2, "B"), _songs(5, "C")]
    got = greylist.random_songs(lambda n: batches.pop(0), 5)
    assert len(got) == 5 and not any(s["AlbumId"] == "B" for s in got)
    # Nearly everything on the list: it gives up, it doesn't hang.
    assert greylist.random_songs(lambda n: _songs(5, "B"), 5) == []


def test_without_a_list_the_server_is_asked_once(isolated_settings):
    asked = []
    greylist.random_songs(lambda n: asked.append(n) or _songs(2), 5)
    assert asked == [5]


# ── the queue ──


def test_shuffle_leaves_it_out_and_off_brings_it_back(qm):  # noqa: F811
    greylist.put("track", "A3", True)
    qm.bus.shuffle_changed.emit(True)
    qm.play_now(_songs(6), 0, ALBUM)
    assert _ids(qm.queue) == {"A0", "A1", "A2", "A4", "A5"}
    assert len(qm.original_items) == 6
    qm.bus.shuffle_changed.emit(False)
    assert [it["Id"] for it in qm.queue] == [f"A{i}" for i in range(6)]
    qm.bus.shuffle_changed.emit(True)
    assert "A3" not in _ids(qm.queue)


def test_in_order_it_plays(qm):  # noqa: F811
    greylist.put("track", "A3", True)
    qm.play_now(_songs(6), 0, ALBUM)
    assert len(qm.queue) == 6


def test_picked_it_plays(qm):  # noqa: F811
    greylist.put("track", "A3", True)
    qm.bus.shuffle_changed.emit(True)
    qm.play_now(_songs(6), 3, ALBUM)
    assert qm.current_item["Id"] == "A3" and len(qm.queue) == 6


def test_a_grey_album_can_be_shuffled_itself(qm):  # noqa: F811
    greylist.put("album", "A", True)
    qm.bus.shuffle_changed.emit(True)
    qm.play_now(_songs(6), 0, ALBUM)
    qm.add_to_end(_songs(1, "B"))
    qm.bus.shuffle_changed.emit(True)
    assert len(qm.queue) == 7
    # …but not as a part of something else.
    qm.play_now(_songs(6) + _songs(2, "B"), 6, QueueContext(kind=QueueKind.PLAYLIST, source_id="p"))
    assert _ids(qm.queue) == {"B0", "B1"}


@pytest.mark.parametrize("add", ["add_next", "add_to_end"])
def test_queued_by_hand_it_stays(qm, add):  # noqa: F811
    greylist.put("album", "B", True)
    qm.play_now(_songs(6), 0, ALBUM)
    getattr(qm, add)(_songs(1, "B"))
    qm.bus.shuffle_changed.emit(True)
    assert "B0" in _ids(qm.queue)


def test_added_behind_a_shuffle_the_last_song_leads_to_it(qm):  # noqa: F811
    greylist.put("track", "A1", True)
    qm.bus.shuffle_changed.emit(True)
    qm.play_now(_songs(2), 0, ALBUM)  # only A0 is in line
    told = _capture(qm.bus.queue_prefetch_request)
    qm.add_to_end(_songs(1, "B"))
    assert told and told[-1][0].item_id == "B0"


def test_listed_while_it_waits_in_a_shuffle(qm):  # noqa: F811
    qm.play_now(_songs(4) + _songs(4, "B"), 0, QueueContext(kind=QueueKind.SHUFFLE))
    greylist.put("album", "B", True)
    assert [it["Id"] for it in qm.queue] == ["A0", "A1", "A2", "A3"]
    greylist.put("track", "A0", True)  # it is playing: it plays on
    assert qm.current_item["Id"] == "A0"
    qm.bus.shuffle_changed.emit(True)
    qm.bus.shuffle_changed.emit(False)  # a library shuffle has no other order
    assert "B" not in {it["AlbumId"] for it in qm.queue}


def test_listed_while_an_album_plays_in_order(qm):  # noqa: F811
    qm.play_now(_songs(4), 0, ALBUM)
    greylist.put("track", "A2", True)
    assert len(qm.queue) == 4


def test_radio(qm, monkeypatch):  # noqa: F811
    from jellytoast import queue_manager

    greylist.put("track", "A1", True)

    class Mix:
        def get_instant_mix(self, _id, count=0):
            return _songs(3)

    monkeypatch.setattr(queue_manager, "get_provider", Mix)
    assert _ids(qm._radio_fetch_batch("album", "x", "", 0)) == {"A0", "A2"}


def test_play_with_shuffle_on_starts_elsewhere(isolated_settings):
    greylist.put("track", "A0", True)
    assert greylist.first_song(_songs(3)) == 0
    isolated_settings.shuffle = True
    assert greylist.first_song(_songs(3)) == 1


def test_the_cached_library_shuffle(qapp, fresh_bus, isolated_settings):  # noqa: F811
    from types import SimpleNamespace

    from jellytoast.shuffle_primer import _ShufflePrimerMixin

    installed = []
    win = SimpleNamespace(
        _shuffle_in_flight=False,
        _random_queue_cache=_songs(2) + _songs(2, "B"),
        _install_shuffle_queue=lambda items, _label: installed.append(items),
        _prime_random_queue_async=lambda: None,
    )
    greylist.put("album", "B", True)
    _ShufflePrimerMixin._library_shuffle(win)
    assert _ids(installed[0]) == {"A0", "A1"}


# ── smart playlists ──

ROCK = {"field": "genre", "op": "equals", "value": "Rock"}
AIR = {"field": "artist", "op": "equals", "value": "Air"}


def test_smart_playlist_on_jellyfin_is_filled_up(jellyfin_provider, isolated_settings):  # noqa: F811
    p = jellyfin_provider
    library = [_jf_audio(str(n), genres=["Rock"]) for n in range(20)]
    asked = []

    def get(_path, params=None):
        asked.append(params["Limit"])
        return {"Items": library[: params["Limit"]]}

    p.api._get = get
    rules = {"match": "all", "rules": [ROCK], "limit": 4}
    assert [s["Id"] for s in p.query_items(rules)] == ["0", "1", "2", "3"]
    assert asked == [4]
    greylist.put("track", "1", True)
    assert [s["Id"] for s in p.query_items(rules)] == ["0", "2", "3", "4"]
    assert asked == [4, 4, 8]


@pytest.mark.parametrize("match", ["all", "any"])
def test_smart_playlist_on_jellyfin(jellyfin_provider, isolated_settings, match):  # noqa: F811
    p = jellyfin_provider
    p.next_response = {
        "Items": [_jf_audio(x, genres=["Rock"], artists=["Air"]) for x in ("a", "b")]
    }
    greylist.put("track", "a", True)
    assert _ids(p.query_items({"match": match, "rules": [ROCK, AIR]})) == {"b"}


@pytest.mark.parametrize("match", ["all", "any"])
def test_smart_playlist_on_subsonic(subsonic_provider, isolated_settings, match):  # noqa: F811
    p = subsonic_provider
    songs = [{**_song(x), "albumId": f"al-{x}"} for x in ("s1", "s2", "s3")]
    p.responses["getSongsByGenre"] = {"songsByGenre": {"song": songs}}
    greylist.put("album", "al-s1", True)
    rules = [ROCK, {"field": "genre", "op": "equals", "value": "Pop"}]
    if match == "all":
        rules = [ROCK]
    got = p.query_items({"match": match, "rules": rules, "limit": 2})
    assert [s["Id"] for s in got] == ["s2", "s3"]  # it doesn't use up the limit


# ── the desktop's menus ──


def test_menu_entry_switches(qapp, isolated_settings, monkeypatch):
    from jellytoast import toast
    from jellytoast.greylist_menu import add_grey_list_action

    monkeypatch.setattr(toast, "show_toast", lambda *_a, **_k: None)
    host = QWidget()
    for text, on in (("Add to grey list", True), ("Remove from grey list", False)):
        act = add_grey_list_action(QMenu(host), "album", "al1", "Album", host=host)
        assert act.text() == text
        act.trigger()
        assert greylist.contains("album", "al1") is on
