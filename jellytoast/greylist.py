"""The grey list: songs and albums that stay in the library, but that nothing
picks by itself any more.

Left out of: the library shuffle, any other shuffle, smart playlists and
radio. Still there to browse, search and play: whoever picks one gets it, and
so does an album or playlist played in its own order.

No UI and no network in here. This is the device's copy of the list
(``Settings.grey_list``, one per account); ``greylist_sync`` keeps it in step
with the server's. ``PlayerBus.grey_list_changed`` says it changed.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

KINDS = ("track", "album")

Song = Dict[str, Any]


def contains(kind: str, item_id: str) -> bool:
    from jellytoast.settings import get_settings

    return bool(item_id) and item_id in get_settings().grey_list.get(kind, {})


def put(kind: str, item_id: str, on: bool, name: str = "") -> None:
    """Add a song / album, or take it off: here at once, on the server with
    the next sync. ``name`` is only kept so a person can read the list."""
    from jellytoast.player_state import PlayerBus
    from jellytoast.settings import get_settings

    if kind not in KINDS or not item_id or contains(kind, item_id) == on:
        return
    settings = get_settings()
    lists = settings.grey_list
    _change(lists, kind, item_id, on, name)
    todo = [op for op in lists["todo"] if op[:2] != [kind, item_id]]
    lists["todo"] = todo + [[kind, item_id, on, name]]
    settings.grey_list = lists
    PlayerBus.get().grey_list_changed.emit()


def _change(lists: Dict[str, Any], kind: str, item_id: str, on: bool, name: str) -> None:
    if on:
        lists[kind][item_id] = name
        return
    lists[kind].pop(item_id, None)
    if kind == "track":  # its album isn't on the list as a whole any more
        lists["album"].pop(lists["of"].pop(item_id, ""), None)
    else:
        for song in [s for s, album in lists["of"].items() if album == item_id]:
            lists["track"].pop(song, None)
            del lists["of"][song]


# ── for greylist_sync ──


def waiting() -> bool:
    """Whether the server doesn't have every change made here yet."""
    from jellytoast.settings import get_settings

    return bool(get_settings().grey_list["todo"])


def snapshot() -> Tuple[str, Dict[str, Any]]:
    """Whose list this is, and the list."""
    from jellytoast.settings import get_settings

    settings = get_settings()
    return settings.grey_list_account, settings.grey_list


def take_over(account: str, fresh: Dict[str, Any], done: List[list]) -> None:
    """``fresh`` is the server's list, with the changes ``done`` in it. What
    was changed here in the meantime still goes on top."""
    from jellytoast.player_state import PlayerBus
    from jellytoast.settings import get_settings

    settings = get_settings()
    if settings.grey_list_account != account:
        return  # signed in as someone else by now
    old = settings.grey_list
    new = {**fresh, "todo": [op for op in old["todo"] if op not in done]}
    for op in new["todo"]:
        _change(new, *op)
    if new == old:
        return
    settings.grey_list = new
    if any(set(new[kind]) != set(old[kind]) for kind in KINDS):
        PlayerBus.get().grey_list_changed.emit()


def matcher(picked_album: str = "") -> Optional[Callable[[Song], bool]]:
    """A test for "is this song grey-listed", by itself or by its album; None
    with nothing on the list. Read once, so it is cheap over a long list.

    ``picked_album``: the album someone chose to play. Being on the list
    doesn't keep it from its own shuffle."""
    from jellytoast.settings import get_settings

    lists = get_settings().grey_list
    tracks = set(lists["track"])
    albums = set(lists["album"])
    if picked_album in albums:
        albums.remove(picked_album)
        tracks -= {song for song, album in lists["of"].items() if album == picked_album}
    if not tracks and not albums:
        return None
    return lambda song: song.get("Id") in tracks or song.get("AlbumId") in albums


def without(songs: List[Song]) -> List[Song]:
    """``songs`` without the grey-listed ones."""
    grey = matcher()
    return [s for s in songs if not grey(s)] if grey else songs


def shuffle_starts(songs: List[Song], picked_album: str = "") -> List[int]:
    """The places a shuffle of ``songs`` may start at. All of them if every
    song is on the list: then someone picked exactly those."""
    grey = matcher(picked_album)
    everywhere = list(range(len(songs)))
    if grey is None:
        return everywhere
    return [i for i in everywhere if not grey(songs[i])] or everywhere


def first_song(songs: List[Song], picked_album: str = "") -> int:
    """Where "play this album / playlist" starts: at the top, or with shuffle
    on at the first song a shuffle may play."""
    from jellytoast.settings import get_settings

    if not songs or not get_settings().shuffle:
        return 0
    return shuffle_starts(songs, picked_album)[0]


def random_songs(fetch: Callable[[int], List[Song]], count: int) -> List[Song]:
    """``count`` songs for a library shuffle. ``fetch(n)`` asks the server for
    n random ones; what the grey list takes out of them is asked for again, a
    few times at most (nearly everything may be on it)."""
    songs = list(fetch(count) or [])
    if matcher() is None:
        return songs
    asked = len(songs)
    found = {s.get("Id"): s for s in without(songs)}
    for _ in range(3):
        if asked < count or len(found) >= count:
            break  # the library has no more, or that's enough
        found.update((s.get("Id"), s) for s in without(list(fetch(count) or [])))
    return list(found.values())[:count]
