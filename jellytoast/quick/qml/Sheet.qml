// A bottom sheet: slides up over a dimmed screen, drag down (or tap the
// dim) to close. Content goes in its column; it scrolls if it's taller than
// most of the screen. The mobile stand-in for desktop menus.
// Terminal look: no grab handle; the sheet is a square box with a 1 px
// outline, edge to edge like the page's blocks, and its rows are cells
// split by SheetLine dividers (still drag down to close).
import QtQuick
import QtQuick.Controls

Drawer {
    id: sheet
    default property alias content: col.data
    property int sidePadding: theme.terminal ? 12 : 16  // 12: SheetLine.gutter

    parent: Overlay.overlay
    edge: Qt.BottomEdge
    modal: true
    width: parent ? parent.width : 400
    height: Math.min(col.implicitHeight + (theme.layered ? 8 + 14 : (theme.terminal ? 1 : 36)), (parent ? parent.height : 800) * 0.85)
    dim: true
    Overlay.modal: Rectangle { color: "#80000000" }
    BackKey { popup: sheet }

    // Frosted glass over the app (the page stack, or Now Playing while it's
    // up — both layers, so this is one quad per frame; the sheet lives in
    // the overlay, outside them). Runs past the bottom edge so only the top
    // corners are rounded; `track` follows the slide-in.
    background: Item {
        // the layered feel: round top corners, solid (the scrim is behind it)
        FrostedPane {
            anchors.fill: parent
            anchors.bottomMargin: theme.layered ? -theme.radiusLarge : (theme.terminal ? 0 : -18)
            // Only while open: a sheet keeping the window's content as its
            // texture source crashed window teardown.
            // (The window is null until the sheet is parented into the overlay.)
            behind: sheet.visible && ApplicationWindow.window ? ApplicationWindow.window.frostBehind : null
            track: sheet.position
            radius: theme.layered ? theme.radiusLarge : (theme.terminal ? 0 : 18)
            tint: theme.surface
            tintOpacity: theme.layered ? 1 : 0.78
        }
    }

    Rectangle {  // grab handle (classic)
        id: handle
        visible: !theme.terminal
        anchors.top: parent.top
        anchors.topMargin: 8
        anchors.horizontalCenter: parent.horizontalCenter
        width: 40
        height: 4
        radius: 2
        color: theme.textFaint
    }

    Flickable {
        id: flick
        anchors.fill: parent
        anchors.topMargin: theme.layered ? 8 : (theme.terminal ? 1 : 22)
        contentHeight: col.implicitHeight + (theme.terminal ? 0 : 12)
        boundsBehavior: Flickable.StopAtBounds
        clip: true
        interactive: contentHeight > height
        Column {
            id: col
            x: sheet.sidePadding
            width: parent.width - 2 * sheet.sidePadding
            spacing: theme.terminal ? 0 : 6
        }
    }
    // The outline, over the content: a last row's divider lands on it.
    Rectangle {
        visible: theme.terminal
        parent: sheet.background
        anchors.fill: parent
        anchors.bottomMargin: theme.layered ? -theme.radiusLarge : 0
        radius: theme.layered ? theme.radiusLarge : 0
        z: 10
        color: "transparent"
        border.width: theme.outline
        border.color: theme.line
    }
}
