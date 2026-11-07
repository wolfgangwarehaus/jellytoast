// A block (docs/redesign/PLAN.md §3): a 1 px-bordered panel with its title
// set INTO the top border, centred — one title per panel, nothing else in
// the border (facts go inside as a FetchBlock). The terminal look's panel;
// the classic look gets the same frame with rounded corners and a plain
// title.
import QtQuick
import QtQuick.Controls

Item {
    id: root
    property string title: ""
    // Off: the frame draws no label even with a title set (page frames and
    // the Now Playing modules; a home rail keeps its name).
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
        border.width: 1
        border.color: theme.line
        radius: theme.radius
    }
    Item {
        id: body
        anchors.fill: parent
        anchors.margins: root.padding
        anchors.topMargin: root.padding + (root.title !== "" && root.titled ? 6 : 0)
    }
    Label {
        objectName: "panelTitle"
        visible: root.title !== "" && root.titled
        anchors.horizontalCenter: parent.horizontalCenter
        y: -Math.round(height / 2)
        text: theme.terminal ? "┤ " + root.title + " ├" : root.title
        color: theme.textDim
        font.pixelSize: theme.sizeLabel
        leftPadding: 6
        rightPadding: 6
        background: Rectangle { color: theme.panel }
    }
}
