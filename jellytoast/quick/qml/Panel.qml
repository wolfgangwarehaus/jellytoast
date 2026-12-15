// A block (docs/redesign/PLAN.md §3): a plain filled panel — no frame line
// and no label (`title` stays as a name for the page and the tests; a page
// that wants the name shown draws its own heading). The classic look gets
// the same block with rounded corners.
// Terminal look (august, 2026-11-11): a thin 1 px outline and no fill of
// its own — the ground shows through, and blocks touch like the desktop's.
import QtQuick
import QtQuick.Controls

Item {
    id: root
    property string title: ""
    // Kept for the pages that set it; the panel draws no label either way.
    property bool titled: true
    property int padding: 12
    // the layered feel (2026-12-14): a round pane on the panel fill, its line round too
    property color fill: theme.terminal && !theme.layered ? "transparent" : theme.panel
    default property alias content: body.data

    implicitWidth: 200
    implicitHeight: 120

    Rectangle {
        anchors.fill: parent
        color: root.fill
        radius: theme.layered ? theme.radiusLarge : theme.radius
        border.width: theme.terminal ? (theme.layered ? theme.outline : 1) : 0
        border.color: theme.line
    }
    Item {
        id: body
        anchors.fill: parent
        anchors.margins: root.padding
    }
}
