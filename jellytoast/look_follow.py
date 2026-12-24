"""Follow the phone's look (fajita-look, the arch-for-oneplus theme switcher).

``fajita-look set <theme>`` renders the applied theme for other programs as
``~/.config/fajita-look/current/base16.json``: a base16 mapping with its
accent slot, the theme's ``roles`` (bg, panel, raised, line, text, dim,
faint, accent, accent_text, second, danger, ok, warn, info, …), its ``look``
(radius, border, font, mono) and its ``tokens`` (corners, type steps, times). jellytoast imports the base16 part as its
palette, exactly as Settings → Display → Import scheme would; the phone UI
then takes its colours from the roles and its corners, lines and fonts from
the look (:func:`active`).

When: at start, and while running — :class:`Watcher` watches
``~/.config/fajita-look`` itself, because fajita-look swaps the whole
``current/`` folder (renders ``current.new``, deletes ``current``, renames)
and a watch on the file or on ``current/`` dies with the old folder.

A theme picked inside jellytoast stays until the phone's theme changes
again. When the phone goes back to stock (``current/`` without
``base16.json``) or jellytoast stops following, the theme jellytoast had
before it first followed the phone comes back.

On/off: on a phone with fajita-look the one switch is fajita-look's own
list of apps that keep their own look (``~/.config/fajita-look/plain``, a
line ``jellytoast``; ``fajita-look plain jellytoast on|off``). Settings →
Look → "Follow the phone's theme" reads and writes that list. ``JT_FOLLOW_LOOK=0``
turns following off for one run. Nothing happens on systems without
fajita-look.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from pathlib import Path

log = logging.getLogger(__name__)

_SETTINGS_KEY = "ui/followed_look"  # "<id>:<hash of base16>" of the last theme taken
_DATA_KEY = "ui/followed_look_data"  # its roles + look, JSON
_BEFORE_KEY = "ui/look_before_follow"  # the theme to come back to, JSON
_FOLLOW_KEY = "ui/follow_phone_look"  # the old switch; now the plain list (migrated)
_APP = "jellytoast"
_SLOTS = tuple(f"base0{c}" for c in "0123456789ABCDEF")
_HEX = re.compile(r"#[0-9a-fA-F]{6}\Z")
ROLES = (
    "bg", "panel", "raised", "line", "text", "dim", "faint",
    "accent", "accent_text", "second", "danger", "ok", "warn", "info",
    # the phone's own controls (the sidebar, a meter's value, the caret), 2026-12-22
    "side", "accent_bright", "buffer", "cursor", "selection_bg", "selection_fg",
)  # fmt: skip

# The numbers the phone's own apps are laid out by (``tokens``): name, the
# value DESIGN.md gives it, and the range taken. Colours are roles; corners,
# glass and shadows are in ``feel``.
_KIT = {
    "font_size": (9.0, 6.0, 24.0),  # pt; the body size the other sizes are steps of
    "type_label": (0.9, 0.5, 1.5),
    "type_heading": (1.25, 0.8, 3.0),
    "type_title": (1.6, 0.8, 4.0),
    "type_glyph": (1.4, 0.8, 4.0),
    "pitch": (40, 28, 80),  # one row
    "quick": (120, 0, 1000),  # ms: a press, a toggle, what goes away
    "slow": (220, 0, 2000),  # ms: a sheet, a sidebar
    "scrim": (0.7, 0.0, 1.0),
}


def _config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "fajita-look"


def _current_dir() -> Path:
    return _config_dir() / "current"


def _look_file() -> Path:
    return _current_dir() / "base16.json"


def _plain_file() -> Path:
    return _config_dir() / "plain"


def available() -> bool:
    """Whether this system has fajita-look (a phone theme to follow, or the
    stock look it can go back to)."""
    return _config_dir().is_dir()


def _plain() -> bool:
    """fajita-look's per-app list of programs that keep their own look."""
    try:
        return _APP in _plain_file().read_text(encoding="utf-8").split()
    except OSError:
        return False


def _set_plain(on: bool) -> None:
    """Add or drop our line in fajita-look's list, the way ``fajita-look
    plain jellytoast on|off`` does (sorted, one per line), through a rename so
    a reader never sees half a file. Other lines are kept as they are."""
    path = _plain_file()
    try:
        apps = {line.strip() for line in path.read_text(encoding="utf-8").splitlines()}
    except OSError:
        apps = set()
    apps.discard("")
    (apps.add if on else apps.discard)(_APP)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".plain.{os.getpid()}.tmp")
    tmp.write_text("".join(a + "\n" for a in sorted(apps)), encoding="utf-8")
    tmp.replace(path)


def _qs():
    from jellytoast.settings_migration import open_qsettings

    return open_qsettings()


def _migrate_switch(qs) -> None:
    """The switch used to be jellytoast's own setting; on a phone with
    fajita-look it is now the plain list. An old "off" moves there once."""
    if qs.contains(_FOLLOW_KEY) and available():
        if not qs.value(_FOLLOW_KEY, True, type=bool) and not _plain():
            _set_plain(True)
        qs.remove(_FOLLOW_KEY)
        qs.sync()


def enabled() -> bool:
    """Whether jellytoast follows the phone's theme."""
    if available():
        _migrate_switch(_qs())
        return not _plain()
    return bool(_qs().value(_FOLLOW_KEY, True, type=bool))


def set_enabled(on: bool) -> None:
    """The Settings switch: fajita-look's plain list where there is one.
    Applies at once — the phone's theme when on, the theme from before when
    off."""
    qs = _qs()
    if available():
        _migrate_switch(qs)
        _set_plain(not on)
    else:
        qs.setValue(_FOLLOW_KEY, bool(on))
    qs.remove(_SETTINGS_KEY)  # on: take the phone's current theme even if seen before
    qs.sync()
    sync()


def _int(v, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def _real(v, default: float, lo: float, hi: float) -> float:
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return default


def parse(raw: str) -> dict:
    """The file's theme. The base16 part is checked in full before anything
    is applied: sixteen slots, each a #rrggbb colour, and an accent slot that
    is one of them; raises ValueError with the reason. The rest is read
    leniently (fajita-look only adds to the file): unknown keys are ignored,
    a role that isn't a #rrggbb colour is left out, and a missing ``look``
    gives none."""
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
    raw_roles = data.get("roles") if isinstance(data.get("roles"), dict) else {}
    roles = {k: str(raw_roles[k]) for k in ROLES if _HEX.match(str(raw_roles.get(k, "")))}
    raw_look = data.get("look") if isinstance(data.get("look"), dict) else {}
    look: dict = {}
    if "radius" in raw_look:
        look["radius"] = _int(raw_look["radius"], 0, 0, 32)
    if "border" in raw_look:
        look["border"] = _int(raw_look["border"], 1, 0, 4)
    for k in ("font", "mono"):
        if isinstance(raw_look.get(k), str) and raw_look[k].strip():
            look[k] = raw_look[k].strip()
    # The theme's feel (fajita-look's ``tokens``, 2026-12-14): ``layered`` is
    # the two-layer look — round panes apart from the edges, the controls
    # floating as glass with a soft shadow; without it (the flat feel, or an
    # older file) the terminal look's joined, square boxes stay.
    raw_tokens = data.get("tokens") if isinstance(data.get("tokens"), dict) else {}
    feel: dict = {"layered": raw_tokens.get("layered") is True}
    if feel["layered"]:
        feel["radius_large"] = _int(raw_tokens.get("radius_large"), 20, 0, 40)
        feel["radius_bar"] = _int(raw_tokens.get("radius_bar"), 14, 0, 40)
        # the controls in a bar (no capsules, 2026-12-15)
        feel["radius_control"] = _int(raw_tokens.get("radius_control"), 10, 0, 40)
        # the outline round what floats: none in the layered feel (2026-12-15)
        feel["outline"] = _int(raw_tokens.get("outline"), 0, 0, 8)
        feel["glass"] = raw_tokens.get("glass") is not False
        feel["glass_tint"] = _real(raw_tokens.get("glass_tint"), 0.7, 0.3, 1.0)
        feel["shadows"] = raw_tokens.get("shadows") is not False
        feel["shadow_y"] = _int(raw_tokens.get("shadow_y"), 12, 0, 40)
        feel["shadow_blur"] = _int(raw_tokens.get("shadow_blur"), 30, 0, 80)
        feel["shadow_opacity"] = _real(raw_tokens.get("shadow_opacity"), 0.45, 0.0, 1.0)
    look["feel"] = feel
    # The phone's own controls (``Theme.phone``): only with a file that has
    # tokens. An older fajita-look gives none, and the terminal look keeps
    # its characters.
    if raw_tokens:
        look["kit"] = {k: _real(raw_tokens.get(k), d, lo, hi) for k, (d, lo, hi) in _KIT.items()}
    return {
        "id": str(data.get("id", "")),
        "name": str(data.get("name") or "Phone look"),
        "variant": "light" if data.get("variant") == "light" else "dark",
        "accent_slot": accent_slot,
        "base16": base16,
        "roles": roles,
        "look": look,
    }


def back_swipe() -> bool:
    """Whether the phone's edge swipe is what goes back here, so no page
    needs a button for it: a phone session with Plasma Mobile's back gesture
    on and this app not on its exception list. ``FAJITA_BACK_SWIPE=1|0``
    says it outright (the phone's own apps read the same variable)."""
    forced = os.environ.get("FAJITA_BACK_SWIPE", "").strip()
    if forced:
        return forced != "0"
    phone = os.environ.get("QT_QUICK_CONTROLS_MOBILE", "").strip().lower() in ("1", "true")
    if not phone and "phone" not in os.environ.get("PLASMA_PLATFORM", ""):
        return False
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    try:
        text = (Path(base) / "plasmamobilerc").read_text(encoding="utf-8")
    except OSError:
        return True
    group, keys = "", {}
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            group = line
        elif group == "[BackGesture]" and "=" in line:
            k, v = line.split("=", 1)
            keys[k.strip()] = v.strip()
    if keys.get("Enabled", "true").lower() == "false":
        return False
    return not any(_APP in a for a in keys.get("ExcludeApps", "").split(","))


def _imported_base16() -> dict | None:
    from jellytoast.settings import get_settings

    s = get_settings()
    if s.theme_family != "imported":
        return None
    try:
        return dict(json.loads(s.imported_scheme_json or "")["base16"])
    except (ValueError, KeyError, TypeError):
        return None


def active() -> dict | None:
    """The followed theme's ``{"roles", "look"}`` while it is the theme in
    use (not one picked in jellytoast since), else None."""
    try:
        if os.environ.get("JT_FOLLOW_LOOK", "").strip() == "0":
            return None
        raw = _qs().value(_DATA_KEY, "", type=str)
        if not raw:
            return None
        data = json.loads(raw)
        if data.get("base16") != _imported_base16():
            return None
        return {"roles": dict(data.get("roles") or {}), "look": dict(data.get("look") or {})}
    except Exception:
        return None


def _remember_before(qs) -> None:
    """The theme in use before the phone's: what comes back on stock."""
    from jellytoast.settings import get_settings

    s = get_settings()
    qs.setValue(
        _BEFORE_KEY,
        json.dumps(
            {
                "family": s.theme_family or "",
                "mode": s.theme_mode or "dark",
                "accent": s.accent_color or "",
                "imported": (s.imported_scheme_json or "") if s.theme_family == "imported" else "",
            }
        ),
    )


def _restore_before(qs) -> None:
    from jellytoast.settings import get_settings
    from jellytoast.theme_presets import (
        THEME_FAMILIES,
        apply_imported_preset,
        apply_theme_family,
        imported_preset_from_settings,
    )

    s = get_settings()
    try:
        before = json.loads(qs.value(_BEFORE_KEY, "", type=str) or "{}")
    except ValueError:
        before = {}
    family = str(before.get("family") or "")
    mode = str(before.get("mode") or "dark")
    s.accent_color = str(before.get("accent") or "#967de1")
    if family == "imported" and before.get("imported"):
        s.imported_scheme_json = before["imported"]
        preset = imported_preset_from_settings()
        if preset is not None:
            apply_imported_preset(preset, s.frosted)
        else:
            apply_theme_family("", mode, s.frosted)
    else:
        if family not in ("", "jellytoast") and family not in THEME_FAMILIES:
            family = ""
        apply_theme_family(family, mode, s.frosted)
    qs.remove(_BEFORE_KEY)


def sync() -> str:
    """Bring jellytoast in line with the phone: take its theme if it changed
    since the last one taken; go back to the theme from before when the
    phone is stock or jellytoast doesn't follow it. Returns ``"applied"``,
    ``"restored"`` or ``""`` (nothing to do). Never raises: a theme is not
    worth a failed start."""
    try:
        if os.environ.get("JT_FOLLOW_LOOK", "").strip() == "0" or not available():
            return ""
        qs = _qs()
        path = _look_file()
        if enabled() and path.is_file():
            try:
                data = parse(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                log.warning("phone theme not followed: %s: %s", path, e)
                return ""
            base16 = data["base16"]
            # the content, not the mtime: every `fajita-look set` rewrites the file
            digest = hashlib.sha1(
                json.dumps([base16, data["roles"], data["look"]], sort_keys=True).encode()
            ).hexdigest()[:12]
            stamp = f"{data['id']}:{digest}"
            if qs.value(_SETTINGS_KEY, "", type=str) == stamp:
                return ""

            from jellytoast.settings import get_settings
            from jellytoast.theme_presets import ThemePreset, apply_imported_preset

            # Not following yet (first time, or a theme was picked in
            # jellytoast since): that is the theme to come back to. A phone
            # theme taken by an older jellytoast (a stamp, no roles) is not.
            older = not qs.contains(_DATA_KEY) and bool(qs.value(_SETTINGS_KEY, "", type=str))
            if active() is None and not (older and get_settings().theme_family == "imported"):
                _remember_before(qs)
            qs.setValue(
                _DATA_KEY,
                json.dumps({"base16": base16, "roles": data["roles"], "look": data["look"]}),
            )
            qs.setValue(_SETTINGS_KEY, stamp)
            qs.sync()
            preset = ThemePreset(
                name=data["name"],
                variant=data["variant"],
                accent_slot=data["accent_slot"],
                base16=base16,
            )
            apply_imported_preset(preset, get_settings().frosted)
            log.info("following the phone's theme: %s", data["name"])
            return "applied"
        # stock, or not following: forget the last theme taken (the same
        # theme set again is taken again) and give back the one from before
        qs.remove(_SETTINGS_KEY)
        restored = active() is not None
        qs.remove(_DATA_KEY)
        if restored:
            _restore_before(qs)
            log.info("phone theme no longer followed: back to jellytoast's own")
        qs.sync()
        return "restored" if restored else ""
    except Exception:
        log.exception("phone theme not followed")
        return ""


def sync_at_boot() -> bool:
    """:func:`sync` at start. Returns whether the theme changed."""
    return bool(sync())


def font_families(terminal: bool) -> list[str]:
    """The followed theme's font for the look in use, first in the stack
    (``look.mono`` in the terminal look, ``look.font`` in the classic one);
    empty when not following."""
    look = (active() or {}).get("look") or {}
    fam = look.get("mono" if terminal else "font") or ""
    return [fam] if fam else []


try:
    from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal
except ImportError:  # pragma: no cover - PySide6 is a hard dependency of the app
    QObject = object  # type: ignore[assignment,misc]


class Watcher(QObject):
    """Watches ``~/.config/fajita-look`` and syncs when ``current`` (the
    applied theme) or ``plain`` (the per-app list) changes there. Waits for
    the folder to settle first: fajita-look deletes ``current`` before it
    renames the new one in, and the stock look writes its files one by one.
    ``changed`` fires after every settled change (the Settings switch reads
    the plain list again)."""

    changed = Signal()

    SETTLE_MS = 200
    MISSING_RETRY_MS = 1000

    def __init__(self, parent=None):
        super().__init__(parent)
        self._watch = QFileSystemWatcher(self)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._settled)
        self._retried = False
        self._watch.directoryChanged.connect(self._poke)
        self._watch.fileChanged.connect(self._poke)
        self._rewatch()

    def _rewatch(self) -> None:
        """Watch afresh: a folder or file that was replaced since (``current``
        swapped, ``plain`` renamed over) left a watch on the old one."""
        old = self._watch.directories() + self._watch.files()
        if old:
            self._watch.removePaths(old)
        paths = [str(p) for p in (_config_dir(), _current_dir(), _plain_file()) if p.exists()]
        if paths:
            self._watch.addPaths(paths)

    def _poke(self, *_):
        self._retried = False
        self._timer.start(self.SETTLE_MS)

    def _settled(self) -> None:
        self._rewatch()
        if not _current_dir().exists() and not self._retried:
            # mid-swap: the old folder is gone, the new one not in yet
            self._retried = True
            self._timer.start(self.MISSING_RETRY_MS)
            return
        sync()
        self.changed.emit()


_watcher: Watcher | None = None


def watcher() -> Watcher | None:
    """The app's one watcher, started on first call where fajita-look is
    installed (None elsewhere, and with ``JT_FOLLOW_LOOK=0``)."""
    global _watcher
    if _watcher is None and available() and os.environ.get("JT_FOLLOW_LOOK", "").strip() != "0":
        _watcher = Watcher()
    return _watcher
