// A settings row with an on / off switch (accent track when on).
// Terminal look: `[x] label`, the box first, like the desktop's settings.
import QtQuick
import QtQuick.Controls

SwitchDelegate {
    id: row
    focusPolicy: Qt.NoFocus
    hoverEnabled: false
    opacity: enabled ? 1 : 0.45  // a disabled row reads as unavailable
    background: Rectangle { color: theme.text; opacity: row.pressed ? 0.06 : 0 }
    contentItem: Label {
        leftPadding: theme.terminal ? row.indicator.width + 12 : 4
        rightPadding: theme.terminal ? 4 : row.indicator.width + 8
        text: row.text
        color: theme.text
        font.pixelSize: theme.terminal ? theme.px(14) : theme.px(16)
        wrapMode: Text.WordWrap
        verticalAlignment: Text.AlignVCenter
    }
    indicator: Rectangle {
        x: theme.terminal ? row.leftPadding + 4 : row.width - width - row.rightPadding
        y: (row.height - height) / 2
        implicitWidth: theme.terminal ? asciiBox.implicitWidth : 48
        implicitHeight: 28
        radius: height / 2
        color: theme.terminal ? "transparent" : (row.checked ? theme.accent : theme.groove)
        Label {  // the terminal look: characters, not a switch
            id: asciiBox
            visible: theme.terminal
            anchors.centerIn: parent
            text: row.checked ? "[x]" : "[ ]"
            color: row.checked ? theme.accent : theme.textDim
            font.pixelSize: theme.sizeBody
        }
        Behavior on color { ColorAnimation { duration: 120 } }
        Rectangle {
            visible: !theme.terminal
            x: row.checked ? parent.width - width - 3 : 3
            y: 3
            width: parent.height - 6
            height: width
            radius: width / 2
            color: row.checked ? theme.onAccent : theme.text
            Behavior on x { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }
        }
    }
}
