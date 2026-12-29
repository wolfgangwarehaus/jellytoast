"""SubsonicProvider — Subsonic 1.16.1 + OpenSubsonic compatible
backend. Targets Navidrome primarily but should work against any
server that implements the Subsonic API faithfully (Gonic, LMS,
Funkwhale, Ampache, AirSonic).

Auth: token+salt mode. The user's password is held in our keyring
the same way the Jellyfin access token is; per-request we compute
``t = md5(password + salt)`` with a fresh random salt so the
password itself never leaks across the wire.

Adapter: Subsonic returns lowercase camelCase JSON; views in this
codebase consume Jellyfin-shape PascalCase dicts. The
``_adapt_album`` / ``_adapt_artist`` / ``_adapt_song`` helpers
project Subsonic responses into Jellyfin shape so no view code
needs to change. Phase 2 of the provider work will normalize both
backends to a jellytoast-internal schema and retire the adapter.
"""

import hashlib
import logging
import re
import secrets
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode

import requests

from jellytoast.providers.base import AuthResult, MediaProvider, ServerInfo
from jellytoast.settings import get_settings
from jellytoast.sort_utils import article_stripped_key

logger = logging.getLogger(__name__)


CLIENT_NAME = "jellytoast"
PROTOCOL_VERSION = "1.16.1"

# Each thread's last failed request, for take_request_error().
_failed = threading.local()


def _year_bounds(op: str, value: Any) -> tuple:
    """Translate a (op, value) pair for the year field into the
    (fromYear, toYear) inclusive range Subsonic's getAlbumList2 wants.

    `between` accepts the [lo, hi] pair the rule schema validates.
    `greater_than` / `less_than` are *strict* in the schema, so we
    nudge the bound by 1 to keep the endpoint inclusive.
    """
    if op == "equals":
        return int(value), int(value)
    if op == "greater_than":
        return int(value) + 1, 9999
    if op == "less_than":
        return 0, int(value) - 1
    if op == "between":
        lo, hi = int(value[0]), int(value[1])
        return min(lo, hi), max(lo, hi)
    raise ValueError(f"unsupported year op {op!r}")


def _is_server_mappable(rule: Dict[str, Any]) -> bool:
    """True iff Subsonic has a native endpoint that can filter on
    ``rule``. Mirrors the cases handled in
    ``SubsonicProvider._query_single_native``."""
    field = rule.get("field")
    op = rule.get("op")
    if field == "genre" and op == "equals":
        return True
    if field == "year" and op in (
        "equals",
        "greater_than",
        "less_than",
        "between",
    ):
        return True
    if field == "is_favorite" and op == "equals":
        # Only `equals True` maps to getStarred2; `equals False` has no
        # native "give me everything not starred" endpoint, so it falls
        # to the broad fetch + Python refine.
        return bool(rule.get("value"))
    return False


class SubsonicError(Exception):
    """Raised when a Subsonic JSON response carries status=failed.
    The .code attribute is the Subsonic error code from the spec
    (40 = wrong creds, 41 = LDAP token-auth disallowed, 50+ = various)."""

    def __init__(self, code: int, message: str):
        super().__init__(f"Subsonic error {code}: {message}")
        self.code = code
        self.message = message


def _build_query(params: dict) -> str:
    """URL-encode params, dropping only ``None`` values. Callers omit the
    params they don't want (the ``if x: params[k] = x`` guard pattern used
    throughout), so an explicit empty string is INTENTIONAL and must survive
    to the wire — notably search3's ``query=""`` match-all convention, which
    Navidrome / strict OpenSubsonic require to be PRESENT (an absent
    ``query`` is a code-10 missing-required-parameter error). Dropping ``""``
    here previously stripped it and silently defeated the all-songs
    pagination (#10), degrading the Songs view to a single random page."""
    clean = {k: v for k, v in params.items() if v is not None}
    # doseq: a list value repeats the key (updatePlaylist's songIdToAdd=…
    # once per song). Plain strings are not expanded by urlencode.
    return urlencode(clean, doseq=True)


def _pick_lyrics(structured: List[dict]) -> Optional[dict]:
    """The structuredLyrics entry to show. Only ``main`` layers (``kind``
    absent = main; translation / pronunciation arrive with enhanced=true).
    Several mains are common — Navidrome 0.63+ returns a sidecar
    (.lrc/.ttml/.elrc/…) alongside the embedded tag, often one synced and
    one plain, in either order — so prefer a synced one with lines, then
    one with word cues among those, else the first."""
    mains = [
        e for e in structured
        if isinstance(e, dict) and (e.get("kind") or "main") == "main"
    ]
    if not mains:
        return None
    synced = [e for e in mains if e.get("synced") and e.get("line")]
    if synced:
        return next((e for e in synced if e.get("cueLine")), synced[0])
    return mains[0]


def _first_cue_line_per_index(cue_lines: List[dict]) -> Dict[int, dict]:
    """index → cueLine. Several cueLines share an index when agents split a
    line (lead + background vocals); the spec puts the ``main`` agent's
    first, and that's the one we highlight."""
    out: Dict[int, dict] = {}
    for cl in cue_lines:
        if not isinstance(cl, dict):
            continue
        try:
            idx = int(cl.get("index"))
        except (TypeError, ValueError):
            continue
        out.setdefault(idx, cl)
    return out


def _cues_for_line(raw_text: str, cue_line: Optional[dict], ticks) -> List[Dict[str, Any]]:
    """OpenSubsonic cues (UTF-8 byte offsets into ``cueLine.value``,
    inclusive end) → Jellyfin LyricLineCue shape (character Position /
    exclusive EndPosition into the line's displayed — stripped — Text,
    Start/End in ticks). The cueLine's text may be only part of the line
    (one agent's layer); it's located inside the line, and a line it
    can't be placed in gets no cues (line-level highlight still works)."""
    if not cue_line or not cue_line.get("cue"):
        return []
    value = cue_line.get("value") or ""
    at = raw_text.find(value) if value else -1
    if at < 0:
        return []
    base = at - (len(raw_text) - len(raw_text.lstrip()))
    text_len = len(raw_text.strip())
    data = value.encode("utf-8")

    def char_at(byte_off: int) -> int:
        return len(data[: max(0, byte_off)].decode("utf-8", errors="ignore"))

    out: List[Dict[str, Any]] = []
    for c in cue_line["cue"]:
        try:
            pos = char_at(int(c["byteStart"])) + base
            end = char_at(int(c["byteEnd"]) + 1) + base
            start = ticks(int(c["start"]))
        except (KeyError, TypeError, ValueError):
            return []
        pos, end = max(0, min(pos, text_len)), max(0, min(end, text_len))
        if end <= pos:
            continue
        cue_end = c.get("end")
        out.append({
            "Position": pos,
            "EndPosition": end,
            "Start": start,
            "End": ticks(int(cue_end)) if cue_end is not None else None,
        })
    out.sort(key=lambda c: c["Start"])
    return out


_AUTO_IMPORTED = re.compile(r"^Auto-imported from '(.+)'$")


def _playlist_source_file(comment) -> str:
    """The file a playlist was imported from, or "". Navidrome notes it in
    the comment ("Auto-imported from 'X.m3u'"). Deleting such a playlist
    only drops Navidrome's copy — its next scan of that folder imports the
    file again — so the delete confirmation says so."""
    m = _AUTO_IMPORTED.match(str(comment or "").strip())
    return m.group(1) if m else ""


class SubsonicProvider(MediaProvider):
    """Subsonic / OpenSubsonic / Navidrome backend."""

    # Music-only server: an empty ``musicFolderId`` already returns the
    # union of every music folder, so the empty parent IS the "all
    # libraries" query. The multi-library selection layer relies on this
    # to keep the all/both case a single unfiltered round-trip.
    scopes_music_by_library = False

    # The all-songs feed (search3, see _get_songs) has no sort parameter —
    # get_items' sort_by/sort_order never reach the wire, so the songs
    # surface must sort client-side across pages.
    sorts_songs_server_side = False

    # Smart-playlist fields with no data on this backend: adapted items
    # carry no CommunityRating (Subsonic ratings are the binary star —
    # smart_rule_eval treats None as non-matching) and _adapt_song
    # deliberately omits LastPlayedDate. Rules on these fields would build
    # permanently-empty playlists; the editor warns.
    unsupported_smart_fields = frozenset({"rating", "last_played"})

    def __init__(self):
        self.settings = get_settings()
        self.session = requests.Session()
        # Size the connection pool to the run_async worker pool (8): the
        # library grid fans many parallel _request calls through this one
        # shared session, and urllib3's default pool (10, but with
        # block=False it silently discards+reopens connections once full)
        # under that contention produced spurious connection errors that
        # tripped the connectivity monitor offline. A pool that matches
        # the fan-out keeps those requests on warm keep-alive connections.
        _adapter = requests.adapters.HTTPAdapter(
            pool_connections=16, pool_maxsize=16
        )
        self.session.mount("http://", _adapter)
        self.session.mount("https://", _adapter)
        self._server_url = self.settings.server_url.rstrip("/")
        # Subsonic doesn't have a separate user_id — username is the
        # identifier. We persist the username under user_id for
        # consistency with the Jellyfin code path so the LoginView /
        # Settings / Account page logic doesn't have to branch.
        self._username = self.settings.username or self.settings.user_id
        self._password = self.settings.access_token
        # LDAP-backed servers reject token+salt (error 41); authenticate()
        # falls back to plain-password auth and persists that choice.
        # Restore it here so a provider rebuilt on launch keeps using plain
        # auth instead of reverting to token auth and looping into logout.
        self._auth_mode_plain = self.settings.subsonic_auth_mode_plain
        # The stored secret is an OpenSubsonic API key, not a password —
        # see authenticate().
        self._auth_mode_api_key = self.settings.subsonic_auth_mode_api_key
        # (server_url, {extension name: versions}) — see _extensions().
        self._ext_cache: Optional[Tuple[str, Dict[str, List[int]]]] = None
        # The last state told to the server: item id, state, position in ms,
        # time.monotonic() (see _report_state).
        self._reported: Optional[Tuple[str, str, int, float]] = None

    # ── Identity ──────────────────────────────────────────────────────

    @property
    def kind(self) -> str:
        return "subsonic"

    @property
    def server_url(self) -> str:
        return self._server_url

    @property
    def user_id(self) -> str:
        return self._username

    @property
    def access_token(self) -> str:
        return self._password

    @property
    def device_id(self) -> str:
        return self.settings.device_id

    @property
    def is_authenticated(self) -> bool:
        # Backfill from settings on the first read after construction.
        # `settings.access_token` does its own dual-store (keyring +
        # QSettings) lookup, so this read is fast and resilient even
        # when the keyring is sleepy on boot. Gated by `_backfill_done`
        # so a confirmed-empty store doesn't re-read on every property
        # access.
        if not self._password and not getattr(self, "_backfill_done", False):
            self._password = self.settings.access_token
            self._backfill_done = True
        ok = bool(self._username and self._password and self._server_url)
        if not getattr(self, "_boot_auth_logged", False):
            logger.debug(
                "boot-auth: url=%s user=%s token_len=%s is_auth=%s",
                "set" if self._server_url else "empty",
                "set" if self._username else "empty",
                len(self._password),
                ok,
            )
            self._boot_auth_logged = True
        return ok

    # ── Auth helpers ──────────────────────────────────────────────────

    def _auth_params(self) -> dict:
        """Per-request auth params for token+salt mode. A fresh salt
        is generated each call (Subsonic spec requires ≥6 random
        characters; we use 16 hex chars for headroom). Combined with
        ``c=jellytoast`` this also stamps every request as belonging
        to our client in Navidrome's logs / per-player profiles.

        Note: ``f`` (response format) is deliberately *not* included
        here — JSON formatting is REST-only. Including ``f=json`` on
        stream / getCoverArt URLs makes Navidrome and friends return
        a JSON error envelope instead of raw audio / image bytes, so
        mpv plays nothing and image decoders see invalid data. The
        ``_request`` helper adds ``f=json`` itself; ``_build_url``
        does not."""
        if getattr(self, "_auth_mode_api_key", False):
            # OpenSubsonic API key (Navidrome 0.65+): the key alone names
            # the user. Sending u/p/t/s alongside it is an error (43).
            return {"apiKey": self._password, "v": PROTOCOL_VERSION, "c": CLIENT_NAME}
        if getattr(self, "_auth_mode_plain", False):
            # LDAP-backed account: the server rejected token+salt (error
            # 41), so every request must carry the plain password (``p=``).
            # Relies on HTTPS for transport security, same as the spec's
            # plain scheme. Without this branch, post-login requests revert
            # to token auth and the server keeps returning 41 → logout loop.
            return {
                "u": self._username,
                "p": self._password,
                "v": PROTOCOL_VERSION,
                "c": CLIENT_NAME,
            }
        salt = secrets.token_hex(8)
        token = hashlib.md5((self._password + salt).encode("utf-8")).hexdigest()
        return {
            "u": self._username,
            "t": token,
            "s": salt,
            "v": PROTOCOL_VERSION,
            "c": CLIENT_NAME,
        }

    def _build_url(
        self, path: str, params: Optional[dict] = None, server_url: Optional[str] = None
    ) -> str:
        """Construct a fully-authed Subsonic URL for binary endpoints
        (stream, getCoverArt). No ``f=json`` — the server returns raw
        bytes for these and including the format param can flip it
        into a JSON error envelope instead."""
        full = dict(self._auth_params())
        if params:
            full.update(params)
        url = (server_url or self._server_url).rstrip("/")
        return f"{url}/rest/{path}?{_build_query(full)}"

    def _request(
        self, path: str, params: Optional[dict] = None, server_url: Optional[str] = None
    ) -> dict:
        """``_get_json``, and note a failure: most browse calls below answer
        one with an empty list (see ``take_request_error``)."""
        try:
            return self._get_json(path, params, server_url)
        except Exception as e:
            _failed.last = e
            raise

    def take_request_error(self) -> Optional[Exception]:
        error = getattr(_failed, "last", None)
        _failed.last = None
        return error

    def _get_json(
        self, path: str, params: Optional[dict] = None, server_url: Optional[str] = None
    ) -> dict:
        """GET a Subsonic JSON endpoint, returning the inner
        subsonic-response dict. Raises ``SubsonicError`` on a failed
        status, ``requests`` exceptions on network errors.

        Feeds the connectivity tracker (jellytoast.offline) on the way out
        so reachable/unreachable transitions are observable. A
        SubsonicError or HTTPError counts as ``note_success`` because
        the server *is* reachable — only the request was wrong; a
        ``RequestException`` (timeout, DNS, connection refused) is the
        real "network down" signal."""
        full = dict(self._auth_params())
        full["f"] = "json"
        if params:
            full.update(params)
        base = (server_url or self._server_url).rstrip("/")
        url = f"{base}/rest/{path}?{_build_query(full)}"
        # Split connect/read timeout: a *gone* server (host unreachable
        # / Pi powered off) fails the connect in ~3s instead of hanging
        # the full read budget; a slow-but-alive server still gets 15s
        # to answer. Without the short connect timeout, every call to a
        # dead server stalls its caller for 15s.
        from jellytoast import offline as _offline

        try:
            r = self.session.get(url, timeout=(3.05, 15))
        except requests.exceptions.ReadTimeout:
            # The TCP connect SUCCEEDED — the server is reachable, it was
            # just slow to send the body. A big Navidrome generating cover
            # thumbnails on demand for a multi-thousand-album library can
            # blow past the 15s read budget for a while. Counting that as a
            # network failure trips auto-offline mid-browse (and on a flap
            # back online, re-trips), so we do NOT slander the connection:
            # leave the failure counter untouched (neither success nor
            # failure) and just re-raise so the caller handles the slow page.
            # A genuinely dead host still fails the 3.05s CONNECT timeout
            # below, which does count.
            raise
        except requests.exceptions.RequestException:
            _offline.note_request_failure()
            raise
        _offline.note_request_success()
        r.raise_for_status()
        body = r.json() if r.content else {}
        resp = body.get("subsonic-response", {})
        if resp.get("status") == "failed":
            err = resp.get("error") or {}
            code = err.get("code", -1)
            if code in (40, 41, 44):
                # Definitive auth-reject (44: the API key was revoked) — feed the auth-failure tracker
                # so the UI can drop to LoginView after a string of
                # these. Silent "No albums yet" with bad stored creds
                # is the worst stuck state to leave the user in.
                _offline.note_auth_failure()
            raise SubsonicError(
                code,
                err.get("message", "Unknown Subsonic error"),
            )
        # Subsonic response was "ok" → auth worked. Reset the
        # auth-failure counter so a transient code-40 earlier in the
        # session doesn't accumulate toward the threshold.
        _offline.note_auth_success()
        return resp

    def _extensions(self) -> Dict[str, List[int]]:
        """OpenSubsonic extensions the server advertises (name → versions),
        cached per server URL so a ``with_url`` / re-login re-asks. A plain
        Subsonic server errors the call — cached as "none"; a network error
        isn't cached, so a later call retries."""
        url = self._server_url
        cache = getattr(self, "_ext_cache", None)
        if cache is not None and cache[0] == url:
            return cache[1]
        try:
            resp = self._request("getOpenSubsonicExtensions")
        except SubsonicError:
            exts: Dict[str, List[int]] = {}
        except Exception:
            return {}
        else:
            exts = {
                e["name"]: list(e.get("versions") or [])
                for e in resp.get("openSubsonicExtensions") or []
                if isinstance(e, dict) and e.get("name")
            }
        self._ext_cache = (url, exts)
        return exts

    # ── Auth tier ─────────────────────────────────────────────────────

    def probe(self, server_url: str) -> Optional[ServerInfo]:
        """Pre-auth ping. Subsonic's /rest/ping responds even without
        credentials (it returns a failed status with code 10 "missing
        required parameter username"), and the response carries the
        server type + version regardless. We use that to confirm a
        Subsonic-compatible server lives at the URL."""
        try:
            qs = _build_query(
                {
                    "v": PROTOCOL_VERSION,
                    "c": CLIENT_NAME,
                    "f": "json",
                }
            )
            url = f"{server_url.rstrip('/')}/rest/ping?{qs}"
            r = requests.get(url, timeout=5)
            r.raise_for_status()
            body = r.json() if r.content else {}
            resp = body.get("subsonic-response")
        except Exception:
            return None
        if not resp:
            return None
        # Either status confirms a Subsonic server. The "failed"
        # path is what we'll typically see (no creds in this probe)
        # but the response shape proves the URL is valid.
        if resp.get("status") not in ("ok", "failed"):
            return None
        # OpenSubsonic adds a 'type' field; vanilla Subsonic doesn't.
        # Server name comes back from getLicense after auth; the probe
        # only sees the protocol version and server's daemon name.
        product = resp.get("type", "Subsonic")
        return ServerInfo(
            server_id=server_url.rstrip("/"),  # no formal ServerId pre-auth
            name=resp.get("serverVersion", "") or product,
            product_name=product,
            version=resp.get("version", ""),
            raw=resp,
        )

    # Navidrome's API keys start with this; other servers' keys are tried
    # only after the password route is refused (see authenticate()).
    _NAVIDROME_KEY_PREFIX = "nds_"

    def _supports_api_key(self) -> bool:
        return "apiKeyAuthentication" in self._extensions()

    def _sign_in_with_api_key(self, key: str, typed_username: str) -> str:
        """Verify ``key`` as an OpenSubsonic API key and return the account
        name it belongs to (``tokenInfo``; the typed name if the server
        lacks that call). Leaves the provider in key mode on success and
        clean on failure."""
        self._username = typed_username
        self._password = key
        self._auth_mode_plain = False
        self._auth_mode_api_key = True
        try:
            try:
                resp = self._request("tokenInfo")
                name = (resp.get("tokenInfo") or {}).get("username") or typed_username
            except SubsonicError as e:
                if e.code in (40, 41, 42, 43, 44):
                    raise
                self._request("ping")
                name = typed_username
        except Exception:
            self._username = ""
            self._password = ""
            self._auth_mode_api_key = False
            raise
        self._username = name
        return name

    def authenticate(self, server_url: str, username: str, password: str) -> AuthResult:
        """Sign in by sending a credentialed ping. Subsonic has no
        separate login endpoint — every request is independently
        authenticated. We use ping as a credential test.

        The password field also takes an OpenSubsonic API key (Navidrome
        0.65+, made per player in Navidrome's UI, revocable): one that
        looks like Navidrome's is tried as a key straight away; any other
        is tried as a key only after the server turns it down as a
        password. A key signs in as the user it belongs to, whatever was
        typed as the username."""
        self._server_url = server_url.rstrip("/")
        self._username = username
        self._password = password
        # Reset to token auth; the fallbacks below flip it to plain or key.
        self._auth_mode_plain = False
        self._auth_mode_api_key = False
        # A pasted key often brings a stray space or newline with it; keys
        # never contain whitespace, so trim one that looks like a key.
        key = password.strip()
        if key.startswith(self._NAVIDROME_KEY_PREFIX) and self._supports_api_key():
            username = self._sign_in_with_api_key(key, username)
            return self._persist_sign_in(username, key)
        try:
            self._request("ping")
        except SubsonicError as e:
            self._username = ""
            self._password = ""
            # Code 41: server requires plain-password auth (LDAP). Try
            # a fallback request with p=password instead of t/s.
            if e.code == 41:
                # Re-attempt with plain password embedded in URL.
                # This is unfortunate but it's what the spec calls
                # for. Persist the password and rely on HTTPS for
                # transport security.
                self._username = username
                self._password = password
                # _auth_params() honors this flag and emits plain (p=)
                # auth for every subsequent request; persisted below so it
                # survives a relaunch.
                self._auth_mode_plain = True
                try:
                    # _auth_mode_plain is set, so _request()'s _auth_params()
                    # emits the plain (p=) form. Going through _request (not a
                    # bespoke helper) keeps this fallback ping observable to the
                    # connectivity / auth-failure trackers.
                    self._request("ping")
                except Exception:
                    # Plain-auth fallback also failed — don't leave the
                    # provider in a dirty half-authed state (mirror the
                    # non-41 branch's cleanup) before propagating.
                    self._username = ""
                    self._password = ""
                    self._auth_mode_plain = False
                    raise
                # If we got here, plain-pass auth works. Persist.
            elif e.code == 40 and password and self._supports_api_key():
                # Not the password — maybe it's an API key. If the key is
                # refused too, report the original "wrong password".
                try:
                    username = self._sign_in_with_api_key(key, username)
                except SubsonicError:
                    raise e from None
                password = key
            else:
                raise
        except Exception:
            # No answer (a slow or unreachable server): nothing was verified,
            # so don't pass for signed in until the next restart.
            self._username = ""
            self._password = ""
            raise
        return self._persist_sign_in(username, password)

    def _persist_sign_in(self, username: str, password: str) -> AuthResult:
        """Save credentials that were just verified."""
        self.settings.server_url = self._server_url
        self.settings.username = username
        self.settings.user_id = username
        self.settings.access_token = password
        self.settings.provider_kind = "subsonic"
        self.settings.subsonic_auth_mode_plain = self._auth_mode_plain
        self.settings.subsonic_auth_mode_api_key = self._auth_mode_api_key
        # Force-flush QSettings to disk RIGHT NOW. Auto-sync is on a
        # periodic timer + a destructor flush, but the destructor only
        # fires on a clean QCoreApplication shutdown — the tray-Quit
        # path tears the app down in ways that bypass it on KDE, and
        # any unflushed credential writes are silently lost. The token
        # survives via the keyring daemon; username/user_id are
        # QSettings-only and were the missing piece making next-boot
        # is_auth=False even though the token round-tripped.
        self.settings.flush()
        return AuthResult(
            server_url=self._server_url,
            user_id=username,
            username=username,
            access_token=password,
        )

    def verify_session(self) -> bool:
        # Trust persisted creds at boot. Confirmed 2026-05-16 on the
        # user's Navidrome: the first /rest/ping after a process
        # restart can return subsonic-response.status=failed + code 40
        # ("wrong password") even when the password is bit-for-bit
        # identical to what the user just successfully signed in with
        # (verified via SHA-256 fingerprints — see boot-auth log
        # diagnostics). The same credentials submitted via authenticate
        # are accepted immediately. Likely a Navidrome-side per-IP /
        # per-session cache quirk after the previous process's
        # connections were dropped.
        #
        # Matches Jellyfin's actual philosophy: only return False when
        # we KNOW credentials are gone (no username, no token, no URL).
        # If the persisted token is truly bad, the user will discover
        # that on the first real API call (which will show empty
        # surfaces or a 401-equivalent) and can re-auth then. Better
        # than a false-positive logout that forces re-entering the
        # exact same password the dual-store already has correct.
        return self.is_authenticated

    def server_logout(self) -> bool:
        """No-op. Subsonic is stateless per request — there's no
        session to revoke server-side. Local credential clearing
        (handled by the host) is sufficient."""
        return True

    def with_url(self, new_url: str) -> "SubsonicProvider":
        """Re-point this provider at ``new_url``. Subsonic is stateless
        per request, so swapping the base URL leaves auth (username +
        password) intact and the next ``_request`` lands at the new
        host immediately. Returns ``self`` for chaining."""
        self._server_url = (new_url or "").rstrip("/")
        return self

    # ── Adapters ──────────────────────────────────────────────────────

    @staticmethod
    def _adapt_album(s: dict) -> Dict[str, Any]:
        """Subsonic album JSON → Jellyfin-shape dict. The fields
        we project are the ones the views actually read; everything
        else stays in _subsonic_raw if a view ever needs to peek."""
        return {
            "Id": s.get("id", ""),
            "Name": s.get("name", "") or s.get("title", ""),
            "Type": "MusicAlbum",
            "AlbumArtist": s.get("artist", ""),
            "AlbumArtists": (
                [{"Id": s.get("artistId", ""), "Name": s.get("artist", "")}]
                if s.get("artistId")
                else []
            ),
            "ProductionYear": s.get("year"),
            "PremiereDate": "",
            "ChildCount": s.get("songCount", 0),
            "Genres": [s.get("genre")] if s.get("genre") else [],
            "ImageTags": ({"Primary": s.get("coverArt")} if s.get("coverArt") else {}),
            # `created` / `played` (ISO 8601) map onto Jellyfin's
            # DateCreated / UserData.LastPlayedDate — same projection
            # _adapt_song does for created — so date-keyed consumers
            # (the multi-library rail/union merges sort on these) read
            # ONE path on both backends. Songs deliberately have no
            # LastPlayedDate (Subsonic doesn't expose it per track);
            # albums DO carry `played`.
            "DateCreated": s.get("created"),
            "UserData": {
                "IsFavorite": bool(s.get("starred")),
                "PlayCount": s.get("playCount", 0),
                "LastPlayedDate": s.get("played"),
            },
            "_subsonic_raw": s,
        }

    @staticmethod
    def _adapt_artist(s: dict) -> Dict[str, Any]:
        return {
            "Id": s.get("id", ""),
            "Name": s.get("name", ""),
            "Type": "MusicArtist",
            "ChildCount": s.get("albumCount", 0),
            "Genres": [],
            "ImageTags": ({"Primary": s.get("coverArt")} if s.get("coverArt") else {}),
            "UserData": {"IsFavorite": bool(s.get("starred"))},
            "_subsonic_raw": s,
        }

    @staticmethod
    def _adapt_song(s: dict) -> Dict[str, Any]:
        # Jellyfin's RunTimeTicks is 100ns; Subsonic's duration is
        # whole seconds. Convert.
        duration_ticks = (s.get("duration", 0) or 0) * 10_000_000
        return {
            "Id": s.get("id", ""),
            "Name": s.get("title", "") or s.get("name", ""),
            "Type": "Audio",
            "MediaType": "Audio",
            # Container = file extension (Subsonic's `suffix`). Drives
            # Chromecast direct-play MIME lookup; anything outside the
            # Cast SDK's supported set falls through to a transcode.
            "Container": (s.get("suffix") or "").lower(),
            "Album": s.get("album", ""),
            "AlbumId": s.get("albumId", ""),
            "AlbumPrimaryImageTag": s.get("coverArt"),
            "AlbumArtist": s.get("artist", ""),
            "Artists": [s.get("artist", "")] if s.get("artist") else [],
            "ArtistItems": (
                [{"Id": s.get("artistId", ""), "Name": s.get("artist", "")}]
                if s.get("artistId")
                else []
            ),
            "IndexNumber": s.get("track"),
            "ParentIndexNumber": s.get("discNumber") or 1,
            "ProductionYear": s.get("year"),
            "RunTimeTicks": duration_ticks,
            "Genres": [s.get("genre")] if s.get("genre") else [],
            # Subsonic's per-song `created` timestamp (ISO 8601) maps
            # onto Jellyfin's DateCreated so the smart-rule date_added
            # field refines uniformly across backends. Subsonic has no
            # per-track last-played timestamp, so LastPlayedDate is
            # deliberately absent — a `last_played` rule simply never
            # matches on Subsonic (documented in smart_rule_schema).
            "DateCreated": s.get("created"),
            # MusicBrainz recording id (Navidrome/OpenSubsonic surface it on
            # the raw song), projected into the Jellyfin ProviderIds shape so
            # consumers (scrobble MBID lookup) read ONE path on both backends
            # instead of peeking into the private _subsonic_raw stash.
            "ProviderIds": (
                {"MusicBrainzTrack": s["musicBrainzId"]}
                if isinstance(s.get("musicBrainzId"), str) and s.get("musicBrainzId")
                else {}
            ),
            "UserData": {
                "IsFavorite": bool(s.get("starred")),
                "PlayCount": s.get("playCount", 0),
            },
            # OpenSubsonic classical metadata (Navidrome 0.63+): the work a
            # track belongs to and its movement within it. Jellyfin has no
            # equivalent, so the keys are simply absent there.
            "Work": next(
                (w.get("name") for w in s.get("works") or [] if isinstance(w, dict) and w.get("name")),
                "",
            ),
            "Movement": next(
                (
                    {"Name": m.get("name"), "Number": m.get("number"), "Count": m.get("count")}
                    for m in s.get("movements") or []
                    if isinstance(m, dict) and m.get("name")
                ),
                {},
            ),
            "_subsonic_raw": s,
        }

    # ── Browse tier ───────────────────────────────────────────────────

    def get_libraries(self) -> List[Dict[str, Any]]:
        """Subsonic music folders → Jellyfin-shaped library list. We
        fake CollectionType="music" since Subsonic doesn't have a
        type taxonomy beyond music."""
        try:
            resp = self._request("getMusicFolders")
        except Exception:
            return []
        folders = (resp.get("musicFolders") or {}).get("musicFolder") or []
        return [
            {
                "Id": str(f.get("id", "")),
                "Name": f.get("name", ""),
                "CollectionType": "music",
            }
            for f in folders
        ]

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
    ) -> Dict[str, Any]:
        """Multi-purpose browse — switches on item_type. Maps to
        Subsonic's getAlbumList2 / search3 / getStarred2 etc."""
        if item_type == "MusicAlbum":
            return self._get_albums(
                parent_id=parent_id,
                limit=limit,
                start_index=start_index,
                sort_by=sort_by,
                sort_order=sort_order,
                genre_id=genre_ids,
                filters=filters,
                year=years,
            )
        if item_type == "MusicArtist":
            # Subsonic's getArtists returns an indexed list (by
            # alphabet bucket); flattened to a single list of
            # adapted artist dicts. Forward parent_id so the Artists
            # surface honours the multi-library picker exactly like
            # Albums/Songs do (without it, selecting one library left
            # the Artists tab showing every folder's artists).
            artists = self.get_artists(
                limit=limit or 200,
                start_index=start_index,
                parent_id=parent_id,
            )
            return {"Items": artists, "TotalRecordCount": len(artists)}
        if item_type == "Audio":
            if "IsFavorite" in {f.strip() for f in (filters or "").split(",")}:
                return self._get_starred_songs(
                    parent_id=parent_id,
                    limit=limit,
                    start_index=start_index,
                    sort_by=sort_by,
                    sort_order=sort_order,
                    genre_id=genre_ids,
                )
            return self._get_songs(
                parent_id=parent_id,
                limit=limit,
                start_index=start_index,
                genre_id=genre_ids,
            )
        if item_type == "Playlist":
            return self._get_playlists()
        return {"Items": [], "TotalRecordCount": 0}

    def _get_albums(
        self,
        parent_id: str,
        limit: int,
        start_index: int,
        sort_by: str,
        sort_order: str,
        genre_id: str,
        filters: str,
        year: str = "",
    ) -> Dict[str, Any]:
        # Map Jellyfin SortBy keys to Subsonic getAlbumList2 types.
        # Subsonic's set is fixed; we pick the closest equivalent
        # and rely on client-side re-sort (already in library_grid)
        # for compound sorts that don't map.
        first_key = (sort_by or "SortName").split(",", 1)[0]
        filter_set = {f.strip() for f in (filters or "").split(",") if f.strip()}
        # Content filters (IsFavorite / IsPlayed) win over the sort key:
        # they select the getAlbumList2 *type* that actually narrows the
        # set (starred / recent / frequent); the requested sort is then applied
        # client-side below. Checking them AFTER the sort-key branches used
        # to silently drop the filter under any mapped sort — Favorites +
        # sort-by-AlbumArtist returned the WHOLE library — and left the
        # AlbumArtist client re-sort branch dead. Cross-provider parity
        # break vs Jellyfin, which applies IsFavorite regardless of sort.
        if "IsFavorite" in filter_set:
            kind = "starred"
        elif "IsPlayed" in filter_set:
            # Both of these list played albums only: "recent" newest play
            # first, "frequent" most plays first. "Recently played" sorts by
            # DatePlayed, so without the check it showed the most played.
            kind = "recent" if first_key == "DatePlayed" else "frequent"
        elif first_key == "AlbumArtist":
            kind = "alphabeticalByArtist"
        elif first_key == "PremiereDate" or first_key == "ProductionYear":
            kind = "byYear"
        elif first_key == "DateCreated":
            kind = "newest"
        elif first_key == "DatePlayed":
            kind = "recent"
        elif first_key == "Random":
            kind = "random"
        else:
            kind = "alphabeticalByName"
        params = {
            "type": kind,
            "size": min(limit, 500),  # Subsonic caps at 500
            "offset": start_index,
        }
        if genre_id:
            params["type"] = "byGenre"
            params["genre"] = genre_id
        if year:
            # byYear with same fromYear/toYear narrows to a single
            # year. Overrides the sort-derived type — the user clicked
            # the year specifically, so the filter wins over the sort.
            try:
                y = int(year)
                params["type"] = "byYear"
                params["fromYear"] = y
                params["toYear"] = y
            except (TypeError, ValueError):
                pass
        if params["type"] == "byYear" and "fromYear" not in params:
            # Sort-by-year without an explicit year filter: Subsonic's
            # byYear requires a fromYear/toYear pair or it returns no
            # results. Default to the widest range so the server still
            # returns the full library, sorted chronologically. Order
            # matters — fromYear < toYear is "ascending", flipping
            # them inverts the result order, which lets us honor the
            # jellytoast sort-direction toggle.
            if sort_order == "Descending":
                params["fromYear"] = 9999
                params["toYear"] = 0
            else:
                params["fromYear"] = 0
                params["toYear"] = 9999
        if parent_id:
            params["musicFolderId"] = parent_id
        try:
            resp = self._request("getAlbumList2", params)
        except Exception:
            return {"Items": [], "TotalRecordCount": 0}
        albums = (resp.get("albumList2") or {}).get("album") or []
        items = [self._adapt_album(a) for a in albums]
        if kind == "starred" and first_key in ("SortName", "AlbumArtist"):
            # getAlbumList2 type=starred returns server star-date order and
            # ignores our sort key. Re-sort client-side so the Favorites
            # rail matches the requested SortName/AlbumArtist ordering —
            # and the Jellyfin provider, which sends SortBy to the server
            # (cross-provider parity). Article-stripped so "The X" sorts
            # under X, matching library_grid.
            field = "AlbumArtist" if first_key == "AlbumArtist" else "Name"
            items = sorted(
                items,
                key=lambda it: article_stripped_key(it.get(field) or ""),
                reverse=(sort_order == "Descending"),
            )
        return {"Items": items, "TotalRecordCount": len(items)}

    def _get_songs(
        self, parent_id: str, limit: int, start_index: int, genre_id: str
    ) -> Dict[str, Any]:
        if genre_id:
            params = {"genre": genre_id, "count": min(limit, 500), "offset": start_index}
            if parent_id:
                params["musicFolderId"] = parent_id
            try:
                resp = self._request("getSongsByGenre", params)
            except Exception:
                return {"Items": [], "TotalRecordCount": 0}
            songs = (resp.get("songsByGenre") or {}).get("song") or []
        else:
            # No genre filter: list the whole library. Subsonic has no
            # dedicated "all songs" endpoint, so we use search3 with an
            # empty query — the Navidrome / OpenSubsonic convention for a
            # full-library song list — because it honours ``songOffset`` and
            # therefore paginates DETERMINISTICALLY (parity with Jellyfin's
            # all-songs view). The previous default, getRandomSongs, ignores
            # the offset and re-rolls an overlapping random batch on every
            # page; since it always returns a full ``size`` batch,
            # songs_view's ``len < PAGE_SIZE`` tail-stop never tripped on a
            # >500-track library → duplicate rows + endless pagination (#10).
            size = min(limit, 500)
            params = {
                "query": "",
                "songCount": size,
                "songOffset": start_index,
                "albumCount": 0,
                "artistCount": 0,
            }
            if parent_id:
                params["musicFolderId"] = parent_id
            try:
                resp = self._request("search3", params)
            except Exception:
                return {"Items": [], "TotalRecordCount": 0}
            songs = (resp.get("searchResult3") or {}).get("song") or []
            if not songs and start_index == 0:
                # Some legacy Subsonic / Airsonic builds don't treat an
                # empty query as match-all and return nothing. Fall back to a
                # single random page so the Songs view isn't empty. Because
                # an empty search3 at any offset > 0 returns [] (handled
                # above), the background cascade still stops after this one
                # page instead of re-rolling random batches forever.
                fallback = self.get_random_audio_items(parent_id, size)
                return {"Items": fallback, "TotalRecordCount": len(fallback)}
        items = [self._adapt_song(s) for s in songs]
        return {"Items": items, "TotalRecordCount": len(items)}

    def _starred_songs(self, folder_id: str = "") -> List[Dict[str, Any]]:
        """Every song the user starred, in the server's order, optionally
        from one library folder only. Raises if the request fails."""
        params = {"musicFolderId": folder_id} if folder_id else {}
        resp = self._request("getStarred2", params)
        out: List[Dict[str, Any]] = []
        for s in (resp.get("starred2") or {}).get("song") or []:
            item = self._adapt_song(s)
            # Every song in the getStarred2 payload is a favorite by
            # construction; some servers omit the per-song `starred`
            # timestamp in this response, so force the flag on so a
            # downstream refine on is_favorite doesn't drop them.
            item.setdefault("UserData", {})["IsFavorite"] = True
            out.append(item)
        return out

    def _get_starred_songs(
        self,
        parent_id: str,
        limit: int,
        start_index: int,
        sort_by: str,
        sort_order: str,
        genre_id: str,
    ) -> Dict[str, Any]:
        """The liked songs. The all-songs feed (search3) can't filter on the
        star, so these come from getStarred2, which returns all of them at
        once: sort and page them here."""
        from jellytoast.library_selection import union_sort_key

        try:
            items = self._starred_songs(parent_id)
        except Exception:
            return {"Items": [], "TotalRecordCount": 0}
        if genre_id:
            items = [it for it in items if genre_id in it["Genres"]]
        # Same order as Jellyfin's songs by title (jellyfin_api.get_items).
        by = "Name,Album" if sort_by == "SortName" else sort_by
        items.sort(key=union_sort_key(by), reverse=(sort_order == "Descending"))
        page = items[start_index : start_index + limit]
        return {"Items": page, "TotalRecordCount": len(items)}

    def _get_playlists(self) -> Dict[str, Any]:
        try:
            resp = self._request("getPlaylists")
        except Exception:
            return {"Items": [], "TotalRecordCount": 0}
        pls = (resp.get("playlists") or {}).get("playlist") or []
        me = (self._username or "").lower()
        items = [
            {
                "Id": str(p.get("id", "")),
                "Name": p.get("name", ""),
                "Type": "Playlist",
                "ChildCount": p.get("songCount", 0),
                "Genres": [],
                "ImageTags": ({"Primary": p.get("coverArt")} if p.get("coverArt") else {}),
                "UserData": {"IsFavorite": False},
                # Only the owner can delete; OpenSubsonic servers also flag
                # someone else's shared playlist read-only.
                "CanDelete": not p.get("readonly")
                and (not me or str(p.get("owner", me)).lower() == me),
                "SourceFile": _playlist_source_file(p.get("comment")),
                "_subsonic_raw": p,
            }
            for p in pls
        ]
        return {"Items": items, "TotalRecordCount": len(items)}

    def get_item(self, item_id: str) -> Dict[str, Any]:
        """Best-effort item lookup. Tries getAlbum first (album +
        songs), falls back to getArtist, then getSong. Returns the
        adapted dict; empty {} on miss."""
        try:
            resp = self._request("getAlbum", {"id": item_id})
            album = resp.get("album")
            if album:
                return self._adapt_album(album)
        except Exception:
            pass
        try:
            resp = self._request("getArtist", {"id": item_id})
            artist = resp.get("artist")
            if artist:
                return self._adapt_artist(artist)
        except Exception:
            pass
        try:
            resp = self._request("getSong", {"id": item_id})
            song = resp.get("song")
            if song:
                return self._adapt_song(song)
        except Exception:
            pass
        return {}

    def get_album_tracks(self, album_id: str) -> List[Dict[str, Any]]:
        try:
            resp = self._request("getAlbum", {"id": album_id})
        except Exception:
            return []
        album = resp.get("album") or {}
        songs = album.get("song") or []
        return [self._adapt_song(s) for s in songs]

    def get_artist_albums(self, artist_id: str) -> List[Dict[str, Any]]:
        try:
            resp = self._request("getArtist", {"id": artist_id})
        except Exception:
            return []
        artist = resp.get("artist") or {}
        albums = artist.get("album") or []
        hidden = self._album_ids_in_excluded_libraries(artist.get("name") or "")
        return [self._adapt_album(a) for a in albums if str(a.get("id")) not in hidden]

    def _album_ids_in_excluded_libraries(self, artist_name: str) -> set:
        """Ids of this artist's albums that live in a library the user has
        switched off. getArtist ignores ``musicFolderId`` (checked on
        Navidrome 0.64), so without this the artist page showed albums
        from every library: a Discovery download of one LUX track turned
        into a second and third "LUX" next to the real one. A
        folder-scoped search3 on the artist's name finds what each
        excluded library holds; anything it can't place stays visible."""
        from jellytoast import library_selection

        excluded = library_selection.excluded_ids()
        if not excluded or not artist_name:
            return set()
        hidden: set = set()
        for fid in excluded:
            try:
                resp = self._request(
                    "search3",
                    {
                        "query": artist_name,
                        "artistCount": 0,
                        "songCount": 0,
                        "albumCount": 500,
                        "musicFolderId": fid,
                    },
                )
            except Exception:
                continue
            for a in (resp.get("searchResult3") or {}).get("album") or []:
                hidden.add(str(a.get("id")))
        return hidden

    def get_artists(
        self, limit: int = 200, start_index: int = 0, parent_id: str = ""
    ) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {}
        if parent_id:
            # Subsonic/OpenSubsonic getArtists accepts musicFolderId to scope
            # to one library — parity with _get_albums/_get_songs. A server
            # that ignores it just returns the union (the prior behaviour).
            params["musicFolderId"] = parent_id
        try:
            resp = self._request("getArtists", params)
        except Exception:
            return []
        # Subsonic indexes artists alphabetically: artists.index is a
        # list of {name, artist:[...]}. Flatten and slice.
        indices = (resp.get("artists") or {}).get("index") or []
        flat: List[Dict[str, Any]] = []
        for idx in indices:
            for a in idx.get("artist") or []:
                flat.append(self._adapt_artist(a))
        if start_index:
            flat = flat[start_index:]
        if limit and limit > 0:
            flat = flat[:limit]
        return flat

    # ── Playlist editing (#238) ──
    supports_playlist_editing = True
    _PLAYLIST_BATCH = 50  # songs per request — keeps GET URLs short

    def get_playlists(self) -> List[Dict[str, Any]]:
        """Only playlists this user OWNS: Subsonic lets just the owner
        update one (a public playlist of someone else's would reject)."""
        items = self._get_playlists().get("Items", [])
        me = (self._username or "").lower()
        mine = [
            p
            for p in items
            if not me or str((p.get("_subsonic_raw") or {}).get("owner", me)).lower() == me
        ]
        return sorted(mine, key=lambda p: (p.get("Name") or "").lower())

    def add_to_playlist(self, playlist_id: str, item_ids: List[str]) -> None:
        for i in range(0, len(item_ids), self._PLAYLIST_BATCH):
            self._request(
                "updatePlaylist",
                {"playlistId": playlist_id, "songIdToAdd": item_ids[i : i + self._PLAYLIST_BATCH]},
            )

    def create_playlist(self, name: str, item_ids: List[str], private: bool = False) -> str:
        # Always private: a Subsonic playlist is until someone makes it public.
        first = item_ids[: self._PLAYLIST_BATCH]
        resp = self._request("createPlaylist", {"name": name, "songId": first})
        pid = str((resp.get("playlist") or {}).get("id", ""))
        if not pid:
            # Pre-1.14 Subsonic returns an empty body: find it by name
            # (newest wins if names repeat).
            same = [p for p in self.get_playlists() if p.get("Name") == name]
            same.sort(key=lambda p: str((p.get("_subsonic_raw") or {}).get("created", "")))
            pid = same[-1]["Id"] if same else ""
        if not pid:
            raise SubsonicError(-1, "created playlist not found")
        rest = item_ids[self._PLAYLIST_BATCH :]
        if rest:
            self.add_to_playlist(pid, rest)
        return pid

    def remove_from_playlist(self, playlist_id: str, entries: List[tuple]) -> None:
        # updatePlaylist removes by position in the playlist (0-based).
        positions = sorted({int(pos) for pos, _item in entries})
        if positions:
            self._request(
                "updatePlaylist", {"playlistId": playlist_id, "songIndexToRemove": positions}
            )

    def rename_playlist(self, playlist_id: str, name: str) -> None:
        self._request("updatePlaylist", {"playlistId": playlist_id, "name": name})

    def delete_playlist(self, playlist_id: str) -> None:
        self._request("deletePlaylist", {"id": playlist_id})

    def get_playlist_items(self, playlist_id: str) -> List[Dict[str, Any]]:
        try:
            resp = self._request("getPlaylist", {"id": playlist_id})
        except Exception:
            return []
        pl = resp.get("playlist") or {}
        entries = pl.get("entry") or []
        return [self._adapt_song(s) for s in entries]

    def get_genres(self) -> List[Dict[str, Any]]:
        try:
            resp = self._request("getGenres")
        except Exception:
            return []
        gens = (resp.get("genres") or {}).get("genre") or []
        return [
            {
                "Id": g.get("value", ""),  # Subsonic genres key by name
                "Name": g.get("value", ""),
                "Type": "MusicGenre",
            }
            for g in gens
        ]

    def get_resume_items(self, limit: int = 12, media_type: str = "") -> List[Dict[str, Any]]:
        """No real Subsonic equivalent — closest is "recently played"
        which we surface elsewhere. Return empty so the rail
        self-hides on the suggestions surface."""
        return []

    def get_latest_media(self, library_id: str = "", limit: int = 16) -> List[Dict[str, Any]]:
        """Maps to getAlbumList2?type=newest."""
        params = {"type": "newest", "size": min(limit, 500)}
        if library_id:
            params["musicFolderId"] = library_id
        try:
            resp = self._request("getAlbumList2", params)
        except Exception:
            return []
        albums = (resp.get("albumList2") or {}).get("album") or []
        return [self._adapt_album(a) for a in albums]

    def search(self, term: str, limit: int = 50, item_types: str = "") -> List[Dict[str, Any]]:
        """search3 returns three buckets at once. We flatten to the
        bucket the caller asked for via item_types — matches the
        Jellyfin search() shape used by the native search view."""
        params = {
            "query": term,
            "songCount": limit if "Audio" in item_types else 0,
            "albumCount": limit if "MusicAlbum" in item_types else 0,
            "artistCount": limit if "MusicArtist" in item_types else 0,
        }
        # If no specific type asked, fetch all three at modest counts.
        if not item_types:
            params["songCount"] = min(limit, 20)
            params["albumCount"] = min(limit, 20)
            params["artistCount"] = min(limit, 20)
        try:
            resp = self._request("search3", params)
        except Exception:
            return []
        result = resp.get("searchResult3") or {}
        out: List[Dict[str, Any]] = []
        if "MusicArtist" in item_types or not item_types:
            out.extend(self._adapt_artist(a) for a in (result.get("artist") or []))
        if "MusicAlbum" in item_types or not item_types:
            out.extend(self._adapt_album(a) for a in (result.get("album") or []))
        if "Audio" in item_types or not item_types:
            out.extend(self._adapt_song(s) for s in (result.get("song") or []))
        return out

    def search_all(
        self, term: str, songs: int = 12, albums: int = 14, artists: int = 14
    ) -> Dict[str, List[Dict[str, Any]]]:
        # search3 natively returns all three buckets, so a multi-type
        # query is one HTTP round-trip. The naive search()-per-type
        # path used to do three.
        params = {
            "query": term,
            "songCount": songs,
            "albumCount": albums,
            "artistCount": artists,
        }
        try:
            resp = self._request("search3", params)
        except Exception:
            return {"Audio": [], "MusicAlbum": [], "MusicArtist": []}
        result = resp.get("searchResult3") or {}
        return {
            "Audio": [self._adapt_song(s) for s in (result.get("song") or [])],
            "MusicAlbum": [self._adapt_album(a) for a in (result.get("album") or [])],
            "MusicArtist": [self._adapt_artist(a) for a in (result.get("artist") or [])],
        }

    def get_random_audio_items(self, parent_id: str, limit: int = 500) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {"size": min(limit, 500)}
        if parent_id:
            params["musicFolderId"] = parent_id
        try:
            resp = self._request("getRandomSongs", params)
        except Exception:
            return []
        songs = (resp.get("randomSongs") or {}).get("song") or []
        return [self._adapt_song(s) for s in songs]

    # ── Seeded radio ──────────────────────────────────────────────────

    def get_similar_songs(self, item_id: str, count: int = 50) -> List[Dict[str, Any]]:
        """``getSimilarSongs2`` — the v2 variant returns ID3-organized
        results keyed by Subsonic song IDs, where v1 returns deprecated
        artist IDs. Accepts song / album / artist IDs interchangeably;
        the server resolves the seed kind."""
        if not item_id:
            return []
        try:
            resp = self._request(
                "getSimilarSongs2",
                {
                    "id": item_id,
                    "count": count,
                },
            )
        except Exception:
            return []
        songs = (resp.get("similarSongs2") or {}).get("song") or []
        return [self._adapt_song(s) for s in songs]

    def get_instant_mix(self, item_id: str, count: int = 50) -> List[Dict[str, Any]]:
        """Subsonic has no native instant-mix endpoint; the closest
        match is ``getSimilarSongs2``, which is exactly what callers of
        ``get_similar_songs`` get. We alias here so the queue manager
        can semantically request a 'mix' on either provider without
        branching on ``provider.kind``."""
        return self.get_similar_songs(item_id, count=count)

    def get_artist_top_songs(
        self, artist_id: str, artist_name: str = "", count: int = 5
    ) -> List[Dict[str, Any]]:
        """``getTopSongs`` — by artist id where the server has OpenSubsonic
        ``topSongsByArtistId`` (Navidrome 0.64+), else by name, which can
        mix up same-named artists. Navidrome ranks from its external agents
        (Last.fm etc.); without one configured the list is empty and the
        artist page hides the section."""
        params: Dict[str, Any] = {"count": count}
        if artist_id and "topSongsByArtistId" in self._extensions():
            params["id"] = artist_id
        elif artist_name:
            params["artist"] = artist_name
        else:
            return []
        try:
            resp = self._request("getTopSongs", params)
        except Exception:
            return []
        songs = (resp.get("topSongs") or {}).get("song") or []
        return [self._adapt_song(s) for s in songs]

    def get_genre_radio(
        self, genre_name: str, count: int = 50, offset: int = 0
    ) -> List[Dict[str, Any]]:
        """``getSongsByGenre`` — Subsonic has no dedicated genre-radio
        endpoint, so this returns a randomly-sampled batch of tracks
        within the named genre. Order is server-defined; treat it as
        a bag of seeds rather than a curated sequence. ``offset``
        forwards to the endpoint's ``offset`` param so callers can
        page past already-played tracks."""
        if not genre_name:
            return []
        params: Dict[str, Any] = {
            "genre": genre_name,
            "count": count,
        }
        if offset > 0:
            params["offset"] = offset
        try:
            resp = self._request("getSongsByGenre", params)
        except Exception:
            return []
        songs = (resp.get("songsByGenre") or {}).get("song") or []
        return [self._adapt_song(s) for s in songs]

    # ── Stream URLs ────────────────────────────────────────────────────

    def get_audio_stream_url(self, item_id: str, quality: Optional[str] = None) -> str:
        """Stream URL honoring the user's `audio_quality` setting (or
        the ``quality`` override the download path passes).
        ``"original"`` (default) → format=raw, bit-perfect, server
        skips ffmpeg. Anything else (a string of kbps like ``"320"``)
        → format=mp3 + maxBitRate, server transcodes on demand for
        bandwidth-constrained playback. format=raw with a non-zero
        maxBitRate forces a transcode on older Navidrome builds, so
        we only set maxBitRate when not in raw mode."""
        if not item_id:
            return ""
        from jellytoast.settings import get_settings

        quality = (quality or get_settings().audio_quality or "original").strip().lower()
        if quality == "original":
            return self._build_url("stream", {"id": item_id, "format": "raw"})
        try:
            kbps = max(32, int(quality))
        except ValueError:
            kbps = 320
        return self._build_url(
            "stream",
            {
                "id": item_id,
                "format": "mp3",
                "maxBitRate": str(kbps),
            },
        )

    def get_video_stream_url(self, item_id: str) -> str:
        """Subsonic / Navidrome are music-only; no video. Returning
        empty string is safe because the queue manager only routes
        here when np.is_audio is False, which never happens for a
        music library."""
        return ""

    def get_audio_transcode_url(
        self, item_id: str, max_bitrate_kbps: int = 320, codec: str = "mp3"
    ) -> str:
        """Subsonic's stream endpoint takes ``format`` + ``maxBitRate``;
        the server transcodes on demand. We deliberately don't pass
        ``format=raw`` here (unlike get_audio_stream_url) — the cast
        path is precisely the case where we *want* a transcode."""
        if not item_id:
            return ""
        return self._build_url(
            "stream",
            {
                "id": item_id,
                "format": codec,
                "maxBitRate": str(max_bitrate_kbps),
            },
        )

    def get_image_url(
        self, item_id: str, image_type: str = "Primary", width: int = 400, fill: bool = False
    ) -> str:
        if not item_id:
            return ""
        # Subsonic getCoverArt takes the cover-art id, which for a
        # Subsonic-adapted item is what we stored at ImageTags.Primary
        # (often the album/artist id itself). Caller passes `item_id`
        # which works for albums/artists; for songs the AlbumPrimaryImageTag
        # / AlbumId is preferred but the song id also resolves on
        # Navidrome.
        from jellytoast.providers.base import cover_request_px

        return self._build_url(
            "getCoverArt",
            {
                "id": item_id,
                "size": cover_request_px(width),
            },
        )

    def keep_alive_url(self) -> str:
        """Cheap GET URL for periodic heartbeats — keeps QNAM's TCP
        connection (and TLS session) warm so the next real request
        doesn't pay a fresh handshake. Subsonic's /ping is the
        canonical no-op endpoint and returns ~50 bytes."""
        if not self.is_authenticated:
            return ""
        return self._build_url("ping", {})

    # ── Playback reporting ─────────────────────────────────────────────

    def report_playback_start(
        self,
        item_id: str,
        position_ticks: int = 0,
        play_session_id: str = "",
        play_method: str = "DirectStream",
        media_source_id: str = "",
    ) -> None:
        """Subsonic's "now playing" stamp. submission=false signals
        playback started; the server uses this for the 'now playing'
        row in admin tools and other clients listening for activity.
        A server with ``playbackReport`` gets that instead."""
        if not item_id:
            return
        if self._reports_playback():
            self._report_state(item_id, "starting", position_ticks)
            return
        try:
            self._request(
                "scrobble",
                {
                    "id": item_id,
                    "submission": "false",
                },
            )
        except Exception:
            pass

    def report_playback_progress(
        self,
        item_id: str,
        position_ticks: int,
        is_paused: bool = False,
        play_session_id: str = "",
        play_method: str = "DirectStream",
        media_source_id: str = "",
        event_name: str = "",
    ) -> None:
        """Plain Subsonic has no progress endpoint: nothing to send. With
        ``playbackReport`` the server moves the position on by itself, so
        it only hears about a pause, a resume and a jump."""
        # Only from what the start already found out: asked here, a server
        # that is gone would be asked again every few seconds.
        cache = getattr(self, "_ext_cache", None)
        if not item_id or cache is None or cache[0] != self._server_url:
            return
        if "playbackReport" not in cache[1]:
            return
        state = "paused" if is_paused else "playing"
        position_ms = position_ticks // 10_000
        last = getattr(self, "_reported", None)
        if last is not None and last[:2] == (item_id, state):
            expected = last[2]
            if not is_paused:
                expected += int((time.monotonic() - last[3]) * 1000)
            if abs(position_ms - expected) < self.PLAYBACK_DRIFT_MS:
                return
        self._report_state(item_id, state, position_ticks)

    def report_playback_stopped(
        self,
        item_id: str,
        position_ticks: int,
        play_session_id: str = "",
        play_method: str = "DirectStream",
        media_source_id: str = "",
        is_play: bool = True,
    ) -> None:
        """submission=true increments play count + adds to history, and
        the server takes it as it comes: the caller decides with
        ``is_play`` (half the song or 4 minutes, see player_backend)."""
        if not item_id:
            return
        if is_play:
            try:
                self._request(
                    "scrobble",
                    {
                        "id": item_id,
                        "submission": "true",
                    },
                )
            except Exception as e:
                # No-throw contract, but never log-free: on Subsonic this call
                # IS the play-count write and the server-side Last.fm /
                # ListenBrainz forward (in-app LB is gated off when the server
                # scrobbles) — a swallowed failure is an unrecoverable, invisible
                # lost scrobble with no queue/retry behind it.
                logger.warning("scrobble submission failed for %s: %s", item_id, e)
        if self._reports_playback():
            self._report_state(item_id, "stopped", position_ticks)

    # How far the position may be from where the server believes it is
    # before it is told again.
    PLAYBACK_DRIFT_MS = 3_000

    def _reports_playback(self) -> bool:
        return "playbackReport" in self._extensions()

    def _report_state(self, item_id: str, state: str, position_ticks: int) -> None:
        """OpenSubsonic ``reportPlayback``. ``ignoreScrobble`` always: the
        play count and the scrobble come from ``report_playback_stopped``'s
        submission, and the server would add a second one."""
        position_ms = max(0, position_ticks // 10_000)
        try:
            self._request(
                "reportPlayback",
                {
                    "mediaId": item_id,
                    "mediaType": "song",
                    "positionMs": position_ms,
                    "state": state,
                    "ignoreScrobble": "true",
                },
            )
        except SubsonicError as e:
            # Refused (a radio station isn't a song it knows): asking again
            # every few seconds wouldn't help, so it counts as told.
            logger.debug("reportPlayback %s refused for %s: %s", state, item_id, e)
        except Exception:
            self._reported = None  # didn't arrive: the next progress tries again
            return
        self._reported = (item_id, state, position_ms, time.monotonic())

    def mark_played(self, item_id: str) -> None:
        """Subsonic auto-marks played from the scrobble report; no
        separate "mark played" endpoint exists. No-op."""
        return

    def mark_unplayed(self, item_id: str) -> None:
        return

    def toggle_favorite(self, item_id: str, favorite: bool) -> None:
        if not item_id:
            return
        op = "star" if favorite else "unstar"
        try:
            self._request(op, {"id": item_id})
        except Exception as e:
            # The heart flips optimistically in the UI — log AND re-raise
            # so the caller's rollback fires (audit #234 finding 8);
            # swallowing here left the heart silently diverged.
            logger.warning("%s failed for %s: %s", op, item_id, e)
            raise

    def get_lyrics(self, item_id: str) -> Optional[Dict[str, Any]]:
        """Fetch lyrics via OpenSubsonic's getLyricsBySongId, projected
        into Jellyfin's get_lyrics shape so the lyrics rail in
        NowPlayingPage renders with no consumer-side branching.

        Subsonic delivers structured lyrics under
        ``lyricsList.structuredLyrics[i].line[j]`` with each line
        carrying ``start`` (milliseconds) and ``value`` (text). We map:
          line.value  -> "Text"
          line.start  -> "Start" in 100-ns ticks (1ms = 10_000 ticks)
        which is exactly the Jellyfin /Audio/{id}/Lyrics shape — the
        rail's "synced if any Start > 0" heuristic Just Works.

        OpenSubsonic-only path; vanilla Subsonic's older getLyrics
        (artist+title plain-text) is not supported here. Navidrome,
        the primary Subsonic target, implements getLyricsBySongId.
        """
        if not item_id:
            return None
        params: Dict[str, Any] = {"id": item_id}
        # songLyrics v2 (Navidrome 0.63+): enhanced=true adds word-level
        # cueLines — the karaoke highlight — plus translation /
        # pronunciation entries, which _pick_lyrics filters back out.
        if 2 in self._extensions().get("songLyrics", []):
            params["enhanced"] = "true"
        try:
            resp = self._request("getLyricsBySongId", params)
        except Exception:
            return None
        container = resp.get("lyricsList") or {}
        chosen = _pick_lyrics(container.get("structuredLyrics") or [])
        raw_lines = (chosen or {}).get("line") or []
        if not raw_lines:
            return None
        # `offset` (ms): positive means lyrics appear sooner.
        try:
            offset = int(chosen.get("offset") or 0)
        except (TypeError, ValueError):
            offset = 0

        def ticks(ms) -> int:
            return max(0, int(ms) - offset) * 10_000

        cue_lines = _first_cue_line_per_index(chosen.get("cueLine") or [])
        lines: List[Dict[str, Any]] = []
        for i, ln in enumerate(raw_lines):
            raw_text = ln.get("value") or ""
            start_ms = int(ln.get("start") or 0)
            line: Dict[str, Any] = {
                "Text": raw_text.strip(),
                "Start": ticks(start_ms) if start_ms else 0,
            }
            cues = _cues_for_line(raw_text, cue_lines.get(i), ticks)
            if cues:
                line["Cues"] = cues
            lines.append(line)
        return {"Lyrics": lines}

    # ── Internet radio ────────────────────────────────────────────────
    #
    # Subsonic 1.16.1 + OpenSubsonic CRUD. Read is anonymous; create /
    # update / delete are admin-only — non-admin users hit a Subsonic
    # error code 50 (generic auth failure) from Navidrome on the write
    # endpoints, which surfaces as a SubsonicError to the caller.

    def get_internet_radio_stations(self, strict: bool = False) -> List[Dict[str, Any]]:
        """Subsonic ``getInternetRadioStations.view``. Returns the raw
        per-station dicts (id / name / streamUrl / homePageUrl, plus
        OpenSubsonic's optional ``coverArt``). Empty list when the
        server has no stations defined or when the request itself
        fails — the UI's "no stations" state is the same in both cases
        (``strict`` raises instead, for a UI that tells them apart)."""
        try:
            resp = self._request("getInternetRadioStations")
        except Exception:
            if strict:
                raise
            return []
        container = resp.get("internetRadioStations") or {}
        stations = container.get("internetRadioStation") or []
        return list(stations)

    def create_internet_radio_station(
        self, name: str, stream_url: str, home_page_url: Optional[str] = None
    ) -> Dict[str, Any]:
        """Subsonic ``createInternetRadioStation.view``. Admin-only on
        Navidrome. The endpoint returns an empty ``subsonic-response``
        on success — to keep parity with the dict-return contract we
        re-fetch the station list and return the matching entry by
        ``streamUrl`` (the only stable identifier the caller knew
        before the create, since the server mints the id)."""
        params: Dict[str, Any] = {"name": name, "streamUrl": stream_url}
        if home_page_url:
            params["homepageUrl"] = home_page_url
        self._request("createInternetRadioStation", params)
        # Find the freshly-created entry. Matching on streamUrl is the
        # least-bad heuristic; name collisions are legal in Subsonic.
        for s in self.get_internet_radio_stations():
            if s.get("streamUrl") == stream_url and s.get("name") == name:
                return s
        # Fallback: the create succeeded server-side but the read-back
        # missed (race condition or aggressive server cache). Hand back
        # what the caller knew so the UI can render optimistically.
        return {
            "id": "",
            "name": name,
            "streamUrl": stream_url,
            "homePageUrl": home_page_url or "",
        }

    def update_internet_radio_station(
        self, station_id: str, name: str, stream_url: str, home_page_url: Optional[str] = None
    ) -> Dict[str, Any]:
        """Subsonic ``updateInternetRadioStation.view``. Admin-only.
        Same return-shape rationale as create: re-fetch + match on id
        so the caller gets a server-authoritative dict back."""
        params: Dict[str, Any] = {
            "id": station_id,
            "name": name,
            "streamUrl": stream_url,
        }
        if home_page_url is not None:
            # Empty string is a valid "clear the homepage" signal; only
            # drop the param when the caller passes None to mean "leave
            # untouched". (Subsonic's spec doesn't distinguish the two
            # at the endpoint level; this is jellytoast convention.)
            params["homepageUrl"] = home_page_url
        self._request("updateInternetRadioStation", params)
        for s in self.get_internet_radio_stations():
            if str(s.get("id")) == str(station_id):
                return s
        return {
            "id": station_id,
            "name": name,
            "streamUrl": stream_url,
            "homePageUrl": home_page_url or "",
        }

    def delete_internet_radio_station(self, station_id: str) -> None:
        """Subsonic ``deleteInternetRadioStation.view``. Admin-only."""
        self._request("deleteInternetRadioStation", {"id": station_id})

    # ── Smart playlists ────────────────────────────────────────────────

    def query_items(self, rules: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Evaluate a smart-playlist rule set against Subsonic.

        Strategy: pick the most selective rule with a native server
        query, fire that, then run the full rule set through the
        Python refinement pass (``jellytoast.providers.smart_rule_eval``)
        to apply everything else. If no rule maps to a server query
        (e.g. only ``play_count`` / ``rating`` / ``artist`` /
        ``album``), fall back to a broad fetch — an empty-query
        ``search3`` sweep of the whole library (up to
        ``_BROAD_FETCH_SONG_CAP`` songs), or on legacy servers without
        that convention, ``getAlbumList2`` capped at
        ``_BROAD_FETCH_CAP`` albums expanded via parallel ``getAlbum``
        calls — then refine in Python.

        Server-native legs::

            genre equals X         → getSongsByGenre?genre=X
            year equals X          → getAlbumList2?type=byYear fromYear=X
            year greater_than X    → getAlbumList2?type=byYear fromYear=X+1
            year less_than X       → getAlbumList2?type=byYear toYear=X-1
            year between [lo, hi]  → getAlbumList2?type=byYear fromYear=lo
            is_favorite equals T   → getStarred2 (only `equals True`;
                                     `equals False` has no native
                                     endpoint and refines client-side)

        Refined in Python (no server-side filter on Subsonic)::

            genre not_equals, contains
            artist equals / contains / starts_with / ends_with
            album  equals / contains / starts_with / ends_with
            play_count any op
            rating any op
            is_favorite equals False
            date_added any op          — adapted items carry the song's
                                         `created` timestamp as
                                         DateCreated; the rule refines
                                         client-side. Subsonic has no
                                         "added in last N days" filter.
            last_played any op         — Subsonic exposes no per-track
                                         last-played timestamp, so the
                                         rule can never match on this
                                         backend (documented in
                                         smart_rule_schema).
            multi-rule match=all (AND) — server leg picks one, refine
                                         enforces the rest
            multi-rule match=any (OR)  — broad fetch + Python OR

        ``limit`` truncates after sort. ``sort`` / ``sort_desc`` apply
        in the Python refine layer over the adapted items. Grey-listed
        songs are out before either (``greylist``).
        """
        from jellytoast.providers.smart_rule_schema import validate_rules

        errors = validate_rules(rules)
        if errors:
            raise ValueError("invalid smart-playlist rule set: " + "; ".join(errors))

        raw_rules = rules.get("rules") or []
        if not raw_rules:
            return []

        match = rules.get("match", "all")
        mappable = [r for r in raw_rules if _is_server_mappable(r)]

        # Scope every server leg to the user's library selection — the
        # same fetch plan the browse surfaces resolve (#226: without
        # this, a smart playlist previewed/played tracks from libraries
        # the picker had deselected). [""] = unscoped whole server.
        folders = self._smart_folder_plan()

        if match == "any" and len(raw_rules) > 1:
            return self._evaluate_any(raw_rules, mappable, rules, folders)
        return self._evaluate_all(raw_rules, mappable, rules, folders)

    def _evaluate_all(
        self,
        raw_rules: List[Dict[str, Any]],
        mappable: List[Dict[str, Any]],
        rules: Dict[str, Any],
        folders: List[str],
    ) -> List[Dict[str, Any]]:
        """AND semantics. Pick the most selective server-mappable rule
        (first wins — rule order is the user's selectivity hint), fetch
        the candidates, then refine on the remaining rules in Python."""
        from jellytoast import greylist
        from jellytoast.providers.smart_rule_eval import refine_items

        if mappable:
            server_rule = mappable[0]
            candidates = self._query_single_native(server_rule, folders)
            # Server query already enforced server_rule; refine the rest.
            remaining = [r for r in raw_rules if r is not server_rule]
        else:
            candidates = self._broad_fetch(folders)
            remaining = raw_rules

        refine_rules = dict(rules)
        refine_rules["rules"] = remaining
        return refine_items(greylist.without(candidates), refine_rules)

    def _evaluate_any(
        self,
        raw_rules: List[Dict[str, Any]],
        mappable: List[Dict[str, Any]],
        rules: Dict[str, Any],
        folders: List[str],
    ) -> List[Dict[str, Any]]:
        """OR semantics. Each mappable rule contributes its server-
        fetched matches; non-mappable rules drive a broad fetch and a
        per-rule Python filter. Deduped union, sorted + limited."""
        from jellytoast import greylist
        from jellytoast.providers.smart_rule_eval import (
            matches_rule,
            sort_items,
        )

        seen: set = set()
        merged: List[Dict[str, Any]] = []

        def _accept(item: Dict[str, Any]) -> None:
            iid = item.get("Id")
            if iid and iid not in seen:
                seen.add(iid)
                merged.append(item)

        for rule in mappable:
            for item in self._query_single_native(rule, folders):
                _accept(item)

        non_mappable = [r for r in raw_rules if r not in mappable]
        if non_mappable:
            broad = self._broad_fetch(folders)
            for item in broad:
                if any(matches_rule(item, r) for r in non_mappable):
                    _accept(item)

        merged = sort_items(
            greylist.without(merged),
            rules.get("sort"),
            bool(rules.get("sort_desc", False)),
        )
        limit = rules.get("limit")
        if isinstance(limit, int) and not isinstance(limit, bool):
            if limit == 0:
                return []
            if limit > 0:
                merged = merged[:limit]
        return merged

    # Maximum number of albums to pull in the no-mappable-rule
    # fallback path. Subsonic's getAlbumList2 caps each request at 500
    # and we don't paginate further in v1 — the rule engine documents
    # this so power users with a 10 000+ album library know to keep
    # at least one server-mappable rule in the set.
    _BROAD_FETCH_CAP = 500
    _BROAD_FETCH_PAGE = 500
    _BROAD_FETCH_SONG_CAP = 20_000

    def _query_single_native(
        self, rule: Dict[str, Any], folders: List[str]
    ) -> List[Dict[str, Any]]:
        """Translate one server-mappable rule into a Subsonic call —
        one per selected library folder (``""`` = unscoped) — and
        return the merged adapted item list. Caller is responsible for
        applying the remaining refines via ``refine_items``."""
        field, op, value = rule["field"], rule["op"], rule["value"]

        def _scoped(params: Dict[str, Any], fid: str) -> Dict[str, Any]:
            return {**params, "musicFolderId": fid} if fid else params

        if field == "genre" and op == "equals":
            batches: List[List[Dict[str, Any]]] = []
            for fid in folders:
                # Paginate — a single request silently capped the rule at
                # 500 songs (audit #234 finding 6), so a genre with more
                # tracks lost its tail. Same bounded-sweep shape as
                # ``_broad_fetch_one``.
                songs: List[Dict[str, Any]] = []
                offset = 0
                while offset < self._BROAD_FETCH_SONG_CAP:
                    params = _scoped(
                        {"genre": value, "count": 500, "offset": offset}, fid
                    )
                    try:
                        resp = self._request("getSongsByGenre", params)
                    except Exception:
                        break
                    page = (resp.get("songsByGenre") or {}).get("song") or []
                    songs += page
                    if len(page) < 500:
                        break
                    offset += 500
                batches.append([self._adapt_song(s) for s in songs])
            return self._merge_folder_results(batches or [[]])

        if field == "year" and op in (
            "equals",
            "greater_than",
            "less_than",
            "between",
        ):
            from_year, to_year = _year_bounds(op, value)
            album_ids: List[str] = []
            for fid in folders:
                # Paginate — getAlbumList2 caps each request at 500, so a
                # broad year range on a big library lost every album past
                # the first page (audit #234 finding 6).
                offset = 0
                while len(album_ids) < self._BROAD_FETCH_SONG_CAP:
                    params = _scoped(
                        {
                            "type": "byYear",
                            "size": 500,
                            "offset": offset,
                            "fromYear": from_year,
                            "toYear": to_year,
                        },
                        fid,
                    )
                    try:
                        resp = self._request("getAlbumList2", params)
                    except Exception:
                        break
                    albums = (resp.get("albumList2") or {}).get("album") or []
                    album_ids += [a.get("id", "") for a in albums]
                    if len(albums) < 500:
                        break
                    offset += 500
            # An album can't live in two folders; keep order, drop dupes.
            album_ids = list(dict.fromkeys(a for a in album_ids if a))
            tracks = self._album_tracks_many(album_ids)
            # getAlbumList2 byYear filters by ALBUM year, but a track's own
            # ProductionYear can differ (re-releases, compilations) — drop
            # tracks whose known year falls outside the rule's bounds. Tracks
            # with no year stay (don't over-filter on missing data).
            def _track_in_year(t):
                y = t.get("ProductionYear")
                return not isinstance(y, int) or from_year <= y <= to_year

            return [t for t in tracks if _track_in_year(t)]

        if field == "is_favorite" and op == "equals" and value:
            # getStarred2 returns the user's starred songs directly.
            # Only `equals True` reaches here (see _is_server_mappable);
            # `equals False` is a broad-fetch + Python refine.
            batches = []
            for fid in folders:
                try:
                    batches.append(self._starred_songs(fid))
                except Exception:
                    continue
            return self._merge_folder_results(batches or [[]])

        # The mappable check should have prevented us getting here.
        return []

    def _album_tracks_many(self, album_ids: List[str]) -> List[Dict[str, Any]]:
        """Fetch tracks for many albums with a bounded worker pool.

        One ``getAlbum`` round-trip per album is unavoidable on this
        API, but doing them serially made a broad smart-playlist
        resolve take tens of seconds (one LAN round-trip × hundreds of
        albums). ``ThreadPoolExecutor.map`` preserves album order so
        results stay deterministic; ``get_album_tracks`` already maps
        per-album failure to ``[]``. This runs on an async_io worker
        (never the GUI thread), and the pool stays below requests'
        default 10-connection per-host limit.
        """
        ids = [a for a in album_ids if a]
        if not ids:
            return []
        if len(ids) == 1:
            return list(self.get_album_tracks(ids[0]))
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=min(8, len(ids))) as pool:
            batches = list(pool.map(self.get_album_tracks, ids))
        return [t for batch in batches for t in batch]

    def _broad_fetch(self, folders: List[str]) -> List[Dict[str, Any]]:
        """Candidate sweep for rules with no native leg, one sweep per
        selected library folder (``""`` = whole server), merged."""
        return self._merge_folder_results(
            [self._broad_fetch_one(fid) for fid in folders] or [[]]
        )

    def _broad_fetch_one(self, folder_id: str) -> List[Dict[str, Any]]:
        """Full sweep of one folder (or the whole server for ``""``).

        Primary path: paginate ``search3`` with an empty query — the
        Navidrome / OpenSubsonic match-all convention already used by
        the Songs view (``_get_songs``). Each song row carries every
        field the refine pass reads (year / genre / playCount /
        starred / created), so no per-album expansion is needed:
        ~N/500 round-trips instead of one per album, and no 500-album
        tail loss. ``_BROAD_FETCH_SONG_CAP`` bounds pathological
        libraries; hitting it is logged (matches beyond it are missed).

        Legacy servers (Airsonic, old Subsonic) that don't treat an
        empty query as match-all return nothing on the first page —
        those fall back to the old album walk, now parallelised.
        """
        songs: List[Dict[str, Any]] = []
        offset = 0
        while offset < self._BROAD_FETCH_SONG_CAP:
            params = {
                "query": "",
                "songCount": self._BROAD_FETCH_PAGE,
                "songOffset": offset,
                "albumCount": 0,
                "artistCount": 0,
            }
            if folder_id:
                params["musicFolderId"] = folder_id
            try:
                resp = self._request("search3", params)
            except Exception:
                if offset == 0:
                    return self._broad_fetch_albums(folder_id)
                logger.warning(
                    "smart-playlist broad fetch aborted mid-sweep at offset %d; "
                    "refining over the %d songs fetched so far",
                    offset,
                    len(songs),
                )
                return songs
            page = (resp.get("searchResult3") or {}).get("song") or []
            if not page and offset == 0:
                return self._broad_fetch_albums(folder_id)
            songs.extend(self._adapt_song(s) for s in page)
            if len(page) < self._BROAD_FETCH_PAGE:
                return songs
            offset += self._BROAD_FETCH_PAGE
        logger.warning(
            "smart-playlist broad fetch hit the %d-song cap; "
            "matches beyond it are not considered",
            self._BROAD_FETCH_SONG_CAP,
        )
        return songs

    def _broad_fetch_albums(self, folder_id: str = "") -> List[Dict[str, Any]]:
        """Album-walk fallback sweep: up to ``_BROAD_FETCH_CAP`` albums
        expanded to tracks (parallelised). Larger libraries lose tail
        matches — the pre-search3 v1 limit, now only reachable on
        servers without empty-query ``search3``."""
        params = {
            "type": "alphabeticalByArtist",
            "size": self._BROAD_FETCH_CAP,
            "offset": 0,
        }
        if folder_id:
            params["musicFolderId"] = folder_id
        try:
            resp = self._request("getAlbumList2", params)
        except Exception:
            return []
        albums = (resp.get("albumList2") or {}).get("album") or []
        return self._album_tracks_many([a.get("id", "") for a in albums])

    # ── Metadata editing ───────────────────────────────────────────────

    def update_track_metadata(self, item_id: str, edits: Dict[str, Any]) -> Dict[str, Any]:
        """Subsonic / OpenSubsonic / Navidrome have no server-side
        tag-edit endpoint (file is the source of truth) — see
        ``docs/research/tag_editing.md`` § 2 for the survey. The UI
        layer gates this behind ``can_edit_metadata`` so it should
        never actually be reached; we raise loudly so it's obvious if
        a caller forgot the gate."""
        raise NotImplementedError(
            "Subsonic / Navidrome do not expose a metadata-edit endpoint; "
            "tag editing is Jellyfin-only."
        )

    # ── Cache control ──────────────────────────────────────────────────

    def invalidate_meta_cache(self, item_id: str = "") -> None:
        # No in-memory cache yet on this provider. When we add one
        # (mirroring JellyfinAPI._meta_cache) this hooks in.
        return

    def close(self) -> None:
        """Close the requests.Session so its connection pool is released
        when this provider is discarded (sign-out / kind switch). The
        session is per-instance (built in __init__), so a fresh provider
        gets a fresh session — safe to close here."""
        try:
            session = getattr(self, "session", None)
            if session is not None:
                session.close()
        except Exception:
            pass
