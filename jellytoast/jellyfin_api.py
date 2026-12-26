"""
Jellyfin REST API client.
Supports library browsing, music navigation (artists/albums/tracks),
direct audio streams (bit-perfect), HLS video, lyrics, and playback reporting.
"""

import copy
import logging
import re
import threading
from collections import OrderedDict
from typing import Any, Dict, List, Optional, Tuple

import requests

from jellytoast.settings import get_settings
from jellytoast.version import __version__

logger = logging.getLogger(__name__)


CLIENT_NAME = "jellytoast"
CLIENT_VERSION = __version__  # shown in the server's dashboard, next to the device
DEVICE_NAME = "jellytoast Desktop"

_accept_language_cache: Optional[str] = None


def _accept_language() -> str:
    """Accept-Language for Jellyfin (honored from 12.0, ignored before), so
    server-generated strings match the UI. Only a language we ship a catalog
    for — otherwise the UI is English and so is the server. The language
    switch is restart-applied, so resolve once."""
    global _accept_language_cache
    if _accept_language_cache is None:
        lang = ""
        try:
            from jellytoast.i18n import SHIPPED_LANGUAGES, resolved_language

            lang = resolved_language()
            if lang not in {code for code, _, _ in SHIPPED_LANGUAGES}:
                lang = ""
        except Exception:
            lang = ""
        _accept_language_cache = f"{lang}, en;q=0.8" if lang else "en"
    return _accept_language_cache


def _parse_version(v: str) -> Optional[Tuple[int, ...]]:
    """"10.11.6" → (10, 11, 6); None for an empty/unparseable string."""
    try:
        return tuple(int(p) for p in (v or "").split(".")[:3]) or None
    except ValueError:
        return None


# Jellyfin 10.9 moved the per-user routes (/Users/{id}/Items, /Views,
# /FavoriteItems, …) to user-implicit ones (/Items, /UserViews,
# /UserFavoriteItems, …) and dropped the old forms from the OpenAPI spec.
# Jellyfin 12's API policy says off-spec routes can disappear in any major
# release without notice, so callers use the modern paths and only servers
# older than 10.9 get them mapped back — (method or None for any, pattern,
# legacy template with {uid} and the pattern's groups).
_MODERN_TO_LEGACY = (
    ("GET", re.compile(r"/UserViews"), "/Users/{uid}/Views"),
    ("GET", re.compile(r"/UserItems/Resume"), "/Users/{uid}/Items/Resume"),
    ("GET", re.compile(r"/Items/Latest"), "/Users/{uid}/Items/Latest"),
    ("GET", re.compile(r"/Items"), "/Users/{uid}/Items"),
    # GET only: POST /Items/{id} (metadata update) exists on every version.
    ("GET", re.compile(r"/Items/([^/]+)"), "/Users/{uid}/Items/{0}"),
    (None, re.compile(r"/UserPlayedItems/([^/]+)"), "/Users/{uid}/PlayedItems/{0}"),
    (None, re.compile(r"/UserFavoriteItems/([^/]+)"), "/Users/{uid}/FavoriteItems/{0}"),
)
_MODERN_ROUTES_SINCE = (10, 9)


class JellyfinAPI:
    # Bound LRU cache for stable metadata GETs. Keyed by (op, item_id);
    # invalidated on logout / re-authenticate so cross-account queries
    # never return stale data. 512 entries covers typical browse depth
    # of artists × albums × tracks without unbounded growth.
    _META_CACHE_MAX = 512

    def __init__(self):
        self.settings = get_settings()
        self.session = requests.Session()
        self.server_url = self.settings.server_url.rstrip("/")
        self.user_id = self.settings.user_id
        self.token = self.settings.access_token
        self._meta_cache: "OrderedDict[Tuple[str, str], Any]" = OrderedDict()
        # Whether the signed-in user is a Jellyfin admin — gates the
        # tag-editing UI (Jellyfin only lets admins edit item metadata).
        # Set from the Policy block in the authenticate / verify_session
        # responses; stays False until one of those lands.
        self.is_admin = False
        # Server version, refreshed from /System/Info/Public at sign-in and
        # session check; persisted so an offline boot still routes right.
        self.server_version: Optional[Tuple[int, ...]] = _parse_version(
            self.settings.jellyfin_server_version
        )
        # Latched when /Artists/AlbumArtists stops existing (see get_artists).
        self._album_artists_gone = False
        # Favorites changed while their song plays: Jellyfin drops them at the
        # next playback report, so they are sent again (_keep_favorite).
        self._playing_id = ""
        self._playing_favorites: Dict[str, bool] = {}
        self._favorite_lock = threading.Lock()

    @property
    def device_id(self) -> str:
        return self.settings.device_id

    @property
    def is_authenticated(self) -> bool:
        # Backfill from settings if the cached token is empty — KDE's
        # Wayland secret service can race app launch, which makes
        # settings.access_token return "" at __init__ time even when
        # keyring has the token. Re-reading here lets the first
        # is_authenticated call after the secret service warms up
        # rehydrate the cache instead of stranding the session at
        # the login view for the rest of the run.
        if not self.token and not getattr(self, "_backfill_done", False):
            self.token = self.settings.access_token
            self._backfill_done = True
        ok = bool(self.token and self.user_id and self.server_url)
        if not getattr(self, "_boot_auth_logged", False):
            logger.info(
                "boot-auth: url=%s user=%s token_len=%s is_auth=%s",
                "set" if self.server_url else "empty",
                "set" if self.user_id else "empty",
                len(self.token),
                ok,
            )
            self._boot_auth_logged = True
        return ok

    @property
    def auth_header(self) -> str:
        return self._auth_header(self.token)

    def _auth_header(self, token: str) -> str:
        h = (
            f'MediaBrowser Client="{CLIENT_NAME}", Device="{DEVICE_NAME}", '
            f'DeviceId="{self.device_id}", Version="{CLIENT_VERSION}"'
        )
        if token:
            h += f', Token="{token}"'
        return h

    def _pre_auth_headers(self) -> Dict[str, str]:
        """Client identity without any (possibly stale) token — for the
        sign-in handshakes, which identify the device, not a session."""
        return {**self._headers(), "Authorization": self._auth_header("")}

    def _headers(self) -> Dict[str, str]:
        # The standard Authorization header, not X-Emby-Authorization:
        # Jellyfin 12 disables the legacy auth methods by default (the
        # X-Emby-* headers and the lowercase ``api_key`` query param). The
        # standard forms (this header, ``ApiKey=``) work back to 10.8.
        return {
            "Authorization": self.auth_header,
            "Accept-Language": _accept_language(),
            "Content-Type": "application/json",
        }

    # ── Routing ─────────────────────────────────────────────────────────────

    def _route(self, method: str, path: str) -> str:
        """Map a modern (10.9+) user-implicit path back to its
        ``/Users/{id}/…`` form for a server known to predate 10.9. An
        unknown version keeps the modern path — every supported-for-upgrade
        server (10.10.7+) has it."""
        if self.server_version is None or self.server_version >= _MODERN_ROUTES_SINCE:
            return path
        for verb, pattern, legacy in _MODERN_TO_LEGACY:
            if verb not in (None, method):
                continue
            m = pattern.fullmatch(path)
            if m:
                return legacy.format(*m.groups(), uid=self.user_id)
        return path

    def _note_server_info(self, info: Dict) -> None:
        version = (info or {}).get("Version") or ""
        parsed = _parse_version(version)
        if parsed is None:
            return
        self.server_version = parsed
        if self.settings.jellyfin_server_version != version:
            self.settings.jellyfin_server_version = version

    def _refresh_server_version(self) -> None:
        """Best-effort /System/Info/Public probe; a failure keeps whatever
        version we already knew."""
        try:
            self._note_server_info(self.server_info())
        except Exception as e:
            logger.debug("server version probe failed: %s", e)

    # ── Auth ────────────────────────────────────────────────────────────────

    def authenticate(self, server_url: str, username: str, password: str) -> Dict:
        self.server_url = server_url.rstrip("/")
        url = f"{self.server_url}/Users/AuthenticateByName"
        resp = self.session.post(
            url, json={"Username": username, "Pw": password}, headers=self._headers(), timeout=10
        )
        resp.raise_for_status()
        return self._complete_auth(resp.json(), username)

    def _complete_auth(self, data, username: str) -> Dict:
        """Validate an AuthenticationResult (password or Quick Connect sign-in)
        and commit it: in-memory state, persisted credentials, server version.
        ``self.server_url`` must already point at the server that issued it."""
        # A captive portal / proxy / non-Jellyfin server can answer the
        # auth POST with HTTP 200 but a body that lacks these fields. Read
        # defensively and raise a clear auth error instead of a cryptic
        # KeyError/TypeError that the login view can't translate. Parse into
        # LOCALS and commit to self.* only after validation — this is a
        # process-wide singleton (get_api()), so assigning "" before the
        # raise would clobber a still-valid in-memory token on an abandoned
        # bad-URL login attempt (nothing on disk changes, but the live
        # singleton would 401 until restart).
        tok = (data.get("AccessToken") if isinstance(data, dict) else None) or ""
        uid = ((data.get("User") or {}).get("Id") if isinstance(data, dict) else None) or ""
        if not tok or not uid:
            raise ValueError(
                "Server auth response missing AccessToken or User.Id — "
                "the URL may not point at a Jellyfin server."
            )
        self.token = tok
        self.user_id = uid
        # The auth response carries the full User object, Policy and
        # all — capture the admin flag for the tag-editing gate.
        self.is_admin = bool(
            (data.get("User") or {}).get("Policy", {}).get("IsAdministrator")
        )
        # Persist
        self.settings.server_url = self.server_url
        self.settings.username = username
        self.settings.access_token = self.token
        self.settings.user_id = self.user_id
        self._refresh_server_version()
        # Force-flush — tray Quit on KDE skips the QSettings destructor
        # path, so QSettings-only fields (username, user_id) can be lost
        # if we don't sync immediately. The token survives via keyring.
        self.settings.flush()
        return data

    def verify_session(self) -> bool:
        """Test current credentials against server. Returns True if
        the server confirms the session, False ONLY when the server
        explicitly rejects the token (401 / 403). Network errors,
        timeouts, and unreachable hosts are treated as "can't tell"
        and return True — we don't want a brief network hiccup at
        boot to drop the user back to the LoginView when their
        credentials are perfectly valid.

        The trade-off: if a token is genuinely revoked AND the user
        is offline, we'd let them try to use the app with the bad
        token. Their first REST call will surface the 401 and they
        can re-auth then. Better than a false-positive logout that
        forces re-login on every flaky-network boot."""
        if not self.is_authenticated:
            return False
        try:
            r = self.session.get(
                f"{self.server_url}/Users/Me",
                headers=self._headers(),
                timeout=8,
            )
        except Exception:
            # Network error — couldn't even reach the server. Assume
            # creds are still good; let the next API call surface a
            # real auth problem if there is one.
            return True
        # Definitive rejection: token isn't accepted.
        if r.status_code in (401, 403):
            return False
        # 200 = good. The body is the full User object — refresh the
        # admin flag from its Policy block (it may have changed
        # server-side since the last sign-in).
        if 200 <= r.status_code < 300:
            try:
                user = r.json() if r.content else {}
                self.is_admin = bool((user.get("Policy") or {}).get("IsAdministrator"))
            except Exception:
                pass
            # The server may have been upgraded since sign-in.
            self._refresh_server_version()
        # Anything else (5xx, etc.) is a transient server condition —
        # keep creds.
        return True

    def server_info(self, server_url: str = "") -> Dict:
        """Pre-auth probe of /System/Info/Public. No auth header
        needed. Used by the LoginView to validate the URL is actually
        a Jellyfin server before the password is sent over the wire,
        and to capture the ServerId for future multi-server support.
        Pass an explicit `server_url` when probing a URL that hasn't
        been committed to settings yet."""
        url = (server_url or self.server_url).rstrip("/")
        if not url:
            raise ValueError("Server URL is empty")
        r = self.session.get(f"{url}/System/Info/Public", timeout=5)
        r.raise_for_status()
        return r.json() if r.content else {}

    # ── Quick Connect ───────────────────────────────────────────────────────
    #
    # Sign in without typing a password here: the app shows a short code,
    # the user approves it from a device that's already signed in, and the
    # server hands this device its own token. Every call takes the server
    # URL explicitly — nothing on this singleton changes until the final
    # quick_connect_authenticate succeeds.

    def quick_connect_enabled(self, server_url: str) -> bool:
        try:
            r = self.session.get(
                f"{server_url.rstrip('/')}/QuickConnect/Enabled",
                headers=self._pre_auth_headers(),
                timeout=5,
            )
            return r.ok and r.json() is True
        except Exception:
            return False

    def quick_connect_initiate(self, server_url: str) -> Dict:
        """Start a request → ``{"Secret", "Code", …}``. POST since 10.9; 12.0
        removed the old GET, which 10.8 still needs — fall back on 404/405."""
        url = f"{server_url.rstrip('/')}/QuickConnect/Initiate"
        headers = self._pre_auth_headers()
        r = self.session.post(url, headers=headers, timeout=10)
        if r.status_code in (404, 405):
            r = self.session.get(url, headers=headers, timeout=10)
        r.raise_for_status()
        data = r.json()
        if not isinstance(data, dict) or not data.get("Secret") or not data.get("Code"):
            raise ValueError("Quick Connect response missing Secret or Code")
        return data

    def quick_connect_approved(self, server_url: str, secret: str) -> bool:
        """Poll: has the user approved the code yet? Raises on HTTP errors —
        a 404 means the request expired (the server forgets it after a few
        minutes)."""
        r = self.session.get(
            f"{server_url.rstrip('/')}/QuickConnect/Connect",
            params={"secret": secret},
            headers=self._pre_auth_headers(),
            timeout=10,
        )
        r.raise_for_status()
        return bool((r.json() or {}).get("Authenticated"))

    def quick_connect_authenticate(self, server_url: str, secret: str) -> Dict:
        """Trade an approved secret for a session — the same
        AuthenticationResult a password sign-in returns."""
        base = server_url.rstrip("/")
        r = self.session.post(
            f"{base}/Users/AuthenticateWithQuickConnect",
            json={"Secret": secret},
            headers=self._pre_auth_headers(),
            timeout=10,
        )
        r.raise_for_status()
        data = r.json()
        username = ((data.get("User") or {}).get("Name") if isinstance(data, dict) else "") or ""
        self.server_url = base
        return self._complete_auth(data, username)

    def server_logout(self) -> bool:
        """POST /Sessions/Logout — server revokes this device's token
        and removes the row from the admin Devices dashboard. Best-
        effort: a network failure here doesn't block local sign-out
        but is logged. Must be called before clearing self.token,
        since the call needs the token in the auth header."""
        if not self.is_authenticated:
            return False
        try:
            self.session.post(
                f"{self.server_url}/Sessions/Logout",
                headers=self._headers(),
                timeout=5,
            )
            return True
        except Exception as e:
            logger.warning("/Sessions/Logout failed: %s", e)
            return False

    def logout(self):
        self.token = ""
        self.user_id = ""
        self.settings.access_token = ""
        self.settings.user_id = ""
        self.settings.jellyfin_server_version = ""
        self.server_version = None
        self._album_artists_gone = False
        self._meta_cache.clear()
        self._playing_id = ""
        self._playing_favorites.clear()

    def invalidate_meta_cache(self, item_id: str = ""):
        """Drop a single item's cached metadata, or the whole cache when
        no item_id is given. Call after server-side mutations (favorite
        toggle, edits) that would make the cached snapshot stale."""
        if not item_id:
            self._meta_cache.clear()
            return
        for key in [k for k in self._meta_cache if k[1] == item_id]:
            del self._meta_cache[key]

    def _cached(self, op: str, item_id: str, fetch):
        """Return a deep copy of the cached value or fetch + cache + copy.
        Deep-copy on read is required because callers mutate the dicts
        we return (e.g. `_expand_context` injects AlbumId into every
        track), and a shared reference would let those mutations leak
        across calls."""
        key = (op, item_id)
        cached = self._meta_cache.get(key)
        if cached is not None:
            self._meta_cache.move_to_end(key)
            return copy.deepcopy(cached)
        value = fetch()
        self._meta_cache[key] = value
        self._meta_cache.move_to_end(key)
        while len(self._meta_cache) > self._META_CACHE_MAX:
            self._meta_cache.popitem(last=False)
        return copy.deepcopy(value)

    # ── Generic queries ─────────────────────────────────────────────────────

    @staticmethod
    def _split_timeout(timeout) -> tuple:
        """Scalar timeout → (connect, read) split. A GONE server (host
        unreachable / box powered off) fails the 3.05s CONNECT instead of
        stalling the caller for the full read budget; a slow-but-alive
        server keeps the whole read window. Mirrors subsonic._request —
        ported by the 2026-07 audit."""
        if isinstance(timeout, tuple):
            return timeout
        return (3.05, timeout)

    @staticmethod
    def _note_transport_failure(exc) -> None:
        """Feed the connectivity tracker — but NEVER count a ReadTimeout.
        The TCP connect SUCCEEDED, so the server is reachable — it was just
        slow to answer (a big Jellyfin building a heavy response can blow the
        read budget). Counting that as a network failure trips auto-offline
        mid-browse and blanks every grid — the exact bug fixed on the
        Subsonic path in 0.1.6 (see subsonic._request) and never ported
        here until the 2026-07 audit. Only connect-level failures
        (ConnectTimeout, ConnectionError, DNS) say "network down"."""
        import requests

        from jellytoast import offline as _offline

        if isinstance(exc, requests.exceptions.ReadTimeout):
            return
        _offline.note_request_failure()

    def _get(self, path: str, params: Optional[Dict] = None, timeout: int = 15) -> Dict:
        """GET wrapper that feeds the connectivity tracker. HTTPError
        4xx / 5xx still counts as "server reachable" — only a
        connect-level ``RequestException`` (DNS fail, connection refused,
        connect timeout) signals the server itself is gone; a ReadTimeout
        is slow-but-alive and never feeds the offline counter."""
        url = f"{self.server_url}{self._route('GET', path)}"
        import requests

        from jellytoast import offline as _offline

        try:
            r = self.session.get(
                url,
                headers=self._headers(),
                params=params or {},
                timeout=self._split_timeout(timeout),
            )
        except requests.exceptions.RequestException as e:
            self._note_transport_failure(e)
            raise
        _offline.note_request_success()
        if r.status_code in (401, 403):
            # Definitive auth-reject — feed the auth-failure tracker so
            # the UI can drop to LoginView after a string of these
            # instead of silently surfacing 401-driven empty states.
            _offline.note_auth_failure()
        elif 200 <= r.status_code < 300:
            _offline.note_auth_success()
        r.raise_for_status()
        return r.json() if r.content else {}

    def _post(
        self, path: str, payload: Optional[Dict] = None, *, strict: bool = False
    ) -> Optional[Dict]:
        """POST wrapper. Same reachability semantics as _get — a
        bare-except path silently dropping the failure used to mask
        network outages; we now classify the exception so timeouts /
        connection errors feed the offline tracker while still
        preserving the no-throw contract callers depend on.

        ``strict=True`` opts OUT of that contract for callers that need
        to know the write landed (favorite toggles roll the UI back on
        failure): network errors re-raise after feeding the tracker, and
        a non-2xx status raises RuntimeError."""
        url = f"{self.server_url}{self._route('POST', path)}"
        import requests

        from jellytoast import offline as _offline

        try:
            r = self.session.post(
                url,
                headers=self._headers(),
                json=payload or {},
                timeout=self._split_timeout(10),
            )
        except requests.exceptions.RequestException as e:
            self._note_transport_failure(e)
            if strict:
                raise
            return None
        except Exception:
            # Any non-network failure (JSON encode, etc.) leaves the
            # tracker alone — connectivity isn't the right signal here.
            if strict:
                raise
            return None
        _offline.note_request_success()
        if r.status_code in (401, 403):
            _offline.note_auth_failure()
        elif 200 <= r.status_code < 300:
            _offline.note_auth_success()
        if strict and not (200 <= r.status_code < 300):
            raise RuntimeError(f"POST {path} -> HTTP {r.status_code}")
        try:
            return r.json() if r.content else None
        except ValueError:
            return None

    # ── Libraries ───────────────────────────────────────────────────────────

    def get_libraries(self) -> List[Dict]:
        return self._get("/UserViews").get("Items", [])

    def get_resume_items(self, limit: int = 12, media_type: str = "") -> List[Dict]:
        params = {"Limit": limit, "Fields": "PrimaryImageAspectRatio,BasicSyncInfo"}
        if media_type:
            params["MediaTypes"] = media_type
        return self._get("/UserItems/Resume", params).get("Items", [])

    def get_latest_media(self, library_id: str = "", limit: int = 16) -> List[Dict]:
        # DateCreated: the multi-library Latest-rail merge sorts the
        # per-folder unions on it — without the field every item keys ""
        # and the smaller folder's newest albums fall off the trim.
        params = {
            "Limit": limit,
            "Fields": "PrimaryImageAspectRatio,BasicSyncInfo,DateCreated",
        }
        if library_id:
            params["ParentId"] = library_id
        # /Items/Latest returns a bare array, but _get() is typed to return a
        # dict (and yields {} on an empty/204 body) — narrow to the list this
        # endpoint actually sends so the declared List[Dict] contract holds and
        # callers can do list ops without an `or []`.
        data = self._get("/Items/Latest", params)
        return data if isinstance(data, list) else []

    def get_items(
        self,
        parent_id: str = "",
        item_type: str = "",
        limit: int = 100,
        start_index: int = 0,
        sort_by: str = "SortName",
        sort_order: str = "Ascending",
        recursive: bool = False,
        genre_ids: str = "",
        filters: str = "",
        years: str = "",
        timeout: int = 15,
    ) -> Dict:
        if item_type == "Audio" and sort_by == "SortName":
            # A song's SortName on Jellyfin is "0001 - 0004 - Title" (disc,
            # track): the Songs page then lists every track 1 first. Album
            # keeps songs of the same name in one order across pages.
            sort_by = "Name,Album"
        params = {
            "Limit": limit,
            "StartIndex": start_index,
            # Genres needed for smart-playlist seeding (the right-click
            # "More like {Album}" / "More like {Track}" recipes read
            # the album/track's primary genre off the item dict to
            # build a genre+year-window rule — without it the recipe
            # silently degrades to year-only).
            # DateCreated added 2026-07-05 for the multi-library union
            # merges ("Recently added" sorts client-side across folders);
            # cache schema bumped in library_paginator/songs_view.
            "Fields": "PrimaryImageAspectRatio,BasicSyncInfo,ProductionYear,RunTimeTicks,Genres,DateCreated",
            "SortBy": sort_by,
            "SortOrder": sort_order,
            "Recursive": recursive,
        }
        if parent_id:
            params["ParentId"] = parent_id
        if item_type:
            params["IncludeItemTypes"] = item_type
        if genre_ids:
            # Comma-separated for multiple, but the typical caller
            # passes a single genre Id from a tile click.
            params["GenreIds"] = genre_ids
        if filters:
            # Comma-separated Jellyfin filter names — IsPlayed,
            # IsFavorite, IsUnplayed, etc. Used by the Suggestions view
            # to scope the recently/frequently-played rails to items
            # that actually have a play history.
            params["Filters"] = filters
        if years:
            # Comma-separated production years; tile-click year filter
            # passes a single year string ("2013").
            params["Years"] = years
        return self._get("/Items", params, timeout=timeout)

    def get_recently_played_albums(
        self, parent_id: str = "", limit: int = 100, start_index: int = 0
    ) -> List[Dict]:
        """The albums of the songs played last. Jellyfin notes a play on the
        song only. An album has no last-played date to sort by, and counts as
        played once every song in it is (12.0; before that, never), so asking
        for the played albums finds few or none."""
        songs = self.get_items(
            parent_id, "Audio", 300, 0, "DatePlayed", "Descending", True, filters="IsPlayed"
        ).get("Items", [])
        albums: "OrderedDict[str, Dict]" = OrderedDict()
        for song in songs:
            album_id = song.get("AlbumId")
            if not album_id or album_id in albums:
                continue
            tag = song.get("AlbumPrimaryImageTag")
            albums[album_id] = {
                "Id": album_id,
                "Name": song.get("Album") or "",
                "Type": "MusicAlbum",
                "AlbumArtist": song.get("AlbumArtist") or "",
                "AlbumArtists": song.get("AlbumArtists") or [],
                "ImageTags": {"Primary": tag} if tag else {},
                "UserData": {
                    "LastPlayedDate": (song.get("UserData") or {}).get("LastPlayedDate")
                },
            }
        return list(albums.values())[start_index : start_index + limit]

    def search(self, term: str, limit: int = 50, item_types: str = "") -> List[Dict]:
        # `item_types` is the comma-separated IncludeItemTypes; default
        # stays inside the music scope so an accidental no-arg call can't
        # pull Movie/Series/Episode. Native Search calls this once per kind
        # ("Audio" / "MusicAlbum" / "MusicArtist") so each per-section result
        # list has a deterministic cap.
        params = {
            "SearchTerm": term,
            "UserId": self.user_id,
            "Recursive": True,
            "Limit": limit,
            "IncludeItemTypes": item_types or "Audio,MusicAlbum,MusicArtist",
            "Fields": "PrimaryImageAspectRatio,ProductionYear,AlbumArtist",
        }
        return self._get("/Items", params).get("Items", [])

    # ── Music ───────────────────────────────────────────────────────────────

    def get_artists(self, limit: int = 200, start_index: int = 0, parent_id: str = "") -> List[Dict]:
        params = {
            "UserId": self.user_id,
            "Limit": limit,
            "StartIndex": start_index,
            "SortBy": "SortName",
            "SortOrder": "Ascending",
            "Fields": "PrimaryImageAspectRatio",
        }
        if parent_id:
            # Scope to one library — parity with the Subsonic provider's
            # musicFolderId handling in get_artists.
            params["ParentId"] = parent_id
        # /Artists/AlbumArtists is obsolete as of 12.0 ("use GetPersons"), but
        # /Persons doesn't return music artists yet (verified on 12.1: only
        # Person-type credits, no MusicArtist ids). So keep the album-artist
        # route while it exists and fall back to the spec-listed /Items
        # MusicArtist query once a server drops it — broader (feature-only
        # artists too), but the ids are the same MusicArtist ids.
        if not self._album_artists_gone:
            try:
                return self._get("/Artists/AlbumArtists", params).get("Items", [])
            except requests.HTTPError as e:
                if e.response is None or e.response.status_code not in (404, 410):
                    raise
                logger.info("/Artists/AlbumArtists gone — using /Items MusicArtist")
                self._album_artists_gone = True
        params.update({"IncludeItemTypes": "MusicArtist", "Recursive": True})
        return self._get("/Items", params).get("Items", [])

    def get_artist_albums(self, artist_id: str) -> List[Dict]:
        def _fetch():
            params = {
                "AlbumArtistIds": artist_id,
                "UserId": self.user_id,
                "IncludeItemTypes": "MusicAlbum",
                "Recursive": True,
                "SortBy": "PremiereDate,SortName",
                "SortOrder": "Descending",
                "Fields": "PrimaryImageAspectRatio,ProductionYear,ChildCount",
            }
            return self._get("/Items", params).get("Items", [])

        return self._cached("artist_albums", artist_id, _fetch)

    def get_album_tracks(self, album_id: str) -> List[Dict]:
        def _fetch():
            params = {
                "ParentId": album_id,
                "UserId": self.user_id,
                "SortBy": "ParentIndexNumber,IndexNumber,SortName",
                "Fields": "RunTimeTicks,Artists,AlbumArtist,IndexNumber,ParentIndexNumber",
            }
            return self._get("/Items", params).get("Items", [])

        return self._cached("album_tracks", album_id, _fetch)

    def get_playlist_items(self, playlist_id: str) -> List[Dict]:
        # `Fields=AlbumId` is required so cover art for each track resolves
        # from its native album (playlist tracks span many albums, unlike
        # `get_album_tracks` where AlbumId is uniform and we inject it).
        params = {
            "UserId": self.user_id,
            "Fields": "RunTimeTicks,Artists,AlbumArtist,AlbumId,IndexNumber,ParentIndexNumber",
        }
        return self._get(f"/Playlists/{playlist_id}/Items", params).get("Items", [])

    def get_music_playlists(self) -> List[Dict]:
        params = {
            "UserId": self.user_id,
            "IncludeItemTypes": "Playlist",
            "MediaTypes": "Audio",
            "Recursive": "true",
            "SortBy": "SortName",
            "Fields": "ChildCount,CanDelete",
        }
        return self._get("/Items", params).get("Items", [])

    def add_to_playlist(self, playlist_id: str, item_ids: List[str]) -> None:
        # Ids ride in the query string; batch so a big album can't blow
        # past a proxy's URL length limit.
        for i in range(0, len(item_ids), 50):
            ids = ",".join(item_ids[i : i + 50])
            self._post(
                f"/Playlists/{playlist_id}/Items?ids={ids}&userId={self.user_id}",
                strict=True,
            )

    def remove_from_playlist(self, playlist_id: str, entry_ids: List[str]) -> None:
        for i in range(0, len(entry_ids), 50):
            ids = ",".join(entry_ids[i : i + 50])
            self._delete(
                f"/Playlists/{playlist_id}/Items?entryIds={ids}",
                "playlist entries",
                strict=True,
            )

    def rename_playlist(self, playlist_id: str, name: str) -> None:
        # Jellyfin 10.9+: POST /Playlists/{id} updates name / users / public.
        self._post(f"/Playlists/{playlist_id}", {"Name": name}, strict=True)

    def delete_playlist(self, playlist_id: str) -> None:
        self._delete(f"/Items/{playlist_id}", "playlist", strict=True)

    def create_playlist(self, name: str, item_ids: List[str], private: bool = False) -> str:
        body = {"Name": name, "Ids": list(item_ids), "UserId": self.user_id, "MediaType": "Audio"}
        if private:  # else 10.9+ shows it to everyone on the server
            body["IsPublic"] = False
        resp = self._post("/Playlists", body, strict=True)
        pid = (resp or {}).get("Id", "")
        if not pid:
            raise RuntimeError("server returned no playlist id")
        return pid

    def get_random_audio_items(self, parent_id: str, limit: int = 500) -> List[Dict]:
        # Random-sorted Audio items under a library/folder — used to
        # synthesize a true library-wide shuffle when Jellyfin Web's
        # "Shuffle" button only shuffled within one album.
        params = {
            "UserId": self.user_id,
            "ParentId": parent_id,
            "IncludeItemTypes": "Audio",
            "Recursive": True,
            "SortBy": "Random",
            "Limit": limit,
            "Fields": "RunTimeTicks,Artists,AlbumArtist,AlbumId,IndexNumber,ParentIndexNumber",
        }
        return self._get("/Items", params).get("Items", [])

    def get_genres(self) -> List[Dict]:
        """Music genres across every music library.

        /MusicGenres is off the OpenAPI spec (obsolete, hidden) as of 12.0.
        Its replacement /Genres only yields *music* genres — the same
        MusicGenre ids the GenreIds filter needs — when ParentId is a music
        library; with just IncludeItemTypes it returns plain Genre items with
        different ids. So ask per music library and merge (MusicGenre ids
        are global by name, so duplicates collapse). The old route stays as a
        fallback for a server whose views carry no music CollectionType."""
        music_libs = [
            lib["Id"] for lib in self.get_libraries() if lib.get("CollectionType") == "music"
        ]
        if not music_libs:
            params = {
                "UserId": self.user_id,
                "IncludeItemTypes": "Audio,MusicAlbum",
                "Recursive": True,
            }
            return self._get("/MusicGenres", params).get("Items", [])
        merged: "OrderedDict[str, Dict]" = OrderedDict()
        for lib_id in music_libs:
            params = {"UserId": self.user_id, "ParentId": lib_id, "SortBy": "SortName"}
            for genre in self._get("/Genres", params).get("Items", []):
                merged.setdefault(genre.get("Id"), genre)
        genres = list(merged.values())
        if len(music_libs) > 1:
            genres.sort(key=lambda g: (g.get("SortName") or g.get("Name") or "").lower())
        return genres

    def get_lyrics(self, item_id: str) -> Optional[Dict]:
        try:
            return self._get(f"/Audio/{item_id}/Lyrics")
        except Exception:
            return None

    # ── Item details ────────────────────────────────────────────────────────

    def get_item(self, item_id: str) -> Dict:
        return self._cached(
            "item",
            item_id,
            lambda: self._get(f"/Items/{item_id}"),
        )

    # ── Stream URLs ─────────────────────────────────────────────────────────

    def get_audio_stream_url(
        self, item_id: str, container_priority: bool = True, quality: "str | None" = None
    ) -> str:
        """
        Direct audio stream — bit-perfect when format is supported.
        Uses /Audio/{id}/stream which honors static=true for direct play.

        Session-binding query params (UserId, DeviceId, MediaSourceId)
        let the server's stream tracker attribute the bytes to the
        same session our /Sessions/Playing reports use. Without them
        the server treats the stream as anonymous and play-count
        attribution drifts.

        ``quality`` overrides the user's audio_quality setting for this
        call — the download path passes ``download_quality``.
        """
        # Normalize an empty/unset quality to "original" (direct play) —
        # matches the Subsonic provider and every other audio_quality call
        # site. Without the trailing "original", an empty string falls
        # through the `== "original"` guard to `int("")` → ValueError →
        # a forced 320k transcode, silently breaking bit-perfect/direct
        # play on Jellyfin while Subsonic stays correct.
        quality = quality or self.settings.audio_quality or "original"
        # MediaSourceId == ItemId for music items (single source per
        # audio file). Sending it explicitly is what the official
        # clients do and what /PlaybackInfo would echo back.
        common = (
            f"ApiKey={self.token}"
            f"&UserId={self.user_id}"
            f"&DeviceId={self.device_id}"
            f"&MediaSourceId={item_id}"
        )
        if quality == "original":
            return f"{self.server_url}/Audio/{item_id}/stream?{common}&static=true"
        try:
            bitrate = int(quality) * 1000
        except ValueError:
            bitrate = 320_000
        return (
            f"{self.server_url}/Audio/{item_id}/stream.mp3"
            f"?{common}&MaxStreamingBitrate={bitrate}&AudioCodec=mp3"
        )

    def get_video_stream_url(self, item_id: str) -> str:
        """Direct video stream for original-format playback."""
        return f"{self.server_url}/Videos/{item_id}/stream?static=true&ApiKey={self.token}"

    def get_image_url(
        self, item_id: str, image_type: str = "Primary", width: int = 400, fill: bool = False
    ) -> str:
        if not item_id:
            return ""
        from jellytoast.providers.base import cover_request_px

        path = "FillWidth" if fill else "width"
        return (
            f"{self.server_url}/Items/{item_id}/Images/{image_type}"
            f"?{path}={cover_request_px(width)}&quality=90&ApiKey={self.token}"
        )

    # ── Playback reporting ──────────────────────────────────────────────────

    # Jellyfin's PlaybackStartInfo / PlaybackProgressInfo / PlaybackStopInfo
    # schemas all expect:
    #   - ItemId (required)
    #   - MediaSourceId (multi-source items use this to disambiguate;
    #     for music it equals ItemId, but the field still has to be sent)
    #   - PlaySessionId — a client-generated GUID that ties Start →
    #     Progress → Stop together. Without it the server creates
    #     "ghost" rows in the admin Sessions view and can't dedupe
    #     reports across a single play.
    #   - PlayMethod — DirectPlay / DirectStream / Transcode. Misreporting
    #     this skews the server's transcoding statistics. The default
    #     here is DirectStream (server ships bytes, client decodes);
    #     callers pass `play_method="Transcode"` for the stream.mp3
    #     path when the user picked a non-original audio quality.

    def report_playback_start(
        self,
        item_id: str,
        position_ticks: int = 0,
        play_session_id: str = "",
        play_method: str = "DirectStream",
        media_source_id: str = "",
    ):
        self._playing_id = item_id
        self._post(
            "/Sessions/Playing",
            {
                "ItemId": item_id,
                "MediaSourceId": media_source_id or item_id,
                "PlaySessionId": play_session_id,
                "CanSeek": True,
                "PlayMethod": play_method,
                "PositionTicks": position_ticks,
            },
        )

    def report_playback_progress(
        self,
        item_id: str,
        position_ticks: int,
        is_paused: bool = False,
        play_session_id: str = "",
        play_method: str = "DirectStream",
        media_source_id: str = "",
        event_name: str = "",
    ):
        payload = {
            "ItemId": item_id,
            "MediaSourceId": media_source_id or item_id,
            "PlaySessionId": play_session_id,
            "PositionTicks": position_ticks,
            "IsPaused": is_paused,
            "PlayMethod": play_method,
        }
        # Optional EventName ("timeupdate" / "pause" / "unpause") — some
        # admin tools key UI updates off this string.
        if event_name:
            payload["EventName"] = event_name
        # No start seen (signed in again mid-song): this is the one playing.
        self._playing_id = self._playing_id or item_id
        self._post("/Sessions/Playing/Progress", payload)
        self._keep_favorite(item_id)

    def report_playback_stopped(
        self,
        item_id: str,
        position_ticks: int,
        play_session_id: str = "",
        play_method: str = "DirectStream",
        media_source_id: str = "",
    ):
        self._post(
            "/Sessions/Playing/Stopped",
            {
                "ItemId": item_id,
                "MediaSourceId": media_source_id or item_id,
                "PlaySessionId": play_session_id,
                "PlayMethod": play_method,
                "PositionTicks": position_ticks,
            },
        )
        self._keep_favorite(item_id, stopped=True)

    def _keep_favorite(self, item_id: str, stopped: bool = False) -> None:
        """Send a favorite changed during playback once more. Jellyfin saves
        each playback report over the song's user data as it was when the
        song started, which undoes the change (jellyfin/jellyfin#14981, up to
        12.4 at least). Best effort: the next report tries again."""
        with self._favorite_lock:
            favorite = self._playing_favorites.get(item_id)
            if stopped:
                self._playing_favorites.pop(item_id, None)
                if self._playing_id == item_id:
                    self._playing_id = ""
            if favorite is not None:
                self._send_favorite(item_id, favorite)

    def mark_played(self, item_id: str):
        self._post(f"/UserPlayedItems/{item_id}")
        # Drop the cached get_item snapshot — its UserData.Played/PlayCount
        # is now stale (mirrors toggle_favorite's invalidation).
        self.invalidate_meta_cache(item_id)

    def _delete(self, path: str, what: str, *, strict: bool = False) -> None:
        """Best-effort DELETE with the same reachability semantics as
        _get/_post: network failures feed the offline tracker and get a
        warning line, while the no-throw contract is preserved.

        ``strict=True`` re-raises network errors and raises on non-2xx —
        for callers (favorite toggles) whose UI flipped optimistically
        and rolls back on failure instead of silently diverging."""
        import requests

        from jellytoast import offline as _offline

        try:
            r = self.session.delete(
                f"{self.server_url}{self._route('DELETE', path)}",
                headers=self._headers(),
                timeout=self._split_timeout(5),
            )
        except requests.exceptions.RequestException as e:
            self._note_transport_failure(e)
            logger.warning("%s failed (server unreachable?): %s", what, e)
            if strict:
                raise
            return
        except Exception as e:
            logger.warning("%s failed: %s", what, e)
            if strict:
                raise
            return
        _offline.note_request_success()
        if strict and not (200 <= r.status_code < 300):
            raise RuntimeError(f"DELETE {path} -> HTTP {r.status_code}")

    def mark_unplayed(self, item_id: str):
        self._delete(f"/UserPlayedItems/{item_id}", "mark-unplayed")
        # Invalidate unconditionally (like toggle_favorite's unfavorite
        # branch) so the local cache is dropped even if the best-effort
        # DELETE silently failed.
        self.invalidate_meta_cache(item_id)

    def toggle_favorite(self, item_id: str, favorite: bool):
        # strict: the UI flips optimistically and needs the failure to
        # propagate so it can roll back (audit #234 finding 8) — the
        # default no-throw contract would leave the heart silently
        # diverged from the server.
        with self._favorite_lock:
            before = self._playing_favorites.get(item_id)
            if item_id == self._playing_id:
                # Noted before it is sent: a report may land in between.
                self._playing_favorites[item_id] = favorite
            try:
                self._send_favorite(item_id, favorite, strict=True)
            except Exception:
                if before is None:
                    self._playing_favorites.pop(item_id, None)
                else:
                    self._playing_favorites[item_id] = before
                raise

    def _send_favorite(self, item_id: str, favorite: bool, *, strict: bool = False) -> None:
        if favorite:
            self._post(f"/UserFavoriteItems/{item_id}", strict=strict)
        else:
            self._delete(f"/UserFavoriteItems/{item_id}", "unfavorite", strict=strict)
        # The cached `get_item` snapshot for this id carries a stale
        # `UserData.IsFavorite` until we drop it.
        self.invalidate_meta_cache(item_id)

    # ── Metadata editing ─────────────────────────────────────────────────────
    #
    # v1 editable-field whitelist. Each entry maps the BaseItemDto
    # property the caller passes in to the `LockedFields` enum value
    # Jellyfin uses to pin that property server-side. Mapping notes:
    #   * Name/Genres lock via their canonical MetadataField enum names.
    #   * Artists / AlbumArtist lock via "Cast" — the Jellyfin
    #     MetadataField enum collapses every people-list edit under Cast.
    #   * Album, IndexNumber, ProductionYear have no canonical enum entry
    #     in MetadataField; we still write the literal field name into
    #     LockedFields so the value the user typed is at least visibly
    #     pinned in the editor UI (Jellyfin ignores unknown enum strings
    #     rather than 400-ing; this is the documented escape hatch).
    EDITABLE_FIELDS = {
        "Name": "Name",
        "Artists": "Cast",
        "Album": "Name",
        "AlbumArtist": "Cast",
        "Genres": "Genres",
        "IndexNumber": "IndexNumber",
        "ProductionYear": "ProductionYear",
    }

    def update_item_metadata(self, item_id: str, edits: Dict[str, Any]) -> Dict[str, Any]:
        """GET the full BaseItemDto, merge ``edits`` over it, append
        the matching LockedFields entries, then POST the full body
        back. The full-DTO round-trip is the documented workaround
        for jellyfin/jellyfin#10724 — sparse patches return 400 and
        can leave the item temporarily un-fetchable until rescan.

        Raises ValueError on an unknown edit key, HTTPError on a
        server-side rejection (4xx/5xx). Returns the merged BaseItemDto
        we POSTed (Jellyfin's update endpoint replies with an empty
        body on success).
        """
        unknown = [k for k in edits if k not in self.EDITABLE_FIELDS]
        if unknown:
            raise ValueError(
                f"Unknown edit field(s): {', '.join(sorted(unknown))}. "
                f"v1 editable subset: {', '.join(sorted(self.EDITABLE_FIELDS))}."
            )

        current = self._get(f"/Items/{item_id}")
        merged = copy.deepcopy(current) if current else {}

        # Apply edits.
        for key, value in edits.items():
            merged[key] = value

        # Ensure LockedFields contains the lock-name for every edited
        # key. Preserve any pre-existing locks so we never silently
        # unlock a field the user previously pinned.
        locked = list(merged.get("LockedFields") or [])
        for key in edits:
            lock_name = self.EDITABLE_FIELDS[key]
            if lock_name not in locked:
                locked.append(lock_name)
        merged["LockedFields"] = locked

        # POST raw so 4xx/5xx surface as HTTPError — _post swallows
        # everything, which is the wrong behaviour for a write the
        # user explicitly confirmed and wants feedback on.
        url = f"{self.server_url}/Items/{item_id}"
        from jellytoast import offline as _offline

        try:
            r = self.session.post(
                url,
                headers=self._headers(),
                json=merged,
                timeout=self._split_timeout(15),
            )
        except requests.exceptions.RequestException as e:
            self._note_transport_failure(e)
            raise
        _offline.note_request_success()
        if r.status_code in (401, 403):
            _offline.note_auth_failure()
        elif 200 <= r.status_code < 300:
            _offline.note_auth_success()
        r.raise_for_status()

        # The cached item snapshot is now stale.
        self.invalidate_meta_cache(item_id)
        return merged

    def upload_primary_image(
        self, item_id: str, image_bytes: bytes, mime_type: str
    ) -> None:
        """Replace the Primary cover image for ``item_id`` via
        ``POST /Items/{itemId}/Images/Primary``.

        Jellyfin's image-upload endpoint does not take multipart form
        data — the request body is the raw image bytes *base64-encoded*
        (ASCII), and the ``Content-Type`` header carries the image's
        own mime type (e.g. ``image/jpeg``). POSTing to ``.../Primary``
        replaces any existing primary image rather than appending.

        Raises HTTPError on a server-side rejection (4xx/5xx),
        RequestException on a network failure. Returns None on success
        (Jellyfin replies 204 No Content).
        """
        import base64

        url = f"{self.server_url}/Items/{item_id}/Images/Primary"
        from jellytoast import offline as _offline

        # _headers() forces Content-Type: application/json; the image
        # endpoint needs the picture's own mime type instead, and the
        # Authorization header (not Content-Type) carries auth.
        headers = {**self._headers(), "Content-Type": mime_type}
        body = base64.b64encode(image_bytes)

        try:
            r = self.session.post(
                url,
                headers=headers,
                data=body,
                timeout=self._split_timeout(30),
            )
        except requests.exceptions.RequestException as e:
            self._note_transport_failure(e)
            raise
        _offline.note_request_success()
        if r.status_code in (401, 403):
            _offline.note_auth_failure()
        elif 200 <= r.status_code < 300:
            _offline.note_auth_success()
        r.raise_for_status()

        # The cached item snapshot (image tags etc.) is now stale.
        self.invalidate_meta_cache(item_id)


# ── Singleton accessor ──────────────────────────────────────────────────────

_api: Optional[JellyfinAPI] = None


def get_api() -> JellyfinAPI:
    global _api
    if _api is None:
        _api = JellyfinAPI()
    return _api
