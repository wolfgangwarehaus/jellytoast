"""Disk image cache (jellytoast/image_cache.py) invariants.

Covers the two failure modes that motivated this cache: stable identity
across Subsonic-style auth-rotated URLs (cache_key, not URL, drives
identity) and bounded growth via mtime-LRU eviction. A regression in
either silently breaks the user-visible "albums load instantly on
relaunch" promise.
"""

import os
import time

import pytest
from PySide6.QtGui import QColor, QImage, QPixmap

from jellytoast import image_cache


@pytest.fixture
def isolated_cache(tmp_path, monkeypatch):
    """Redirect the cache dir to tmp_path so each test starts from a
    blank slate without touching the user's real cover cache."""
    target = tmp_path / "covers"
    target.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(image_cache, "_CACHE_DIR", target)
    monkeypatch.setattr(image_cache, "_puts_since_eviction", 0)
    yield target


def _make_pix(w: int = 16, h: int = 16, color: str = "#ff0000") -> QPixmap:
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor(color))
    return QPixmap.fromImage(img)


def _rounded_pix() -> QPixmap:
    img = QImage(16, 16, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor("#ff0000"))
    img.setPixelColor(0, 0, QColor(0, 0, 0, 0))  # a rounded corner
    return QPixmap.fromImage(img)


class TestRoundTrip:
    def test_miss_returns_none(self, qapp, isolated_cache):
        assert image_cache.get("nope") is None

    def test_put_then_get_round_trips(self, qapp, isolated_cache):
        pix = _make_pix()
        image_cache.put("album-1|360x360|r=8", pix)
        image_cache.flush_pending_writes()
        out = image_cache.get("album-1|360x360|r=8")
        assert out is not None
        assert not out.isNull()
        assert out.width() == 16 and out.height() == 16

    def test_put_skips_null_pixmap(self, qapp, isolated_cache):
        image_cache.put("empty", QPixmap())
        image_cache.flush_pending_writes()
        assert image_cache.get("empty") is None
        assert not any(isolated_cache.iterdir())

    def test_filename_is_hash_not_raw_key(self, qapp, isolated_cache):
        """Cache keys can contain slashes, pipes, and other filesystem-
        unsafe characters — they must be hashed, not used as filenames."""
        image_cache.put("a/b|c|x=1", _make_pix())
        image_cache.flush_pending_writes()
        files = list(isolated_cache.iterdir())
        assert len(files) == 1
        # An opaque copy (square corners) is a JPEG; a rounded one a PNG.
        assert files[0].suffix == ".jpg"
        # Filename is a 40-char SHA1 hex digest.
        assert len(files[0].stem) == 40


class TestMtimeTouch:
    def test_get_touches_mtime(self, qapp, isolated_cache):
        """LRU eviction sorts by mtime — a hit must mark the entry
        recently used so frequently-loaded covers aren't evicted in
        favor of one-time fetches."""
        image_cache.put("hot", _make_pix())
        image_cache.flush_pending_writes()
        path = isolated_cache / (os.listdir(isolated_cache)[0])
        old_mtime = path.stat().st_mtime
        # File systems quantize mtime; sleep past the boundary.
        time.sleep(0.05)
        os.utime(path, (old_mtime - 60, old_mtime - 60))
        prev = path.stat().st_mtime
        image_cache.get("hot")
        new_mtime = path.stat().st_mtime
        assert new_mtime > prev


class TestEviction:
    def test_evicts_oldest_when_over_cap(self, qapp, isolated_cache, monkeypatch):
        """Force the eviction path with a tiny cap so we can verify
        oldest-first eviction without filling 200MB."""
        # A cap of ~2.5 files: 5 entries are well over it.
        image_cache.put("probe", _make_pix())
        image_cache.flush_pending_writes()
        one = next(isolated_cache.iterdir()).stat().st_size
        next(isolated_cache.iterdir()).unlink()
        monkeypatch.setattr(image_cache, "_DISK_CACHE_MAX_BYTES", int(one * 2.5))
        for i in range(5):
            image_cache.put(f"k-{i}", _make_pix(color=f"#{i:02x}{i:02x}{i:02x}"))
            image_cache.flush_pending_writes()
            time.sleep(0.01)
        image_cache._evict_if_over_cap()
        # Oldest entries should be gone; newer ones remain.
        assert image_cache.get("k-0") is None
        assert image_cache.get("k-4") is not None

    def test_no_eviction_under_cap(self, qapp, isolated_cache, monkeypatch):
        monkeypatch.setattr(image_cache, "_DISK_CACHE_MAX_BYTES", 10 * 1024 * 1024)
        for i in range(3):
            image_cache.put(f"k-{i}", _make_pix())
            image_cache.flush_pending_writes()
        image_cache._evict_if_over_cap()
        for i in range(3):
            assert image_cache.get(f"k-{i}") is not None

    def test_schedule_coalesces_concurrent_sweeps(
        self, qapp, isolated_cache, monkeypatch
    ):
        """A second _schedule_eviction while a sweep is still running is a
        no-op — two concurrent disk walks double-count and can over-evict a
        cover a live read still needs."""
        calls = {"n": 0}
        held = []

        def _fake_run_async(fn, on_result=None, on_error=None):
            calls["n"] += 1
            held.append((fn, on_result))  # "in flight": don't call on_result yet

        monkeypatch.setattr(image_cache, "_eviction_in_flight", False)
        import jellytoast.async_io as aio

        monkeypatch.setattr(aio, "run_async", _fake_run_async)

        image_cache._schedule_eviction()
        image_cache._schedule_eviction()  # sweep still "running" → coalesced
        assert calls["n"] == 1
        # Completing the first sweep re-arms scheduling.
        fn, on_result = held[0]
        on_result(None)
        image_cache._schedule_eviction()
        assert calls["n"] == 2


class TestClear:
    def test_clear_wipes_directory(self, qapp, isolated_cache):
        image_cache.put("a", _make_pix())
        image_cache.flush_pending_writes()
        image_cache.put("b", _make_pix())
        image_cache.flush_pending_writes()
        assert len(list(isolated_cache.iterdir())) == 2
        image_cache.clear()
        assert list(isolated_cache.iterdir()) == []

    def test_clear_on_empty_dir_is_safe(self, qapp, isolated_cache):
        image_cache.clear()
        image_cache.clear()

    def test_clear_drains_inflight_write(self, qapp, isolated_cache, monkeypatch):
        """clear() must drain pooled writes BEFORE wiping — otherwise a
        write enqueued just before sign-out lands after the unlink sweep
        and resurrects a stale (possibly cross-user) cover. Regression
        for the async-write race: writes now rename onto disk from a
        worker thread, so clear() can't assume the dir stays empty."""
        import threading

        def slow_run_async(fn, on_error=None):
            # Keep the write pending past clear()'s unlink sweep so the
            # race is forced, not left to chance on a fast PNG encode.
            def runner():
                time.sleep(0.1)
                try:
                    fn()
                except Exception as exc:  # pragma: no cover - defensive
                    if on_error is not None:
                        on_error(exc)

            threading.Thread(target=runner, daemon=True).start()

        monkeypatch.setattr("jellytoast.async_io.run_async", slow_run_async)

        image_cache.put("about-to-sign-out", _make_pix())
        # No manual flush — clear() itself must drain the pending write.
        image_cache.clear()
        assert list(isolated_cache.iterdir()) == []
        # Give any un-drained late write the chance to resurrect a file.
        time.sleep(0.2)
        assert list(isolated_cache.iterdir()) == []


class TestSizedCopyFormats:
    def test_rounded_copy_stays_png_and_reads_back(self, qapp, isolated_cache):
        image_cache.put("album-2|r=8", _rounded_pix())
        image_cache.flush_pending_writes()
        assert [f.suffix for f in isolated_cache.iterdir()] == [".png"]
        assert image_cache.get("album-2|r=8") is not None

    def test_an_older_png_copy_still_reads(self, qapp, isolated_cache):
        _make_pix().toImage().save(str(image_cache._filename("old|r=0")), "PNG")
        assert image_cache.get("old|r=0") is not None
        assert image_cache.get_image("old|r=0") is not None


class TestRawFormatsAndWriter:
    """Raw sources are JPEG (fast to write, small), PNG only when they have
    transparency, older PNG caches still read; and writes run on ONE
    background thread so scrolling a grid can't take every core
    (2026-11-11: two cores in zlib on a OnePlus 6T)."""

    def _img(self, alpha=False):
        fmt = QImage.Format.Format_ARGB32 if alpha else QImage.Format.Format_RGB32
        img = QImage(64, 64, fmt)
        img.fill(0x80336699 if alpha else 0xFF336699)
        return img

    def test_raw_is_written_as_jpeg(self, qapp, isolated_cache):
        image_cache.put_raw("album:1", self._img())
        image_cache.flush_pending_writes()
        files = list(isolated_cache.iterdir())
        assert [f.suffix for f in files] == [".jpg"]
        got = image_cache.get_raw("album:1")
        assert got is not None and got.width() == 64

    def test_raw_with_transparency_stays_png(self, qapp, isolated_cache):
        image_cache.put_raw("album:2", self._img(alpha=True))
        image_cache.flush_pending_writes()
        assert [f.suffix for f in isolated_cache.iterdir()] == [".png"]
        assert image_cache.get_raw("album:2").hasAlphaChannel()

    def test_an_older_png_raw_still_reads(self, qapp, isolated_cache):
        legacy = image_cache._raw_filename("album:3").with_suffix(".png")
        self._img().save(str(legacy), "PNG")
        assert image_cache.get_raw("album:3") is not None

    def test_writes_use_one_thread(self, qapp, isolated_cache):
        assert image_cache._writer().maxThreadCount() == 1
        for i in range(10):
            image_cache.put_raw(f"album:w{i}", self._img())
        assert image_cache.flush_pending_writes()
        assert len(list(isolated_cache.iterdir())) == 10


class TestFilesForAnotherReader:
    """The browse interface hands other programs the path of a copy."""

    def test_no_copy_no_file(self, qapp, isolated_cache):
        assert image_cache.sized_file("a|320x320|r=0") is None
        assert image_cache.raw_file("a") is None

    def test_finds_what_the_app_wrote(self, qapp, isolated_cache):
        image_cache.put("square", _make_pix())
        image_cache.put("round", _rounded_pix())
        image_cache.put_raw("a", _make_pix().toImage())
        image_cache.flush_pending_writes()
        assert image_cache.sized_file("square").suffix == ".jpg"
        assert image_cache.sized_file("round").suffix == ".png"
        assert image_cache.raw_file("a").name.startswith("raw_")

    def test_a_file_handed_out_counts_as_used(self, qapp, isolated_cache):
        image_cache.put("a", _make_pix())
        image_cache.flush_pending_writes()
        path = image_cache.sized_file("a")
        os.utime(path, (1000, 1000))
        assert image_cache.sized_file("a").stat().st_mtime > 1000

    def test_save_now_is_there_when_it_returns(self, qapp, isolated_cache):
        path = image_cache.save_now("a", _make_pix(24, 24).toImage())
        assert path.is_file()
        assert path == image_cache.sized_file("a")
        assert image_cache.get("a").width() == 24
        assert [p.name for p in isolated_cache.iterdir()] == [path.name]  # no tmp left

    def test_save_now_keeps_a_copy_that_is_there(self, qapp, isolated_cache):
        first = image_cache.save_now("a", _make_pix(24, 24).toImage())
        assert image_cache.save_now("a", _make_pix(8, 8).toImage()) == first
        assert image_cache.get("a").width() == 24

    def test_save_now_without_a_picture_or_a_disk(self, qapp, isolated_cache, monkeypatch):
        assert image_cache.save_now("a", QImage()) is None
        monkeypatch.setattr(QImage, "save", lambda *_a, **_k: False)  # disk full
        assert image_cache.save_now("a", _make_pix().toImage()) is None
        assert not any(isolated_cache.iterdir())
        assert image_cache.flush_pending_writes(0.1)  # nothing left counted


class TestPngToJpegConversion:
    """Old caches (all PNG) are converted once in the background: opaque
    covers become JPEG, rounded ones stay PNG, a marker stops rescans,
    and sign-out's clear() stops a running conversion."""

    def _png(self, cache, name, rounded=False):
        img = QImage(32, 32, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor("#336699"))
        if rounded:
            img.setPixelColor(0, 0, QColor(0, 0, 0, 0))
        img.save(str(cache / name), "PNG")

    def test_converts_opaque_and_keeps_rounded(self, qapp, isolated_cache, monkeypatch):
        monkeypatch.setattr(image_cache, "_MIGRATE_BATCH", 3)  # several batches
        for i in range(7):
            self._png(isolated_cache, f"{'a' * 39}{i}.png")
        self._png(isolated_cache, "raw_" + "b" * 40 + ".png")
        self._png(isolated_cache, "c" * 40 + ".png", rounded=True)
        image_cache.convert_pngs_to_jpeg()
        assert image_cache.flush_pending_writes(timeout_s=10)
        names = sorted(p.name for p in isolated_cache.iterdir())
        assert sum(n.endswith(".jpg") for n in names) == 8  # 7 sized + the raw
        assert ("c" * 40 + ".png") in names  # rounded: still PNG
        assert ".jpeg-migrated" in names
        # The converted files are real JPEGs of the same picture.
        jpg = QImage(str(isolated_cache / ("a" * 39 + "0.jpg")))
        assert not jpg.isNull() and jpg.width() == 32
        assert abs(jpg.pixelColor(16, 16).blue() - 0x99) < 8

    def test_marker_stops_a_rescan(self, qapp, isolated_cache):
        (isolated_cache / ".jpeg-migrated").touch()
        self._png(isolated_cache, "d" * 40 + ".png")
        image_cache.convert_pngs_to_jpeg()
        assert image_cache.flush_pending_writes(timeout_s=5)
        assert (isolated_cache / ("d" * 40 + ".png")).exists()

    def test_clear_stops_a_running_conversion(self, qapp, isolated_cache, monkeypatch):
        monkeypatch.setattr(image_cache, "_MIGRATE_BATCH", 1)
        for i in range(30):
            self._png(isolated_cache, f"{'e' * 38}{i:02d}.png")
        image_cache.convert_pngs_to_jpeg()
        image_cache.clear()
        assert image_cache.flush_pending_writes(timeout_s=5)
        assert not any(p.suffix in (".png", ".jpg") for p in isolated_cache.iterdir())
