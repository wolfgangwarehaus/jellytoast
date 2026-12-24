// Now Playing in the terminal look (august, 2026-11-11), as joined blocks —
// edge to edge, neighbours sharing one 1 px line, the last one sharing the
// bottom bar's:
//   the cover, square, at the top
//   the visualizer (bars in characters) — `[lyr]` in its corner swaps in
//     the lyrics, `[vis]` swaps back; the queue takes this box and the
//     cover's room while it's open
//   the title, artist · album and format line (♥ on its left, the queue on
//     its right), the seek meter under them with the times either side
//   the transport
// Cast, sleep timer and lyrics are also in the bottom bar's ⋯ (npSheet).
// Landscape: the cover on the left, the rest in the right column. The
// bottom bar belongs to Main. `host` is the NowPlaying item (surface,
// open / close, its sheets); its "cover" surface means the visualizer here.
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
    readonly property string surface: host ? host.surface : "cover"
    // The three boxes under the cover (visualizer / lyrics, info, transport)
    // share one height: what's left under a full-width square cover, split
    // three ways, but never less than the info needs. Landscape: the right
    // column, split three ways. The cover gets the rest.
    // The phone: the words and the keys take what they need, the box above
    // them (visualizer, lyrics) the rest.
    readonly property real infoNeed: infoCol.implicitHeight + 2 * infoBox.padding
    readonly property real keysH: theme.phone ? 56 : boxH
    // The layered feel: the same split inside the 10 px margins, the panes
    // 8 px apart (gw, gh, gap); joined, the boxes overlap by their 1 px line.
    readonly property real gap: theme.layered ? 8 : 0
    readonly property real gw: width - 2 * theme.floatInset
    readonly property real gh: height - theme.floatInset - gap
    readonly property real infoH: theme.phone ? infoNeed : boxH
    readonly property real boxH: theme.phone
        ? Math.max(0, landscape ? gh - infoNeed - keysH - 2 * gap : gh - Math.min(gw, gh * 0.6) - infoNeed - keysH - 3 * gap)
        : theme.layered
        ? (landscape ? Math.max(infoNeed, (gh - 2 * gap) / 3)
                     : Math.max(infoNeed, (gh - gw - 3 * gap) / 3))
        : (landscape ? Math.max(infoNeed, (height + 2) / 3)
                     : Math.max(infoNeed, (height - width + 2) / 3))
    readonly property real artSide: theme.phone
        ? (landscape ? Math.min(gh, gw * 0.55) : Math.max(0, gh - boxH - infoNeed - keysH - 3 * gap))
        : theme.layered
        ? (landscape ? Math.min(gh, gw * 0.55) : Math.max(0, gh - 3 * boxH - 3 * gap))
        : (landscape ? Math.min(height, width * 0.55) : Math.max(0, height - 3 * boxH + 2))

        GridLayout {
            anchors.fill: parent
            columns: root.landscape ? 2 : 1
            // the layered feel: round panes 8 px apart, 10 in from the edges
            anchors.margins: theme.floatInset
            anchors.bottomMargin: theme.layered ? 8 : 0
            rowSpacing: theme.layered ? 8 : -1     // joined: neighbours share their line
            columnSpacing: theme.layered ? 8 : -1

            // ── the cover, at the top (square; the queue takes its room
            // and the box under it when it's open) ──
            Panel {
                objectName: "termNpPanel"
                title: player.live ? qsTr("live") : qsTr("now playing")
                titled: false
                padding: 0
                visible: root.surface !== "queue"
                Layout.row: 0
                Layout.column: 0
                Layout.rowSpan: root.landscape ? 3 : 1
                Layout.fillWidth: !root.landscape
                Layout.fillHeight: root.landscape
                Layout.preferredWidth: root.landscape ? root.artSide : -1
                Layout.preferredHeight: root.artSide
                Cover {
                    objectName: "termNpArt"
                    // Edge to edge inside the block's 1 px outline, which
                    // frames it like the boxes below (trial, 2026-11-11). A
                    // short screen crops it a touch rather than shrinking it.
                    anchors.fill: parent
                    anchors.margins: theme.layered ? 0 : 1
                    radius: 0
                    pixels: 1024
                    source: player.cover
                }
            }

            // ── the visualizer (default), lyrics, or the queue ──
            Panel {
                id: stageBox
                objectName: "termNpStage"
                // a window too short for it (the keyboard is up): gone, not spilling
                visible: !theme.phone || root.surface === "queue" || root.boxH >= 48
                padding: 8
                Layout.row: root.landscape ? 0 : 1
                Layout.column: root.landscape ? 1 : 0
                Layout.fillWidth: true
                Layout.preferredHeight: root.boxH
                Layout.fillHeight: root.surface === "queue"
                TerminalVisualizer {
                    anchors.fill: parent
                    anchors.topMargin: theme.phone ? 0 : 28
                    visible: root.surface === "cover"
                    running: visible && root.host.shown && player.hasTrack && !player.live
                }
                LyricsView {
                    anchors.fill: parent
                    anchors.topMargin: theme.phone ? 0 : 28
                    active: root.surface === "lyrics" && root.host.shown
                    visible: root.surface === "lyrics"
                }
                QueueView {
                    // Out to the box's outline, so the rows' rules meet it.
                    anchors.fill: parent
                    anchors.margins: 1 - stageBox.padding
                    inset: stageBox.padding - 1
                    active: root.surface === "queue" && root.host.shown
                    visible: root.surface === "queue"
                }
                // lyr ↔ vis, in the box's top-right corner.
                AbstractButton {
                    id: lyrToggle
                    objectName: theme.phone ? "" : root.surface === "lyrics" ? "termNpVis" : "termNpLyr"
                    visible: root.surface !== "queue" && !theme.phone  // the phone: in its bar
                    anchors.top: parent.top
                    anchors.right: parent.right
                    anchors.topMargin: -8
                    anchors.rightMargin: -8
                    // A 44 px touch target; the label keeps its place in
                    // the corner (the top 36 px).
                    width: 72
                    height: 44
                    bottomPadding: 8
                    focusPolicy: Qt.NoFocus
                    onClicked: root.host.surface = root.surface === "lyrics" ? "cover" : "lyrics"
                    contentItem: Label {
                        text: root.surface === "lyrics" ? "[ vis ]" : "[ lyr ]"
                        color: lyrToggle.pressed ? theme.accent : theme.textDim
                        font.pixelSize: theme.sizeBody
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: null
                }
            }

            // ── what's playing, in its own box: <3 · title / artist · album /
            // format · q (cast, sleep and lyrics are in the bottom bar's ⋯) ──
            Panel {
                id: infoBox
                objectName: "termNpInfo"
                Layout.row: root.landscape ? 1 : 2
                Layout.column: root.landscape ? 1 : 0
                Layout.fillWidth: true
                Layout.preferredHeight: root.infoH
                padding: theme.phone ? 12 : 8
              ColumnLayout {
                id: infoCol
                anchors.verticalCenter: parent.verticalCenter
                anchors.left: parent.left
                anchors.right: parent.right
                spacing: 10
                RowLayout {
                    id: infoRow
                    // Both side buttons the same width, so the title stays centred.
                    readonly property real sideWidth: Math.max(44, favButton.implicitWidth, queueButton.implicitWidth)
                    Layout.fillWidth: true
                    spacing: 4
                    SquareButton {
                        id: favButton
                        objectName: theme.phone ? "" : "termNpFavorite"
                        visible: !theme.phone
                        Layout.preferredWidth: infoRow.sideWidth
                        Layout.preferredHeight: 44
                        iconName: player.favorite ? "favorite_filled" : "favorite_outline"
                        ghost: true
                        enabled: !player.live
                        opacity: player.live ? 0 : 1  // keeps its room, so the title stays centred
                        tint: player.favorite ? theme.accent : theme.textDim
                        onClicked: player.toggleFavorite()
                    }
                    ColumnLayout {
                        objectName: "termNpFacts"
                        Layout.fillWidth: true
                        spacing: 4
                        Label {
                            objectName: "termNpTitle"
                            Layout.fillWidth: true
                            horizontalAlignment: Text.AlignHCenter
                            text: player.title
                            color: theme.text
                            elide: Text.ElideRight
                            font.pixelSize: theme.phone ? theme.sizeHeading : theme.px(18)
                            font.weight: theme.phone ? Font.Medium : Font.DemiBold
                        }
                        Label {
                            Layout.fillWidth: true
                            horizontalAlignment: Text.AlignHCenter
                            text: [player.artist, player.album].filter(s => s).join(" · ")
                            color: theme.textDim
                            elide: Text.ElideRight
                            font.pixelSize: theme.sizeBody
                        }
                        Label {
                            objectName: "formatLine"
                            Layout.fillWidth: true
                            horizontalAlignment: Text.AlignHCenter
                            // Where it's playing too, when that's not this phone.
                            text: [player.formatLine, cast.active !== "" ? "→ " + cast.active : ""].filter(s => s).join("  ")
                            color: theme.textFaint
                            elide: Text.ElideRight
                            font.pixelSize: theme.sizeCaption
                        }
                    }
                    SquareButton {
                        id: queueButton
                        objectName: theme.phone ? "" : "termNpQueue"
                        visible: !theme.phone
                        Layout.preferredWidth: infoRow.sideWidth
                        Layout.preferredHeight: 44
                        // In the queue it says where it takes you back to.
                        iconName: root.surface === "queue" ? "art" : "queue"
                        ghost: root.surface !== "queue"
                        tint: root.surface === "queue" ? theme.accent : theme.textDim
                        onClicked: root.host.toggleSurface("queue")
                    }
                }
                // Seek: elapsed · the block meter · remaining (live radio: LIVE).
                // The phone: the dots across, and `1:23 / 4:56` under them.
                ColumnLayout {
                    visible: theme.phone
                    Layout.fillWidth: true
                    spacing: 10
                    BlockMeter {
                        objectName: theme.phone ? "termNpSeek" : ""
                        visible: !player.live
                        Layout.fillWidth: true
                        value: root.frac
                        interactive: !player.live && player.duration > 0
                        tip: f => root.fmt(f * player.duration)
                        onPicked: f => player.seek(Math.round(f * player.duration))
                    }
                    Label {
                        objectName: theme.phone ? "termNpElapsed" : ""
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignHCenter
                        text: player.live ? qsTr("live") : root.fmt(player.position) + " / " + root.fmt(player.duration)
                        color: player.live ? theme.accent : theme.textDim
                        font.pixelSize: theme.sizeLabel
                        font.features: { "tnum": 1 }
                    }
                }
                RowLayout {
                    visible: !theme.phone
                    Layout.fillWidth: true
                    Layout.leftMargin: 4
                    Layout.rightMargin: 4
                    Layout.bottomMargin: 2
                    spacing: 8
                    Label {
                        objectName: theme.phone ? "" : "termNpElapsed"
                        text: player.live ? "· " + qsTr("live") : root.fmt(player.position)
                        color: player.live ? theme.accent : theme.textDim
                        font.pixelSize: theme.sizeCaption
                        font.features: { "tnum": 1 }
                    }
                    BlockMeter {
                        objectName: theme.phone ? "" : "termNpSeek"
                        Layout.fillWidth: true
                        height: 12
                        segments: 40
                        value: root.frac
                        interactive: !player.live && player.duration > 0
                        onPicked: f => player.seek(Math.round(f * player.duration))
                    }
                    Label {
                        objectName: "termNpRemaining"
                        text: player.live ? "" : "-" + root.fmt(Math.max(0, player.duration - player.position))
                        color: theme.textDim
                        font.pixelSize: theme.sizeCaption
                        font.features: { "tnum": 1 }
                    }
                }
              }
            }

            // ── the transport ──
            Panel {
                id: transportBox
                objectName: "termNpTransportBox"
                Layout.row: root.landscape ? 2 : 3
                Layout.column: root.landscape ? 1 : 0
                Layout.fillWidth: true
                Layout.preferredHeight: root.keysH
                // The keys are the box: they fill it and share its outline.
                padding: 0
                TransportRow {
                    objectName: "termNpTransport"
                    anchors.fill: parent
                    playing: player.playing
                    shuffle: player.shuffle
                    repeatMode: player.repeat === "one" ? 2 : (player.repeat === "off" ? 0 : 1)
                    onShuffleClicked: player.toggleShuffle()
                    onPrevious: player.previous()
                    onPlayPause: player.playPause()
                    onNext: player.next()
                    onRepeatClicked: player.cycleRepeat()
                }
            }
        }
}
