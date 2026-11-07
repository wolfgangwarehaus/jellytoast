// The terminal look's mini player: a block above the tab bar with a thin
// block meter along its top edge, the cover, title / artist, and
// prev · play · next as square buttons. Tap the text (or swipe up) to open
// Now Playing. Replaces MiniPlayer under JT_LOOK=terminal.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: mini
    signal open()

    implicitHeight: 66

    Rectangle {
        anchors.fill: parent
        color: theme.terminal && prefs.frosted ? Qt.rgba(theme.panel.r, theme.panel.g, theme.panel.b, 0.72) : theme.panel
        border.width: 1
        border.color: theme.line
    }
    BlockMeter {
        objectName: "termMiniMeter"
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: 1
        height: 3
        segments: 48
        value: player.duration > 0 ? player.position / player.duration : 0
    }

    TapHandler { onTapped: mini.open() }
    DragHandler {
        target: null
        xAxis.enabled: false
        onActiveChanged: if (!active && centroid.position.y - centroid.pressPosition.y < -24) mini.open()
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 10
        anchors.rightMargin: 6
        anchors.topMargin: 4
        spacing: 10

        Cover {
            Layout.preferredWidth: 44
            Layout.preferredHeight: 44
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
}
