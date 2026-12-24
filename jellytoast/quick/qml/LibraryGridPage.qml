// A grid of albums / artists / playlists (or an artist's / genre's albums).
import QtQuick
import QtQuick.Controls
import Jellytoast

Item {
    // The top bar and mini player float over the page as frosted glass, so
    // content scrolls under them; these keep it clear at rest (see Main).
    readonly property real insetTop: StackView.view ? StackView.view.insetTop : 0
    readonly property real insetBottom: StackView.view ? StackView.view.insetBottom : 0
    id: page
    property string kind: "album"

    // The long-press menu's item: the tile's own fields plus the model's
    // live ones (favourite; for playlists, whether it's ours to delete and
    // the file it came from).
    function menuInfo(base, index) {
        var g = page.lib.get(index)
        return Object.assign(base, { favorite: g.favorite, canDelete: g.canDelete,
                                     sourceFile: g.sourceFile })
    }
    property string parentId: ""
    property string title: qsTr("Albums")
    // The artist's picture (artist pages: its header).
    property string cover: ""
    property var source: null           // a ready LibraryModel (Albums uses the shared one)
    readonly property var lib: source ? source : own
    readonly property bool loading: lib.loading
    // Albums can show as a list too (⋮ → Show as list; the desktop setting).
    // Beside what's open from it, always: two covers a row left no room there.
    readonly property bool listPane: StackView.view ? StackView.view.listPane : false
    readonly property bool listMode: listPane || (kind === "artist" ? prefs.artistViewMode === "list"
                                                                    : prefs.viewMode === "list" && lib.sortable)
    readonly property string openKey: StackView.view ? StackView.view.openKey : ""
    // Where you are in it, the first one in sight: noted as a scroll ends, so
    // the phone turning, or another shape or number of columns, doesn't lose it.
    property int place: 0
    readonly property var view: listMode ? rows : grid
    function notePlace(view) {
        place = view.atYBeginning ? 0 : Math.max(0, view.indexAt(view.width / 4, view.contentY + view.topMargin + 12))
    }
    function goTo(index) {
        page.place = index
        view.forceLayout()
        view.positionViewAtIndex(index, listMode ? ListView.Beginning : GridView.Beginning)
        view.contentY -= view.topMargin
        view.returnToBounds()
    }
    function keepPlace() {
        if (page.place > 0)
            return goTo(page.place)
        view.forceLayout()
        view.contentY = view.originY - view.topMargin  // its top, header and all
    }
    onListModeChanged: Qt.callLater(keepPlace)
    onColumnsChanged: Qt.callLater(keepPlace)
    Connections {  // another order, a filter: from its top again
        target: page.lib
        function onModelReset() { page.place = 0 }
    }
    readonly property bool round: kind === "artist"
    // Playlists often share a prefix ("Weekly-Exploration-2026-…"): keep
    // both ends so they stay told apart.
    readonly property int titleElide: kind === "playlist" ? Text.ElideMiddle : Text.ElideRight
    readonly property bool scrubbable: (kind === "album" || kind === "artist") && session.signedIn
    signal openItem(string kind, var item)

    // The phone: how many in its header, an artist's actions in its bar.
    readonly property bool titleAsWritten: parentId !== ""
    readonly property string headValue: lib.complete && lib.count > 0 ? String(lib.count) : ""  // part of a list is no count
    readonly property var barActions: kind !== "artistAlbums" || lib.count === 0 ? [] : [
        { name: "artistShuffle", icon: "shuffle", text: qsTr("Shuffle"),
          run: () => actions.run("artist", page.parentId, page.title, "shuffle") }
    ]
    readonly property var barPrimary: kind !== "artistAlbums" || lib.count === 0 ? null
        : ({ name: "artistPlay", text: qsTr("play"),
             run: () => actions.run("artist", page.parentId, page.title, "play") })
    // Inside a block's frame (the terminal look), or scrolling under the bars.
    readonly property bool boxed: theme.terminal && !theme.phone

    readonly property int gutter: theme.phone ? Math.max(6, theme.listInset - 6) : 12
    // By width, and never so few that a tile is taller than ~¾ of the page:
    // in landscape three 250 px tiles left every title below the fold.
    readonly property int columns: Math.max(2, Math.floor(width / 200),
                                            Math.ceil((width - 2 * gutter) / Math.max(120, (theme.phone ? height - insetTop - insetBottom : height) * 0.75)))
    readonly property string itemKind: kind === "artist" ? "artist" : kind === "playlist" ? "playlist" : "album"

    LibraryModel { id: own; kind: page.kind; parentId: page.parentId }
    Component.onCompleted: {
        if (!source && session.signedIn)
            own.reload()
    }

    Label {
        anchors.centerIn: parent
        visible: session.signedIn && !page.lib.loading && page.lib.count === 0 && !page.lib.error
        color: theme.textDim
        text: qsTr("Nothing here yet")
        font.capitalization: theme.terminal ? Font.AllLowercase : Font.MixedCase
    }
    // Couldn't reach the server (it keeps retrying on its own too).
    LoadError { failed: page.lib.error && page.lib.count === 0; onRetry: page.lib.retry() }

    // Terminal look: the grid / list sits in a block titled with the section
    // and its count ("albums · 1284"), like the mock.
    Panel {
        objectName: "libraryPanel"
        // the layered feel: no frame, the tiles and rows lie on the ground
        visible: page.boxed && !theme.layered && session.signedIn
        anchors.fill: parent
        // Joined to the chrome (shares the prompt bar's / mini's line).
        anchors.topMargin: page.edgeTop
        anchors.bottomMargin: page.edgeBottom
        title: page.title.toLowerCase() + (page.lib.count > 0 ? " · " + page.lib.count : "")
    }
    // Where the content goes under the look: inside that block's frame.
    readonly property real edgeTop: page.insetTop > 0 ? page.insetTop - 1 : 0
    readonly property real edgeBottom: page.insetBottom > 0 ? page.insetBottom - 1 : 0
    readonly property real frameTop: boxed ? page.edgeTop + 1 + 8 : 0
    readonly property real frameBottom: boxed ? page.edgeBottom + 1 : 0
    readonly property real frameSide: boxed ? 1 : 0

    GridView {
        id: grid
        onMovementEnded: page.notePlace(grid)
        objectName: page.kind === "album" && !page.parentId ? "albumGrid" : "libraryGrid"
        anchors.fill: parent
        anchors.leftMargin: page.gutter + page.frameSide
        anchors.rightMargin: page.gutter + page.frameSide
        anchors.topMargin: page.frameTop
        anchors.bottomMargin: page.frameBottom
        // (The model by this, not by `visible`: that reads false while the page
        // lies under another, and the grid came back empty, at its top.)
        readonly property bool on: session.signedIn && !page.listMode
        visible: on
        // Not clipped: the artist header's backdrop reaches past the gutters
        // to the screen edges (the page area clips). Clipped inside the
        // terminal look's block.
        clip: page.boxed
        model: on ? page.lib : null
        cellWidth: width / page.columns
        cellHeight: cellWidth + (page.round ? 34 : 46)
        cacheBuffer: cellHeight * 4
        boundsBehavior: Flickable.DragAndOvershootBounds
        maximumFlickVelocity: theme.scrollMaxVelocity
        flickDeceleration: theme.scrollDeceleration
        pressDelay: 100  // a scroll that starts at once never "presses" the item under it
        // Off with the model: that empties the store of spare tiles. Kept over
        // the switch, they came back at the top showing what they had before.
        reuseItems: on
        topMargin: page.boxed ? 4 : page.insetTop + (theme.phone ? 4 : 0)
        bottomMargin: page.boxed ? 4 : 8 + page.insetBottom

        // An artist with nothing to play gets no Play / Shuffle (they did
        // nothing over "Nothing here yet"); kept while loading so the page
        // doesn't jump when the albums land.
        header: page.kind === "artistAlbums" && (page.lib.count > 0 || page.lib.loading) ? artistHeader
              : page.kind === "favAlbums" ? favHeader : null

        delegate: Item {
            id: cell
            required property int index
            required property string itemId
            required property string name
            required property string subtitle
            required property string year
            required property string cover
            width: grid.cellWidth
            height: grid.cellHeight

            function info() {
                return { kind: page.itemKind, id: cell.itemId, name: cell.name, artist: cell.subtitle,
                         year: cell.year, cover: cell.cover }
            }

            Column {
                anchors.fill: parent
                anchors.margins: 6
                spacing: 4
                scale: tap.pressed ? 0.97 : 1
                Behavior on scale { NumberAnimation { duration: 90 } }

                Cover {
                    width: parent.width
                    height: width
                    radius: page.round ? width / 2 : 8
                    glyph: page.round ? "user" : "music_note"
                    source: cell.cover
                }
                Label {
                    width: parent.width
                    // Centred under the look, like the desktop's grid.
                    horizontalAlignment: page.round || theme.terminal ? Text.AlignHCenter : Text.AlignLeft
                    text: cell.name
                    color: theme.text
                    elide: page.titleElide
                    font.pixelSize: theme.px(14)
                    font.weight: theme.terminal ? Font.Normal : Font.Medium
                }
                Label {
                    width: parent.width
                    visible: !page.round
                    horizontalAlignment: theme.terminal ? Text.AlignHCenter : Text.AlignLeft
                    text: page.kind === "artistAlbums" ? cell.year : cell.subtitle
                    color: theme.textDim
                    elide: Text.ElideRight
                    font.pixelSize: theme.px(12)
                }
            }

            TapHandler {
                id: tap
                onTapped: page.openItem(page.itemKind, cell.info())
                onLongPressed: itemMenu.show(page.menuInfo(cell.info(), cell.index),
                                             cell, point.position.x, point.position.y)
            }
        }

        footer: Item {
            width: grid.width
            height: page.lib.loading ? 56 : 0
            BusyIndicator {
                anchors.centerIn: parent
                running: page.lib.loading && !theme.phone  // the phone: its header says so
                visible: running
            }
        }
    }

    Component {
        id: favHeader
        Item {
            width: page.listMode ? rows.width : grid.width
            height: theme.phone ? theme.pitch + (page.listMode ? 0 : 8) : 64
            SheetRow {  // the phone: a row like its other lists'
                objectName: theme.phone ? "likedSongs" : ""
                visible: theme.phone
                x: page.listMode ? theme.listInset : 6
                width: parent.width - 2 * x
                highlighted: page.openKey === "likedSongs:"
                iconName: "forward"
                text: qsTr("Liked songs")
                onClicked: page.openItem("likedSongs", {})
            }
            PillButton {
                visible: !theme.phone
                objectName: theme.phone ? "" : "likedSongs"
                anchors.centerIn: parent
                iconName: "favorite_filled"
                text: qsTr("Liked songs")
                // Terminal look: `[ liked songs ]` — plain text didn't read
                // as something to tap.
                bracket: true
                onClicked: page.openItem("likedSongs", {})
            }
        }
    }
    Component {
        id: artistHeader
        // A colour from the artist's photo behind a round portrait (reaching
        // up under the frosted top bar), then Play / Shuffle.
        Item {
            width: grid.width
            height: theme.phone ? (portrait.visible ? 136 : 0) : page.cover !== "" ? 196 : 64
            ToneBackdrop {
                objectName: "artistBackdrop"
                anchors.fill: parent
                anchors.topMargin: -grid.topMargin
                anchors.leftMargin: -page.gutter
                anchors.rightMargin: -page.gutter
                source: page.cover
            }
            Cover {
                id: portrait
                objectName: "artistPortrait"
                // (a low pane, the phone sideways: the row beside it shows it)
                visible: page.cover !== "" && !(theme.phone && page.height < 420)
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.top: parent.top
                anchors.topMargin: 12
                width: 112; height: 112
                radius: 56
                glyph: "user"
                pixels: 336
                source: page.cover
            }
            Row {
                anchors.bottom: parent.bottom
                anchors.bottomMargin: 10
                anchors.horizontalCenter: parent.horizontalCenter
                spacing: theme.terminal ? 6 : 12
                PillButton {
                    visible: !theme.terminal
                    iconName: "play"; text: qsTr("Play"); filled: true
                    onClicked: actions.run("artist", page.parentId, page.title, "play")
                }
                PillButton {
                    visible: !theme.terminal
                    iconName: "shuffle"; text: qsTr("Shuffle")
                    onClicked: actions.run("artist", page.parentId, page.title, "shuffle")
                }
                SquareButton {
                    visible: page.boxed
                    width: 140
                    iconName: "play"; text: qsTr("play"); filled: true
                    onClicked: actions.run("artist", page.parentId, page.title, "play")
                }
                SquareButton {
                    visible: page.boxed
                    width: 140
                    iconName: "shuffle"; text: qsTr("shuffle")
                    onClicked: actions.run("artist", page.parentId, page.title, "shuffle")
                }
            }
        }
    }

    ListView {
        id: rows
        onMovementEnded: page.notePlace(rows)
        objectName: "libraryList"
        anchors.fill: parent
        anchors.topMargin: page.frameTop
        anchors.bottomMargin: page.frameBottom
        anchors.leftMargin: page.frameSide
        anchors.rightMargin: page.frameSide
        readonly property bool on: session.signedIn && page.listMode
        visible: on
        clip: true
        topMargin: page.boxed ? 4 : page.insetTop + (theme.phone ? 8 : 0)
        bottomMargin: page.boxed ? 4 : page.insetBottom + (theme.phone ? 8 : 0)
        model: on ? page.lib : null
        boundsBehavior: Flickable.DragAndOvershootBounds
        maximumFlickVelocity: theme.scrollMaxVelocity
        flickDeceleration: theme.scrollDeceleration
        pressDelay: 100  // a scroll that starts at once never "presses" the item under it
        reuseItems: on  // (as the covers above)
        cacheBuffer: 600
        header: theme.phone && page.kind === "favAlbums" ? favHeader : null
        delegate: ItemDelegate {
            id: lrow
            required property int index
            required property string itemId
            required property string name
            required property string subtitle
            required property string year
            required property string cover
            width: rows.width
            height: 68
            focusPolicy: Qt.NoFocus
            hoverEnabled: false
            leftPadding: theme.phone ? theme.listInset : 12
            rightPadding: theme.phone ? theme.listInset : 16
            background: Rectangle { color: theme.phone ? theme.raised : theme.text; opacity: lrow.pressed || page.openKey === page.itemKind + ":" + lrow.itemId ? (theme.phone ? 1 : 0.08) : 0 }
            RowRule {}
            function info() {
                return { kind: page.itemKind, id: lrow.itemId, name: lrow.name, artist: lrow.subtitle,
                         year: lrow.year, cover: lrow.cover }
            }
            onClicked: page.openItem(page.itemKind, lrow.info())
            onPressAndHold: itemMenu.show(page.menuInfo(lrow.info(), lrow.index),
                                          lrow, width / 2, height / 2)
            contentItem: Row {
                spacing: 12
                Cover {
                    width: 52; height: 52
                    anchors.verticalCenter: parent.verticalCenter
                    radius: page.round ? width / 2 : 6
                    glyph: page.round ? "user" : "music_note"
                    pixels: 156
                    source: lrow.cover
                }
                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    width: lrow.availableWidth - 64
                    spacing: 2
                    Label {
                        width: parent.width
                        text: lrow.name
                        color: theme.text
                        elide: page.titleElide
                        font.pixelSize: theme.px(15)
                        font.weight: theme.phone ? Font.Normal : Font.Medium
                    }
                    Label {
                        width: parent.width
                        text: [lrow.subtitle, lrow.year].filter(s => s).join(" · ")
                        color: theme.textDim
                        elide: Text.ElideRight
                        font.pixelSize: theme.px(12)
                    }
                }
            }
        }
        footer: Item {
            width: rows.width
            height: page.lib.loading ? 56 : 0
            BusyIndicator { anchors.centerIn: parent; running: page.lib.loading && !theme.phone; visible: running }
        }
    }

    AzRail {
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.topMargin: 4 + (page.boxed ? page.frameTop : page.insetTop)
        anchors.bottomMargin: 4 + (page.boxed ? page.frameBottom : page.insetBottom)
        // Centred in the gap right of the art: grid gutter + tile padding
        // (plus the block's frame under the terminal look).
        inset: (page.gutter + 6) / 2 + page.frameSide
        // Letters mean something in name / album-artist order (not dates).
        visible: page.scrubbable && page.lib.scrubbable
        model: page.lib
        view: page.view
        onJumped: row => page.place = row
        reversed: page.lib.sortable && page.lib.sortDescending
    }

    ItemMenu {
        id: itemMenu
        onFavoriteChanged: (id, on) => {
            page.lib.markFavorite(id, on)
            if (page.kind === "favAlbums" && !on)
                page.lib.reload()
        }
    }
}
