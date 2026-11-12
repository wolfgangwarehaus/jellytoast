"""The spectrum bars for the phone's Now Playing (context property
``visualizer``).

Reuses the desktop engine (``jellytoast.visualizer.VisualizerEngine``: an
in-process decode of the playing stream → FFT → 32 log-spaced bands on
``PlayerBus.visualizer_bands_changed``). QML calls ``acquire`` / ``release`` as bars
come and go (``wanted`` while any are up); the engine is built the first time and runs only while
wanted, like the desktop's.

The bars are computed here, not in QML: ``levels`` is ``count`` heights
(0..1) — the bands read at warped points (low bands get more bars),
smoothed across neighbours, then eased over time (rise / fall by the real
frame gap) — so QML just sets the heights, once per frame, and nothing
redraws while nothing moves.

Faster first bars: QtMultimedia is warmed at idle after startup (no
network), and once built the engine stays built — while hidden its tap
pre-fetches each new track, so coming back is instant."""

from __future__ import annotations

import logging
import math
import time

from PySide6.QtCore import Property, QMetaObject, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QVector4D

from jellytoast.player_state import PlayerBus

logger = logging.getLogger(__name__)

_BANDS = 32
_BARS = 20
# The FFT rate, and so the bars' frame rate: 20 Hz (august, 2026-11-11,
# trying it for CPU — 30 Hz cost the 6T ~15% of the UI thread and ~8% of the
# render thread for the bars alone). It also keeps the FFT thread from
# crowding the UI thread (they share the GIL); QML redraws only when a
# frame arrives. (A per-screen-frame QML easing loop
# cost the 6T ~45% CPU on its own, 2026-11-11.)
_EMIT_INTERVAL_S = 1 / 20
# Rise / fall time constants, applied per frame by the real gap between
# frames, so uneven arrival doesn't change the feel (august: "a little
# less sensitivity" — calmer than the desktop wave's 77 / 258 ms).
_RISE_S = 0.16
_FALL_S = 0.36
# Across neighbouring bars, so single FFT bins don't make one bar twitch.
_SPREAD = (0.25, 0.5, 0.25)
# Band position per bar: from band 2 (the lowest two are mostly empty at
# this FFT size) up, warped so low bands get more bars.
_POINTS = [2 + 29 * ((i + 0.5) / _BARS) ** (1 / 0.7) for i in range(_BARS)]
# After the bars leave the screen, keep the engine running this long, so
# flipping to lyrics and back, or closing and reopening, is instant.
_LINGER_MS = 15_000


def _bars_from(bands) -> list[float]:
    n = len(bands)
    if n < _BANDS:
        return [0.0] * _BARS
    raw = []
    for p in _POINTS:
        lo = int(p)
        t = p - lo
        raw.append(bands[lo] * (1 - t) + bands[min(n - 1, lo + 1)] * t)
    a, b, c = _SPREAD
    last = _BARS - 1
    for _ in range(2):  # twice: one bar can't jump on its own
        raw = [
            a * raw[max(0, i - 1)] + b * raw[i] + c * raw[min(last, i + 1)]
            for i in range(_BARS)
        ]
    return raw


class Visualizer(QObject):
    levelsChanged = Signal()
    wantedChanged = Signal()
    signalChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._engine = None
        self._wanted = False
        self._users = 0  # bars on screen (a live reload briefly has two)
        self._levels = [0.0] * _BARS
        self._last_frame_s = 0.0
        self._signal = False
        self._linger = QTimer(self)
        self._linger.setSingleShot(True)
        self._linger.setInterval(_LINGER_MS)
        self._linger.timeout.connect(self._stop_engine)  # any band frame since it went on screen
        bus = PlayerBus.get()
        bus.visualizer_bands_changed.connect(self._on_bands)
        # The queue's latest "next track", remembered from startup so the
        # engine (built on the first Now Playing) can fetch it ahead at
        # once — otherwise the first change after opening downloads the
        # whole file before any bars. No network until the engine exists.
        self._last_next = None
        self._queue = None  # attach_queue(): asked when nothing was announced
        bus.queue_prefetch_request.connect(self._remember_next)

    def _get_levels(self):
        return self._levels

    levels = Property("QVariantList", _get_levels, notify=levelsChanged)
    count = Property(int, lambda self: _BARS, constant=True)

    def _get_signal(self) -> bool:
        return self._signal

    hasSignal = Property(bool, _get_signal, notify=signalChanged)

    def _get_available(self) -> bool:
        # The FFT needs numpy (an optional dependency on Arch: python-numpy).
        from jellytoast.visualizer import _numpy_available

        return _numpy_available()

    available = Property(bool, _get_available, constant=True)

    def _get_wanted(self) -> bool:
        return self._wanted

    def _set_wanted(self, on: bool) -> None:
        on = bool(on)
        if on == self._wanted:
            return
        self._wanted = on
        self.wantedChanged.emit()
        if on:
            self._linger.stop()
            try:
                if self._engine is None:
                    from jellytoast.visualizer import VisualizerEngine

                    self._engine = VisualizerEngine(parent=self, emit_interval_s=_EMIT_INTERVAL_S)
                    self._engine.start()
                    nxt = self._last_next
                    if nxt is None and self._queue is not None:
                        # A resumed restored queue never announces its next
                        # track (only a fresh play does): ask.
                        try:
                            nxt = self._queue.next_now_playing()
                        except Exception:
                            logger.debug("visualizer: no next track", exc_info=True)
                    if nxt is not None:
                        self._engine.on_next_track(nxt)
                else:
                    self._engine.start()
            except Exception:
                logger.exception("visualizer: couldn't start the engine")
        else:
            self._linger.start()
            self._levels = [0.0] * _BARS
            self.levelsChanged.emit()

    def attach_queue(self, queue) -> None:
        self._queue = queue

    def _remember_next(self, np_obj) -> None:
        self._last_next = np_obj

    def _stop_engine(self) -> None:
        if self._engine is not None and not self._wanted:
            try:
                self._engine.stop()
            except Exception:
                logger.exception("visualizer: couldn't stop the engine")

    def prewarm(self) -> None:
        """Load QtMultimedia + numpy now (idle after startup), so the first
        Now Playing doesn't pay for it. No network."""
        try:
            from jellytoast.visualizer import prewarm_multimedia

            prewarm_multimedia()
        except Exception:
            logger.debug("visualizer prewarm failed", exc_info=True)

    wanted = Property(bool, _get_wanted, notify=wantedChanged)

    @Slot()
    def acquire(self) -> None:
        """A set of bars came on screen."""
        self._users += 1
        self._set_wanted(True)

    @Slot()
    def release(self) -> None:
        """A set of bars left the screen."""
        self._users = max(0, self._users - 1)
        self._set_wanted(self._users > 0)

    def _on_bands(self, raw) -> None:
        if not self._wanted:
            return
        now = time.monotonic()
        dt = min(0.1, max(0.0, now - self._last_frame_s)) if self._last_frame_s else _EMIT_INTERVAL_S
        self._last_frame_s = now
        up = 1.0 - math.exp(-dt / _RISE_S)
        down = 1.0 - math.exp(-dt / _FALL_S)
        target = _bars_from(raw)
        out = []
        moved = 0.0
        for old, new in zip(self._levels, target, strict=True):
            v = old + (new - old) * (up if new > old else down)
            if v < 0.001:
                v = 0.0
            moved = max(moved, abs(v - old))
            out.append(v)
        if moved < 0.0005:
            return  # nothing visible changed (silence, paused): no redraw
        self._levels = out
        self._feed_shader(out)
        self.levelsChanged.emit()
        if not self._signal:
            self._signal = True
            self.signalChanged.emit()

    # ── the GPU bars: set the shader's uniforms from here ──
    # QML used to do it in onLevelsChanged: read the list back through
    # Python, build ten vector4d's in JS, assign, restart the glide — most
    # of the UI thread's remaining Python time with Now Playing open on the
    # 6T (2026-11-11). Now the shader item and its UniformAnimator are
    # handed over once and fed directly.

    @Slot(QObject, QObject)
    def attachShader(self, fx, glide) -> None:  # noqa: N802
        self._fx, self._glide = fx, glide
        self._shader_n = [QVector4D(0, 0, 0, 0)] * 5
        fx.destroyed.connect(lambda *_a, f=fx: self.detachShader(f))

    @Slot(QObject)
    def detachShader(self, fx) -> None:  # noqa: N802
        if getattr(self, "_fx", None) is fx:
            self._fx = self._glide = None

    def _feed_shader(self, levels) -> None:
        fx = getattr(self, "_fx", None)
        if fx is None:
            return
        try:
            lv = list(levels) + [0.0] * (20 - len(levels))
            new = [QVector4D(lv[i], lv[i + 1], lv[i + 2], lv[i + 3]) for i in range(0, 20, 4)]
            # Start from where the last glide was heading (it has landed, or
            # nearly: the glide is as long as a frame).
            for i, v in enumerate(self._shader_n):
                fx.setProperty(f"p{i}", v)
            for i, v in enumerate(new):
                fx.setProperty(f"n{i}", v)
            self._shader_n = new
            QMetaObject.invokeMethod(self._glide, "restart")
        except RuntimeError:  # the item went away under us
            self._fx = self._glide = None

    def shutdown(self) -> None:
        self._linger.stop()
        if self._engine is not None:
            self._engine.stop(fast=True)

