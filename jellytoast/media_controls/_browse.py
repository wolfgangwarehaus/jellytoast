"""The browse interface: jellytoast's library on someone else's screen.

MPRIS tells other programs what is playing and takes their keys, but it knows
nothing of the library. This sits next to it, on the same connection and bus
name, for a screen that wants one. A car's is what it was made for.

    io.github.wolfgangwarehaus.jellytoast.Browse1
    at /io/github/wolfgangwarehaus/jellytoast

    Browse(s id, u offset, u limit) -> (s title, aa{sv} items, b more)
    Play(s id, i index, b shuffle)
    PlayOn(s id, i index, b shuffle, s speaker) -> (s why not)
    Queue() -> (aa{sv} items, i current)
    JumpTo(u index)
    Cover(s key, u size) -> (s url)
    Rest()  (the screen is gone: an app started for it alone may quit)
    Favourite  (b, read and write: the current track)
    GreyListed  (b, read and write: the current track; see ``greylist``)
    LibraryShuffle  (b, read: the queue is a shuffle of the whole library)
    Speaker  (s, read: the cast device the music goes to, "" for this machine)
    QueueChanged()    LibraryChanged()    Failed(s words)

The pages and their ids are ``browse_tree``'s. An item has the fields in
``_FIELDS`` and no other, so an address with a token in it can't get out. For
the same reason no method raises: dbus-next would send the error's text and
its traceback along. It answers with nothing, and ``Failed`` says why, in
words for a screen.

Three threads. The methods run on the D-Bus loop (``BrowseInterface``); what
waits for the network or the disk runs on the pool; the queue, the hearts and
the cover loader belong to the GUI thread (``BrowseService``).
"""

import asyncio
import logging
import random
import sys
from collections import OrderedDict
from typing import Any, Callable, Dict, List, Optional

from dbus_next import PropertyAccess, Variant
from dbus_next.service import ServiceInterface, dbus_property, method, signal
from PySide6.QtCore import QCoreApplication, QObject, QTimer, Slot

from jellytoast import async_io, browse_tree, greylist
from jellytoast.browse_tree import MAX_SONGS, BrowseError, Kind, Page, Row
from jellytoast.player_state import PlayerBus, QueueContext, QueueKind, get_now_playing

logger = logging.getLogger(__name__)

INTERFACE = "io.github.wolfgangwarehaus.jellytoast.Browse1"
OBJECT_PATH = "/io/github/wolfgangwarehaus/jellytoast"

# What an item is on the bus. Nothing else ever goes out.
_FIELDS = {
    "id": "s",
    "title": "s",
    "subtitle": "s",
    "kind": "s",
    "playable": "b",
    "browsable": "b",
    "length": "d",
    "cover": "s",
}

_LIMIT = 50  # rows of a page for a limit of 0
_MAX_LIMIT = 200
_PAGES_KEPT = 8
_AHEAD = 101  # rows read at least: two pages of 50, and whether there is more
_AT_ONCE = 500  # rows read at most; Subsonic lists no more albums at a time
_ABOVE = 100  # of a long list: songs before the one picked, for "previous"
_DRAWN_FROM = 2000  # of a long list: rows a shuffle draws its songs from
_COVER_PX = 320  # a cover for a size of 0
_MAX_COVER_PX = 1280  # the largest source the cover cache keeps
_COVER_WAIT_S = 40.0  # the loader gives up by itself before that
_SPEAKER_WAIT_S = 45.0  # found (12 s) and connected (25 s), with the core's start before it


def _text(words: str) -> str:
    """A tag can hold a zero byte or half a surrogate pair. A D-Bus string
    can't, and the bus hangs up on whoever sends one: MPRIS would go too."""
    return words.replace("\0", " ").encode("utf-8", "replace").decode()


def _packed(rows: List[Row]) -> List[Dict[str, Variant]]:
    return [
        {
            field: Variant(kind, _text(row.item[field]) if kind == "s" else row.item[field])
            for field, kind in _FIELDS.items()
        }
        for row in rows
    ]


def _answer(loop, waiting: asyncio.Future, result: Any) -> None:
    """Give ``waiting`` its result, from whichever thread has it."""

    def give():
        if not waiting.done():
            waiting.set_result(result)

    try:
        loop.call_soon_threadsafe(give)
    except RuntimeError:
        pass  # quitting: the loop is closed


async def _in_pool(fn: Callable, *args) -> Any:
    """``fn(*args)`` on the app's thread pool; other calls go on meanwhile."""
    loop = asyncio.get_running_loop()
    waiting = loop.create_future()

    def job():
        # The error as a value: a future refuses some of them (StopIteration).
        try:
            outcome = fn(*args), None
        except Exception as e:
            outcome = None, e
        _answer(loop, waiting, outcome)

    async_io.run_async(job)
    result, error = await waiting
    if error is not None:
        raise error
    return result


class _Listing:
    """One page as far as it has been read. Its lock is what keeps two
    readers from fetching the same rows at the same time."""

    def __init__(self, page_id: str, title: str):
        self.title = title
        self.page: Optional[Page] = None
        self.rows: Dict[int, Row] = {}
        self._id = page_id
        self._end = sys.maxsize  # there is no row here, as far as is known
        self._lock = asyncio.Lock()

    @property
    def busy(self) -> bool:
        return self._lock.locked()

    def _missing(self, start: int, stop: int) -> Optional[int]:
        return next((n for n in range(start, min(stop, self._end)) if n not in self.rows), None)

    async def read(self, start: int, count: int) -> List[Row]:
        """The rows from ``start`` on, fewer than ``count`` at the end."""
        stop = start + count
        if self.page is None or self._missing(start, stop) is not None:
            async with self._lock:
                if self.page is None:
                    self.page = await _in_pool(browse_tree.open_page, self._id, self.title)
                    self.title = self.page.title
                while (first := self._missing(start, stop)) is not None:
                    await self._fetch(first, stop - first)
        return [self.rows[n] for n in range(start, min(stop, self._end))]

    async def _fetch(self, first: int, count: int) -> None:
        # Ever larger pieces, so a long list takes few requests.
        count = min(max(count, _AHEAD, len(self.rows)), _AT_ONCE)
        got = await _in_pool(self.page.fetch, first, count)
        self.rows.update(enumerate(got, first))
        if len(got) < count:
            self._end = min(self._end, first + len(got))


class BrowseInterface(ServiceInterface):
    """The D-Bus half. ``app`` is the GUI-thread half; it sets ``queue``,
    ``favourite``, ``grey_listed``, ``library_shuffle`` and ``speaker``,
    everything else here stays on the loop."""

    def __init__(self, app: "BrowseService"):
        super().__init__(INTERFACE)
        self.queue: tuple = ([], -1)  # items in play order, current index
        self.favourite = False
        self.grey_listed = False
        self.library_shuffle = False
        self.speaker = ""
        self._app = app
        self._listings: "OrderedDict[str, _Listing]" = OrderedDict()
        self._library = 0  # goes up with every LibraryChanged
        self._last_play = 0
        self._tasks: set = set()

    # ── pages ──

    @method()
    async def Browse(self, id: "s", offset: "u", limit: "u") -> "saa{sv}b":
        count = min(limit or _LIMIT, _MAX_LIMIT)

        async def page():
            # From the top means a new look; further on goes on with the same.
            listing = self._listing(id, fresh=offset == 0)
            rows = await listing.read(offset, count + 1)
            return [_text(listing.title), _packed(rows[:count]), len(rows) > count]

        try:
            return await self._settled(page)
        except Exception as error:
            self.fail(error)
            return [_text(self._title(id)), [], False]

    async def _settled(self, work: Callable) -> Any:
        """``await work()``, and once more if the library changed meanwhile:
        what came back may be the old one's."""
        while True:
            library = self._library
            result = error = None
            try:
                result = await work()
            except Exception as e:
                error = e
            if library == self._library:
                if error is not None:
                    raise error
                return result

    def _listing(self, page_id: str, fresh: bool = False) -> _Listing:
        listing = self._listings.pop(page_id, None)
        if listing is None or (fresh and not listing.busy):
            listing = _Listing(page_id, self._title(page_id))
        self._listings[page_id] = listing
        while len(self._listings) > _PAGES_KEPT:
            self._listings.popitem(last=False)
        return listing

    def _row(self, row_id: str) -> Optional[Row]:
        """The row with this id, if a page read lately had it."""
        for listing in reversed(self._listings.values()):
            for row in listing.rows.values():
                if row.item["id"] == row_id:
                    return row
        return None

    def _title(self, page_id: str) -> str:
        """What a page is called, as far as that is known without opening it."""
        row = self._row(page_id)
        return row.item["title"] if row else browse_tree.page_title(page_id)

    # ── playing ──

    @method()
    async def Play(self, id: "s", index: "i", shuffle: "b"):
        self._last_play += 1
        task = asyncio.ensure_future(self._play(id, index, shuffle, self._last_play))
        self._tasks.add(task)  # the loop itself holds it only weakly
        task.add_done_callback(self._tasks.discard)

    async def _play(self, page_id: str, index: int, shuffle: bool, number: int) -> None:
        try:
            play = await self._picked(page_id, index, shuffle)
        except Exception as error:
            if number == self._last_play:
                self.fail(error)
            return
        if number == self._last_play:  # else something else was picked while this was loading
            async_io.call_on_gui(play)

    async def _picked(self, page_id: str, index: int, shuffle: bool) -> Callable[[], None]:
        """What starts it, for the GUI thread. Raises if there is nothing to play."""
        songs, start, context = await self._settled(lambda: self._songs(page_id, index, shuffle))
        if not songs:
            raise browse_tree.nothing_to_play()
        if start is None:
            start = (
                random.choice(greylist.shuffle_starts(songs, context.source_id)) if shuffle else 0
            )
        return lambda: self._app.play(songs, start, context, shuffle)

    @method()
    async def PlayOn(self, id: "s", index: "i", shuffle: "b", speaker: "s") -> "s":
        """``Play`` on the cast device of this name, or with "" on this machine,
        in place of what plays. Answers once it starts there: "", or in words why
        it doesn't. Then it plays nowhere else either."""
        self._last_play += 1
        number = self._last_play
        try:
            play = await self._picked(id, index, shuffle)
        except Exception as error:
            logger.info("browse: %s", type(error).__name__)
            return browse_tree.words_for(error)
        loop = asyncio.get_running_loop()
        waiting: asyncio.Future = loop.create_future()

        def start() -> None:
            # Given up on, or something else was picked: music that starts late is worse than none.
            if number == self._last_play and not waiting.done():
                play()

        async_io.call_on_gui(
            lambda: self._app.play_on(speaker, start, lambda why: _answer(loop, waiting, why))
        )
        try:
            return await asyncio.wait_for(waiting, _SPEAKER_WAIT_S)
        except asyncio.TimeoutError:
            return QCoreApplication.translate("Browse", "{0} doesn't answer.").format(speaker)

    async def _songs(self, page_id: str, index: int, shuffle: bool) -> tuple:
        """What ``Play`` puts in the queue: the songs, which one starts (None:
        nobody said) and where they are from. Rows count as in the page read
        last, so the index means what the screen shows."""
        name, _, item_id = page_id.partition(":")
        if name == Kind.TRACK:
            row = self._row(page_id)
            song = row.song if row else await _in_pool(browse_tree.find_song, item_id)
            return [song], 0, QueueContext()

        # Other songs with every tap on "Shuffle all".
        listing = self._listing(page_id, fresh=page_id == browse_tree.SHUFFLE)
        picked = index >= 0
        start = index if picked else 0
        row = next(iter(await listing.read(start, 1)), None)
        page = listing.page
        if row is None:
            return [], None, None
        searched = page.plays is QueueKind.SEARCH
        if picked and row.song is None and (searched or page.plays is None):
            # One of many that have nothing to do with each other: just that.
            return await self._songs(row.item["id"], -1, shuffle)
        if page.plays is None:
            return [], None, None

        context = QueueContext(
            kind=page.plays, source_id="" if searched else item_id, source_label=listing.title
        )
        draw = shuffle and not picked  # any of them, not just the first
        if row.song is None and not searched:
            albums = await listing.read(start, page.plays_rows)
            if draw:
                random.shuffle(albums)
            return await self._album_songs(albums), 0 if picked else None, context
        first = 0 if start <= MAX_SONGS - _ABOVE else start - _ABOVE
        rows = await listing.read(first, _DRAWN_FROM if draw else page.plays_rows)
        songs = [r.song for r in rows if r.song]
        if not songs:  # found artists and albums, but no song: the best match
            return await self._songs(row.item["id"], -1, shuffle)
        if draw and len(songs) > MAX_SONGS:
            songs = random.sample(songs, MAX_SONGS)
        above = sum(1 for r in rows[: start - first] if r.song)
        return songs, above if picked else None, context

    async def _album_songs(self, albums: List[Row]) -> List[Dict]:
        """These albums' songs in order, as many as the queue gets."""
        songs: List[Dict] = []
        failed = None
        for n in range(0, len(albums), 4):  # four requests side by side
            if len(songs) >= MAX_SONGS:
                break
            jobs = [_in_pool(browse_tree.songs_of, a.item["id"]) for a in albums[n : n + 4]]
            for found in await asyncio.gather(*jobs, return_exceptions=True):
                if isinstance(found, BaseException):
                    failed = found  # the others play without it
                else:
                    songs += found
        if failed is not None and not songs:
            raise failed
        return songs[:MAX_SONGS]

    # ── the queue ──

    @method()
    async def Queue(self) -> "aa{sv}i":
        items, current = self.queue
        try:
            rows = await _in_pool(lambda: _packed([browse_tree.song_row(it) for it in items]))
            return [rows, current]
        except Exception as error:
            self.fail(error)
            return [[], -1]

    @method()
    async def JumpTo(self, index: "u"):
        if index < len(self.queue[0]):
            async_io.call_on_gui(lambda: self._app.jump(index))
        else:
            self.fail(
                BrowseError(
                    QCoreApplication.translate("Browse", "That song isn't in the queue any more.")
                )
            )

    # ── covers ──

    @method()
    async def Cover(self, key: "s", size: "u") -> "s":
        """No ``Failed`` here: a row without a picture is no news."""
        px = min(size or _COVER_PX, _MAX_COVER_PX)
        try:
            path = await self._settled(lambda: self._cover(key, px))
            return path.as_uri() if path else ""
        except Exception as error:
            logger.info("browse: no cover (%s)", type(error).__name__)
            return ""

    async def _cover(self, key: str, px: int):
        image_id, tag = browse_tree.split_cover_key(key)
        if not image_id:
            return None
        copy = await _in_pool(_CoverCopy, image_id, tag, px)
        if copy.path is not None:
            return copy.path
        loop = asyncio.get_running_loop()
        waiting = loop.create_future()
        async_io.call_on_gui(
            lambda: self._app.load_cover(
                copy.name, image_id, px, lambda image: _answer(loop, waiting, image)
            )
        )
        image = await asyncio.wait_for(waiting, _COVER_WAIT_S)
        return await _in_pool(copy.keep, image)

    # ── the end ──

    @method()
    def Rest(self):
        async_io.call_on_gui(self._app.rest)

    # ── the heart ──

    @dbus_property()
    def Favourite(self) -> "b":
        return self.favourite

    @Favourite.setter
    def Favourite(self, on: "b"):
        # PropertiesChanged is the answer, also when it stays as it was.
        async_io.call_on_gui(lambda: self._app.like(bool(on)))

    # ── the grey list ──

    @dbus_property()
    def GreyListed(self) -> "b":
        return self.grey_listed

    @GreyListed.setter
    def GreyListed(self, on: "b"):
        # Answered like the heart. The song plays on; a shuffle won't bring it again.
        async_io.call_on_gui(lambda: self._app.grey_list(bool(on)))

    # ── where the queue is from ──

    @dbus_property(access=PropertyAccess.READ)
    def LibraryShuffle(self) -> "b":
        return self.library_shuffle

    # ── where it plays ──

    @dbus_property(access=PropertyAccess.READ)
    def Speaker(self) -> "s":
        """The cast device the music goes to, "" for this machine."""
        return self.speaker

    def song_liked(self, song_id: str, on: bool) -> None:
        """Keep the songs read so far in step: played again from here they
        would bring the old heart along."""
        for listing in self._listings.values():
            for row in listing.rows.values():
                if row.song is not None and row.song.get("Id") == song_id:
                    row.song["UserData"] = {**(row.song.get("UserData") or {}), "IsFavorite": on}

    # ── signals ──

    @signal()
    def QueueChanged(self):
        pass

    @signal()
    def LibraryChanged(self):
        pass

    @signal()
    def Failed(self, words: str) -> "s":
        return words

    def library_changed(self) -> None:
        self._library += 1
        self._listings.clear()
        self.LibraryChanged()

    def fail(self, error: Exception) -> None:
        # Only its kind into the log: its text may quote an address.
        logger.info("browse: %s", type(error).__name__)
        self.Failed(browse_tree.words_for(error))


class _CoverCopy:
    """A cover's file in the app's cover cache, at the size asked for.
    Everything here reads or writes the disk, so it runs on the pool."""

    def __init__(self, image_id: str, tag: str, px: int):
        from jellytoast import image_cache, ui_helpers

        self._stem = ui_helpers.art_stem(image_id, tag)
        self.name = f"{self._stem}|browse"  # load_image_async's key
        self._slot = ui_helpers._image_cache_key(self.name, px, px, 0)
        self.path = image_cache.sized_file(self._slot)

    def keep(self, image):
        from jellytoast import image_cache

        path = image_cache.save_now(self._slot, image) if image is not None else None
        # Offline, or the server is gone: a smaller one is better than none.
        return path or image_cache.raw_file(self._stem)


class BrowseService(QObject):
    """The GUI-thread half: plays, jumps and likes for the interface, and
    tells it when the queue, the heart or the library is another one."""

    def __init__(self, queue=None):
        super().__init__()
        self._bus = PlayerBus.get()
        self._queue = queue  # the QueueManager
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._soon = QTimer(self, singleShot=True, interval=0)
        self._soon.timeout.connect(self._look)
        self.interface = BrowseInterface(self)

    def export(self, dbus) -> None:
        """On the D-Bus loop, before the bus name is asked for: whoever sees
        the name finds the interface there."""
        self._loop = asyncio.get_running_loop()
        dbus.export(OBJECT_PATH, self.interface)

    def connect_signals(self) -> None:
        bus = self._bus
        for moved in (
            bus.queue_changed,
            bus.playback_started,
            bus.playback_restored,
            bus.playback_stopped,
        ):
            moved.connect(self._moved)
        bus.favorite_toggled.connect(self._on_favorite)
        bus.grey_list_changed.connect(self._show_grey_listed)
        bus.cast_started.connect(self._show_speaker)
        bus.cast_stopped.connect(self._show_speaker)
        for other_library in (
            bus.session_changed,
            bus.offline_mode_changed,
            bus.libraries_changed,
        ):
            other_library.connect(self._on_library)
        self._look()  # a restored queue may be there already

    def _tell(self, fn: Callable[[], None]) -> None:
        if self._loop is not None:
            self._loop.call_soon_threadsafe(fn)

    # ── what changed in the app ──

    @Slot()  # without the signal's queue: Qt would copy every song for it
    def _moved(self) -> None:
        # One look for all that is said at once. A track change says it four
        # times over, and a Play may first bring the old queue out of shuffle.
        self._soon.start()

    @Slot()
    def _look(self) -> None:
        if self._queue is not None:
            queue = (self._queue.queue, self._queue.current_index)
            if queue != self.interface.queue:
                self.interface.queue = queue
                self._tell(self.interface.QueueChanged)
            self._show_library_shuffle()
        self._show_favourite(get_now_playing().is_favorite)
        self._show_grey_listed()

    @Slot(str, bool)
    def _on_favorite(self, item_id: str, on: bool) -> None:
        self._tell(lambda: self.interface.song_liked(item_id, on))
        if item_id == get_now_playing().item_id:
            self._show_favourite(on)

    def _show_favourite(self, on: bool, always: bool = False) -> None:
        if bool(on) != self.interface.favourite or always:
            self.interface.favourite = bool(on)
            self._tell(lambda: self.interface.emit_properties_changed({"Favourite": bool(on)}))

    @Slot()
    def _show_grey_listed(self, always: bool = False) -> None:
        on = greylist.contains("track", get_now_playing().item_id)
        if on != self.interface.grey_listed or always:
            self.interface.grey_listed = on
            self._tell(lambda: self.interface.emit_properties_changed({"GreyListed": on}))

    def _show_library_shuffle(self) -> None:
        # The queue's source, not the player's shuffle switch: an album can
        # play shuffled too.
        on = bool(self._queue.queue) and self._queue.context.kind is QueueKind.SHUFFLE
        if on != self.interface.library_shuffle:
            self.interface.library_shuffle = on
            self._tell(lambda: self.interface.emit_properties_changed({"LibraryShuffle": on}))

    @Slot()
    @Slot(str)
    def _show_speaker(self, name: str = "") -> None:
        if name != self.interface.speaker:
            self.interface.speaker = name = _text(name)
            self._tell(lambda: self.interface.emit_properties_changed({"Speaker": name}))

    @Slot()
    def _on_library(self) -> None:
        self._tell(self.interface.library_changed)

    # ── what the interface asks for ──

    def play(self, songs: List[Dict], start: int, context: QueueContext, shuffle: bool) -> None:
        from jellytoast.settings import get_settings

        if shuffle != get_settings().shuffle:  # else the old queue is shuffled again first
            self._bus.shuffle_changed.emit(shuffle)
        self._bus.queue_play_now.emit(songs, start, context)

    def play_on(self, speaker: str, start: Callable, done: Callable[[str], None]) -> None:
        """``start()`` once the music goes to that cast device ("": to this
        machine), then ``done("")``; or only ``done(why not)``."""
        from jellytoast import quick

        cast = quick.cast_of(QCoreApplication.instance())

        def go() -> None:
            start()
            done("")

        if speaker and cast is None:  # the classic window finds its speakers in a dialog
            done(
                QCoreApplication.translate(
                    "Browse", "Only the phone layout can pick a speaker from outside."
                )
            )
        elif speaker:
            cast.play_on(speaker, go, done)
        else:
            if cast is not None:
                cast.come_home()
            go()

    def rest(self) -> None:
        from jellytoast import quick

        quick.rest(QCoreApplication.instance())

    def jump(self, index: int) -> None:
        self._bus.track_jumped.emit(index)

    def _song_plays(self) -> bool:
        np = get_now_playing()
        return bool(np.item_id) and not np.raw.get("streamUrl")  # that is a radio station

    def grey_list(self, on: bool) -> None:
        """What "Add to grey list" in the now-playing page's menu does."""
        np = get_now_playing()
        if not self._song_plays():
            self._fail(QCoreApplication.translate("Browse", "No song is playing."))
        elif on != greylist.contains("track", np.item_id):
            greylist.put("track", np.item_id, on, np.title)  # its signal tells the screen
            return
        self._show_grey_listed(always=True)

    def like(self, on: bool) -> None:
        """What the now-playing page's heart does."""
        from jellytoast.ui_helpers import toggle_favorite_async

        np = get_now_playing()
        if not self._song_plays():
            self._fail(QCoreApplication.translate("Browse", "No song is playing."))
        elif on != np.is_favorite:
            np.is_favorite = on
            toggle_favorite_async(np.item_id, on, on_rollback=self._not_liked)
            self._bus.favorite_toggled.emit(np.item_id, on)
            return
        # Whoever asked may show it already: tell them how it really is.
        self._show_favourite(np.is_favorite, always=True)

    def _not_liked(self) -> None:
        # The heart goes back with the favorite_toggled that follows.
        self._fail(
            QCoreApplication.translate(
                "UiHelpers", "Couldn't update favorite — check your connection."
            )
        )

    def _fail(self, words: str) -> None:
        self._tell(lambda: self.interface.fail(BrowseError(words)))

    def load_cover(self, name: str, image_id: str, px: int, landed: Callable) -> None:
        """``landed(QImage)``, or ``landed(None)`` if there is none to get."""
        from jellytoast.providers import get_provider
        from jellytoast.ui_helpers import load_image_async

        try:
            load_image_async(
                name,
                get_provider().get_image_url(image_id, "Primary", px),
                px,
                px,
                lambda pixmap: landed(pixmap.toImage()),
                on_error=lambda: landed(None),
            )
        except Exception as e:
            logger.info("browse: cover load failed (%s)", type(e).__name__)
            landed(None)
