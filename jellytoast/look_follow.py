"""Follow the phone's look (fajita-look, the arch-for-oneplus theme switcher).

``fajita-look set <theme>`` renders the applied theme for other programs as
``~/.config/fajita-look/current/base16.json`` (roles, a base16 mapping and
its accent slot). When that file is there and has changed since the last
start, jellytoast imports it as its palette, exactly as Settings → Display →
Import scheme would. A theme picked inside jellytoast afterwards stays until
the phone's theme changes again. Nothing happens on systems without the file.

Opt out: ``ui/follow_phone_look=false`` in the config, or ``JT_FOLLOW_LOOK=0``.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

_SETTINGS_KEY = "ui/followed_look"


def _look_file() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "fajita-look" / "current" / "base16.json"


def sync_at_boot() -> bool:
    """Import the phone's theme if it changed since the last start. Returns
    whether a palette was applied. Never raises: a theme is not worth a failed
    start."""
    try:
        if os.environ.get("JT_FOLLOW_LOOK", "").strip() == "0":
            return False
        path = _look_file()
        if not path.is_file():
            return False
        from jellytoast.settings_migration import open_qsettings

        qs = open_qsettings()
        if not qs.value("ui/follow_phone_look", True, type=bool):
            return False
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
        base16 = {k: str(v) for k, v in data["base16"].items()}
        if len(base16) != 16:
            return False
        # the content, not the mtime: every `fajita-look set` rewrites the file
        digest = hashlib.sha1(json.dumps(base16, sort_keys=True).encode()).hexdigest()[:12]
        stamp = f"{data.get('id', '')}:{digest}"
        if qs.value(_SETTINGS_KEY, "", type=str) == stamp:
            return False

        from jellytoast.settings import get_settings
        from jellytoast.theme_presets import ThemePreset, apply_imported_preset

        preset = ThemePreset(
            name=str(data.get("name") or "Phone look"),
            variant="light" if data.get("variant") == "light" else "dark",
            accent_slot=str(data.get("accent_slot") or "base09"),
            base16=base16,
        )
        apply_imported_preset(preset, get_settings().frosted)
        qs.setValue(_SETTINGS_KEY, stamp)
        qs.sync()
        return True
    except Exception:
        return False
