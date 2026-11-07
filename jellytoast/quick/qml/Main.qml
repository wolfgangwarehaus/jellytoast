// jellytoast — Qt Quick phone front end (see dev/QT_QUICK_PLAN.md).
// Context properties from jellytoast/quick: `albums` (LibraryModel),
// `player` (PlayerController), `queue` (QueueModel), `lyrics` (LyricsModel),
// `actions` (Actions), `theme` (Theme), `session` (Session).
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: win
    // What a bottom sheet's frosted glass samples (sheets live in the
    // overlay, outside this file's ids): Now Playing while it's up, else
    // the page stack. Both render as a layer while frost is on — see stack.
    readonly property Item frostBehind: nowPlaying.shown ? nowPlaying : stack
    width: 402
    height: 740
    visible: true
    title: "jellytoast"
    color: theme.background
    palette.buttonText: theme.text
    palette.windowText: theme.text
    palette.text: theme.text
    palette.window: theme.surface
    palette.base: theme.surface
    palette.light: theme.surface
    palette.mid: theme.textFaint
    palette.highlight: theme.accent
    palette.highlightedText: theme.onAccent

    // ── sections ──
    readonly property var sections: [
        { key: "home", label: qsTr("Home"), icon: "home" },
        { key: "album", label: qsTr("Albums"), icon: "grid" },
        { key: "artist", label: qsTr("Artists"), icon: "user" },
        { key: "playlist", label: qsTr("Playlists"), icon: "list" },
        { key: "song", label: qsTr("Songs"), icon: "music_note" },
        { key: "genre", label: qsTr("Genres"), icon: "sort" },
        { key: "favorite", label: qsTr("Favorites"), icon: "favorite_outline" },
        { key: "radio", label: qsTr("Radio"), icon: "volume" },
        { key: "download", label: qsTr("Downloads"), icon: "download" }
    ]
    property string section: "album"

    function showSection(key) {
        nowPlaying.close()
        if (!session.signedIn) {
            stack.replace(null, signInPage, {}, StackView.Immediate)
            return
        }
        section = key
        player.section = key
        var page
        if (key === "home")
            page = homePage
        else if (key === "radio")
            page = radioPage
        else if (key === "download")
            page = downloadsPage
        else if (key === "song")
            page = songsPage
        else if (key === "genre")
            page = genresPage
        else
            page = gridPage
        var props = ["song", "genre", "download", "home", "radio"].indexOf(key) >= 0 ? {}
            : { kind: key === "favorite" ? "favAlbums" : key, title: sections.find(s => s.key === key).label,
                source: key === "album" ? albums : null }
        stack.replace(null, page, props, StackView.Immediate)
    }

    // Where tapping an item goes: albums / playlists → track list,
    // artists → their albums, genres → their albums.
    function openItem(kind, item) {
        if (kind === "album" || kind === "playlist")
            // Search rows call the artist `subtitle` — the album page reads
            // `artist` (opened from search it showed no artist).
            stack.push(albumPage, { album: Object.assign({ kind: kind, artist: item.subtitle || "" }, item) })
        else if (kind === "artist")
            stack.push(gridPage, { kind: "artistAlbums", parentId: item.id, title: item.name,
                                   cover: item.cover || "" })
        else if (kind === "genre")
            stack.push(gridPage, { kind: "genreAlbums", parentId: item.id, title: item.name })
        else if (kind === "likedSongs")
            stack.push(songsPage, { kind: "favSongs", title: qsTr("Liked songs") })
    }

    readonly property bool onSearchPage: stack.currentItem ? stack.currentItem.objectName === "searchPage" : false

    function openSearch() {
        if (!win.onSearchPage)
            stack.push(searchPage)
        if (theme.terminal && termTop.item)
            termTop.item.focusField()
    }

    // ── the terminal look's chrome (JT_LOOK=terminal) ──
    // The prompt bar's path: ~/section, ~/section/page.
    readonly property string termPath: {
        var sec = win.sections.find(s => s.key === win.section)
        var base = "~/" + (sec ? sec.label.toLowerCase() : win.section)
        if (!session.signedIn)
            return "~"
        if (nowPlaying.shown)
            return "~/" + qsTr("now playing")
        if (win.onSearchPage)
            return "~/" + qsTr("search")
        var cur = stack.currentItem
        // Settings is its own place, wherever it was opened from.
        if (cur && cur.objectName === "settingsPage")
            return "~/" + qsTr("settings")
        // Album / playlist pages carry their name on `album`, not `title`.
        var leaf = cur ? (cur.title || (cur.album && cur.album.name) || "") : ""
        if (stack.depth > 1 && leaf)
            return base + "/" + String(leaf).toLowerCase()
        return base
    }
    function termSearch(text) {
        if (text !== "" && !win.onSearchPage)
            stack.push(searchPage)
        if (win.onSearchPage)
            stack.currentItem.query = text
    }
    // Leaving the search page empties the prompt, so the query doesn't
    // linger over Now Playing or the next page.
    onOnSearchPageChanged: if (!onSearchPage && termTop.item) termTop.item.clear()

    // Back: Now Playing first, then the page stack. (Esc / Back key / button / edge swipe.)
    function back() {
        if (nowPlaying.shown) {
            // Terminal look: there's no cover surface to fall back to.
            if (nowPlaying.surface !== "cover" && !theme.terminal)
                nowPlaying.surface = "cover"
            else
                nowPlaying.close()
            return true
        }
        if (stack.depth > 1) {
            stack.pop()
            return true
        }
        return false
    }

    Shortcut {
        sequences: [StandardKey.Back, "Esc", "Back"]
        onActivated: win.back()
    }
    Connections {
        target: session
        function onSignedInNow() {
            libraries.refresh()
            albums.reload()
            win.showSection(player.section)
        }
        function onSignedOutNow() { win.showSection(win.section) }
    }

    Shortcut {
        sequences: [StandardKey.Find]
        onActivated: win.openSearch()
    }

    // The pages fill the window; the top bar and mini player float over
    // them as frosted glass, and pages scroll underneath (insetTop /
    // insetBottom keep their content clear at rest).
    Item {
        anchors.fill: parent

        FrostedPane {
            objectName: "topFrost"
            anchors.fill: topArea
            z: 1
            behind: stack
            tintOpacity: 0.5
        }
        Column {
            id: topArea
            z: 2
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right

        // Terminal look: the prompt bar stands in for the top bar.
        Loader {
            id: termTop
            objectName: "termTop"
            width: parent.width
            active: theme.terminal
            visible: active
            height: active ? 56 : 0
            sourceComponent: PromptBar {
                    objectName: "promptBar"
                    anchors.fill: parent
                    anchors.margins: 6
                    anchors.leftMargin: 10
                    anchors.rightMargin: 10
                    path: win.termPath
                    onEdited: text => win.termSearch(text)
                    onSubmitted: text => win.termSearch(text)
                    leading: [
                        IconButton {
                            objectName: "termBack"
                            visible: stack.depth > 1 || nowPlaying.shown
                            width: visible ? 40 : 0
                            implicitHeight: 40
                            iconName: "back"
                            iconSize: 18
                            tint: theme.textDim
                            onClicked: win.back()
                        }
                    ]
                    IconButton {
                        objectName: "termMore"
                        implicitWidth: 40
                        implicitHeight: 40
                        iconName: "more_vert"
                        iconSize: 18
                        tint: theme.textDim
                        visible: session.signedIn
                        readonly property var lib: stack.currentItem && stack.currentItem.lib ? stack.currentItem.lib : null
                        onClicked: {
                            if (nowPlaying.shown)
                                nowPlaying.openMore()  // the track's menu
                            else
                                optionsSheet.show(lib, stack.currentItem && stack.currentItem.title ? stack.currentItem.title : "")
                        }
                    }
            }
        }

        Item {
            id: topBar
            objectName: "topBar"
            width: parent.width
            height: theme.terminal ? 0 : 52
            visible: !theme.terminal
            readonly property bool root: stack.depth <= 1
            // Takes touches on the bar's empty parts, so they don't reach
            // the rows scrolled underneath it (the buttons above still win).
            TapHandler { gesturePolicy: TapHandler.WithinBounds }

            IconButton {
                objectName: "backButton"
                anchors.left: parent.left
                anchors.leftMargin: 4
                anchors.verticalCenter: parent.verticalCenter
                iconName: "back"
                visible: !topBar.root
                onClicked: win.back()
            }
            // Root: the section title is the section picker.
            AbstractButton {
                id: sectionButton
                objectName: "sectionButton"
                anchors.centerIn: parent
                visible: topBar.root && session.signedIn
                focusPolicy: Qt.NoFocus
                hoverEnabled: false
                implicitWidth: sectionRow.implicitWidth + 24
                implicitHeight: 44
                onClicked: sectionSheet.open()
                background: Rectangle { radius: 22; color: theme.text; opacity: sectionButton.pressed ? 0.1 : 0 }
                contentItem: Item {
                    Row {
                        id: sectionRow
                        anchors.centerIn: parent
                        spacing: 6
                        Label {
                            text: stack.currentItem ? stack.currentItem.title : ""
                            color: theme.text
                            font.pixelSize: 18
                            font.weight: Font.DemiBold
                        }
                        Icon {
                            anchors.verticalCenter: parent.verticalCenter
                            name: "chevron_down"
                            tint: theme.textDim
                            size: 18
                        }
                    }
                }
            }
            Label {
                anchors.centerIn: parent
                width: parent.width - 120
                visible: !topBar.root || !session.signedIn
                horizontalAlignment: Text.AlignHCenter
                text: stack.currentItem ? stack.currentItem.title : ""
                color: theme.text
                elide: Text.ElideRight
                font.pixelSize: 18
                font.weight: Font.DemiBold
            }
            IconButton {
                id: moreButton
                objectName: "moreButton"
                // The page on screen's library model, if it has one.
                readonly property var lib: stack.currentItem && stack.currentItem.lib ? stack.currentItem.lib : null
                readonly property bool albumGrid: lib !== null && lib.sortable
                anchors.right: searchButton.left
                anchors.verticalCenter: parent.verticalCenter
                iconName: "more_vert"
                visible: session.signedIn
                onClicked: optionsSheet.show(lib, stack.currentItem && stack.currentItem.title ? stack.currentItem.title : "")
            }
            IconButton {
                id: searchButton
                objectName: "searchButton"
                anchors.right: parent.right
                anchors.rightMargin: 4
                anchors.verticalCenter: parent.verticalCenter
                iconName: "search"
                visible: session.signedIn && !(stack.currentItem
                         && ["searchPage", "settingsPage"].indexOf(stack.currentItem.objectName) >= 0)
                onClicked: win.openSearch()
            }
        }

        Rectangle {
            objectName: "offlineBanner"
            width: parent.width
            height: visible ? 30 : 0
            visible: prefs.offlineMode && session.signedIn
            color: "transparent"
            Label {
                anchors.centerIn: parent
                text: qsTr("Offline — showing your downloads")
                color: theme.textDim
                font.pixelSize: 12
            }
        }

        }  // topArea

        StackView {
            id: stack
            // A layer while frost is on: the frosted panes (top bar, mini
            // player, sheets) each capture the page every frame, and a
            // layered item renders as ONE textured quad instead of the
            // whole page tree — on the 6T the per-pane traversal doubled
            // the app's CPU while scrolling. The layer itself costs a
            // render-to-texture pass the GPU has room for.
            layer.enabled: prefs.frosted
            objectName: "stack"
            anchors.fill: parent
            z: 0
            readonly property real insetTop: topArea.height
            readonly property real insetBottom: theme.terminal ? bottomArea.height + 12 : (mini.visible ? mini.height : 0)
            clip: true
            Component.onCompleted: {
                if (session.signedIn)
                    libraries.refresh()
                win.showSection(player.section)
            }

            pushEnter: Transition {
                ParallelAnimation {
                    NumberAnimation { property: "x"; from: stack.width * 0.3; to: 0; duration: 220; easing.type: Easing.OutCubic }
                    NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 160 }
                }
            }
            pushExit: Transition {
                NumberAnimation { property: "opacity"; from: 1; to: 0; duration: 160 }
            }
            popEnter: Transition {
                NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 160 }
            }
            popExit: Transition {
                ParallelAnimation {
                    NumberAnimation { property: "x"; from: 0; to: stack.width * 0.3; duration: 200; easing.type: Easing.InCubic }
                    NumberAnimation { property: "opacity"; from: 1; to: 0; duration: 200 }
                }
            }

            // Back gesture: drag in from the left edge.
            Item {
                id: edge
                objectName: "edgeSwipe"
                z: 100
                width: 16
                height: parent.height
                visible: stack.depth > 1
                DragHandler {
                    target: null
                    yAxis.enabled: false
                    onActiveChanged: if (!active && centroid.position.x - centroid.pressPosition.x > 80) win.back()
                }
            }
        }

        MiniPlayer {
            id: mini
            z: 2
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            visible: !theme.terminal && player.hasTrack
            frostBehind: stack
            onOpen: nowPlaying.open()
            onOpenCast: castSheet.open()
        }

        // Terminal look: the mini block and the tab strip run the app from
        // the bottom (PLAN.md §1.4). The pane under them is the ground the
        // pages scroll beneath (frosted glass when that's on, else solid).
        FrostedPane {
            objectName: "bottomFrost"
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: theme.terminal ? bottomArea.height + 12 : 0
            visible: theme.terminal
            z: 1
            behind: theme.terminal ? stack : null
            tintOpacity: 0.5
        }
        Column {
            id: bottomArea
            objectName: "bottomArea"
            z: 2
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: theme.terminal ? 8 : 0
            anchors.bottomMargin: theme.terminal ? 6 : 0
            visible: theme.terminal
            spacing: 6
            Loader {
                objectName: "termMini"
                width: parent.width
                active: theme.terminal && player.hasTrack && !nowPlaying.shown
                visible: active
                height: active ? 66 : 0
                sourceComponent: TerminalMini { onOpen: nowPlaying.open() }
            }
            Loader {
                objectName: "termTabs"
                width: parent.width
                active: theme.terminal && session.signedIn
                visible: active
                height: active ? 44 : 0
                sourceComponent: TerminalTabs {
                    section: win.section
                    sectionLabel: { var s = win.sections.find(x => x.key === win.section); return s ? s.label.toLowerCase() : "" }
                    searching: win.onSearchPage
                    playingShown: nowPlaying.shown
                    offline: prefs.offlineMode
                    onHome: { nowPlaying.close(); win.showSection("home") }
                    onLibrary: { nowPlaying.close(); sectionSheet.open() }
                    onPlaying: nowPlaying.shown ? nowPlaying.close() : nowPlaying.open()
                    onSearch: { nowPlaying.close(); win.openSearch() }
                    onMore: {
                        var lib = stack.currentItem && stack.currentItem.lib ? stack.currentItem.lib : null
                        optionsSheet.show(lib, stack.currentItem && stack.currentItem.title ? stack.currentItem.title : "")
                    }
                }
            }
        }
    }

    Component {
        id: gridPage
        LibraryGridPage { onOpenItem: (kind, item) => win.openItem(kind, item) }
    }
    Component {
        id: songsPage
        SongsPage { }
    }
    Component {
        id: genresPage
        GenresPage { onOpenItem: (kind, item) => win.openItem(kind, item) }
    }
    Component {
        id: albumPage
        AlbumPage { onOpenItem: (kind, item) => win.openItem(kind, item) }
    }
    Component {
        id: radioPage
        RadioPage { }
    }
    Component {
        id: homePage
        HomePage { onOpenItem: (kind, item) => win.openItem(kind, item) }
    }
    Component {
        id: downloadsPage
        DownloadsPage { onOpenItem: (kind, item) => win.openItem(kind, item) }
    }
    Component {
        id: settingsPage
        SettingsPage { }
    }
    Component {
        id: signInPage
        SignInPage { }
    }
    Component {
        id: searchPage
        SearchPage {
            objectName: "searchPage"
            onOpenItem: (kind, item) => win.openItem(kind, item)
        }
    }

    NowPlaying {
        id: nowPlaying
        width: win.width
        // Terminal look: Now Playing lives between the prompt bar and the
        // tab strip (both stay, the mini block hides), like the mock.
        height: theme.terminal ? win.height - topArea.height - bottomArea.height - 6 : win.height
        y: shown ? dragOffset + (theme.terminal ? topArea.height : 0) : win.height
        z: 10
        layer.enabled: prefs.frosted && shown  // its sheets sample it (one quad)
        onOpenCast: castSheet.open()
        onGoToArtist: artist => {
            var cur = stack.currentItem
            if (!(cur && cur.kind === "artistAlbums" && cur.parentId === artist.id))
                win.openItem("artist", artist)
        }
        onGoToAlbum: album => {
            var cur = stack.currentItem
            if (!(cur && cur.album && cur.album.id === album.id))
                win.openItem("album", album)
        }
    }

    // The section picker ("Albums ⌄").
    Sheet {
        id: sectionSheet
        objectName: "sectionSheet"
        SheetHeading { text: qsTr("BROWSE") }
        Repeater {
            model: win.sections
            SheetRow {
                id: srow
                required property var modelData
                objectName: "section_" + modelData.key
                readonly property bool current: win.section === modelData.key
                iconName: modelData.icon
                text: modelData.label
                tint: current ? theme.accent : theme.text
                onClicked: {
                    sectionSheet.close()
                    if (!current || stack.depth > 1)
                        win.showSection(modelData.key)
                }
                Icon {
                    anchors.right: parent.right
                    anchors.rightMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    visible: srow.current
                    name: "check"
                    tint: theme.accent
                    size: 20
                }
            }
        }
    }

    AddToPlaylistSheet { id: addToPlaylistSheet }
    PlaylistDialogs {
        id: playlistDialogs
        // Deleting the playlist you're looking at: leave its page.
        onDeleted: id => {
            var cur = stack.currentItem
            if (cur && cur.album && cur.album.id === id && stack.depth > 1)
                stack.pop()
        }
    }
    Connections {
        target: playlists
        function onToast(msg) { toast.show(msg) }
    }

    OptionsSheet {
        id: optionsSheet
        onOpenSettings: stack.push(settingsPage)
    }
    CastSheet {
        id: castSheet
        onOpenSettings: { nowPlaying.close(); stack.push(settingsPage) }
    }
    Dialog {
        id: castFailed
        objectName: "castFailed"
        anchors.centerIn: parent
        width: Math.min(parent.width - 32, 420)
        modal: true
        title: qsTr("Cast failed")
        standardButtons: Dialog.Ok
        property alias text: castFailedText.text
        Label {
            id: castFailedText
            width: castFailed.availableWidth
            wrapMode: Text.WordWrap
            color: theme.text
            textFormat: Text.PlainText
        }
    }
    Connections {
        target: cast
        function onFailed(msg) { castFailed.text = msg; castFailed.open() }
    }

    // Short confirmations ("Added to queue").
    Rectangle {
        id: toast
        objectName: "toast"
        property alias text: toastLabel.text
        function show(msg) {
            text = msg
            opacity = 1
            toastTimer.restart()
        }
        z: 20
        anchors.horizontalCenter: parent.horizontalCenter
        y: parent.height - (theme.terminal ? bottomArea.height + 8 : 76) - 64
        width: toastLabel.implicitWidth + 32
        height: 40
        radius: 20
        color: theme.text
        opacity: 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 180 } }
        Label {
            id: toastLabel
            anchors.centerIn: parent
            color: theme.background
            font.pixelSize: 14
            font.weight: Font.Medium
        }
        Timer { id: toastTimer; interval: 1800; onTriggered: toast.opacity = 0 }
    }
    Connections {
        target: actions
        function onToast(msg) { toast.show(msg) }
    }
}
