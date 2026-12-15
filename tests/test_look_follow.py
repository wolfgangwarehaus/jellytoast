"""look_follow: the phone's theme is checked in full before it is applied."""

import json

import pytest

from jellytoast import look_follow

GOOD = {
    "name": "Autumn",
    "id": "autumn",
    "variant": "dark",
    "accent_slot": "base09",
    "base16": {f"base0{c}": "#170f0b" for c in "0123456789ABCDEF"},
}


def test_parse_good():
    out = look_follow.parse(json.dumps(GOOD))
    assert out["accent_slot"] == "base09" and out["variant"] == "dark" and len(out["base16"]) == 16


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.pop("base16"),
        lambda d: d["base16"].pop("base0F"),
        lambda d: d["base16"].update(base03="orange"),
        lambda d: d["base16"].update(base03="#fff"),
        lambda d: d.update(accent_slot="base1A"),
        lambda d: (d["base16"].pop("base00"), d["base16"].update(extra="#000000")),
    ],
)
def test_parse_rejects(change):
    data = json.loads(json.dumps(GOOD))
    change(data)
    with pytest.raises(ValueError):
        look_follow.parse(json.dumps(data))


def test_parse_rejects_not_json():
    with pytest.raises(ValueError):
        look_follow.parse("{")


def test_plain_list_opts_out(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cur = tmp_path / "fajita-look" / "current"
    cur.mkdir(parents=True)
    (cur / "base16.json").write_text(json.dumps(GOOD))
    assert look_follow.available()
    (tmp_path / "fajita-look" / "plain").write_text("kodi\njellytoast\n")
    assert look_follow.sync_at_boot() is False


# ── following live: apply, go back on stock, the plain list as the switch ──

PHONE = {
    "name": "Mocha Black",
    "id": "mocha-black",
    "variant": "dark",
    "accent_slot": "base09",
    "roles": {
        "bg": "#000000",
        "panel": "#0b0b10",
        "raised": "#18181f",
        "line": "#313244",
        "text": "#cdd6f4",
        "dim": "#a6adc8",
        "faint": "#7f849c",
        "accent": "#fab387",
        "accent_text": "#11111b",
        "second": "#89dceb",
        "danger": "#f38ba8",
        "ok": "#a6e3a1",
        "warn": "#f9e2af",
        "info": "#89b4fa",
        "shiny": "not a colour",
    },  # fmt: skip
    "base16": {f"base0{c}": f"#1{i:02d}0{c.lower()}0" for i, c in enumerate("0123456789ABCDEF")},
    "look": {"radius": 0, "border": 1, "font": "JetBrains Mono", "mono": "JetBrains Mono"},
    "future_key": {"anything": True},
}


@pytest.fixture
def phone(tmp_path, monkeypatch, qapp, isolated_settings, clean_theme_settings):
    """A fajita-look config folder in tmp_path, and a theme of jellytoast's
    own to come back to."""
    from jellytoast.settings_migration import open_qsettings
    from jellytoast.theme_presets import apply_theme_family

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("JT_FOLLOW_LOOK", raising=False)
    qs = open_qsettings()
    for k in (
        "ui/followed_look",
        "ui/followed_look_data",
        "ui/look_before_follow",
        "ui/follow_phone_look",
    ):
        qs.remove(k)
    qs.sync()
    root = tmp_path / "fajita-look"
    root.mkdir()
    isolated_settings.accent_color = "#123456"
    apply_theme_family("", "light", False)

    def set_theme(data=PHONE):
        cur = root / "current"
        cur.mkdir(exist_ok=True)
        (cur / "base16.json").write_text(json.dumps(data))

    def stock():
        cur = root / "current"
        cur.mkdir(exist_ok=True)
        (cur / "base16.json").unlink(missing_ok=True)

    yield type(
        "Phone", (), {"root": root, "set": staticmethod(set_theme), "stock": staticmethod(stock)}
    )
    apply_theme_family("", "dark", False)


def test_parse_reads_roles_and_look_leniently():
    out = look_follow.parse(json.dumps(PHONE))
    assert out["roles"]["accent"] == "#fab387" and "shiny" not in out["roles"]
    assert out["look"] == {
        "radius": 0,
        "border": 1,
        "font": "JetBrains Mono",
        "mono": "JetBrains Mono",
        "feel": {"layered": False},
    }
    assert look_follow.parse(json.dumps(GOOD))["roles"] == {}  # an older file: no roles, no look


def test_parse_reads_the_layered_feel():
    layered = dict(PHONE, tokens={"layered": True, "radius_large": 20, "radius_bar": 99, "glass": False,
                                  "glass_tint": "x", "shadow_y": 12, "shadow_opacity": 0.45})
    feel = look_follow.parse(json.dumps(layered))["look"]["feel"]
    assert feel["layered"] and feel["radius_large"] == 20
    assert feel["radius_bar"] == 40  # clamped
    assert feel["glass"] is False and feel["glass_tint"] == 0.7  # a bad value: the default
    assert feel["shadows"] and feel["shadow_y"] == 12 and feel["shadow_opacity"] == 0.45
    flat = dict(PHONE, tokens={"layered": False, "radius_large": 0})
    assert look_follow.parse(json.dumps(flat))["look"]["feel"] == {"layered": False}


def test_follows_then_goes_back_on_stock(phone):
    from jellytoast.settings import get_settings

    phone.set()
    assert look_follow.sync() == "applied"
    assert get_settings().theme_family == "imported"
    assert look_follow.active()["roles"]["bg"] == "#000000"
    assert look_follow.sync() == ""  # the same theme again: nothing to do
    phone.stock()
    assert look_follow.sync() == "restored"
    s = get_settings()
    assert (s.theme_family, s.theme_mode, s.accent_color) == ("", "light", "#123456")
    assert look_follow.active() is None


def test_a_theme_picked_in_jellytoast_stays_until_the_phone_changes(phone):
    from jellytoast.settings import get_settings
    from jellytoast.theme_presets import apply_theme_family

    phone.set()
    look_follow.sync()
    apply_theme_family("gruvbox", "dark", False)
    assert look_follow.active() is None and look_follow.sync() == ""
    assert get_settings().theme_family == "gruvbox"
    changed = json.loads(json.dumps(PHONE))
    changed["base16"]["base09"] = "#ff0000"
    phone.set(changed)
    assert look_follow.sync() == "applied"
    phone.stock()
    look_follow.sync()
    assert get_settings().theme_family == "gruvbox"  # the theme picked last comes back


def test_switch_is_the_plain_list(phone):
    from jellytoast.settings import get_settings

    (phone.root / "plain").write_text("kodi\n")
    phone.set()
    look_follow.sync()
    look_follow.set_enabled(False)
    assert (phone.root / "plain").read_text() == "jellytoast\nkodi\n"
    assert not look_follow.enabled() and get_settings().theme_family == ""
    look_follow.set_enabled(True)
    assert (phone.root / "plain").read_text() == "kodi\n"
    assert look_follow.enabled() and look_follow.active() is not None


def test_old_switch_off_moves_to_the_plain_list(phone):
    from jellytoast.settings_migration import open_qsettings

    qs = open_qsettings()
    qs.setValue("ui/follow_phone_look", False)
    qs.sync()
    assert not look_follow.enabled()
    assert "jellytoast" in (phone.root / "plain").read_text().split()
    assert not open_qsettings().contains("ui/follow_phone_look")


def _wait(qapp, signal, timeout=3.0):
    import time

    got = []
    signal.connect(lambda: got.append(1))
    end = time.monotonic() + timeout
    while not got and time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.01)
    assert got, "no change seen"


def test_watcher_follows_a_folder_swap(phone, qapp):
    w = look_follow.Watcher()
    w.SETTLE_MS = 20
    phone.set()
    _wait(qapp, w.changed)
    assert look_follow.active() is not None
    # fajita-look's swap: render current.new, delete current, rename
    import shutil

    changed = json.loads(json.dumps(PHONE))
    changed["roles"]["accent"] = "#00ff00"
    new = phone.root / "current.new"
    new.mkdir()
    (new / "base16.json").write_text(json.dumps(changed))
    shutil.rmtree(phone.root / "current")
    new.rename(phone.root / "current")
    _wait(qapp, w.changed)
    assert look_follow.active()["roles"]["accent"] == "#00ff00"


def test_quick_theme_takes_the_phone_roles(phone):
    from jellytoast.quick.theme import Theme

    phone.set()
    look_follow.sync()
    t = Theme()
    if t.property("system"):
        pytest.skip("the system look keeps the platform's colours")
    assert t.property("background").name() == "#000000"
    assert t.property("accent").name() == "#fab387"
    assert t.property("onAccent").name() == "#11111b"
    assert t.property("border") == 1
