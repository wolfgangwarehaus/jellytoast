"""One grey list for every jellytoast on the same account.

The server keeps it: a playlist called "Grey list" with the songs in it. Both
servers have playlists, someone can look through it and tidy it anywhere, and
a song another app puts in counts too. An album goes in as its songs, and
counts as listed while all of them are in.

What ``greylist`` works with is this device's copy, so nothing waits for the
network. Changes made here are noted in the copy's ``todo`` and stay there
until the server has them, offline or not.

``sync`` runs on the pool and only talks to the server. ``GreyListSync``
(GUI thread) decides when, and puts the outcome into the copy.
"""

from __future__ import annotations

import logging
import os
import time
from typing import Any, Callable, Dict, List, Tuple

from PySide6.QtCore import QObject, Qt, QTimer, Slot
from PySide6.QtGui import QGuiApplication

from jellytoast import greylist
from jellytoast.async_io import run_async
from jellytoast.player_state import PlayerBus, QueueKind

logger = logging.getLogger(__name__)

# Not translated: devices in two languages would each make their own.
PLAYLIST = "Grey list"

_START_MS = 4000  # after the app is up
_SOON_MS = 700  # several changes in a row go out together
_RETRY_MS = 60_000
_FRESH_S = 30.0  # coming back to the app within that asks nothing


def _ask(provider, call: Callable[..., Any], *args) -> Any:
    """``call(*args)``, raising where Subsonic's calls answer with nothing: a
    failed request must never look like an empty grey list."""
    provider.take_request_error()
    answer = call(*args)
    error = provider.take_request_error()
    if error is not None:
        raise error
    return answer


def _playlists(provider) -> List[str]:
    """Ids of the grey list's playlists. One, unless two devices each made
    theirs at the same moment: then they count as one."""
    return sorted(
        p["Id"]
        for p in _ask(provider, provider.get_playlists)
        if (p.get("Name") or "").strip().casefold() == PLAYLIST.casefold()
        and p.get("CanDelete", True) is not False  # someone else's
    )


def sync(provider, copy: Dict[str, Any]) -> Tuple[Dict[str, Any], List[list], bool]:
    """Bring ``copy["todo"]`` to the server and read the list from there.
    Returns the new copy (its ``todo``: what couldn't be done), the changes
    dealt with, and whether the server's playlist is another one now. Raises
    if the server can't be asked; nothing has been lost then."""
    lists = _playlists(provider)
    entries = {
        pid: list(enumerate(_ask(provider, provider.get_playlist_items, pid))) for pid in lists
    }
    songs = {s["Id"]: s for rows in entries.values() for _, s in rows if s.get("Id")}
    before = set(songs)

    done: List[list] = []
    left: List[list] = []
    for op in copy["todo"]:
        kind, item_id, on, name = op
        if kind == "track":
            found = [{"Id": item_id, "Name": name}]
        elif on:
            try:
                found = _ask(provider, provider.get_album_tracks, item_id)
            except Exception as e:
                # One album that can't be read doesn't hold up the others.
                logger.info("grey list: album not read (%s)", type(e).__name__)
                left.append(op)
                continue
            found = [{**s, "AlbumId": s.get("AlbumId") or item_id} for s in found]
        else:
            found = [s for s in songs.values() if s.get("AlbumId") == item_id]
        for song in found:
            if on:
                songs.setdefault(song["Id"], song)
            else:
                songs.pop(song["Id"], None)
        done.append(op)

    gone = before - set(songs)
    new = [sid for sid in songs if sid not in before]
    for pid, rows in entries.items():
        out = [(pos, s) for pos, s in rows if s.get("Id") in gone]
        if out:
            provider.remove_from_playlist(pid, out)
    if new and lists:
        provider.add_to_playlist(lists[0], new)
    elif new:
        provider.create_playlist(PLAYLIST, new, private=True)

    # A song put in by itself doesn't say which album it is from; what was
    # known, or the next look at the playlist, does.
    of = {sid: s.get("AlbumId") or copy["of"].get(sid, "") for sid, s in songs.items()}
    albums, totals = _whole_albums(provider, songs, of, copy)
    fresh = {
        "track": {sid: s.get("Name") or "" for sid, s in songs.items()},
        "album": albums,
        "of": {sid: album for sid, album in of.items() if album},
        "total": totals,
        "todo": left,
    }
    return fresh, done, bool(gone or new)


def _whole_albums(provider, songs, of, copy) -> Tuple[Dict[str, str], Dict[str, int]]:
    """The albums with all their songs on the list ``{id: name}``, and how
    many songs each album has: asked once per album, then remembered."""
    count: Dict[str, int] = {}
    names: Dict[str, str] = {}
    for sid, album in of.items():
        if album:
            count[album] = count.get(album, 0) + 1
            names[album] = names.get(album) or songs[sid].get("Album") or ""
    totals: Dict[str, int] = {}
    for album, n in count.items():
        total = copy["total"].get(album, 0)
        if n > total:
            try:
                total = len(_ask(provider, provider.get_album_tracks, album))
            except Exception:
                total = 0
        if total:
            totals[album] = total
    whole = {
        album: names[album] or copy["album"].get(album, "")
        for album, n in count.items()
        if n >= totals.get(album, n + 1)
    }
    return whole, totals


class GreyListSync(QObject):
    """Syncs at the start, after a change here, and whenever there is a reason
    to think another device changed something."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._running = self._again = self._telling = False
        self._looked = float("-inf")  # when the server last answered
        self._soon = QTimer(self, singleShot=True)
        self._soon.timeout.connect(self.run)
        if os.environ.get("JT_NO_PLAY_REPORTS") == "1":
            return  # a dev rig on someone's real account writes nothing there
        bus = PlayerBus.get()
        bus.grey_list_changed.connect(self._on_changed)
        bus.playlists_changed.connect(self._on_playlists)
        bus.session_changed.connect(self._on_session)
        bus.offline_mode_changed.connect(self._on_online_again)
        bus.connectivity_changed.connect(self._on_online_again)
        bus.queue_context_changed.connect(self._on_context)
        app = QGuiApplication.instance()
        if isinstance(app, QGuiApplication):
            app.applicationStateChanged.connect(self._on_app_state)
        self._soon.start(_START_MS)

    # ── when ──

    @Slot()
    def _on_changed(self) -> None:
        if greylist.waiting():
            self._soon.start(_SOON_MS)

    @Slot()
    def _on_playlists(self) -> None:
        if not self._telling:  # else it was us
            self._soon.start(_SOON_MS)

    @Slot()
    def _on_session(self) -> None:
        self._looked = float("-inf")
        self._soon.start(_SOON_MS)

    @Slot(bool)
    def _on_online_again(self, _on: bool) -> None:
        self._soon.start(_SOON_MS)

    @Slot(object)
    def _on_context(self, context) -> None:
        if getattr(context, "kind", None) == QueueKind.SHUFFLE:
            self._look_again()

    @Slot(Qt.ApplicationState)
    def _on_app_state(self, state) -> None:
        if state == Qt.ApplicationState.ApplicationActive:
            self._look_again()

    def _look_again(self) -> None:
        if time.monotonic() - self._looked > _FRESH_S and not self._soon.isActive():
            self._soon.start(_SOON_MS)

    # ── the sync ──

    @Slot()
    def run(self) -> None:
        from jellytoast import offline
        from jellytoast.providers import get_provider

        if self._running:
            self._again = True
            return
        provider = get_provider()
        if (
            not provider.is_authenticated
            or not provider.supports_playlist_editing
            or offline.is_offline_mode()
        ):
            return
        self._running = True
        account, copy = greylist.snapshot()
        run_async(
            sync,
            provider,
            copy,
            on_result=lambda result: self._landed(account, *result),
            on_error=self._failed,
        )

    def _landed(self, account: str, fresh: dict, done: list, wrote: bool) -> None:
        self._looked = time.monotonic()
        greylist.take_over(account, fresh, done)
        if wrote:
            self._tell()
        self._finish(retry=bool(fresh["todo"]))

    def _failed(self, error) -> None:
        # Only its kind: the text may quote an address with a token in it.
        logger.info("grey list not synced (%s)", type(error).__name__)
        self._finish(retry=greylist.waiting())

    def _finish(self, retry: bool) -> None:
        self._running = False
        if self._again:
            self._again = False
            self._soon.start(_SOON_MS)
        elif retry and not self._soon.isActive():
            self._soon.start(_RETRY_MS)

    def _tell(self) -> None:
        """The playlist is another one now: the pages that show it reload."""
        from jellytoast import playlist_actions

        playlist_actions.invalidate_cache()
        self._telling = True
        try:
            PlayerBus.get().playlists_changed.emit()
        finally:
            self._telling = False
