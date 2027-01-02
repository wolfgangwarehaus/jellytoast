"""``jellytoast --play-on NAME LINK``: a link played on a speaker."""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from jellytoast import links
from jellytoast import single_instance_msg as msg
from jellytoast.player_state import NowPlaying, PlayerBus, set_now_playing
from jellytoast.quick import cast as qc

LINK = "jellytoast://album/abc"


def test_only_a_launch_option_names_a_speaker():
    assert links.play_on(["jt", "--play-on", "Home group", LINK]) == "Home group"
    assert links.play_on(["jt", "--background", "--play-on", "Home group", LINK]) == "Home group"
    # what the link handler can pass: one address, nothing else
    for argv in (["jt", LINK], ["jt", "--play-on"], ["jt", "--play-on", LINK], ["jt", "--play-on", "Home"],
                 ["jt", "--play-on", "a\nb", LINK], ["jt", f"{LINK}?--play-on=Home"]):
        assert links.play_on(argv) == "", argv


@pytest.mark.parametrize("quiet", [False, True])
def test_the_speaker_travels_with_the_link(monkeypatch, quiet):
    monkeypatch.setattr(sys, "argv", ["jt", "--play-on", "Küche", LINK])
    said = msg.quiet_message() if quiet else msg.launch_message()
    assert msg.is_quiet(said) is quiet
    assert msg.parse_launch_link(said) == ("album", "abc")
    assert msg.parse_play_on(said) == "Küche"
    monkeypatch.setattr(sys, "argv", ["jt", LINK])
    assert msg.quiet_message() == msg.QUIET_MESSAGE
    assert msg.parse_play_on(msg.launch_message()) == ""


@pytest.mark.parametrize("quiet", [False, True])
def test_a_running_copy_is_asked_to_play(qapp, monkeypatch, quiet):
    import uuid

    from PySide6.QtTest import QSignalSpy

    from jellytoast.single_instance import SingleInstance

    key = "t" + uuid.uuid4().hex[:8]
    first, second = SingleInstance(key), SingleInstance(key, quiet=quiet)
    try:
        assert first.acquire() is True
        play, opened, raised = (QSignalSpy(s) for s in (first.play_on_requested, first.open_requested, first.raise_requested))
        monkeypatch.setattr(sys, "argv", ["jt", "--play-on", "Home group", LINK])
        assert second.acquire() is False
        if play.count() == 0:
            play.wait(3000)
        assert list(play.at(0)) == ["album", "abc", "Home group", not quiet]
        assert opened.count() == 0 and raised.count() == (0 if quiet else 1)
    finally:
        if first._mem is not None:
            first._mem.detach()


class Manager:
    """Finds its speakers at the first scan; ``answers``: whether they connect."""

    def __init__(self, names, answers=True):
        self.found = [SimpleNamespace(name=n, uuid="u-" + n, device_type=qc_type(), cast_type="group") for n in names]
        self.active_cast, self._on_update, self.answers, self.connected = None, None, answers, []

    def set_devices_callback(self, cb):
        self._on_update = cb

    def get_all_devices(self):
        return []

    def discover_all(self):
        self._on_update(self.found)

    def connect_to_chromecast_async(self, dev, on_done):
        self.connected.append(dev.name)
        if self.answers:
            self.active_cast = dev
        on_done(self.answers)

    def start_track(self, *a, **k):
        raise AssertionError("the song that played must not move to the speaker")


def qc_type():
    from jellytoast.cast_manager import CastType

    return CastType.CHROMECAST


@pytest.fixture
def play_on(qapp, monkeypatch):
    monkeypatch.setattr(qc.Cast, "_enabled", lambda self: True)
    monkeypatch.setattr(qc.Cast, "FIND_MS", 800)
    set_now_playing(NowPlaying(item_id="old", stream_url="http://s/old"))
    seen = SimpleNamespace(played=0, failed=[], stopped=0)

    def played():
        seen.played += 1

    def stopped():
        seen.stopped += 1

    PlayerBus.get().stop_requested.connect(stopped)

    def go(manager, name="Home group", late=False):
        cast = qc.Cast(None if late else manager)
        cast.failed.connect(seen.failed.append)
        cast.play_on(name, played)
        if late:
            assert not manager.connected
            cast.attach(manager)
        import time

        end = time.monotonic() + 2.5
        while time.monotonic() < end and not (seen.played or seen.failed):
            qapp.processEvents()
            time.sleep(0.01)
        return seen

    yield go
    PlayerBus.get().stop_requested.disconnect(stopped)
    set_now_playing(NowPlaying())


@pytest.mark.parametrize("late", [False, True])
def test_the_speaker_is_found_then_plays(play_on, late):
    m = Manager(["Kitchen", "Home group"])
    seen = play_on(m, late=late)
    assert m.connected == ["Home group"] and seen.played == 1 and not seen.failed and seen.stopped == 1


def test_nothing_plays_without_the_speaker(play_on):
    seen = play_on(Manager(["Kitchen"]))
    assert seen.played == 0 and len(seen.failed) == 1 and seen.stopped == 0


def test_nothing_plays_when_it_does_not_answer(play_on):
    seen = play_on(Manager(["Home group"], answers=False))
    assert seen.played == 0 and len(seen.failed) == 1


def test_who_asked_hears_why_it_does_not_play(qapp, monkeypatch):
    monkeypatch.setattr(qc.Cast, "_enabled", lambda self: True)
    monkeypatch.setattr(qc.Cast, "FIND_MS", 800)
    cast, said, started = qc.Cast(Manager(["Home group"], answers=False)), [], []
    cast.play_on("Home group", lambda: started.append(1), said.append)
    assert len(said) == 1 and said[0] and not started
    # two at once: the first hears that it was the other's turn
    cast = qc.Cast(None)
    cast.play_on("Kitchen", lambda: started.append(1), said.append)
    cast.play_on("Home group", lambda: started.append(2), said.append)
    assert len(said) == 2 and not started
    cast.attach(Manager(["Kitchen", "Home group"]))
    import time

    end = time.monotonic() + 2
    while time.monotonic() < end and not started:
        qapp.processEvents()
        time.sleep(0.01)
    assert started == [2] and len(said) == 2
    monkeypatch.setattr(qc.Cast, "_enabled", lambda self: False)
    cast.play_on("Kitchen", lambda: started.append(3), said.append)
    assert len(said) == 3 and started == [2]


def test_come_home_stops_the_speaker_first(qapp):
    heard, bus = [], PlayerBus.get()
    manager = Manager(["Kitchen"])
    manager.stop_cast = lambda: heard.append("off")
    cast = qc.Cast(manager)

    def stopped():
        heard.append("stop")

    bus.stop_requested.connect(stopped)
    try:
        cast.come_home()
        assert heard == []  # it was here all along
        cast._on_started("Kitchen")
        cast.come_home()
        assert heard == ["stop", "off"] and cast.active == ""
    finally:
        bus.stop_requested.disconnect(stopped)


def test_the_full_player_opens_once_it_has_the_track(qapp, monkeypatch):
    from jellytoast import quick
    from jellytoast.providers import get_provider

    monkeypatch.setattr(type(get_provider()), "is_authenticated", property(lambda self: False))
    set_now_playing(NowPlaying())
    engine = quick.build_engine(qapp, start_core=False)
    win, bridge = engine.rootObjects()[0], engine._jt_keep[1]
    page = win.findChild(object, "nowPlaying")

    def track(np):
        set_now_playing(np)
        bridge["player"].changed.emit()
        qapp.processEvents()

    try:
        track(NowPlaying(item_id="a", title="A", stream_url="http://s/a"))
        assert page.property("shown") is False  # a track alone doesn't open it
        track(NowPlaying())
        bridge["actions"].playerWanted.emit()
        assert page.property("shown") is False
        track(NowPlaying(item_id="b", title="B", stream_url="http://s/b"))
        assert page.property("shown") is True
    finally:
        set_now_playing(NowPlaying())
        win.close()
        engine.deleteLater()


def test_a_link_opens_the_player(qapp, monkeypatch):
    from jellytoast.quick.actions import Actions

    for text in ("jellytoast://player", "jellytoast:player/"):
        assert links.parse(text) == ("player", "")
    assert links.parse("jellytoast://player/abc") is None
    monkeypatch.setattr(sys, "argv", ["jt", "jellytoast://player"])
    assert msg.parse_launch_link(msg.launch_message()) == ("player", "")
    # there is nothing in it to play on a speaker
    assert links.play_on(["jt", "--play-on", "Home", "jellytoast://player"]) == ""
    actions, asked = Actions(), []
    actions.playerWanted.connect(lambda: asked.append("player"))
    actions.openRequested.connect(lambda *a: asked.append(a))
    actions.open_link("player", "")
    assert asked == ["player"]
