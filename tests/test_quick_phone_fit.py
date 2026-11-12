"""Phone UI fit, QA 2026-10-27 (august's phone + the mobile QA pass):
whole tiles on the Home rails, Radio's actions fitting 360 px, icons at
their own size, empty artist pages without dead buttons, landscape
Now Playing side by side and grids that fit the height."""

from __future__ import annotations


def _settle(quick, w, h):
    quick.window.resize(w, h)
    quick.wait_idle()


def _section(quick, key):
    quick.eval(f"win.showSection('{key}')")
    quick.wait_idle()


def test_home_rails_show_whole_tiles_and_a_peek(quick):
    """Two whole tiles centred, a slice of the neighbours past each side,
    and the SAME position before any scroll, after a swipe and at the end
    (august: "everything always lined up")."""
    for w in (360, 412):
        _settle(quick, w, 800)
        _section(quick, "home")
        rail = quick.wait_for("rail_latest")
        cols, tile = rail.property("cols"), rail.property("tileW")
        sp, cx = rail.property("spacing"), rail.property("centredX")
        assert cols == 2
        # Centred: equal room either side of the pair.
        assert abs(cx - (w - cols * tile - (cols - 1) * sp - cx)) < 1
        assert 0.12 * tile < cx - sp < 0.25 * tile  # the visible peek
        # The start IS the centred position: margins == the centred offset.
        assert rail.property("leftMargin") == cx == rail.property("rightMargin")
        assert abs(rail.property("contentX") + cx) < 1


def test_radio_actions_fit_a_360px_phone(quick):
    _settle(quick, 360, 720)
    _section(quick, "radio")
    a, b = quick.wait_for("browsePopular"), quick.wait_for("addStation")
    assert a.property("compact") and b.property("compact")
    left = a.mapToItem(None, 0, 0).x()
    right = b.mapToItem(None, b.width(), 0).x()
    assert left >= 0 and right <= 360
    _settle(quick, 600, 900)
    assert not quick.get("browsePopular").property("compact")  # room again


def test_icons_report_their_own_size_to_layouts(quick):
    # A bare Image reported size × screen scale; at 2.5× the cast sheet's
    # icons laid out at ~60 px. Icon is an Item now: implicit == size.
    icons = [i for i in quick.items() if i.metaObject().className().startswith("Icon_")]
    assert icons
    for i in icons:
        assert i.implicitWidth() == i.property("size")


def test_now_playing_is_side_by_side_in_landscape(quick):
    quick.fake_now_playing("Song", "Someone", "Album 004", album_id="al4")
    quick.eval("nowPlaying.open()")
    quick.wait_idle()
    _settle(quick, 780, 360)
    cover = quick.get("npCover")
    seek = quick.get("seekBar")
    c = cover.mapToItem(None, 0, 0)
    s = seek.mapToItem(None, 0, 0)
    assert cover.width() > 120  # the cover is there, not squeezed out
    assert s.x() > c.x() + cover.width()  # controls to its right
    _settle(quick, 402, 874)
    s = quick.get("seekBar").mapToItem(None, 0, 0)
    c = quick.get("npCover").mapToItem(None, 0, 0)
    assert s.y() > c.y() + quick.get("npCover").height()  # portrait: below it


def test_landscape_grid_tiles_fit_the_height(quick):
    _settle(quick, 780, 360)
    _section(quick, "album")
    grid = quick.wait_for("albumGrid")
    # Old: 3 columns, ~298 px tiles in a ~304 px page — titles off screen.
    assert grid.property("cellHeight") < 0.85 * grid.height()


def test_cover_cache_follows_the_servers_art_version(qapp, monkeypatch):
    """A picture replaced on the server showed the old (cached) one forever:
    covers were cached by item id alone. The art version now rides in the
    identity, so new art lands on a fresh cache slot; the URL still asks
    for the plain item id."""
    from jellytoast.quick import covers as cv

    assert cv.cover_source("ar-1", 256) == "image://cover/ar-1/256"
    assert cv.cover_source("ar-1", 256, "ar-1_abc") == "image://cover/ar-1@ar-1_abc/256"
    assert cv.cover_source("", 256, "x") == ""

    asked, keys = [], []

    class _Prov:
        def get_image_url(self, item_id, *_a):
            asked.append(item_id)
            return "http://x/img"

    monkeypatch.setattr("jellytoast.providers.get_provider", lambda: _Prov())
    urls = []
    monkeypatch.setattr(
        "jellytoast.ui_helpers.load_image_async",
        lambda key, url, *a, **k: (keys.append(key), urls.append(url)),
    )
    c = cv.Covers()
    c.request("ar-1@ar-1_new/256/12")
    assert keys == ["ar-1@ar-1_new|quick"]
    # The URL is built only when the network is needed (a function).
    assert asked == []
    assert urls[0]() == "http://x/img"
    assert asked == ["ar-1"]


def test_shuffle_follows_the_page_its_menu_is_opened_on(quick, fake_provider, monkeypatch):
    """⋮ → Shuffle shuffled the whole library even on a genre page; there
    it now reads "Shuffle <genre>" and shuffles that genre's songs."""
    from jellytoast.player_state import PlayerBus

    asked = []
    real = fake_provider.get_items

    def spy(*a, **k):
        asked.append((a[1] if len(a) > 1 else k.get("item_type"), k.get("genre_ids", "")))
        return real(*a, **k)

    monkeypatch.setattr(fake_provider, "get_items", spy)
    got = []
    slot = lambda items, i, ctx: got.append(ctx)  # noqa: E731
    PlayerBus.get().queue_play_now.connect(slot)
    try:
        quick.eval("win.openItem('genre', {id: 'Pop', name: 'Pop'})")
        quick.wait_idle()
        quick.tap("moreButton")
        row = quick.wait_for("shuffleAllRow")
        assert row.property("text") == "Shuffle Pop"
        quick.tap("shuffleAllRow")
        quick.wait_until(lambda: got)
        assert ("Audio", "Pop") in asked
        assert got[-1].source_label == "Pop"
        # A plain section keeps the whole-library shuffle.
        quick.key("esc")
        quick.eval("win.showSection('album')")
        quick.wait_idle()
        quick.tap("moreButton")
        assert quick.wait_for("shuffleAllRow").property("text") == "Shuffle all"
    finally:
        PlayerBus.get().queue_play_now.disconnect(slot)
