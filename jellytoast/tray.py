"""
System tray icon with media controls.
"""

from PySide6.QtCore import QObject, Slot
from PySide6.QtGui import QAction, QCursor, QIcon
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from jellytoast.design_tokens import rad
from jellytoast.player_state import NowPlaying, PlayerBus
from jellytoast.ui_helpers import make_app_icon, opaque_menu


class TrayController(QObject):
    def __init__(self, app: QApplication, mini_player, main_window):
        super().__init__(app)
        self.app = app
        self.mini = mini_player
        self.main = main_window
        self.bus = PlayerBus.get()

        self.tray = QSystemTrayIcon(QIcon(make_app_icon(64)), app)
        self.tray.setToolTip("jellytoast")
        self._build_menu()
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._on_activated)
        self.tray.show()

        self.bus.playback_started.connect(self._on_started)
        self.bus.playback_stopped.connect(self._on_stopped)
        self.bus.playback_paused.connect(lambda: self.play_action.setText(self.tr("▶  Play")))
        self.bus.playback_resumed.connect(lambda: self.play_action.setText(self.tr("⏸  Pause")))

    def _build_menu(self):
        self.menu = opaque_menu()
        self.menu.setStyleSheet(self._menu_qss())
        self._build_menu_actions()
        # NOTE: on macOS, setContextMenu() realizes this QMenu as a native
        # NSMenu, so the frost QSS + the theme_changed re-stamp below are no-ops
        # there — the menu rides the system menu vibrancy instead (#197). Kept
        # unconditional because it IS the styling source on Linux/Windows and is
        # harmless (ignored) on macOS.
        # Live-apply: re-stamp the menu on theme_changed so the color
        # editor's edits to TEXT / TEXT_FAINT / BORDER_ACCENT / accent
        # tint flow through to the system-tray context menu without a
        # restart.
        try:
            self.bus.theme_changed.connect(self._reapply_menu_styling)
        except Exception:
            pass

    def _fill_blocks_menu(self):
        self.blocks_menu.clear()
        chrome = getattr(self.main, "_terminal_chrome", None)
        if chrome is not None:
            chrome.blocks.fill_menu(self.blocks_menu)

    def _build_menu_actions(self):
        # Every QAction must have a parent passed to its constructor; if it's
        # only held by a local variable, the Python wrapper gets garbage-
        # collected and the menu silently loses the item — even though
        # menu.addAction() supposedly reparents it. Pass self.menu as parent.
        self.now_playing = QAction(self.tr("─── Nothing playing ───"), self.menu)
        self.now_playing.setEnabled(False)
        self.menu.addAction(self.now_playing)

        self.menu.addSeparator()

        self.play_action = QAction(self.tr("▶  Play"), self.menu)
        self.play_action.triggered.connect(lambda: self.bus.pause_toggled.emit())
        self.menu.addAction(self.play_action)

        self.prev_action = QAction(self.tr("⏮  Previous"), self.menu)
        self.prev_action.triggered.connect(lambda: self.bus.prev_track.emit())
        self.menu.addAction(self.prev_action)

        self.next_action = QAction(self.tr("⏭  Next"), self.menu)
        self.next_action.triggered.connect(lambda: self.bus.next_track.emit())
        self.menu.addAction(self.next_action)

        self.stop_action = QAction(self.tr("⏹  Stop"), self.menu)
        self.stop_action.triggered.connect(lambda: self.bus.stop_requested.emit())
        self.menu.addAction(self.stop_action)

        self.menu.addSeparator()

        self.mini_action = QAction(self.tr("🪟  Show Mini Player"), self.menu)
        self.mini_action.triggered.connect(self._toggle_mini)
        self.menu.addAction(self.mini_action)
        # Sync the Show/Hide label to the mini player's ACTUAL visibility each
        # time the menu opens — it can be hidden via its own close button,
        # which _toggle_mini's optimistic label update wouldn't catch.
        self.menu.aboutToShow.connect(self._refresh_mini_label)

        self.open_action = QAction(self.tr("🎬  Open jellytoast"), self.menu)
        self.open_action.triggered.connect(lambda: self.bus.open_main_window.emit())
        self.menu.addAction(self.open_action)
        # The terminal look's blocks (docs/redesign/PLAN.md phase 3): shown,
        # hidden or reset from the tray too — a floated block is easy to lose
        # behind other windows. Filled when opened, so it reflects the current
        # arrangement.
        chrome = getattr(self.main, "_terminal_chrome", None)
        if chrome is not None:
            self.blocks_menu = self.menu.addMenu(self.tr("Blocks"))
            self.blocks_menu.aboutToShow.connect(self._fill_blocks_menu)

        self.menu.addSeparator()

        self.quit_action = QAction(self.tr("✕  Quit jellytoast"), self.menu)
        self.quit_action.triggered.connect(self._quit)
        self.menu.addAction(self.quit_action)

    @staticmethod
    def _menu_qss() -> str:
        """Tray context-menu QSS. Reads tokens + accent rgba live so
        the color editor / accent picker update the menu in place.
        Built per-call so theme_changed re-stamps see new values."""
        from jellytoast import look
        from jellytoast import ui_helpers as _u
        from jellytoast.theme import _hex_to_rgb

        if look.terminal():
            return _u.terminal_menu_qss()
        ar, ag, ab = _hex_to_rgb(_u.ACCENT)
        return f"""
            QMenu {{
                background: {_u.POPUP_OPAQUE_FILL}; color: {_u.TEXT};
                border: 1px solid rgba({ar},{ag},{ab},0.4);
                border-radius: {rad(8)}px;
                padding: 4px;
            }}
            QMenu::item {{ padding: 7px 22px 7px 14px; border-radius: {rad(4)}px; }}
            QMenu::item:selected {{ {_u.item_hover_css(f"rgba({ar},{ag},{ab},0.25)")} }}
            QMenu::item:disabled {{ color: {_u.TEXT_FAINT}; }}
            QMenu::separator {{ height: 1px; background: {_u.BORDER}; margin: 4px 8px; }}
        """

    def _reapply_menu_styling(self):
        self.menu.setStyleSheet(self._menu_qss())

    def _quit(self):
        # Tray "Quit" must close *everything* — main window, mini
        # player, and audio. Plain app.quit() exits the event loop but
        # leaves the mini player surface up on Wayland and lets mpv
        # keep playing if aboutToQuit's shutdown hook misfires. So we
        # tear things down explicitly:
        #   1. Stop audio via the bus (mpv.stop() listens here).
        #   2. Mark the main window as intentionally quitting so its
        #      minimize-to-tray closeEvent yields instead of vetoing.
        #   3. Hide the mini player so its top-level surface goes away.
        #   4. Quit — aboutToQuit still runs mpv.shutdown() as a hard
        #      backstop in case stop_requested didn't reach mpv.
        # Persist the in-flight eligible scrobble synchronously BEFORE the
        # stop. The stop's scrobble submit goes via run_async, which can't
        # finish during shutdown; flush_current_on_quit writes it straight
        # to the queue, and the subsequent stop then sees it already
        # handled (scrobbled=True) so it won't fire a doomed async submit.
        try:
            from jellytoast.scrobble import get_scrobble_manager

            get_scrobble_manager().flush_current_on_quit()
        except Exception:
            pass
        try:
            self.bus.stop_requested.emit()
        except Exception:
            pass
        try:
            self.main._quitting = True
        except Exception:
            pass
        try:
            self.mini.hide()
        except Exception:
            pass
        self.app.quit()

    def _refresh_mini_label(self):
        self.mini_action.setText(
            self.tr("🪟  Hide Mini Player")
            if self.mini.isVisible()
            else self.tr("🪟  Show Mini Player")
        )

    def _toggle_mini(self):
        if self.mini.isVisible():
            self.mini.hide()
            self.mini_action.setText(self.tr("🪟  Show Mini Player"))
        else:
            self.mini.show()
            self.mini_action.setText(self.tr("🪟  Hide Mini Player"))

    def _on_activated(self, reason):
        from jellytoast.platform_compat import IS_LINUX, IS_MACOS

        # macOS: the tray icon is backed by setContextMenu(), so the native
        # status-item menu opens on BOTH left- and right-click. Qt can ALSO
        # emit Trigger on the left-click, which would toggle the mini player
        # underneath the just-opened menu (a double-action). The menu's own
        # "Show/Hide Mini Player" item is the supported way to toggle it on
        # macOS, so ignore raw click activations here entirely — the native
        # menu is the single, correct response to any tray click. (Harmless
        # no-op if Qt doesn't emit them; the guard makes the contract explicit.)
        if IS_MACOS:
            return
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._toggle_mini()
        elif reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.bus.open_main_window.emit()
        elif reason == QSystemTrayIcon.ActivationReason.MiddleClick:
            self.bus.pause_toggled.emit()
        elif reason == QSystemTrayIcon.ActivationReason.Context:
            # KDE Plasma 6's StatusNotifierItem can intercept the standard
            # context menu and substitute a stripped-down media widget that
            # drops most of our items. On Linux we popup the QMenu manually at
            # the cursor so Qt renders our full menu directly. (Windows shows
            # the native context menu on right-click, so no manual popup there.)
            if IS_LINUX:
                self.menu.popup(QCursor.pos())

    @Slot(object)
    def _on_started(self, np: NowPlaying):
        label = np.title
        if np.subtitle:
            label = f"{np.subtitle} – {np.title}"
        if len(label) > 50:
            label = label[:47] + "…"
        self.now_playing.setText(f"♪  {label}")
        self.tray.setToolTip(f"jellytoast\n{label}")
        self.play_action.setText(self.tr("⏸  Pause"))

    @Slot()
    def _on_stopped(self):
        self.now_playing.setText(self.tr("─── Nothing playing ───"))
        self.tray.setToolTip("jellytoast")
        self.play_action.setText(self.tr("▶  Play"))
