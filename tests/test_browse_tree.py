"""``browse_tree``: the library as rows another program's screen can show.

What counts: the same rows from both servers and from the downloads, nothing
in a row but the eight fields, and an error that says why in plain words.
"""

from __future__ import annotations

import contextlib

import pytest
import requests

# Now, not in a test: it keeps the get_provider it first meets.
import jellytoast.queue_manager  # noqa: F401
from jellytoast import browse_tree, library_selection, offline, providers
from jellytoast.browse_tree import BrowseError
from jellytoast.player_state import QueueKind
from tests.quick_support import _album as _album_of_the_library

FIELDS = {"id", "title", "subtitle", "kind", "playable", "browsable", "length", "cover"}


@pytest.fixture(autouse=True)
def _all_libraries(isolated_settings):
    library_selection.reset_after_server_change()
    yield
    library_selection.reset_after_server_change()


def items(page_id, start=0, count=100, title=""):
    """The rows of a page as they leave the process, checked on the way."""
    rows = browse_tree.open_page(page_id, title).fetch(start, count)
    for row in rows:
        assert set(row.item) == FIELDS
        assert {type(v) for v in row.item.values()} <= {str, bool, float}
    return [row.item for row in rows]


def ids(page_id, *args):
    return [item["id"] for item in items(page_id, *args)]


def words_of(page_id):
    """What the person at the screen reads when the page can't be shown."""
    with pytest.raises(Exception) as caught:  # noqa: PT011 - any error will do
        browse_tree.open_page(page_id).fetch(0, 100)
    return browse_tree.words_for(caught.value)


# ── the start page ──


def test_start_page(fake_provider):
    page = browse_tree.open_page("")
    assert page.title == "jellytoast"
    assert page.plays is None
    assert [(i["id"], i["title"], i["playable"]) for i in items("")] == [
        ("shuffle", "Shuffle all", True),
        ("recent", "Recently played", True),
        ("added", "Recently added", True),
        ("playlists", "Playlists", False),
        ("albums", "Albums", False),
        ("artists", "Artists", False),
        ("liked", "Liked songs", True),
    ]
    assert {i["kind"] for i in items("")} == {"page"}
    # Tapped, the first one plays; the others open.
    assert [i["browsable"] for i in items("")] == [False] + [True] * 6


# ── the same small library on both servers ──

ALBUMS = [  # id, name, artist id, artist, year, added, played, art version
    ("al1", "Moon Safari", "ar1", "Air", 1998, "2024-01-01", "2026-02-01", "v1"),
    ("al2", "Homogenic", "ar2", "Björk", 1997, "2025-01-01", "2026-01-01", "v2"),
    ("al3", "Talkie Walkie", "ar1", "Air", 2004, "2023-01-01", None, None),
]
LIKED = {"al1-2", "al2-1"}


def songs_of(album_id):
    return [(f"{album_id}-{n}", f"Song {n} of {album_id}", 100 + n) for n in (1, 2)]


class Subsonic:
    """What Navidrome answers, as far as the pages ask."""

    def __init__(self):
        self.asked = []
        self.down = None  # an exception, or the code of a refusal

    def album(self, al):
        out = {
            "id": al[0],
            "name": al[1],
            "artistId": al[2],
            "artist": al[3],
            "year": al[4],
            "created": al[5],
            "played": al[6],
            "songCount": 2,
            "path": "SECRET/path",
        }
        return {**out, "coverArt": al[7]} if al[7] else out

    def song(self, al, song):
        out = {
            "id": song[0],
            "title": song[1],
            "duration": song[2],
            "album": al[1],
            "albumId": al[0],
            "artist": al[3],
            "artistId": al[2],
            "path": "SECRET/path.flac",
            "suffix": "flac",
        }
        if al[7]:
            out["coverArt"] = al[7]
        if song[0] in LIKED:
            out["starred"] = "2026-01-01"
        return out

    def songs(self, album_id=None):
        return [
            self.song(al, song)
            for al in ALBUMS
            for song in songs_of(al[0])
            if album_id in (None, al[0])
        ]

    def __call__(self, path, params=None, server_url=None):
        from jellytoast.providers.subsonic import SubsonicError

        self.asked.append((path, dict(params or {})))
        if self.down is not None:
            raise self.down
        params = params or {}
        wanted = params.get("id")
        albums = [self.album(al) for al in ALBUMS]
        if path == "getAlbumList2":
            kind = params["type"]
            if kind == "recent":
                albums = [a for a in albums if a["played"]]
                albums.sort(key=lambda a: a["played"], reverse=True)
            elif kind == "newest":
                albums.sort(key=lambda a: a["created"], reverse=True)
            else:
                assert kind == "alphabeticalByName"
                albums.sort(key=lambda a: a["name"])
            piece = albums[params["offset"] : params["offset"] + params["size"]]
            return {"albumList2": {"album": piece}}
        if path == "getArtists":
            return {
                "artists": {
                    "index": [
                        {"artist": [{"id": "ar1", "name": "Air", "albumCount": 2}]},
                        {"artist": [{"id": "ar2", "name": "Björk", "albumCount": 1}]},
                    ]
                }
            }
        if path == "getStarred2":
            return {"starred2": {"song": [s for s in self.songs() if s["id"] in LIKED]}}
        if path == "getPlaylists":
            return {"playlists": {"playlist": [{"id": "pl1", "name": "Evening", "songCount": 2}]}}
        if path == "getPlaylist" and wanted == "pl1":
            return {"playlist": {"entry": [s for s in self.songs() if s["id"].endswith("-1")][:2]}}
        if path == "getAlbum" and wanted in [al[0] for al in ALBUMS]:
            return {"album": {**albums[int(wanted[2:]) - 1], "song": self.songs(wanted)}}
        if path == "getArtist" and wanted in ("ar1", "ar2"):
            return {"artist": {"album": [a for a in albums if a["artistId"] == wanted]}}
        if path == "getSong":
            found = [s for s in self.songs() if s["id"] == wanted]
            if found:
                return {"song": found[0]}
        if path == "search3":
            q = params["query"].lower()
            return {
                "searchResult3": {
                    "artist": [{"id": "ar1", "name": "Air", "albumCount": 2}] if q == "air" else [],
                    "album": [a for a in albums if q in (a["name"] + a["artist"]).lower()],
                    "song": [s for s in self.songs() if q in (s["title"] + s["artist"]).lower()],
                }
            }
        raise SubsonicError(70, "data not found, SECRET")


class Jellyfin:
    """What a Jellyfin server answers, as far as the pages ask."""

    def __init__(self):
        self.asked = []
        self.down = None

    def album(self, al):
        return {
            "Id": al[0],
            "Name": al[1],
            "Type": "MusicAlbum",
            "AlbumArtist": al[3],
            "AlbumArtists": [{"Id": al[2], "Name": al[3]}],
            "ProductionYear": al[4],
            "DateCreated": al[5],
            "ImageTags": {"Primary": al[7]} if al[7] else {},
            "Path": "SECRET/path",
        }

    def song(self, al, song):
        out = {
            "Id": song[0],
            "Name": song[1],
            "Type": "Audio",
            "RunTimeTicks": song[2] * 10_000_000,
            "Artists": [al[3]],
            "AlbumArtist": al[3],
            "AlbumArtists": [{"Id": al[2], "Name": al[3]}],
            "Album": al[1],
            "AlbumId": al[0],
            "ImageTags": {},
            "UserData": {"IsFavorite": song[0] in LIKED, "LastPlayedDate": al[6]},
            "MediaSources": [{"Path": "http://jf.test/stream?ApiKey=SECRET"}],
        }
        return {**out, "AlbumPrimaryImageTag": al[7]} if al[7] else out

    def songs(self, album_id=None):
        return [
            self.song(al, song)
            for al in ALBUMS
            for song in songs_of(al[0])
            if album_id in (None, al[0])
        ]

    def __call__(self, path, params=None, timeout=15):
        self.asked.append((path, dict(params or {})))
        if self.down is not None:
            raise self.down
        params = params or {}
        if path.startswith("/Items/"):
            found = [s for s in self.songs() if path == f"/Items/{s['Id']}"]
            return found[0] if found else self.refuse(404)
        return {"Items": self.items(path, params)}

    def refuse(self, status):
        response = requests.Response()
        response.status_code = status
        raise requests.HTTPError("for url: http://jf.test/?ApiKey=SECRET", response=response)

    def items(self, path, params):
        albums = [self.album(al) for al in ALBUMS]
        found = []
        if path == "/Artists/AlbumArtists":
            found = [
                {"Id": "ar1", "Name": "Air", "Type": "MusicArtist", "ImageTags": {}},
                {"Id": "ar2", "Name": "Björk", "Type": "MusicArtist", "ImageTags": {}},
            ]
        elif path == "/Playlists/pl1/Items":
            return [s for s in self.songs() if s["Id"].endswith("-1")][:2]
        elif path != "/Items":
            self.refuse(404)
        elif "SearchTerm" in params:
            q = params["SearchTerm"].lower()
            pool = {
                "Audio": self.songs(),
                "MusicAlbum": albums,
                "MusicArtist": [{"Id": "ar1", "Name": "Air", "Type": "MusicArtist"}],
            }[params["IncludeItemTypes"]]
            return [it for it in pool if q in it["Name"].lower()]
        elif params.get("ParentId"):  # an album; no library is picked here
            return self.songs(params["ParentId"]) or self.refuse(400)
        elif "AlbumArtistIds" in params:
            return [a for a in albums if a["AlbumArtists"][0]["Id"] == params["AlbumArtistIds"]]
        elif params["IncludeItemTypes"] == "Playlist":
            counted = {"ChildCount": 2} if "ChildCount" in params["Fields"] else {}
            found = [{"Id": "pl1", "Name": "Evening", "Type": "Playlist", "ImageTags": {}, **counted}]
        elif params["IncludeItemTypes"] == "Audio":
            found = self.songs()
            if params["Filters"] == "IsFavorite":
                found = [s for s in found if s["UserData"]["IsFavorite"]]
                found.sort(key=lambda s: s["Name"])
            else:
                assert (params["Filters"], params["SortBy"]) == ("IsPlayed", "DatePlayed")
                found = [s for s in found if s["UserData"]["LastPlayedDate"]]
                found.sort(key=lambda s: s["UserData"]["LastPlayedDate"], reverse=True)
        elif params["IncludeItemTypes"] == "MusicAlbum":
            assert "Filters" not in params, "an album has no plays of its own"
            key = "DateCreated" if params["SortBy"].startswith("DateCreated") else "Name"
            found = sorted(albums, key=lambda a: a[key], reverse=params["SortOrder"] == "Descending")
        first = params.get("StartIndex", 0)
        return found[first : first + params.get("Limit", 1000)]


@pytest.fixture(params=["subsonic", "jellyfin"])
def server(request, isolated_settings, monkeypatch):
    """The real provider over a made-up server's answers."""
    if request.param == "subsonic":
        from jellytoast.providers.subsonic import SubsonicProvider

        prov, answers = SubsonicProvider(), Subsonic()
        prov._server_url, prov._username, prov._password = "http://nav.test", "me", "SECRET"
        monkeypatch.setattr(prov, "_get_json", answers)
    else:
        from jellytoast.providers.jellyfin import JellyfinProvider

        prov, answers = JellyfinProvider(), Jellyfin()
        monkeypatch.setattr(prov.api, "server_url", "http://jf.test")
        monkeypatch.setattr(prov.api, "token", "SECRET")
        monkeypatch.setattr(prov.api, "user_id", "u1")
        prov.api._meta_cache.clear()
        monkeypatch.setattr(prov.api, "_get", answers)
    monkeypatch.setattr(providers, "get_provider", lambda: prov)
    answers.kind = request.param
    yield answers
    if request.param == "jellyfin":
        prov.api._meta_cache.clear()


def _album(n, title, artist, cover=""):
    return {
        "id": f"album:al{n}",
        "title": title,
        "subtitle": artist,
        "kind": "album",
        "playable": True,
        "browsable": True,
        "length": 0.0,
        "cover": cover,
    }


def _song(album, n, artist, cover):
    return {
        "id": f"track:{album}-{n}",
        "title": f"Song {n} of {album}",
        "subtitle": artist,
        "kind": "track",
        "playable": True,
        "browsable": False,
        "length": 100.0 + n,
        "cover": cover,
    }


MOON = _album(1, "Moon Safari", "Air", "al1@v1")
HOMOGENIC = _album(2, "Homogenic", "Björk", "al2@v2")
TALKIE = _album(3, "Talkie Walkie", "Air")


class TestBothServers:
    def test_albums(self, server):
        assert items("albums") == [HOMOGENIC, MOON, TALKIE]
        assert items("recent") == [MOON, HOMOGENIC]  # the third was never played
        assert items("added") == [HOMOGENIC, MOON, TALKIE]

    def test_pages_of_a_list(self, server):
        # A row or two at a time; fewer than asked for is the end.
        page = browse_tree.open_page("albums")
        assert [row.item["id"] for row in page.fetch(2, 100)] == ["album:al3"]
        assert page.fetch(3, 100) == []

    def test_an_album(self, server):
        page = browse_tree.open_page("album:al1")
        assert (page.title, page.plays) == ("Moon Safari", QueueKind.ALBUM)
        rows = page.fetch(0, 100)
        assert [r.item for r in rows] == [
            _song("al1", 1, "Air", "al1@v1"),
            _song("al1", 2, "Air", "al1@v1"),
        ]
        # The provider's own dict stays with the row, for the queue.
        assert [r.song["Id"] for r in rows] == ["al1-1", "al1-2"]
        assert browse_tree.songs_of("album:al1") == [r.song for r in rows]

    def test_artists(self, server):
        counts = ["2 albums", "1 album"] if server.kind == "subsonic" else ["", ""]
        assert [(i["id"], i["title"], i["subtitle"], i["kind"]) for i in items("artists")] == [
            ("artist:ar1", "Air", counts[0], "artist"),
            ("artist:ar2", "Björk", counts[1], "artist"),
        ]
        page = browse_tree.open_page("artist:ar1")
        assert (page.title, page.plays) == ("Air", QueueKind.ARTIST)
        assert items("artist:ar1") == [TALKIE, MOON]  # newest first, as in the app

    def test_playlists(self, server):
        (row,) = items("playlists")
        assert (row["id"], row["title"], row["subtitle"]) == ("playlist:pl1", "Evening", "2 songs")
        assert row["playable"] and row["browsable"]
        page = browse_tree.open_page("playlist:pl1")
        assert (page.title, page.plays) == ("Evening", QueueKind.PLAYLIST)
        assert ids("playlist:pl1") == ["track:al1-1", "track:al2-1"]

    def test_the_name_from_the_row_is_enough(self, server):
        browse_tree.open_page("playlist:pl1", "Evening")
        assert len(server.asked) == 1  # not the list of playlists for its name

    def test_liked_songs(self, server):
        assert ids("liked") == ["track:al2-1", "track:al1-2"]
        assert browse_tree.open_page("liked").plays is QueueKind.MANUAL

    def test_search(self, server):
        page = browse_tree.open_page("search: Air ")
        assert (page.title, page.plays) == ("Air", QueueKind.SEARCH)
        found = [(i["kind"], i["id"]) for i in items("search:Air")]
        assert found[0] == ("artist", "artist:ar1")
        assert {i for kind, i in found if kind == "album"} == {"album:al1", "album:al3"}
        order = [kind for kind, _ in found]
        assert order == sorted(order, key=["artist", "album", "track"].index)
        assert ids("search:no such thing") == []
        # Everything after the first colon is what someone typed.
        server.asked.clear()
        assert browse_tree.open_page("search:a:b").title == "a:b"
        assert server.asked
        server.asked.clear()
        assert ids("search:  ") == []
        assert not server.asked

    def test_one_song(self, server):
        assert browse_tree.find_song("al2-2")["Name"] == "Song 2 of al2"

    def test_nothing_private_gets_out(self, server):
        everything = [
            items(p)
            for p in (
                "",
                *(s.value for s in browse_tree.Section),
                "album:al1",
                "artist:ar1",
                "playlist:pl1",
                "search:Air",
            )
        ]
        assert sum(map(len, everything)) > 20
        for hint in ("SECRET", "http", "flac", "/"):
            assert hint not in repr(everything)

    def test_what_is_not_there(self, server):
        gone = "This isn't in your library any more."
        assert words_of("album:nope") == gone
        assert words_of("playlist:nope") == gone
        if server.kind == "subsonic":
            assert words_of("artist:nope") == gone
        else:  # nor does Jellyfin say so: no albums by them
            assert ids("artist:nope") == []
        with pytest.raises(Exception) as caught:  # noqa: PT011
            browse_tree.find_song("nope")
        assert browse_tree.words_for(caught.value) == gone

    def test_ids_from_outside_are_not_trusted(self, server):
        # They end up in the path of a request on Jellyfin.
        for page_id in (
            "playlist:../Users",
            "playlist:pl1/Items?x=1",
            "album:",
            "album:..",
            "album:a b",
            "album:a#b",
            "album:a%2fb",
            "track:al1-1",
            "genre:Rock",
            "nonsense",
            ":",
        ):
            assert words_of(page_id) == "This isn't in your library any more."
        with pytest.raises(BrowseError):
            browse_tree.find_song("../Users")
        assert not server.asked

    @pytest.mark.parametrize("page_id", ["recent", "added", "albums", "artists", "liked"])
    @pytest.mark.parametrize(
        "error",
        [
            requests.ConnectionError("http://nav.test/?t=SECRET"),
            requests.ReadTimeout("http://nav.test/?t=SECRET"),
        ],
    )
    def test_a_dead_server_is_no_empty_library(self, server, page_id, error):
        server.down = error
        assert words_of(page_id) == "Can't reach your music server."

    @pytest.mark.parametrize(
        "page_id", ["playlists", "album:al1", "artist:ar1", "playlist:pl1", "search:air"]
    )
    def test_nor_an_empty_album(self, server, page_id):
        server.down = requests.ConnectionError("http://nav.test/?t=SECRET")
        assert words_of(page_id) == "Can't reach your music server."

    def test_an_earlier_failure_is_over(self, server):
        server.down = requests.ConnectionError()
        with contextlib.suppress(requests.ConnectionError):  # Subsonic's doesn't say so
            providers.get_provider().get_artists()
        server.down = None
        assert ids("search:no such thing") == []


def test_words_for_what_a_server_says():
    from jellytoast.providers.subsonic import SubsonicError

    def http(status):
        response = requests.Response()
        response.status_code = status
        return requests.HTTPError("for url: http://x/?ApiKey=SECRET", response=response)

    sign_in = "Sign in to your music server in jellytoast first."
    gone = "This isn't in your library any more."
    other = "Your music server gave no useful answer. Try again."
    for error, words in (
        (http(401), sign_in),
        (SubsonicError(40, "SECRET"), sign_in),
        (http(400), gone),
        (http(404), gone),
        (SubsonicError(70, "SECRET"), gone),
        (http(500), other),
        (SubsonicError(0, "SECRET"), other),
        (KeyError("SECRET"), other),
        (StopIteration(), other),
        (BrowseError("Just so."), "Just so."),
    ):
        assert browse_tree.words_for(error) == words


def test_not_signed_in(fake_provider):
    fake_provider.is_authenticated = False
    for page_id in ("", "albums", "album:al1"):
        assert words_of(page_id) == "Sign in to your music server in jellytoast first."
    assert not fake_provider.calls


# ── how the server is asked ──


def test_albums_are_sorted_like_the_albums_page(fake_provider, isolated_settings):
    isolated_settings.library_sort_by = "AlbumArtist,SortName"
    isolated_settings.library_sort_order = "descending"
    browse_tree.open_page("albums").fetch(0, 100)
    assert fake_provider.sorts == [("MusicAlbum", "AlbumArtist,SortName", "Descending")]


def test_an_artists_albums_follow_the_artist_page(fake_provider, isolated_settings):
    isolated_settings.artist_album_sort = "name"
    isolated_settings.artist_album_sort_desc = False
    assert ids("artist:ar1", 0, 2) == ["album:al1", "album:al7"]


def test_liked_songs_on_subsonic_take_one_request(monkeypatch):
    """The provider fetches all of them to sort them: once is enough."""
    from jellytoast.providers.subsonic import SubsonicProvider

    asked = []

    def starred(path, params=None, server_url=None):
        asked.append(path)
        return {"starred2": {"song": [{"id": f"s{n}", "title": f"{n:04}"} for n in range(700)]}}

    prov = SubsonicProvider()
    prov._server_url, prov._username, prov._password = "http://nav.test", "me", "x"
    monkeypatch.setattr(prov, "_get_json", starred)
    monkeypatch.setattr(providers, "get_provider", lambda: prov)
    assert len(browse_tree.open_page("liked").fetch(0, 101)) == 700
    assert asked == ["getStarred2"]


def test_playlists_without_their_numbers(fake_provider, monkeypatch):
    """Jellyfin leaves the count out of the list; get_playlists() has it."""
    for playlist in fake_provider.playlists:
        del playlist["ChildCount"]
    monkeypatch.setattr(
        fake_provider,
        "get_playlists",
        lambda: [{"Id": "pl0", "ChildCount": 1}, {"Id": "pl1", "ChildCount": 0}],
    )
    assert [i["subtitle"] for i in items("playlists")] == ["1 song", "0 songs", "", ""]

    def broken():
        raise requests.ConnectionError

    monkeypatch.setattr(fake_provider, "get_playlists", broken)
    assert [i["title"] for i in items("playlists")] == [f"Playlist {n}" for n in range(4)]


def test_only_songs_are_songs(fake_provider, monkeypatch):
    """A Jellyfin playlist can hold videos."""
    monkeypatch.setattr(
        fake_provider,
        "get_playlist_items",
        lambda _id: [
            {"Id": "v", "Name": "A film", "Type": "Movie"},
            {"Id": "s", "Name": "A song", "Type": "Audio"},
            {"Name": "No id", "Type": "Audio"},
        ],
    )
    assert ids("playlist:pl0") == ["track:s"]
    with pytest.raises(BrowseError):
        browse_tree.find_song("al1")  # an album


# ── several libraries ──


@pytest.fixture
def two_libraries(fake_provider, monkeypatch):
    monkeypatch.setattr(library_selection, "fetch_plan", lambda _p=None: ["libA", "libB"])
    return fake_provider


def test_two_libraries_come_as_one_list(two_libraries):
    page = browse_tree.open_page("albums")
    assert [r.item["title"] for r in page.fetch(0, 30)] == [f"Album {n:03}" for n in range(30)]
    # As far as someone reads, not all of both first.
    assert [c[2:] for c in two_libraries.calls] == [(0, 100), (0, 100)]
    assert [r.item["title"] for r in page.fetch(30, 200)] == [f"Album {n:03}" for n in range(30, 150)]
    assert page.fetch(150, 10) == []


def test_shuffle_all_draws_from_both(two_libraries, isolated_settings, monkeypatch):
    def random_songs(library, limit):
        return [
            {"Id": f"{library}-{n}", "AlbumId": f"al-{library}", "Type": "Audio"}
            for n in range(limit)
        ]

    monkeypatch.setattr(two_libraries, "get_random_audio_items", random_songs)
    songs = browse_tree.songs_of("shuffle")
    assert len(songs) == isolated_settings.shuffle_queue_size
    albums = {raw["AlbumId"] for raw in songs}
    assert len(albums) == 2
    isolated_settings.grey_list = {"track": {}, "album": {sorted(albums)[0]: ""}}
    assert {raw["AlbumId"] for raw in browse_tree.songs_of("shuffle")} == {sorted(albums)[1]}


def test_two_libraries_the_way_the_server_sorts(two_libraries, isolated_settings):
    """Newest first, and also where a server can't sort the way it was asked."""
    for album in two_libraries.albums:
        album["DateCreated"] = f"2025-{album['Id'][2:]:0>4}"
    assert ids("added", 0, 3) == ["album:al149", "album:al148", "album:al147"]

    isolated_settings.library_sort_order = "descending"
    real = two_libraries.get_items
    two_libraries.get_items = lambda lib, typ, n, start, by, _order, *a, **k: real(
        lib, typ, n, start, by, "Ascending", *a, **k
    )
    assert ids("albums", 0, 3) == ["album:al0", "album:al1", "album:al2"]


def test_an_artist_in_two_libraries_is_one_artist(two_libraries):
    assert ids("artists") == [f"artist:ar{n}" for n in range(6)]


def test_two_libraries_after_a_failed_request(two_libraries, monkeypatch):
    """What was read stays, and the rest can still be read."""
    two_libraries.albums += [_album_of_the_library(n) for n in range(150, 300)]
    page = browse_tree.open_page("albums")
    assert len(page.fetch(0, 100)) == 100
    real = two_libraries.get_items

    def broken(*_a, **_k):
        raise requests.ConnectionError

    monkeypatch.setattr(two_libraries, "get_items", broken)
    assert len(page.fetch(0, 100)) == 100
    with pytest.raises(requests.ConnectionError):
        page.fetch(100, 200)
    monkeypatch.setattr(two_libraries, "get_items", real)
    assert [r.item["title"] for r in page.fetch(100, 300)] == [f"Album {n}" for n in range(100, 300)]


# ── offline ──


@pytest.fixture
def downloads(fake_provider, offline_db, monkeypatch):
    """Two albums and a playlist downloaded, a third album half."""
    from jellytoast.offline import index

    monkeypatch.setattr(offline, "is_offline_mode", lambda: True)

    def save(raw, kind, parent=None, state="complete"):
        index.upsert_node(raw["Id"], kind, raw, requested=True, state=state)
        if parent:
            index.link(parent, raw["Id"])

    for n, played, added in ((1, "2026-01-01", "2023"), (2, "2026-02-01", "2022"), (3, None, "2024")):
        album = {**fake_provider.albums[n], "DateCreated": added}
        album["UserData"] = {"LastPlayedDate": played}
        tracks = fake_provider.get_album_tracks(album["Id"])
        save(album, "album", state="complete" if n < 3 else "downloading")
        for track in reversed(tracks):
            here = n < 3 or track["IndexNumber"] == 1
            save(track, "track", album["Id"], "complete" if here else "pending")
    save(fake_provider.playlists[1], "playlist")
    index.link("pl1", "al2-t2")
    index.link("pl1", "al1-t1")
    fake_provider.calls.clear()
    return fake_provider


def test_offline_shows_the_downloads(downloads):
    assert ids("") == ["shuffle", *(s.value for s in browse_tree.Section)]
    songs = [raw["Id"] for raw in browse_tree.songs_of("shuffle")]
    here = [f"al{a}-t{n}" for a in (1, 2) for n in range(1, 7)] + ["al3-t1"]
    assert sorted(songs) == sorted(here)
    assert ids("albums") == ["album:al1", "album:al2"]
    assert ids("recent") == ["album:al2", "album:al1"]
    assert ids("added") == ["album:al1", "album:al2"]
    assert ids("artists") == ["artist:ar1", "artist:ar2"]
    assert ids("playlists") == ["playlist:pl1"]
    assert ids("liked") == ["track:al1-t1", "track:al2-t1", "track:al3-t1"]
    assert ids("album:al1") == [f"track:al1-t{n}" for n in range(1, 7)]
    assert ids("album:al3") == ["track:al3-t1"]  # what is here of it
    assert set(ids("playlist:pl1")) == {"track:al1-t1", "track:al2-t2"}
    assert browse_tree.open_page("playlist:pl1").title == "Playlist 1"
    assert ids("artist:ar2") == ["album:al2"]
    assert ids("search:album 002")[0] == "album:al2"
    assert browse_tree.find_song("al2-t3")["Name"] == "Track 3 of Album 002"
    assert not downloads.calls  # the server isn't asked for anything


def test_offline_without_the_download(downloads):
    words = "This isn't downloaded, and jellytoast is offline."
    for page_id in ("album:al9", "playlist:pl2", "artist:ar5"):
        assert words_of(page_id) == words
    for song_id in ("al9-t1", "al3-t2"):  # unknown, and still on its way
        with pytest.raises(BrowseError, match="isn't downloaded"):
            browse_tree.find_song(song_id)


# ── single rows ──


def test_a_radio_station_in_the_queue_keeps_its_address():
    row = browse_tree.song_row(
        {"Id": "r1", "Name": "KEXP", "Type": "Audio", "streamUrl": "http://x/?key=SECRET"}
    )
    assert row.item == {
        "id": "radio:r1",
        "title": "KEXP",
        "subtitle": "",
        "kind": "track",
        "playable": False,
        "browsable": False,
        "length": 0.0,
        "cover": "",
    }


def test_a_row_with_holes():
    row = browse_tree.song_row({"Id": "s1", "Artists": None, "RunTimeTicks": None})
    assert row.item["title"] == "Unknown"
    assert (row.item["subtitle"], row.item["length"]) == ("", 0.0)
    several = {"Id": "s1", "Name": "x", "Artists": ["Air", "Beck"], "AlbumArtist": "Air"}
    assert browse_tree.song_row(several).item["subtitle"] == "Air, Beck"


@pytest.mark.parametrize(
    "image_id, tag, key",
    [
        ("al1", "al-al1_9f", "al1@al-al1_9f"),
        ("al1", "", "al1"),
        ("mf-s1_9f", "mf-s1_9f", "mf-s1_9f"),
        ("", "x", ""),
        ("../x", "", ""),
    ],
)
def test_cover_keys(image_id, tag, key):
    assert browse_tree.cover_key(image_id, tag) == key
    if key:
        assert browse_tree.split_cover_key(key) == (image_id, tag)


def test_only_a_cover_key_is_one():
    for key in ("", "@v1", "a/b@v1", "http://x/y.jpg", "..", "a b"):
        assert browse_tree.split_cover_key(key) == ("", "")
