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

    implicitHeight: 92

    function fmt(ms) {
        var t = Math.max(0, Math.floor(ms / 1000))
        return Math.floor(t / 60) + ":" + ("0" + t % 60).slice(-2)
    }

    Rectangle {
        anchors.fill: parent
        color: theme.terminal && prefs.frosted ? Qt.rgba(theme.panel.r, theme.panel.g, theme.panel.b, 0.72) : theme.panel
    }

    TapHandler { onTapped: mini.open() }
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
            Layout.preferredWidth: 44
            Layout.preferredHeight: 44
            iconName: "prev"
            ghost: true
            tint: theme.textDim
            onClicked: player.previous()
        }
        SquareButton {
            objectName: "termMiniPlay"
            Layout.preferredWidth: 56
            Layout.preferredHeight: 44
            iconName: player.playing ? "pause" : "play"
            iconSize: 20
            filled: true
            onClicked: player.playPause()
        }
        SquareButton {
            objectName: "termMiniNext"
            Layout.preferredWidth: 44
            Layout.preferredHeight: 44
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
            color: theme.textFaint
            font.pixelSize: theme.sizeLabel
        }
        BlockMeter {
            objectName: "termMiniMeter"
            Layout.fillWidth: true
            segments: 48
            value: player.duration > 0 ? player.position / player.duration : 0
        }
        Label {
            text: mini.fmt(player.duration)
            color: theme.textFaint
            font.pixelSize: theme.sizeLabel
        }
    }
    }
}
