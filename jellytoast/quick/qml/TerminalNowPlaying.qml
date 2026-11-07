// Now Playing in the terminal look (PLAN.md §1, the SolidPhone mock): a
// "now playing" block — art beside a fetch block, a block seek with its
// readout, the cassette transport, a row of square toggles — and below it
// an "up next" block that the lyrics toggle turns into lyrics. The prompt
// bar above and the tab strip below belong to Main. `np` is the NowPlaying
// item (surface, open / close, its sheets).
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    property var host  // the NowPlaying item (surface, open / close, its sheets)

    function fmt(ms) {
        var s = Math.max(0, Math.floor(ms / 1000))
        var m = Math.floor(s / 60)
        if (m >= 60)
            return Math.floor(m / 60) + ":" + ("0" + (m % 60)).slice(-2) + ":" + ("0" + s % 60).slice(-2)
        return m + ":" + ("0" + s % 60).slice(-2)
    }
    readonly property real frac: player.duration > 0 ? Math.min(1, player.position / player.duration) : 0
    readonly property bool landscape: width > height

    // The art-less surfaces are the only ones here: the cover is always the
    // small one beside the facts.
    function ensureSurface() { if (host && host.surface === "cover") host.surface = "queue" }
    Component.onCompleted: ensureSurface()
    Connections {
        target: root.host
        function onSurfaceChanged() { root.ensureSurface() }
    }

    // What the "up next" block gets: the rest of the screen in portrait,
    // the whole height beside the player in landscape — never less than a
    // few rows. Where the screen is shorter than the blocks (landscape on a
    // phone) the page scrolls.
    readonly property real playerHeight: col.implicitHeight + 32
    readonly property real belowHeight: root.landscape
        ? Math.max(200, root.height - 22)
        : Math.max(160, root.height - 22 - 14 - playerHeight)

    Flickable {
        anchors.fill: parent
        contentWidth: width
        contentHeight: grid.implicitHeight + 22
        clip: true
        interactive: contentHeight > height
        boundsBehavior: Flickable.StopAtBounds
        GridLayout {
            id: grid
            x: 8
            y: 14
            width: parent.width - 16
            columns: root.landscape ? 2 : 1
            rowSpacing: 14
            columnSpacing: 10

        // Where "up next" sits is the phone's block arrangement (long-press
        // a block's title): below the player, above it, or hidden.
        readonly property bool belowFirst: prefs.npBlocks === "above"

        Panel {
            id: playerPanel
            objectName: "termNpPanel"
            title: player.live ? qsTr("live") : qsTr("now playing")
            titled: false
            Layout.row: root.landscape ? 0 : (grid.belowFirst ? 1 : 0)
            Layout.column: root.landscape ? (grid.belowFirst ? 1 : 0) : 0
            Layout.fillWidth: true
            Layout.preferredWidth: root.landscape ? root.width * 0.5 : -1
            Layout.preferredHeight: root.playerHeight
            TapHandler {
                acceptedButtons: Qt.LeftButton
                onLongPressed: Qt.callLater(blockSheet.open)  // after the press settles
            }

            ColumnLayout {
                id: col
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                spacing: 12

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 12
                    Cover {
                        objectName: "termNpArt"
                        Layout.preferredWidth: root.landscape ? 110 : 150
                        Layout.preferredHeight: root.landscape ? 110 : 150
                        Layout.alignment: Qt.AlignTop
                        radius: 0
                        pixels: 512
                        source: player.cover
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignTop
                        spacing: 6
                        Label {
                            Layout.fillWidth: true
                            text: player.title
                            color: theme.text
                            elide: Text.ElideRight
                            font.pixelSize: theme.sizeTitle
                            font.weight: Font.DemiBold
                        }
                        FetchBlock {
                            objectName: "termNpFacts"
                            Layout.fillWidth: true
                            keyWidth: 52
                            rows: [
                                { k: qsTr("artist"), v: player.artist },
                                { k: qsTr("album"), v: player.album },
                                { k: qsTr("from"), v: player.source },
                                { k: qsTr("codec"), v: player.formatLine },
                                { k: qsTr("out"), v: cast.active !== "" ? cast.active : qsTr("phone") }
                            ]
                        }
                    }
                }

                // Seek: the block meter and its readout. Live radio has
                // nothing to seek: the readout says so.
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    BlockMeter {
                        objectName: "termNpSeek"
                        Layout.fillWidth: true
                        height: 12
                        segments: 40
                        value: root.frac
                        interactive: !player.live && player.duration > 0
                        onPicked: f => player.seek(Math.round(f * player.duration))
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Label {
                            text: player.live ? "● " + qsTr("LIVE") : root.fmt(player.position)
                            color: player.live ? theme.accent : theme.textDim
                            font.pixelSize: theme.sizeCaption
                            font.features: { "tnum": 1 }
                        }
                        Label {
                            Layout.fillWidth: true
                            horizontalAlignment: Text.AlignHCenter
                            text: player.live ? "" : "──── " + Math.round(root.frac * 100) + "% ────"
                            color: theme.textFaint
                            font.pixelSize: theme.sizeCaption
                            elide: Text.ElideMiddle
                        }
                        Label {
                            text: player.live ? "" : "-" + root.fmt(Math.max(0, player.duration - player.position))
                            color: theme.textDim
                            font.pixelSize: theme.sizeCaption
                            font.features: { "tnum": 1 }
                        }
                    }
                }

                TransportRow {
                    objectName: "termNpTransport"
                    Layout.fillWidth: true
                    playing: player.playing
                    shuffle: player.shuffle
                    repeatMode: player.repeat === "one" ? 2 : (player.repeat === "off" ? 0 : 1)
                    onShuffleClicked: player.toggleShuffle()
                    onPrevious: player.previous()
                    onPlayPause: player.playPause()
                    onNext: player.next()
                    onRepeatClicked: player.cycleRepeat()
                }

                // Toggles: favourite · cast · sleep · lyrics · queue.
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    SquareButton {
                        objectName: "termNpFavorite"
                        Layout.fillWidth: true
                        Layout.preferredHeight: 44
                        iconName: player.favorite ? "favorite_filled" : "favorite_outline"
                        ghost: true
                        enabled: !player.live
                        tint: player.favorite ? theme.accent : theme.textDim
                        onClicked: player.toggleFavorite()
                    }
                    SquareButton {
                        objectName: "termNpCast"
                        Layout.fillWidth: true
                        Layout.preferredHeight: 44
                        iconName: "cast"
                        ghost: true
                        visible: cast.available
                        tint: cast.active !== "" ? theme.accent : theme.textDim
                        onClicked: root.host.openCast()
                    }
                    SquareButton {
                        objectName: "termNpSleep"
                        Layout.fillWidth: true
                        Layout.preferredHeight: 44
                        iconName: "moon"
                        ghost: true
                        readonly property bool on: player.sleepLeft >= 0
                        tint: on ? theme.accent : theme.textDim
                        text: on ? (player.sleepLeft > 0
                                    ? Math.floor(player.sleepLeft / 60) + ":" + ("0" + player.sleepLeft % 60).slice(-2)
                                    : qsTr("end")) : ""
                        onClicked: root.host.openSleep()
                    }
                    SquareButton {
                        objectName: "termNpLyrics"
                        Layout.fillWidth: true
                        Layout.preferredHeight: 44
                        iconName: "lyrics"
                        ghost: root.host.surface !== "lyrics"
                        tint: root.host.surface === "lyrics" ? theme.accent : theme.textDim
                        onClicked: root.host.surface = "lyrics"
                    }
                    SquareButton {
                        objectName: "termNpQueue"
                        Layout.fillWidth: true
                        Layout.preferredHeight: 44
                        iconName: "queue"
                        ghost: root.host.surface !== "queue"
                        tint: root.host.surface === "queue" ? theme.accent : theme.textDim
                        onClicked: root.host.surface = "queue"
                    }
                }
            }
        }

        // Up next, or the lyrics in its place.
        Panel {
            objectName: "termNpBelow"
            title: root.host.surface === "lyrics" ? qsTr("lyrics") : qsTr("up next")
            titled: false
            visible: prefs.npBlocks !== "hidden"
            Layout.row: root.landscape ? 0 : (grid.belowFirst ? 0 : 1)
            Layout.column: root.landscape ? (grid.belowFirst ? 0 : 1) : 0
            Layout.fillWidth: true
            Layout.preferredHeight: root.belowHeight
            Layout.alignment: Qt.AlignTop
            padding: 6
            TapHandler {
                acceptedButtons: Qt.LeftButton
                onLongPressed: Qt.callLater(blockSheet.open)  // after the press settles
            }
            QueueView {
                anchors.fill: parent
                active: root.host.surface === "queue" && root.host.shown
                visible: root.host.surface === "queue"
                onPressAndHeld: Qt.callLater(blockSheet.open)  // rows take the press; pass it up
            }
            LyricsView {
                anchors.fill: parent
                active: root.host.surface === "lyrics" && root.host.shown
                visible: root.host.surface === "lyrics"
            }
        }
        }  // grid
    }  // flickable

    // Long-press a block: where "up next" goes.
    Sheet {
        id: blockSheet
        objectName: "npBlockSheet"
        SheetHeading { text: qsTr("BLOCKS") }
        Repeater {
            model: [
                { key: "below", label: qsTr("Up next below the player") },
                { key: "above", label: qsTr("Up next above the player") },
                { key: "hidden", label: qsTr("Hide up next") }
            ]
            SheetRow {
                required property var modelData
                objectName: "npBlocks_" + modelData.key
                iconName: prefs.npBlocks === modelData.key ? "check" : "queue"
                tint: prefs.npBlocks === modelData.key ? theme.accent : theme.text
                text: modelData.label
                onClicked: { prefs.setNpBlocks(modelData.key); blockSheet.close() }
            }
        }
    }
}
