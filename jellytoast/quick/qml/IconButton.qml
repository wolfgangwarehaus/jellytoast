// Flat, focusless touch button around an Icon. Never shows a focus ring.
import QtQuick
import QtQuick.Controls

AbstractButton {
    id: root
    property string iconName
    property color tint: theme.text
    property int iconSize: 24

    implicitWidth: 48
    implicitHeight: 48
    Accessible.name: text !== "" ? text : iconName
    focusPolicy: Qt.NoFocus
    hoverEnabled: false

    background: Rectangle {
        visible: !theme.terminal || theme.phone
        // the phone: a raised fill under the finger, the look's corners
        radius: theme.phone ? theme.radiusControl : width / 2
        color: theme.phone ? theme.raised : theme.text
        opacity: root.pressed ? (theme.phone ? 1 : 0.12) : 0
        Behavior on opacity { NumberAnimation { duration: 90 } }
    }
    contentItem: Item {
        Icon {
            anchors.centerIn: parent
            name: root.iconName
            tint: theme.terminal && root.pressed ? theme.accent : root.tint
            size: root.iconSize
            opacity: root.enabled ? 1 : 0.35
        }
    }
}
