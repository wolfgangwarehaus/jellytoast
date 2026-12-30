"""Links that open something in jellytoast: ``jellytoast://album/<id>``
(also ``artist`` and ``playlist``), the id being the server's. Another app, a
web page or a home dashboard can use them. ``jellytoast://player`` opens the
player on what is on now.

A link only shows the item. It never plays, so no page can start music. A
program on this machine can: ``jellytoast --play-on "Kitchen" LINK`` plays it
on that cast device and opens the player (with ``--background``: no window;
the phone UI only).

Qt-free: the light launcher (``jellytoast.launch``) reads them too."""

from __future__ import annotations

import re

SCHEME = "jellytoast"
KINDS = ("album", "artist", "playlist")
_LINK = re.compile(rf"{SCHEME}:/{{0,2}}({'|'.join(KINDS)})/([A-Za-z0-9_-]{{1,64}})/?\Z")


PLAYER = "player"
_PLAYER_LINK = re.compile(rf"{SCHEME}:/{{0,2}}{PLAYER}/?\Z")


def parse(text: str) -> "tuple[str, str] | None":
    """``(kind, id)`` of a link (``("player", "")`` for the player's), or None
    for anything else."""
    text = (text or "").strip()
    if _PLAYER_LINK.match(text):
        return (PLAYER, "")
    found = _LINK.match(text)
    return (found[1], found[2]) if found else None


def in_args(argv) -> str:
    """The first valid link among a launch's arguments ("" if none)."""
    return next((a.strip() for a in argv[1:] if parse(a)), "")


PLAY_ON = "--play-on"


def play_on(argv) -> str:
    """The speaker a launch wants its link played on: ``--play-on NAME LINK``
    ("" without one, or without a link). An option, not part of the link: the
    link handler passes one address and nothing else, so no page can ask."""
    link = parse(in_args(argv))
    if not link or link[0] == PLAYER or PLAY_ON not in argv[1:-1]:
        return ""
    name = argv[argv.index(PLAY_ON, 1) + 1].strip()
    return "" if parse(name) or name.startswith("--") else speaker(name)


def speaker(name: str) -> str:
    """A speaker's name as it may travel in a launch message, else ""."""
    name = (name or "").strip()
    return name if name.isprintable() and len(name) <= 100 else ""
