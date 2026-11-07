"""The terminal look on the phone (docs/redesign/PLAN.md phase 1): the
prompt bar, the tab strip and the mini block replace the classic chrome
under JT_LOOK=terminal, and the classic chrome is untouched without it."""

from __future__ import annotations

import pytest


@pytest.fixture
def term(monkeypatch, request):
    """The ``quick`` rig with the terminal look on (the env is read when the
    engine's Theme object is built, so it must be set before the fixture)."""
    monkeypatch.setenv("JT_LOOK", "terminal")
    return request.getfixturevalue("quick")


def test_classic_chrome_stays_without_the_switch(quick):
    assert quick.find("topBar") is not None
    assert quick.find("promptBar") is None
    assert quick.find("termTabs", visible=False) is None or not quick.find("termTabs", visible=False).isVisible()


def test_prompt_bar_and_tabs_replace_the_top_bar(term):
    assert term.eval("theme.terminal") is True
    assert term.find("promptBar") is not None
    assert term.find("topBar") is None  # hidden, not just empty
    for name in ("tabHome", "tabLibrary", "tabPlaying", "tabSearch", "tabMore"):
        assert term.find(name) is not None, name
    # The library tab names the section; the prompt's path says where we are.
    assert term.get("tabLibrary").property("text") == "albums"
    assert term.eval("win.termPath") == "~/albums"
    assert term.find("miniPlayer") is None  # the classic bar is off


def test_tabs_drive_the_app(term):
    term.tap("tabHome")
    term.wait_idle()
    assert term.eval("win.section") == "home"
    assert term.get("tabHome").property("lit") is True
    assert term.eval("win.termPath") == "~/home"
    term.tap("tabLibrary")
    term.wait_for("sectionSheet")
    term.tap("section_album")
    term.wait_idle()
    assert term.eval("win.section") == "album"
    assert term.get("tabLibrary").property("lit") is True


def test_prompt_field_searches(term):
    term.tap("tabSearch")
    term.wait_idle()
    assert term.eval("win.onSearchPage") is True
    assert term.get("tabSearch").property("lit") is True
    assert term.find("searchField") is None  # the page's own field is hidden
    field = term.get("promptField")
    assert field.property("activeFocus") is True
    term.type("Album 00")
    term.wait_until(lambda: term.eval("stack.currentItem.query") == "Album 00")
    term.wait_for("text:Album 001")


def test_back_appears_on_a_sub_page_and_path_follows(term):
    assert term.find("termBack") is None
    term.tap("text:Album 001")
    term.wait_for("trackList")
    term.wait_idle()
    assert term.find("termBack") is not None
    assert term.eval("win.termPath") == "~/albums/album 001"
    term.tap("termBack")
    term.wait_idle()
    assert term.state()["depth"] == 1


def _wait(term, cond, what, timeout=6):
    """wait_until with a diagnosis on timeout (this test raced once)."""
    from jellytoast.quick.rig import RigError

    try:
        term.wait_until(cond, timeout)
    except RigError:
        tab = term.find("tabPlaying", visible=False)
        raise AssertionError(
            f"{what}: shown={term.eval('nowPlaying.shown')} npY={term.eval('nowPlaying.y')} "
            f"npH={term.eval('nowPlaying.height')} bottom={term.eval('bottomArea.height')} "
            f"miniVisible={term.find('termMini') is not None} tabPt={term.point('tabPlaying') if tab else None} "
            f"tabEnabled={tab.property('enabled') if tab else None} depth={term.state()['depth']}"
        ) from None


def test_mini_block_and_play_tab(term):
    assert term.find("termMini", visible=False) is not None
    assert not term.find("termMini", visible=False).isVisible()
    assert term.get("tabPlaying").property("text") == "—"
    term.fake_now_playing("Song", "Someone", position_ms=30_000, duration_ms=120_000)
    term.wait_for("termMiniPlay")
    assert term.get("tabPlaying").property("text") in ("PLAY", "PAUSE")
    meter = term.get("termMiniMeter")
    assert meter.property("lit") == int(0.25 * meter.property("cells") + 0.5)  # 30 s of 120 s (JS rounds half up)
    # The pages keep clear of the bottom chrome.
    assert term.eval("stack.insetBottom") >= 66 + 44
    term.wait_still("tabPlaying")  # the strip settles once the mini block is in
    term.tap("tabPlaying")
    _wait(term, lambda: term.state()["nowPlaying"], "PLAY tab did not open Now Playing")
    assert term.get("tabPlaying").property("lit") is True
    assert term.eval("win.termPath") == "~/now playing"
    # Now Playing sits between the prompt bar and the tabs: both stay
    # reachable, the mini block folds away.
    _wait(term, lambda: term.find("termMini") is None, "mini block still up")
    assert term.find("tabPlaying") is not None and term.find("termBack") is not None
    term.wait_still("tabPlaying")
    term.tap("tabPlaying")
    _wait(term, lambda: not term.state()["nowPlaying"], "PLAY tab did not close Now Playing")
    term.wait_for("termMiniPlay")


def test_now_playing_is_the_block_layout(term):
    term.fake_now_playing("Song", "Someone", album="An Album", position_ms=30_000, duration_ms=120_000)
    term.wait_for("termMiniPlay")
    term.wait_still("tabPlaying")
    term.tap("tabPlaying")
    _wait(term, lambda: term.state()["nowPlaying"], "PLAY tab did not open Now Playing")
    term.wait_for("termNpPanel")
    # The classic layout never loads under the look.
    assert term.find("npCover", visible=False) is None
    assert term.find("seekBar", visible=False) is None
    seek = term.get("termNpSeek")
    assert seek.property("lit") == int(0.25 * seek.property("cells") + 0.5)  # a quarter
    assert term.get("termNpBelow").property("title") == "up next"
    assert term.eval("nowPlaying.surface") == "queue"
    term.tap("termNpLyrics")
    term.wait_until(lambda: term.eval("nowPlaying.surface") == "lyrics")
    assert term.get("termNpBelow").property("title") == "lyrics"
    term.tap("termNpQueue")
    term.wait_until(lambda: term.eval("nowPlaying.surface") == "queue")
    # Seeking by tapping the meter.
    seek = term.get("termNpSeek")
    pt = term.point(seek)
    term.tap((pt.x() - seek.width() * 0.5 + seek.width() * 0.75, pt.y()))
    term.wait_until(lambda: abs(term.state()["player"]["position"] - 90_000) < 4_000)
    # ⋮ in the prompt bar is the track's menu while Now Playing is up.
    term.tap("termMore")
    term.wait_for("npSheet")
    term.key("esc")
    term.wait_idle()
    # Back closes it outright (no cover surface to fall back to).
    term.tap("termBack")
    _wait(term, lambda: not term.state()["nowPlaying"], "back did not close Now Playing")


def test_library_pages_are_blocks(term):
    panel = term.get("libraryPanel")
    assert panel.property("title").startswith("albums · ")
    # Tiles are square; the artist page keeps round portraits.
    assert term.get("albumGrid").property("clip") is True
    term.tap("text:Album 001")
    term.wait_for("trackList")
    term.wait_idle()
    assert term.find("termPlayAll") is not None and term.find("playAll") is None
    term.tap("termBack")
    term.wait_idle()
    term.tap("tabHome")
    term.wait_idle()
    term.wait_for("rail_panel_latest")
    assert term.get("rail_panel_latest").property("title") == "recently added"


@pytest.mark.parametrize("section, frame, title", [
    ("song", "songsFrame", "songs"),
    ("genre", "genresFrame", "genres"),
    ("radio", "radioFrame", "radio"),
    ("download", "downloadsFrame", "downloads"),
])
def test_other_pages_sit_in_titled_blocks(term, section, frame, title):
    term.eval(f"win.showSection('{section}')")
    term.wait_idle()
    term.wait_for(frame)
    assert term.get(frame).property("title").startswith(title)
    assert term.eval("win.termPath") == "~/" + title


def test_frosted_glass_makes_the_blocks_translucent(term):
    term.eval("prefs.setFrosted(false)")
    term.wait_until(lambda: term.get("libraryPanel").property("fill").alphaF() == 1.0)
    term.eval("prefs.setFrosted(true)")
    term.wait_until(lambda: term.get("libraryPanel").property("fill").alphaF() < 1.0)
    assert abs(term.get("libraryPanel").property("fill").alphaF() - 0.72) < 0.02
    # The chrome rides the frosted panes top and bottom.
    assert term.get("topFrost").property("live") is True
    assert term.get("bottomFrost").property("live") is True
    term.eval("prefs.setFrosted(false)")
    term.wait_until(lambda: term.get("libraryPanel").property("fill").alphaF() == 1.0)


def test_now_playing_blocks_can_be_reordered_or_hidden(term):
    term.fake_now_playing("Song", "Someone", position_ms=30_000, duration_ms=120_000)
    term.wait_for("termMiniPlay")
    term.wait_still("tabPlaying")
    term.tap("tabPlaying")
    _wait(term, lambda: term.state()["nowPlaying"], "PLAY tab did not open Now Playing")
    term.wait_for("termNpBelow")
    player, below = term.get("termNpPanel"), term.get("termNpBelow")
    assert player.y() < below.y()
    term.eval("prefs.setNpBlocks('above')")
    term.wait_until(lambda: term.get("termNpBelow").y() < term.get("termNpPanel").y())
    term.eval("prefs.setNpBlocks('hidden')")
    term.wait_until(lambda: term.find("termNpBelow") is None)
    # The long-press sheet lists the three choices.
    term.long_press("termNpFacts")  # the block, clear of its buttons
    term.wait_for("npBlockSheet")
    term.tap("npBlocks_below")
    term.wait_until(lambda: term.find("termNpBelow") is not None)
    assert term.eval("prefs.npBlocks") == "below"
