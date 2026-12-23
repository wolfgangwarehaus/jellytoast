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
