"""Qt Quick phone front end (M0): bridge models + QML smoke load."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from jellytoast.quick import models as qm


def _albums(n, start=0):
    return [
        {"Id": f"a{i}", "Name": f"Album {i}", "AlbumArtist": "X", "ProductionYear": 2000}
        for i in range(start, start + n)
    ]


@pytest.fixture
def prov(monkeypatch):
    p = MagicMock()
    p.get_items.side_effect = lambda *a, **k: {
        "Items": _albums(min(qm.AlbumsModel.PAGE, 130 - a[3]), a[3])
    }
    p.get_image_url.side_effect = lambda i, kind, px: f"http://s/{i}.jpg"
    monkeypatch.setattr(qm, "_provider", lambda: p)
    # Run "async" work inline.
    monkeypatch.setattr(
        qm.async_io, "run_async", lambda fn, *a, on_result=None, on_error=None: on_result(fn(*a))
    )
    return p


def test_albums_pages_until_short_page(qapp, prov):
    m = qm.AlbumsModel()
    m.reload()
    assert m.rowCount() == 100 and m.canFetchMore()
    m.fetchMore()
    assert m.rowCount() == 130 and not m.canFetchMore()
    idx = m.index(5)
    assert m.data(idx, m.NameRole) == "Album 5"
    assert m.data(idx, m.CoverRole) == "image://cover/a5/512"  # cached by item, not URL
    assert m.data(idx, m.YearRole) == "2000"


def test_stale_page_dropped_after_reload(qapp, prov, monkeypatch):
    pending = []
    monkeypatch.setattr(
        qm.async_io,
        "run_async",
        lambda fn, *a, on_result=None, on_error=None: pending.append(on_result),
    )
    m = qm.AlbumsModel()
    m.reload()
    old = pending.pop()
    m.reload()
    old(_albums(3))  # first generation lands late
    assert m.rowCount() == 0


def test_qml_loads_offscreen(qapp, monkeypatch):
    from jellytoast import quick
    from jellytoast.providers import get_provider

    monkeypatch.setattr(type(get_provider()), "is_authenticated", property(lambda self: False))
    engine = quick.build_engine(qapp, start_core=False)
    roots = engine.rootObjects()
    assert roots, "Main.qml failed to load"
    win = roots[0]
    assert win.findChild(object, "signInPage") is not None  # signed out → sign in
    win.close()
    engine.deleteLater()


# ── M1: album tracks, player controls, icons ──


def _tracks():
    return [
        {
            "Id": "t1",
            "Name": "One",
            "IndexNumber": 1,
            "RunTimeTicks": 1_850_000_000,
            "Artists": ["X"],
            "AlbumArtist": "X",
        },
        {
            "Id": "t2",
            "Name": "Two",
            "IndexNumber": 2,
            "RunTimeTicks": 600_000_000,
            "Artists": ["X", "Guest"],
            "AlbumArtist": "X",
        },
    ]


@pytest.fixture
def bus_spy(qapp):
    from jellytoast.player_state import PlayerBus

    bus = PlayerBus.get()
    got = {"play": [], "shuffle": [], "repeat": [], "seek": []}
    slots = {
        bus.queue_play_now: lambda items, i, ctx: got["play"].append((items, i, ctx)),
        bus.shuffle_changed: lambda on: got["shuffle"].append(on),
        bus.repeat_changed: lambda m: got["repeat"].append(m),
        bus.seek_requested: lambda ms: got["seek"].append(ms),
    }
    for sig, fn in slots.items():
        sig.connect(fn)
    yield got
    for sig, fn in slots.items():
        sig.disconnect(fn)


def test_tracks_model_roles_and_play(qapp, monkeypatch, bus_spy):
    p = MagicMock()
    p.get_album_tracks.return_value = _tracks()
    monkeypatch.setattr(qm, "_provider", lambda: p)
    monkeypatch.setattr(
        qm.async_io, "run_async", lambda fn, *a, on_result=None, on_error=None: on_result(fn(*a))
    )
    m = qm.TracksModel()
    m.load("alb", "The Album")
    assert m.rowCount() == 2
    assert m.data(m.index(0), m.LengthRole) == "3:05"
    assert m.data(m.index(0), m.ArtistRole) == ""  # same as album artist → hidden
    assert m.data(m.index(1), m.ArtistRole) == "X, Guest"
    assert m.summary == "2 songs · 4 min"

    m.play(1)
    items, idx, ctx = bus_spy["play"][-1]
    assert [t["Id"] for t in items] == ["t1", "t2"] and idx == 1
    assert ctx.source_id == "alb" and ctx.source_label == "The Album"

    m.shuffle()
    assert bus_spy["shuffle"][-1] is True and len(bus_spy["play"]) == 2


def test_player_controller_modes_and_seek(qapp, bus_spy):
    from jellytoast.quick.player import PlayerController

    pc = PlayerController()
    pc._on_repeat("off")
    pc.cycleRepeat()
    assert bus_spy["repeat"][-1] == "all"
    pc._on_repeat("one")
    pc.cycleRepeat()
    assert bus_spy["repeat"][-1] == "off"
    pc._on_shuffle(False)
    pc.toggleShuffle()
    assert bus_spy["shuffle"][-1] is True
    pc.seek(42_000)
    assert bus_spy["seek"][-1] == 42_000 and pc.position == 42_000


def test_icon_provider_renders_tinted_glyph(qapp):
    from PySide6.QtCore import QSize

    from jellytoast.quick.icons import IconProvider

    size = QSize()
    pix = IconProvider().requestPixmap("play/ff0000", size, QSize(40, 40))
    assert not pix.isNull() and size == QSize(40, 40)
    img = pix.toImage()
    reds = [
        img.pixelColor(x, y)
        for x in range(40)
        for y in range(40)
        if img.pixelColor(x, y).alpha() > 200
    ]
    assert reds and all(c.red() > 200 and c.green() < 60 for c in reds)


def test_reload_with_view_attached_fetches_page_once(qapp, prov, monkeypatch):
    """endResetModel() makes a view call fetchMore() re-entrantly; reload()
    must not then fetch the same page again (duplicate albums)."""
    pending = []
    monkeypatch.setattr(
        qm.async_io,
        "run_async",
        lambda fn, *a, on_result=None, on_error=None: pending.append((fn, on_result)),
    )
    m = qm.AlbumsModel()
    m.modelReset.connect(lambda: m.fetchMore())  # what GridView does
    m.reload()
    assert len(pending) == 1
    fn, done = pending.pop()
    done(fn())
    assert m.rowCount() == 100


def test_seek_letter_pages_until_found(qapp, monkeypatch):
    """A–Z scrubber: a letter past the loaded rows pages more in, then answers."""
    names = [f"A{i:03d}" for i in range(150)] + [f"M{i:03d}" for i in range(20)]
    p = MagicMock()
    p.get_items.side_effect = lambda *a, **k: {
        "Items": [{"Id": n, "Name": n} for n in names[a[3] : a[3] + a[2]]]
    }
    p.get_image_url.return_value = ""
    monkeypatch.setattr(qm, "_provider", lambda: p)
    monkeypatch.setattr(
        qm.async_io, "run_async", lambda fn, *a, on_result=None, on_error=None: on_result(fn(*a))
    )
    m = qm.LibraryModel(kind="album")
    found = []
    m.letterFound.connect(lambda letter, row: found.append((letter, row)))
    m.reload()
    assert m.rowCount() == 100
    m.seekLetter("M")
    assert found == [("M", 150)] and m.rowCount() == 170
    m.seekLetter("Z")  # past the end → last row
    assert found[-1] == ("Z", 169)


def test_front_end_choice(monkeypatch, isolated_settings):
    """JT_UI forces a front end; otherwise a phone gets the Quick UI by
    default (the classic one if turned off); a desktop / docked never."""
    from jellytoast import quick, touch

    s = isolated_settings
    monkeypatch.setattr(quick, "available", lambda: True)
    monkeypatch.setenv("JT_UI", "quick")
    assert quick.wanted()
    monkeypatch.setenv("JT_UI", "widgets")
    assert not quick.wanted()
    monkeypatch.delenv("JT_UI")
    monkeypatch.setattr(touch, "phone_ui", lambda: True)
    assert s.phone_ui_quick  # never set → on
    assert quick.wanted()
    s.phone_ui_quick = False  # "Use the classic interface"
    assert not quick.wanted()
    s.phone_ui_quick = True
    monkeypatch.setattr(touch, "phone_ui", lambda: False)  # desktop / docked
    assert not quick.wanted()


def test_broken_qml_starts_nothing_and_falls_back(qapp, monkeypatch, tmp_path):
    """A Quick UI that can't load must not have started mpv / media
    controls / scrobbling — app.main then builds the classic window."""
    from jellytoast import quick

    (tmp_path / "Main.qml").write_text("import QtQuick\nThisIsNotAType {}\n")
    monkeypatch.setattr(quick, "QML_DIR", tmp_path)
    started = []
    monkeypatch.setattr(quick, "_start_core", lambda app, core: started.append(1))
    assert quick.run(qapp) is None
    assert started == []


def test_seek_letter_by_album_artist_both_directions(qapp, monkeypatch):
    """A–Z rail in album-artist order jumps by the artist's letter, also Z→A."""
    from jellytoast.settings import get_settings

    artists = ["Air", "Björk", "Caribou", "Daft Punk", "Four Tet"]
    rows = [{"Id": f"a{i}", "Name": f"Z{i}", "AlbumArtist": artists[i // 4]} for i in range(20)]
    s = get_settings()
    saved = (s.library_sort_by, s.library_sort_order)
    p = MagicMock()
    p.get_items.side_effect = lambda *a, **k: {
        "Items": [dict(r) for r in (rows if a[5] == "Ascending" else rows[::-1])][
            a[3] : a[3] + a[2]
        ]
    }
    monkeypatch.setattr(qm, "_provider", lambda: p)
    monkeypatch.setattr(
        qm.async_io, "run_async", lambda fn, *a, on_result=None, on_error=None: on_result(fn(*a))
    )
    try:
        s.library_sort_by, s.library_sort_order = "AlbumArtist,SortName", "ascending"
        m = qm.LibraryModel(kind="album")
        found = []
        m.letterFound.connect(lambda letter, row: found.append((letter, row)))
        m.reload()
        assert m.scrubbable
        m.seekLetter("D")
        assert found[-1] == ("D", 12)  # Daft Punk's first album
        m.setSort("AlbumArtist,SortName", True)  # Z → A
        m.seekLetter("C")
        assert found[-1] == ("C", 8)  # Z→A: Four Tet 0–3, Daft Punk 4–7, Caribou from 8
        m.setSort("DateCreated,SortName", False)
        assert not m.scrubbable
    finally:
        s.library_sort_by, s.library_sort_order = saved


def test_cancel_deferred_image_only_touches_parked_requests(qapp):
    """A scrolled-away tile can withdraw its queued cover download; one
    already on the network (or unknown) is left alone."""
    from jellytoast import ui_helpers as u

    key, w, h, r = "al9|quick", 512, 512, 23
    cache_key = f"{key}|{w}x{h}|r={r}"
    u._deferred_normal[cache_key] = (w, h, r, lambda: None)
    u._inflight_subscribers[cache_key] = [(lambda pix: None, None)]
    try:
        assert u.cancel_deferred_image(key, w, h, r)
        assert cache_key not in u._deferred_normal
        assert cache_key not in u._inflight_subscribers
        assert not u.cancel_deferred_image(key, w, h, r)  # nothing left to withdraw
    finally:
        u._deferred_normal.pop(cache_key, None)
        u._inflight_subscribers.pop(cache_key, None)


def test_covers_request_reports_a_synchronous_cache_hit(qapp, monkeypatch):
    """The image pipeline answers a memory-cache hit inside the call — the
    request must then report ready, not overwrite it with False."""
    from PySide6.QtGui import QPixmap

    import jellytoast.ui_helpers as u
    from jellytoast.quick.covers import Covers

    pix = QPixmap(8, 8)
    pix.fill(0)
    monkeypatch.setattr(u, "load_image_async", lambda key, url, w, h, cb, **kw: cb(pix))
    monkeypatch.setattr(
        "jellytoast.providers.get_provider",
        lambda: type("P", (), {"get_image_url": lambda self, *a: "http://x"})(),
    )
    c = Covers()
    fired = []
    c.ready.connect(fired.append)
    assert c.request("al1/156/78") is True
    assert fired == ["al1/156/78"] and c.cached("al1/156/78")


def test_launcher_picks_the_phone_entry_without_the_desktop_window(monkeypatch):
    """On a phone the launcher starts the Quick UI's own entry: the desktop
    window module (and what it imports) never loads."""
    import sys
    import types

    from jellytoast import launch, quick

    monkeypatch.setattr(launch, "relay_to_running", lambda: False)
    monkeypatch.setattr(quick, "wanted", lambda: True)
    ran = []
    monkeypatch.setattr(quick, "main", lambda: ran.append("quick"))
    stub = types.ModuleType("jellytoast.app")
    stub.main = lambda: ran.append("app")
    monkeypatch.setitem(sys.modules, "jellytoast.app", stub)
    launch.main()
    assert ran == ["quick"]
    monkeypatch.setattr(quick, "wanted", lambda: False)
    launch.main()
    assert ran == ["quick", "app"]


def test_core_starts_once_after_the_first_frame(qapp):
    """mpv / media controls / cast start only after the window has drawn
    (their imports are the slow part of a phone's start), once, on the GUI
    thread — afterRendering itself comes from the render thread."""
    import threading

    from PySide6.QtCore import QCoreApplication, QObject, Signal

    from jellytoast.quick import _FirstFrameRelay

    class _Win(QObject):
        afterRendering = Signal()

    win = _Win()
    ran = []
    _FirstFrameRelay(win, lambda: ran.append(threading.current_thread().name))
    t = threading.Thread(target=lambda: (win.afterRendering.emit(), win.afterRendering.emit()))
    t.start()
    t.join()
    assert ran == []  # not yet: queued onto the GUI thread
    for _ in range(20):
        QCoreApplication.processEvents()
        if ran:
            break
    assert ran == [threading.main_thread().name]


def test_covers_landing_together_are_announced_once(qapp):
    """Tiles hear landed covers as one list per frame (readyMany), not one
    signal per cover each — every waiting tile checks every announcement."""
    import time

    from PySide6.QtGui import QPixmap

    from jellytoast.quick.covers import Covers

    c = Covers()
    batches, singles = [], []
    c.readyMany.connect(batches.append)
    c.ready.connect(singles.append)
    for k in ("a/64", "b/64", "c/64"):
        c._landed(k, QPixmap(8, 8))
    assert singles == ["a/64", "b/64", "c/64"]  # the per-key signal stays
    deadline = time.monotonic() + 1.0
    while not batches and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.005)
    assert batches == [["a/64", "b/64", "c/64"]]
