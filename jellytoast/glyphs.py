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
}


def glyph(name: str) -> str:
    """The characters that stand for icon ``name`` (the name itself when
    nothing is mapped — better than a blank button)."""
    return GLYPHS.get(name, name[:4])
