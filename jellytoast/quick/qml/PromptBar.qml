// The top bar as a prompt line: `path v`, then the search field, then
// the rarely-used buttons (trailing). `leading` holds a back button when
// there is somewhere to go back to. Search only for now; commands later
// (PLAN.md §7).
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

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
        color: theme.terminal && prefs.frosted ? Qt.rgba(theme.panel.r, theme.panel.g, theme.panel.b, 0.72) : theme.panel
        border.width: 1
        border.color: theme.line
        radius: theme.radius
    }
    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 4
        anchors.rightMargin: 4
        spacing: 6
        Row {
            id: leadRow
            spacing: 2
        }
        Label {
            leftPadding: leadRow.children.length > 0 ? 0 : 8
            visible: root.path !== ""
            text: root.path
            color: theme.text
            font.pixelSize: theme.sizeBody
            elide: Text.ElideMiddle
            Layout.maximumWidth: parent.width * 0.42
            Layout.fillHeight: true
            verticalAlignment: Text.AlignVCenter
            MouseArea {
                objectName: "promptPath"
                anchors.fill: parent
                anchors.margins: -6
                onClicked: root.pathClicked()
            }
        }
        Label {
            visible: root.path !== ""
            text: "v"
            color: theme.textDim
            font.pixelSize: theme.sizeBody
            Layout.fillHeight: true
            verticalAlignment: Text.AlignVCenter
            MouseArea {
                anchors.fill: parent
                anchors.margins: -6
                onClicked: root.pathClicked()
            }
        }
        TextField {
            id: field
            objectName: "promptField"
            Layout.fillWidth: true
            Layout.fillHeight: true
            placeholderText: root.placeholder
            placeholderTextColor: theme.textFaint
            color: theme.text
            font.pixelSize: theme.sizeBody
            inputMethodHints: Qt.ImhNoPredictiveText
            background: null
            onAccepted: root.submitted(text)
            onTextEdited: root.edited(text)
        }
        Row {
            id: actions
            spacing: 2
        }
    }
}
