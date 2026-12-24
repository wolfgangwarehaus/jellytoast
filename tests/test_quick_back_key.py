"""The Back key (what Plasma Mobile's edge swipe presses) in the Qt Quick UI:
the newest popup closes, then Now Playing, then one page back; at the first
page nothing happens and the window stays."""

from __future__ import annotations

import time

from jellytoast.quick.rig import pump


def _until(q, js, want=True, timeout=5.0):
    """Popups report `opened` / `closed` only after their transition."""
    end = time.monotonic() + timeout
    while q.eval(js) != want and time.monotonic() < end:
        pump(30)
    return q.eval(js)


def _state(q):
    return (
        q.eval("optionsSheet.opened"),
        q.eval("addToPlaylistSheet.opened"),
        q.eval("nowPlaying.shown"),
        q.eval("stack.depth"),
    )


def test_back_steps_out_newest_first_and_never_closes_the_window(quick):
    quick.wait_for("text:Album 001")
    quick.tap("text:Album 001")
    quick.wait_idle()
    assert quick.eval("stack.depth") == 2
    quick.eval("nowPlaying.open()")
    quick.eval("addToPlaylistSheet.open()")
    quick.eval("optionsSheet.open()")  # a sheet over a sheet: two popups open
    _until(quick, "optionsSheet.opened && addToPlaylistSheet.opened")
    assert _state(quick) == (True, True, True, 2)

    expected = [
        (False, True, True, 2),
        (False, False, True, 2),
        (False, False, False, 2),
        (False, False, False, 1),
        (False, False, False, 1),  # first page: nothing
    ]
    for want in expected:
        quick.key("back")
        end = time.monotonic() + 5
        while _state(quick) != want and time.monotonic() < end:
            pump(30)
        assert _state(quick) == want
    assert quick.eval("win.visible") is True
    assert quick.eval("win.openPopups.length") == 0


def test_back_and_esc_close_every_kind_of_popup(quick):
    for name in ("classicSectionSheet", "optionsSheet", "castSheet", "castFailed", "navMenu"):
        for key in ("back", "esc"):
            quick.eval(f"{name}.open()")
            assert _until(quick, f"{name}.opened") is True, name
            quick.key(key)
            assert _until(quick, f"{name}.visible", want=False) is False, (name, key)
    assert quick.eval("win.openPopups.length") == 0


def test_back_works_with_a_text_field_focused(quick):
    quick.eval("win.openSearch()")
    quick.wait_idle()
    quick.type("air")
    assert quick.eval("win.onSearchPage") is True
    quick.key("back")
    quick.wait_idle()
    assert quick.eval("win.onSearchPage") is False
