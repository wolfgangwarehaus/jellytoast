"""Links that open something in jellytoast: ``jellytoast://album/<id>``
(also ``artist`` and ``playlist``), the id being the server's. Another app, a
web page or a home dashboard can use them.

A link only shows the item. It never plays, so no page can start music.

Qt-free: the light launcher (``jellytoast.launch``) reads them too."""

from __future__ import annotations

import re

SCHEME = "jellytoast"
KINDS = ("album", "artist", "playlist")
_LINK = re.compile(rf"{SCHEME}:/{{0,2}}({'|'.join(KINDS)})/([A-Za-z0-9_-]{{1,64}})/?\Z")


def parse(text: str) -> "tuple[str, str] | None":
    """``(kind, id)`` of a link, or None for anything else."""
    found = _LINK.match((text or "").strip())
    return (found[1], found[2]) if found else None


def in_args(argv) -> str:
    """The first valid link among a launch's arguments ("" if none)."""
    return next((a.strip() for a in argv[1:] if parse(a)), "")
