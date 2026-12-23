// The mini player on the phone (its DESIGN.md, Strip): a card over the bottom
// bar, inset like it — the cover, title and artist, the keys as glyphs with
// play / pause in the accent, and how far along it is as a line at its foot.
// Tap it (or swipe up) for Now Playing. Solid: the bar under it is the one
// blurred layer on a page.
import QtQuick
import QtQuick.Controls
import QtQuick.Effects
import QtQuick.Layouts

Item {
    id: mini
    signal open()

    implicitHeight: 56
    // Next to a page's bar there's room for the title or three keys, not both.
    readonly property bool narrow: width < 280
    readonly property real frac: player.duration > 0 ? Math.min(1, player.position / player.duration) : 0

    RectangularShadow {
        anchors.fill: card
        visible: theme.layered && theme.shadowColor.a > 0
        radius: card.radius
        offset: Qt.vector2d(0, Math.round(theme.shadowY / 2))
        blur: theme.shadowBlur / 2
        color: theme.shadowColor
    }
    Rectangle {
        id: card
        objectName: "termMiniCard"
        anchors.fill: parent
        color: theme.panel
        radius: theme.layered ? theme.radiusLarge / 2 : 0
        border.width: theme.layered ? theme.outline : 0
        border.color: theme.line
        Rectangle {
            visible: !theme.layered
            width: parent.width
            height: 1
            color: theme.line
        }
    }

    // WithinBounds takes the touch on press, so the row under the card
    // doesn't get it too.
    TapHandler { gesturePolicy: TapHandler.WithinBounds; onTapped: mini.open() }
    DragHandler {
        target: null
        xAxis.enabled: false
        onActiveChanged: if (!active && centroid.position.y - centroid.pressPosition.y < -24) mini.open()
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 8
        spacing: 0
        Cover {
            Layout.preferredWidth: 40
            Layout.preferredHeight: 40
            pixels: 160
            source: player.cover
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 10
            Layout.rightMargin: 4
            spacing: 2
            Label {
                Layout.fillWidth: true
                text: player.title
                color: theme.text
                elide: Text.ElideRight
                font.pixelSize: theme.sizeBody
            }
            Label {
                Layout.fillWidth: true
                text: player.live && player.station !== "" ? player.station : player.artist
                color: theme.textDim
                elide: Text.ElideRight
                font.pixelSize: theme.sizeLabel
            }
        }
        GlyphKey {
            objectName: "termMiniPrev"
            visible: !mini.narrow
            Layout.fillHeight: true
            fillInset: 4
            iconName: "prev"
            text: qsTr("Previous")
            onClicked: player.previous()
        }
        GlyphKey {
            objectName: "termMiniPlay"
            Layout.fillHeight: true
            fillInset: 4
            iconName: player.playing ? "pause" : "play"
            tint: theme.accent
            text: player.playing ? qsTr("Pause") : qsTr("Play")
            onClicked: player.playPause()
        }
        GlyphKey {
            objectName: "termMiniNext"
            visible: !mini.narrow
            Layout.fillHeight: true
            fillInset: 4
            iconName: "next"
            text: qsTr("Next")
            onClicked: player.next()
        }
    }

    Rectangle {  // how far along (live radio has no length)
        objectName: "termMiniMeter"
        property real value: mini.frac
        visible: !player.live && player.duration > 0
        anchors.bottom: parent.bottom
        x: card.radius
        height: 2
        width: Math.round((parent.width - 2 * card.radius) * value)
        color: theme.accent
    }
}
