# jellytoast 0.3 — the terminal look · build plan

Branch `redesign/terminal`, cut from main at `cccc755` (so the 2026-11-06 phone
perf work — lean boot, malloc trim, byte-bounded caches, layered frost — is in).
Mock-ups: the Design canvas "jellytoast redesign mock-ups" (august's account);
the chosen board is **A · Terminal solid** (square, warm, no blur), with the
square-glass board as its toggle twin. Decisions and sticky notes are folded in
below. This file is the spec; the canvas is the picture.

## 1. The look, in rules

1. **Mono everywhere.** JetBrains Mono (OFL), bundled. Settings → Font still
   overrides it.
2. **Square.** Radius 0 on panels, buttons, covers, inputs. (Glass twin: same.)
3. **Panels, not pages.** Every region is a 1 px-bordered panel with its title
   set *into* the top border — **centred, one title per panel, nothing else in
   the border** (note: "offset badges cause clutter"). Facts like `flac ·
   44.1k` go *inside* the panel as a key : value block, never as a badge.
4. **Bottom bar runs the app** (note). On the phone: the status strip is the
   tab bar, and the transport row sits directly above it; "most of the app
   from the bottom". The top bar is a prompt line: location + search + the
   rarely-used buttons.
5. **The cassette transport.** A row of boxed square buttons, the accent play
   button twice as wide (note: "like a cassette player" — keep).
6. **Block meters.** Seek and volume are segmented bars. The seek has a
   `── 50% ──` readout.
7. **Fetch blocks.** `artist / album / year / plays / out` as teal keys with
   values, next to the art — the fastfetch habit.
8. **cava stays** (note), as its own panel on Now Playing and a strip in the
   desktop Now Playing column.
9. **Status strip.** Left badge = context (`NOR` browsing · `SEL` selecting ·
   `OFF` offline), second = playback (`PLAY` / `PAUSE` / `CAST kitchen`),
   then breadcrumb, then server · latency · clock on the right.
10. **Glass is a toggle** (Settings → Frosted glass), off by default. Same
    tokens; panels go to 66 % over the blurred art (phone) / the wallpaper
    (desktop, KWin blur as today).
11. **Blocks** (note + august, 2026-11-06: "putting blocks where you want,
    especially on desktop; show and hide different blocks, have them all
    together, or let blocks float"). Every panel is a *block* with three
    states: **docked** (in the window's grid), **hidden**, or **floating**
    (its own frameless window, like the mini player today — the rice's
    widgets). Desktop gets all three in this release (§5 phase 3); phone
    gets show / hide + reorder.
12. **Themes are presets.** Not locked to orange. The look maps onto the
    existing base16 preset system, so Catppuccin, Gruvbox, Nord, Rosé Pine,
    Tokyo Night, Everforest, Dracula, One Dark, Solarized all get it, in
    light and dark where the preset has both. Our warm palette becomes the
    default preset family.

## 2. Tokens

### Roles → base16 (one mapping, both UIs)

| role    | base16 slot            | note                                |
|---------|------------------------|-------------------------------------|
| bg      | base00                 | window ground                       |
| panel   | base01                 | every panel fill                    |
| line    | base03 @ 0.9           | borders, dotted leaders, rules      |
| text    | base05                 |                                     |
| dim     | base04                 | secondary text, must pass 4.5:1     |
| faint   | base03 lifted to 4.5:1 | key hints, `·` separators           |
| accent  | preset `accent_slot`   | play button, active tab, badges     |
| second  | base0C                 | fetch keys, PLAY badge, cava mids   |
| danger  | base08                 |                                     |

`theme_presets.py` already derives `ACCENT / TEXT / BG / BG_PANEL / BORDER …`
from these slots; the work is adding `SECOND` and `FAINT`, and making
`BG_PANEL` read base01 (it reads base02 today) so panels sit one step above
the ground instead of two.

### New presets (the default family)

- **jellytoast Autumn** (dark): base00 `#1f1712`, base01 `#2a2019`, base02
  `#3a2d24`, base03 `#4a3a2e`, base04 `#b89e82`, base05 `#e8d6bd`, base06
  `#f0e2cc`, base07 `#f8ecd8`, base08 `#d47a66`, base09 `#d9683a` (accent
  slot), base0A `#e0a458`, base0B `#9fb88a`, base0C `#7aa39a`, base0D
  `#8fb0d8`, base0E `#b8a0e0`, base0F `#c98a7a`.
- **jellytoast Paper** (light twin): the B · Paper board's values — base00
  `#e9e1d1`, base01 `#f3ede1`, base03 `#c9bca5`, base04 `#6a5f50`, base05
  `#2b2622`, accent `#b5542f`, second `#4f7f74`.
- The current "jellytoast" family stays as **Classic** until parity, then
  becomes just another family.

### Everything else

- `design_tokens.py`: `RADIUS_* = 0`, `RADIUS_PILL = 0`; `SPACE_*` unchanged
  (4 px rhythm); glass alpha token `GLASS_PANEL_ALPHA = 0.66`.
- **Type scale** — one six-step major-second scale, desktop / phone:
  display 26/28 · title 20/22 · heading 16/18 · body 13/14 · caption 12/13 ·
  label 11/12. Desktop: `design_tokens.TYPE` dict; phone: properties on the
  existing `quick/theme.py` `Theme` object (`theme.sizeBody` …) so QML needs
  no new singleton import. Sizes in `pointSize` so the OS font scale applies.
  This replaces the 13 ad-hoc `pixelSize`s in the QML.
- **Font bundling:** `jellytoast/assets/fonts/JetBrainsMono-{Regular,Medium,
  SemiBold}.ttf` (+ OFL.txt), `package-data` gains `fonts/*`,
  `boot_env` registers them with `QFontDatabase.addApplicationFont` before
  the first widget. ~0.3 MB.

## 3. The kit — seven parts, both UIs

| part          | desktop (Widgets)                                   | phone (QML)          |
|---------------|-----------------------------------------------------|----------------------|
| Panel         | `TitledPanel(QFrame)` — paints border + centred title | `Panel.qml`        |
| Prompt line   | `PromptBar(QWidget)`: `❯ ~/path` + QLineEdit + icon buttons | `PromptBar.qml` |
| Block meter   | `BlockMeter(QWidget)` (seek, volume; replaces the slider paint) | `BlockMeter.qml` |
| Transport row | `TransportRow(QWidget)` of square buttons           | `TransportRow.qml`   |
| Status strip  | `StatusStrip(QWidget)` with badge slots             | `StatusStrip.qml` (is the tab bar) |
| Fetch block   | `FetchBlock(QWidget)` key:value grid                | `FetchBlock.qml`     |
| cava          | existing `visualizer_widget.py`, restyled to blocks | `Cava.qml` fed by `visualizer.py` bands |

Buttons: three tiers (accent / outline / ghost), square, 32 px desktop,
48 px phone transport, 44 px everything else touchable. Icons stay our SVG set.

QSS can't draw a title in a border or a segmented meter, so the desktop parts
are painted widgets. All seven get a **gallery page** (`JT_GALLERY=1`) that
renders them in every preset, light and dark — the screenshot the QA rig
diffs each phase.

## 4. Buttons and balance (note: match the running phone layout where it
makes sense)

Kept from today's phone UI: tab order (home · lib · search · radio · ⋯),
mini player tap/swipe-up → Now Playing, long-press menus, sheets from the
bottom, A–Z rail, edge-swipe back, queue swipe-to-remove.

Changed, because the style asks for it:
- Transport moves from the Now Playing art stack to a row above the tab bar
  (so it's reachable without a thumb stretch) — the mini player becomes that
  row on every page.
- The ⋮ menu's contents that are "about the page" (sort, view, shuffle this)
  move into the panel title row; account/settings stay in ⋮.
- Search becomes the prompt line (top). Command scope: **parked** (decision
  6) — search only in 0.3.

## 5. Order of work

**Phase 0 — ground (no visible change).**
`dev/measure.sh` (idle RSS desktop + phone UI, first-frame time, package
size per build) and a baseline run recorded in this file; font bundling;
`SECOND` / `FAINT` roles + Autumn / Paper presets; radius 0 behind a
`JT_LOOK=terminal` env so main-branch behaviour is untouched; the seven
QML parts + the seven widgets + the gallery page; gallery screenshots in
every preset.

**Phase 1 — phone (QML, the cheaper side; also where the perf numbers are).**
Main chrome (PromptBar, StatusStrip-as-tabs, TransportRow as the mini
player) → Now Playing (fetch block, block seek, cava panel, up-next panel)
→ library grid / album / artist (Panel + A–Z rail) → Home rails → Search,
Radio, Downloads, Settings, Sign-in → sheets and dialogs. Each page: convert,
rig screenshot at 412×915 @ 2.5 and 1280×800 landscape, `dev/phone.sh`
on the 6T, numbers from `measure.sh`.

**Phase 2 — desktop (Widgets).**
App chrome (PromptBar top, StatusStrip bottom, the now-playing bar becomes
TransportRow + BlockMeter + FetchBlock) → nav panel (with the fetch corner)
→ library grid / album / artist → Home → Now Playing page (cava column) →
settings dialogs, cast dialog, login → mini player window and tray menu.

**Phase 3 — blocks (desktop).**
- A **block registry**: nav · library (the current page) · now playing ·
  queue · lyrics · cava · fetch/status · downloads · radio. Each block is a
  `TitledPanel` with a title, a minimum size and a `QWidget` body, so the
  existing views drop in unchanged.
- **Docked:** blocks live in a 12-column grid (`BlockGrid`, a `QGridLayout`
  with spans). `Arrange blocks` in the ⋮ menu turns on handles: drag to
  move, drag an edge to resize by columns, snap guides, `Reset layout`.
- **Hidden:** a block's `×` in arrange mode; the ⋮ menu lists hidden blocks
  to bring back; the status strip shows a count (`2 hidden`).
- **Floating:** `Float` on a block's title pops it into its own frameless
  always-on-top-optional window (the mini player's existing window code
  generalised: `FloatingBlock(QWidget)` with the same frost / solid fill and
  the KWin blur hint). `Dock` puts it back where it was. Floats remember
  position + size; the tray menu can show / hide them.
- **Persisted** per layout name (`settings.block_layout`), with presets:
  *Everything* (all docked), *Just music* (library + transport), *Rice*
  (now playing + cava floating, the rest hidden). Layout survives upgrades
  (unknown block ids ignored, new blocks appear docked).
- Phone: show / hide and reorder of the Now Playing blocks (fetch, cava,
  up next) via long-press on a title; no floating.

**Phase 4 — ship.** Parity check against the Classic family (every page,
both UIs, light + dark, glass on/off); drop `JT_LOOK`; new strings → Spanish;
store screenshots (MS Store, MAS, metainfo); website restyled to match
(Impeccable lives in that repo); CHANGELOG; **0.3.0**.

## 6. Efficiency (decision 7: low RAM, small packages)

What's already in (2026-11-06, on main): phone first frame 5.3 → 1.8 s,
12-fling browse 794 → 518 MB resident, idle = 0 frames, position ticks
repaint only on movement, frost at no extra CPU (layered page). Details and
the measuring method: `dev/QT_QUICK_PLAN.md` § Performance.

**Baseline, this desktop (`dev/measure.sh both --idle 8`, offscreen, copied
profile, 2026-11-06, branch at phase 0):**

| ui      | look     | first frame | RSS idle | HWM    |
|---------|----------|-------------|----------|--------|
| quick   | classic  | 453 ms      | 332 MB   | 335 MB |
| widgets | classic  | 1003 ms     | 303 MB   | 303 MB |
| quick   | terminal | 458 ms      | 333 MB   | 337 MB |
| widgets | terminal | 940 ms      | 292 MB   | 292 MB |

The switch itself (bundled font registered, mono stack, square tokens) is
within noise. Phone-device numbers stay the ones in `dev/QT_QUICK_PLAN.md`
(1.8 s first frame on the 6T); re-measure there with `dev/phone.sh`.

Rules for the redesign:
- Every phase ends with a `measure.sh` run next to the baseline. A step that
  adds resident memory or first-frame time needs a reason in its commit.
- The glass toggle off must mean **no** `MultiEffect` / `ShaderEffectSource`
  instantiated (Loader-gated), not just hidden.
- cava on the phone reuses the desktop band maths; numpy becomes an optional
  extra (`jellytoast[visualizer]`) — without it, no cava, nothing else lost.
  That's 70 MB off the minimal install.
- Pages behind the tab bar load through `Loader`s on first visit, not at
  boot.
- Bundle audit at phase 4: list what the Flatpak / AppImage ship from Qt
  (QtMultimedia, QtDBus, QtSvg, Quick + the pruned QML set are needed;
  anything else out). Baseline 188 MB Flatpak · 189 MB AppImage · 152 MB
  Windows · 167 MB aarch64.
- Covers: one decode per tile size; the two byte-bounded caches stay; no new
  per-page caches.

## 6a. Phase 0 — status (2026-11-06)

Done on `redesign/terminal`:
- `jellytoast/look.py`: `JT_LOOK=terminal` is the switch; `font_families()`.
- Fonts: `jellytoast/assets/fonts/JetBrainsMono-{Regular,Medium,SemiBold}.ttf`
  + OFL, in `package-data`, registered by `boot_env.register_bundled_fonts()`
  from both entries when the look is on; both entries set the mono stack.
- Tokens: `SECOND` (Theme field, ui_helpers global, color_tokens entry,
  propagated); presets emit it from base0C. Radius 0 and the six-step scale
  under the look (`design_tokens`). Phone `Theme` gained `second`, `panel`,
  `line`, `radius`, `terminal`, `size*`.
- Presets: **jellytoast Autumn** (dark) + **jellytoast Paper** (light) as the
  `autumn` family, first in the dropdown.
- Kit, QML: `Panel`, `SquareButton`, `PromptBar`, `BlockMeter`,
  `TransportRow`, `StatusStrip`, `FetchBlock`, `Cava`, and `Gallery.qml`
  (`JT_GALLERY=1` loads it instead of Main).
- Kit, desktop: `jellytoast/kit.py` (`TitledPanel`, `SquareButton`,
  `PromptBar`, `BlockMeter`, `TransportRow`, `StatusStrip`, `FetchBlock`,
  `CavaBars`) and `jellytoast/gallery.py` (`JT_GALLERY=1`).
- `dev/measure.sh` (first frame + RSS per UI; `--packages`); `tests/test_look.py`.
- Verified by eye: both galleries in Autumn, Paper, Catppuccin Mocha, Gruvbox
  Light (offscreen renders).

Noticed, for phase 1:
- Catppuccin Mocha's base01 is *darker* than base00, so `panel` sinks below
  the ground there. The mapping should pick the lighter of base01 / base02
  for dark variants (and the darker for light).
- `TEXT_FAINT` at 0.4 alpha fails 4.5:1 on panels; key hints in the kit use
  `TEXT_DIM` for now. Decide whether FAINT gets lifted or dropped.

## 6b. Phase 1 — status (2026-11-06, paused here)

Done, all under `JT_LOOK=terminal`, classic untouched, `tests/test_quick_terminal.py`:
- Chrome: `PromptBar` top (back · ❯ ~/path · search · ⋮), `TerminalMini` +
  `TerminalTabs` bottom (home · section · PLAY · search · ⋯) over a frosted
  ground; search types in the prompt; Now Playing sits between the two.
- Now Playing: `TerminalNowPlaying.qml` (block layout from the mock; the
  classic grid is Loader-gated). Lyrics / queue swap the lower block.
- Library grid + list in a titled block (`albums · N`), album page's square
  action row, Home rails as blocks, square covers (`Cover.effectiveRadius`).

Then (same day): every other page in a `BlockFrame` (Songs, Genres, Radio,
Downloads, Settings, Sign-in); `PillButton`, `Chip`, `SwitchRow`,
`SheetRow`, `Sheet` square under the look (so sheets and dialogs follow
without duplicates); zero-padded track numbers; the glass twin (block fills
at 72 % with Frosted glass on, chrome on the frosted panes).

**On the 6T** (`JT_LOOK=terminal dev/phone.sh deploy --restart`,
2026-11-06): the look runs in august's own theme; first frame **1.48 s**
(baseline 1.8 s), core started at 1.84 s. 13 terminal tests + the phone
suite green (99 passed).

Deferred from phase 1: a cava feed on the phone. The desktop visualizer
decodes the stream a second time (`QtDecodeTap`), which is the wrong cost
for a phone; wait for a cheaper source (mpv's own audio data) or leave cava
to the desktop. `TrackRow` leaders also skipped: eliding titles and leaders
fight for the same width.

## 6c. Phase 2 — status (2026-11-06, started)

Done under the look: `jellytoast/terminal_chrome.py` re-lays the main
window as blocks (top bar in a frame · `nav` block with g-key hints and a
server / user fetch block · content block titled by section · `transport`
block · status strip with NOR / OFF, PLAY / PAUSE / CAST, `~/path`, server
and clock; the nav folds under 900 px). The transport bar's seek paints as
a block meter (`kit.BlockSlider`). Square corners and the mono face came
free: every desktop radius already goes through `rad()` / the tokens.
Headless desktop rig for screenshots: the session scratchpad's `desk/run.sh`
(worth moving into `dev/` as `desk_rig.sh`).

Also done: the g-key chords and `/` (app-level filter, off in text
fields / popups / other windows); the prompt line `❯ ~/section` in the
top bar's left cluster; the Now Playing page's panes as `now playing` /
`up next` blocks (`kit.wrap_in_block`, following the compact hiding).
Dialogs, the mini player and the tray menu are square through
`RADIUS_WINDOW` / `rad()` and mono through the app font, so they need no
code of their own. Measured (desktop, offscreen): widgets + look 1016 ms /
285 MB vs classic 1068 ms / 291 MB — the chrome is free.

Left for later in phase 2 (polish, not structure): an inline search field
in the prompt line; the artist page header; grid tile hover states.

## 6d. Phase 3 — status (2026-11-06, started)

Done: `jellytoast/blocks.py` — dock / hide / float for the desktop's `nav`
and `transport` blocks (float = a frameless stay-on-top `FloatingBlock`,
draggable, double-click or close to dock), block menus on right-click
(frame → that block; status strip → all blocks + Reset layout),
`settings.block_layout` persisted and restored. `TitledPanel` carries its
content in one inner widget so a block moves whole.

Also done: the Now Playing page's blocks join the host when the page
first shows (and take their saved state); presets *Everything* · *Just
music* · *Rice* in the strip menu; floats get a size grip.

Also done: *Move* in the block menu (nav left / right, transport top /
bottom, the Now Playing pair either side), persisted with the layout;
float windows resize by a corner grip; *Rice* parks the Now Playing page
and shows the library until a block docks again.

Also done: a *Blocks* submenu in the tray (show / hide, presets, reset).

Also done: the phone's Now Playing blocks (long-press a block: up next
below · above · hidden; `settings.np_blocks`).

Left in phase 3: the 12-column grid with handles (freeform placement —
the named positions cover the common arrangements until then). It can
wait for 0.3.1: everything the plan promised for *blocks* works
(dock / hide / float / move / presets, both UIs).

## 6e. Phase 4 — status (2026-11-06, started)

Done: the look is a setting (Settings → Display → Look, both UIs; `JT_LOOK`
still overrides); Spanish strings filled (`dev/update_translations.sh`);
CHANGELOG [Unreleased] carries the 0.3 notes. Full suite 4094 passed (the
two cast tests that failed in that run pass alone; they're the known
contention flakes).

Left for the cut: **which look a fresh install opens with** (august's
call: Classic default keeps every existing user's app unchanged; Terminal
default is the overhaul as announced); store / metainfo screenshots and
the README images if Terminal becomes the default (they're the classic
look today); the website restyle (its own repo, Impeccable installed
there); `dev/cut_release.sh 0.3.0`; the Catppuccin panel-elevation and
FAINT-contrast notes from phase 0.

Test round (2026-11-06, before any default / cut decision): full suite
4099 green after two fixes (phone settings menus stay inside the window;
the EQ switch test scrolls). Rig walks in the terminal look, desktop + phone:
sections, g-chords, `/` search, play, Now Playing, float / hide / presets /
reset, settings. Found and fixed: a block whose pane went off screen with
its page stayed hidden when the page came back (kit `_FollowVisibility`);
a long press on an up-next row now opens the phone's blocks sheet. The
ASCII album art engine (other session's prototype) is in as a setting.
Rig-only oddity, unverified in a real window: `SettingsDialog.show_page`
selects the nav row but the lazy page build didn't follow offscreen.

## 6f. august's notes round (2026-11-07)

From the first live look at the desktop: "more terminal". Done on both UIs:
top bar and every icon button in characters (`kit.GLYPHS`, `kit.stamp`:
one path for icon-or-glyph, so a theme change re-stamps the same way);
`SquareButton` as `[ > play ]`; meters as `xxxx>····` (`kit.paint_char_meter`,
`BlockMeter.qml`); block labels off (`TitledPanel("")`, `Panel.titled`) —
home rails keep theirs; the desktop status strip is gone (the prompt notes
`g…` / `off`; the blocks menu is the top frame's right-click and the tray).
Now Playing on the desktop is four modules in splitters (`_hsplit` art+info |
`_vsplit` up next / lyrics / cava), registered with the block host with
`right` / `left` positions; splitter sizes persist as `_split:<key>` in the
block layout; `kit.CavaView` runs the FFT engine only while shown; the art
grows with its block, square and flat. Lyrics / visualizer toggles are off
under the look (they're blocks).

The mini player follows (glyph buttons, a character meter, a square body).
Left: the `[ ]` buttons on the desktop settings dialog; a drag-handle look
for the splitters (they're invisible 8 px gaps now).

**Joined blocks (august, 2026-11-07: "kind of unique to jellytoast").** No
floating gaps on the desktop: the docked blocks touch, run to the window
edges, and neighbours share one 1 px light line (`TitledPanel.setJoined`: each
draws right + bottom, plus left + top only at the window edge). The Now Playing
splitters have zero-width handles, and Qt keeps a small grab area. Popped-out
blocks keep a whole outline.

**Then: 0.3.0.**

## 6g. Settings in the terminal look (2026-11-08)

`jellytoast/settings_terminal.py` re-dresses each page after it builds (Classic
untouched): every section header opens a `SectionBox`, and the page is one
panel cut into sections (august's call) — no gaps, each section draws only the
divider under it (carried across the scrollbar gutter), the title just inside,
centred — buttons read `[ sign out ]`, sliders and the EQ draw in characters,
inner headers become quiet lowercase labels, notices are outlined boxes. The
dialog itself is joined blocks (title bar / numbered sidebar / pages, one
line between); 1–9 jump to a page. Headers are found by `mark_header()`.
Cut the same day: the hidden per-token Colors page, the hidden Last.fm UI
(backend kept), and the read-only Hotkeys → Media keys rows.

## 6h. Default look + Impeccable pass (2026-11-08)

Terminal is the default look (`look.DEFAULT`); Classic stays an option in
Settings → Display → Look and on the phone. A profile that never picked a
look gets Terminal, including upgrades from 0.2.x; an explicit Classic pick
is kept. The transport words (`rnd |< > >| rpt zz`) stay as they are.
Impeccable pass decisions: all lowercase for the look's own words, square
everywhere (portraits too), settings buttons left, song-list headings, mini
player painted as a block, one dialog frame (`kit.paint_block_window`).
Not converted yet: the smart playlist editor and the alternate-URLs window.

## 6i. Phone round + performance (2026-11-11)

august's phone notes, done and on the 6T: mini player no longer taps
through; Settings → Quit jellytoast; the section menu (centred, current
page highlighted); Settings sizes and centred buttons; the A–Z rail in
characters; a bottom bar of four joined boxes (back / home · section ·
search · ⋯, config inside ⋯) replacing the top bar; Now Playing rebuilt —
cover on top edge to edge, a visualizer box with [lyr] / [vis], info + seek
with the times beside it, the transport, all boxes the same height and
joined; q ↔ art for the queue; cast / sleep / lyrics in ⋯; dialogs that
read (AppDialog / AppField). Rule kept: boxes always touch, no floating.

Performance, measured on the 6T (details: `docs/redesign/PERFORMANCE.md`):
Now Playing 84% → 38.6% of a core at 60 fps (was 50 fps), scrolling the
album grid ~200% → 85.5%, private memory 414 → 319 MB (363 MB on Vulkan).
The 60 fps visualizer is one GPU shader; software-renderer fallbacks for it
and frost; auto renderer = Vulkan on phones with a hardware driver (only the
6T tested). Dev loop: QML live reload, `dev/qshots.py`, `dev/phone.sh
watch` / `lastshot` / profiling.

## 7. Left before 0.3.0

The branch stays local until this is done; then push and ship **0.3.0**.

**Terminal-look tuning (next — august's notes keep coming)**
- [ ] Keep going through the phone notes with live reload
      (`dev/phone.sh watch`); landscape Now Playing and the queue / lyrics
      surfaces haven't had a pass since the rebuild.
- [ ] Desktop: the smart playlist editor and the alternate-URLs window are
      still in the old style.
- [x] (2026-12-22, every page, upright and sideways, beside 0.2.5)
      Classic look on the phone after today's changes (the bottom bar and
      the new Now Playing are terminal-only — check Classic still holds).
- [ ] Paper light twin fine-tune (from §7 Open).

**Cleanup**
- [ ] Drop the unused `np_blocks` setting / `prefs.npBlocks` (Now Playing's
      old block arrangement).
- [ ] Decide on `JT_LOOK` (still a dev switch in `look.py`; tests pin it).
- [ ] `dev/usb-port/` is untracked — keep (commit) or delete.
- [x] `jellytoast/inspo/` out of the tree (untracked + gitignored now).

**Ship steps (Phase 4)**
- [ ] Parity check: every page, both UIs, light + dark, frost on / off,
      software renderer (`dev/quick_rig.sh start --software`).
- [x] (2026-12-22: 1,119 of 1,119) New strings → Spanish (`dev/update_translations.sh`): today added
      e.g. "Quit jellytoast", the frost-needs-a-GPU line, the visualizer's
      needs-numpy line, [lyr] / [vis].
- [ ] Packaging carries the shader: `qml/shaders/*.qsb` is in package data
      — confirm the AUR / Alpine / Flatpak builds ship it (the phone UI
      shows no bars without it on a GPU).
- [ ] Vulkan default: try on a second Mesa GPU if one's at hand; the
      step-down to OpenGL / software is the safety net.
- [ ] numpy: the AUR package lists `python-numpy` as optional — the phone
      visualizer needs it (consider a hard dependency for the phone).
- [ ] Store screenshots (MS Store, MAS, metainfo); website restyle (the
      website repo); version bump. (CHANGELOG: rewritten 2026-12-22.)

**Performance, if it still feels slow** (ranked in PERFORMANCE.md)
- [ ] How tiles ask for covers (`Covers.request`, ~14% of the UI thread
      while scrolling); one merged cover cache; image derive / rounding off
      the UI thread; lighter list delegates (`reuseItems`, Loaders);
      `QueueModel` incremental instead of full resets.

## 7b. Open questions

- Prompt-line commands (`play voyager`, `cast kitchen`) — parked.
- Which pages get cava besides Now Playing.
- Floating blocks on the phone (no: show / hide + reorder only, for now).

## 8. Done means

Both UIs on the new kit in every preset, Classic still selectable, glass
toggle works on both, blocks dock / hide / float on desktop with layouts that
persist, gallery and page screenshots
green in the rig, phone numbers at or under the 2026-11-06 baseline, and
august has used it on the desktop and the 6T for a few days.
