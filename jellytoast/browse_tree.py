"""The library as pages of plain rows, for a screen outside this process.

``media_controls/_browse.py`` puts these on D-Bus; a car's screen is what they
were made for. A page has an id, a row has eight plain fields (``_item``), and
a song's row also keeps the provider's own dict: that one goes to the queue
and nowhere else.

    ""                                     the start page: ``SHUFFLE``, then one
                                           row per ``Section``
    shuffle                                songs from all over the library, others
                                           each time; a row to play, not to open
    recent, added, playlists, …            ``Section``
    album:ID   artist:ID   playlist:ID     what is in it
    search:WORDS                           artists, albums and songs
    track:ID                               no page, only something to play

The server fills them (``_Server``), or the downloads in offline mode
(``_Downloads``). Nearly everything here waits for the network or the disk, so
it runs on the pool, never on the GUI thread. What goes wrong is a
``BrowseError`` or whatever the provider raised; ``words_for`` puts either in
words for the person at that screen.
"""

from __future__ import annotations

import random
import re
from collections import deque
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Dict, List, NamedTuple, Optional

from PySide6.QtCore import QCoreApplication

from jellytoast import greylist
from jellytoast.player_state import QueueKind

# As many songs as one Play puts in the queue. All of it is handed around with
# every track, and shuffling 1000 takes four times as long as 500: with more
# than that a phone stands still for a moment.
MAX_SONGS = 500
# Rows per request where nobody asked for more.
_PIECE = 100


class Kind(str, Enum):
    """What a row is. Also the first half of its id: ``album:ID``."""

    PAGE = "page"
    ALBUM = "album"
    ARTIST = "artist"
    PLAYLIST = "playlist"
    TRACK = "track"


class Section(str, Enum):
    """The start page's rows, in their order. ``_Server`` and ``_Downloads``
    have a method of the same name for each."""

    RECENT = "recent"
    ADDED = "added"
    PLAYLISTS = "playlists"
    ALBUMS = "albums"
    ARTISTS = "artists"
    LIKED = "liked"


_SEARCH = "search"
# The start page's first row: a tap plays the whole library, shuffled.
SHUFFLE = "shuffle"

# What a section lists, and how many of its rows one Play takes (0: only a row
# can be played, not the page). An album is a request of its own.
_SECTIONS = {
    Section.RECENT: (Kind.ALBUM, 20),
    Section.ADDED: (Kind.ALBUM, 20),
    Section.PLAYLISTS: (Kind.PLAYLIST, 0),
    Section.ALBUMS: (Kind.ALBUM, 0),
    Section.ARTISTS: (Kind.ARTIST, 0),
    Section.LIKED: (Kind.TRACK, MAX_SONGS),
}


class BrowseError(Exception):
    """Can't be done; the message says why, for the person at the screen."""


class Row(NamedTuple):
    item: Dict[str, Any]  # what may leave the process, see _item()
    song: Optional[Dict[str, Any]] = None  # the provider's dict of a song


@dataclass(frozen=True)
class Page:
    title: str
    # fetch(start, count): the rows from ``start`` on, ``count`` of them or
    # more. Fewer means the list ends there.
    fetch: Callable[[int, int], List[Row]]
    # What the queue is called when the page is played, and how many rows of
    # it are taken. None: only its rows can be played, one at a time.
    plays: Optional[QueueKind] = None
    plays_rows: int = 0


# ── rows ────────────────────────────────────────────────────────────────────


def _item(
    kind: Kind,
    row_id: str,
    title: str,
    subtitle: str = "",
    *,
    playable: bool = True,
    browsable: bool = True,
    length: float = 0.0,
    cover: str = "",
) -> Dict[str, Any]:
    return {
        "id": row_id,
        "title": title,
        "subtitle": subtitle,
        "kind": kind.value,
        "playable": playable,
        "browsable": browsable,
        "length": length,
        "cover": cover,
    }


def _section_row(section: Section) -> Row:
    whole = bool(_SECTIONS[section][1])
    return Row(_item(Kind.PAGE, section.value, page_title(section), playable=whole))


def _row(kind: Kind, raw: Dict[str, Any]) -> Row:
    """A provider's dict as a row."""
    if kind is Kind.TRACK:
        return song_row(raw)
    item_id = str(raw.get("Id") or "")
    if kind is Kind.ALBUM:
        subtitle = _album_artist(raw)
    elif kind is Kind.ARTIST:
        subtitle = _albums_word(raw.get("ChildCount"))
    else:
        subtitle = _songs_word(raw.get("ChildCount"))
    tags = raw.get("ImageTags")
    # No image on the server (as in quick/models.py): don't ask for one.
    has_art = not isinstance(tags, dict) or bool(tags.get("Primary"))
    cover = cover_key(item_id, (tags or {}).get("Primary") or "") if has_art else ""
    return Row(_item(kind, f"{kind.value}:{item_id}", _name(raw), subtitle, cover=cover))


def song_row(raw: Dict[str, Any]) -> Row:
    """A song of a page or of the queue."""
    if raw.get("streamUrl"):
        # A radio station in the queue. Its address may hold a key of its own,
        # and it isn't in the library, so there is nothing to play it by.
        item = _item(
            Kind.TRACK, f"radio:{raw.get('Id') or ''}", _name(raw), playable=False, browsable=False
        )
        return Row(item, raw)
    from jellytoast.queue_manager import track_art

    artists = ", ".join(a for a in raw.get("Artists") or [] if isinstance(a, str))
    item = _item(
        Kind.TRACK,
        f"{Kind.TRACK.value}:{raw.get('Id') or ''}",
        _name(raw),
        artists or _album_artist(raw),
        browsable=False,
        length=(raw.get("RunTimeTicks") or 0) / 10_000_000,
        cover=cover_key(*track_art(raw)),
    )
    return Row(item, raw)


def _name(raw: Dict[str, Any]) -> str:
    return str(raw.get("Name") or QCoreApplication.translate("Browse", "Unknown"))


def _album_artist(raw: Dict[str, Any]) -> str:
    if raw.get("AlbumArtist"):
        return str(raw["AlbumArtist"])
    names = [a.get("Name") for a in raw.get("AlbumArtists") or [] if isinstance(a, dict)]
    return ", ".join(n for n in names if n)


def _artist_name(albums: List[Dict[str, Any]], artist_id: str) -> str:
    """As their albums spell it."""
    for album in albums:
        for artist in album.get("AlbumArtists") or []:
            if isinstance(artist, dict) and artist.get("Id") == artist_id and artist.get("Name"):
                return str(artist["Name"])
    return _album_artist(albums[0]) if albums else ""


def _is_song(raw: Dict[str, Any]) -> bool:
    return bool(raw.get("Id")) and raw.get("Type", "Audio") == "Audio"


# ── ids and cover keys ──────────────────────────────────────────────────────

_PLAIN = re.compile(r"[^\s/\\?#&%@]{1,500}")


def plain_id(item_id: str) -> bool:
    """Whether this can be an item's id. Ids go into the path of a request
    (Jellyfin), and here they come from another program."""
    return bool(_PLAIN.fullmatch(item_id)) and item_id.strip(".") != ""


def cover_key(image_id: str, tag: str = "") -> str:
    """What ``Cover`` takes for a picture: its id and version, no address."""
    if not plain_id(image_id):
        return ""
    return image_id if not tag or tag == image_id else f"{image_id}@{tag}"


def split_cover_key(key: str) -> "tuple[str, str]":
    """``(image_id, tag)`` of a cover key, ``("", "")`` if it isn't one."""
    image_id, _, tag = key.partition("@")
    if not plain_id(image_id):
        return "", ""
    if not tag and image_id.startswith("mf-"):
        tag = image_id  # a track's own art on Navidrome is its own version
    return image_id, tag


# ── words ───────────────────────────────────────────────────────────────────


def page_title(page_id: str) -> str:
    """The name of a page that always has the same one, or nothing."""
    if not page_id:
        return "jellytoast"
    return {
        SHUFFLE: QCoreApplication.translate("Browse", "Shuffle all"),
        Section.RECENT: QCoreApplication.translate("Browse", "Recently played"),
        Section.ADDED: QCoreApplication.translate("Browse", "Recently added"),
        Section.PLAYLISTS: QCoreApplication.translate("Browse", "Playlists"),
        Section.ALBUMS: QCoreApplication.translate("Browse", "Albums"),
        Section.ARTISTS: QCoreApplication.translate("Browse", "Artists"),
        Section.LIKED: QCoreApplication.translate("Browse", "Liked songs"),
    }.get(page_id, "")


def _songs_word(count: Optional[int]) -> str:
    if count is None:
        return ""
    if count == 1:
        return QCoreApplication.translate("Browse", "1 song")
    return QCoreApplication.translate("Browse", "{0} songs").format(count)


def _albums_word(count: Optional[int]) -> str:
    if not count:
        return ""
    if count == 1:
        return QCoreApplication.translate("Browse", "1 album")
    return QCoreApplication.translate("Browse", "{0} albums").format(count)


def _gone() -> BrowseError:
    return BrowseError(
        QCoreApplication.translate("Browse", "This isn't in your library any more.")
    )


def nothing_to_play() -> BrowseError:
    return BrowseError(QCoreApplication.translate("Browse", "There is nothing to play here."))


def words_for(error: Exception) -> str:
    """Plain words for whatever went wrong. Never the error's own text: a
    failed request quotes its address, and that has the token in it."""
    if isinstance(error, BrowseError):
        return str(error)
    import requests

    if isinstance(error, (requests.ConnectionError, requests.Timeout)):
        return QCoreApplication.translate("Browse", "Can't reach your music server.")
    # An HTTP status, or the code of a Subsonic answer; the two don't overlap.
    response = getattr(error, "response", None)
    code = response.status_code if response is not None else getattr(error, "code", None)
    if code in (401, 403, 40, 41, 44):
        return QCoreApplication.translate(
            "Browse", "Sign in to your music server in jellytoast first."
        )
    if code in (400, 404, 410, 70):  # 400: Jellyfin, for the id of an album that is gone
        return str(_gone())
    return QCoreApplication.translate(
        "Browse", "Your music server gave no useful answer. Try again."
    )


# ── pages ───────────────────────────────────────────────────────────────────

# fetch(start, count) on the provider's own dicts, with Page.fetch's rule.
_Fetch = Callable[[int, int], List[Dict[str, Any]]]


def _whole(items: list) -> Callable[[int, int], list]:
    return lambda start, count: items[start : start + count]


def _rows(kind: Kind, fetch: _Fetch) -> Callable[[int, int], List[Row]]:
    return lambda start, count: [_row(kind, raw) for raw in fetch(start, count)]


def open_page(page_id: str, seen_title: str = "") -> Page:
    """The page ``page_id``. ``seen_title``: what the row that led here was
    called. Without it an album, artist or playlist has to find its name."""
    source = _source()
    if not page_id:
        shuffle = Row(_item(Kind.PAGE, SHUFFLE, page_title(SHUFFLE), browsable=False))
        return Page(page_title(""), _whole([shuffle, *map(_section_row, Section)]))
    if page_id == SHUFFLE:
        from jellytoast.settings import get_settings

        count = min(get_settings().shuffle_queue_size, MAX_SONGS)
        songs = [raw for raw in greylist.random_songs(source.any_songs, count) if _is_song(raw)]
        return Page(
            page_title(SHUFFLE), _rows(Kind.TRACK, _whole(songs)), QueueKind.SHUFFLE, MAX_SONGS
        )
    try:
        section = Section(page_id)
    except ValueError:
        return _open_container(source, page_id, seen_title)
    kind, plays_rows = _SECTIONS[section]
    return Page(
        page_title(section),
        _rows(kind, getattr(source, section.value)()),
        QueueKind.MANUAL if plays_rows else None,
        plays_rows,
    )


def _open_container(source, page_id: str, seen_title: str) -> Page:
    name, _, rest = page_id.partition(":")
    if name == _SEARCH:
        words = rest.strip()
        found = source.search(words) if words else {}
        rows = [_row(Kind.ARTIST, raw) for raw in found.get("MusicArtist") or []]
        rows += [_row(Kind.ALBUM, raw) for raw in found.get("MusicAlbum") or []]
        rows += [song_row(raw) for raw in found.get("Audio") or [] if _is_song(raw)]
        return Page(words, _whole(rows), QueueKind.SEARCH, len(rows))
    if not plain_id(rest):
        raise _gone()
    if name == Kind.ALBUM:
        songs = [raw for raw in source.album(rest) if _is_song(raw)]
        title = seen_title or str(songs[0].get("Album") or "" if songs else "")
        return Page(title, _rows(Kind.TRACK, _whole(songs)), QueueKind.ALBUM, MAX_SONGS)
    if name == Kind.PLAYLIST:
        songs = [raw for raw in source.playlist(rest) if _is_song(raw)]
        title = seen_title or source.playlist_name(rest)
        return Page(title, _rows(Kind.TRACK, _whole(songs)), QueueKind.PLAYLIST, MAX_SONGS)
    if name == Kind.ARTIST:
        albums = _in_artist_order(source.artist(rest))
        title = seen_title or _artist_name(albums, rest)
        # As many albums as it takes to fill the queue.
        return Page(title, _rows(Kind.ALBUM, _whole(albums)), QueueKind.ARTIST, MAX_SONGS)
    raise _gone()


def songs_of(page_id: str) -> List[Dict[str, Any]]:
    """Every song on a page, as the queue takes them."""
    return [row.song for row in open_page(page_id).fetch(0, MAX_SONGS) if row.song]


def find_song(song_id: str) -> Dict[str, Any]:
    """The song ``track:<song_id>`` stands for, as the queue takes it."""
    raw = _source().song(song_id) if plain_id(song_id) else None
    if not raw or not _is_song(raw):
        raise _gone()
    return raw


def _in_artist_order(albums: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The order the user picked for the artist page."""
    from jellytoast.settings import get_settings
    from jellytoast.sort_utils import sort_artist_albums

    settings = get_settings()
    return sort_artist_albums(
        albums,
        by_name=settings.artist_album_sort == "name",
        descending=bool(settings.artist_album_sort_desc),
    )


# ── where the rows come from ────────────────────────────────────────────────


def _source():
    from jellytoast.providers import get_provider
    from jellytoast.quick import offline_lib

    provider = get_provider()
    if not provider.is_authenticated:
        raise BrowseError(
            QCoreApplication.translate(
                "Browse", "Sign in to your music server in jellytoast first."
            )
        )
    return _Downloads() if offline_lib.active() else _Server(provider)


class _Server:
    """What the server has, in the libraries the user picked."""

    def __init__(self, provider):
        from jellytoast import library_selection

        self._provider = provider
        self._libraries = library_selection.fetch_plan(provider) or [""]

    def _ask(self, call, *args, **kwargs):
        """A provider call that raises when it failed. Subsonic's mostly
        answer with nothing instead (see ``take_request_error``)."""
        self._provider.take_request_error()
        answer = call(*args, **kwargs)
        if not (any(answer.values()) if isinstance(answer, dict) else answer):
            error = self._provider.take_request_error()
            if error is not None:
                raise error
        return answer

    def _items(
        self, item_type: str, sort_by: str, order: str, filters: str = "", piece: int = _PIECE
    ) -> _Fetch:
        def fetch(library: str, start: int, count: int) -> List[Dict[str, Any]]:
            answer = self._ask(
                self._provider.get_items,
                library,
                item_type,
                count,
                start,
                sort_by,
                order,
                True,
                filters=filters,
            )
            return (answer or {}).get("Items") or []

        return self._everywhere(fetch, sort_by, piece)

    def _everywhere(self, fetch, sort_by: str, piece: int = _PIECE) -> _Fetch:
        """``fetch(library, start, count)`` over every library picked."""
        if len(self._libraries) > 1:
            return _Merged(fetch, self._libraries, sort_by, piece)
        return lambda start, count: fetch(self._libraries[0], start, max(count, piece))

    def recent(self) -> _Fetch:
        def fetch(library, start, count):
            return self._ask(self._provider.get_recently_played_albums, library, count, start)

        return self._everywhere(fetch, "DatePlayed")

    def added(self) -> _Fetch:
        return self._items("MusicAlbum", "DateCreated,SortName", "Descending")

    def albums(self) -> _Fetch:
        from jellytoast.settings import get_settings

        settings = get_settings()  # as the Albums page is sorted
        order = "Descending" if settings.library_sort_order == "descending" else "Ascending"
        return self._items("MusicAlbum", settings.library_sort_by or "SortName", order)

    def artists(self) -> _Fetch:
        def fetch(library, start, count):
            return self._ask(self._provider.get_artists, count, start, parent_id=library)

        return self._everywhere(fetch, "SortName")

    def liked(self) -> _Fetch:
        # A provider that has to sort them itself fetches all of them for
        # every piece, so take them all with the first.
        sorts = getattr(self._provider, "sorts_songs_server_side", True)
        piece = _PIECE if sorts else 5000
        return self._items("Audio", "SortName", "Ascending", "IsFavorite", piece)

    def any_songs(self, count: int) -> List[Dict[str, Any]]:
        songs: List[Dict[str, Any]] = []
        for library in self._libraries:
            songs += self._ask(self._provider.get_random_audio_items, library, limit=count) or []
        # From several libraries: as many of each as chance has it.
        return songs if len(self._libraries) == 1 else random.sample(songs, min(count, len(songs)))

    def playlists(self) -> _Fetch:
        playlists = self._playlists()
        if any(p.get("ChildCount") is None for p in playlists):
            # Jellyfin counts the songs only where it is asked to, and
            # get_playlists() does ask. Without the numbers it works too.
            try:
                counts = {p.get("Id"): p.get("ChildCount") for p in self._provider.get_playlists()}
            except Exception:
                counts = {}
            playlists = [{**p, "ChildCount": counts.get(p.get("Id"))} for p in playlists]
        return _whole(playlists)

    def _playlists(self) -> List[Dict[str, Any]]:
        # In one go: Subsonic has no other way.
        answer = self._ask(
            self._provider.get_items, "", "Playlist", 1000, 0, "SortName", "Ascending", True
        )
        return (answer or {}).get("Items") or []

    def playlist_name(self, playlist_id: str) -> str:
        return next((_name(p) for p in self._playlists() if p.get("Id") == playlist_id), "")

    def playlist(self, playlist_id: str) -> List[Dict[str, Any]]:
        return self._ask(self._provider.get_playlist_items, playlist_id) or []

    def album(self, album_id: str) -> List[Dict[str, Any]]:
        return self._ask(self._provider.get_album_tracks, album_id) or []

    def artist(self, artist_id: str) -> List[Dict[str, Any]]:
        return self._ask(self._provider.get_artist_albums, artist_id) or []

    def search(self, words: str) -> Dict[str, List[Dict[str, Any]]]:
        return self._ask(self._provider.search_all, words, songs=20, albums=14, artists=10) or {}

    def song(self, song_id: str) -> Optional[Dict[str, Any]]:
        return self._ask(self._provider.get_item, song_id)


class _Merged:
    """Several libraries as one list. The server sorts each of them; this
    takes whichever row comes next and reads a library only as far as someone
    got (``library_selection.fetch_union`` reads all of all of them first)."""

    class _Part:
        def __init__(self, library: str):
            self.library = library
            self.read = 0
            self.done = False
            self.ahead: deque = deque()  # read, not taken yet

    def __init__(self, fetch, libraries: List[str], sort_by: str, piece: int):
        from jellytoast.library_selection import union_sort_key

        self._fetch = fetch
        self._key = union_sort_key(sort_by)
        self._piece = piece
        self._parts = [self._Part(library) for library in libraries]
        self._pick = None  # min or max: the way the lists run
        self._rows: List[Dict[str, Any]] = []
        self._ids: set = set()

    def __call__(self, start: int, count: int) -> List[Dict[str, Any]]:
        while len(self._rows) < start + count:
            for part in self._parts:
                if not part.ahead and not part.done:
                    # If this fails nothing is lost: the next call asks again.
                    items = self._fetch(part.library, part.read, self._piece)
                    part.read += len(items)
                    part.done = len(items) < self._piece
                    part.ahead.extend(items)
            waiting = [part for part in self._parts if part.ahead]
            if not waiting:
                break
            if self._pick is None:
                self._pick = self._direction(waiting)
            part = self._pick(waiting, key=lambda p: self._key(p.ahead[0]))
            raw = part.ahead.popleft()
            if raw.get("Id") not in self._ids:  # an artist can be in two of them
                self._ids.add(raw.get("Id"))
                self._rows.append(raw)
        return self._rows[start : start + count]

    def _direction(self, parts):
        """From the rows, not from what was asked: a server may sort one way
        only (Subsonic's album names always go up)."""
        for part in parts:
            first, last = self._key(part.ahead[0]), self._key(part.ahead[-1])
            if first != last:
                return max if first > last else min
        return min


class _Downloads:
    """The same pages from what is downloaded, in offline mode."""

    def recent(self) -> _Fetch:
        def played(album):
            return str((album.get("UserData") or {}).get("LastPlayedDate") or "")

        return _whole(sorted(self._all("album"), key=played, reverse=True))

    def added(self) -> _Fetch:
        def created(album):
            return str(album.get("DateCreated") or "")

        return _whole(sorted(self._all("album"), key=created, reverse=True))

    def albums(self) -> _Fetch:
        return _whole(self._all("album"))

    def artists(self) -> _Fetch:
        return _whole(self._all("artist"))

    def playlists(self) -> _Fetch:
        return _whole(self._all("playlist"))

    def liked(self) -> _Fetch:
        return _whole(self._all("favSongs"))

    def any_songs(self, count: int) -> List[Dict[str, Any]]:
        songs = self._all("song")
        return random.sample(songs, min(count, len(songs)))

    @staticmethod
    def _all(kind: str) -> List[Dict[str, Any]]:
        from jellytoast.quick import offline_lib

        return offline_lib.items(kind)

    @staticmethod
    def _tracks(container_id: str, kind: str) -> List[Dict[str, Any]]:
        from jellytoast import offline
        from jellytoast.quick import offline_lib

        here = offline.downloaded_item_ids()
        songs = [raw for raw in offline_lib.tracks(container_id, kind) if raw.get("Id") in here]
        if not songs:
            raise _not_here()
        return songs

    def album(self, album_id: str) -> List[Dict[str, Any]]:
        return self._tracks(album_id, "album")

    def playlist(self, playlist_id: str) -> List[Dict[str, Any]]:
        return self._tracks(playlist_id, "playlist")

    def playlist_name(self, playlist_id: str) -> str:
        from jellytoast import offline

        return _name(offline.get_snapshot(playlist_id) or {})

    def artist(self, artist_id: str) -> List[Dict[str, Any]]:
        from jellytoast.quick import offline_lib

        albums = offline_lib.items("artistAlbums", artist_id)
        if not albums:
            raise _not_here()
        return albums

    def search(self, words: str) -> Dict[str, List[Dict[str, Any]]]:
        from jellytoast.quick import offline_lib

        return offline_lib.search(words, songs=20, albums=14, artists=10)

    def song(self, song_id: str) -> Optional[Dict[str, Any]]:
        from jellytoast import offline

        if not offline.is_downloaded(song_id):
            raise _not_here()
        return offline.get_snapshot(song_id)


def _not_here() -> BrowseError:
    return BrowseError(
        QCoreApplication.translate("Browse", "This isn't downloaded, and jellytoast is offline.")
    )
