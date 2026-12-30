"""Whole-item actions for the Qt Quick front end (long-press menus on
albums / playlists / artists): play, shuffle, play next, add to queue.

Fetches the item's tracks off the GUI thread, then hands them to the queue
through the same ``PlayerBus`` signals the Widgets UI uses."""

from __future__ import annotations

import logging
import random
from typing import Dict, List

from PySide6.QtCore import QObject, Signal, Slot

from jellytoast import async_io, greylist
from jellytoast.player_state import PlayerBus, QueueContext, QueueKind

logger = logging.getLogger(__name__)

_KIND = {"album": QueueKind.ALBUM, "playlist": QueueKind.PLAYLIST, "artist": QueueKind.ARTIST}


def _tracks_for(prov, kind: str, item_id: str) -> List[Dict]:
    if kind == "album":
        return list(prov.get_album_tracks(item_id) or [])
    if kind == "playlist":
        return list(prov.get_playlist_items(item_id) or [])
    if kind == "genre":
        # Every song in the genre (paged; capped so a huge genre can't stall),
        # so the shuffle draws from all of it — Indie alone is 566 songs.
        out = []
        while len(out) < 2000:
            resp = prov.get_items(
                "", "Audio", 500, len(out), "Random", "Ascending", True, genre_ids=item_id
            )
            page = list((resp or {}).get("Items") or [])
            out.extend(page)
            if len(page) < 500:
                break
        return out
    if kind == "artist":
        albums = list(prov.get_artist_albums(item_id) or [])
        albums.sort(key=lambda a: int(a.get("ProductionYear") or 0))
        out: List[Dict] = []
        for a in albums:
            out.extend(prov.get_album_tracks(a.get("Id", "")) or [])
        return out
    raise ValueError(f"no tracks for kind {kind!r}")


class Actions(QObject):
    toast = Signal(str)  # short confirmation for the UI ("Added to queue")
    openRequested = Signal(str, "QVariantMap")  # show this item: kind, its fields
    playerWanted = Signal()  # open the full player, once it has a track

    def open_link(self, kind: str, item_id: str) -> None:
        """Show what a ``jellytoast://`` link names (``jellytoast.links``):
        its name and cover first, the page needs them. Nothing plays."""
        from jellytoast import links

        if kind == links.PLAYER:
            self.playerWanted.emit()
            return
        from jellytoast.providers import get_provider
        from jellytoast.quick.covers import cover_source

        prov = get_provider()
        if not prov.is_authenticated:
            return

        def _fetch():
            it = prov.get_item(item_id) or {}
            if not it.get("Id"):
                return {}
            tags = it.get("ImageTags")
            pic = not isinstance(tags, dict) or tags.get("Primary")
            tag = tags.get("Primary", "") if isinstance(tags, dict) else ""
            return {
                "kind": kind,
                "id": it["Id"],
                "name": it.get("Name", ""),
                "artist": it.get("AlbumArtist", ""),
                "year": str(it.get("ProductionYear") or ""),
                "cover": cover_source(it["Id"], 256, tag) if pic else "",
            }

        async_io.run_async(
            _fetch,
            on_result=lambda item: item and self.openRequested.emit(kind, item),
            on_error=lambda e: logger.warning("link to %s %s failed: %s", kind, item_id, e),
        )

    @Slot(str, str, str, str)
    def run(self, kind: str, item_id: str, name: str, mode: str) -> None:
        """``mode``: ``play`` | ``shuffle`` | ``next`` | ``end``."""
        from jellytoast.providers import get_provider

        prov = get_provider()

        def _go(tracks: List[Dict]) -> None:
            if not tracks:
                self.toast.emit(self.tr("Nothing to play"))
                return
            bus = PlayerBus.get()
            if mode in ("play", "shuffle"):
                label = name or (tracks[0].get("Album", "") if kind == "album" else "")
                ctx = QueueContext(
                    kind=_KIND.get(kind, QueueKind.MANUAL), source_id=item_id, source_label=label
                )
                bus.shuffle_changed.emit(mode == "shuffle")
                start = 0
                if mode == "shuffle":
                    start = random.choice(greylist.shuffle_starts(tracks, item_id))
                bus.queue_play_now.emit(tracks, start, ctx)
            elif mode == "next":
                bus.queue_add_next.emit(tracks)
                self.toast.emit(self.tr("Playing next"))
            else:
                bus.queue_add_end.emit(tracks)
                self.toast.emit(self.tr("Added to queue"))

        async_io.run_async(
            _tracks_for,
            prov,
            kind,
            item_id,
            on_result=_go,
            on_error=lambda e: logger.warning("%s %s %s failed: %s", mode, kind, item_id, e),
        )

    @Slot(str, str)
    def download(self, item_id: str, name: str) -> None:
        """Keep an album / playlist / artist / track offline (the same
        planner + queue as the Widgets "Download")."""
        from jellytoast import offline
        from jellytoast.providers import get_provider

        prov = get_provider()

        def _go(item):
            if not item:
                return
            offline.download(item)
            self.toast.emit(self.tr("Downloading {0}").format(name or item.get("Name", "")))

        async_io.run_async(
            prov.get_item,
            item_id,
            on_result=_go,
            on_error=lambda e: logger.warning("download %s failed: %s", item_id, e),
        )

    @Slot()
    def shuffleLibrary(self) -> None:  # noqa: N802
        """Shuffle across the whole library (random songs, none grey-listed)."""
        from jellytoast.providers import get_provider

        prov = get_provider()

        def _go(tracks):
            if not tracks:
                self.toast.emit(self.tr("Nothing to play"))
                return
            ctx = QueueContext(kind=QueueKind.SHUFFLE, source_label=self.tr("Your library"))
            PlayerBus.get().queue_play_now.emit(list(tracks), 0, ctx)

        async_io.run_async(
            greylist.random_songs,
            lambda n: prov.get_random_audio_items("", n),
            200,
            on_result=_go,
            on_error=lambda e: logger.warning("shuffle library failed: %s", e),
        )

    @Slot(str, str, str)
    def startRadio(self, kind: str, item_id: str, name: str) -> None:  # noqa: N802
        """Endless radio seeded from an album / artist / genre (same as the
        Widgets "Start radio")."""
        from jellytoast.ui_helpers import start_seed_radio

        start_seed_radio(kind, item_id, name)
        self.toast.emit(self.tr("Starting radio…"))

    @Slot(str, str, result=bool)
    def greyListed(self, kind: str, item_id: str) -> bool:  # noqa: N802
        return greylist.contains(kind, item_id)

    @Slot(str, str, str, bool)
    def setGreyListed(self, kind: str, item_id: str, name: str, on: bool) -> None:  # noqa: N802
        """Keep a song / album out of shuffles, smart playlists and radio."""
        greylist.put(kind, item_id, on, name)
        self.toast.emit(
            self.tr("Grey-listed. It won't come up in shuffles.")
            if on
            else self.tr("Off the grey list")
        )

    @Slot(str, bool)
    def setFavorite(self, item_id: str, on: bool) -> None:  # noqa: N802
        from jellytoast.ui_helpers import toggle_favorite_async

        toggle_favorite_async(item_id, on)
        PlayerBus.get().favorite_toggled.emit(item_id, on)
        self.toast.emit(self.tr("Added to favorites") if on else self.tr("Removed from favorites"))
