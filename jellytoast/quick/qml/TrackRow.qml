// A song row: optional cover or track number, title / artist, length.
// Swipe left to add to the queue; long-press for the menu.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

SwipeDelegate {
    id: row
    property string trackId
    property string title
    property string subtitle
    property string length
    property int number: 0
    property string cover: ""
    property bool showCover: false
    // The placeholder glyph while the art is missing ("user" for an artist).
    property string coverGlyph: "music_note"
    property bool roundCover: false  // artists, as everywhere else
    property bool opened: false  // its page lies beside the list (sideways)
    readonly property bool current: trackId !== "" && trackId === player.itemId
    signal queued()
    signal menuRequested(real x, real y)

    height: 60
    focusPolicy: Qt.NoFocus
    hoverEnabled: false
    padding: 0
    leftPadding: theme.phone ? theme.listInset : 12
    rightPadding: theme.phone ? theme.listInset : 16

    background: Rectangle {
        // The page's ground (opaque: it covers the swipe-to-queue strip).
        // Under the look blocks have no fill, so neither do their rows.
        color: theme.background
        Rectangle {
            anchors.fill: parent
            color: theme.phone ? theme.raised : theme.text
            opacity: row.pressed || row.opened ? (theme.phone ? 1 : 0.08) : 0
        }
    }

    swipe.right: Rectangle {
        width: parent.width
        height: parent.height
        color: theme.accent
        Row {
            anchors.right: parent.right
            anchors.rightMargin: 20
            anchors.verticalCenter: parent.verticalCenter
            spacing: 8
            Icon { name: "queue"; tint: theme.onAccent; size: 20; anchors.verticalCenter: parent.verticalCenter }
            Label { text: qsTr("Add to queue"); color: theme.onAccent; font.pixelSize: theme.px(14); font.weight: theme.phone ? Font.Normal : Font.DemiBold; font.capitalization: theme.phone ? Font.AllLowercase : Font.MixedCase }
        }
    }
    swipe.onCompleted: {
        row.queued()
        swipe.close()
    }

    onPressAndHold: row.menuRequested(width / 2, height / 2)

    RowRule {}

    contentItem: RowLayout {
        spacing: 12
        Item {
            Layout.preferredWidth: row.showCover ? 44 : 28
            Layout.preferredHeight: 44
            Cover {
                anchors.fill: parent
                visible: row.showCover
                radius: row.roundCover ? width / 2 : 4
                pixels: 132
                glyph: row.coverGlyph
                source: row.cover
            }
            Label {
                anchors.centerIn: theme.phone ? undefined : parent
                anchors.verticalCenter: parent.verticalCenter  // the phone: from the words' edge
                visible: !row.showCover && !row.current
                // Zero-padded under the look: `01` lines up like a tracker.
                text: row.number > 0 ? (theme.terminal ? ("0" + row.number).slice(-2) : row.number) : ""
                color: theme.textDim
                font.pixelSize: theme.px(13)
                font.features: { "tnum": 1 }
            }
            Icon {
                anchors.centerIn: parent
                visible: !row.showCover && row.current
                name: player.playing ? "volume" : "pause"
                chars: player.playing ? ">" : ""  // terminal: "vol" read as volume
                tint: theme.accent
                size: 18
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 1
            Label {
                Layout.fillWidth: true
                text: row.title
                color: row.current ? theme.accent : theme.text
                elide: Text.ElideRight
                font.pixelSize: theme.px(15)
            }
            Label {
                Layout.fillWidth: true
                visible: row.subtitle !== ""
                text: row.subtitle
                color: theme.textDim
                elide: Text.ElideRight
                font.pixelSize: theme.px(12)
            }
        }
        Label {
            visible: row.length !== ""
            text: row.length
            color: theme.textDim
            font.pixelSize: theme.px(13)
            font.features: { "tnum": 1 }
        }
    }
}
