// One album or playlist: header (cover, title, artist, play / shuffle) +
// its tracks. Swipe a track left to queue it; long-press for the menu.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Jellytoast

Item {
    // The top bar and mini player float over the page as frosted glass, so
    // content scrolls under them; these keep it clear at rest (see Main).
    readonly property real insetTop: StackView.view ? StackView.view.insetTop : 0
    readonly property real insetBottom: StackView.view ? StackView.view.insetBottom : 0
    id: page
    property var album: ({})
    property string kind: album.kind === "playlist" ? "playlist" : "album"
    property string title: ""
    readonly property bool loading: tracks.loading
    signal openItem(string kind, var item)
    // The phone: how many songs in its header, the actions in its bar.
    readonly property string headValue: list.count > 0 ? String(list.count) : ""
    readonly property var barActions: [
        { name: "termDownloadAlbum", icon: "download", text: qsTr("Download"),
          run: () => actions.download(page.album.id, page.album.name) },
        { name: "termShuffleAll", icon: "shuffle", text: qsTr("Shuffle"), enabled: list.count > 0,
          run: () => tracks.shuffle() }
    ]
    readonly property var barPrimary: ({ name: "termPlayAll", text: qsTr("play"), enabled: list.count > 0,
                                         run: () => tracks.play(0) })

    // A low pane (the phone sideways): the cover beside the words, or it and
    // the bars left no song in sight.
    readonly property bool low: theme.phone && height < 420
    // Turned at its top it stays there: the other header isn't as tall.
    property bool atTop: true
    onLowChanged: if (atTop) Qt.callLater(() => { list.contentY = list.originY - list.topMargin })

    // Artist (tap → their page; back comes back here) · year · size.
    component Credits: RowLayout {
        id: credits
        property bool atLeft: false
        spacing: 0
        Item { Layout.fillWidth: true; visible: !credits.atLeft }
        AbstractButton {
            id: artistLink
            objectName: credits.visible ? "albumArtist" : ""
            readonly property bool shown: page.kind === "album" && !!page.album.artist
            // The id comes with the loaded tracks (an album opened
            // from search / Home only knows the name until then).
            readonly property bool linked: shown && tracks.artistId !== ""
            visible: shown
            focusPolicy: Qt.NoFocus
            hoverEnabled: false
            // A finger-sized target: padding the text doesn't show
            // (the negative margins take it back out of the layout).
            topPadding: 6; bottomPadding: 6; leftPadding: 14; rightPadding: 14
            Layout.leftMargin: -14; Layout.rightMargin: -14
            Layout.maximumWidth: credits.width + 28
            onClicked: if (linked) page.openItem("artist", { kind: "artist", id: tracks.artistId,
                                                              name: page.album.artist })
            contentItem: Label {
                text: page.album.artist || ""
                color: artistLink.linked ? theme.accent : theme.textDim
                elide: Text.ElideRight
                font.pixelSize: theme.px(13)
                opacity: artistLink.pressed ? 0.6 : 1
            }
            background: null
        }
        Label {
            text: (artistLink.shown ? " · " : "")
                  + [page.album.year, (tracks ? tracks.summary : "")].filter(s => s).join(" · ")
            color: theme.textDim
            elide: Text.ElideRight
            font.pixelSize: theme.px(13)
            Layout.fillWidth: false
        }
        Item { Layout.fillWidth: true }
    }

    TracksModel { id: tracks; kind: page.kind }
    Component.onCompleted: tracks.load(album.id, album.name)

    ListView {
        id: list
        objectName: "trackList"
        onMovementEnded: page.atTop = atYBeginning
        anchors.fill: parent
        clip: true
        model: tracks
        boundsBehavior: Flickable.DragAndOvershootBounds
        maximumFlickVelocity: theme.scrollMaxVelocity
        flickDeceleration: theme.scrollDeceleration
        pressDelay: 100  // a scroll that starts at once never "presses" the item under it
        topMargin: page.insetTop + (theme.phone ? 8 : 0)
        bottomMargin: 12 + page.insetBottom

        header: Item {
            width: list.width
            height: page.low ? lowHead.height + 16 : hcol.implicitHeight
            // A colour from the album's art behind its header (as on Now
            // Playing), reaching up under the frosted top bar and fading
            // into the track list.
            ToneBackdrop {
                objectName: "albumBackdrop"
                anchors.fill: parent
                anchors.topMargin: -list.topMargin
                source: page.album.cover || ""
            }
        Row {
            id: lowHead
            visible: page.low
            x: theme.listInset
            y: 4
            width: parent.width - 2 * x
            height: 72
            spacing: 14
            Cover {
                width: 72
                height: 72
                radius: 8
                source: page.low ? page.album.cover || "" : ""
            }
            Column {
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - 86
                spacing: 2
                Label {
                    visible: bigName.cut
                    width: parent.width
                    text: page.album.name || ""
                    color: theme.text
                    wrapMode: Text.WordWrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    font.pixelSize: theme.sizeHeading
                    font.weight: Font.Normal
                }
                Credits { width: parent.width; atLeft: true }
            }
        }
        Column {
            id: hcol
            visible: !page.low
            width: parent.width
            topPadding: 4
            bottomPadding: 12
            spacing: 10

            Cover {
                anchors.horizontalCenter: parent.horizontalCenter
                // ≤ ~55% of the page height too: in landscape the cover
                // filled the screen and pushed the title + tracks below it.
                width: Math.min(parent.width - 96, 320, Math.max(140, list.height * 0.55))
                height: width
                radius: 12
                source: page.album.cover || ""
            }
            TextMetrics { id: nameWide; font.family: bigName.font.family; font.pixelSize: theme.sizeHeading; text: page.album.name || "" }
            Label {
                id: bigName
                // The phone's header says it already; here only what it cut short.
                readonly property bool cut: nameWide.advanceWidth > list.width - 84
                visible: !theme.phone || cut
                width: parent.width - 32
                anchors.horizontalCenter: parent.horizontalCenter
                horizontalAlignment: Text.AlignHCenter
                text: page.album.name || ""
                color: theme.text
                wrapMode: Text.WordWrap
                maximumLineCount: 2
                elide: Text.ElideRight
                font.pixelSize: theme.px(20)
                font.weight: Font.DemiBold
            }
            Credits {
                width: parent.width - 32
                anchors.horizontalCenter: parent.horizontalCenter
            }
            // Terminal look: download · play (wide) · shuffle as square buttons.
            Row {
                visible: theme.terminal && !theme.phone  // the phone: in its bar
                anchors.horizontalCenter: parent.horizontalCenter
                width: parent.width - 32
                spacing: 6
                readonly property real unit: (width - 12) / 4
                SquareButton {
                    objectName: theme.phone ? "" : "termDownloadAlbum"
                    width: parent.unit; iconName: "download"
                    onClicked: actions.download(page.album.id, page.album.name)
                }
                SquareButton {
                    objectName: theme.phone ? "" : "termPlayAll"
                    width: parent.unit * 2; iconName: "play"; text: qsTr("play"); filled: true
                    enabled: list.count > 0
                    onClicked: tracks.play(0)
                }
                SquareButton {
                    objectName: theme.phone ? "" : "termShuffleAll"
                    width: parent.unit; iconName: "shuffle"
                    enabled: list.count > 0
                    onClicked: tracks.shuffle()
                }
            }
            // Download · Play · Shuffle — Play centred, the icons at the edges.
            Item {
                visible: !theme.terminal
                width: parent.width
                height: 48
                IconButton {
                    objectName: "downloadAlbum"
                    anchors.left: parent.left
                    anchors.leftMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    iconName: "download"
                    tint: theme.textDim
                    onClicked: actions.download(page.album.id, page.album.name)
                }
                PillButton {
                    objectName: "playAll"
                    anchors.centerIn: parent
                    iconName: "play"
                    text: qsTr("Play")
                    filled: true
                    enabled: list.count > 0
                    onClicked: tracks.play(0)
                }
                IconButton {
                    objectName: "shuffleAll"
                    anchors.right: parent.right
                    anchors.rightMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    iconName: "shuffle"
                    tint: theme.textDim
                    enabled: list.count > 0
                    onClicked: tracks.shuffle()
                }
            }
            BusyIndicator {
                anchors.horizontalCenter: parent.horizontalCenter
                running: tracks && !theme.phone ? tracks.loading : false
                visible: running
            }
        }
        }

        // An album of several discs: a heading over each (the numbers start
        // again at 1). One disc has no `disc`, so no heading either.
        section.property: "disc"
        section.delegate: Label {
            required property string section
            objectName: "discHeading"
            width: list.width
            leftPadding: theme.phone ? theme.listInset : 12
            topPadding: 14
            bottomPadding: 4
            text: qsTr("Disc %1").arg(section)
            color: theme.phone ? theme.textFaint : theme.textDim
            font.capitalization: theme.terminal ? Font.AllLowercase : Font.AllUppercase
            font.pixelSize: theme.px(12)
            font.weight: theme.phone ? Font.Normal : Font.DemiBold
            font.letterSpacing: theme.phone ? 0 : 1
        }

        // Couldn't reach the server: say so where the tracks would be
        // (under the header), with Try again.
        footer: Item {
            width: list.width
            height: tracksError.visible ? tracksError.implicitHeight + 48 : 0
            LoadError { id: tracksError; failed: tracks.error && list.count === 0; onRetry: tracks.retry() }
        }

        delegate: TrackRow {
            required property int index
            required trackId
            required property string name
            required property string artist
            required number
            required length
            width: list.width
            title: name
            subtitle: artist
            onClicked: tracks.play(index)
            onQueued: { tracks.queueRow(index, "end"); toast.show(qsTr("Added to queue")) }
            onMenuRequested: (x, y) => menu.show({ kind: "track", id: trackId, row: index, name: name, artist: artist || page.album.artist || "", cover: page.album.cover || "" }, this, x, y)
        }
    }

    ItemMenu {
        id: menu
        removeRow: page.kind === "playlist" ? (row => playlists.removeRow(tracks, row)) : null
        queueRow: (row, mode) => {
            tracks.queueRow(row, mode)
            toast.show(mode === "next" ? qsTr("Playing next") : qsTr("Added to queue"))
        }
    }
}
