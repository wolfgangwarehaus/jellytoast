"""The terminal look (the 0.3 redesign — docs/redesign/PLAN.md): one switch
both front ends read.

``JT_LOOK=terminal`` turns it on. Off, every token and widget behaves as on
main, so the branch can be merged piecemeal; the switch goes away once the
look reaches parity with the classic one.
"""

from __future__ import annotations

import os


def terminal() -> bool:
    """Whether the terminal look is on (``JT_LOOK=terminal``)."""
    return os.environ.get("JT_LOOK", "").strip().lower() == "terminal"


# The bundled mono font (jellytoast/assets/fonts, OFL) and the fallbacks a
# system without it reaches for. The classic look keeps its Inter stack.
MONO_FAMILIES: tuple[str, ...] = ("JetBrains Mono", "DejaVu Sans Mono", "Noto Sans Mono", "monospace")
CLASSIC_FAMILIES: tuple[str, ...] = ("Inter", "Segoe UI", "Noto Sans", "sans-serif")


def font_families() -> tuple[str, ...]:
    """The built-in font stack for the active look (Settings → Font still
    goes in front of it)."""
    return MONO_FAMILIES if terminal() else CLASSIC_FAMILIES
