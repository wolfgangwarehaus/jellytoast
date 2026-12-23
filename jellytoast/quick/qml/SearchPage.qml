// Search as you type: artists, albums, songs.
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
    property string title: qsTr("Search")
    readonly property bool loading: results.loading
    // Sideways: a list, its results open beside it. Over an open item (searched
    // from it upright) it takes the whole width instead.
    readonly property bool alone: StackView.view ? StackView.view.over === true : false
    readonly property string openKey: StackView.view ? StackView.view.openKey : ""
    // The terminal look types in the prompt bar (Main) and hands the query
    // down; the page's own field is hidden there.
    property string query: ""
    onQueryChanged: if (theme.terminal) results.query = query
    signal openItem(string kind, var item)

    SearchModel { id: results }
    // Focus once pushed — StackView focuses the page itself after creation.
    StackView.onActivated: if (!theme.terminal) field.forceActiveFocus()

    TextField {
        id: field
        objectName: "searchField"
        visible: !theme.terminal
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: 12
        anchors.topMargin: 12 + page.insetTop
        height: 48
        placeholderText: qsTr("Artists, albums, songs")
        placeholderTextColor: theme.terminal ? theme.textDim : theme.textFaint
        color: theme.text
        font.pixelSize: theme.px(16)
        leftPadding: 44
        inputMethodHints: Qt.ImhNoPredictiveText
        background: Rectangle { radius: 24; color: theme.surface }
        onTextChanged: results.query = text
        Icon {
            anchors.left: parent.left
            anchors.leftMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            name: "search"
            tint: theme.textDim
            size: 20
        }
    }

    Label {
        anchors.centerIn: parent
        width: Math.min(implicitWidth, parent.width - 48)
        elide: Text.ElideRight
        visible: results.query.trim() !== "" && !results.loading && results.count === 0 && !results.error
        color: theme.textDim
        text: theme.phone ? qsTr("no match for “%1”").arg(results.query.trim()) : qsTr("No matches")
        font.capitalization: theme.terminal ? Font.AllLowercase : Font.MixedCase
    }
    // Before the first keystroke: say what the page is for instead of a
    // blank panel (desktop shows the same hint).
    Label {
        objectName: "searchHint"
        anchors.centerIn: parent
        visible: results.query.trim() === "" && results.count === 0
        color: theme.textDim
        text: theme.terminal ? qsTr("type to search your library").toLowerCase() : qsTr("Type to search your library")
    }
    BusyIndicator {
        anchors.top: list.top
        anchors.topMargin: 16
        anchors.horizontalCenter: parent.horizontalCenter
        running: results.loading && results.count === 0 && !theme.phone
        visible: running
    }

    ListView {
        id: list
        objectName: "searchResults"
        anchors.top: field.visible ? field.bottom : parent.top
        anchors.topMargin: field.visible ? 8 : theme.phone ? 0 : page.insetTop + 8
        topMargin: theme.phone ? page.insetTop + 8 : 0
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        bottomMargin: page.insetBottom
        clip: true
        model: results
        boundsBehavior: Flickable.DragAndOvershootBounds
        maximumFlickVelocity: theme.scrollMaxVelocity
        flickDeceleration: theme.scrollDeceleration
        pressDelay: 100  // a scroll that starts at once never "presses" the item under it
        section.property: "section"
        section.delegate: Label {
            required property string section
            width: list.width
            leftPadding: theme.phone ? theme.listInset : 16
            topPadding: 14
            bottomPadding: 4
            text: section
            color: theme.phone ? theme.textFaint : theme.textDim
            font.capitalization: theme.terminal ? Font.AllLowercase : Font.AllUppercase  // like every other heading
            font.pixelSize: theme.px(12)
            font.weight: theme.phone ? Font.Normal : Font.DemiBold
            font.letterSpacing: theme.phone ? 0 : 1
        }
        onMovingChanged: {
            if (!moving)
                return
            field.focus = false
            // the phone types in its bar: a scroll puts its keyboard away too
            if (theme.phone && Window.activeFocusItem)
                Window.activeFocusItem.focus = false
        }

        delegate: TrackRow {
            required property int index
            required property string kind
            required property string itemId
            required property string name
            required subtitle
            required cover
            width: list.width
            trackId: kind === "track" ? itemId : ""
            coverGlyph: kind === "artist" ? "user" : "music_note"
            roundCover: kind === "artist"
            title: name
            opened: kind !== "track" && page.openKey === kind + ":" + itemId
            showCover: true
            swipe.enabled: kind === "track"
            onClicked: {
                if (kind === "track")
                    results.play(index)
                else
                    page.openItem(kind, results.get(index))
            }
            onQueued: { results.queueRow(index, "end"); toast.show(qsTr("Added to queue")) }
            onMenuRequested: (x, y) => {
                var it = results.get(index)
                if (kind === "track")
                    menu.show({ kind: "track", id: itemId, row: index, name: name, artist: subtitle, cover: cover }, this, x, y)
                else
                    menu.show(it, this, x, y)
            }
        }
    }
    // Couldn't reach the server: say so (not "No matches"); Try again asks
    // for the same query. (After the list: over it, so the tap lands.)
    LoadError { failed: results.error && results.count === 0; onRetry: results.retry() }
    ItemMenu {
        id: menu
        queueRow: (row, mode) => {
            results.queueRow(row, mode)
            toast.show(mode === "next" ? qsTr("Playing next") : qsTr("Added to queue"))
        }
    }
}
