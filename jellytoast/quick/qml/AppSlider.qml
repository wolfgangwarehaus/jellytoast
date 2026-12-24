// The app's slider: an accent fill up to a round white handle on a quiet
// groove (the Basic style's default draws the fill the other way round).
// Terminal look: no groove and no round handle — a horizontal one is the
// character meter (`xxxx>····`, as the seek), a vertical one (the EQ) a
// square handle on a 1 px line, the part below it in the accent.
// 44 px across either way: the finger's floor.
import QtQuick
import QtQuick.Controls

Slider {
    id: s
    focusPolicy: Qt.NoFocus
    hoverEnabled: false
    implicitWidth: vertical ? 44 : 200
    implicitHeight: vertical ? 160 : 44

    background: Item {
        x: s.leftPadding
        y: s.topPadding
        width: s.availableWidth
        height: s.availableHeight
        Rectangle {  // groove
            visible: !theme.terminal
            x: s.vertical ? (parent.width - width) / 2 : 0
            y: s.vertical ? 0 : (parent.height - height) / 2
            width: s.vertical ? 4 : parent.width
            height: s.vertical ? parent.height : 4
            radius: 2
            color: theme.groove
            Rectangle {  // fill
                x: 0
                y: s.vertical ? parent.height - height : 0
                width: s.vertical ? parent.width : s.visualPosition * parent.width
                height: s.vertical ? (1 - s.visualPosition) * parent.height : parent.height
                radius: 2
                color: s.enabled ? theme.accent : theme.textFaint
            }
        }
        // Terminal look, horizontal: the character meter.
        BlockMeter {
            visible: theme.terminal && !s.vertical
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            value: s.visualPosition
            marker: true
            fill: s.enabled ? theme.accent : theme.textFaint
        }
        // Terminal look, vertical: a 1 px line, the accent below the handle.
        Rectangle {
            visible: theme.terminal && s.vertical
            x: Math.round((parent.width - 1) / 2)
            width: 1
            height: parent.height
            color: theme.line
            Rectangle {
                y: s.visualPosition * parent.height
                width: 1
                height: parent.height - y
                color: s.enabled ? theme.accent : theme.textFaint
            }
        }
    }
    handle: Rectangle {
        readonly property real d: theme.terminal ? 12 : (s.pressed ? 20 : 16)
        // The character meter is its own handle (the `>`).
        visible: !(theme.terminal && !s.vertical)
        x: s.leftPadding + (s.vertical ? Math.round((s.availableWidth - d) / 2) : s.visualPosition * (s.availableWidth - d))
        y: s.topPadding + (s.vertical ? s.visualPosition * (s.availableHeight - d) : (s.availableHeight - d) / 2)
        width: d
        height: d
        radius: theme.terminal ? 0 : d / 2
        color: !s.enabled ? theme.textFaint : (theme.terminal && s.pressed ? theme.accent : theme.text)
        Behavior on width { enabled: !theme.terminal; NumberAnimation { duration: 90 } }
    }
}
