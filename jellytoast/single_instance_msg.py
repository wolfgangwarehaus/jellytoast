"""The single-instance launch message — Qt-free, so the light launcher
(``jellytoast.launch``) can send it without importing PySide6."""

from __future__ import annotations

import os
import sys

from jellytoast import links

# A launch that only wants to know the app runs: no window comes forward.
QUIET_MESSAGE = b"quiet"


def launch_message() -> bytes:
    """What a second launch sends: ``raise`` plus, on Wayland, the
    activation token its launcher (the Plasma Mobile / Phosh home screen,
    a taskbar) handed it. Wayland only lets a window come forward with
    such a token — without it the running window stayed behind and the
    launcher's "starting…" spinner ran until it gave up.

    A link the launch was given (``jellytoast.links``) follows on a line of
    its own."""
    token = os.environ.get("XDG_ACTIVATION_TOKEN", "").strip()
    link = links.in_args(sys.argv)
    said = "raise" + (f" {token}" if token else "") + (f"\nopen {link}" if link else "")
    return (said + _play_on_line()).encode("utf-8", "replace")


def quiet_message() -> bytes:
    """What ``--background`` sends: no window comes forward. What it is to
    play on a speaker (``--play-on``) goes along."""
    line = _play_on_line()
    said = f"\nopen {links.in_args(sys.argv)}{line}" if line else ""
    return QUIET_MESSAGE + said.encode("utf-8", "replace")


def _play_on_line() -> str:
    name = links.play_on(sys.argv)
    return f"\nplay-on {name}" if name else ""


def is_quiet(data: bytes) -> bool:
    return bytes(data or b"").split(b"\n")[0] == QUIET_MESSAGE


def parse_launch_message(data: bytes) -> str:
    """The activation token in a launch message ("" if none)."""
    text = bytes(data or b"").decode("utf-8", "replace").strip()
    if not text.startswith("raise"):
        return ""
    return text.split("\n")[0][len("raise") :].strip()


def parse_launch_link(data: bytes) -> "tuple[str, str] | None":
    """What a launch message asks to open: ``(kind, id)``, or None."""
    for line in bytes(data or b"").decode("utf-8", "replace").split("\n")[1:]:
        if line.startswith("open "):
            return links.parse(line[len("open ") :])
    return None


def parse_play_on(data: bytes) -> str:
    """The speaker a launch message wants its link played on ("" if none)."""
    for line in bytes(data or b"").decode("utf-8", "replace").split("\n")[1:]:
        if line.startswith("play-on "):
            return links.speaker(line[len("play-on ") :])
    return ""
