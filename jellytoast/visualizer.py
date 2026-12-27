"""Audio visualizer FFT backend — signal plumbing, math, no rendering.

This module ships the backend slice of the visualizer per
``docs/research/visualizers.md`` — FFT math, the audio-tap contract, a
worker ``QThread``, and a ``PlayerBus.visualizer_bands_changed`` emit
path. Rendering lives in ``jellytoast/visualizer_widget.py``.

Audio source: the engine takes a pluggable ``pcm_callback`` returning
mono float32 samples. The default owned source is ``QtDecodeTap`` — an
in-process QtMultimedia decode of the same stream mpv plays, paced
against the playback clock. One tap, every platform, every output mode
(shared, bit-perfect, ALSA-direct): identical visual character
everywhere, volume-independent, no audio-server coupling, and ZERO
external dependencies (Qt's bundled ffmpeg libs ship with PySide6).
Earlier taps are retired: ``ParallelDecodeTap`` (ffmpeg-binary
subprocess — same pacing, but an external-binary requirement) and
``MonitorAudioTap`` (PipeWire
sink-monitor capture, Linux-only) kept growing bug classes — default-
vs-pinned-sink mismatches, restart bounces on device moves, graph-rate
pinning under bit-perfect — see git history if a system-audio-reactive
mode is ever wanted again.

``numpy`` is required for FFT math (a bundled dependency). The soft-import
guard stays as defence: without numpy the engine logs a one-shot warning on
``start()`` and stays dormant; importing this module never touches numpy.

Threading: a dedicated ``QThread`` runs the ``_FFTWorker`` loop, which
pulls samples → FFT → mel-spaced bands and emits a ``bands_ready``
signal back to the engine on the GUI thread. Throttled to ~50 Hz
(20 ms minimum between emits) so the bus doesn't spam consumers.
"""

from __future__ import annotations

import functools
import logging
import os
import time
from typing import TYPE_CHECKING, Any, Callable, List, Optional

from PySide6.QtCore import QObject, QThread, Signal, Slot

from jellytoast.player_state import PlayerBus, get_now_playing

if TYPE_CHECKING:
    import numpy as np

    NDArray = np.ndarray
else:
    NDArray = Any

logger = logging.getLogger(__name__)

# Per-stage track-change timing, off unless JT_VIS_DEBUG=1. The visualizer's
# "behind on track change / sometimes won't spin up" reports are platform-
# timing sensitive (Windows: Defender net inspection, cold WinHTTP/Schannel,
# QAudioDecoder backend warmup), so this gates a few logger.info lines that
# print the elapsed time from set_source to first painted window — the only
# way to localise where a stall lands without a debugger. Zero cost when off.
_VIS_DEBUG = os.environ.get("JT_VIS_DEBUG") == "1"


# ── Tunables ────────────────────────────────────────────────────────────────

# Number of log-spaced mel bands. 32 is the spec'd default in
# ``docs/research/visualizers.md`` §4 and §8 (``visualizer/spectrum/bands``
# can later be 16/32/64/128 at runtime).
_BAND_COUNT = 32

# Spectrum coverage: 50 Hz–16 kHz. Below 50 Hz is sub-bass that drives a
# single band and tends to dominate; above 16 kHz is mostly inaudible
# air. Matches the typical visualizer's "useful" range.
_FREQ_LOW_HZ = 50.0
_FREQ_HIGH_HZ = 16000.0

# FFT window size. 2048 samples at 44.1 kHz = ~46 ms of audio, which
# gives ~21 Hz frequency resolution — enough to resolve the lowest band
# edges and still respond in time for a 50 Hz GUI repaint.
_FFT_WINDOW = 2048

# Emit throttle. 20 ms = 50 Hz: smoother, tighter motion than the old
# 30 Hz floor. The FFT is cheap (a 2048-pt rFFT) and paint is gated on
# isVisible(), so the higher cadence is affordable. NOTE: the widget's
# asymmetric smoothing runs one exponential step PER emit, so its alpha
# constants (_ATTACK_ALPHA / _RELEASE_ALPHA in visualizer_widget.py) are
# recomputed for this 20 ms step to keep the wall-clock attack/release
# time-constants identical to the old 33 ms feel — raising the rate
# WITHOUT lowering the alphas would strobe. Change them together.
_EMIT_INTERVAL_S = 0.020

# Decibel floor for normalisation. Anything quieter than -70 dB maps to
# 0.0 in the output bands; 0 dB maps to 1.0. -70 (vs -80) trims the
# low-level spectral carpet that the treble weighting otherwise reads as
# haze, so the wave sits on a cleaner baseline.
_DB_FLOOR = -70.0
_DB_CEIL = 0.0
# Gamma applied to the normalised [0,1] magnitude. <1 lifts mids toward
# the bright top of the gradient without moving the endpoints (0→0, 1→1),
# so the wave fills out and reads brighter with no peak clipping/strobe.
_MAGNITUDE_GAMMA = 0.7


# ── numpy availability check ────────────────────────────────────────────────


def _numpy_available() -> bool:
    """True iff numpy is importable. Logged once on first miss so the
    engine stays dormant cleanly instead of crashing on first sample."""
    try:
        import numpy  # noqa: F401
    except ImportError:
        if not getattr(_numpy_available, "_warned", False):
            logger.warning(
                "numpy not importable (it's a bundled dependency — a broken "
                "install?). The visualizer will stay dormant."
            )
            _numpy_available._warned = True  # type: ignore[attr-defined]
        return False
    return True


# ── FFT math (pure, dependency-free except numpy) ───────────────────────────


@functools.lru_cache(maxsize=4)
def _hann_window(n: int) -> NDArray:
    """Standard Hann window — reduces spectral leakage. No tuning."""
    import numpy as np

    w = np.hanning(n).astype(np.float32)
    w.flags.writeable = False
    return w


@functools.lru_cache(maxsize=8)
def _band_matrix(sample_rate: int, band_count: int) -> NDArray:
    """(band_count × FFT bins) averaging matrix for ``compute_bands``."""
    import numpy as np

    bin_freqs = np.fft.rfftfreq(_FFT_WINDOW, d=1.0 / sample_rate)
    edges = _band_edges(sample_rate, band_count)
    m = np.zeros((band_count, bin_freqs.size), dtype=np.float32)
    for i in range(band_count):
        lo, hi = edges[i], edges[i + 1]
        if i == band_count - 1:
            mask = (bin_freqs >= lo) & (bin_freqs <= hi)
        else:
            mask = (bin_freqs >= lo) & (bin_freqs < hi)
        n = int(mask.sum())
        if n:
            m[i, mask] = 1.0 / n
    m.flags.writeable = False
    return m


def _band_edges(sample_rate: int, band_count: int) -> NDArray:
    """Log-spaced band edges in Hz, inclusive of low and high.

    Returns an array of length ``band_count + 1`` so each band is the
    half-open interval ``[edges[i], edges[i+1])``.

    The high edge is clamped to the Nyquist frequency (``sample_rate /
    2``) so we never address FFT bins that don't exist for low sample
    rates (e.g. 22050 Hz → Nyquist 11025 Hz < 16 kHz default cap).
    """
    import numpy as np

    high = min(_FREQ_HIGH_HZ, sample_rate / 2.0)
    return np.geomspace(_FREQ_LOW_HZ, high, band_count + 1)


def compute_bands(
    pcm_samples: NDArray,
    sample_rate: int,
    band_count: int = _BAND_COUNT,
) -> List[float]:
    """Compute a log-spaced mel-style band spectrum from mono PCM.

    Input: ``pcm_samples`` — 1-D float32 array of length ``_FFT_WINDOW``
    (shorter arrays are zero-padded; longer arrays are truncated to the
    head). ``sample_rate`` is the source rate in Hz.

    Output: a list of ``band_count`` floats, each clipped to [0.0, 1.0].
    Magnitude is dB-scaled with a -70 dB floor mapped to 0 and 0 dB
    mapped to 1, then a mild gamma lift (``_MAGNITUDE_GAMMA``) raises the
    mids, so a saturated band reads ~1.0 and silence reads ~0.0.
    """
    np = _np()

    if band_count <= 0:
        return []
    if sample_rate <= 0:
        return [0.0] * band_count

    # Coerce input to fixed-length float32. Pad with zeros if short;
    # truncate if long. Either way the FFT runs on a known window so
    # bin centers are deterministic across calls.
    samples = np.asarray(pcm_samples, dtype=np.float32).ravel()
    if samples.size < _FFT_WINDOW:
        padded = np.zeros(_FFT_WINDOW, dtype=np.float32)
        padded[: samples.size] = samples
        samples = padded
    elif samples.size > _FFT_WINDOW:
        samples = samples[:_FFT_WINDOW]

    # Pure-silence fast path: skip the FFT entirely so we don't generate
    # log(0) warnings, and so the output is exactly zero (not
    # floating-point fuzz near zero).
    if not np.any(samples):
        return [0.0] * band_count

    # Hann window → rFFT → magnitude. rFFT only returns the positive
    # half of the spectrum (length N/2 + 1); each bin spans
    # sample_rate / N Hz.
    windowed = samples * _hann_window(_FFT_WINDOW)
    spectrum = np.abs(np.fft.rfft(windowed))

    # Mean magnitude per band: one product with a cached averaging matrix
    # (row i = 1/count over band i's bins, half-open [lo, hi), the last
    # band closed on top). Mean (not max, not sum) gives a stable read
    # regardless of how many bins fall in each band — log-spaced bands
    # have wildly different bin counts. An empty band (the lowest 1-2,
    # where bins are coarser than the band) stays 0.0. Cached because a
    # phone runs this ~50×/s next to the UI (2026-11-11).
    bands = _band_matrix(sample_rate, band_count) @ spectrum

    # Normalise by the FFT window so amplitude is independent of window
    # size, then convert to dB. Small epsilon avoids log10(0) — at the
    # dB floor it maps to 0.0 in the output anyway.
    normalised = bands / float(_FFT_WINDOW)
    db = 20.0 * np.log10(normalised + 1e-12)

    # Map [_DB_FLOOR, _DB_CEIL] → [0.0, 1.0], clip overflow.
    scaled = (db - _DB_FLOOR) / (_DB_CEIL - _DB_FLOOR)
    clipped = np.clip(scaled, 0.0, 1.0)
    # Gamma < 1 lifts mids toward the bright top of the gradient without
    # touching the endpoints (0→0, 1→1): no peak clipping, no strobe.
    clipped = np.power(clipped, _MAGNITUDE_GAMMA)
    return [float(v) for v in clipped]


# ── Audio-tap contract ──────────────────────────────────────────────────────

PcmCallback = Callable[[], Optional[NDArray]]


def _np():
    """numpy, imported once. (Per-call imports aren't free under PySide: it
    hooks every import statement — the 6T profile showed it, 2026-11-11.)"""
    global _NP
    if _NP is None:
        import numpy

        _NP = numpy
    return _NP


_NP = None
_PCM_FORMATS = None


def _pcm_formats() -> dict:
    """QAudioFormat sample format → (dtype, scale, bias), built once."""
    global _PCM_FORMATS
    if _PCM_FORMATS is None:
        np = _np()
        from PySide6.QtMultimedia import QAudioFormat

        sf = QAudioFormat.SampleFormat
        _PCM_FORMATS = {
            sf.Int16: ("<i2", 32768.0, 0.0),
            sf.Int32: ("<i4", 2147483648.0, 0.0),
            sf.UInt8: (np.uint8, 128.0, 128.0),
        }
    return _PCM_FORMATS


def _pcm_to_mono_float(raw: bytes, sample_format, channels: int) -> NDArray:
    """Decode a raw PCM byte buffer to a 1-D mono float32 array in [-1, 1].

    Reads the buffer's ACTUAL sample format rather than assuming the Float
    we requested: some Qt media backends (notably Windows WMF) silently
    re-negotiate to Int16/Int32/UInt8 and/or stereo, and reading those
    bytes as float32 yields garbage → a silent FFT → blank bars. Extra
    channels are downmixed to mono.

    Robust to a partial buffer. ``np.frombuffer`` raises ``ValueError`` when
    the byte count isn't a whole multiple of the dtype's itemsize — a 24-bit
    WMF re-negotiation, or a torn final buffer — which, uncaught in the
    ``bufferReady`` GUI slot, would crash the app. We trim the tail to a
    whole number of samples (via ``count``) and return an empty array on any
    residual mismatch, so a malformed buffer is skipped, not fatal.
    """
    np = _np()
    # dtype, and (scale, bias) for the integer→[-1,1] normalise. Float keeps
    # the zero-copy frombuffer view (None marks "no normalise needed").
    dtype, scale, bias = _pcm_formats().get(sample_format, (np.float32, None, None))
    itemsize = np.dtype(dtype).itemsize
    nbytes = raw.nbytes if isinstance(raw, memoryview) else len(raw)
    usable = nbytes - (nbytes % itemsize)  # drop any partial trailing sample
    if usable <= 0:
        return np.zeros(0, dtype=np.float32)
    try:
        arr = np.frombuffer(raw, dtype=dtype, count=usable // itemsize)
    except ValueError:
        return np.zeros(0, dtype=np.float32)
    if scale is not None:  # integer format → normalise to [-1, 1]
        arr = (arr.astype(np.float32) - bias) / scale
    ch = max(1, channels)
    if ch > 1 and arr.size >= ch:
        usable_s = (arr.size // ch) * ch
        arr = arr[:usable_s].reshape(-1, ch).mean(axis=1, dtype=np.float32)
    return arr


# NOTE — do not revive the retired ``MpvAudioTap`` plan (an ``af-add``
# filter shipping PCM out of libmpv): it's a dead end — libmpv has no
# audio-frame egress, and any inserted filter sits in the playback chain
# (format conversion → breaks the bit-perfect contract). See
# docs/research/visualizer_bit_perfect_2026-06-11.md §2. The portable
# path IS the parallel decode (``QtDecodeTap``, the sole tap); Windows
# shared-mode loopback (WASAPI loopback) remains the P4 option for a
# monitor-style backend.


_MM_WARM = False

# Largest compressed body fetched speculatively while the visualizer is
# hidden (typical FLAC ~25-40 MB). Bigger ones wait for the real start().
_PREFETCH_MAX_BYTES = 48 * 1024 * 1024
# The same cap when bodies are files (QtDecodeTap.SPOOL_DIR, the phone UI):
# disk, not RAM, so hi-res tracks (an 84 MB FLAC was seen) get fetched
# ahead too. Still bounded: a pathological stream mustn't fill the disk.
_PREFETCH_MAX_FILE_BYTES = 512 * 1024 * 1024


def prewarm_multimedia() -> None:
    """Load the QtMultimedia plugin + ffmpeg backend (and numpy) once.

    First QAudioDecoder construction costs ~1s on the GUI thread. The app
    calls this at idle after startup when the visualizer is the saved
    Now Playing pane, so opening Now Playing doesn't pay it; start() calls
    it too as the fallback. Idempotent.
    """
    global _MM_WARM
    if _MM_WARM:
        return
    _MM_WARM = True
    try:
        _numpy_available()
        from PySide6.QtMultimedia import QAudioDecoder

        QAudioDecoder().deleteLater()
    except ImportError:
        pass


class _FileBody:
    """A downloaded body held in a file (QtDecodeTap.SPOOL_DIR) instead of
    RAM. The file goes when the last reference does."""

    def __init__(self, path: str, size: int) -> None:
        self.path = path
        self._size = int(size)

    def size(self) -> int:
        return self._size

    def __del__(self):
        try:
            os.unlink(self.path)
        except OSError:
            pass


class _Spool:
    """Where a downloading body accumulates: a bytearray, or — with a spool
    directory (the phone UI) — a file, so neither the download nor the held
    body sits in RAM (two FLACs were ~54 MB on the 6T, 2026-11-11)."""

    _cleaned: set = set()

    def __init__(self, spool_dir: Optional[str]) -> None:
        self.n = 0
        self._buf: Optional[bytearray] = None
        self._f = None
        self.path: Optional[str] = None
        self._done = False
        if spool_dir:
            import tempfile

            os.makedirs(spool_dir, exist_ok=True)
            if spool_dir not in _Spool._cleaned:
                # Leftovers from a run that didn't get to delete its files.
                _Spool._cleaned.add(spool_dir)
                for name in os.listdir(spool_dir):
                    if name.startswith("vis-"):
                        try:
                            os.unlink(os.path.join(spool_dir, name))
                        except OSError:
                            pass
            fd, self.path = tempfile.mkstemp(dir=spool_dir, prefix="vis-", suffix=".audio")
            self._f = os.fdopen(fd, "wb")
        else:
            self._buf = bytearray()

    def extend(self, chunk) -> None:
        if self._f is not None:
            data = chunk.data() if hasattr(chunk, "data") else bytes(chunk)
            self._f.write(data)
            self.n += len(data)
        elif self._buf is not None:
            # extend() consumes a QByteArray via the buffer protocol — no
            # intermediate bytes() copy of each chunk.
            before = len(self._buf)
            self._buf.extend(chunk)
            self.n += len(self._buf) - before

    def __len__(self) -> int:
        return self.n

    def __bool__(self) -> bool:
        return self.n > 0

    def finish(self):
        """The body: a QByteArray (RAM) or a _FileBody."""
        self._done = True
        if self._f is not None:
            self._f.close()
            self._f = None
            return _FileBody(self.path, self.n)
        from PySide6.QtCore import QByteArray

        # QByteArray accepts the bytearray directly (one copy). The old
        # QByteArray(bytes(spool)) made the ~100 MB body THREE times on the
        # GUI thread (spool + bytes() + QByteArray).
        body = QByteArray(self._buf)
        self._buf.clear()
        return body

    def discard(self) -> None:
        self._done = True
        if self._f is not None:
            try:
                self._f.close()
            except OSError:
                pass
            self._f = None
        if self.path:
            try:
                os.unlink(self.path)
            except OSError:
                pass
            self.path = None
        if self._buf is not None:
            self._buf.clear()

    def __del__(self):
        if not self._done:
            self.discard()


class QtDecodeTap(QObject):
    """In-process visualizer audio source — QtMultimedia's
    ``QAudioDecoder`` decoding the SAME stream mpv plays.

    Pacing model: clock extrapolation between position ticks,
    hold-last-window when momentarily ahead, decay on pause. Zero
    external dependencies: Qt's bundled ffmpeg libraries do the decode
    inside the process — no ``ffmpeg`` binary, no subprocess, no pipe.

    Plumbing (all GUI-thread; verified by spike 2026-06-12):
    - http(s) sources stream through a ``QNetworkAccessManager`` reply
      handed to ``setSourceDevice`` (QAudioDecoder itself is not
      network-capable); ``file://`` blobs go straight to ``setSource``.
    - The decoder self-throttles: it stops decoding while its output
      buffer goes unread, so draining only below a small watermark
      bounds memory to ~2 s of mono PCM (~350 KB) — no flow-control
      device needed.
    - Decode runs O(1000)× realtime, so "seek" = restart the request
      and discard up to the target; cost is bounded by the network,
      not the CPU. Worker-thread seek requests cross to the GUI thread
      via a queued signal (Qt objects must not be touched off-thread).
    """

    _restart_requested = Signal()
    # Hold downloaded bodies in files here instead of RAM (the phone UI sets
    # it; None = RAM). See _Spool.
    SPOOL_DIR: Optional[str] = None
    # True while the player itself still needs the line (the phone UI sets
    # it): the same song again for the bars, and the next one, wait. Three
    # FLACs at once kept a phone on mobile data silent for a minute.
    HOLD: Optional[Callable[[], bool]] = None
    _HOLD_MS = 1000

    # |lead| beyond this many seconds means a real seek — restart the
    # decoder at the target (a RAM-only re-run; the body is held).
    _RESTART_THRESHOLD_S = 2.0
    # Alignment slop, in FFT windows (~93 ms at 44.1 kHz).
    _SLOP_WINDOWS = 2
    # Max backlog windows dropped per __call__ — bounds the worst-case
    # block; the remainder catches up across the next ticks.
    _MAX_DISCARD_PER_TICK = 16
    # Max seconds the target clock may extrapolate past the last
    # set_target_ms tick. Bounds drift when the position feed stalls
    # for reasons other than pause (buffering, track-end races).
    _EXTRAPOLATE_CAP_S = 2.0
    _WATERMARK_SAMPLES = 2 * 44100  # ~2 s of mono PCM buffered ahead
    _DRAIN_INTERVAL_MS = 150
    # Decode errors retry (corrupt data, transport blip) — the source
    # survives, so the tap self-heals at the live position.
    _RETRY_DELAY_MS = 1500
    _MAX_RETRIES = 3  # per source push; reset on every set_source

    def __init__(
        self,
        sample_rate: int = 44100,
        now_fn: Optional[Callable[[], float]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._sample_rate = int(sample_rate)
        self._now: Callable[[], float] = now_fn if now_fn is not None else time.monotonic
        self._started = False
        self._source = ""
        self._live = False
        # Pacing state — consumer-paced against mpv's clock.
        self._target_ms: int = -1
        self._target_set_s: float = 0.0
        self._paused = False
        self._anchor_samples: int = 0
        self._consumed: int = 0
        self._last_window: Optional[NDArray] = None
        # Decoded-PCM hand-off: GUI thread appends, worker pops.
        import threading

        self._lock = threading.Lock()
        self._chunks: list = []  # list[np.ndarray], FIFO
        self._buffered: int = 0  # total samples across _chunks
        self._pending: Optional[NDArray] = None  # partial window remainder
        self._tail: Optional[NDArray] = None  # sliding window up to the clock
        self._skip_remaining: int = 0  # decode-head discard for seeks
        # GUI-side decode objects (created lazily per source).
        self._dec = None  # QAudioDecoder
        self._reply = None  # QNetworkReply
        self._body = None  # the complete compressed body: QByteArray, or _FileBody
        # Fetch the next body while stopped (hidden) so show is instant.
        # Set by the engine; off for standalone taps.
        self.prefetch = False
        self._prefetch_gave_up = False
        # The NEXT track's body, fetched while this one plays (the queue
        # announces it for mpv's gapless handoff) so a track change decodes
        # from RAM at once instead of downloading the whole file first —
        # seconds on a phone's Wi-Fi (2026-11-11). One track ahead, capped
        # like the hidden prefetch.
        self._next_url = ""
        self._next_key = ""  # the track id it's for
        self._source_key = ""  # the playing track's (set_source's key)
        self._next_body = None  # once complete: QByteArray, or _FileBody
        self._next_reply = None
        self._srcbuf = None  # QBuffer wrapping _body for the decoder
        self._drain_timer = None  # QTimer, created on first decode
        self._hold_timer = None  # QTimer, created the first time HOLD says so
        # One restart in flight at a time — the worker keeps detecting
        # the gap until the restart lands, and a queued storm of
        # restarts would each abort the previous decode.
        self._restart_pending = False
        self._retry_count = 0
        # False until the current decode delivers its first window —
        # gates the seek-restart heuristic (see __call__).
        self._delivered_since_begin = False
        # Last time the tap made real progress (fresh window out, decode
        # (re)started, resumed). The engine's watchdog reads it to spot a
        # tap that's gone quiet while the track is audibly playing.
        self._last_progress_s = 0.0
        from PySide6.QtCore import Qt

        self._restart_requested.connect(
            self._do_restart, Qt.ConnectionType.QueuedConnection
        )

    # ── lifecycle (GUI thread) ───────────────────────────────────────

    def start(self) -> None:
        self._started = True
        # Pre-warm the QtMultimedia plugin + ffmpeg backend: first
        # construction costs ~1s once per process, which otherwise
        # lands on the first track's bars (scenario test 2026-06-12 —
        # 1.1s first track, 40ms every track after).
        prewarm_multimedia()
        if self._source and self._dec is None and self._reply is None:
            # (An in-flight prefetch decodes on completion now that we're
            # started — don't issue a second fetch.)
            self._begin_decode(max(0, self._target_ms))

    def stop(self, *, fast: bool = False) -> None:
        # Clear the started latch, not just the live decode: set_source() fires
        # on EVERY track change (the engine's bus handler stays connected across
        # engine stop/start), and it gates on `self._started` — leaving it True
        # meant a stopped tap still re-downloaded each new track's full
        # compressed body and ran a QAudioDecoder pass with the visualizer
        # hidden (audit 2026-07: the residue of the visibility-gating fix).
        # Engine.start() calls tap.start() + re-pushes the live source, so
        # re-showing the visualizer still snaps back.
        self._started = False
        # Keep the downloaded body (bounded to one track: a new source while
        # stopped drops it in set_source) so coming back to Now Playing
        # decodes straight from RAM instead of re-fetching the whole file
        # before the bars can move. The decoder and any in-flight fetch go.
        self._teardown_decoder()
        if not self.prefetch:
            self._abort_fetch()

    def clear(self) -> None:
        """Playback stopped — drop the source so the tap goes silent."""
        self._teardown_decode()
        self._drop_next()
        self._source = ""
        self._target_ms = -1
        self._target_set_s = 0.0
        self._last_window = None
        self._reset_buffers()

    # ── engine-facing state pushes (GUI thread; reads on worker) ────

    def set_source(
        self, source: str, *, start_ms: int = 0, live: bool = False, key: str = ""
    ) -> None:
        """``key``: the track's id — matches the body fetched ahead even
        though each built stream URL differs (a fresh Subsonic token)."""
        source = source or ""
        # Track-change fires playback_started TWICE (queue_manager emits it,
        # then player_backend re-emits the SAME np after mpv.play). Both reach
        # here with an identical URL. Without this guard the second fire would
        # teardown_decode() — abort()ing the first fire's in-flight body
        # download and refetching from byte 0 (doubled time-to-first-bars,
        # amplified on Windows by per-connection AV/TLS warmup). Collapse the
        # duplicate to a cheap target update and let the first decode finish.
        # The `live`-flag compare preserves the radio/live re-source path; the
        # `and source` keeps an empty URL on the teardown path (→ silence).
        if (
            source
            and source == self._source
            and bool(self._live) == bool(live)
            and (
                self._dec is not None
                or self._reply is not None
                or self._body is not None
            )
        ):
            self._live = bool(live)
            self.set_target_ms(int(start_ms))
            return
        self._teardown_decode()
        self._source = source
        self._live = bool(live)
        adopted = self._adopt_next(source, key)
        self._target_ms = int(start_ms)
        self._target_set_s = self._now()
        self._last_window = None
        self._retry_count = 0
        self._last_progress_s = self._now()
        self._reset_buffers()
        if _VIS_DEBUG:
            self._dbg_t0 = self._now()
            logger.info(
                "VIS: set_source src=%s start_ms=%d live=%s",
                source, start_ms, live,
            )
        if adopted == "pending":
            return  # the next-track fetch in flight finishes the job
        if self._started and self._source:
            self._begin_decode(max(0, int(start_ms)))
        elif (
            self.prefetch
            and self._body is None  # an adopted next body: nothing to fetch
            and self._source.startswith(("http://", "https://"))
        ):
            # Hidden: fetch the compressed body only (no decode, no CPU) so
            # showing the visualizer starts the decoder from RAM instead
            # of waiting on the download first. Capped — see _PREFETCH_MAX_BYTES.
            self._begin_decode(max(0, int(start_ms)))

    def set_target_ms(self, ms: int) -> None:
        self._target_ms = int(ms)
        self._target_set_s = self._now()

    def set_paused(self, paused: bool) -> None:
        paused = bool(paused)
        if paused == self._paused:
            return
        self._paused = paused
        if not paused:
            self._last_progress_s = self._now()
            if self._target_set_s > 0.0:
                self._target_set_s = self._now()

    # ── self-heal (GUI thread; driven by the engine's watchdog) ──────

    def is_stalled(self, grace_s: float) -> bool:
        """True when the tap should be producing bars but hasn't for
        ``grace_s`` — no fetch in flight (a slow download is progress of
        its own, and has its own timeout), not paused, a source to play."""
        if not (self._started and self._source) or self._paused:
            return False
        if self._reply is not None or self._restart_pending:
            return False
        return self._now() - self._last_progress_s > grace_s

    def heal(self) -> None:
        """Re-run the decode at the live position (from the held body when
        there is one). Fresh retry budget: this is a new attempt, not one
        more of the ones that gave up."""
        if not (self._started and self._source):
            return
        self._retry_count = 0
        self._restart_pending = False
        self._last_progress_s = self._now()
        self._teardown_decoder()
        self._begin_decode(max(0, self._target_ms))

    # ── decode plumbing (GUI thread) ─────────────────────────────────

    def _reset_buffers(self) -> None:
        with self._lock:
            self._chunks.clear()
            self._buffered = 0
            self._pending = None
        self._tail = None  # the sliding window (see __call__)

    def _begin_decode(self, start_ms: int) -> None:
        """Acquire the compressed body for the current source, then run
        the decoder over it.

        http(s) sources download ONCE and keep the bytes for the whole
        track: Qt's ffmpeg backend treats any short read from a live
        sequential device as EOF/corruption, so the decode dies whenever
        it catches up to the network head (probe-time = the dead-bars-
        on-skip bug; catch-up sprints after seeks — drip-server repro
        2026-06-12). A complete in-RAM body decodes start-to-end with no
        failure mode AND makes seek-restarts network-free."""
        if not _numpy_available():
            return
        src = self._source
        if not src.startswith(("http://", "https://")):
            self._start_decoder(start_ms)
            return
        if self._body is not None:
            self._start_decoder(start_ms)
            return
        if self._held():
            return
        from PySide6.QtCore import QUrl
        from PySide6.QtNetwork import QNetworkReply, QNetworkRequest

        from jellytoast.async_io import get_qnam

        req = QNetworkRequest(QUrl(src))
        # Without a transfer timeout a half-open / stalled body (flaky Wi-Fi,
        # a Jellyfin mid-transcode, Windows Defender network inspection) never
        # fires `finished`, so the retry below never runs and the tap stays
        # silent for the whole track — the reported "sometimes won't spin up".
        # A timeout aborts the stall as finished(error) → _complete's error
        # branch → _retry_begin self-heal. 15 s tolerates slow-but-live links.
        req.setTransferTimeout(15000)
        reply = get_qnam().get(req)
        self._reply = reply
        if _VIS_DEBUG:
            logger.info(
                "VIS: body get() issued (+%.3fs)",
                self._now() - getattr(self, "_dbg_t0", self._now()),
            )
        spool = _Spool(self.SPOOL_DIR)

        def _accumulate():
            spool.extend(reply.readAll())
            if not self._started and len(spool) > self._prefetch_cap():
                # Too big to hold speculatively; the real start() will
                # fetch it (abort() ends in finished(error) → ignored below).
                self._prefetch_gave_up = True
                reply.abort()

        def _complete():
            if self._reply is not reply:
                return  # superseded by a newer set_source
            self._reply = None
            reply.deleteLater()
            _accumulate()
            if getattr(self, "_prefetch_gave_up", False) and not self._started:
                self._prefetch_gave_up = False
                spool.discard()
                return
            self._prefetch_gave_up = False
            if (
                not self._started
                and reply.error() != QNetworkReply.NetworkError.NoError
            ):
                spool.discard()
                return  # speculative fetch failed; start() will try for real
            if reply.error() != QNetworkReply.NetworkError.NoError or not spool:
                spool.discard()
                # Cap the body-fetch retry the same way the decode-error path
                # is capped (_MAX_RETRIES) — otherwise a persistently down /
                # stalling server would re-fetch forever every ~16.5 s. The
                # cap is reset on real decoded progress (see _drain) and on a
                # genuine source change (set_source).
                self._retry_count += 1
                if self._retry_count > self._MAX_RETRIES:
                    logger.warning(
                        "QtDecodeTap: body fetch failed (%s) (giving up)",
                        reply.errorString(),
                    )
                    return
                logger.warning(
                    "QtDecodeTap: body fetch failed (%s) — will retry",
                    reply.errorString(),
                )
                from PySide6.QtCore import QTimer

                # Bind the source so a retry that lands after a track change
                # (a newer set_source) is dropped instead of decoding a stale
                # URL over the current track.
                _src = self._source
                QTimer.singleShot(
                    self._RETRY_DELAY_MS, lambda: self._retry_begin(_src)
                )
                return
            self._body = spool.finish()  # RAM, or a file (SPOOL_DIR)
            if _VIS_DEBUG:
                logger.info(
                    "VIS: body complete bytes=%d (+%.3fs)",
                    self._body.size(),
                    self._now() - getattr(self, "_dbg_t0", self._now()),
                )
            self._kick_next()  # the link is free now: fetch what's next
            if not self._started:
                return  # prefetch only — start() decodes from this body
            # Decode from the LIVE target — the download took real
            # time and the track kept playing meanwhile.
            self._start_decoder(max(0, self._target_ms))

        # Drain the reply as it arrives (keeps QNAM's buffer flat),
        # decode once the body is complete.
        reply.readyRead.connect(_accumulate)
        reply.finished.connect(_complete)

    def _held(self) -> bool:
        """The line is the player's for now; looked at again in a second."""
        hold = type(self).HOLD
        if hold is None or not hold():
            return False
        if self._hold_timer is None:
            from PySide6.QtCore import QTimer

            self._hold_timer = QTimer(self, singleShot=True, interval=self._HOLD_MS)
            self._hold_timer.timeout.connect(self._after_hold)
        if not self._hold_timer.isActive():
            self._hold_timer.start()
        return True

    def _after_hold(self) -> None:
        idle = self._dec is None and self._reply is None and self._body is None
        if self._source and idle and (self._started or self.prefetch):
            self._begin_decode(max(0, self._target_ms))
        self._kick_next()

    # ── next-track body ─────────────────────────────────────────────

    def _prefetch_cap(self) -> int:
        """How big a body may get when fetched ahead (not for the playing
        track): small in RAM, larger when bodies are files."""
        return _PREFETCH_MAX_FILE_BYTES if self.SPOOL_DIR else _PREFETCH_MAX_BYTES

    def prefetch_next(self, url: str, key: str = "") -> None:
        """The queue's next track (``""``: none), ``key`` its id. Fetched
        once the current body is in, so it never slows the current
        track's first bars."""
        url = url or ""
        key = key or url
        if not url.startswith(("http://", "https://")) or url == self._source:
            url, key = "", ""
        if key == self._next_key:
            return  # same track (its URL may differ: a fresh token)
        self._drop_next()
        self._next_url = url
        self._next_key = key
        self._kick_next()

    def _drop_next(self) -> None:
        reply, self._next_reply = self._next_reply, None
        if reply is not None:
            try:
                reply.abort()
            except Exception:
                pass
            reply.deleteLater()
        self._next_url = ""
        self._next_key = ""
        self._next_body = None

    def _kick_next(self) -> None:
        url = self._next_url
        if (
            not url
            or self._next_body is not None
            or self._next_reply is not None
            or self._reply is not None  # the current body still downloading
            or not (self._started or self.prefetch)
            or not _numpy_available()
            or self._held()
        ):
            return
        from PySide6.QtCore import QUrl
        from PySide6.QtNetwork import QNetworkReply, QNetworkRequest

        from jellytoast.async_io import get_qnam

        req = QNetworkRequest(QUrl(url))
        req.setTransferTimeout(15000)
        reply = get_qnam().get(req)
        self._next_reply = reply
        spool = _Spool(self.SPOOL_DIR)

        def _accumulate():
            spool.extend(reply.readAll())
            if len(spool) > self._prefetch_cap():
                reply.abort()  # too big to hold ahead; fetched when it plays

        def _complete():
            current = reply is self._reply  # promoted: the playing track's
            if not current and reply is not self._next_reply:
                return  # dropped or superseded
            if current:
                self._reply = None
            else:
                self._next_reply = None
            reply.deleteLater()
            _accumulate()
            ok = (
                reply.error() == QNetworkReply.NetworkError.NoError
                and spool
                and len(spool) <= self._prefetch_cap()
            )
            if not ok:
                spool.discard()
                if current:
                    # Fall back to the normal fetch (with its retries).
                    if self._started or self.prefetch:
                        self._begin_decode(max(0, self._target_ms))
                else:
                    self._next_url = ""
                    self._next_key = ""
                return
            body = spool.finish()  # RAM, or a file (SPOOL_DIR)
            if current:
                # The track changed to this one mid-fetch: it's this
                # track's body now — decode at the live spot.
                self._body = body
                if _VIS_DEBUG:
                    logger.info("VIS: next body adopted on completion bytes=%d", body.size())
                if self._started:
                    self._start_decoder(max(0, self._target_ms))
                self._kick_next()  # the link is free: fetch what's next
                return
            self._next_body = body
            if _VIS_DEBUG:
                logger.info("VIS: next body ready bytes=%d", body.size())

        reply.readyRead.connect(_accumulate)
        reply.finished.connect(_complete)

    def _adopt_next(self, source: str, key: str = "") -> str:
        """In set_source: the new track is the one fetched ahead? ``"ready"``
        (its body is now ours), ``"pending"`` (its fetch is in flight and
        will hand over), or ``""`` (not it; the ahead-fetch is dropped)."""
        self._source_key = key or source
        if not source or self._source_key != self._next_key:
            if self._next_key:
                self._drop_next()
            return ""
        if self._next_body is not None:
            self._body, self._next_body = self._next_body, None
            self._next_url = ""
            self._next_key = ""
            if _VIS_DEBUG:
                logger.info("VIS: next body adopted (ready)")
            return "ready"
        if self._next_reply is not None:
            # Promote the in-flight fetch to THIS track's download: the
            # queue announces the track after next right away, and that
            # must not cancel it (it did: no bars after a change made
            # while the fetch ahead was still running, 2026-11-11).
            self._reply, self._next_reply = self._next_reply, None
            self._next_url = ""
            self._next_key = ""
            return "pending"
        self._next_url = ""
        self._next_key = ""
        return ""

    def _start_decoder(self, skip_ms: int) -> None:
        """Run a fresh QAudioDecoder from the held body (http) or the
        local file, discarding up to ``skip_ms``. Network-free, so seek
        restarts in either direction are cheap re-runs of this."""
        try:
            from PySide6.QtCore import QBuffer, QTimer, QUrl
            from PySide6.QtMultimedia import QAudioDecoder, QAudioFormat
        except ImportError:
            if not getattr(QtDecodeTap, "_warned_missing", False):
                logger.warning(
                    "QtMultimedia unavailable — the visualizer audio "
                    "tap can't decode (broken Qt install?)."
                )
                QtDecodeTap._warned_missing = True  # type: ignore[attr-defined]
            return

        self._teardown_decoder()
        rate = self._sample_rate
        self._anchor_samples = int(skip_ms * rate / 1000)
        self._consumed = 0
        self._skip_remaining = self._anchor_samples
        self._delivered_since_begin = False
        self._last_progress_s = self._now()
        self._reset_buffers()
        if _VIS_DEBUG:
            self._dbg_first_drain = True
            logger.info(
                "VIS: _start_decoder skip_ms=%d (+%.3fs)",
                skip_ms,
                self._now() - getattr(self, "_dbg_t0", self._now()),
            )

        fmt = QAudioFormat()
        fmt.setSampleRate(rate)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Float)
        dec = QAudioDecoder(self)
        dec.setAudioFormat(fmt)
        dec.bufferReady.connect(self._drain)
        dec.error.connect(self._on_decode_error)
        self._dec = dec

        if self._drain_timer is None:
            t = QTimer(self)
            t.setInterval(self._DRAIN_INTERVAL_MS)
            t.timeout.connect(self._drain)
            self._drain_timer = t
        self._drain_timer.start()

        if isinstance(self._body, _FileBody):
            # Held in a file (SPOOL_DIR): the decoder reads it from disk.
            dec.setSource(QUrl.fromLocalFile(self._body.path))
        elif self._body is not None:
            # Wraps the held QByteArray by reference — no copy; the
            # array outlives the buffer because we hold it until the
            # next set_source/clear/stop.
            buf = QBuffer(self._body, dec)
            buf.open(QBuffer.OpenModeFlag.ReadOnly)
            self._srcbuf = buf
            dec.setSourceDevice(buf)
        else:
            src = self._source
            # file:// URLs parse correctly through QUrl on every OS
            # (including Windows drive letters); bare paths wrap.
            url = QUrl(src) if "://" in src else QUrl.fromLocalFile(src)
            dec.setSource(url)
        dec.start()
        # One-shot per process: log the media backend + the format the
        # decoder actually negotiated. _drain reads raw bytes as float32, so
        # if a non-ffmpeg backend (e.g. Windows WMF) silently re-negotiated a
        # different sample format the bars would be garbage with no error —
        # this surfaces that. Helps diagnose the Windows-only symptoms.
        if _VIS_DEBUG and not getattr(QtDecodeTap, "_logged_fmt", False):
            QtDecodeTap._logged_fmt = True  # type: ignore[attr-defined]
            try:
                got = dec.audioFormat()
                logger.info(
                    "VIS: media backend=%s negotiated rate=%d ch=%d fmt=%s "
                    "(requested Float/mono/%d)",
                    os.environ.get("QT_MEDIA_BACKEND", "<default>"),
                    got.sampleRate(), got.channelCount(),
                    got.sampleFormat(), rate,
                )
            except Exception:
                pass

    def _teardown_decoder(self) -> None:
        """Stop the decoder only — the downloaded body survives so a
        restart never re-downloads."""
        dec, self._dec = self._dec, None
        # Parented to the decoder — deleteLater below reaps it; drop
        # our reference so it frees with it.
        self._srcbuf = None
        if self._drain_timer is not None:
            self._drain_timer.stop()
        if dec is not None:
            try:
                dec.stop()
            except Exception:
                pass
            dec.deleteLater()

    def _teardown_decode(self) -> None:
        """Full teardown: decoder, in-flight download, AND the held
        body (source is changing or the tap is stopping)."""
        self._teardown_decoder()
        self._abort_fetch()
        self._body = None

    def _abort_fetch(self) -> None:
        reply, self._reply = self._reply, None
        if reply is not None:
            try:
                reply.abort()
            except Exception:
                pass
            reply.deleteLater()

    @Slot()
    def _drain(self) -> None:
        """Pull decoded buffers while under the watermark. The decoder
        self-throttles while we leave buffers unread, so this IS the
        backpressure mechanism."""
        dec = self._dec
        if dec is None:
            return

        while dec.bufferAvailable():
            with self._lock:
                if self._buffered >= self._WATERMARK_SAMPLES:
                    return
            buf = dec.read()
            if not buf.isValid():
                return
            # A restart decodes from the top and discards up to the play
            # position: drop whole buffers by their frame count BEFORE
            # touching the data. Converting minutes of discarded audio in
            # Python was a quarter of the 6T's UI thread, and made restarts
            # fall further behind (2026-11-11).
            frames = buf.frameCount()
            if 0 < frames <= self._skip_remaining:
                self._skip_remaining -= frames
                continue
            data = buf.data()
            if isinstance(data, memoryview):
                # PySide 6.12: a memoryview. One copy (the buffer goes away).
                raw = data.tobytes()
            else:
                try:
                    raw = bytes(data.asarray(buf.byteCount()))
                except AttributeError:
                    raw = bytes(data)
            # Decode from the buffer's ACTUAL format (some backends silently
            # re-negotiate ours), trimming a torn final buffer rather than
            # crashing the slot on a non-multiple length. Empty → skip.
            fmt = buf.format()
            arr = _pcm_to_mono_float(raw, fmt.sampleFormat(), fmt.channelCount())
            if arr.size == 0:
                continue
            if self._skip_remaining > 0:
                if arr.size <= self._skip_remaining:
                    self._skip_remaining -= arr.size
                    continue
                arr = arr[self._skip_remaining:]
                self._skip_remaining = 0
            with self._lock:
                self._chunks.append(arr)
                self._buffered += arr.size
            # Real decoded bytes arrived — clear the retry counter so a few
            # transient blips spread across one long track don't accumulate
            # toward _MAX_RETRIES and kill the tap mid-song. (Reset here, NOT
            # in _start_decoder, which re-runs on every retry and would defeat
            # the cap entirely.)
            self._retry_count = 0
            if _VIS_DEBUG and getattr(self, "_dbg_first_drain", False):
                self._dbg_first_drain = False
                logger.info(
                    "VIS: first _drain buffer (+%.3fs)",
                    self._now() - getattr(self, "_dbg_t0", self._now()),
                )

    @Slot()
    def _on_decode_error(self, *args) -> None:
        dec = self._dec
        msg = dec.errorString() if dec is not None else "unknown"
        self._teardown_decoder()
        # Self-heal: the source (and body) survive, so retry at the
        # live position instead of staying dead until the next track.
        # Capped — a persistently corrupt body would loop forever.
        self._retry_count += 1
        if self._retry_count > self._MAX_RETRIES:
            logger.warning("QtDecodeTap: decode error: %s (giving up)", msg)
            return
        logger.warning("QtDecodeTap: decode error: %s (will retry)", msg)
        from PySide6.QtCore import QTimer

        _src = self._source
        QTimer.singleShot(self._RETRY_DELAY_MS, lambda: self._retry_begin(_src))

    @Slot()
    def _retry_begin(self, src: str = "") -> None:
        # Drop a retry that a newer set_source has superseded (src captured at
        # schedule time differs from the live source). Default "" keeps any
        # zero-arg callers working.
        if src and self._source != src:
            return
        if self._started and self._source and self._dec is None and self._reply is None:
            self._begin_decode(max(0, self._target_ms))

    @Slot()
    def _do_restart(self) -> None:
        """Queued from the worker thread on a real seek — Qt decode
        objects must only be touched on the GUI thread. With the body
        held in RAM this is a decoder re-run, not a re-download; if the
        download is still in flight it arms at the live target on its
        own, so there's nothing to do here."""
        self._restart_pending = False
        if not (self._started and self._source):
            return
        if self._reply is None:
            self._begin_decode(max(0, self._target_ms))

    # ── sample hand-off (worker thread) ──────────────────────────────

    def _take_window(self) -> Optional[NDArray]:
        """Pop one _FFT_WINDOW of samples from the decoded queue, or
        None if not enough is buffered yet."""
        np = _np()

        win = _FFT_WINDOW
        with self._lock:
            have = self._buffered + (self._pending.size if self._pending is not None else 0)
            if have < win:
                return None
            parts = [] if self._pending is None else [self._pending]
            got = 0 if self._pending is None else self._pending.size
            self._pending = None
            while got < win:
                chunk = self._chunks.pop(0)
                self._buffered -= chunk.size
                parts.append(chunk)
                got += chunk.size
            joined = parts[0] if len(parts) == 1 else np.concatenate(parts)
            out, rest = joined[:win], joined[win:]
            if rest.size:
                self._pending = rest
        return out

    def _take(self, n: int) -> Optional[NDArray]:
        """Pop up to ``n`` samples from the decoded queue (fewer when that's
        all there is; None when empty)."""
        np = _np()

        with self._lock:
            parts = []
            got = 0
            if self._pending is not None:
                parts.append(self._pending)
                got = self._pending.size
                self._pending = None
            while got < n and self._chunks:
                chunk = self._chunks.pop(0)
                self._buffered -= chunk.size
                parts.append(chunk)
                got += chunk.size
            if not parts:
                return None
            joined = parts[0] if len(parts) == 1 else np.concatenate(parts)
            out, rest = joined[:n], joined[n:]
            if rest.size:
                self._pending = rest
        return out

    def _slide(self, new: NDArray) -> None:
        """Append to the sliding window, keeping the last _FFT_WINDOW."""
        np = _np()

        win = _FFT_WINDOW
        if self._tail is None:
            joined = new
        else:
            joined = np.concatenate((self._tail, new))
        self._tail = joined[-win:] if joined.size > win else joined

    def __call__(self) -> Optional[NDArray]:
        if not self._started or not self._source:
            return None
        rate = self._sample_rate
        win = _FFT_WINDOW
        target = None
        if self._target_ms >= 0 and not self._live:
            t_ms = float(self._target_ms)
            if not self._paused and self._target_set_s > 0.0:
                t_ms += (
                    min(
                        self._now() - self._target_set_s,
                        self._EXTRAPOLATE_CAP_S,
                    )
                    * 1000.0
                )
            target = int(t_ms * rate / 1000)
        if target is not None:
            have = self._anchor_samples + self._consumed
            lead = have - target
            slop = self._SLOP_WINDOWS * win
            seekish = abs(lead) > self._RESTART_THRESHOLD_S * rate
            # Gate on no body download in flight: during the per-track fetch
            # window the stale _anchor_samples/_consumed make `lead` huge and
            # positive, which would fire a restart every worker tick that
            # _do_restart only no-ops against the live reply — a pointless
            # queued-signal storm. A restart is only actionable once the
            # download has landed (reply is None).
            if (
                seekish
                and self._reply is None
                and (self._delivered_since_begin or lead > 0)
            ):
                # Real seek (either direction — checked BEFORE the hold
                # branch or a backward seek freezes the bars for the
                # length of the jump). Suppressed while a fresh decode
                # hasn't delivered yet AND the gap is behind-the-clock:
                # that's the download itself running long on a slow
                # link, and restarting would re-download from scratch
                # in a loop; once data lands, the discard path catches
                # up at ~22x realtime instead. A positive (ahead) gap
                # can only be a genuine backward seek, so it restarts
                # immediately.
                if not self._restart_pending:
                    self._restart_pending = True
                    self._restart_requested.emit()
                return self._last_window
            if self._paused:
                return None  # silence: the bars sink (the window would hold)
            if lead > slop:
                return self._last_window
            # Sliding window: advance to one window past the clock and
            # analyse [clock, clock + _FFT_WINDOW) — the audio at the play
            # position. Overlapping frames, one
            # per tick at ANY tick rate — the old one-new-window-per-tick
            # ran 1.4x realtime at 30 Hz (2.3x at 50), so it raced ahead
            # and froze on held frames in a stutter, and caught up in
            # whole-window jumps when behind (2026-11-11).
            need = min(win - lead, self._MAX_DISCARD_PER_TICK * win)
            if need > 0:
                got = self._take(int(need))
                if got is not None and got.size:
                    self._consumed += got.size
                    self._slide(got)
                    self._delivered_since_begin = True
                    self._last_progress_s = self._now()
            if self._tail is None or self._tail.size < win:
                return None
            if _VIS_DEBUG and getattr(self, "_dbg_first_window", True):
                self._dbg_first_window = False
                logger.info(
                    "VIS: first window delivered (+%.3fs)",
                    self._now() - getattr(self, "_dbg_t0", self._now()),
                )
            self._last_window = self._tail
            return self._tail
        out = self._take_window()
        if out is None:
            return None
        if _VIS_DEBUG and not self._delivered_since_begin:
            logger.info(
                "VIS: first window delivered (+%.3fs)",
                self._now() - getattr(self, "_dbg_t0", self._now()),
            )
        self._consumed += win
        self._last_window = out
        self._delivered_since_begin = True
        self._last_progress_s = self._now()
        return out


# ── FFT worker (runs on a dedicated QThread) ────────────────────────────────


class _FFTWorker(QObject):
    """Owns the FFT loop. Lives on a dedicated ``QThread``.

    Pulls samples from ``pcm_callback`` on each tick, runs ``compute_bands``,
    and emits ``bands_ready`` back to the engine. The engine handles the
    cross-thread relay onto ``PlayerBus.visualizer_bands_changed``.

    Throttling lives here (in the worker loop) rather than at the bus
    boundary so we don't waste CPU on FFTs we'd just discard.
    """

    bands_ready = Signal(list)

    def __init__(
        self,
        pcm_callback: PcmCallback,
        sample_rate: int = 44100,
        band_count: int = _BAND_COUNT,
        emit_interval_s: float = _EMIT_INTERVAL_S,
        now_fn: Optional[Callable[[], float]] = None,
    ) -> None:
        super().__init__()
        self._pcm_callback = pcm_callback
        self._sample_rate = int(sample_rate)
        self._band_count = int(band_count)
        self._emit_interval_s = float(emit_interval_s)
        self._running = False
        # Latch set by stop(). Distinct from _running because run() sets
        # _running True on entry: if stop() arrives BEFORE the worker
        # thread has begun executing run() (an immediate start()/stop()),
        # that early _running=False would be clobbered by run()'s own
        # _running=True and the loop would spin forever — leaking a live
        # QThread that aborts the process when a later event loop deletes
        # it. _stop_requested is write-once-True and never reset, so run()
        # can honour an early stop no matter the start/stop interleaving.
        self._stop_requested = False
        self._last_emit_s = 0.0
        # Clock the throttle gate reads. Injectable so a test can drive it
        # deterministically WITHOUT monkeypatching the global ``time``
        # module (which is shared process-wide — a concurrent thread's
        # ``time.monotonic()`` would then race the test's fake clock).
        self._now: Callable[[], float] = now_fn if now_fn is not None else time.monotonic

    @Slot()
    def run(self) -> None:
        """Main loop. Runs until ``stop()`` flips ``_running`` to False.

        Yields between ticks via ``QThread.msleep`` (called via the
        thread the worker was moved onto) so the loop doesn't pin a
        core. The yield interval is half the emit interval, which keeps
        latency low without busy-spinning.
        """
        self._running = True
        # Honour a stop() that landed before this thread started running.
        # _stop_requested is set True last by stop() and never reset, so
        # this check catches every start/stop interleaving (see __init__).
        if self._stop_requested:
            self._running = False
            return
        sleep_ms = max(1, int(self._emit_interval_s * 1000 / 2))
        zeros: List[float] = [0.0] * self._band_count

        while self._running:
            now = self._now()
            elapsed = now - self._last_emit_s
            if elapsed < self._emit_interval_s:
                QThread.msleep(sleep_ms)
                continue

            samples = None
            try:
                samples = self._pcm_callback()
            except Exception:  # noqa: BLE001
                # A misbehaving tap shouldn't bring down the worker —
                # just emit silence and try again next tick.
                samples = None

            if samples is None:
                bands = zeros
            else:
                bands = compute_bands(samples, self._sample_rate, self._band_count)

            self._last_emit_s = now
            self.bands_ready.emit(bands)

    @Slot()
    def stop(self) -> None:
        """Request the loop exit. Safe to call from any thread, and safe
        to call before ``run()`` has started (the ``_stop_requested``
        latch is checked on entry). Set ``_stop_requested`` first so a
        racing ``run()`` that observes ``_running=True`` still sees the
        latch on its post-assignment check."""
        self._stop_requested = True
        self._running = False


# ── Engine ──────────────────────────────────────────────────────────────────


class VisualizerEngine(QObject):
    """Owns the audio tap + FFT thread; re-emits to PlayerBus.

    Construction is cheap and side-effect-free; the engine is lazy-built
    the first time the user switches the now-playing pane to the visualizer
    mode (Settings → ``np_mode = "visualizer"``; see np_left_pane). It does
    no work until ``start()``, and ``start()`` / ``stop()`` are idempotent.

    Wire your audio source via the ``pcm_callback`` constructor arg —
    any zero-arg callable returning a float32 ndarray (or ``None``).
    Default (no callback): the engine owns a ``QtDecodeTap`` fed from
    the player bus — same tap on every platform and output mode.
    """

    def __init__(
        self,
        pcm_callback: Optional[PcmCallback] = None,
        sample_rate: int = 44100,
        band_count: int = _BAND_COUNT,
        parent: Optional[QObject] = None,
        emit_interval_s: float = _EMIT_INTERVAL_S,
    ) -> None:
        super().__init__(parent)
        # Frames per second = 1 / this. The phone UI runs slower (it eases
        # the bars per screen frame itself, and the FFT shares the GIL with
        # the UI thread); the desktop widget's smoothing is tuned to 50 Hz.
        self._emit_interval_s = float(emit_interval_s)
        self._tap: PcmCallback
        self._owned_tap: Optional[Any]
        self._parallel_tap: Optional[QtDecodeTap] = None
        self._last_np: Optional[Any] = None
        self._last_pos_ms: int = 0
        if pcm_callback is None:
            # The single owned tap, every platform: an in-process
            # QtMultimedia decode of mpv's own stream (zero external
            # deps — Qt's bundled ffmpeg libs ship with PySide6).
            self._parallel_tap = QtDecodeTap(sample_rate=sample_rate, parent=self)
            self._parallel_tap.prefetch = True
            self._owned_tap = self._parallel_tap
            self._tap = self._parallel_tap
        else:
            self._owned_tap = None
            self._tap = pcm_callback
        self._sample_rate = int(sample_rate)
        self._band_count = int(band_count)
        self._thread: Optional[QThread] = None
        self._worker: Optional[_FFTWorker] = None
        self._started = False
        self._watchdog = None  # QTimer, created on first start()
        self._last_heal_s = 0.0
        self._last_pos_tick_s = 0.0  # monotonic time of the last position tick
        self._bus = PlayerBus.get()
        # Casting plays on the receiver, not through local mpv — the
        # tap would otherwise keep decoding (and animating) a stream
        # nobody hears locally. Track the cast state so _on_bands_ready
        # can substitute a flat-zero vector while a cast is live; the
        # worker keeps running so playback-resume snaps back instantly.
        self._cast_active = bool(self._bus.cast_active)
        self._bus.cast_started.connect(self._on_cast_started)
        self._bus.cast_stopped.connect(self._on_cast_stopped)
        # Tap feed inputs (only meaningful when we own the tap).
        # position_updated is the tap's clock; playback_started carries
        # the source URL; pause state gates clock extrapolation.
        if self._parallel_tap is not None:
            self._bus.playback_started.connect(self._on_vis_playback_started)
            self._bus.position_updated.connect(self._on_vis_position)
            # Only a real stop clears the tap. NOT playback_ended: the queue
            # manager's ended slot (connected first, at startup) advances
            # synchronously and emits playback_started for the NEXT track
            # before our ended slot runs, so clearing there wiped the new
            # source — flat bars after every natural track change, until a
            # manual skip. At the end of the queue the tap simply runs dry
            # (no clock, no samples → silence), which is all clear() bought.
            self._bus.playback_stopped.connect(self._on_vis_playback_over)
            # The queue's next track (announced for mpv's gapless handoff):
            # the tap fetches its body ahead so the next change is instant.
            self._bus.queue_prefetch_request.connect(self.on_next_track)
            self._bus.playback_paused.connect(
                lambda: self._parallel_tap.set_paused(True)
            )
            self._bus.playback_resumed.connect(
                lambda: self._parallel_tap.set_paused(False)
            )
            # The engine is lazy-built the first time the visualizer
            # opens — usually mid-track, AFTER playback_started fired —
            # so seed the source state from the live session. Without
            # this the tap sits sourceless (flat bars) until the next
            # track change.
            np_now = get_now_playing()
            if np_now is not None and getattr(np_now, "stream_url", ""):
                self._last_np = np_now
                self._last_pos_ms = int(getattr(np_now, "position", 0) or 0)
                self._parallel_tap.set_paused(
                    bool(getattr(np_now, "is_paused", False))
                )

    # ── Tap feed ──────────────────────────────────────────────────────

    def _on_vis_playback_started(self, np_obj) -> None:
        self._last_np = np_obj
        self._last_pos_ms = int(getattr(np_obj, "position", 0) or 0)
        if self._parallel_tap is not None:
            self._parallel_tap.set_paused(False)
            # While casting nobody hears the local stream and _on_bands_ready
            # zeroes the output anyway — skip the full body download + decode
            # (it also competes with the cast proxy for QNAM connections).
            # _on_cast_stopped re-pushes the held track on uncast.
            if self._cast_active:
                return
            self._push_source(self._parallel_tap, np_obj, self._last_pos_ms)

    def on_next_track(self, np_obj) -> None:
        tap = self._parallel_tap
        if tap is None:
            return
        url = (getattr(np_obj, "stream_url", "") or "") if np_obj is not None else ""
        live = np_obj is not None and int(getattr(np_obj, "duration", 0) or 0) <= 0
        if self._cast_active or live:
            url = ""
        tap.prefetch_next(url, str(getattr(np_obj, "item_id", "") or "") if url else "")

    def _on_vis_position(self, ms: int) -> None:
        self._last_pos_ms = int(ms)
        self._last_pos_tick_s = time.monotonic()
        if self._parallel_tap is not None:
            self._parallel_tap.set_target_ms(ms)

    def _on_vis_playback_over(self) -> None:
        self._last_np = None
        if self._parallel_tap is not None:
            self._parallel_tap.clear()

    @staticmethod
    def _push_source(tap: "QtDecodeTap", np_obj, pos_ms: int) -> None:
        url = getattr(np_obj, "stream_url", "") or ""
        if not url:
            tap.clear()
            return
        # No usable timeline (internet radio) → live mode: decode
        # unsynced; bars run near-real-time off the stream buffer.
        live = int(getattr(np_obj, "duration", 0) or 0) <= 0
        tap.set_source(
            url, start_ms=pos_ms, live=live, key=str(getattr(np_obj, "item_id", "") or "")
        )

    # Watchdog: once a second, while the track is audibly moving (position
    # ticks arriving), make sure the tap is following it — the backstop for
    # every "bars went flat / froze and stayed that way" path, known or not.
    _WATCHDOG_MS = 1000
    _STALL_GRACE_S = 4.0  # no fresh window this long while playing → heal
    _HEAL_COOLDOWN_S = 8.0  # don't hammer a server that's really down

    def _on_watchdog(self) -> None:
        tap = self._parallel_tap
        if tap is None or not self._started or self._cast_active:
            return
        now = time.monotonic()
        if now - self._last_pos_tick_s > 1.5:
            return  # paused, stopped, end of queue, buffering: nothing to show
        np_now = get_now_playing()
        if np_now is not None and getattr(np_now, "is_paused", False):
            # The last position tick lands just AFTER a pause, so "ticks
            # within 1.5 s" alone read a fresh pause as a missed resume and
            # un-paused the tap — bars held up while paused (2026-11-11).
            return
        url = (getattr(np_now, "stream_url", "") or "") if np_now is not None else ""
        if url and url != tap._source:
            # Playing something the tap never heard about (a missed or
            # out-of-order track-change signal) — follow it.
            logger.info("visualizer: re-syncing to the playing track")
            self._last_np = np_now
            tap.set_paused(False)
            self._push_source(tap, np_now, self._last_pos_ms)
            return
        if tap._paused:
            tap.set_paused(False)  # ticks prove it's playing; a resume was missed
        if tap.is_stalled(self._STALL_GRACE_S) and now - self._last_heal_s > self._HEAL_COOLDOWN_S:
            self._last_heal_s = now
            logger.info("visualizer: no audio for %.0fs while playing — restarting the decode", self._STALL_GRACE_S)
            tap.heal()

    @property
    def band_count(self) -> int:
        return self._band_count

    @property
    def is_running(self) -> bool:
        return self._started

    def start(self) -> None:
        """Spin up the FFT worker thread. No-op if numpy is unavailable."""
        if self._started:
            return
        if not _numpy_available():
            return

        if self._parallel_tap is not None:
            self._parallel_tap.start()
            # Feed the in-flight track so the tap serves from the first
            # frame (the engine is usually lazy-built mid-track) — but not
            # during a cast, where the decode is wasted (see
            # _on_vis_playback_started); _on_cast_stopped re-arms it.
            if self._last_np is not None and not self._cast_active:
                self._push_source(self._parallel_tap, self._last_np, self._last_pos_ms)
        elif self._owned_tap is not None:
            self._owned_tap.start()

        self._thread = QThread()
        self._worker = _FFTWorker(
            pcm_callback=self._tap,
            sample_rate=self._sample_rate,
            band_count=self._band_count,
            emit_interval_s=self._emit_interval_s,
        )
        self._worker.moveToThread(self._thread)
        # Worker emits bands on its own thread; QueuedConnection
        # marshals them onto the bus's (GUI) thread before fan-out.
        self._worker.bands_ready.connect(self._on_bands_ready)
        self._thread.started.connect(self._worker.run)
        self._thread.start()
        self._started = True
        if self._parallel_tap is not None:
            if self._watchdog is None:
                from PySide6.QtCore import QTimer

                self._watchdog = QTimer(self)
                self._watchdog.setInterval(self._WATCHDOG_MS)
                self._watchdog.timeout.connect(self._on_watchdog)
            self._watchdog.start()

    def stop(self, *, fast: bool = False) -> None:
        """Tear down the FFT worker. Idempotent.

        Order matters: flag the worker to exit its loop *first*, then
        wait for ``QThread.wait`` to confirm ``run`` has returned, only
        then drop our Python references. Dropping a QThread Python
        ref while the underlying C++ thread is still running triggers a
        Qt fatal abort.

        ``fast=True`` shortens the QThread.wait to 100 ms and asks the
        owned tap to kill its subprocess without waiting — used during
        app shutdown so the user sees windows vanish promptly. The
        process is exiting anyway, so the slim chance the worker
        thread is mid-``read`` doesn't matter."""
        if not self._started:
            return
        if self._watchdog is not None:
            self._watchdog.stop()
        # 1. Flag the worker so its loop exits on the next iteration.
        if self._worker is not None:
            self._worker.stop()
        # 2. Block until the worker's ``run`` method actually returns
        # (the thread emits ``finished`` and stops).
        thread = self._thread
        worker = self._worker
        # Clear our flags before deleteLater so a re-entrant ``start``
        # call observes the engine as stopped.
        self._thread = None
        self._worker = None
        self._started = False
        if thread is not None:
            thread.quit()
            thread.wait(100 if fast else 2000)
            # Schedule C++ cleanup on the Qt side. deleteLater runs on
            # the thread that owns the object — for the QThread itself
            # that's the GUI thread, which has the event loop.
            thread.deleteLater()
        if worker is not None:
            worker.deleteLater()
        if self._owned_tap is not None:
            self._owned_tap.stop(fast=fast)

    @Slot(list)
    def _on_bands_ready(self, bands: List[float]) -> None:
        """Relay worker output onto the global bus. Substitute a
        flat-zero band vector while casting so the visualizer doesn't
        track ambient desktop audio (PipeWire monitor) instead of the
        track playing on the cast receiver."""
        if self._cast_active:
            bands = [0.0] * self._band_count
        self._bus.visualizer_bands_changed.emit(bands)

    @Slot()
    def _on_cast_started(self) -> None:
        self._cast_active = True
        # Push one flat frame immediately so the surface drains its
        # last live bars within a tick instead of holding them stale
        # until the next worker emit.
        self._bus.visualizer_bands_changed.emit([0.0] * self._band_count)

    @Slot()
    def _on_cast_stopped(self) -> None:
        self._cast_active = False
        # The tap fed nothing during the cast (we skipped _push_source), so
        # re-arm it from the held track — otherwise local playback resumes
        # with flat bars until the next track change. Subsequent
        # position_updated emits correct the decode window.
        if (
            self._started
            and self._parallel_tap is not None
            and self._last_np is not None
        ):
            self._push_source(self._parallel_tap, self._last_np, self._last_pos_ms)
