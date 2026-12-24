// Every song, A–Z. Tap plays from that song; swipe left queues it.
import QtQuick
import QtQuick.Controls
import Jellytoast

Item {
    // The top bar and mini player float over the page as frosted glass, so
    // content scrolls under them; these keep it clear at rest (see Main).
    readonly property real insetTop: StackView.view ? StackView.view.insetTop : 0
    readonly property real insetBottom: StackView.view ? StackView.view.insetBottom : 0
    id: page
    property string kind: "song"  // | "favSongs"
    property string title: qsTr("Songs")
    readonly property bool loading: lib.loading
    // Sideways: across the whole width, nothing is opened from it (see Main).
    readonly property bool alone: kind !== "favSongs"
    readonly property string headValue: lib.complete && lib.count > 0 ? String(lib.count) : ""  // part of a list is no count
    LibraryModel { id: lib; kind: page.kind }
    Component.onCompleted: if (session.signedIn) lib.reload()

    BlockFrame {
        id: frame
        objectName: "songsFrame"
        insetTop: page.insetTop
        insetBottom: page.insetBottom
        title: page.title.toLowerCase() + (lib.count > 0 ? " · " + lib.count : "")
    }

    Label {
        objectName: "emptyHint"
        anchors.centerIn: parent
        visible: session.signedIn && !lib.loading && lib.count === 0 && !lib.error
        color: theme.textDim
        text: qsTr("Nothing here yet")
        font.capitalization: theme.terminal ? Font.AllLowercase : Font.MixedCase
    }
    // Couldn't reach the server (it keeps retrying on its own too).
    LoadError { failed: lib.error && lib.count === 0; onRetry: lib.retry() }

    ListView {
        id: list
        objectName: "songList"
        anchors.fill: parent
        anchors.topMargin: frame.contentTop
        anchors.bottomMargin: frame.contentBottom
        anchors.leftMargin: frame.contentSide
        anchors.rightMargin: frame.contentSide
        clip: true
        topMargin: frame.listTop
        bottomMargin: frame.listBottom
        model: session.signedIn ? lib : null
        boundsBehavior: Flickable.DragAndOvershootBounds
        maximumFlickVelocity: theme.scrollMaxVelocity
        flickDeceleration: theme.scrollDeceleration
        pressDelay: 100  // a scroll that starts at once never "presses" the item under it
        reuseItems: true
        cacheBuffer: 600

        delegate: TrackRow {
            required property int index
            required property string itemId
            required property string name
            required subtitle
            required cover
            width: list.width
            trackId: itemId
            title: name
            showCover: true
            onClicked: lib.playFrom(index)
            onQueued: { lib.queueRow(index, "end"); toast.show(qsTr("Added to queue")) }
            onMenuRequested: (x, y) => menu.show({ kind: "track", id: itemId, row: index, name: name, artist: subtitle, cover: cover }, this, x, y)
        }
        footer: Item {
            width: list.width
            height: lib.loading ? 56 : 0
            BusyIndicator { anchors.centerIn: parent; running: lib.loading && !theme.phone; visible: running }
        }
    }
    AzRail {
        visible: page.kind === "song"
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.topMargin: 4 + (frame.boxed ? frame.contentTop : page.insetTop)
        anchors.bottomMargin: 4 + (frame.boxed ? frame.contentBottom : page.insetBottom)
        // Centred in the rows' 16 px right padding (plus the block's frame).
        inset: 8 + frame.contentSide
        model: lib
        view: list
    }
    ItemMenu {
        id: menu
        queueRow: (row, mode) => {
            lib.queueRow(row, mode)
            toast.show(mode === "next" ? qsTr("Playing next") : qsTr("Added to queue"))
        }
    }
}
