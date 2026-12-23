#!/usr/bin/env python3
"""Named screens of the phone UI, shot in one go — for look tweaks.

    dev/qshots.py                          every scene → one contact sheet
    dev/qshots.py np nav settings          just these (prefix match: "settings"
                                           takes settings-top and settings-bottom)
    dev/qshots.py --label before …         shots under a name (default: HHMMSS)
    dev/qshots.py --compare before after   the two runs side by side, per scene
    dev/qshots.py --fake …                 fill the player instead of playing an
                                           album (on the phone: no audio at all)
    dev/qshots.py --list                   the scenes

Drives the running rig (dev/quick_rig.sh start) over its bridge; prints the
contact sheet's path. Shots land in $JT_RIG_DIR/shots/<label>/. The rig is
silent, so the "now playing" scenes play the first album for real (no sound,
no play reports) to get its cover and queue.

With QML live reload on (the rig has it), the loop is: save a .qml file →
dev/qshots.py <scene> → look.
"""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qctl  # noqa: E402  (sets the rig's socket / TMPDIR)
from jt_ctl import call  # noqa: E402

SHOTS = os.path.join(qctl.RIG, "shots")


def q(*argv: str):
    op, code = qctl._code(list(argv))
    resp = call(op, code)
    if not resp.get("ok"):
        raise RuntimeError(f"{' '.join(argv)}: {resp.get('error', resp)}")
    return resp.get("result")


def js(expr: str):
    return q("js", expr)


def idle(extra: float = 0.4):
    try:
        q("idle")
    except RuntimeError:
        pass
    time.sleep(extra)


def reset(section: str = "album"):
    """Back to a section's top: sheets, menus and Now Playing closed."""
    # (Not Esc: at a first page the phone look opens its sidebar with it.)
    js("win.openPopups.slice().forEach(p => p.close())")
    idle(0.3)
    js("nowPlaying.close()")
    js(f"win.showSection('{section}')")
    idle(0.8)


FAKE = False  # --fake: Now Playing filled in, nothing plays


def ensure_playing():
    if FAKE:  # the first album's cover
        q("exec", "a = albums.get(0) or {}\n"
                  "rig.fake_now_playing('La Femme d\u2019argent', 'Air', 'Moon Safari',"
                  " album_id=a.get('id', ''), duration_ms=428000, position_ms=161000, playing=False)")
        return
    if js("player.hasTrack") and js("player.cover") != "":
        return
    reset("album")
    q("tap", "100,200")  # the first album
    idle(1.5)
    q("tap", "termPlayAll")
    time.sleep(3)
    js("stack.pop()")
    idle()


def places():
    """The sections: the phone look's sidebar opens on Back at a first page."""
    if js("theme.phone"):
        js("win.backKey()")
    else:
        q("tap", "promptPath")
    idle(0.6)


def first_tile():
    # clear of the phone look's header, which lies over the page
    q("tap", "100,200")
    idle(1.5)


def hold_rail(frac: float = 0.45):
    q("exec", f"""
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt, QPoint, QPointF
r = rig.find("azRail", visible=False)
p = r.mapToScene(QPointF(r.width() / 2 + 6, r.height() * {frac}))
QTest.mousePress(rig.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(p.x()), int(p.y())))
""")


def release_rail(frac: float = 0.45):
    q("exec", f"""
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt, QPoint, QPointF
r = rig.find("azRail", visible=False)
p = r.mapToScene(QPointF(r.width() / 2 + 6, r.height() * {frac}))
QTest.mouseRelease(rig.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(p.x()), int(p.y())))
""")


def settings_scroll(where: str):
    js("stack.push(settingsPage)")
    idle(0.8)
    if where != "top":
        js("var f = stack.currentItem.children.find(c => c.objectName === 'settingsFlick');"
           f" f.contentY = (f.contentHeight - f.height) * {1 if where == 'bottom' else 0.5}")
        idle()


def open_np():
    ensure_playing()
    reset("album")
    js("nowPlaying.open()")
    time.sleep(0.6)
    idle()


# name → (what it shows, how to get there). Each starts from reset().
SCENES = {
    "home": ("Home", lambda: reset("home")),
    "albums": ("Albums grid", lambda: reset("album")),
    "artists": ("Artists list", lambda: reset("artist")),
    "playlists": ("Playlists", lambda: reset("playlist")),
    "songs": ("Songs", lambda: reset("song")),
    "genres": ("Genres", lambda: reset("genre")),
    "favorites": ("Favorites", lambda: reset("favorite")),
    "radio": ("Radio", lambda: reset("radio")),
    "downloads": ("Downloads", lambda: reset("download")),
    "album": ("An album page", lambda: (reset("album"), first_tile())),
    "artist": ("An artist page", lambda: (reset("artist"), first_tile())),
    "search": ("Search results", lambda: (reset("album"), q("tap", "termSearch"), q("type", "the"), time.sleep(2), idle())),
    "nav": ("Section menu / sidebar", lambda: (reset("album"), places())),
    "options": ("⋯ on a library page", lambda: (reset("album"), q("tap", "termMore"), idle(0.6))),
    "item-menu": ("Long-press menu", lambda: (reset("album"), q("long", "100,200"), idle(0.6))),
    "settings-top": ("Settings, top", lambda: (reset("album"), settings_scroll("top"))),
    "settings-middle": ("Settings, middle", lambda: (reset("album"), settings_scroll("middle"))),
    "settings-bottom": ("Settings, bottom", lambda: (reset("album"), settings_scroll("bottom"))),
    "signout": ("Sign-out dialog", lambda: (reset("album"), settings_scroll("top"), q("tap", "signOutButton"), idle(0.6))),
    "add-station": ("Add-station dialog", lambda: (reset("radio"), q("tap", "addStation"), idle(0.6))),
    "mini": ("Mini player over a page", lambda: (ensure_playing(), reset("album"))),
    "np": ("Now Playing", open_np),
    "np-queue": ("Now Playing, queue", lambda: (open_np(), q("tap", "termNpQueue"), idle())),
    "np-lyrics": ("Now Playing, lyrics", lambda: (open_np(), q("tap", "termNpLyr"), idle(1.0))),
    "np-menu": ("Now Playing ⋯", lambda: (open_np(), q("tap", "termMore"), idle(0.6))),
    "sleep": ("Sleep timer", lambda: (open_np(), js("nowPlaying.openSleep()"), idle(0.6))),
    "cast": ("Play on…", lambda: (reset("album"), js("castSheet.open()"), idle(1.0))),
    "choice": ("A setting's choices", lambda: (reset("album"), settings_scroll("top"), q("tap", "lookRow"), idle(0.6))),
    "popular": ("Popular stations", lambda: (reset("radio"), q("tap", "browsePopular"), idle(0.6))),
    "to-playlist": ("Add to playlist", lambda: (reset("album"), js("addToPlaylistSheet.show({kind: 'album', id: 'x', name: 'x'})"), idle(1.0))),
    "delete-playlist": ("Delete a playlist?", lambda: (reset("playlist"), js("playlistDialogs.confirmDelete({id: 'x', name: 'Road trip'})"), idle(0.6))),
    "rename-playlist": ("Rename a playlist", lambda: (reset("playlist"), js("playlistDialogs.rename({id: 'x', name: 'Road trip'})"), idle(0.6))),
    "toast": ("A toast", lambda: (ensure_playing(), reset("album"), js("toast.show('Added to queue')"), time.sleep(0.4))),
    "az": ("A–Z rail held", lambda: (reset("artist"), hold_rail(), time.sleep(1.2))),
}
AFTER = {"az": release_rail}  # undo a held press after the shot


def pick(names: list[str]) -> list[str]:
    if not names:
        return list(SCENES)
    out = []
    for n in names:
        hits = [s for s in SCENES if s == n] or [s for s in SCENES if s.startswith(n)]
        if not hits:
            raise SystemExit(f"no scene {n!r} — dev/qshots.py --list")
        out += [h for h in hits if h not in out]
    return out


def sheet(path: str, cells: list[tuple[str, str | None]], cols: int) -> str:
    """cells: (caption, png or None). Phone-size shots at half size."""
    from PIL import Image, ImageDraw

    ims = []
    for cap, f in cells:
        im = Image.open(f).convert("RGB") if f and os.path.exists(f) else None
        ims.append((cap, im))
    w = max((im.width for _, im in ims if im), default=402)
    h = max((im.height for _, im in ims if im), default=874)
    scale = 0.5 if w > 300 else 1.0
    cw, ch = int(w * scale), int(h * scale)
    cols = max(1, min(cols, len(ims)))
    rows = (len(ims) + cols - 1) // cols
    out = Image.new("RGB", (cols * (cw + 8) + 8, rows * (ch + 26) + 8), (245, 245, 245))
    d = ImageDraw.Draw(out)
    for i, (cap, im) in enumerate(ims):
        x = 8 + (i % cols) * (cw + 8)
        y = 8 + (i // cols) * (ch + 26)
        d.text((x, y + 4), cap, fill=(20, 20, 20))
        if im:
            out.paste(im.resize((cw, ch)), (x, y + 20))
        else:
            d.rectangle((x, y + 20, x + cw, y + 20 + ch), outline=(200, 0, 0))
            d.text((x + 8, y + 30), "(no shot)", fill=(200, 0, 0))
    out.save(path)
    return path


def main(argv: list[str]) -> int:
    if argv and argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if argv and argv[0] == "--list":
        for k, (desc, _) in SCENES.items():
            print(f"  {k:<16} {desc}")
        return 0
    if argv and argv[0] == "--compare":
        if len(argv) < 3:
            raise SystemExit("--compare BEFORE AFTER")
        a, b = (os.path.join(SHOTS, x) for x in argv[1:3])
        names = sorted({f[:-4] for d in (a, b) if os.path.isdir(d) for f in os.listdir(d) if f.endswith(".png")})
        cells = []
        for n in names:
            cells += [(f"{n} · {argv[1]}", os.path.join(a, n + ".png")), (f"{n} · {argv[2]}", os.path.join(b, n + ".png"))]
        print(sheet(os.path.join(SHOTS, f"compare-{argv[1]}-{argv[2]}.png"), cells, cols=4))
        return 0
    global FAKE
    if "--fake" in argv:
        FAKE = True
        argv = [a for a in argv if a != "--fake"]
    label = time.strftime("%H%M%S")
    if "--label" in argv:
        i = argv.index("--label")
        label = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    names = pick(argv)
    out = os.path.join(SHOTS, label)
    os.makedirs(out, exist_ok=True)
    js("theme.terminal")  # fail fast if the rig isn't up
    cells = []
    for n in names:
        desc, go = SCENES[n]
        path = os.path.join(out, n + ".png")
        try:
            go()
            q("shot", path)
            print(f"  {n:<16} ok", file=sys.stderr)
        except Exception as e:  # keep going: one broken scene shouldn't sink the run
            print(f"  {n:<16} FAILED: {e}", file=sys.stderr)
            path = None
        finally:
            if n in AFTER:
                try:
                    AFTER[n]()
                except Exception:
                    pass
        cells.append((n, path))
    try:
        reset("album")
    except Exception:
        pass
    print(sheet(os.path.join(SHOTS, label + ".png"), cells, cols=4 if len(cells) > 2 else len(cells)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
