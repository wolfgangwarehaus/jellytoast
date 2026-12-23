#!/usr/bin/env python3
"""Photograph the built app's main pages: how a release looks on a system
nobody here has a screen for.

The "look-shots" job of release.yml runs it on GitHub's Windows and Mac
machines against the frozen app (a manual run with `look_shots` ticked):

    python dev/look_shots.py --out shots --app dist/jellytoast/jellytoast.exe

It starts the app silently with the test bridge, signs in to the public
Navidrome demo (the sign-in page's own "Try a demo"), walks the pages and
saves two pictures of each: `*-screen.png`, the real screen, and
`*-window.png`, the window as Qt drew it.

It signs in and changes settings, so it wants a throwaway profile: it runs in
CI, or on Linux with `--home DIR` (an empty directory for everything the app
writes). For your own running app use dev/qa_harness.py.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
os.environ["JT_BRIDGE_SOCKET"] = "jt-look-shots"

from dev.jt_drive import Bridge, BridgeError  # noqa: E402
from dev.qa_harness import capture, detect_capture, raise_window, set_theme  # noqa: E402

ALBUMS = "len(win.album_grid._model._items) > 0"
# The demo is slow with the whole song list and the genres: up to 30 s.
PAGES = [
    ("albums", 'win._show_native_music_grid("album")', ALBUMS),
    ("artists", 'win._show_native_music_grid("artist")', "len(win.artist_grid._model._items) > 0"),
    ("songs", "win._show_songs_view()", "len(win.songs_view._model.items()) > 0"),
    ("genres", "win._show_genres_view()", "False"),
    ("search", "win._show_search_view()"),
    ("radio", "win._show_radio_view()"),
    ("now-playing", "win._show_now_playing()"),
]
# A Mac checks every library of a freshly unpacked app on its first start.
START_SECONDS = 240
MAC_WINDOW = (
    "(lambda w: {'see-through bar': bool(w.titlebarAppearsTransparent()), "
    "'full-size content': bool(w.styleMask() & (1 << 15)), 'opaque': bool(w.isOpaque()), "
    "'ground': str(w.backgroundColor()), 'page starts at': win.centralWidget().y()})"
    "(__import__('jellytoast.macos_window', fromlist=['x']).ns_window(win))"
)
LATER = "__import__('PySide6.QtCore', fromlist=['x']).QTimer.singleShot(0, lambda: {})"
PROVIDER = "__import__('jellytoast.providers', fromlist=['x']).get_provider()"


class Shots:
    def __init__(self, args):
        self.args = args
        self.out = os.path.abspath(args.out)
        os.makedirs(self.out, exist_ok=True)
        self.screen = None if args.no_screen else detect_capture(None)[1]
        self.n = 0
        self.failed: list[str] = []
        self.b = Bridge()
        self.proc: subprocess.Popen | None = None

    def start(self) -> None:
        # Boot timing + INFO: app.log then says how far a slow start got.
        env = {
            **os.environ, "JT_TEST_BRIDGE": "1", "JT_AUDIO_NULL": "1",
            "JT_BOOT_TIMING": "1", "JT_LOG_LEVEL": "INFO",
        }
        if self.args.home:
            home = os.path.abspath(self.args.home)
            for var, sub in (("XDG_CONFIG_HOME", "cfg"), ("XDG_CACHE_HOME", "cache"), ("XDG_DATA_HOME", "data")):
                env[var] = os.path.join(home, sub)
            env["PYTHON_KEYRING_BACKEND"] = "keyring.backends.null.Keyring"
            env["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/nonexistent"
            env["JT_INSTANCE_KEY"] = "jt-look-shots"
        cmd = [self.args.app] if self.args.app else [sys.executable, "-m", "jellytoast"]
        with open(os.path.join(self.out, "app.log"), "wb") as log:
            self.proc = subprocess.Popen(cmd, cwd=_ROOT, env=env, stdout=log, stderr=log)
        began = time.time()
        while time.time() - began < START_SECONDS:
            if self.proc.poll() is not None:
                raise SystemExit(f"the app exited early (rc={self.proc.returncode})")
            try:
                if self.b.try_e("win.isVisible()") == (True, True):
                    print(f"window up after {time.time() - began:.0f} s", flush=True)
                    return
            except BridgeError:
                pass
            time.sleep(1)
        self.explain_no_window()
        raise SystemExit(f"the app never showed its window ({START_SECONDS} s)")

    def explain_no_window(self) -> None:
        """What was on the screen, and on a Mac where the app was stuck."""
        if self.screen is not None:
            capture(self.screen, os.path.join(self.out, "no-window-screen.png"))
        if sys.platform == "darwin" and self.proc is not None:
            out = os.path.join(self.out, "no-window-stack.txt")
            subprocess.run(["sample", str(self.proc.pid), "3", "-file", out], timeout=60, check=False)

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(20)

    def wait(self, expr: str, seconds: float) -> bool:
        end = time.time() + seconds
        while time.time() < end:
            if self.b.try_e(expr) == (True, True):
                return True
            time.sleep(0.5)
        return False

    def shot(self, name: str, *, target: str = "win") -> None:
        self.n += 1
        base = os.path.join(self.out, f"{self.n:02d}-{name}")
        got = []
        if self.screen is not None and capture(self.screen, base + "-screen.png"):
            got.append("screen")
        ok, saved = self.b.try_e(f"{target}.grab().save({(base + '-window.png')!r})")
        if ok and saved:
            got.append("window")
        if not got:
            self.failed.append(name)
        print(f"  {self.n:02d} {name}: {', '.join(got) or 'NOTHING'}", flush=True)

    def page(self, name: str, code: str, ready: str = "", settle: float = 3.0) -> None:
        try:
            self.b.x(code)
            if ready:
                self.wait(ready, 30)
            time.sleep(settle)
            raise_window(self.b)
            time.sleep(0.4)
            self.shot(name)
        except BridgeError as e:
            self.failed.append(name)
            print(f"  !! {name}: {e}", flush=True)

    def sign_in(self) -> None:
        """The demos are shared servers and sometimes too slow to answer:
        try Navidrome's twice, then Jellyfin's."""
        for index, kind in ((1, "navidrome"), (1, "navidrome"), (0, "jellyfin")):
            self.b.x(f"win.login_view._kind_combo.setCurrentIndex({index})")
            self.b.x(LATER.format("win.login_view._try_demo()"))
            time.sleep(1)
            self.wait("not win.login_view._submitting", 60)
            # Only a finished sign-in leaves the sign-in page.
            if self.wait("not win.login_view.isVisible()", 10):
                print(f"signed in to the {kind} demo", flush=True)
                return
            print(f"{kind} demo:", self.b.try_e("win.login_view._error_label.text()")[1], flush=True)
        self.shot("sign-in-failed")
        raise SystemExit("could not sign in to a demo server")

    def mac_window(self, when: str) -> None:
        """Whether the Mac title bar is still ours (macos_window.py)."""
        if sys.platform == "darwin":
            print(f"window {when}:", self.b.try_e(MAC_WINDOW), flush=True)

    def walk(self) -> None:
        b = self.b
        print("facts:", b.try_e(
            "{'look': __import__('jellytoast.look', fromlist=['x']).name(), "
            "'font': QApplication.instance().font().family(), 'platform': QApplication.instance().platformName(), "
            "'ratio': win.devicePixelRatioF(), 'screen': [win.screen().size().width(), win.screen().size().height()]}"
        ), flush=True)
        self.mac_window("at the start")
        time.sleep(2)
        self.shot("sign-in")
        self.sign_in()
        time.sleep(8)
        self.shot("first-page")
        for page in PAGES[:-1]:
            self.page(*page)
        try:
            b.x(
                "_a = win.album_grid._model._items[0]; _t = " + PROVIDER + ".get_album_tracks(_a['Id']); "
                "_c = __import__('jellytoast.player_state', fromlist=['x']); "
                "bus.queue_play_now.emit(_t, 0, _c.QueueContext(kind=_c.QueueKind.ALBUM, "
                "source_id=_a['Id'], source_label=_a.get('Name', '')))"
            )
            time.sleep(6)
        except BridgeError as e:
            self.failed.append("play")
            print("  !! play:", e, flush=True)
        self.page(*PAGES[-1])
        for w, h, name in ((900, 620, "small-albums"), (1280, 800, "albums-again")):
            b.x(f"win.showNormal(); win.resize({w}, {h})")
            self.page(name, PAGES[0][1], settle=2)
        self.page("full-screen", "win.showFullScreen()")
        b.x("win.showNormal()")
        time.sleep(2)
        self.mac_window("after full screen")
        set_theme(b, "light:opaque")
        self.page("light-albums", PAGES[0][1])
        self.page("light-now-playing", PAGES[-1][1])
        set_theme(b, "dark:opaque")
        time.sleep(1)
        b.x("mini.show(); mini.raise_()")
        time.sleep(1.5)
        self.shot("mini-player", target="mini")
        b.x("mini.hide()")
        # A modal loop: open it later, so the bridge answers first.
        b.x(LATER.format("win._open_settings()"))
        time.sleep(3)
        self.shot("settings", target="win._settings_dlg")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--app", help="the built app (default: this checkout)")
    ap.add_argument("--home", help="Linux: an empty directory for the app's own files")
    ap.add_argument("--no-screen", action="store_true", help="only the window pictures")
    args = ap.parse_args()
    if not os.environ.get("CI") and not (args.home and sys.platform.startswith("linux")):
        ap.error("this signs in and changes settings: run it in CI, or on Linux with --home DIR")
    s = Shots(args)
    try:
        s.start()
        s.walk()
    finally:
        s.stop()
    print("failed:", ", ".join(s.failed) or "nothing")
    return 1 if s.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
