"""The terminal look on the phone (docs/redesign/PLAN.md phase 1): the
prompt bar and the mini block replace the classic chrome
under JT_LOOK=terminal, and the classic chrome is untouched without it."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF


@pytest.fixture
def term(monkeypatch, request):
    """The ``quick`` rig with the terminal look on (the env is read when the
    engine's Theme object is built, so it must be set before the fixture)."""
    monkeypatch.setenv("JT_LOOK", "terminal")
    return request.getfixturevalue("quick")


def test_classic_chrome_stays_without_the_switch(quick):
    assert quick.find("topBar") is not None
    assert quick.find("promptBar") is None


def test_bottom_bar_replaces_the_top_bar(term):
    assert term.eval("theme.terminal") is True
    assert term.find("promptBar") is not None
    assert term.find("topBar") is None  # hidden, not just empty
    for name in ("tabHome", "tabLibrary", "tabPlaying", "tabSearch", "tabMore", "termTabs"):
        assert term.find(name, visible=False) is None, name
    # Four equal boxes: home (back on a sub-page), the section, search, ⋯.
    boxes = [term.get(n) for n in ("termHome", "promptPath", "termSearch", "termMore")]
    assert len({round(b.width()) for b in boxes}) == 1
    xs = [b.mapToScene(QPointF(0, 0)).x() for b in boxes]
    assert xs == sorted(xs)
    assert term.find("termSettings") is None  # settings live in ⋯ now
    assert term.eval("win.termPath") == "albums"
    assert term.find("miniPlayer") is None  # the classic bar is off


def test_prompt_bar_drives_nav_and_settings(term):
    term.tap("promptPath")
    term.wait_for("sectionSheet")
    term.tap("section_home")
    term.wait_idle()
    assert term.eval("win.section") == "home"
    assert term.eval("win.termPath") == "home"
    term.tap("termMore")
    term.wait_until(lambda: term.eval("optionsSheet.opened"))
    term.tap("text:settings")
    term.wait_idle()
    assert term.eval("win.termPath") == "settings"


def test_prompt_field_searches(term):
    assert term.find("promptField") is None  # only on the search page
    term.tap("termSearch")
    term.wait_idle()
    field = term.get("promptField")
    assert field.property("activeFocus") is True
    term.type("Album 00")
    term.wait_idle()
    assert term.eval("win.onSearchPage") is True
    assert term.find("searchField") is None  # the page's own field is hidden
    term.wait_until(lambda: term.eval("stack.currentItem.query") == "Album 00")
    term.wait_for("text:Album 001")


def test_back_appears_on_a_sub_page_and_path_follows(term):
    assert term.find("termBack") is None and term.find("termHome") is not None
    term.tap("text:Album 001")
    term.wait_for("trackList")
    term.wait_idle()
    assert term.find("termBack") is not None
    assert term.eval("win.termPath") == "albums/album 001"
    term.tap("termBack")
    term.wait_idle()
    assert term.state()["depth"] == 1


def _wait(term, cond, what, timeout=6):
    """wait_until with a diagnosis on timeout (this test raced once)."""
    from jellytoast.quick.rig import RigError

    try:
        term.wait_until(cond, timeout)
    except RigError:
        raise AssertionError(
            f"{what}: shown={term.eval('nowPlaying.shown')} npY={term.eval('nowPlaying.y')} "
            f"npH={term.eval('nowPlaying.height')} bottom={term.eval('bottomArea.height')} "
            f"miniVisible={term.find('termMini') is not None} depth={term.state()['depth']}"
        ) from None


def test_mini_block_opens_now_playing(term):
    assert term.find("termMini", visible=False) is not None
    assert not term.find("termMini", visible=False).isVisible()
    term.fake_now_playing("Song", "Someone", position_ms=30_000, duration_ms=120_000)
    term.wait_for("termMiniPlay")
    meter = term.get("termMiniMeter")
    assert meter.property("lit") == int(0.25 * meter.property("cells") + 0.5)  # 30 s of 120 s (JS rounds half up)
    # The pages keep clear of the bottom chrome.
    assert term.eval("stack.insetBottom") >= 66
    term.wait_still("termMini")
    term.tap("termMini")
    _wait(term, lambda: term.state()["nowPlaying"], "the mini block did not open Now Playing")
    assert term.eval("win.termPath") == "now playing"
    # The mini block folds away while Now Playing is up; back closes it.
    _wait(term, lambda: term.find("termMini") is None, "mini block still up")
    assert term.find("termBack") is not None
    term.wait_still("nowPlaying")  # it slides up over the bottom bar; tap once it's settled
    term.tap("termBack")
    _wait(term, lambda: not term.state()["nowPlaying"], "back did not close Now Playing")
    term.wait_for("termMiniPlay")


def test_now_playing_is_the_block_layout(term):
    term.fake_now_playing("Song", "Someone", album="An Album", position_ms=30_000, duration_ms=120_000)
    term.wait_for("termMiniPlay")
    term.wait_still("termMini")
    term.tap("termMini")
    _wait(term, lambda: term.state()["nowPlaying"], "the mini block did not open Now Playing")
    term.wait_for("termNpPanel")
    # The classic layout never loads under the look.
    assert term.find("npCover", visible=False) is None
    assert term.find("seekBar", visible=False) is None
    seek = term.get("termNpSeek")
    assert seek.property("lit") == int(0.25 * seek.property("cells") + 0.5)  # a quarter
    # The cover on top, the visualizer under it, then the info and the
    # controls; [lyr] / [vis] swap the visualizer and the lyrics, the queue
    # takes the cover's room too.
    assert term.eval("nowPlaying.surface") == "cover"
    art, title = term.get("termNpArt"), term.get("termNpTitle")
    vis = term.get("termVisualizer")
    assert art.isVisible() and art.width() > term.eval("nowPlaying.width") * 0.8
    art_y = art.mapToScene(QPointF(0, 0)).y()
    assert art_y < vis.mapToScene(QPointF(0, 0)).y() < title.mapToScene(QPointF(0, 0)).y()
    assert term.eval("visualizer.wanted") is True  # bars on screen → engine on
    term.tap("termNpLyr")
    term.wait_until(lambda: term.eval("nowPlaying.surface") == "lyrics")
    term.wait_idle()
    assert term.get("termNpArt").isVisible()  # the cover stays
    assert term.find("termVisualizer") is None
    assert term.eval("visualizer.wanted") is False
    term.tap("termNpVis")
    term.wait_until(lambda: term.eval("nowPlaying.surface") == "cover")
    term.wait_for("termVisualizer")
    # Cast, sleep and lyrics live in the bottom bar's ⋯ on this page.
    assert term.find("termNpInfo") is not None and term.find("termNpTransportBox") is not None
    term.wait_still("nowPlaying")  # it slides up over the bottom bar
    term.tap("termMore")
    term.wait_for("npSheet")
    assert term.find("npSleepRow") is not None
    term.tap("npLyricsRow")
    term.wait_until(lambda: term.eval("nowPlaying.surface") == "lyrics")
    term.wait_idle()
    term.tap("termNpQueue")
    term.wait_until(lambda: term.eval("nowPlaying.surface") == "queue")
    term.wait_idle()
    assert term.find("termNpArt") is None  # the queue takes the cover's room
    assert term.get("termNpQueue").property("glyph") == "art"  # q → art, the way back
    term.tap("termNpQueue")
    term.wait_until(lambda: term.eval("nowPlaying.surface") == "cover")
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
    # Tiles are square, artist portraits too (august, 2026-11-08).
    assert term.get("albumGrid").property("clip") is True
    term.tap("text:Album 001")
    term.wait_for("trackList")
    term.wait_idle()
    assert term.find("termPlayAll") is not None and term.find("playAll") is None
    term.tap("termBack")
    term.wait_idle()
    term.eval("win.showSection('home')")
    term.wait_idle()
    # Home is one block (like the desktop's); its rails are named by labels.
    term.wait_for("homeFrame")
    term.wait_for("rail_label_latest")
    assert term.get("rail_label_latest").property("text") == "recently added"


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
    assert term.eval("win.termPath") == title


def test_blocks_are_outlines_and_frost_rides_the_chrome(term):
    # Blocks have no fill of their own under the look (august, 2026-11-11:
    # thin bezel boxes touching, no extra layer), frosted or not.
    for frosted in (False, True):
        term.eval(f"prefs.setFrosted({'true' if frosted else 'false'})")
        assert term.get("libraryPanel").property("fill").alphaF() == 0.0
    # The chrome rides the frosted panes top and bottom (the bottom one
    # only exists while the mini block does).
    term.fake_now_playing("Song", "Someone", position_ms=30_000, duration_ms=120_000)
    term.wait_for("bottomFrost")
    # Live blur on a GPU renderer; solid under the software one (these
    # offscreen tests get it unless QSG_RHI_BACKEND is set).
    assert term.get("bottomFrost").property("live") is term.eval("win.gpu")
    # Joined: the page's block starts at the top of the screen (no top bar),
    # shares the mini block's top line, and runs to the screen's sides.
    def scene(name):
        it = term.get(name)
        top = it.mapToScene(QPointF(0, 0))
        return top.x(), top.y(), it.width(), it.height()
    bx, by, bw, bh = scene("promptBar")
    px, py, pw, ph = scene("libraryPanel")
    mx, my, mw, mh = scene("termMini")
    assert px == 0 and pw == bw and py <= 0
    assert my + mh == by  # the mini block sits on the bottom bar
    term.wait_until(lambda: scene("libraryPanel")[1] + scene("libraryPanel")[3] == scene("termMini")[1] + 1)
    term.eval("prefs.setFrosted(false)")


def test_mini_block_does_not_pass_touches_to_the_rows_behind(term):
    """A tap on the mini block opens Now Playing and must not also play the
    album row scrolled under it."""
    from tests.test_quick_ui import _Spy

    term.tap("text:Album 002")
    term.wait_for("text:Track 4 of Album 002")
    term.fake_now_playing("Song", "Someone")
    term.wait_for("termMiniPlay")
    term.wait_still("termMini")
    term.wait_idle()  # the album's last row ends up behind the mini block
    spy = _Spy("queue_play_now")
    try:
        mini = term.find("termMini")
        pt = term.point(mini)
        term.touch_tap((pt.x(), pt.y()))  # the title / artist text
        _wait(term, lambda: term.state()["nowPlaying"], "the mini block did not open Now Playing")
        term.wait_idle()
        assert not spy.got["queue_play_now"]
    finally:
        spy.close()


def test_settings_quit_closes_the_app(term, monkeypatch):
    """Settings → Quit jellytoast fully quits (closing the window while music
    plays only hides it)."""
    from PySide6.QtCore import QCoreApplication

    quits = []
    monkeypatch.setattr(QCoreApplication, "quit", staticmethod(lambda: quits.append(1)))
    term.eval("stack.push(settingsPage)")
    term.wait_for("settingsPage")
    term.wait_idle()
    flick = term.get("settingsFlick")
    flick.setProperty("contentY", flick.property("contentHeight") - flick.property("height"))
    term.wait_idle()
    term.tap("quitButton")
    assert quits == [1]


def test_section_menu_rises_from_the_bottom_bar(term):
    """The terminal look's section picker sits on the bottom bar, words
    only, and picking a section switches to it."""
    term.tap("promptPath")
    term.wait_until(lambda: term.eval("navMenu.opened"))
    term.wait_idle()
    assert term.eval("navMenu.y + navMenu.height") == term.eval("termNav.mapToItem(null, 0, 0).y")
    assert term.find("section_artist") is not None
    term.tap("section_artist")
    term.wait_until(lambda: not term.eval("navMenu.visible"))
    assert term.eval("win.section") == "artist"

def test_dialogs_put_cancel_first(term):
    term.eval("stack.push(settingsPage)")
    term.wait_for("settingsPage")
    term.wait_idle()
    term.tap("signOutButton")
    term.wait_for("signOutDialog")
    term.wait_idle()
    cancel = term.point(term.get("dialogButton_cancel"))
    ok = term.point(term.get("dialogButton_ok"))
    assert cancel.x() < ok.x()
    term.tap("dialogButton_cancel")
    term.wait_idle()
    assert term.state()["page"] == "SettingsPage"


def _contrast(a, b) -> float:
    from jellytoast.theme_presets import contrast_ratio

    return contrast_ratio(a.name(), b.name())


def test_buttons_share_one_spelling(term):
    """`[ label ]` everywhere: the kit button, the pill, and [ lyr ]."""
    term.fake_now_playing("Song", "Someone", album="An Album", position_ms=30_000, duration_ms=120_000)
    term.wait_for("termMiniPlay")
    assert term.get("termMiniPrev").property("asciiText") == "[ |< ]"
    term.wait_still("termMini")
    term.tap("termMini")
    _wait(term, lambda: term.state()["nowPlaying"], "the mini block did not open Now Playing")
    term.wait_for("termNpPanel")
    assert term.get("termNpFavorite").property("asciiText") == "[ <3 ]"
    assert term.get("termNpQueue").property("asciiText") == "[ q ]"
    lyr = term.get("termNpLyr")
    assert lyr.property("contentItem").property("text") == "[ lyr ]"
    assert lyr.width() >= 44 and lyr.height() >= 44  # a finger's worth
    # the seek's touch area too, however thin the meter draws
    seek = term.get("termNpSeek")
    assert seek.property("touchHeight") >= 44


def test_transport_is_boxed_keys_sharing_their_lines(term):
    """The cassette transport (PLAN.md §1.5): five outlined keys edge to
    edge, each sharing its side line with the next, play twice as wide and
    filled with the accent."""
    term.fake_now_playing("Song", "Someone", album="An Album", position_ms=30_000, duration_ms=120_000)
    term.wait_for("termMiniPlay")
    term.wait_still("termMini")
    term.tap("termMini")
    _wait(term, lambda: term.state()["nowPlaying"], "the mini block did not open Now Playing")
    term.wait_for("termNpTransport")
    term.wait_still("nowPlaying")
    keys = [term.get(n) for n in ("transportShuffle", "transportPrev", "transportPlay", "transportNext", "transportRepeat")]
    assert all(k.property("boxed") for k in keys)
    assert all(not k.property("asciiText").startswith("[") for k in keys)  # the box is the bracket
    xs = [k.mapToScene(QPointF(0, 0)).x() for k in keys]
    for i in range(4):
        assert abs(xs[i] + keys[i].width() - 1 - xs[i + 1]) < 0.01  # one shared 1 px line
    assert abs(keys[2].width() - 2 * keys[1].width()) < 0.01
    assert keys[2].property("accentCell") is True and keys[1].property("accentCell") is False
    box = term.get("termNpTransportBox")
    assert abs(xs[0] - box.mapToScene(QPointF(0, 0)).x()) < 0.01  # and the box's own outline
    assert abs(xs[4] + keys[4].width() - (box.mapToScene(QPointF(0, 0)).x() + box.width())) < 0.01


@pytest.fixture
def platform_palette():
    """A known platform palette (Breeze Dark's ground, ink and highlight)
    for the system look — the suite's app palette is whatever the last
    theme test left on it."""
    from PySide6.QtGui import QColor, QGuiApplication, QPalette

    saved = QGuiApplication.palette()
    pal = QPalette(saved)
    for role, colour in (
        (QPalette.ColorRole.Window, "#202326"),
        (QPalette.ColorRole.WindowText, "#fcfcfc"),
        (QPalette.ColorRole.Highlight, "#3daee9"),
        (QPalette.ColorRole.HighlightedText, "#fcfcfc"),
        (QPalette.ColorRole.Link, "#1d99f3"),
    ):
        pal.setColor(role, QColor(colour))
    QGuiApplication.setPalette(pal)
    yield pal
    QGuiApplication.setPalette(saved)


@pytest.mark.parametrize("look_name", ["terminal", "classic", "system"])
def test_faint_text_reads_on_the_ground(monkeypatch, request, platform_palette, look_name):
    monkeypatch.setenv("JT_LOOK", look_name)
    rig = request.getfixturevalue("quick")
    theme = rig.engine.rootContext().contextProperty("theme")
    faint, ground = theme.property("textFaint"), theme.property("background")
    assert faint.alpha() == 255
    assert _contrast(faint, ground) >= 4.5


def test_system_look_is_the_classic_layout_in_the_platform_palette(monkeypatch, request, platform_palette):
    from PySide6.QtGui import QGuiApplication, QPalette

    monkeypatch.setenv("JT_LOOK", "system")
    rig = request.getfixturevalue("quick")
    assert rig.eval("theme.look") == "system"
    assert rig.eval("theme.system") is True and rig.eval("theme.terminal") is False
    # the classic chrome and radii
    assert rig.find("topBar") is not None and rig.find("promptBar") is None
    assert rig.eval("theme.radius") == 12
    theme = rig.engine.rootContext().contextProperty("theme")
    pal = QGuiApplication.palette()
    assert theme.property("background").name() == pal.color(QPalette.ColorRole.Window).name() == "#202326"
    assert theme.property("text").name() == "#fcfcfc"
    assert theme.property("accent").name() == pal.color(QPalette.ColorRole.Highlight).name()
    # ...and it is offered in Settings → Look with the others
    prefs = rig.engine.rootContext().contextProperty("prefs")
    assert [o["value"] for o in prefs.property("looks")] == ["terminal", "classic", "system"]
    prefs.setLook("system")
    assert prefs.property("look") == "system"


def test_songs_that_fail_to_load_say_so(term, monkeypatch):
    """Songs and Genres share the album grid's error state: "couldn't reach
    the server" + [ try again ], not a blank block."""
    def down(*a, **k):
        raise ConnectionError("network is unreachable")

    monkeypatch.setattr(term.provider, "get_items", down)
    term.eval("win.showSection('song')")
    term.wait_for("songsFrame")
    term.wait_for("retryButton")
    assert term.get("retryButton").property("shown") == "[ try again ]"


def test_search_album_and_radio_that_fail_say_so(term, monkeypatch):
    """The prompt bar's search, an album's tracks and the station list get
    the same pane when the server can't be reached."""
    def down(*a, **k):
        raise ConnectionError("network is unreachable")

    monkeypatch.setattr(term.provider, "search_all", down)
    monkeypatch.setattr(term.provider, "get_album_tracks", down)
    monkeypatch.setattr(term.provider, "get_internet_radio_stations", down)
    term.tap("text:Album 003")
    term.wait_for("trackList")
    term.wait_for("retryButton")
    assert term.get("retryButton").property("shown") == "[ try again ]"
    term.key("esc")
    term.wait_idle()
    term.eval("win.showSection('radio')")
    term.wait_for("radioFrame")
    term.wait_for("retryButton")
    term.tap("termSearch")
    term.wait_idle()
    term.type("Album 00")
    term.wait_until(lambda: term.get("searchResults").property("model").property("error"))
    term.wait_for("retryButton")
