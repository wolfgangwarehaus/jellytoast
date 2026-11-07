// A block (docs/redesign/PLAN.md §3): a plain filled panel — no frame line
// and no label (`title` stays as a name for the page and the tests; a page
// that wants the name shown draws its own heading). The classic look gets
// the same block with rounded corners.
import QtQuick
import QtQuick.Controls

Item {
    id: root
    property string title: ""
    // Kept for the pages that set it; the panel draws no label either way.
    property bool titled: true
    property int padding: 12
    // Glass (Settings → Frosted glass) under the look: the fill lets the
    // backdrop through; the title keeps a solid base so the border line
    // stays hidden behind it.
    readonly property bool glass: theme.terminal && prefs.frosted
    property color fill: glass ? Qt.rgba(theme.panel.r, theme.panel.g, theme.panel.b, 0.72) : theme.panel
    default property alias content: body.data

    implicitWidth: 200
    implicitHeight: 120

    Rectangle {
        anchors.fill: parent
        color: root.fill
        radius: theme.radius
    }
    Item {
        id: body
        anchors.fill: parent
        anchors.margins: root.padding
    }
}
