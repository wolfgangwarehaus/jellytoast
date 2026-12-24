"""Settings dialog — the Scrobbling (ListenBrainz, Last.fm) page.

Split out of ``settings_dialog.py``: a mixin of ``SettingsDialog`` (it uses
the dialog's widgets, settings handle and shared helpers via ``self``).
Strings use ``QCoreApplication.translate("SettingsDialog", …)`` rather than
``self.tr`` so they keep the SettingsDialog translation context — lupdate
files a mixin's ``self.tr`` under the MIXIN's name, which never matches at
runtime.
"""

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from jellytoast.design_tokens import (
    TYPE_CAPTION,
    rad,
    type_qss,
)
from jellytoast.settings_widgets import WrapCheckBox
from jellytoast.theme import _hex_to_rgb
from jellytoast.ui_helpers import (
    TEXT_DIM,
    TEXT_FAINT,
    ink_alpha,
)


class _ScrobblingPageMixin:
    def _restamp_scrobble_banner(self) -> None:
        """(Re)apply the double-scrobble banner's stylesheet. The
        confirmatory ("your server is scrobbling for you") state is
        accent-tinted; the other two states use a neutral ink wash. The
        accent variant reads the LIVE accent so a swatch swap retints it —
        called both at build time and from ``_reapply_accent``. No-op
        before the banner exists."""
        warning = getattr(self, "_scrobble_banner", None)
        if warning is None:
            return
        if getattr(self, "_scrobble_banner_accent", False):
            from jellytoast.ui_helpers import ACCENT as _ACCENT_NOW

            ar, ag, ab = _hex_to_rgb(_ACCENT_NOW)
            border = f"rgba({ar},{ag},{ab},0.30)"
            bg = f"rgba({ar},{ag},{ab},0.08)"
        else:
            border = ink_alpha(0.12)
            bg = ink_alpha(0.03)
        from jellytoast import look

        if look.terminal():
            from jellytoast.settings_terminal import notice_qss

            warning.setStyleSheet(notice_qss(accent=getattr(self, "_scrobble_banner_accent", False)))
            return
        warning.setStyleSheet(
            f"color: {TEXT_DIM}; {type_qss(TYPE_CAPTION)}"
            f"padding: 10px 12px; border: 1px solid {border};"
            f"border-radius: {rad(8)}px; background: {bg};"
        )

    # ── Page: Scrobbling ────────────────────────────────────────────────
    # ListenBrainz is fully live (token validate, server-scrobble
    # detection, offline queue). The Last.fm client has no Settings UI
    # (no API key registered); its backend stays in jellytoast.scrobble.
    def _build_scrobbling(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(14)

        # ── Double-scrobble guidance / detection banner ──────────────
        # Three states drive the banner copy + style:
        # 1. Server-side scrobbling DETECTED for at least one service:
        #    confirmatory tone — "your server is scrobbling for you,
        #    in-app is off". Per-service enable checkboxes are also
        #    disabled below to make the chosen state obvious.
        # 2. Server is Navidrome but detection hasn't confirmed a second
        #    scrobbler yet (no recent foreign listens, or LB unreachable):
        #    strong reminder phrased toward Navidrome specifically.
        # 3. Anything else: generic guidance — same tone as the original
        #    warning, just covering the manual-config case.
        srv_lf = self.s.server_scrobbles_lastfm
        srv_lb = self.s.server_scrobbles_listenbrainz
        is_navidrome = self.s.server_is_navidrome
        check_done = self.s.server_scrobble_check_done
        if srv_lf or srv_lb:
            services = []
            if srv_lf:
                services.append("Last.fm")
            if srv_lb:
                services.append("ListenBrainz")
            joined = QCoreApplication.translate("SettingsDialog", " and ").join(services)
            warning_text = QCoreApplication.translate(
                "SettingsDialog",
                "Your server is scrobbling {0} for you — "
                "the in-app option for that service is turned off so "
                "tracks aren't counted twice.",
            ).format(joined)
            # Confirmatory state → accent-tinted. Derived from the LIVE
            # accent (not the old hardcoded purple) + re-stamped on accent
            # change so it follows a swatch swap like every other tinted
            # surface.
            self._scrobble_banner_accent = True
        elif is_navidrome and not check_done:
            warning_text = QCoreApplication.translate(
                "SettingsDialog",
                "This is a Navidrome server. If you've already enabled "
                "Last.fm or ListenBrainz scrobbling there, leave these "
                "off — otherwise every track is counted twice.",
            )
            self._scrobble_banner_accent = False
        else:
            warning_text = QCoreApplication.translate(
                "SettingsDialog",
                "If your music server already scrobbles "
                "(e.g. Navidrome's built-in Last.fm / ListenBrainz "
                "integration), leave these off — otherwise every "
                "track is counted twice.",
            )
            self._scrobble_banner_accent = False
        v.addWidget(self._section_header(QCoreApplication.translate("SettingsDialog", "SERVER SCROBBLING")))
        warning = QLabel(warning_text)
        warning.setWordWrap(True)
        self._scrobble_banner = warning
        self._restamp_scrobble_banner()
        v.addWidget(warning)

        # ── Re-check button ───────────────────────────────────────────
        # Detection works by inspecting the submission_client of the user's
        # recent ListenBrainz listens (jellytoast stamps "jellytoast"; the
        # server stamps its own name). It runs on login + app start, but a
        # button lets the user re-run it on demand — e.g. right after they
        # set up server-side scrobbling, before there are enough foreign
        # listens for the boot check to catch.
        recheck_row = QHBoxLayout()
        recheck_row.setSpacing(8)
        self._scrobble_recheck_btn = QPushButton(
            QCoreApplication.translate("SettingsDialog", "Re-check server scrobbling")
        )
        self._scrobble_recheck_btn.setObjectName("ghost")
        self._scrobble_recheck_status = QLabel("")
        self._scrobble_recheck_status.setWordWrap(True)
        self._scrobble_recheck_status.setStyleSheet(
            f"color: {TEXT_FAINT}; {type_qss(TYPE_CAPTION)}"
        )

        def _scrobble_recheck():
            from jellytoast.scrobble import refresh_server_scrobble_flags

            self._scrobble_recheck_btn.setEnabled(False)
            self._scrobble_recheck_status.setText(
                QCoreApplication.translate(
                    "SettingsDialog", "Checking your recent ListenBrainz listens…"
                )
            )

            def _done(res):
                try:
                    self._scrobble_recheck_btn.setEnabled(True)
                    if not getattr(res, "checked", False):
                        self._scrobble_recheck_status.setText(
                            QCoreApplication.translate(
                                "SettingsDialog",
                                "Couldn't check — ListenBrainz isn't configured, "
                                "or the server was unreachable.",
                            )
                        )
                    elif getattr(res, "server_scrobbles", False):
                        who = ", ".join(res.foreign_clients) or QCoreApplication.translate(
                            "SettingsDialog", "another client"
                        )
                        self._scrobble_recheck_status.setText(
                            QCoreApplication.translate(
                                "SettingsDialog",
                                "Detected another scrobbler ({0}) on your account "
                                "— in-app ListenBrainz paused to avoid duplicates. "
                                "Reopen this page to refresh the controls.",
                            ).format(who)
                        )
                    else:
                        self._scrobble_recheck_status.setText(
                            QCoreApplication.translate(
                                "SettingsDialog",
                                "No second scrobbler found in your recent listens.",
                            )
                        )
                except RuntimeError:
                    pass  # dialog closed before the probe returned

            refresh_server_scrobble_flags(on_done=_done)

        self._scrobble_recheck_btn.clicked.connect(_scrobble_recheck)
        recheck_row.addWidget(self._scrobble_recheck_btn)
        recheck_row.addWidget(self._scrobble_recheck_status, 1)
        v.addLayout(recheck_row)

        # ── ListenBrainz ──────────────────────────────────────────────
        v.addWidget(self._section_header("ListenBrainz"))

        self._lb_enabled = WrapCheckBox(
            QCoreApplication.translate("SettingsDialog", "Enable ListenBrainz scrobbling")
        )
        self._lb_enabled.setChecked(self.s.listenbrainz_enabled)
        self._lb_enabled.toggled.connect(lambda v: setattr(self.s, "listenbrainz_enabled", v))
        v.addWidget(self._lb_enabled)
        if srv_lb:
            # Lock the in-app toggle off when a second scrobbler is
            # detected. Tooltip surfaces the *why* on hover.
            self._lb_enabled.setEnabled(False)
            self._lb_enabled.setToolTip(
                QCoreApplication.translate(
                    "SettingsDialog",
                    "A second scrobbler (your server) is already submitting "
                    "these listens to ListenBrainz. In-app scrobbling is paused "
                    "to avoid duplicates.",
                )
            )
            # Escape hatch: if the detected 'other' scrobbler is actually a
            # different app (not this server), the user can force jellytoast
            # to scrobble anyway (accepting duplicates).
            self._lb_override = WrapCheckBox(
                QCoreApplication.translate("SettingsDialog", "Scrobble from jellytoast anyway")
            )
            self._lb_override.setChecked(self.s.scrobble_in_app_anyway)
            self._lb_override.setToolTip(
                QCoreApplication.translate(
                    "SettingsDialog",
                    "Submit listens from jellytoast even though another scrobbler "
                    "was detected on your ListenBrainz account. Only use this if "
                    "that other scrobbler isn't your music server — otherwise "
                    "every track is counted twice.",
                )
            )
            self._lb_override.toggled.connect(
                lambda val: setattr(self.s, "scrobble_in_app_anyway", val)
            )
            v.addWidget(self._lb_override)

        token_row = QHBoxLayout()
        token_row.setSpacing(8)
        token_row.addWidget(
            self._field_label(QCoreApplication.translate("SettingsDialog", "User token"))
        )
        self._lb_token_edit = QLineEdit()
        self._lb_token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._lb_token_edit.setText(self.s.listenbrainz_token)
        self._lb_token_edit.setPlaceholderText(
            QCoreApplication.translate("SettingsDialog", "Paste from listenbrainz.org/profile/")
        )
        self._lb_token_edit.editingFinished.connect(self._on_lb_token_changed)
        # Cap the token + URL line edits at a sensible width — at full
        # row stretch (the previous setup) they read absurdly wide
        # for the short string they hold. A trailing stretch on the
        # row pushes the Validate button left of the page's right
        # edge to match.
        if not (getattr(self, "_compact", False) or __import__("jellytoast.platform_compat", fromlist=["x"]).is_mobile_shell()):
            self._lb_token_edit.setMinimumWidth(260)
        self._lb_token_edit.setMaximumWidth(260)
        token_row.addWidget(self._lb_token_edit)
        self._lb_validate_btn = QPushButton(
            QCoreApplication.translate("SettingsDialog", "Validate")
        )
        self._lb_validate_btn.setObjectName("ghost")
        self._lb_validate_btn.clicked.connect(self._on_lb_validate)
        token_row.addWidget(self._lb_validate_btn)
        token_row.addStretch(1)
        v.addLayout(token_row)

        # Status line: "Connected as <name>" or "Not validated yet".
        self._lb_status = QLabel(self._lb_status_text())
        self._lb_status.setStyleSheet(f"color: {TEXT_FAINT}; {type_qss(TYPE_CAPTION)}")
        v.addWidget(self._lb_status)

        url_row = QHBoxLayout()
        url_row.setSpacing(8)
        url_row.addWidget(
            self._field_label(QCoreApplication.translate("SettingsDialog", "Server URL"))
        )
        self._lb_url_edit = QLineEdit()
        self._lb_url_edit.setText(self.s.listenbrainz_url)
        self._lb_url_edit.setPlaceholderText("https://api.listenbrainz.org")
        self._lb_url_edit.editingFinished.connect(
            lambda: setattr(
                self.s,
                "listenbrainz_url",
                self._lb_url_edit.text().strip() or "https://api.listenbrainz.org",
            )
        )
        if not (getattr(self, "_compact", False) or __import__("jellytoast.platform_compat", fromlist=["x"]).is_mobile_shell()):
            self._lb_url_edit.setMinimumWidth(260)
        self._lb_url_edit.setMaximumWidth(260)
        self._lb_url_edit.setCursorPosition(0)
        url_row.addWidget(self._lb_url_edit)
        url_row.addStretch(1)
        v.addLayout(url_row)

        return page

    def _lb_status_text(self) -> str:
        name = self.s.listenbrainz_username
        if name:
            return QCoreApplication.translate("SettingsDialog", "Connected as {0}.").format(name)
        if self.s.listenbrainz_token:
            return QCoreApplication.translate(
                "SettingsDialog", "Token saved — click Validate to confirm."
            )
        return QCoreApplication.translate("SettingsDialog", "Not validated yet.")

    def _on_lb_token_changed(self):
        new_token = (self._lb_token_edit.text() or "").strip()
        if new_token == self.s.listenbrainz_token:
            return
        self.s.listenbrainz_token = new_token
        # Username on file no longer matches the new token — clear it
        # so the status line goes back to "Token saved — click Validate".
        self.s.listenbrainz_username = ""
        self._lb_status.setText(self._lb_status_text())

    def _on_lb_validate(self):
        from jellytoast.async_io import run_async
        from jellytoast.scrobble import listenbrainz as _lb

        token = (self._lb_token_edit.text() or "").strip()
        url = (self._lb_url_edit.text() or "").strip() or _lb.DEFAULT_BASE_URL
        if not token:
            self._lb_status.setText(
                QCoreApplication.translate("SettingsDialog", "Enter a token, then click Validate.")
            )
            return
        # Persist whatever the user typed so a successful validate can
        # be acted on immediately by the manager.
        self.s.listenbrainz_token = token
        self.s.listenbrainz_url = url
        self._lb_status.setText(QCoreApplication.translate("SettingsDialog", "Validating…"))
        self._lb_validate_btn.setEnabled(False)
        run_async(
            _lb.validate_token,
            token,
            url,
            on_result=self._on_lb_validated,
            on_error=lambda _e: self._on_lb_validated(None),
        )

    def _on_lb_validated(self, username):
        self._lb_validate_btn.setEnabled(True)
        if username:
            self.s.listenbrainz_username = username
            self._lb_status.setText(
                QCoreApplication.translate("SettingsDialog", "Connected as {0}.").format(username)
            )
        else:
            self.s.listenbrainz_username = ""
            self._lb_status.setText(
                QCoreApplication.translate(
                    "SettingsDialog", "Couldn't validate — check the token and try again."
                )
            )
