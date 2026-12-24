// The cassette transport: five square buttons, the accent play / pause
// twice as wide. Sits above the tab bar on the phone (PLAN.md §1.4–5).
// Terminal look: five boxed keys sharing their 1 px lines, edge to edge,
// the play key filled with the accent.
import QtQuick

Item {
    id: root
    property bool playing: false
    property bool shuffle: false
    property int repeatMode: 0  // 0 off · 1 all · 2 one
    signal shuffleClicked()
    signal previous()
    signal playPause()
    signal next()
    signal repeatClicked()

    implicitHeight: 48
    // the layered feel: the keys share their round pane, no lines between them
    readonly property int gap: theme.layered ? 0 : (theme.terminal ? -1 : 6)
    readonly property real unit: (width - 4 * gap) / 6

    Row {
        anchors.fill: parent
        spacing: root.gap
        SquareButton {
            boxed: true
            objectName: "transportShuffle"
            width: root.unit; height: root.height
            iconName: "shuffle"
            tint: root.shuffle ? theme.accent : theme.textDim
            onClicked: root.shuffleClicked()
        }
        SquareButton {
            boxed: true
            objectName: "transportPrev"
            width: root.unit; height: root.height
            iconName: "prev"
            iconSize: 20
            onClicked: root.previous()
        }
        SquareButton {
            boxed: true
            objectName: "transportPlay"
            width: root.unit * 2; height: root.height
            iconName: root.playing ? "pause" : "play"
            iconSize: 22
            filled: true
            onClicked: root.playPause()
        }
        SquareButton {
            boxed: true
            objectName: "transportNext"
            width: root.unit; height: root.height
            iconName: "next"
            iconSize: 20
            onClicked: root.next()
        }
        SquareButton {
            boxed: true
            objectName: "transportRepeat"
            width: root.unit; height: root.height
            iconName: root.repeatMode === 2 ? "repeat_one" : "repeat"
            tint: root.repeatMode > 0 ? theme.accent : theme.textDim
            onClicked: root.repeatClicked()
        }
    }
}
