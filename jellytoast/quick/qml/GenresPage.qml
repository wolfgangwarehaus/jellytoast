// Genres, A–Z. Tap one for its albums.
import QtQuick
import QtQuick.Controls
import Jellytoast

Item {
    // The top bar and mini player float over the page as frosted glass, so
    // content scrolls under them; these keep it clear at rest (see Main).
    readonly property real insetTop: StackView.view ? StackView.view.insetTop : 0
    readonly property real insetBottom: StackView.view ? StackView.view.insetBottom : 0
    id: page
    property string title: qsTr("Genres")
    readonly property bool loading: lib.loading
    // The row that's open beside the list (sideways, see Main).
    readonly property string openKey: StackView.view ? StackView.view.openKey : ""
    signal openItem(string kind, var item)
    readonly property string headValue: lib.complete && lib.count > 0 ? String(lib.count) : ""  // part of a list is no count
    LibraryModel { id: lib; kind: "genre" }
    Component.onCompleted: if (session.signedIn) lib.reload()

    BlockFrame {
        id: frame
        objectName: "genresFrame"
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
        objectName: "genreList"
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
        delegate: ItemDelegate {
            id: gRow
            required property string itemId
            required property string name
            width: list.width
            height: theme.phone ? 48 : 56
            leftPadding: theme.phone ? theme.listInset : 12
            rightPadding: leftPadding
            focusPolicy: Qt.NoFocus
            hoverEnabled: false
            background: Rectangle { color: theme.phone ? theme.raised : theme.text; opacity: gRow.pressed || page.openKey === "genre:" + gRow.itemId ? (theme.phone ? 1 : 0.08) : 0 }
            contentItem: Label {
                leftPadding: theme.phone ? 0 : 8
                text: theme.terminal && !theme.phone ? "▸ " + gRow.name : gRow.name
                color: theme.text
                font.pixelSize: theme.px(16)
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
            }
            onClicked: page.openItem("genre", { kind: "genre", id: gRow.itemId, name: gRow.name })
            onPressAndHold: menu.show({ kind: "genre", id: gRow.itemId, name: gRow.name }, gRow, width / 2, height / 2)
            RowRule {}
        }
        footer: Item {
            width: list.width
            height: lib.loading ? 56 : 0
            BusyIndicator { anchors.centerIn: parent; running: lib.loading && !theme.phone; visible: running }
        }
    }
    ItemMenu { id: menu }
}
