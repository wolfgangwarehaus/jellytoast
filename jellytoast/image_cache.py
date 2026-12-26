"""Disk cache for downloaded album / artist / playlist artwork.

Two-tier with the in-memory LRU in ``ui_helpers.py``: memory → disk →
network. The disk tier survives relaunches, so a returning user sees
the album grid paint instantly from disk on cold launch — only items
new to the library hit the network.

Cache identity is the caller-supplied ``cache_key`` string, decoupled
from the URL. That matters for Subsonic / Navidrome: every request
generates a fresh salt → fresh URL, but the same album resolves to
the same cache slot regardless.

Stored format is the *already-scaled, already-rounded* QPixmap as PNG
bytes. That trades disk space for CPU at retrieval time (no rescale,
no rounded-corner painting on read). Typical cover ~50-150KB at
360×360 with rounded corners.
"""

import hashlib
import itertools
import logging
import os
import threading
import time
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QStandardPaths, QThreadPool
from PySide6.QtGui import QImage, QPixmap

logger = logging.getLogger(__name__)

# Bound the disk cache. The old 200MB held only ~1500-4000 covers — fine
# for a small library, but a real one (a first external user reported
# ~5,200 albums / 580GB on Navidrome) stores a raw_ source PNG *plus* a
# rounded per-size PNG per album, ~1.2GB total. At 200MB the cache evicted
# faster than it filled and NEVER converged, so every relaunch re-hit the
# network and re-triggered the cold-load stall ("rebooted twice, still
# broken"). 2GB comfortably persists a multi-thousand-album browse across
# launches; on a truly enormous library it still bounds disk use and the
# in-memory tiers keep RAM flat.
_DISK_CACHE_MAX_BYTES = 2 * 1024 * 1024 * 1024

# Eviction is amortized: every Nth put runs a directory walk + LRU trim.
# A bare put is just a file write, so this keeps the steady-state cost low
# even on large libraries that exceed the cap once. Raised from 50 → 250
# because at the new cap a full cache holds far more files, so the
# whole-dir stat sweep is heavier; running it a fifth as often keeps the
# shared pool free for the cover disk-lookups that gate tile display.
_EVICTION_INTERVAL = 250

_CACHE_DIR: "Optional[Path]" = None
_puts_since_eviction = 0


def _cache_dir() -> Path:
    global _CACHE_DIR
    if _CACHE_DIR is None:
        base = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation))
        _CACHE_DIR = base / "covers"
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return _CACHE_DIR


def _filename(cache_key: str) -> Path:
    """Hash the cache key for filesystem safety. SHA1 is fine here —
    we need stable identity, not cryptographic strength."""
    h = hashlib.sha1(cache_key.encode("utf-8")).hexdigest()
    return _cache_dir() / f"{h}.png"


def _raw_filename(sem_key: str) -> Path:
    """Path for the raw-source variant of a semantic key. Stored
    separately from the per-consumer rounded pixmaps so any caller
    asking for any size of the same image can derive locally without
    a network round-trip. The `raw_` prefix on the hashed name makes
    the two namespaces visually distinguishable on disk and ensures
    they never collide at the SHA1 layer."""
    h = hashlib.sha1(("raw|" + sem_key).encode("utf-8")).hexdigest()
    return _cache_dir() / f"raw_{h}.jpg"


def _raw_filenames(sem_key: str) -> "tuple[Path, ...]":
    """Where a raw source may be: JPEG (written since 2026-11-11), a PNG
    when it has transparency, and a PNG from older caches."""
    jpg = _raw_filename(sem_key)
    return (jpg, jpg.with_suffix(".png"))


def _sized_paths(cache_key: str) -> "tuple[Path, ...]":
    """Where a sized copy may be: JPEG when it's opaque (square covers —
    the terminal look), PNG when its corners are see-through (rounded)."""
    png = _filename(cache_key)
    return (png.with_suffix(".jpg"), png)


def _first_existing(paths) -> Optional[Path]:
    return next((p for p in paths if p.exists()), None)


def get(cache_key: str) -> Optional[QPixmap]:
    """Return the cached pixmap for ``cache_key``, or None on miss.
    Touches the file's mtime on hit so LRU eviction sees recent
    reads as warm. Decode failures fall through as a miss; the
    network refetch will overwrite the corrupt entry."""
    path = _first_existing(_sized_paths(cache_key))
    if path is None:
        return None
    try:
        pix = QPixmap()
        if not pix.load(str(path)) or pix.isNull():
            return None
        try:
            os.utime(path, None)
        except OSError:
            pass
        return pix
    except Exception:
        return None


def get_image(cache_key: str) -> Optional[QImage]:
    """``get`` but returning a QImage — safe to call OFF the GUI thread
    (QPixmap is GUI-thread-only). The pooled disk lookup in
    ``ui_helpers.load_image_async`` reads through this; the caller
    converts to QPixmap back on the GUI thread."""
    path = _first_existing(_sized_paths(cache_key))
    if path is None:
        return None
    try:
        img = QImage()
        if not img.load(str(path)) or img.isNull():
            return None
        try:
            os.utime(path, None)
        except OSError:
            pass
        return img
    except Exception:
        return None


# Background-write bookkeeping: writes (PNG encode + file I/O + the AV
# scan each one triggers on Windows) run on the shared pool — done
# synchronously from cover-load callbacks they stalled the GUI thread
# ~8s during a Windows cold boot (2026-06-12 stall tracebacks).
_pending_writes = 0
_writes_lock = threading.Lock()


def flush_pending_writes(timeout_s: float = 5.0) -> bool:
    """Block until queued background writes finish (tests, shutdown,
    sign-out). Returns False on timeout."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        with _writes_lock:
            if _pending_writes == 0:
                return True
        time.sleep(0.01)
    return False


# Encoding settings. PNG's "quality" is Qt's compression knob: 50 writes in
# about two thirds of the default's time at the same size. Raw sources are
# JPEG (see put_raw).
_PNG_QUALITY = 50
_JPEG_QUALITY = 92

# Writes get ONE background thread of their own. On the shared pool (8
# threads) every new cover's two PNG encodes ran side by side: on a phone,
# scrolling the album grid spent ~75% of the app's CPU — two cores — in
# zlib (perf on a OnePlus 6T, 2026-11-11). One writer keeps a core for the
# UI and the decodes; the in-memory tiers serve the session meanwhile.
_write_pool: "Optional[QThreadPool]" = None
_write_seq = itertools.count(1)  # one per write, from whichever thread


def _writer() -> "QThreadPool":
    global _write_pool
    if _write_pool is None:
        _write_pool = QThreadPool()
        _write_pool.setMaxThreadCount(1)
    return _write_pool


def _nice_this_thread() -> None:
    """Background priority for the writer thread (Linux: per-thread nice;
    elsewhere a no-op). Cache writes and the PNG→JPEG conversion must
    never compete with the UI for a core."""
    try:
        os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), _WRITER_NICE)
    except (AttributeError, OSError):
        pass


_WRITER_NICE = 10


def _save(path: Path, img: QImage, fmt: str, quality: int) -> bool:
    """Encode and atomically write ``img``. Unique tmp name — two writes to
    the same slot must not clobber each other's tmp."""
    tmp = path.with_suffix(f".{os.getpid()}.{next(_write_seq)}.tmp")
    if fmt == "JPEG" and img.hasAlphaChannel():
        img = img.convertToFormat(QImage.Format.Format_RGB32)
    try:
        if img.save(str(tmp), fmt, quality):
            tmp.replace(path)
            return True
    except OSError:
        pass
    try:
        tmp.unlink(missing_ok=True)
    except OSError:
        pass
    return False


def _write_image_async(path: Path, img: QImage, fmt: str = "PNG", quality: int = _PNG_QUALITY) -> None:
    """``_save`` on the cache's writer thread. QImage is implicitly shared
    and nobody mutates after handing it over, so the cross-thread move is
    safe."""
    global _pending_writes

    def _write():
        global _pending_writes
        _nice_this_thread()
        try:
            _save(path, img, fmt, quality)
        finally:
            with _writes_lock:
                _pending_writes -= 1

    with _writes_lock:
        _pending_writes += 1
    try:
        _writer().start(_write)
    except Exception:
        _write()


def _opaque_corners(img: QImage) -> bool:
    """No rounded corners: all four corner pixels fully opaque (a cheap
    stand-in for "nothing see-through" — rounding is the only alpha a
    cover copy gets)."""
    if not img.hasAlphaChannel():
        return True
    w, h = img.width() - 1, img.height() - 1
    if w < 0 or h < 0:
        return False
    return all(img.pixelColor(x, y).alpha() == 255 for x, y in ((0, 0), (w, 0), (0, h), (w, h)))


def _sized_slot(cache_key: str, img: QImage) -> "tuple[Path, str, int]":
    """File, format and quality for a sized copy. Square covers (the terminal
    look) have nothing see-through, so JPEG — on a phone the sized copies were
    most of the cache's zlib time while scrolling (2026-11-11)."""
    if _opaque_corners(img):
        return _filename(cache_key).with_suffix(".jpg"), "JPEG", _JPEG_QUALITY
    return _filename(cache_key), "PNG", _PNG_QUALITY


def put(cache_key: str, pix: QPixmap) -> None:
    """Persist ``pix`` under ``cache_key``. Best-effort and
    ASYNCHRONOUS: the QPixmap→QImage copy happens here (GUI thread —
    QPixmap isn't thread-safe), the PNG encode + atomic write land on
    the cache's writer thread. A write failure is silent because the
    in-memory tier is still serving this session."""
    global _puts_since_eviction
    if pix.isNull():
        return
    img = pix.toImage()
    path, fmt, quality = _sized_slot(cache_key, img)
    _write_image_async(path, img, fmt, quality)
    _puts_since_eviction += 1
    if _puts_since_eviction >= _EVICTION_INTERVAL:
        _puts_since_eviction = 0
        _schedule_eviction()


# ── the files themselves, for a reader outside this process ─────────────────


def _handed_out(paths) -> Optional[Path]:
    """The first of ``paths`` there is, marked as just used so the trim
    leaves it alone while someone reads it."""
    path = _first_existing(paths)
    if path is not None:
        try:
            os.utime(path, None)
        except OSError:
            pass
    return path


def sized_file(cache_key: str) -> Optional[Path]:
    """The file with ``cache_key``'s copy, or None."""
    return _handed_out(_sized_paths(cache_key))


def raw_file(sem_key: str) -> Optional[Path]:
    """The file with ``sem_key``'s source image, or None."""
    return _handed_out(_raw_filenames(sem_key))


def save_now(cache_key: str, img: QImage) -> Optional[Path]:
    """``put`` for someone who is waiting for the file: written when this
    returns. Runs on the calling thread, so never call it on the GUI thread."""
    global _pending_writes
    ready = sized_file(cache_key)
    if ready is not None:  # the writer thread was faster
        return ready
    if img.isNull():
        return None
    path, fmt, quality = _sized_slot(cache_key, img)
    with _writes_lock:  # counted, so clear() waits for it like for any write
        _pending_writes += 1
    try:
        return path if _save(path, img, fmt, quality) else None
    finally:
        with _writes_lock:
            _pending_writes -= 1


# Guards against two eviction sweeps running at once: a large-library fill can
# cross the put threshold again before the previous (disk-walking) sweep
# finishes, and two concurrent sweeps double-count `total` and can over-evict
# covers a live read still needs. A plain bool flag is enough — puts (and thus
# scheduling) all originate on the GUI thread, so the check-and-set never races.
_eviction_in_flight = False


def _schedule_eviction() -> None:
    """Run the cap eviction off the GUI thread. ``put`` / ``put_raw``
    fire from cover-load callbacks on the GUI thread; the eviction
    walks ~2000 file stats on a full cache which can hit 50 ms on
    spinning disk. Hand it to async_io so a freshly-arrived cover
    never gates on a stat sweep. Coalesced: only one sweep at a time."""
    global _eviction_in_flight
    if _eviction_in_flight:
        return
    _eviction_in_flight = True

    def _done(_result=None) -> None:
        global _eviction_in_flight
        _eviction_in_flight = False

    try:
        from jellytoast.async_io import run_async

        run_async(_evict_if_over_cap, on_result=_done, on_error=_done)
    except Exception:
        # Fall back to synchronous eviction if async_io import fails
        # (mainly headless test environments).
        try:
            _evict_if_over_cap()
        finally:
            _eviction_in_flight = False


def _evict_if_over_cap() -> None:
    """Walk the cache dir, sum sizes, delete oldest by mtime until
    under cap. Cheap (a few hundred file stats on a typical cache)
    and amortized over many puts so it doesn't hit the hot path."""
    try:
        entries = []
        total = 0
        for entry in _cache_dir().iterdir():
            if not entry.is_file() or entry.suffix not in (".png", ".jpg"):
                continue
            try:
                st = entry.stat()
            except OSError:
                continue
            entries.append((st.st_mtime, st.st_size, entry))
            total += st.st_size
        if total <= _DISK_CACHE_MAX_BYTES:
            return
        entries.sort(key=lambda e: e[0])
        for _, size, path in entries:
            try:
                path.unlink()
                total -= size
            except OSError:
                continue
            if total <= _DISK_CACHE_MAX_BYTES:
                break
    except OSError:
        pass


def get_raw(sem_key: str) -> Optional[QImage]:
    """Return the cached raw-source QImage for ``sem_key``, or None on
    miss. Pairs with ``put_raw`` to feed the in-memory L2 raw-image
    cache: when the album-grid tile loaded an image last session, its
    raw source survives on disk under this key so the next session's
    bar / mini / np-page can derive locally instead of refetching."""
    path = next((p for p in _raw_filenames(sem_key) if p.exists()), None)
    if path is None:
        return None
    try:
        img = QImage()
        if not img.load(str(path)) or img.isNull():
            return None
        try:
            os.utime(path, None)
        except OSError:
            pass
        return img
    except Exception:
        return None


def put_raw(sem_key: str, img: QImage) -> None:
    """Persist the raw decoded source image under its semantic key.
    Best-effort and asynchronous — the same writer thread as ``put``."""
    global _puts_since_eviction
    if img.isNull():
        return
    jpg = _raw_filename(sem_key)
    if img.hasAlphaChannel():
        # Transparency doesn't survive JPEG: a fast PNG instead.
        _write_image_async(jpg.with_suffix(".png"), img, "PNG", _PNG_QUALITY)
    else:
        # Covers are photos: JPEG is ~4x faster to write than PNG and the
        # file ~5x smaller, at a quality that reads as lossless.
        _write_image_async(jpg, img, "JPEG", _JPEG_QUALITY)
    _puts_since_eviction += 1
    if _puts_since_eviction >= _EVICTION_INTERVAL:
        _puts_since_eviction = 0
        _schedule_eviction()


def clear() -> None:
    """Wipe the entire cover cache. Called on sign-out so a different
    user / server doesn't inherit the previous session's covers.

    Drain in-flight pooled writes FIRST: ``put`` / ``put_raw`` now
    rename onto disk from a worker thread, so a write enqueued just
    before sign-out could otherwise land *after* this unlink sweep and
    resurrect a stale cover under a colliding id — defeating the very
    isolation this wipe exists to enforce. The GUI thread runs ``clear``
    synchronously, so no fresh write can be enqueued mid-sweep once the
    drain returns."""
    global _conversion_stop
    _conversion_stop = True  # a PNG → JPEG conversion stops at the next file
    flush_pending_writes()
    try:
        for entry in _cache_dir().iterdir():
            try:
                entry.unlink()
            except OSError:
                continue
    except OSError:
        pass


# ── one-time PNG → JPEG conversion ──────────────────────────────────────────
# Caches written before 2026-11-11 hold every cover as PNG. Reading those
# back was the top cost of scrolling on a phone once writing was fixed
# (zlib inflate). Each opaque PNG is rewritten as a JPEG — on the writer
# thread, in batches (new cover writes slot in between), once: a marker
# file stops later launches from rescanning.

_MIGRATED_MARKER = ".jpeg-migrated"
_MIGRATE_BATCH = 10  # small: quitting waits for the batch in hand
_conversion_stop = False  # clear() sets it: stop at the next file


def convert_pngs_to_jpeg() -> None:
    """Start the background conversion if it hasn't run in this cache."""
    try:
        if (_cache_dir() / _MIGRATED_MARKER).exists():
            return
        pending = sorted(p for p in _cache_dir().iterdir() if p.suffix == ".png")
    except OSError:
        return
    if not pending:
        _mark_migrated()
        return
    global _conversion_stop
    _conversion_stop = False
    logger.info("cover cache: converting %d PNGs to JPEG in the background", len(pending))
    _queue_conversion_batch(pending)


def _queue_conversion_batch(pending: "list[Path]") -> None:
    global _pending_writes
    batch, rest = pending[:_MIGRATE_BATCH], pending[_MIGRATE_BATCH:]

    def _run():
        global _pending_writes
        _nice_this_thread()
        try:
            for png in batch:
                if _conversion_stop:
                    return
                _convert_one(png)
            if _conversion_stop:
                return
            if rest:
                _queue_conversion_batch(rest)  # behind any writes queued meanwhile
            else:
                _mark_migrated()
                logger.info("cover cache: PNG → JPEG conversion done")
        finally:
            with _writes_lock:
                _pending_writes -= 1

    # Counted like a write, so clear() (sign-out) waits for the batch in
    # hand instead of a conversion landing after the wipe.
    with _writes_lock:
        _pending_writes += 1
    try:
        _writer().start(_run)
    except Exception:
        with _writes_lock:
            _pending_writes -= 1
        logger.debug("cover cache conversion couldn't start", exc_info=True)


def _convert_one(png: Path) -> bool:
    """Rewrite one cached PNG as a JPEG next to it, then drop the PNG.
    Kept as PNG when it has see-through corners (a rounded copy). Errors
    leave the PNG in place — it still reads."""
    try:
        if not png.exists():
            return False
        img = QImage()
        if not img.load(str(png), "PNG") or img.isNull() or not _opaque_corners(img):
            return False
        jpg = png.with_suffix(".jpg")
        tmp = png.with_suffix(f".{os.getpid()}.conv.tmp")
        if not img.convertToFormat(QImage.Format.Format_RGB32).save(str(tmp), "JPEG", _JPEG_QUALITY):
            tmp.unlink(missing_ok=True)
            return False
        tmp.replace(jpg)
        png.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def _mark_migrated() -> None:
    try:
        (_cache_dir() / _MIGRATED_MARKER).touch()
    except OSError:
        pass
