"""The terminal look draws its controls in characters: every icon the app
carries has a stand-in here. No Qt, so both UIs and the icon renderer share it."""

from __future__ import annotations

GLYPHS: dict[str, str] = {
    "play": ">", "pause": "||", "prev": "|<", "next": ">|", "stop": "st",
    "shuffle": "rnd", "repeat": "rpt", "repeat_one": "rp1",
    "back": "<", "forward": ">", "home": "~", "settings": "cfg",
    "search": "/", "more_vert": "...", "more": "...", "menu": "=",
    "win_minimize": "_", "win_maximize": "[]", "win_close": "x",
    "sort": "srt", "grid": "grd", "list": "lst", "view_grid": "grd", "view_list": "lst",
    "favorite": "<3", "favorite_outline": "<3", "favorite_filled": "<3",
    "download": "dl", "downloaded": "ok",
    "cast": "cast", "airplay": "ap", "speaker": "spk", "speaker_group": "spk+", "tv": "tv", "phone": "ph",
    "moon": "zz", "miniplayer": "mini", "open_window": "[]", "expand": "^",
    "volume": "vol", "volume_muted": "mute", "visualizer": "viz",
    "lyrics": "lyr", "queue": "q", "close": "x", "add": "+",
    "check": "ok", "check_filled": "ok", "chevron_down": "v",
    "view_tall": "^", "view_flat": "v",
    "info": "?", "eyedropper": "*", "lock": "#", "refresh": "re", "user": "@", "music_note": "~",
    "blocked": "no",
}


def glyph(name: str) -> str:
    """The characters that stand for icon ``name`` (the name itself when
    nothing is mapped — better than a blank button)."""
    return GLYPHS.get(name, name[:4])


# On a phone with fajita-look the terminal look speaks the phone's language
# (Theme.phone): the same icons as its other apps, from the Nerd Font build of
# JetBrains Mono. Buttons are codicons where the set has one, places and what
# it lacks (shuffle, repeat, cast) Material Design. One table with the phone's
# DESIGN.md ("Glyph button"); the two must agree.
NERD: dict[str, str] = {
    "play": "\ueb2c", "pause": "\uead1", "prev": "\ueb8e", "next": "\ueacf", "stop": "\uead7",
    "back": "\uea9b", "forward": "\ueab6", "settings": "\ueb51", "search": "\uea6d",
    "more": "\uea7c", "more_vert": "\uea7c", "menu": "\ueb94", "gripper": "\ueb04",
    "close": "\uea76", "win_close": "\uea76", "add": "\uea60", "edit": "\uea73", "delete": "\uea81",
    "check": "\ueab2", "check_filled": "\ueab2", "refresh": "\ueb37", "info": "\uea74",
    "chevron_down": "\ueab4", "expand": "\ueab7", "globe": "\ueb01", "logout": "\uea6e",
    "favorite": "\uec04", "favorite_filled": "\uec04", "favorite_outline": "\ueb05",
    "queue": "\ueb16", "lyrics": "\ueb33", "visualizer": "\ueb03", "volume": "\ueb75", "volume_muted": "\ueb24",
    "sort": "\ueaf1", "grid": "\U000f11d9", "view_grid": "\U000f11d9", "list": "\ueb17", "view_list": "\ueb17",
    "shuffle": "\U000f049d", "repeat": "\U000f0456", "repeat_one": "\U000f0458",
    "cast": "\U000f0118", "cast_on": "\U000f0119", "airplay": "\U000f001f", "speaker": "\U000f04c3",
    "speaker_group": "\U000f0d38", "tv": "\U000f0502", "phone": "\ueadb", "moon": "\U000f0594",
    "download": "\U000f0b8f", "downloaded": "\ueab2", "blocked": "\ueabd",
    # places (the sidebar) and the covers' placeholders
    "home": "\U000f06a1", "album": "\U000f0025", "user": "\U000f0ce9", "playlist": "\U000f0cb9",
    "music_note": "\U000f0f74", "genre": "\U000f04fc", "radio": "\U000f0439", "art": "\U000f0025",
}
# The fonts that carry them, best first: the proportional build's glyphs are a
# full em wide, the fixed-width one squeezes them into a character cell.
NERD_FAMILIES = (
    "JetBrainsMono Nerd Font Propo", "JetBrainsMono NFP", "JetBrainsMono Nerd Font",
    "JetBrainsMono NF", "JetBrainsMono Nerd Font Mono", "Symbols Nerd Font",
)  # fmt: skip
