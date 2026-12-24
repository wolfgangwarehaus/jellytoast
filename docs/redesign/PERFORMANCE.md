# Phone performance: findings and plan (2026-11-11)

Measured on the OnePlus 6T (Snapdragon 845 / Adreno 630, Mesa freedreno
26.2.6, Qt / PySide6 6.12, Plasma Mobile on Wayland) with `top -H` and
`perf record` (`PYTHONPERFSUPPORT=1 dev/phone.sh restart`, then
`perf record -F 499 -g -t <pid>` on the phone). Percentages are of one CPU
core; the 6T has eight.

## 1. Where we are

Playing, Now Playing open with the visualizer on screen:

| Build | Total | UI thread | Render thread |
|---|---|---|---|
| Start of the day (50 fps FFT, window-per-tick tap) | 84% | 40% | 13–18% |
| 30 fps, cheap FFT, Python easing | 66% | 30% | 9% |
| 20 fps QML bars | 54% | 24% | 7.5% |
| 60 fps GPU shader bars, before the profile fixes | 75% | 34–38% | 12% |
| **60 fps GPU shader bars, after the profile fixes (now)** | **50%** | **11%** | 11.5% |

Idle (paused, Now Playing closed): ~0.4%. Memory: ~550–730 MB while playing,
1.1 GB peak in one session.

### Fixed today (on `redesign/terminal`, uncommitted)

- **App-wide Python touch filter removed from the phone UI.** `touch.install`
  (the classic widget UI's flick / long-press filter) ran Python for every
  event of every item: ~40% of the UI thread was PySide wrapping events
  (`dynamic_cast`, `_Hash_bytes`, shiboken type discovery). Qt Quick handles
  touch itself.
- **Visualizer tap:** sliding window aligned to the play clock (the old
  one-window-per-tick ran 1.4–2.3× realtime and stuttered); whole buffers
  before the play position are skipped by frame count instead of converted
  (a quarter of the UI thread after each restart, and the cause of
  "doesn't keep up" restart loops); next track's body fetched ahead and
  matched by track id; the watchdog no longer un-pauses a fresh pause.
- **FFT** 9× cheaper (cached band matrix + Hann window); phone runs it at
  20 Hz.
- **Bars:** one `ShaderEffect` (`shaders/visbars.frag`) + one
  `UniformAnimator` — 60 fps motion from 20 fps data, nothing per screen
  frame on the UI thread.
- **Per-call imports** removed from hot paths (PySide hooks every import).
- Position reaches QML at most 4×/s.

## 2. What the remaining cost is

- **Render + GPU driver threads (~21%)** — the price of drawing 60 fps on
  this phone. A bare 60 fps scene costs ~10% for the two; ours draws more.
- **UI thread (11%)** — mostly handing the bars their numbers, then the
  playback backend's per-tick work (below).
- **Visualizer audio (~8%)** — FFT thread 5%, decode 2.7%.

## 3. GPU options and software fallbacks

### What the 6T can do (60 fps test scene, pure Qt `qml` viewer)

| Backend | Total | Notes |
|---|---|---|
| Qt's default → **desktop OpenGL 4.6** | 18.0% | what the app uses today (nothing sets a backend) |
| `QSG_RHI_BACKEND=opengl` | 14.6% | same API, run-to-run noise |
| **`QSG_RHI_BACKEND=vulkan`** | **12.6%** | cheapest; no separate GPU-driver thread |
| `QT_QUICK_BACKEND=software` | 39.3% | all on the UI thread |

PySide and the C++ viewer cost the same for rendering — Python isn't the
renderer's problem.

**`ShaderEffect` does not run under the software backend** (status
Uncompiled): the 60 fps visualizer would vanish. Frosted glass
(`FrostedPane`: `ShaderEffectSource` + `MultiEffect`) also needs the GPU.
Nothing in the app checks which backend it got (`GraphicsInfo` is unused).

### Proposed design

1. **One switch, read before the app starts** (next to `_setup_hidpi` in
   `jellytoast/boot_env.py`): `render/backend = auto | vulkan | opengl |
   software`, plus `JT_RENDER=…` for development; an exported
   `QSG_RHI_BACKEND` / `QT_QUICK_BACKEND` always wins. Changing it needs a
   restart (say so in Settings).
2. **Auto:** try Vulkan where a Vulkan driver exists (it measured cheapest
   here), else Qt's default. Keep a "last start didn't reach the first
   frame" marker (the app already has `_FirstFrameRelay`); if the previous
   start died before drawing, or `sceneGraphError` fires, start in software
   next time and say so in Settings. `offscreen` (the rig) stays as is.
3. **Expose the result**: `win.gpu` in `Main.qml`
   (`GraphicsInfo.api !== GraphicsInfo.Software`), and log
   `rendererInterface().graphicsApi()` at boot.
4. **Per-feature fallbacks keyed on `win.gpu`:**
   - Visualizer: shader bars on the GPU; under software, the 20 fps
     `Rectangle` bars (scale transform) that measured 54% total.
   - Frosted glass: `FrostedPane.live` and the two `layer.enabled` bindings
     also require `win.gpu`; the panes then draw their opaque tint. Grey out
     the Frosted switch with a reason.
   - `ToneBackdrop` (a plain gradient) stays.
5. **Rig:** `dev/quick_rig.sh start --software` so both paths get screenshots
   and tests.

**Before shipping Vulkan by default:** run the real app with
`QSG_RHI_BACKEND=vulkan` on the 6T (needs a `dev/phone.sh` pass-through),
check covers, text, the shader, frost and the visualizer; also try a
second Mesa phone and the PinePhone-class GPUs if available.

## 4. Backend improvements, ranked

Benefit is for the phone; effort / risk are rough.

| # | Change | Where | Benefit | Effort / risk |
|---|---|---|---|---|
| 1 | **Coalesce mpv `time-pos` in the mpv thread** (emit on ≥100–200 ms change or a backward jump) — every tick is a queued hop plus every slot below | `player_backend.py:658` | Large: cuts all per-tick work 5–10× | Low; crossfade / sleep fade need ~100 ms |
| 2 | **Cache settings read per tick** (`crossfade_enabled`, `crossfade_duration_ms`, `audio_output_device`); refresh on `crossfade_changed` etc. `Settings` hits QSettings on every property read | `player_backend.py:1223`, `playback/crossfade.py:178` | 1–4 QSettings round-trips per tick gone | Low |
| 3 | **MPRIS position without an asyncio hop per tick** (store it directly, or ≤1 Hz) | `media_controls/_mpris.py:529` | A closure, a lock and an event-loop wakeup per tick | Low |
| 4 | **Persist the resume position less often** (30 s + on pause / stop / quit) — each `setValue` rewrites the whole settings file (including the credential blob) on the UI thread, every 5 s | `player_backend.py:2393` | Fewer UI-thread file writes | Low |
| 5 | **Radio refill fallback off the UI thread** — a synchronous provider call inside a result callback | `queue_manager.py:880` | Removes the one blocking network call on the UI thread | Low |
| 6 | ~~**Visualizer handoff**~~ — **done 2026-11-11**: the bridge sets the shader's uniforms and restarts the glide itself (`Visualizer.attachShader`); Now Playing on the 6T (Vulkan) 39.9% → 38.6%, UI thread ~10% → 8.8%. Was: pass the 20 levels as one packed value (or let the shader read a tiny texture) instead of rebuilding ten `vector4d`s in JS per frame | `TerminalVisualizer.qml` | Most of the UI thread's remaining 11% | Medium |

## 5. Images and lists, ranked

| # | Change | Where | Benefit | Effort / risk |
|---|---|---|---|---|
| 1 | **Size covers to the cell** (`pixels` from width × DPR, a few fixed buckets; Now Playing ≤ ~720 instead of 1024) | `Cover.qml`, callers | Memory in every tier + GPU textures; less decode | Low |
| 2 | **One cover cache with a phone budget** — today three LRUs overlap (`Covers._pix` 96 MB, `_image_cache` 128 MB, raw L2 48 MB) and evict independently | `quick/covers.py:40`, `ui_helpers.py:1127,1282` | Large RSS cut (the 1.1 GB peak) | Low–medium |
| 3 | **Frosted glass off by default on phones** (or `blurMax` 48 → ~16, non-live while not scrolling) — a full-screen layer plus live blur panes re-render every frame while scrolling | `Main.qml:297`, `FrostedPane.qml` | Big GPU / render-thread win while scrolling | Low |
| 4 | **Finish image work off the UI thread** — the raw-tier rescale (`_derive_pixmap`) and `_round_corners` run on the UI thread; do them on the QImage in the pool | `ui_helpers.py:1554,1591,2167` | Less scroll jank | Medium |
| 5 | **Lighter delegates** — `reuseItems` on AlbumPage / Search / Queue lists; `Loader` for TrackRow's hidden Cover and Cover's fallback image; one shared loading pulse; grid `cacheBuffer` 4 → 2 rows | QML | Smoother scrolling, less memory | Low |
| 6 | **Cheaper disk cache** — two PNG encodes per new cover (raw + rounded); store the raw as JPEG or skip it on phones | `image_cache.py:153,281` | Less CPU on new covers | Low–medium |
| 7 | **Precompute role strings** (subtitle, length, queue cover) and make `QueueModel` incremental instead of a full reset on every `queue_changed` | `quick/models.py:154,668,841` | Cheaper delegates, no queue rebuilds | Medium |
| 8 | **Route `covers.ready` per key** instead of every waiting tile's `Connections` reacting to every landing | `Cover.qml:66` | Modest | Medium |

## 6. Suggested order

1. ~~Software fallback for the visualizer and frost (§3.4)~~ — **done
   2026-11-11**: `win.gpu` / `win.frost` in `Main.qml`; the visualizer draws
   `Rectangle` bars and `FrostedPane` goes solid under the software renderer;
   Settings greys out Frosted glass with a reason; `dev/quick_rig.sh start
   --software`; `tests/test_quick_software_render.py` checks both renderers.
   Note: the offscreen test suite itself runs on the software renderer.
2. ~~Backend quick wins §4 #1–#5~~ — **done 2026-11-11**: mpv time-pos
   passed on per 100 ms (`POSITION_STEP_MS`) or on a backward jump; the
   crossfade check cached (`_crossfade_possible`, dropped on
   `crossfade_changed` / `audio_output_device_changed`); MPRIS stores the
   position directly; the resume position saved every 30 s
   (`RESUME_SAVE_DELTA_MS`) plus on pause / stop / quit; the radio fallback
   fetch moved onto the worker. `tests/test_backend_ticks.py`.
3. ~~Images §5 #1–#3~~ — **partly done 2026-11-11**, after measuring
   (rig, same browse + play: RSS 614 → 526 MB):
   - Cover sizes already roughly match cells on the 6T (tile 336 px ≈
     130 pt × 2.7 DPR; Now Playing 1024 ≈ 1080 px) — not worth changing.
   - Phone budgets in `quick/__init__.py` `_apply_phone_budgets`: raw cover
     tier 48 → 16 MB; mpv cache 100 → 32 MiB ahead, 50 → 8 MiB behind; the
     visualizer's current + next songs (~54 MB of FLAC) held in files
     (`QtDecodeTap.SPOOL_DIR`, `_Spool` / `_FileBody`) instead of RAM.
   - Frosted glass starts off on phones (`_apply_phone_frost_default`;
     a choice already made stays).
   - Still open: one merged cover LRU; image work off the UI thread;
     lighter delegates; the ~350 MB baseline (Python + Qt + QML; 678
     modules imported — worth checking what the phone UI pulls in).
4. ~~The backend switch + auto fallback (§3.1–3.3), then the Vulkan
   trial~~ — **done 2026-11-11** (`boot_env._apply_render_backend`):
   `JT_RENDER = vulkan | opengl | software | auto`; auto = Vulkan on a phone
   shell whose GPU has a hardware Vulkan driver (render node's kernel
   driver → Mesa ICD, lavapipe excluded), else Qt's default. A start that
   never draws its first frame (`render-pending` in
   `$XDG_STATE_HOME/jellytoast`) steps the next one down — Vulkan → OpenGL →
   software — for good (`render-fallback`). Measured on the 6T: Now Playing
   ~50% → 39.9% of a core on Vulkan (no GPU-driver thread), scrolling a
   draw (noisy), +44 MB private memory. Only the 6T (Adreno 630) is tested.
5. The rest, measured one at a time on the 6T.

## 6b. Scrolling (album grid, 2026-11-11)

Scrolling into uncached and cached albums on the 6T, whole app:

| Build | Total | Notes |
|---|---|---|
| Start | ~200% | 75% of samples in `image_cache` PNG writes (zlib), 8 pool threads |
| One low-priority writer, raw → JPEG | 150% | writer saturated: sized copies still PNG |
| Opaque sized copies → JPEG, old cache converted | 128% | reads now JPEG; decoding the full-size raw for every tile |
| **Exact-size copy looked up before the raw** | **96.5%** | no writes or scaling while scrolling cached covers |

| Vulkan + less UI-thread work per tile (running cache total, memoized theme colours, lazy URLs, batched `readyMany`, qualified QML stores) | **85.5%** | UI thread ~27% |

The raw-first lookup (`ui_helpers.load_image_async._disk_lookup`) decoded
the up-to-1280 px original for every tile, smooth-scaled it on the GUI
thread and wrote the sized copy again. What's left on the UI thread is
mostly Qt's own QML work plus `Covers.request` (~14%: a Python call and a
pooled disk lookup per tile coming into view) — reworking how tiles ask
for covers would be the next step, a bigger change for a smaller gain.

## 6c. The memory baseline (2026-11-11)

Not the imports: on the 6T, importing everything the app uses (Qt incl.
Quick, Widgets, Multimedia; numpy; requests; cryptography; keyring;
dbus_next; mpv) adds ~68 MB private, QtWidgets ~1 MB of it. Trimming the
678 modules won't move memory. Not Python data either: `tracemalloc` in
the rig after browsing + playing shows ~51 MB traced (23 MB of it code).
The rest of the ~300 MB private is native — the QML scene and items,
decoded covers (QPixmaps aren't traced), the GPU driver, mpv / ffmpeg.
Further cuts: fewer live QML items (lighter delegates, §5 #5), fewer
decoded covers held (§5 #2).

## 7. How to measure

- CPU per thread: `top -H -p $(pgrep -f "python3 -m jellytoast")` on the
  phone, Now Playing on screen (the screen turns off after 60 s by default —
  a wrong reading otherwise).
- Profile: `PYTHONPERFSUPPORT=1 dev/phone.sh restart`, then on the phone
  `perf record -F 499 -g -t <pid> -o /tmp/p.data -- sleep 10` and
  `perf report -i /tmp/p.data --no-children --sort dso,sym --stdio -g none`.
  `py::` frames are Python functions.
- Bare-Qt comparison: a minimal QML scene under `/usr/lib/qt6/bin/qml` with
  `QSG_RHI_BACKEND` / `QT_QUICK_BACKEND` set, `QT_FORCE_STDERR_LOGGING=1`.
