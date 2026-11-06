// The kit's button: square, 1 px border, an icon and / or text. `filled`
// is the accent tier (play, the primary action); `ghost` drops the border
// (a tertiary action). 44 px tall by default: the phone's touch floor.
import QtQuick
import QtQuick.Controls

AbstractButton {
    id: root
    property string iconName: ""
    property bool filled: false
    property bool ghost: false
    property color tint: filled ? theme.onAccent : theme.text
    property int iconSize: 18

    focusPolicy: Qt.NoFocus
    hoverEnabled: false
    implicitHeight: 44
    implicitWidth: Math.max(44, row.implicitWidth + 24)

    background: Rectangle {
        radius: theme.radius > 0 ? 6 : 0
        color: root.filled ? theme.accent : "transparent"
        border.width: root.ghost || root.filled ? 0 : 1
        border.color: theme.line
        opacity: root.enabled ? (root.pressed ? 0.75 : 1) : 0.4
    }
    contentItem: Item {
        Row {
            id: row
            anchors.centerIn: parent
            spacing: 8
            Icon {
                anchors.verticalCenter: parent.verticalCenter
                visible: root.iconName !== ""
                name: root.iconName
                size: root.iconSize
                tint: root.tint
            }
            Label {
                anchors.verticalCenter: parent.verticalCenter
                visible: root.text !== ""
                text: root.text
                color: root.tint
                font.pixelSize: theme.sizeBody
                font.weight: root.filled ? Font.DemiBold : Font.Normal
            }
        }
    }
}
