"""Follow the phone's look (fajita-look, the arch-for-oneplus theme switcher).

``fajita-look set <theme>`` renders the applied theme for other programs as
``~/.config/fajita-look/current/base16.json`` (roles, a base16 mapping and
its accent slot). When that file is there and has changed since the last
start, jellytoast imports it as its palette, exactly as Settings → Display →
Import scheme would. A theme picked inside jellytoast afterwards stays until
the phone's theme changes again. Nothing happens on systems without the file.

Opt out: Settings → Look → "Follow the phone's theme" (``ui/follow_phone_look``
in the config), ``JT_FOLLOW_LOOK=0``, or on the phone ``fajita-look plain
jellytoast on`` (a line ``jellytoast`` in ``~/.config/fajita-look/plain``).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from pathlib import Path

log = logging.getLogger(__name__)

_SETTINGS_KEY = "ui/followed_look"
_FOLLOW_KEY = "ui/follow_phone_look"
_SLOTS = tuple(f"base0{c}" for c in "0123456789ABCDEF")
_HEX = re.compile(r"#[0-9a-fA-F]{6}\Z")


def _look_file() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "fajita-look" / "current" / "base16.json"


def _config_dir() -> Path:
    return _look_file().parent.parent


def available() -> bool:
    """Whether this system has a phone theme to follow at all."""
    return _look_file().is_file() or (_config_dir() / "plain").is_file()


def _plain() -> bool:
    """fajita-look's per-app list of programs that keep their own look."""
    try:
        return "jellytoast" in (_config_dir() / "plain").read_text(encoding="utf-8").split()
    except OSError:
        return False


def enabled() -> bool:
    from jellytoast.settings_migration import open_qsettings

    return bool(open_qsettings().value(_FOLLOW_KEY, True, type=bool))


def set_enabled(on: bool) -> None:
    """The Settings switch. Turning it back on forgets the last followed
    theme, so the phone's current one is taken at the next start."""
    from jellytoast.settings_migration import open_qsettings

    qs = open_qsettings()
    qs.setValue(_FOLLOW_KEY, bool(on))
    if on:
        qs.remove(_SETTINGS_KEY)
    qs.sync()


def parse(raw: str) -> dict:
    """The file's theme, checked in full before anything is applied: sixteen
    base16 slots, each a #rrggbb colour, and an accent slot that is one of
    them. Raises ValueError with the reason."""
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("base16"), dict):
        raise ValueError("no base16 table")
    base16 = {str(k): str(v) for k, v in data["base16"].items()}
    missing = [k for k in _SLOTS if k not in base16]
    if missing or len(base16) != 16:
        raise ValueError(f"base16 slots missing: {' '.join(missing) or 'unknown extra keys'}")
    bad = [k for k in _SLOTS if not _HEX.match(base16[k])]
    if bad:
        raise ValueError(f"not a #rrggbb colour: {' '.join(bad)}")
    accent_slot = str(data.get("accent_slot") or "base09")
    if accent_slot not in base16:
        raise ValueError(f"unknown accent slot {accent_slot!r}")
    return {
        "id": str(data.get("id", "")),
        "name": str(data.get("name") or "Phone look"),
        "variant": "light" if data.get("variant") == "light" else "dark",
        "accent_slot": accent_slot,
        "base16": base16,
    }


def sync_at_boot() -> bool:
    """Import the phone's theme if it changed since the last start. Returns
    whether a palette was applied. Never raises: a theme is not worth a failed
    start."""
    try:
        if os.environ.get("JT_FOLLOW_LOOK", "").strip() == "0":
            return False
        path = _look_file()
        if not path.is_file() or _plain():
            return False
        from jellytoast.settings_migration import open_qsettings

        qs = open_qsettings()
        if not qs.value(_FOLLOW_KEY, True, type=bool):
            return False
        try:
            data = parse(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            log.warning("phone theme not followed: %s: %s", path, e)
            return False
        base16 = data["base16"]
        # the content, not the mtime: every `fajita-look set` rewrites the file
        digest = hashlib.sha1(json.dumps(base16, sort_keys=True).encode()).hexdigest()[:12]
        stamp = f"{data['id']}:{digest}"
        if qs.value(_SETTINGS_KEY, "", type=str) == stamp:
            return False

        from jellytoast.settings import get_settings
        from jellytoast.theme_presets import ThemePreset, apply_imported_preset

        preset = ThemePreset(
            name=data["name"],
            variant=data["variant"],
            accent_slot=data["accent_slot"],
            base16=base16,
        )
        apply_imported_preset(preset, get_settings().frosted)
        qs.setValue(_SETTINGS_KEY, stamp)
        qs.sync()
        return True
    except Exception:
        log.exception("phone theme not followed")
        return False
