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
    property color tint: filled && !theme.terminal ? theme.onAccent : theme.text
    property int iconSize: 18

    // The terminal look draws the button as plain characters: `> play`, the
    // accent for the filled tier (august: fewer buttons, a more primitive look).
    readonly property string glyph: iconName !== "" ? (theme.glyphs[iconName] || iconName.substring(0, 4)) : ""
    readonly property string asciiText: glyph !== "" && text !== "" ? glyph + " " + text : glyph + text
    readonly property color asciiInk: filled ? theme.accent : (ghost ? theme.textDim : theme.text)

    focusPolicy: Qt.NoFocus
    hoverEnabled: false
    implicitHeight: 44
    implicitWidth: Math.max(44, (theme.terminal ? asciiLabel.implicitWidth : row.implicitWidth) + 24)

    background: Rectangle {
        radius: theme.radius > 0 ? 6 : 0
        color: root.filled && !theme.terminal ? theme.accent : "transparent"
        border.width: root.ghost || root.filled || theme.terminal ? 0 : 1
        border.color: theme.line
        opacity: root.enabled ? (root.pressed ? 0.75 : 1) : 0.4
    }
    contentItem: Item {
        Label {
            id: asciiLabel
            visible: theme.terminal
            anchors.centerIn: parent
            text: root.asciiText
            // disabled reads as disabled: the background that carried it is not drawn here
            color: !root.enabled ? theme.textFaint : (root.pressed ? theme.accent : root.asciiInk)
            font.pixelSize: theme.sizeBody
            font.weight: root.filled ? Font.DemiBold : Font.Normal
        }
        Row {
            id: row
            visible: !theme.terminal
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
