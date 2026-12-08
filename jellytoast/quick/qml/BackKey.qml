// Puts `popup` on the window's list of open popups while it's open, so the
// Back key (Main.qml's backKey) closes the newest one, as Esc does. Popups
// close on Esc by themselves (closePolicy) but not on Back. Every popup base
// carries one: Sheet, AppDialog, NavMenu, CastSheet, Settings' menus.
// An invisible Item (not a QtObject) so it can ask ApplicationWindow for the
// window; don't put it inside a Menu, where an Item becomes a menu entry.
import QtQuick
import QtQuick.Controls

Item {
    id: key
    required property var popup  // a Popup (var: live reload's retyped components won't assign to Popup)
    visible: false
    width: 0
    height: 0
    // Kept from the moment it opens: a closed popup's item leaves the
    // window, so ApplicationWindow.window is already null on `closed`.
    property var win: null
    Connections {
        target: key.popup
        function onOpened() {
            key.win = key.ApplicationWindow.window
            if (key.win && key.win.popupOpened) key.win.popupOpened(key.popup)
        }
        function onClosed() { if (key.win && key.win.popupClosed) key.win.popupClosed(key.popup) }
    }
    Component.onDestruction: if (win && win.popupClosed) win.popupClosed(popup)
}
