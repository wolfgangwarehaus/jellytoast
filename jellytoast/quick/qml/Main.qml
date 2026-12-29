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
    // the pages. Both render as a layer while frost is on — see pages.
    readonly property Item frostBehind: nowPlaying.shown ? nowPlaying : pages
    width: 402
    height: 740
    visible: !startHidden // (--background: shown once somebody opens the app)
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

    // ── On the phone, what you open from a section goes in a stack of its own,
    // `aside`: over the list upright, beside it sideways (its DESIGN.md, Layout:
    // two panes). So turning the phone keeps both as they are. The other looks
    // open everything on `stack`. ──
    readonly property bool sideways: theme.phone && width > height && width >= 560
    // Side by side, unless the page in front wants the whole width: `alone`
    // (settings; a list nothing is opened from, like the songs). The list keeps
    // its pane under one that covers it.
    readonly property bool paned: sideways && session.signedIn
        && (!isAlone(stack.currentItem) || aside.depth > 1 || (aside.depth === 1 && !isAlone(aside.currentItem)))
    readonly property bool split: paned && !isAlone(front.currentItem)
    function isAlone(page) { return page ? page.alone === true : false }
    readonly property int paneWidth: Math.round(Math.max(280, Math.min(width * 0.42, 400)))
    readonly property int listWidth: split ? paneWidth : width
    readonly property var front: aside.depth > 0 ? aside : stack  // what Back closes a page of
    readonly property var near: split ? stack : front             // what the window's header and bar belong to
    readonly property bool nearDeep: near === aside || stack.depth > 1
    readonly property bool deep: aside.depth > 0 || stack.depth > 1
    readonly property var page: near.currentItem

    function showSection(key) {
        nowPlaying.close()
        aside.clear(StackView.Immediate)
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
    // `from`: the stack of the page it was tapped on (none: Now Playing).
    function openItem(kind, item, from) {
        if (kind === "album" || kind === "playlist")
            // Search rows call the artist `subtitle` — the album page reads
            // `artist` (opened from search it showed no artist).
            show(albumPage, { album: Object.assign({ kind: kind, artist: item.subtitle || "" }, item) })
        else if (kind === "artist")
            show(gridPage, { kind: "artistAlbums", parentId: item.id, title: item.name,
                             cover: item.cover || "" })
        else if (kind === "genre")
            show(gridPage, { kind: "genreAlbums", parentId: item.id, title: item.name })
        else if (kind === "likedSongs")
            show(songsPage, { kind: "favSongs", title: qsTr("Liked songs") })

        function show(page, props) {
            var key = kind + ":" + (item.id || "")
            if (!theme.phone && aside.depth === 0) {
                stack.push(page, props)
            } else if (aside.depth === 0) {
                aside.show(page, props, win.split ? StackView.Immediate : StackView.PushTransition)
                aside.rootKey = key
            } else if (from !== stack) {
                aside.show(page, props, StackView.PushTransition)
            } else if (key === aside.rootKey) {  // the one that's open: back to its own page
                aside.pop(null, StackView.Immediate)
            } else {  // another from the list: in its place
                aside.replace(null, page, props, StackView.Immediate)
                aside.rootKey = key
            }
        }
    }
    function openSettings() {
        if (win.front.currentItem && win.front.currentItem.objectName === "settingsPage")
            return
        if (theme.phone || aside.depth > 0)
            aside.show(settingsPage, {}, StackView.PushTransition)
        else
            stack.push(settingsPage)
    }

    readonly property bool onSearchPage: page ? page.objectName === "searchPage" : false

    function openSearch() {
        nowPlaying.close()
        if (!win.onSearchPage)
            near.push(searchPage)
        if (theme.terminal && termNav.item)
            termNav.item.focusField()
    }

    // ── on the phone (theme.phone): what its header and bar show ──
    // Your own places in lowercase; an album's or artist's name as written.
    function titleOf(page, opened) {
        var sec = win.sections.find(s => s.key === win.section)
        if (!page)
            return ""
        if (opened && page.album && page.album.name)
            return page.album.name
        if (opened)
            return page.titleAsWritten === true ? page.title : String(page.title || "").toLowerCase()
        return String(page.title || (sec ? sec.label : "")).toLowerCase()
    }
    readonly property string headTitle: titleOf(page, nearDeep)
    // One value: what it's doing, else that you're offline, else how many.
    readonly property string headValue: page && page.loading === true ? qsTr("loading…")
        : prefs.offlineMode && session.signedIn && !(page && page.objectName === "settingsPage") ? qsTr("offline")
        : page && page.headValue ? page.headValue : ""
    function showOptions(page) {
        optionsSheet.viewFixed = win.split && page === stack.currentItem  // a list there, whatever it is upright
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
        var cur = win.page
        // Settings is its own place, wherever it was opened from.
        if (cur && cur.objectName === "settingsPage")
            return qsTr("settings")
        // Album / playlist pages carry their name on `album`, not `title`.
        var leaf = cur ? (cur.title || (cur.album && cur.album.name) || "") : ""
        if (win.nearDeep && leaf)
            return base + "/" + String(leaf).toLowerCase()
        return base
    }
    function termSearch(text) {
        if (text !== "" && !win.onSearchPage)
            near.push(searchPage)
        if (win.onSearchPage)
            win.page.query = text
    }
    // Leaving the search page empties the prompt, so the query doesn't
    // linger over Now Playing or the next page.
    onOnSearchPageChanged: {
        if (!onSearchPage && termNav.item)
            termNav.item.clear()
        else if (theme.phone && termNav.item)
            termNav.item.text = win.page.query  // back on it, from a result or a turn
    }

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
        return closePage()
    }
    // The page in front, if it was opened from another.
    function closePage() {
        if (aside.depth > 1)
            aside.pop()
        else if (aside.depth === 1)
            aside.close()
        else if (stack.depth > 1)
            stack.pop()
        else
            return false
        return true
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
            behind: pages
            tintOpacity: 0.5
        }
        Column {
            id: topArea
            z: 2
            anchors.top: parent.top
            anchors.left: parent.left
            width: win.listWidth

        // Terminal look: no top bar — its controls are the bottom bar
        // (TerminalNav, in bottomArea).
        Item {
            id: topBar
            objectName: "topBar"
            width: parent.width
            height: theme.terminal ? 0 : 52
            visible: !theme.terminal
            readonly property bool root: !win.deep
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
                            text: win.page ? win.page.title : ""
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
                text: win.page ? win.page.title : ""
                color: theme.text
                elide: Text.ElideRight
                font.pixelSize: theme.px(18)
                font.weight: Font.DemiBold
            }
            IconButton {
                id: moreButton
                objectName: "moreButton"
                // The page on screen's library model, if it has one.
                readonly property var lib: win.page && win.page.lib ? win.page.lib : null
                readonly property bool albumGrid: lib !== null && lib.sortable
                anchors.right: searchButton.left
                anchors.verticalCenter: parent.verticalCenter
                iconName: "more_vert"
                visible: session.signedIn
                onClicked: win.showOptions(win.page)
            }
            IconButton {
                id: searchButton
                objectName: "searchButton"
                anchors.right: parent.right
                anchors.rightMargin: 4
                anchors.verticalCenter: parent.verticalCenter
                iconName: "search"
                visible: session.signedIn && !(win.page
                         && ["searchPage", "settingsPage"].indexOf(win.page.objectName) >= 0)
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

        Item {
            id: pages
            objectName: "pages"
            // A layer while frost is on: the frosted panes (top bar, mini
            // player, sheets) each capture the pages every frame, and a
            // layered item renders as ONE textured quad instead of the
            // whole page tree — on the 6T the per-pane traversal doubled
            // the app's CPU while scrolling. The layer itself costs a
            // render-to-texture pass the GPU has room for.
            layer.enabled: win.frost
            anchors.fill: parent
            z: 0

            PageStack {
                id: stack
                objectName: "stack"
                width: win.paned ? win.paneWidth : parent.width
                height: parent.height
                insetTop: topArea.height
                insetBottom: theme.terminal ? bottomArea.height + theme.floatFoot : (mini.visible ? mini.height : 0)
                listPane: win.paned
                openKey: win.paned ? aside.rootKey : ""
                // Under the open item it fades away and rests, like a page in a stack.
                opacity: aside.depth > 0 && !win.split ? 0 : 1
                visible: opacity > 0
                Behavior on opacity { enabled: sliding.running; NumberAnimation { duration: 160 } }
                Component.onCompleted: {
                    if (session.signedIn)
                        libraries.refresh()
                    win.showSection(player.section)
                }
            }

            PageStack {
                id: aside
                objectName: "aside"
                over: true
                property string rootKey: ""  // what was opened from the list, "album:<id>"
                x: win.split ? win.listWidth : 0
                width: parent.width - x
                height: parent.height
                visible: depth > 0 || busy
                insetTop: win.split && itemPane.item ? itemPane.item.insetTop : topArea.height
                insetBottom: win.split && itemPane.item ? itemPane.item.insetBottom : stack.insetBottom
                onDepthChanged: if (depth === 0) rootKey = ""

                // The list fades only as a page opens or closes over it, not as the phone turns.
                Timer { id: sliding; interval: 300 }
                function show(page, props, how) {
                    sliding.restart()
                    aside.push(page, props, how)
                }
                function close() {
                    sliding.restart()
                    aside.clear(win.split ? StackView.Immediate : StackView.PopTransition)
                }
            }

            // Back gesture: drag in from the left edge.
            Item {
                id: edge
                objectName: "edgeSwipe"
                z: 100
                width: 16
                height: parent.height
                visible: win.deep
                DragHandler {
                    target: null
                    yAxis.enabled: false
                    onActiveChanged: if (!active && centroid.position.x - centroid.pressPosition.x > 80) win.back()
                }
            }
        }

        // Sideways: the open item's own header and bar.
        Loader {
            id: itemPane
            z: 2
            active: win.split
            x: win.listWidth
            width: parent.width - x
            height: parent.height
            sourceComponent: ItemPane {
                objectName: "itemPane"
                page: aside.currentItem
                title: win.titleOf(aside.currentItem, true)
                value: !page ? "" : page.loading === true ? qsTr("loading…") : page.headValue || ""
                nothing: {
                    var kinds = { album: qsTr("no album open"), artist: qsTr("no artist open"),
                                  playlist: qsTr("no playlist open"), genre: qsTr("no genre open") }
                    return win.onSearchPage ? qsTr("nothing open") : kinds[win.section] || qsTr("nothing open")
                }
                canBack: !theme.backSwipe
                footShown: !nowPlaying.shown
                frostBehind: pages
                onBack: win.closePage()
                onMore: win.showOptions(aside.currentItem)
                onOpenPlayer: nowPlaying.open()
            }
        }

        MiniPlayer {
            id: mini
            z: 2
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            visible: !theme.terminal && player.hasTrack
            frostBehind: pages
            onOpen: nowPlaying.open()
            onOpenCast: castSheet.open()
        }

        // Terminal look: the mini block over the bottom bar (back / home,
        // sections, search, options — there's no top bar). The pane under them is the ground the
        // pages scroll beneath (frosted glass when that's on, else solid).
        FrostedPane {
            objectName: "bottomFrost"
            anchors.left: parent.left
            anchors.bottom: parent.bottom
            width: bottomArea.width + 2 * theme.floatInset
            height: theme.terminal ? bottomArea.height : 0
            // the layered feel: the bar and the mini card float on their own glass
            visible: theme.terminal && !theme.layered && bottomArea.height > 0
            z: 1
            behind: theme.terminal ? pages : null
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
        // (With an item's pane beside the list, the mini player is over there.)
        Flow {
            id: bottomArea
            readonly property bool pair: win.sideways && termMini.visible && termNav.visible
            readonly property real cellWidth: pair ? Math.floor((width - spacing) / 2) : width
            objectName: "bottomArea"
            z: 2
            anchors.left: parent.left
            anchors.bottom: parent.bottom
            // the layered feel: 10 px in from the sides, 14 over the foot, the card apart from the bar
            anchors.leftMargin: theme.floatInset
            width: (nowPlaying.shown ? win.width : win.listWidth) - 2 * theme.floatInset
            anchors.bottomMargin: theme.floatFoot
            spacing: theme.phone && theme.layered ? 6 : theme.layered ? 8 : 0
            visible: theme.terminal
            Loader {
                id: termMini
                objectName: "termMini"
                width: bottomArea.cellWidth
                active: theme.terminal && player.hasTrack && !nowPlaying.shown && !win.split
                visible: active
                height: active ? (bottomArea.pair ? termNav.height : theme.phone ? 56 : 92) : 0
                sourceComponent: theme.phone ? phoneMini : blockMini
                Component { id: phoneMini; PhoneStrip { onOpen: nowPlaying.open() } }
                Component { id: blockMini; TerminalMini { frostBehind: pages; onOpen: nowPlaying.open() } }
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
                    frostBehind: nowPlaying.shown ? null : pages
                    readonly property bool plain: win.page !== null && win.page.barless === true  // settings: nothing to do there
                    canBack: !theme.backSwipe && (win.nearDeep || nowPlaying.shown)
                    canMenu: (!theme.backSwipe || win.sideways) && !win.nearDeep && !nowPlaying.shown
                    joined: bottomArea.pair
                    canSearch: !nowPlaying.shown && !plain
                    canMore: nowPlaying.shown || !plain
                    searching: win.onSearchPage && !nowPlaying.shown
                    actions: nowPlaying.shown ? nowPlaying.barActions : win.page && win.page.barActions ? win.page.barActions : []
                    primary: !nowPlaying.shown && win.page && win.page.barPrimary ? win.page.barPrimary : null
                    // the list's own page, where the item has its bar beside it
                    onBack: if (win.split && !nowPlaying.shown) stack.pop(); else win.back()
                    onNav: win.openPlaces()
                    onSearch: win.openSearch()
                    onEdited: text => win.termSearch(text)
                    onSubmitted: text => win.termSearch(text)
                    onMore: nowPlaying.shown ? nowPlaying.openMore() : win.showOptions(win.page)
                } }
                Component { id: blockNav; TerminalNav {
                    objectName: "promptBar"
                    frostBehind: pages
                    section: (win.sections.find(s => s.key === win.section) || { label: win.section }).label.toLowerCase()
                    canBack: win.deep || nowPlaying.shown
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
                            win.showOptions(win.page)
                    }
                } }
            }
        }
    }

    Component {
        id: gridPage
        LibraryGridPage { onOpenItem: (kind, item) => win.openItem(kind, item, StackView.view) }
    }
    Component {
        id: songsPage
        SongsPage { }
    }
    Component {
        id: genresPage
        GenresPage { onOpenItem: (kind, item) => win.openItem(kind, item, StackView.view) }
    }
    Component {
        id: albumPage
        AlbumPage { onOpenItem: (kind, item) => win.openItem(kind, item, StackView.view) }
    }
    Component {
        id: radioPage
        RadioPage { }
    }
    Component {
        id: homePage
        HomePage { onOpenItem: (kind, item) => win.openItem(kind, item, StackView.view) }
    }
    Component {
        id: downloadsPage
        DownloadsPage { onOpenItem: (kind, item) => win.openItem(kind, item, StackView.view) }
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
            onOpenItem: (kind, item) => win.openItem(kind, item, StackView.view)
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
            var cur = win.front.currentItem
            if (!(cur && cur.kind === "artistAlbums" && cur.parentId === artist.id))
                win.openItem("artist", artist)
        }
        onGoToAlbum: album => {
            var cur = win.front.currentItem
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
        current: win.nearDeep && win.onSearchPage ? "" : win.section
        onPicked: key => { if (key !== win.section || win.deep || nowPlaying.shown) win.showSection(key) }
    }
    NavMenu {
        id: navMenu
        objectName: theme.terminal && !theme.phone ? "sectionSheet" : ""
        sections: win.sections
        current: win.section
        onAboutToShow: barTop = termNav.mapToItem(null, 0, 0).y
        // Same as the sheet: the section you're on, from a page under it, goes back to its top.
        onPicked: key => { if (key !== win.section || win.deep) win.showSection(key) }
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
                    if (!current || win.deep)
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
            var cur = win.front.currentItem
            if (aside.rootKey === "playlist:" + id)
                aside.close()
            else if (cur && cur.album && cur.album.id === id && win.deep)
                win.closePage()
        }
    }
    Connections {
        target: playlists
        function onToast(msg) { toast.show(msg) }
    }

    OptionsSheet {
        id: optionsSheet
        // Settings lives here now (the bottom bar's `...`); not twice in a row.
        onOpenSettings: win.openSettings()
    }
    CastSheet {
        id: castSheet
        onOpenSettings: { nowPlaying.close(); win.openSettings() }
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
        // a jellytoast:// link (nothing plays; what was open stays under it)
        function onOpenRequested(kind, item) {
            nowPlaying.close()
            var cur = win.front.currentItem
            if (!(cur && ((cur.album && cur.album.id === item.id) || cur.parentId === item.id)))
                win.openItem(kind, item)
        }
        // a launch that plays (--play-on): the full player, once the track is there
        function onPlayerWanted() {
            if (player.hasTrack)
                nowPlaying.open()
            else
                playerSoon.restart()
        }
    }
    Timer { id: playerSoon; interval: 15000 }
    Connections {
        target: player
        enabled: playerSoon.running
        function onChanged() {
            if (player.hasTrack) {
                playerSoon.stop()
                nowPlaying.open()
            }
        }
    }
}
