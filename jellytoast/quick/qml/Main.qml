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

    // The renderer Qt picked: a GPU one, or Qt Quick's software renderer
    // (QT_QUICK_BACKEND=software, or no usable GPU). Frosted glass and the
    // shader visualizer need a GPU; without one they fall back (solid
    // panes, plain bars) instead of vanishing.
    readonly property bool gpu: GraphicsInfo.api !== GraphicsInfo.Software
    readonly property bool frost: prefs.frosted && gpu

    // ── sections ──
    readonly property var sections: [
        { key: "home", label: qsTr("Home"), icon: "home" },
        { key: "album", label: qsTr("Albums"), icon: "grid", phoneIcon: "album" },
        { key: "artist", label: qsTr("Artists"), icon: "user" },
        { key: "playlist", label: qsTr("Playlists"), icon: "list", phoneIcon: "playlist" },
        { key: "song", label: qsTr("Songs"), icon: "music_note" },
        { key: "genre", label: qsTr("Genres"), icon: "sort", phoneIcon: "genre" },
        { key: "favorite", label: qsTr("Favorites"), icon: "favorite_outline", gap: true },
        { key: "radio", label: qsTr("Radio"), icon: "volume", phoneIcon: "radio" },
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
        nowPlaying.close()
        if (!win.onSearchPage)
            stack.push(searchPage)
        if (theme.terminal && termNav.item)
            termNav.item.focusField()
    }

    // ── on the phone (theme.phone): what its header and bar show ──
    readonly property var page: stack.currentItem
    // Your own places in lowercase; an album's or artist's name as written.
    readonly property string headTitle: {
        var sec = win.sections.find(s => s.key === win.section)
        if (!page)
            return ""
        if (stack.depth > 1 && page.album && page.album.name)
            return page.album.name
        if (stack.depth > 1)
            return page.titleAsWritten === true ? page.title : String(page.title || "").toLowerCase()
        return String(page.title || (sec ? sec.label : "")).toLowerCase()
    }
    // One value: what it's doing, else that you're offline, else how many.
    readonly property string headValue: page && page.loading === true ? qsTr("loading…")
        : prefs.offlineMode && session.signedIn && !(page && page.objectName === "settingsPage") ? qsTr("offline")
        : page && page.headValue ? page.headValue : ""
    function showOptions() {
        optionsSheet.show(page && page.lib ? page.lib : null, page && page.title ? page.title : "")
    }

    // ── the terminal look's chrome (JT_LOOK=terminal) ──
    // The prompt bar's path: section, section/page.
    readonly property string termPath: {
        var sec = win.sections.find(s => s.key === win.section)
        var base = sec ? sec.label.toLowerCase() : win.section
        if (!session.signedIn)
            return ""
        if (nowPlaying.shown)
            return qsTr("now playing")
        if (win.onSearchPage)
            return qsTr("search")
        var cur = stack.currentItem
        // Settings is its own place, wherever it was opened from.
        if (cur && cur.objectName === "settingsPage")
            return qsTr("settings")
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
    onOnSearchPageChanged: if (!onSearchPage && termNav.item) termNav.item.clear()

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

    // The popups open right now, oldest first (each popup base registers
    // itself with BackKey). The Back key closes the newest one.
    property var openPopups: []
    function popupOpened(p) { win.openPopups = win.openPopups.filter(x => x !== p).concat([p]) }
    function popupClosed(p) { win.openPopups = win.openPopups.filter(x => x !== p) }

    // The Back key: what the phone's edge swipe presses (Plasma Mobile's
    // back gesture). The newest popup closes, else win.back(). At the first
    // page it does nothing — on the phone it opens the sidebar, as in its
    // other apps; it never closes the window.
    function backKey() {
        // (Drop any that closed without saying so, or were destroyed.)
        win.openPopups = win.openPopups.filter(p => p && p.opened)
        if (win.openPopups.length > 0) {
            win.openPopups[win.openPopups.length - 1].close()
            return true
        }
        return win.back() || win.openPlaces()
    }
    function openPlaces() {
        if (!theme.phone || !session.signedIn)
            return false
        win.sectionSheet.open()
        return true
    }

    // Esc: popups close on it themselves (closePolicy), and a modal popup
    // blocks this window-wide shortcut while it's up.
    Shortcut {
        sequences: ["Esc"]
        onActivated: win.back() || win.openPlaces()
    }
    // Back is one shortcut for the whole app, and application-wide so a
    // modal popup doesn't block it: two shortcuts on one key are ambiguous to
    // Qt and neither fires (StandardKey.Back already holds the Back key, and
    // it was listed twice here, so the edge swipe did nothing).
    Shortcut {
        context: Qt.ApplicationShortcut
        sequences: ["Back", "Alt+Left"]
        onActivated: win.backKey()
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

        // Terminal look: no top bar — its controls are the bottom bar
        // (TerminalNav, in bottomArea).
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
                            font.pixelSize: theme.px(18)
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
                font.pixelSize: theme.px(18)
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

        PhoneHeader {
            objectName: "phoneHeader"
            width: parent.width
            height: visible ? implicitHeight : 0
            visible: theme.phone
            title: win.headTitle
            value: win.headValue
        }

        Rectangle {
            objectName: "offlineBanner"
            width: parent.width
            height: visible ? 30 : 0
            visible: prefs.offlineMode && session.signedIn && !theme.phone  // the phone: the header's value
            color: "transparent"
            Label {
                anchors.centerIn: parent
                text: qsTr("Offline — showing your downloads")
                color: theme.textDim
                font.pixelSize: theme.px(12)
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
            layer.enabled: win.frost
            objectName: "stack"
            anchors.fill: parent
            z: 0
            readonly property real insetTop: topArea.height
            readonly property real insetBottom: theme.terminal ? bottomArea.height + theme.floatFoot : (mini.visible ? mini.height : 0)
            clip: true
            Component.onCompleted: {
                if (session.signedIn)
                    libraries.refresh()
                win.showSection(player.section)
            }

            pushEnter: Transition {
                ParallelAnimation {
                    NumberAnimation { property: "x"; from: stack.width * 0.3; to: 0; duration: theme.slow; easing.type: Easing.OutCubic }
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

        // Terminal look: the mini block over the bottom bar (back / home,
        // sections, search, options — there's no top bar). The pane under them is the ground the
        // pages scroll beneath (frosted glass when that's on, else solid).
        FrostedPane {
            objectName: "bottomFrost"
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: theme.terminal ? bottomArea.height : 0
            // the layered feel: the bar and the mini card float on their own glass
            visible: theme.terminal && !theme.layered && bottomArea.height > 0
            z: 1
            behind: theme.terminal ? stack : null
            tintOpacity: 0.5
        }
        // Under Now Playing the ground runs on beneath the floating bar (the
        // page's tiles showed there).
        Rectangle {
            visible: theme.layered && nowPlaying.shown
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: bottomArea.height + theme.floatFoot
            z: 1
            color: theme.background
        }
        // A Flow: one under the other, but side by side on a phone that lies
        // sideways, where two bars and the header left the page half its height.
        Flow {
            id: bottomArea
            readonly property bool abreast: theme.phone && win.width > win.height && win.width >= 560
            readonly property bool pair: abreast && termMini.visible && termNav.visible
            readonly property real cellWidth: pair ? Math.floor((width - spacing) / 2) : width
            objectName: "bottomArea"
            z: 2
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            // the layered feel: 10 px in from the sides, 14 over the foot, the card apart from the bar
            anchors.leftMargin: theme.floatInset
            anchors.rightMargin: theme.floatInset
            anchors.bottomMargin: theme.floatFoot
            spacing: theme.phone && theme.layered ? 6 : theme.layered ? 8 : 0
            visible: theme.terminal
            Loader {
                id: termMini
                objectName: "termMini"
                width: bottomArea.cellWidth
                active: theme.terminal && player.hasTrack && !nowPlaying.shown
                visible: active
                height: active ? (bottomArea.pair ? termNav.height : theme.phone ? 56 : 92) : 0
                sourceComponent: theme.phone ? phoneMini : blockMini
                Component { id: phoneMini; PhoneStrip { onOpen: nowPlaying.open() } }
                Component { id: blockMini; TerminalMini { frostBehind: stack; onOpen: nowPlaying.open() } }
            }
            Loader {
                id: termNav
                objectName: "termNav"
                width: bottomArea.cellWidth
                active: theme.terminal && session.signedIn
                visible: active && height > 0
                height: active && item ? item.implicitHeight : 0
                sourceComponent: theme.phone ? phoneNav : blockNav
                Component { id: phoneNav; PhoneBar {
                    objectName: "promptBar"
                    frostBehind: nowPlaying.shown ? null : stack
                    readonly property bool plain: win.page !== null && win.page.barless === true  // settings: nothing to do there
                    canBack: !theme.backSwipe && (stack.depth > 1 || nowPlaying.shown)
                    canMenu: (!theme.backSwipe || bottomArea.abreast) && stack.depth <= 1 && !nowPlaying.shown
                    canSearch: !nowPlaying.shown && !plain
                    canMore: nowPlaying.shown || !plain
                    searching: win.onSearchPage && !nowPlaying.shown
                    actions: nowPlaying.shown ? nowPlaying.barActions : win.page && win.page.barActions ? win.page.barActions : []
                    primary: !nowPlaying.shown && win.page && win.page.barPrimary ? win.page.barPrimary : null
                    onBack: win.back()
                    onNav: win.openPlaces()
                    onSearch: win.openSearch()
                    onEdited: text => win.termSearch(text)
                    onSubmitted: text => win.termSearch(text)
                    onMore: nowPlaying.shown ? nowPlaying.openMore() : win.showOptions()
                } }
                Component { id: blockNav; TerminalNav {
                    objectName: "promptBar"
                    frostBehind: stack
                    section: (win.sections.find(s => s.key === win.section) || { label: win.section }).label.toLowerCase()
                    canBack: stack.depth > 1 || nowPlaying.shown
                    searching: win.onSearchPage
                    onBack: win.back()
                    onHome: win.showSection("home")
                    onNav: { nowPlaying.close(); sectionSheet.open() }
                    onSearch: win.openSearch()
                    onEdited: text => win.termSearch(text)
                    onSubmitted: text => win.termSearch(text)
                    onMore: {
                        if (nowPlaying.shown)
                            nowPlaying.openMore()  // the track's menu
                        else
                            win.showOptions()
                    }
                } }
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
        // (the phone: up to the top, over the header, as its other players)
        readonly property real topGap: theme.terminal && !theme.phone ? topArea.height : 0
        height: theme.terminal ? win.height - topGap - bottomArea.height - theme.floatFoot : win.height
        y: shown ? dragOffset + topGap : win.height
        z: 10
        layer.enabled: win.frost && shown  // its sheets sample it (one quad)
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

    // The section picker ("Albums ⌄"): a menu dropping from the top bar
    // under the terminal look, the bottom sheet under the classic one.
    readonly property var sectionSheet: theme.phone ? sidebar : theme.terminal ? navMenu : classicSectionSheet
    PhoneSidebar {
        id: sidebar
        objectName: theme.phone ? "sectionSheet" : ""
        sections: win.sections
        current: stack.depth > 1 && win.onSearchPage ? "" : win.section
        onPicked: key => { if (key !== win.section || stack.depth > 1 || nowPlaying.shown) win.showSection(key) }
    }
    NavMenu {
        id: navMenu
        objectName: theme.terminal && !theme.phone ? "sectionSheet" : ""
        sections: win.sections
        current: win.section
        onAboutToShow: barTop = termNav.mapToItem(null, 0, 0).y
        // Same as the sheet: the section you're on, from a page under it, goes back to its top.
        onPicked: key => { if (key !== win.section || stack.depth > 1) win.showSection(key) }
    }
    Sheet {
        id: classicSectionSheet
        objectName: theme.terminal ? "" : "sectionSheet"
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
                // Lowercase like desktop's sidebar (the text stays as is).
                font.capitalization: theme.terminal ? Font.AllLowercase : Font.MixedCase
                onClicked: {
                    classicSectionSheet.close()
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
        // Settings lives here now (the bottom bar's `...`); not twice in a row.
        onOpenSettings: if (!(stack.currentItem && stack.currentItem.objectName === "settingsPage")) stack.push(settingsPage)
    }
    CastSheet {
        id: castSheet
        onOpenSettings: { nowPlaying.close(); stack.push(settingsPage) }
    }
    AppDialog {
        id: castFailed
        objectName: "castFailed"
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
        y: theme.phone ? parent.height - bottomArea.height - theme.floatFoot - (theme.layered ? 6 : 0) - height
            : parent.height - (theme.terminal ? bottomArea.height + theme.floatFoot + 8 : 76) - 64
        // The phone: a card over the bar, as wide as it (its DESIGN.md, Toast).
        width: theme.phone ? parent.width - 2 * theme.floatInset : toastLabel.implicitWidth + 32
        height: 40
        // Terminal look: a boxed pane like any other (panel fill, 1 px line);
        // the layered feel: a capsule, floating like the bar.
        radius: theme.phone ? (theme.layered ? theme.radiusLarge / 2 : 0) : theme.terminal && !theme.layered ? 0 : 20
        color: theme.phone ? theme.raised : theme.terminal ? theme.panel : theme.text
        border.width: theme.phone ? theme.outline : theme.terminal ? 1 : 0
        border.color: theme.line
        opacity: 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 180 } }
        Label {
            id: toastLabel
            anchors.centerIn: theme.phone ? undefined : parent
            x: theme.phone ? 12 : 0
            width: theme.phone ? parent.width - 24 : implicitWidth
            height: theme.phone ? parent.height : implicitHeight
            verticalAlignment: Text.AlignVCenter
            elide: theme.phone ? Text.ElideRight : Text.ElideNone
            color: theme.terminal ? theme.text : theme.background
            font.capitalization: theme.terminal ? Font.AllLowercase : Font.MixedCase
            font.pixelSize: theme.px(14)
            font.weight: theme.phone ? Font.Normal : Font.Medium
        }
        Timer { id: toastTimer; interval: theme.phone ? 4000 : 1800; onTriggered: toast.opacity = 0 }
    }
    Connections {
        target: actions
        function onToast(msg) { toast.show(msg) }
    }
}
