// The top bar as a prompt line: `leading` (back, cfg) on the left, the
// `path v` section picker centered, then the search field and the
// rarely-used buttons (trailing) on the right. Search only for now; commands later
// (PLAN.md §7).
import QtQuick
import QtQuick.Controls

Item {
    id: root
    property string path: ""
    property string placeholder: qsTr("search")
    property alias text: field.text
    property alias field: field
    property alias leading: leadRow.data
    default property alias trailing: actions.data
    signal submitted(string text)
    signal edited(string text)
    signal pathClicked()   // the path is the nav: tap it for the section list

    function focusField() { field.forceActiveFocus() }
    function clear() { field.text = "" }

    implicitHeight: 44

    Rectangle {
        anchors.fill: parent
        // No fill of its own: the top area's pane is the ground under it.
        color: theme.terminal ? "transparent" : theme.panel
        border.width: theme.border
        border.color: theme.line
        radius: theme.radius
    }
    // Laid out like the classic bar: back / cfg on the left, the path
    // (the section picker) centered, search and the rest on the right.
    Row {
        id: leadRow
        anchors.left: parent.left
        anchors.leftMargin: 4
        anchors.verticalCenter: parent.verticalCenter
        spacing: 2
    }
    Row {
        id: actions
        anchors.right: parent.right
        anchors.rightMargin: 4
        anchors.verticalCenter: parent.verticalCenter
        spacing: 2
    }
    Row {
        id: pathRow
        visible: root.path !== ""
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        spacing: 6
        // Stays centered, but never runs into the buttons on the left, and
        // always leaves the search field room for its whole placeholder.
        readonly property real maxWidth: Math.min(root.width * 0.42,
            root.width - 2 * (leadRow.width + 12),
            root.width - 2 * (actions.width + searchMetrics.advanceWidth + field.leftPadding + field.rightPadding + 16))
        Label {
            id: pathLabel
            width: Math.min(implicitWidth, Math.max(0, pathRow.maxWidth - chevron.implicitWidth - pathRow.spacing))
            height: parent.height
            text: root.path
            color: theme.text
            font.pixelSize: theme.sizeBody
            // Right, not middle: "albums/gold (anniv…" keeps where you are and
            // the start of the name ("albums/…dition)" read as noise).
            elide: Text.ElideRight
            verticalAlignment: Text.AlignVCenter
        }
        Label {
            id: chevron
            height: parent.height
            text: "v"
            color: theme.textDim
            font.pixelSize: theme.sizeBody
            verticalAlignment: Text.AlignVCenter
        }
    }
    MouseArea {
        objectName: "promptPath"
        anchors.fill: pathRow
        anchors.margins: -6
        visible: pathRow.visible
        onClicked: root.pathClicked()
    }
    TextMetrics {
        id: searchMetrics
        font: field.font
        text: root.placeholder
    }
    TextField {
        id: field
        objectName: "promptField"
        anchors.left: pathRow.visible ? pathRow.right : leadRow.right
        anchors.leftMargin: 8
        anchors.right: actions.left
        anchors.rightMargin: 4
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        // Sits at the right edge until there's something typed in it.
        horizontalAlignment: text === "" && !activeFocus && pathRow.visible ? Text.AlignRight : Text.AlignLeft
        placeholderText: root.placeholder
        placeholderTextColor: theme.terminal ? theme.textDim : theme.textFaint
        color: theme.text
        font.pixelSize: theme.sizeBody
        inputMethodHints: Qt.ImhNoPredictiveText
        background: null
        onAccepted: root.submitted(text)
        onTextEdited: root.edited(text)
    }
}
