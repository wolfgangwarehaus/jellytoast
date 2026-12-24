// A settings row with an on / off switch (accent track when on).
// Terminal look: `[x] label`, the box first, like the desktop's settings.
// The phone (its DESIGN.md, Toggle): the word at the left, `on` in the accent
// or `off` dim at the right.
import QtQuick
import QtQuick.Controls

SwitchDelegate {
    id: row
    focusPolicy: Qt.NoFocus
    hoverEnabled: false
    opacity: enabled || theme.phone ? 1 : 0.45  // a disabled row reads as unavailable
    background: Rectangle {
        color: theme.phone ? theme.raised : theme.text
        opacity: row.pressed ? (theme.phone ? 1 : 0.06) : 0
    }
    topPadding: theme.phone ? 0 : 12
    bottomPadding: topPadding
    implicitHeight: theme.phone ? Math.max(theme.pitch, implicitContentHeight + 16)
        : Math.max(implicitBackgroundHeight, implicitContentHeight + topPadding + bottomPadding,
                   implicitIndicatorHeight + topPadding + bottomPadding)
    Rectangle {  // the phone's line under a row
        visible: theme.phone
        anchors.bottom: parent.bottom
        x: 12
        width: parent.width - 24
        height: 1
        color: theme.layered ? theme.hairline : theme.line
    }
    contentItem: Label {
        font.capitalization: theme.phone ? Font.AllLowercase : Font.MixedCase
        leftPadding: theme.phone ? 0 : theme.terminal ? row.indicator.width + 12 : 4
        rightPadding: theme.terminal && !theme.phone ? 4 : row.indicator.width + 8
        text: row.text
        color: theme.phone && !row.enabled ? theme.textFaint : theme.text
        font.pixelSize: theme.terminal ? theme.px(14) : theme.px(16)
        wrapMode: Text.WordWrap
        verticalAlignment: Text.AlignVCenter
    }
    indicator: Rectangle {
        x: theme.terminal && !theme.phone ? row.leftPadding + 4 : row.width - width - row.rightPadding
        y: (row.height - height) / 2
        implicitWidth: theme.terminal ? asciiBox.implicitWidth : 48
        implicitHeight: 28
        radius: height / 2
        color: theme.terminal ? "transparent" : (row.checked ? theme.accent : theme.groove)
        Label {  // the terminal look: characters, not a switch
            id: asciiBox
            visible: theme.terminal
            anchors.centerIn: parent
            text: theme.phone ? (row.checked ? qsTr("on") : qsTr("off")) : row.checked ? "[x]" : "[ ]"
            color: !row.enabled && theme.phone ? theme.textFaint : row.checked ? theme.accent : theme.textDim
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
