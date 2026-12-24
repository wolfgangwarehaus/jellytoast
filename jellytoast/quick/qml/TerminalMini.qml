// The terminal look's mini player: a block above the tab bar — the cover,
// title / artist and prev · play · next on top, and below them elapsed, a
// block meter and total. Tap the text (or swipe up) to open Now Playing.
// Replaces MiniPlayer under JT_LOOK=terminal.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: mini
    signal open()
    // what the glass blurs in the layered feel (the pages)
    property Item frostBehind: null

    implicitHeight: 92

    function fmt(ms) {
        var t = Math.max(0, Math.floor(ms / 1000))
        return Math.floor(t / 60) + ":" + ("0" + t % 60).slice(-2)
    }

    // A block like the page's: a 1 px outline over the ground (the frosted
    // pane under the bottom area), touching the page's block above.
    // The layered feel: a round glass card floating over the bar instead.
    Rectangle {
        anchors.fill: parent
        visible: !theme.layered
        color: "transparent"
        border.width: theme.outline
        border.color: theme.line
    }
    FloatPane {
        anchors.fill: parent
        behind: mini.frostBehind
    }

    // WithinBounds takes the touch on press: the default only takes a
    // passive grab, so the press also reached the page's rows behind the
    // block (a tap on the mini player played the song under it).
    TapHandler { gesturePolicy: TapHandler.WithinBounds; onTapped: mini.open() }
    DragHandler {
        target: null
        xAxis.enabled: false
        onActiveChanged: if (!active && centroid.position.y - centroid.pressPosition.y < -24) mini.open()
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 12
        anchors.rightMargin: 8
        anchors.topMargin: 10
        anchors.bottomMargin: 8
        spacing: 6

    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 10

        Cover {
            Layout.preferredWidth: 48
            Layout.preferredHeight: 48
            radius: 0
            pixels: 160
            source: player.cover
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 0
            Label {
                Layout.fillWidth: true
                text: player.title
                color: theme.text
                elide: Text.ElideRight
                font.pixelSize: theme.sizeBody
                font.weight: Font.DemiBold
            }
            Label {
                Layout.fillWidth: true
                text: player.live && player.station !== "" ? player.station : player.artist
                color: theme.textDim
                elide: Text.ElideRight
                font.pixelSize: theme.sizeCaption
            }
        }
        SquareButton {
            objectName: "termMiniPrev"
            Layout.preferredWidth: 52
            Layout.preferredHeight: 48
            iconName: "prev"
            ghost: true
            tint: theme.textDim
            onClicked: player.previous()
        }
        SquareButton {
            objectName: "termMiniPlay"
            Layout.preferredWidth: 52
            Layout.preferredHeight: 48
            iconName: player.playing ? "pause" : "play"
            iconSize: 20
            filled: true
            onClicked: player.playPause()
        }
        SquareButton {
            objectName: "termMiniNext"
            Layout.preferredWidth: 52
            Layout.preferredHeight: 48
            iconName: "next"
            ghost: true
            tint: theme.textDim
            onClicked: player.next()
        }
    }

    // Position: elapsed, the block meter, total — a row of its own, clear
    // of the block's edge.
    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        Label {
            text: mini.fmt(player.position)
            color: theme.textDim
            font.pixelSize: theme.sizeLabel
        }
        // Live radio has no length: say so instead of a meter stuck at 0.
        Label {
            visible: player.live
            Layout.fillWidth: true
            text: "· " + qsTr("live")
            color: theme.accent
            font.pixelSize: theme.sizeLabel
        }
        BlockMeter {
            objectName: "termMiniMeter"
            visible: !player.live
            Layout.fillWidth: true
            segments: 48
            value: player.duration > 0 ? player.position / player.duration : 0
        }
        Label {
            visible: !player.live
            text: mini.fmt(player.duration)
            color: theme.textDim
            font.pixelSize: theme.sizeLabel
        }
    }
    }
}
