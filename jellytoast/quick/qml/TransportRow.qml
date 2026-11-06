// The cassette transport: five square buttons, the accent play / pause
// twice as wide. Sits above the tab bar on the phone (PLAN.md §1.4–5).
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
    readonly property real unit: (width - 4 * 6) / 6

    Row {
        anchors.fill: parent
        spacing: 6
        SquareButton {
            objectName: "transportShuffle"
            width: root.unit; height: root.height
            iconName: "shuffle"
            tint: root.shuffle ? theme.accent : theme.textDim
            onClicked: root.shuffleClicked()
        }
        SquareButton {
            objectName: "transportPrev"
            width: root.unit; height: root.height
            iconName: "prev"
            iconSize: 20
            onClicked: root.previous()
        }
        SquareButton {
            objectName: "transportPlay"
            width: root.unit * 2; height: root.height
            iconName: root.playing ? "pause" : "play"
            iconSize: 22
            filled: true
            onClicked: root.playPause()
        }
        SquareButton {
            objectName: "transportNext"
            width: root.unit; height: root.height
            iconName: "next"
            iconSize: 20
            onClicked: root.next()
        }
        SquareButton {
            objectName: "transportRepeat"
            width: root.unit; height: root.height
            iconName: root.repeatMode === 2 ? "repeat_one" : "repeat"
            tint: root.repeatMode > 0 ? theme.accent : theme.textDim
            onClicked: root.repeatClicked()
        }
    }
}
