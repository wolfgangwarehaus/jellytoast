// A bottom sheet: slides up over a dimmed screen, drag down (or tap the
// dim) to close. Content goes in its column; it scrolls if it's taller than
// most of the screen. The mobile stand-in for desktop menus.
// Terminal look: no grab handle; the sheet is a square box with a 1 px
// outline, edge to edge like the page's blocks, and its rows are cells
// split by SheetLine dividers (still drag down to close).
// On the phone (its DESIGN.md, Sheet): solid, the scrim the page's own ground,
// 40 px rows with a line between them and none after the last, and no wider
// than a phone when it lies sideways.
import QtQuick
import QtQuick.Controls

Drawer {
    id: sheet
    default property alias content: col.data
    property int sidePadding: theme.terminal ? 12 : 16  // 12: SheetLine.gutter

    parent: Overlay.overlay
    edge: Qt.BottomEdge
    modal: true
    width: parent ? (theme.phone ? Math.min(parent.width, Math.max(360, parent.width > parent.height ? parent.width * 0.62 : parent.width))
                                 : parent.width) : 400
    x: parent && theme.phone ? Math.round((parent.width - width) / 2) : 0
    height: theme.phone ? Math.min(col.implicitHeight - 1 + 10, (parent ? parent.height : 800) * 0.9)
        : Math.min(col.implicitHeight + (theme.layered ? 8 + 14 : (theme.terminal ? 1 : 36)), (parent ? parent.height : 800) * 0.85)
    dim: true
    // Over the whole window: a drawer cuts its scrim to its own width, so
    // sideways only a strip behind the sheet went dark.
    Overlay.modal: Item {
        Rectangle { x: -parent.x; y: -parent.y; width: parent.parent ? parent.parent.width : 0; height: parent.parent ? parent.parent.height : 0; color: theme.scrim }
    }
    BackKey { popup: sheet }
    // The phone's times: in over `slow`, out over `quick`.
    enter: theme.phone ? phoneIn : stockMove
    exit: theme.phone ? phoneOut : stockMove
    readonly property Transition stockMove: Transition { SmoothedAnimation { velocity: 5 } }  // the Basic style's own
    readonly property Transition phoneIn: Transition { NumberAnimation { duration: theme.slow; easing.type: Easing.OutCubic } }
    readonly property Transition phoneOut: Transition { NumberAnimation { duration: theme.quick; easing.type: Easing.InCubic } }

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
            behind: !theme.phone && sheet.visible && ApplicationWindow.window ? ApplicationWindow.window.frostBehind : null
            track: sheet.position
            radius: theme.layered ? theme.radiusLarge : (theme.terminal ? 0 : 18)
            tint: theme.phone ? theme.panel : theme.surface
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
        anchors.topMargin: theme.phone ? 0 : theme.layered ? 8 : (theme.terminal ? 1 : 22)
        anchors.bottomMargin: theme.phone ? 10 : 0
        // the phone: a pixel short, so the last row's line is cut off
        contentHeight: col.implicitHeight + (theme.phone ? -1 : theme.terminal ? 0 : 12)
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
