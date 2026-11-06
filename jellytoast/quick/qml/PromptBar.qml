// The top bar as a prompt line: `❯ ~/path`, then the search field, then
// the rarely-used buttons (trailing). Search only for now; commands later
// (PLAN.md §7).
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    property string path: ""
    property string placeholder: qsTr("search")
    property alias text: field.text
    default property alias trailing: actions.data
    signal submitted(string text)

    implicitHeight: 44

    Rectangle {
        anchors.fill: parent
        color: theme.panel
        border.width: 1
        border.color: theme.line
        radius: theme.radius
    }
    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 12
        anchors.rightMargin: 4
        spacing: 8
        Label {
            text: "❯"
            color: theme.accent
            font.pixelSize: theme.sizeBody
        }
        Label {
            visible: root.path !== ""
            text: root.path
            color: theme.textDim
            font.pixelSize: theme.sizeBody
            elide: Text.ElideMiddle
            Layout.maximumWidth: parent.width * 0.4
        }
        TextField {
            id: field
            objectName: "promptField"
            Layout.fillWidth: true
            placeholderText: root.placeholder
            placeholderTextColor: theme.textFaint
            color: theme.text
            font.pixelSize: theme.sizeBody
            background: null
            onAccepted: root.submitted(text)
        }
        Row {
            id: actions
            spacing: 2
        }
    }
}
