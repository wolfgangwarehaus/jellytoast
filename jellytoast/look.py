"""The terminal look (the 0.3 redesign — docs/redesign/PLAN.md): one switch
both front ends read.

The terminal look is the default (august, 2026-11-08); Classic stays an
option. Settings → Display → Look picks it (``settings.look``, read once at boot
like the font scale — it takes effect on the next start); ``JT_LOOK=terminal``
/ ``JT_LOOK=classic`` in the environment overrides the setting (the rig,
tests, a quick comparison). Off, every token and widget behaves as the
classic look did.
"""

from __future__ import annotations

import os

LOOKS: tuple[tuple[str, str], ...] = (("terminal", "Terminal"), ("classic", "Classic"))
DEFAULT = "terminal"

_resolved: bool | None = None


def _from_settings() -> bool:
    """``ui/look`` straight from QSettings, without a QApplication (the
    tokens read this at import)."""
    try:
        from jellytoast.settings_migration import open_qsettings

        return open_qsettings().value("ui/look", DEFAULT, type=str) != "classic"
    except Exception:
        return DEFAULT == "terminal"


def terminal() -> bool:
    """Whether the terminal look is on for this process."""
    global _resolved
    env = os.environ.get("JT_LOOK", "").strip().lower()
    if env:
        return env == "terminal"
    if _resolved is None:
        _resolved = _from_settings()
    return _resolved


def reset_cache() -> None:
    """Forget the boot-time read (tests)."""
    global _resolved
    _resolved = None


# The bundled mono font (jellytoast/assets/fonts, OFL) and the fallbacks a
# system without it reaches for. The classic look keeps its Inter stack.
MONO_FAMILIES: tuple[str, ...] = ("JetBrains Mono", "DejaVu Sans Mono", "Noto Sans Mono", "monospace")
CLASSIC_FAMILIES: tuple[str, ...] = ("Inter", "Segoe UI", "Noto Sans", "sans-serif")


def font_families() -> tuple[str, ...]:
    """The built-in font stack for the active look (Settings → Font still
    goes in front of it)."""
    return MONO_FAMILIES if terminal() else CLASSIC_FAMILIES
