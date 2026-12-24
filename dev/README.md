# dev/ — tools, briefs, and QA history

Everything here supports development and release; nothing ships. Three kinds
of file live side by side — this index says which is which, so the living
tools stay findable as the QA history accumulates. Paths are stable on
purpose (memory notes, issues, and PRs link into them); prefer adding to this
index over renaming/moving.

## Active tools (run these)

| File | Purpose |
|---|---|
| `cut_release.sh` | **The release ritual.** `dev/cut_release.sh X.Y.Z --push` stamps every manifest, snips the CHANGELOG, tags, pushes → draft release + MAS auto-submit. Idempotent metainfo stamping (safe on pre-stamped trees). |
| `run.sh` / `install.sh` / `install_doctor.py` / `create_desktop_entry.sh` | Local dev setup: run from checkout, system install, install verifier, desktop shortcut. |
| `smoke_test.py` | Headless end-to-end smoke against a live server (auth, search, stream, covers). Run by `qa_harness.py` and CI-adjacent checks. |
| `look_shots.py` | Photographs the built app's pages on GitHub's Windows and macOS machines (release.yml, a manual run with `look_shots`). Signs in to the public Navidrome demo; needs a throwaway profile. |
| `qa_harness.py` | Screenshot-gallery QA driver: sweeps every surface (dark+light, window states, mini player, dialogs) via the test bridge using REAL compositor capture (`spectacle`/PowerShell — never `win.grab()`, it's blur-blind). |
| `headless/sitecustomize.py` | Put `dev/headless` on `PYTHONPATH` for an offscreen app run — fakes a system tray so boot doesn't block on the modal "No system tray" warning. Full isolated-run recipe in `PLASMA_MOBILE_PLAN.md`. |
| `jt_ctl.py` / `jt_drive.py` | Test-bridge clients (app launched with `JT_TEST_BRIDGE=1`): one-shot CLI / reusable scenario library. `TMPDIR=/tmp` on both ends is load-bearing on Linux. |
| `quick_rig.sh` / `qctl.py` | **Qt Quick front end rig.** `dev/quick_rig.sh start [--window]` runs `JT_UI=quick` in the background — silent (mpv null output, real-time), no play reports to the server, on a *copy* of your profile. `dev/qctl.py state / tree / tap TARGET / swipe up / drag / key esc / shot / fake-np / js / py`. Same `Rig` drives pytest (`tests/quick_support.py`: fake library + `quick` fixture). See `dev/QT_QUICK_PLAN.md` → Rig. |
| QML live reload | `JT_QML_RELOAD=1` (the rig and the phone dev build have it on): saving a `.qml` file under `jellytoast/quick/qml` rebuilds the window in ~0.3 s — same section, Now Playing still open, playback untouched. A broken file keeps the old window and logs the error. `dev/qctl.py reload` forces one. Python changes still need a restart. |
| `qshots.py` | **Named screens in one go.** `dev/qshots.py` (every scene) or `dev/qshots.py np nav settings` → one contact sheet from the running rig; `--label before` / `--compare before after` for side by side; `--list` for the scenes. |
| `phone.sh watch` / `lastshot` | `dev/phone.sh watch` syncs the checkout to the phone on every save; its dev build live-reloads QML (no Quit / reopen). `dev/phone.sh lastshot` fetches the newest screenshot taken on the phone. |
| `gen_stress_library.py` | Generates a Skope-scale synthetic library (5,200 albums / 72.8k tracks / unique mixed-size covers, ~1.7 GB) for any Navidrome. Built for #cover-stall; reusable for all large-library work. |
| `repro_cover_stall.py` | Drives the REAL provider + image loader + connectivity tracker against a live (throttled) server — the harness that reproduced and then verified the #cover-stall fix. Pair with `gen_stress_library.py`. |
| `stress_large_library.py` | In-process large-grid stress with a FAKE QNAM (gate/no-stall/no-wipe invariants). Faster than `repro_cover_stall.py` but blind to real-server behavior — use both. |
| `update_translations.sh` | i18n catalog refresh (#232): `pyside6-lupdate` sweeps `jellytoast/*.py` for `tr()` strings into `jellytoast/i18n/*.ts`, `pyside6-lrelease` compiles the shipped `.qm`. Pass a language code (`dev/update_translations.sh fr`) to bootstrap a new catalog. Commit both `.ts` and `.qm`. |
| `mas_submit.py` | App Store Connect auto-submit (ops#2): waits for build processing, creates the version (AFTER_APPROVAL), sets What's-New, submits for review. Called by the `mas-submit` job. |
| `store_whats_new.py` / `store_patch_release_notes.py` | Store "What's new" extraction from the CHANGELOG (titles-only voice) + MS Store submission patching. Called by `msstore.yml` / `mas_submit.py`. |

## Living mission briefs (hand to a Claude session on the target machine)

Self-contained instructions for autonomous QA runs on other hardware — the
pattern: `git pull`, open Claude Code at the repo root, say
*"Read dev/<BRIEF>.md and execute it."*

| File | Target |
|---|---|
| `QA_SESSION_COMMON.md` | Shared bridge idioms + house rules every brief builds on. |
| `QA_SESSION_PLASMA.md` / `QA_SESSION_UBUNTU.md` / `QA_SESSION_WINDOWS.md` | Per-platform QA sessions (0.1.x era; still the base pattern). |
| `QA_0.2.0_UNIVERSAL.md` | The 0.2.0 artifact-QA program: installer + wheel matrix on Mac & Windows (PR #228's walkthrough). |
| `QA_STEAMDECK_FLATPAK.md` | The Deck flatpak leg (PR #231's matrix). |
| `QA_STEAMDECK_BLUR.md` | Deck blur diagnosis (#229) + the opaque-blur follow-up — **resolved**, kept for the methodology (complementary-wallpaper trap, red/green control test). |
| `QA_PICKUP.md` | Known QA-infra gaps to pick up (e.g. Windows capture foreground race). |
| `PLASMA_MOBILE_PLAN.md` | Plasma Mobile support: audit findings + the phased checklist (quick fixes → fit the screen → touch → polish). |

## Historical findings (archived)

The one-off QA reports (0.1.x and 0.2.0 platform findings, the 0.1.7 macOS
session brief) and their screenshot evidence moved to the private ops repo,
`jellytoast-ops/docs/qa-archive/`, on 2026-10-20 — read-only evidence that
was cluttering the public repo. The git history here still has them.

