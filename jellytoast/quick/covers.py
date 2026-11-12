"""Album / artist art for QML through the app's own image pipeline
(``ui_helpers.load_image_async``).

Why not plain URLs: Subsonic signs every request with a fresh salt, so a
cover's URL never repeats and an HTTP cache can't help — every launch
re-downloaded every cover, and nothing showed offline. The pipeline keys
its memory + disk cache by item, gates the network when offline, and
handles slow servers.

Why not an async image provider: those run Python on Qt's image-reader
thread, which needs the GIL — and the GUI thread holds the GIL whenever
Python makes QML create images (a model load landing), while QML in turn
waits on the reader. That deadlocks. So everything Python happens on the
GUI thread: a ``Cover`` asks ``covers.request(key)``, the pipeline loads
it, ``ready(key)`` fires, and the Cover then shows ``image://coverpx/<key>``
— a *synchronous* pixmap provider, which Qt calls on the GUI thread.

Keys are ``<itemId>/<px>[/<radius px>]``; models hand QML ``image://cover/<key>`` (see
``cover_source``) and the Cover component unwraps it."""

from __future__ import annotations

import logging
from collections import OrderedDict
from typing import Set

from PySide6.QtCore import Property, QObject, QSize, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtQuick import QQuickImageProvider

logger = logging.getLogger(__name__)

# Decoded covers kept for QML, bounded in BYTES: a grid tile is ~1 MB
# (512² ARGB), so the old cap of 400 entries could sit on 400 MB — on a
# phone that's the app getting killed in the background. 96 MB is ~16
# screens of grid: scrolling back over what you just browsed finds it
# (a tighter 48 MB re-decoded covers on the way back — a pulse of
# placeholders and the decode pool at full tilt). The pipeline's own
# cache shares the same QPixmap objects (ui_helpers, 128 MB).
_MAX_BYTES = 96 * 1024 * 1024
_MAX = 400  # and never more entries than this
# A cover that failed to load is retried after these delays (seconds), then
# left as a placeholder until the next app-wide retry (back online). Covers
# used to give up after ONE failure for the whole session — a cold server's
# slow first resize or a mid-scan hiccup left blank tiles until a restart.
_RETRY_DELAYS_S = (3, 10, 30)


def cover_source(item_id: str, px: int, tag: str = "") -> str:
    """The QML ``source`` for an item's art at ``px`` (device pixels).

    ``tag`` is the server's art VERSION (Navidrome ``coverArt`` /
    Jellyfin ``ImageTags.Primary``), folded into the identity as
    ``<id>@<tag>`` like the desktop's ``art_stem``. Covers were cached by
    id alone, so a picture replaced on the server kept showing the old one
    (Navidrome's white-star stand-in for artists, august 2026-10-27)."""
    if not item_id:
        return ""
    tag = (tag or "").strip()
    ident = f"{item_id}@{tag}" if tag and "/" not in tag else item_id
    return f"image://cover/{ident}/{int(px)}"


def _pix_bytes(pix: QPixmap) -> int:
    return pix.width() * pix.height() * 4


def _item_id(ident: str) -> str:
    """The server item id inside a cover identity (``<id>[@<tag>]``)."""
    return ident.split("@", 1)[0]


class Covers(QObject):
    ready = Signal(str)  # key — its pixmap is now in the cache
    # The same, gathered per frame for the QML tiles: every waiting tile
    # checks each announcement, so one list per frame instead of one call
    # per landed cover per tile (~10% of the phone's UI thread while
    # scrolling, 2026-11-11).
    readyMany = Signal("QVariantList")
    toneReady = Signal(str, str)  # cover source, its picked colour (#rrggbb)
    generationChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._tones: "OrderedDict[str, str]" = OrderedDict()
        self._tone_inflight: Set[str] = set()
        self._pix: "OrderedDict[str, QPixmap]" = OrderedDict()
        self._pix_bytes = 0
        self._inflight: Set[str] = set()
        self._missing: Set[str] = set()
        self._fails: dict = {}  # key → failed attempts so far
        self._ready_batch: list = []
        self._ready_flush = QTimer(self)
        self._ready_flush.setSingleShot(True)
        self._ready_flush.setInterval(16)  # about a frame
        self._ready_flush.timeout.connect(self._flush_ready)
        from jellytoast.player_state import PlayerBus

        # Back online: art that failed while offline may load now.
        PlayerBus.get().offline_mode_changed.connect(lambda on: on or self.forgetMissing())

    # Bumped by ``invalidate``; Cover.qml puts it in the image URL so every
    # tile re-requests its art (Settings → Album art flips the whole library).
    _generation = 0
    generation = Property(int, lambda self: self._generation, notify=generationChanged)

    @Slot()
    def invalidate(self) -> None:
        """Forget every pixmap and have the tiles ask again."""
        self._pix.clear()
        self._inflight.clear()
        self._generation += 1
        self.generationChanged.emit()

    def pixmap(self, key: str):
        pix = self._pix.get(key)
        if pix is not None:
            self._pix.move_to_end(key)
        return pix

    @Slot(str, result=bool)
    def cached(self, key: str) -> bool:
        """Whether ``key``'s art is ready (no loading started)."""
        return key in self._pix

    @Slot(str, result=bool)
    def request(self, key: str) -> bool:
        """True if ``key``'s art is ready now; otherwise start loading it
        and answer later through ``ready``."""
        if not key:
            return False
        if key in self._pix:
            self._pix.move_to_end(key)
            return True
        if key in self._inflight or key in self._missing:
            return False
        self._load(key)
        # A memory-cache hit answers synchronously, inside the load — report
        # that, or the caller would overwrite "ready" with False after
        # `ready` already fired.
        return key in self._pix

    def _load(self, key: str) -> None:
        # "<itemId>/<px>" or "<itemId>/<px>/<radius px>" (corners baked in,
        # so QML needs no per-tile shader layer to round them).
        try:
            item_id, size, radius = self._parse(key)
        except ValueError:
            return
        self._inflight.add(key)
        try:
            from jellytoast.providers import get_provider
            from jellytoast.ui_helpers import load_image_async

            # The URL is built only if the network is needed (memory and
            # disk hits never use it): a function, not a string.
            raw_id = _item_id(item_id)

            def url(_id=raw_id, _size=size):
                return get_provider().get_image_url(_id, "Primary", _size)

            # `<identity>|<consumer>` — the pipeline shares decoded art
            # across sizes by the part before the first "|". The identity
            # carries the art version, so new art gets a fresh cache slot.
            load_image_async(
                f"{item_id}|quick",
                url,
                size,
                size,
                lambda pix, k=key: self._landed(k, pix),
                rounded_radius=radius,
                on_error=lambda *_a, k=key: self._landed(k, None),
            )
        except Exception as e:
            logger.debug("cover %s failed: %s", key, e)
            self._landed(key, None)

    @staticmethod
    def _parse(key: str):
        parts = key.split("/")
        if len(parts) >= 3 and parts[-1].isdigit() and parts[-2].isdigit():
            return "/".join(parts[:-2]), int(parts[-2]), int(parts[-1])
        return "/".join(parts[:-1]), int(parts[-1]), 0

    @Slot(str, result=str)
    def tone(self, source: str) -> str:
        """The colour picked from a cover (``image://cover/...`` source), as
        ``#rrggbb`` — "" until known (then ``toneReady`` fires). A small
        copy is loaded through the shared cover cache."""
        if not source.startswith("image://cover/"):
            return ""
        if source in self._tones:
            return self._tones[source]
        if source in self._tone_inflight:
            return ""
        ident = source[len("image://cover/") :].rsplit("/", 1)[0]
        try:
            from jellytoast.providers import get_provider
            from jellytoast.ui_helpers import load_image_async

            url = get_provider().get_image_url(_item_id(ident), "Primary", 64)
        except Exception:
            return ""
        self._tone_inflight.add(source)

        def _landed(pix, src=source):
            self._tone_inflight.discard(src)
            if pix is None or pix.isNull():
                return
            name = pick_tone(pix.toImage()).name()
            self._tones[src] = name
            while len(self._tones) > 200:
                self._tones.popitem(last=False)
            self.toneReady.emit(src, name)

        load_image_async(
            f"{ident}|quick", url, 64, 64, _landed, on_error=lambda *_a, s=source: self._tone_inflight.discard(s)
        )
        return ""

    @Slot(str)
    def release(self, key: str) -> None:
        """A tile stopped wanting ``key`` (scrolled away / recycled): if its
        download is still queued behind others, withdraw it so the covers
        on screen go first."""
        if key not in self._inflight:
            return
        try:
            item_id, size, radius = self._parse(key)
        except ValueError:
            return
        from jellytoast.ui_helpers import cancel_deferred_image

        if cancel_deferred_image(f"{item_id}|quick", size, size, radius):
            self._inflight.discard(key)

    def _landed(self, key: str, pix) -> None:
        self._inflight.discard(key)
        if pix is None or pix.isNull():
            # The Cover keeps its placeholder meanwhile.
            self._missing.add(key)
            self._schedule_retry(key)
            return
        self._fails.pop(key, None)
        old = self._pix.pop(key, None)
        if old is not None:
            self._pix_bytes -= _pix_bytes(old)
        self._pix[key] = pix
        self._pix_bytes += _pix_bytes(pix)
        while self._pix and (len(self._pix) > _MAX or self._pix_bytes > _MAX_BYTES):
            _k, gone = self._pix.popitem(last=False)
            self._pix_bytes -= _pix_bytes(gone)
        self.ready.emit(key)
        self._ready_batch.append(key)
        if not self._ready_flush.isActive():
            self._ready_flush.start()

    def _flush_ready(self) -> None:
        keys, self._ready_batch = self._ready_batch, []
        if keys:
            self.readyMany.emit(keys)

    def _schedule_retry(self, key: str) -> None:
        """Try a failed cover again after a growing delay — unless retrying
        can't help: offline (the reconnect clears ``_missing``) or the server
        has no art for it (a 404)."""
        from jellytoast import offline
        from jellytoast.ui_helpers import image_known_missing

        if offline.is_offline_mode():
            return
        try:
            item_id, _size, _radius = self._parse(key)
        except ValueError:
            return
        if image_known_missing(f"{item_id}|quick"):
            return
        n = self._fails.get(key, 0)
        if n >= len(_RETRY_DELAYS_S):
            return  # placeholder until the next forgetMissing()
        self._fails[key] = n + 1
        from PySide6.QtCore import QTimer

        QTimer.singleShot(int(_RETRY_DELAYS_S[n] * 1000), self, lambda k=key: self._retry(k))

    def _retry(self, key: str) -> None:
        if key in self._pix or key in self._inflight or key not in self._missing:
            return
        self._missing.discard(key)
        # A tile still waiting on this key picks it up through `ready`.
        self._load(key)

    @Slot()
    def forgetMissing(self) -> None:  # noqa: N802
        """Retry art that failed (e.g. back online)."""
        self._missing.clear()
        self._fails.clear()


class CoverPixmapProvider(QQuickImageProvider):
    """``image://coverpx/<key>`` — serves what ``Covers`` has loaded.
    Pixmap-type providers run synchronously on the GUI thread."""

    def __init__(self, covers: Covers):
        super().__init__(QQuickImageProvider.ImageType.Pixmap)
        self._covers = covers

    def requestPixmap(self, id_: str, size: QSize, requested: QSize) -> QPixmap:  # noqa: N802
        pix = self._covers.pixmap(id_.split("?", 1)[0])  # "?g=N" is the generation
        if pix is None:
            pix = QPixmap(1, 1)
            pix.fill(0)
        if size is not None:
            size.setWidth(pix.width())
            size.setHeight(pix.height())
        return pix


def pick_tone(img) -> QColor:
    """The colour that best stands for an album cover: the most present
    vivid hue (weighted by saturation x brightness), averaged within that
    hue; a greyscale cover gives its average grey. A plain average turned
    navy-and-gold covers into mud."""
    small = img.scaled(24, 24)
    buckets: dict = {}
    total = [0.0, 0.0, 0.0, 0]
    for y in range(small.height()):
        for x in range(small.width()):
            c = small.pixelColor(x, y)
            total[0] += c.redF()
            total[1] += c.greenF()
            total[2] += c.blueF()
            total[3] += 1
            h, s, v = c.hsvHueF(), c.hsvSaturationF(), c.valueF()
            if h < 0 or s < 0.2 or v < 0.15:
                continue
            w = s * v
            b = buckets.setdefault(int(h * 12) % 12, [0.0, 0.0, 0.0, 0.0])
            b[0] += c.redF() * w
            b[1] += c.greenF() * w
            b[2] += c.blueF() * w
            b[3] += w
    if buckets:
        r, g, bl, w = max(buckets.values(), key=lambda b: b[3])
        if w > 15:  # ~5% of the cover, vividly (of 576 pixels)
            return QColor.fromRgbF(r / w, g / w, bl / w)
    n = max(1, total[3])
    return QColor.fromRgbF(total[0] / n, total[1] / n, total[2] / n)

