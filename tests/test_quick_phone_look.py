"""The phone's own look (theme.phone): the terminal look while it follows a
phone theme. Its header, bar, sidebar and sheets, per sizzlin-fajita's
DESIGN.md, in both of the phone's feels."""

from __future__ import annotations

import json

import pytest
from PySide6.QtCore import QPointF

from tests.test_look_follow import PHONE

TOKENS = {
    "font_size": 9.0,
    "type_label": 0.9,
    "type_heading": 1.25,
    "pitch": 40,
    "quick": 120,
    "slow": 220,
}


@pytest.fixture
def follow(monkeypatch):
    """follow(layered, back_swipe): what the next ``quick`` rig will follow."""
    from jellytoast import look_follow
    from jellytoast.quick import theme

    def start(layered: bool, back_swipe: bool = True):
        tokens = dict(TOKENS, layered=layered, radius_large=18 if layered else 0)
        look = look_follow.parse(json.dumps(dict(PHONE, tokens=tokens)))
        monkeypatch.setenv("JT_LOOK", "terminal")
        monkeypatch.setattr(look_follow, "active", lambda: look)
        monkeypatch.setattr(theme, "_back_swipe", lambda: back_swipe)

    return start


@pytest.fixture(params=[True, False], ids=["layered", "flat"])
def phone(request, follow):
    follow(request.param)
    q = request.getfixturevalue("quick")
    assert q.eval("theme.phone") is True and q.eval("theme.layered") is request.param
    q.wait_for("text:Album 001")
    return q


def _box(q, target):
    it = q.get(target)
    p = it.mapToScene(QPointF(0, 0))
    return p.x(), p.y(), p.x() + it.width(), p.y() + it.height()


def test_header_says_where_you_are(phone):
    # 100 of the 150 albums are here: no count until it is the whole list's.
    assert (phone.eval("win.headTitle"), phone.eval("win.headValue")) == ("albums", "")
    phone.eval("win.showSection('genre')")
    phone.wait_until(lambda: phone.eval("win.headValue") == "4")
    phone.eval("win.showSection('album')")
    phone.wait_for("text:Album 001")
    phone.wait_idle()
    phone.tap("text:Album 001")
    phone.wait_for("trackList")
    phone.wait_idle()
    assert phone.eval("win.headTitle") == "Album 001"  # an album's name stays as written


def test_back_on_a_first_page_opens_the_sidebar(phone):
    assert (
        phone.find("termBack") is None and phone.find("promptPath") is None
    )  # the swipe does both
    phone.key("back")
    phone.wait_until(lambda: phone.eval("win.sectionSheet.opened"))
    phone.wait_still("section_home")
    assert (
        _box(phone, "section_home")[1] > _box(phone, "section_album")[1]
    )  # built up from the foot
    phone.tap("section_radio")
    phone.wait_until(
        lambda: phone.eval("win.section") == "radio" and not phone.eval("win.sectionSheet.visible")
    )
    phone.key("back")
    phone.wait_until(lambda: phone.eval("win.sectionSheet.opened"))
    phone.key("back")  # …and closes it again
    phone.wait_until(lambda: not phone.eval("win.sectionSheet.visible"))
    assert phone.eval("win.visible") is True


def test_without_the_back_swipe_the_bar_has_its_buttons(request, follow):
    follow(True, back_swipe=False)
    q = request.getfixturevalue("quick")
    q.wait_for("text:Album 001")
    q.tap("promptPath")
    q.wait_until(lambda: q.eval("win.sectionSheet.opened"))
    q.key("back")
    q.wait_until(lambda: not q.eval("win.sectionSheet.visible"))
    q.tap("text:Album 001")
    q.wait_for("trackList")
    q.wait_idle()
    q.tap("termBack")
    q.wait_idle()
    assert q.eval("stack.depth") == 1


def test_an_albums_actions_are_in_the_bar(phone):
    phone.tap("text:Album 001")
    phone.wait_for("trackList")
    phone.wait_idle()
    phone.wait_until(lambda: phone.eval("win.page.barPrimary !== null"))
    main = phone.eval("win.page.barPrimary.name")
    names = phone.eval("win.page.barActions.map(a => a.name).join(' ')").split()
    right = max(_box(phone, n)[2] for n in [*names, "termSearch", "termMore"])
    assert _box(phone, main)[0] >= right - 1  # the one main action, at the right end


def test_dialogs_are_sheets_with_the_buttons_under_the_content(phone):
    phone.eval("win.showSection('radio')")
    phone.wait_idle()
    phone.tap("addStation")
    phone.wait_until(lambda: phone.eval("win.openPopups.length === 1 && win.openPopups[0].opened"))
    win_w, win_h = phone.eval("win.width"), phone.eval("win.height")
    cancel, save = _box(phone, "dialogButton_cancel"), _box(phone, "dialogButton_save")
    fields = [_box(phone, n) for n in ("stationName", "stationUrl")]
    assert max(f[3] for f in fields) <= cancel[1]
    assert cancel[0] == 0 and abs(cancel[2] - win_w / 2) <= 1 and abs(save[2] - win_w) <= 1
    assert win_h - save[3] <= 12


def _typing(q):
    return q.eval("!!win.activeFocusItem && win.activeFocusItem.cursorPosition !== undefined")


def test_the_search_field_lets_go_of_the_keyboard(phone):
    """Hidden, it kept the focus: the keyboard stayed up over every page
    after, and a dialog that closed gave the focus back to it."""
    phone.tap("termSearch")
    phone.wait_until(lambda: _typing(phone))
    phone.key("back")
    phone.wait_until(lambda: not phone.eval("win.onSearchPage"))
    phone.wait_idle()
    assert not _typing(phone)
    phone.eval("playlistDialogs.rename({ id: 'pl1', name: 'Playlist 1' })")
    phone.wait_until(lambda: phone.eval("win.openPopups.length === 1 && win.openPopups[0].opened"))
    assert _typing(phone)
    phone.key("back")
    phone.wait_until(lambda: phone.eval("win.openPopups.length") == 0)
    phone.wait_idle()
    assert not _typing(phone)


def test_the_terminal_look_alone_keeps_its_own_controls(monkeypatch, request):
    monkeypatch.setenv("JT_LOOK", "terminal")
    q = request.getfixturevalue("quick")
    assert q.eval("theme.phone") is False
    assert q.find("phoneHeader") is None and q.find("termHome") is not None
    q.key("back")
    assert q.eval("win.openPopups.length") == 0  # no sidebar


def test_a_dialogs_buttons_never_cover_what_it_asks(quick):
    """With a second child in the content the dialog took it for 0 px high."""
    quick.eval("playlistDialogs.confirmDelete({ id: 'pl1', name: 'Playlist 1' })")
    quick.wait_until(lambda: quick.eval("win.openPopups.length === 1 && win.openPopups[0].opened"))
    assert quick.eval("win.openPopups[0].contentHeight") >= 16
    assert quick.eval("win.openPopups[0].availableHeight >= win.openPopups[0].contentHeight")


# ── sideways: the list and what's open from it, side by side ──────────────


def _turn(q, sideways: bool):
    q.window.resize(*((753, 328) if sideways else (402, 874)))
    q.wait_until(lambda: q.eval("win.sideways") is sideways)
    q.wait_idle()


def _open(q, name: str):
    q.tap("text:" + name)
    q.wait_until(
        lambda: (
            q.eval("win.front.currentItem.album ? win.front.currentItem.album.name : ''") == name
        )
    )
    q.wait_idle()


def _first(q, view: str) -> int:
    """The first album in sight in the list ("libraryList") or the covers."""
    return q.eval(
        f"(v => v.indexAt(v.width / 4, v.contentY + v.topMargin + 12))"
        f"(stack.currentItem.children.find(c => c.objectName === '{view}'))"
    )


def _grid(q):
    return q.eval("stack.currentItem.children.find(c => c.objectName === 'albumGrid').contentY")


def test_sideways_an_album_opens_beside_the_list(phone):
    _turn(phone, True)
    assert phone.eval("win.split") is True and phone.find("nothingOpen") is not None
    _open(phone, "Album 001")
    assert phone.find("nothingOpen") is None
    left, right = _box(phone, "libraryList"), _box(phone, "trackList")
    assert left[0] == 0 and 280 <= left[2] <= 400
    assert right[0] == left[2] and right[2] == phone.eval("win.width")
    assert phone.eval("[win.headTitle, stack.openKey.split(':')[0]].join()") == "albums,album"
    assert phone.get("itemHeader").property("title") == "Album 001"
    # Each pane has its own bar, inside it.
    assert _box(phone, "promptBar")[2] <= left[2] <= _box(phone, "itemBar")[0]
    # Another from the list takes its place; Back empties the pane, not the list.
    _open(phone, "Album 002")
    assert phone.eval("[stack.depth, aside.depth].join()") == "1,1"
    phone.key("back")
    phone.wait_until(lambda: phone.find("nothingOpen") is not None)
    assert phone.eval("[stack.depth, aside.depth, stack.openKey].join()") == "1,0,"
    phone.key("back")  # nothing open: the first page's back
    phone.wait_until(lambda: phone.eval("win.sectionSheet.opened"))


def test_turning_keeps_the_list_the_item_and_their_places(phone):
    phone.eval("stack.currentItem.goTo(40)")
    phone.wait_idle()
    before = _grid(phone)
    assert before > 0
    _open(phone, "Album 041")
    assert phone.eval("win.split") is False and phone.find("nothingOpen") is None
    phone.eval("aside.currentItem.title = 'the same page'")
    _turn(phone, True)
    assert phone.eval("[aside.currentItem.title, win.split].join()") == "the same page,true"
    assert _first(phone, "libraryList") == 40  # the list, still at the open one
    _turn(phone, False)
    assert phone.eval("[aside.currentItem.title, win.split].join()") == "the same page,false"
    assert phone.eval("win.headTitle") == "Album 041"
    phone.key("back")
    phone.wait_until(lambda: phone.eval("aside.depth") == 0)
    phone.wait_idle()
    assert _first(phone, "albumGrid") == 40 and abs(_grid(phone) - before) < 1


def test_every_tile_shows_its_own_album(phone):
    # Tiles set aside for reuse came back at the top with what they showed before.
    wrong = """(function() {
        var page = stack.currentItem
        var view = page.children.find(c => c.objectName === (page.listMode ? 'libraryList' : 'albumGrid'))
        var tiles = view.contentItem.children.filter(c => c.itemId !== undefined && c.visible)
        return [tiles.length > 3, tiles.filter(c => c.name !== page.lib.get(c.index).name)
                                       .map(c => c.index + ' ' + c.name).join()].join(' ')
    })()"""
    phone.eval("win.showSection('album')")
    phone.wait_idle()
    for sideways in (True, False, True, False):
        _turn(phone, sideways)
        assert phone.eval(wrong) == "true ", f"sideways: {sideways}"
    for mode in ("list", "grid"):
        phone.eval(f"prefs.setViewMode('{mode}')")
        phone.wait_idle()
        assert phone.eval(wrong) == "true ", mode
    for y in (3000, 0):
        phone.eval(
            f"(v => v.contentY = v.originY - v.topMargin + {y})"
            f"(stack.currentItem.children.find(c => c.objectName === 'albumGrid'))"
        )
        phone.wait_idle()
    _open(phone, "Album 001")
    phone.eval("win.closePage()")
    phone.wait_idle()
    assert phone.eval(wrong) == "true ", "back from an album"


def test_turning_leaves_a_list_at_its_top_there(phone):
    for section, view in (
        ("album", "albumGrid"),
        ("artist", "libraryGrid"),
        ("favorite", "libraryGrid"),
    ):
        phone.eval(f"win.showSection('{section}')")
        phone.wait_idle()
        for sideways in (True, False, True, False):
            _turn(phone, sideways)
        at = phone.eval(
            f"(v => v.contentY - v.originY + v.topMargin)"
            f"(stack.currentItem.children.find(c => c.objectName === '{view}'))"
        )
        assert abs(at) < 1, section


def test_sideways_a_page_that_opens_nothing_has_the_whole_width(phone):
    _turn(phone, True)
    for section in ("song", "radio"):
        phone.eval(f"win.showSection('{section}')")
        phone.wait_idle()
        assert phone.eval("win.split") is False
        assert _box(phone, "stack")[2] == phone.eval("win.width")
        phone.eval("win.openSettings()")  # nor does the page under it change shape
        phone.wait_idle()
        assert phone.eval("[win.paned, win.page.objectName].join()") == "false,settingsPage"
        phone.key("back")
        phone.wait_until(lambda: not phone.eval("win.deep"))
    phone.eval("win.showSection('album')")
    phone.wait_for("text:Album 001")
    phone.eval("win.openSettings()")
    phone.wait_idle()
    assert phone.eval("[win.split, stack.width < 400].join()") == "false,true"
    phone.key("back")
    phone.wait_until(lambda: phone.eval("win.split"))
    _open(phone, "Album 001")
    phone.eval("stack.currentItem.goTo(30)")
    phone.eval("win.openSettings()")
    phone.wait_idle()
    assert phone.eval("[win.split, win.page.objectName].join()") == "false,settingsPage"
    phone.key("back")  # …and the album is back beside its list
    phone.wait_until(lambda: phone.eval("win.split"))
    assert _first(phone, "libraryList") == 30
    assert phone.get("itemHeader").property("title") == "Album 001"


def test_sideways_a_search_keeps_its_results_beside_what_they_open(phone):
    _turn(phone, True)
    phone.tap("termSearch")
    phone.wait_until(lambda: _typing(phone))
    phone.type("Album 00")
    phone.wait_for("text:Album 001")
    phone.wait_idle()
    _open(phone, "Album 001")
    assert phone.eval("[win.split, win.onSearchPage, aside.depth].join()") == "true,true,1"
    _turn(phone, False)  # the album over the results; back on them the words are still there
    assert phone.eval("win.headTitle") == "Album 001"
    phone.key("back")
    phone.wait_until(lambda: phone.eval("win.onSearchPage"))
    assert phone.get("promptField").property("text") == "Album 00"


def test_now_playing_opens_an_album_over_the_open_one(phone):
    _turn(phone, True)
    _open(phone, "Album 001")
    phone.eval("nowPlaying.goToAlbum({ id: 'other', name: 'Elsewhere', artist: '' })")
    phone.wait_idle()
    assert phone.eval("[stack.depth, aside.depth].join()") == "1,2"
    phone.key("back")
    phone.wait_idle()
    assert phone.get("itemHeader").property("title") == "Album 001"


def test_sideways_the_player_stands_beside_the_items_bar(phone):
    phone.fake_now_playing("A song", "Somebody", "Album 001", duration_ms=1000, playing=False)
    _turn(phone, True)
    assert phone.find("termMini") is None or phone.eval("bottomArea.pair") is False
    empty = _box(phone, "itemStrip")
    _open(phone, "Album 001")
    strip, bar = _box(phone, "itemStrip"), _box(phone, "itemBar")
    assert strip[0] == empty[0] and strip[2] <= bar[0] and strip[1] == bar[1]
    assert phone.find("termMiniPlay") is not None
    phone.eval("nowPlaying.open()")
    phone.wait_until(lambda: phone.eval("nowPlaying.shown"))
    phone.wait_idle()
    assert phone.find("itemBar") is None  # its own bar, across
    assert _box(phone, "promptBar")[2] > 700


def test_a_list_is_where_you_left_it(quick):
    """Hidden under an album the grid lost its model, and its place with it."""
    quick.wait_for("text:Album 001")
    quick.eval("stack.currentItem.goTo(40)")
    quick.wait_idle()
    before = _grid(quick)
    assert before > 0
    quick.eval("win.openItem('album', albums.get(40), stack)")
    quick.wait_until(lambda: quick.eval("win.deep"))
    quick.wait_idle()
    quick.eval("win.back()")
    quick.wait_until(lambda: not quick.eval("win.deep"))
    quick.wait_idle()
    assert abs(_grid(quick) - before) < 1
