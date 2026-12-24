"""Which copy of a library the Mac app keeps when two share a name.

libmpv brings Homebrew's FFmpeg; Qt Multimedia brings its own, smaller one.
Every library in the app is looked up in one folder by its bare name, so only
one ``libavcodec.63.dylib`` can win there, and PyInstaller picks Qt's (it links
the name to ``PySide6/Qt/lib``). That went unnoticed while the names or the
versions agreed. Homebrew's FFmpeg 9.1 next to Qt's 9.0 is where it broke:
libavfilter wants functions 9.0 doesn't have, libmpv can't load, and the app
stops at "jellytoast requires libmpv".

Used by jellytoast.spec; kept apart so it can be tested off a Mac.
"""

from __future__ import annotations

import os

_SYSTEM = ("/usr/lib/", "/System/")


def closure(roots, get_imports) -> dict[str, str]:
    """``{file name: path}`` of every library the roots load, themselves
    included; macOS's own are left out. ``get_imports(path)`` yields
    ``(name, resolved path or None)``, as PyInstaller's does."""
    found: dict[str, str] = {}
    todo = [str(r) for r in roots]
    while todo:
        path = todo.pop()
        name = os.path.basename(path)
        if name in found:
            continue
        found[name] = path
        todo += [
            str(dep) for _name, dep in get_imports(path)
            if dep and not str(dep).startswith(_SYSTEM)
        ]
    return found


def keep_libmpv_libs(binaries, datas, roots, get_imports):
    """``(binaries, datas, names)``: the build's two lists with libmpv's own
    copy of every library whose name was linked to somebody else's, and those
    names. PyInstaller files the links under ``datas``. The other copy goes:
    nothing in the app would load it any more. Qt's plugin then uses
    Homebrew's FFmpeg, which is the same major version."""
    own = closure(roots, get_imports)
    taken = {
        dest: src.replace(os.sep, "/") for dest, src, kind in datas
        if kind == "SYMLINK" and dest in own
    }
    names = sorted(taken)
    others = set(taken.values())
    return (
        [b for b in binaries if b[0].replace(os.sep, "/") not in others]
        + [(name, own[name], "BINARY") for name in names],
        [d for d in datas if not (d[2] == "SYMLINK" and d[0] in taken)],
        names,
    )
