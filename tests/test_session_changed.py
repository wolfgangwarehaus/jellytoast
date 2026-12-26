"""``PlayerBus.session_changed``: both interfaces say so on the bus once a
sign-in or a sign-out is done, so what isn't a window (the browse interface on
D-Bus) can drop what it showed of the old library."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from jellytoast import providers, queue_manager
from jellytoast.player_state import PlayerBus


@pytest.fixture
def heard(qapp, isolated_settings, monkeypatch):
    """Each ``session_changed`` as "was the provider signed in by then"."""
    import jellytoast.scrobble as scrobble
    from jellytoast import offline

    monkeypatch.setattr(scrobble, "refresh_server_scrobble_flags", lambda: None)
    monkeypatch.setattr(offline, "reset_download_queue", lambda: None)
    prov = SimpleNamespace(is_authenticated=False, user_id="user", server_logout=lambda: None)
    monkeypatch.setattr(providers, "get_provider", lambda: prov)
    # Signing out drops the provider for one without credentials.
    monkeypatch.setattr(
        providers, "reset_provider", lambda: setattr(prov, "is_authenticated", False)
    )
    got = []

    def _heard():
        got.append(prov.is_authenticated)

    bus = PlayerBus.get()
    bus.session_changed.connect(_heard)
    yield SimpleNamespace(got=got, provider=prov)
    bus.session_changed.disconnect(_heard)


def test_the_phone_interface_says_so(heard):
    from jellytoast.quick.session import Session

    session = Session()
    heard.provider.is_authenticated = True
    session._signed_in_ok()
    assert heard.got == [True]
    session.signOut()
    assert heard.got == [True, False]


def test_the_desktop_window_says_so(heard, monkeypatch):
    from jellytoast import offline
    from jellytoast.session_controller import _SessionMixin

    monkeypatch.setattr(offline, "reset_after_server_change", lambda: None)
    nothing = SimpleNamespace(setCurrentWidget=lambda _w: None, currentWidget=lambda: None)
    window = SimpleNamespace(
        bus=PlayerBus.get(),
        provider=heard.provider,
        content_stack=nothing,
        login_view=None,
        top_bar=None,
        album_grid=None,
        playlist_grid=None,
        artist_grid=None,
        songs_view=None,
        genres_view=None,
        suggestions_view=None,
        _refresh_provider_refs=lambda: None,
        _refresh_library_selection=lambda: None,
        _route_home=lambda: None,
        _retry_empty_native_views=lambda skip=None: None,
    )
    # Its sign-in drops the provider too, for one that reads the new login.
    monkeypatch.setattr(
        providers, "reset_provider", lambda: setattr(heard.provider, "is_authenticated", True)
    )
    _SessionMixin._on_native_signed_in(window)
    assert heard.got == [True]

    monkeypatch.setattr(
        providers, "reset_provider", lambda: setattr(heard.provider, "is_authenticated", False)
    )
    _SessionMixin._on_sign_out_requested(window)
    assert heard.got == [True, False]


def test_the_phones_player_asks_the_new_server(qapp, isolated_settings, monkeypatch):
    """Signed out the app has a Jellyfin provider. After a first sign-in to
    Navidrome the queue still built its stream addresses with that one."""
    from jellytoast import quick

    monkeypatch.setattr(PlayerBus, "_instance", None)
    monkeypatch.setattr(providers, "_PROVIDER", None)
    core = {"queue": queue_manager.QueueManager(), "mpv": SimpleNamespace(api=None)}
    quick._follow_session(core)
    assert core["queue"].api.kind == "jellyfin"

    isolated_settings.provider_kind = "subsonic"
    providers.reset_provider()
    PlayerBus.get().session_changed.emit()
    assert core["queue"].api.kind == "subsonic"
    assert core["mpv"].api is core["queue"].api is providers.get_provider()
