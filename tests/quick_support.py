"""Shared pieces for Qt Quick front end tests: a fake library behind the
provider API, and a fixture that loads the real QML against it with a
``Rig`` (jellytoast/quick/rig.py) to drive it.

    def test_something(quick):
        quick.tap("text:Album 3")
        quick.wait_for("trackList")
"""

from __future__ import annotations

from typing import Any, Dict, List

import pytest

from jellytoast.providers.base import MediaProvider

N_ALBUMS = 150
TRACKS_PER_ALBUM = 6
ARTISTS = ["Air", "Björk", "Boards of Canada", "Caribou", "Daft Punk", "Four Tet"]
GENRES = ["Ambient", "Electronic", "Pop", "Rock"]


def _album(i: int) -> Dict[str, Any]:
    artist = ARTISTS[i % len(ARTISTS)]
    return {
        "Id": f"al{i}",
        "Name": f"Album {i:03d}",
        "AlbumArtist": artist,
        "AlbumArtists": [{"Id": f"ar{i % len(ARTISTS)}", "Name": artist}],
        "ProductionYear": 1990 + i % 30,
        "Genre": GENRES[i % len(GENRES)],
        "UserData": {"IsFavorite": i % 10 == 0},
        "Type": "MusicAlbum",
    }


def _track(album: Dict[str, Any], n: int) -> Dict[str, Any]:
    return {
        "Id": f"{album['Id']}-t{n}",
        "Name": f"Track {n} of {album['Name']}",
        "IndexNumber": n,
        "ParentIndexNumber": 1,
        "RunTimeTicks": (150 + n * 10) * 10_000_000,
        "Artists": [album["AlbumArtist"]],
        "AlbumArtist": album["AlbumArtist"],
        "AlbumArtists": album["AlbumArtists"],
        "Album": album["Name"],
        "AlbumId": album["Id"],
        "Type": "Audio",
        "UserData": {"IsFavorite": n == 1},
    }


class FakeProvider:
    """The slice of the provider API the Quick UI uses. Records calls."""

    is_authenticated = True
    kind = "jellyfin"
    server_url = "http://fake"
    supports_playlist_editing = True
    password = "secret"  # authenticate() accepts only this

    def __init__(self):
        self.albums = [_album(i) for i in range(N_ALBUMS)]
        self.artists = [
            {
                "Id": f"ar{i}",
                "Name": n,
                "Type": "MusicArtist",
                "ChildCount": sum(1 for a in self.albums if a["AlbumArtist"] == n),
            }
            for i, n in enumerate(ARTISTS)
        ]
        self.playlists = [
            {"Id": f"pl{i}", "Name": f"Playlist {i}", "Type": "Playlist", "ChildCount": 5}
            for i in range(4)
        ]
        self.songs = sorted(
            (_track(a, n) for a in self.albums[:30] for n in range(1, 4)), key=lambda t: t["Name"]
        )
        self.calls: List[tuple] = []
        self.sorts: List[tuple] = []

    def get_items(
        self,
        parent_id,
        item_types,
        limit=100,
        start=0,
        sort_by="SortName",
        sort_order="Ascending",
        recursive=True,
        genre_ids="",
        filters="",
        **kw,
    ):
        self.calls.append(("get_items", item_types, start, limit))
        self.sorts.append((item_types, sort_by, sort_order))
        if item_types == "MusicAlbum":
            pool = [a for a in self.albums if not genre_ids or a["Genre"] == genre_ids]
            if parent_id in ("libA", "libB"):  # two music libraries: even / odd albums
                pool = [a for a in pool if (int(a["Id"][2:]) % 2 == 0) == (parent_id == "libA")]
        elif item_types == "Playlist":
            pool = self.playlists
        elif item_types == "Audio":
            pool = self.songs
        else:
            pool = []
        if sort_order == "Descending":
            pool = list(reversed(pool))
        if "IsFavorite" in (filters or ""):
            pool = [x for x in pool if (x.get("UserData") or {}).get("IsFavorite")]
        page = pool[start : start + limit]
        return {"Items": [dict(a) for a in page], "TotalRecordCount": len(pool)}

    # ── playlist editing ──
    def get_playlists(self):
        return [dict(p) for p in self.playlists]

    def add_to_playlist(self, playlist_id, item_ids):
        self.calls.append(("add_to_playlist", playlist_id, list(item_ids)))

    def create_playlist(self, name, item_ids):
        self.calls.append(("create_playlist", name, list(item_ids)))
        pid = f"pl{len(self.playlists)}"
        self.playlists.append(
            {"Id": pid, "Name": name, "Type": "Playlist", "ChildCount": len(item_ids)}
        )
        return pid

    def remove_from_playlist(self, playlist_id, entries):
        self.calls.append(("remove_from_playlist", playlist_id, [pos for pos, _it in entries]))

    def rename_playlist(self, playlist_id, name):
        self.calls.append(("rename_playlist", playlist_id, name))

    def delete_playlist(self, playlist_id):
        self.calls.append(("delete_playlist", playlist_id))
        self.playlists = [p for p in self.playlists if p["Id"] != playlist_id]

    # ── internet radio ──
    stations = None

    def get_internet_radio_stations(self, strict=False):
        if self.stations is None:
            self.stations = [
                {
                    "id": "r1",
                    "name": "KEXP",
                    "streamUrl": "https://kexp.example/stream",
                    "homePageUrl": "https://kexp.org",
                },
            ]
        return [dict(s) for s in self.stations]

    def create_internet_radio_station(self, name, stream_url, home_page_url=None):
        self.calls.append(("create_station", name, stream_url))
        self.get_internet_radio_stations()
        st = {
            "id": f"r{len(self.stations) + 1}",
            "name": name,
            "streamUrl": stream_url,
            "homePageUrl": home_page_url or "",
        }
        self.stations.append(st)
        return st

    def delete_internet_radio_station(self, station_id):
        self.calls.append(("delete_station", station_id))
        self.stations = [s for s in self.stations if s["id"] != station_id]

    def get_libraries(self):
        return [
            {"Id": "libA", "Name": "Music", "CollectionType": "music"},
            {"Id": "libB", "Name": "Vinyl rips", "CollectionType": "music"},
        ]

    def get_item(self, item_id):
        self.calls.append(("get_item", item_id))
        for pool in (self.albums, self.artists, self.playlists):
            for x in pool:
                if x["Id"] == item_id:
                    return dict(x)
        return {}

    def get_album_tracks(self, album_id):
        self.calls.append(("get_album_tracks", album_id))
        album = next(a for a in self.albums if a["Id"] == album_id)
        return [_track(album, n) for n in range(1, TRACKS_PER_ALBUM + 1)]

    def get_artists(self, limit=200, start_index=0, parent_id=""):
        self.calls.append(("get_artists", start_index, limit))
        return [dict(a) for a in self.artists[start_index : start_index + limit]]

    def get_artist_albums(self, artist_id):
        self.calls.append(("get_artist_albums", artist_id))
        return [dict(a) for a in self.albums if a["AlbumArtists"][0]["Id"] == artist_id]

    get_recently_played_albums = MediaProvider.get_recently_played_albums

    def take_request_error(self):
        return None

    def get_genres(self):
        return [{"Id": g, "Name": g, "Type": "MusicGenre"} for g in GENRES]

    def get_playlist_items(self, playlist_id):
        self.calls.append(("get_playlist_items", playlist_id))
        n = int(playlist_id[2:])
        return [_track(self.albums[(n * 7 + k) % len(self.albums)], 1 + k % 3) for k in range(5)]

    def search_all(self, term, songs=12, albums=14, artists=14):
        self.calls.append(("search_all", term))
        t = term.lower()
        return {
            "MusicArtist": [a for a in self.artists if t in a["Name"].lower()][:artists],
            "MusicAlbum": [a for a in self.albums if t in a["Name"].lower()][:albums],
            "Audio": [s for s in self.songs if t in s["Name"].lower()][:songs],
        }

    def get_latest_media(self, library_id="", limit=16):
        self.calls.append(("get_latest_media", limit))
        return [dict(a) for a in self.albums[-limit:]][::-1]

    def get_random_audio_items(self, parent_id, limit=500):
        self.calls.append(("get_random_audio_items", limit))
        return [dict(t) for t in self.songs[:limit]]

    def get_instant_mix(self, item_id, count=50):
        self.calls.append(("get_instant_mix", item_id))
        return self.songs[:10]

    def get_similar_songs(self, item_id, count=50):
        self.calls.append(("get_similar_songs", item_id))
        return self.songs[:10]

    def get_genre_radio(self, genre, count=50):
        self.calls.append(("get_genre_radio", genre))
        return self.songs[:10]

    def get_lyrics(self, item_id):
        self.calls.append(("get_lyrics", item_id))
        return {
            "Lyrics": [{"Text": f"Line {i}", "Start": i * 5_000 * 10_000} for i in range(1, 30)]
        }

    def probe(self, server_url):
        self.calls.append(("probe", server_url))
        if "nothing-here" in server_url:
            return None
        from types import SimpleNamespace

        return SimpleNamespace(product_name="Fakefin")

    def authenticate(self, server_url, username, password):
        self.calls.append(("authenticate", server_url, username))
        if password != self.password:
            raise RuntimeError("401 Unauthorized")
        self.is_authenticated = True

    qc_polls_until_approved = 2

    def quick_connect_available(self, server_url):
        return True

    def quick_connect_start(self, server_url):
        self.calls.append(("qc_start", server_url))
        return ("s3cret", "482915")

    def quick_connect_approved(self, server_url, secret):
        self.qc_polls_until_approved -= 1
        return self.qc_polls_until_approved <= 0

    def quick_connect_finish(self, server_url, secret):
        self.calls.append(("qc_finish", secret))
        self.is_authenticated = True

    def server_logout(self):
        self.calls.append(("server_logout",))
        self.is_authenticated = False
        return True

    def get_image_url(self, item_id, kind="Primary", size=0, *a, **k):
        return ""  # no network: covers fall back to the surface colour

    def toggle_favorite(self, item_id, favorite):
        self.calls.append(("toggle_favorite", item_id, favorite))


@pytest.fixture
def fake_provider(monkeypatch):
    import jellytoast.providers as providers
    from jellytoast.quick import models

    prov = FakeProvider()
    monkeypatch.setattr(providers, "get_provider", lambda: prov)
    monkeypatch.setattr(models, "_provider", lambda: prov)
    return prov


@pytest.fixture
def quick(qapp, fake_provider, isolated_settings):
    """The real Main.qml over the fake library, at phone size, with a Rig.
    Settings are a fresh, pinned instance: the phone tests change quality,
    theme, EQ… and none of that may leak into a later test."""
    from jellytoast import quick as quick_ui
    from jellytoast.player_state import NowPlaying, get_now_playing, set_now_playing
    from jellytoast.quick.rig import Rig
    from jellytoast.settings import get_settings

    settings = get_settings()
    settings.quick_section = "album"  # every test starts on Albums
    from jellytoast import library_selection as _ls

    _ls.reset_after_server_change()  # module state: no libraries known, 'all'
    # Module state too: a desktop test's cached playlist list (same fake
    # server url) left the phone picker empty in a full run.
    from jellytoast import playlist_actions as _pa

    _pa.invalidate_cache()
    saved_np = get_now_playing()
    set_now_playing(NowPlaying())  # global — never inherit another test's track
    engine = quick_ui.build_engine(qapp, start_core=False)
    rig = Rig(engine)
    rig.provider = fake_provider
    rig.window.resize(402, 874)
    if fake_provider.is_authenticated:
        engine._jt_keep[1]["albums"].reload()
        rig.wait_until(
            lambda: rig.engine.rootContext().contextProperty("albums").property("count") > 0
        )
    rig.wait_idle()
    yield rig
    # Really destroy the window + engine: a closed-but-alive window can keep
    # the (global) mouse device's grab and swallow the next test's taps.
    from PySide6.QtCore import QCoreApplication, QEvent

    rig.window.close()
    rig.window.deleteLater()
    engine.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QCoreApplication.processEvents()
    set_now_playing(saved_np)
    _ls.reset_after_server_change()
