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
