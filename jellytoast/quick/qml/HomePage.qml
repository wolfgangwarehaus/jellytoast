// Home: shuffle everything, then rails of albums — recently added,
// recently played, most played, favourites, and a random pick.
import QtQuick
import QtQuick.Controls
import Jellytoast

Item {
    // The top bar and mini player float over the page as frosted glass, so
    // content scrolls under them; these keep it clear at rest (see Main).
    readonly property real insetTop: StackView.view ? StackView.view.insetTop : 0
    readonly property real insetBottom: StackView.view ? StackView.view.insetBottom : 0
    id: page
    objectName: "homePage"
    property string title: qsTr("Home")
    readonly property bool loading: false
    // The album that's open beside the list (sideways, see Main).
    readonly property string openKey: StackView.view ? StackView.view.openKey : ""
    signal openItem(string kind, var item)
    // What the rails' edge fades blend into: the page's ground (blocks have
    // no fill of their own under the terminal look).
    readonly property color railFill: theme.background

    // Terminal look: Home is one block joined to the chrome, its rails
    // named by quiet lowercase labels — like the desktop's Home.
    BlockFrame {
        id: frame
        objectName: "homeFrame"
        insetTop: page.insetTop
        insetBottom: page.insetBottom
        title: qsTr("home")
    }

    // Couldn't reach the server: every rail failed and none has anything
    // to show (each keeps retrying on its own too).
    property int failedRails: 0
    signal retryRails()
    LoadError { failed: page.failedRails >= 5; onRetry: page.retryRails() }

    Flickable {
        id: flick
        anchors.fill: parent
        anchors.topMargin: frame.contentTop
        anchors.bottomMargin: frame.contentBottom
        anchors.leftMargin: frame.contentSide
        anchors.rightMargin: frame.contentSide
        contentHeight: frame.boxed ? col.implicitHeight + 12
                                      : page.insetTop + col.implicitHeight + 24 + page.insetBottom
        boundsBehavior: Flickable.DragAndOvershootBounds
        maximumFlickVelocity: theme.scrollMaxVelocity
        flickDeceleration: theme.scrollDeceleration
        pressDelay: 100  // a scroll that starts at once never "presses" the item under it
        clip: true

        Column {
            id: col
            y: frame.boxed ? 0 : page.insetTop
            width: flick.width
            spacing: theme.terminal ? 4 : 8
            topPadding: 4

            // (Shuffle my library lives in the ⋮ menu — "Shuffle all".)
            Repeater {
                model: [
                    { kind: "latest", label: qsTr("Recently added") },
                    { kind: "recent", label: qsTr("Recently played") },
                    { kind: "frequent", label: qsTr("Most played") },
                    { kind: "favAlbums", label: qsTr("Favorites") },
                    { kind: "random", label: qsTr("Something different") }
                ]
                delegate: Item {
                    id: railBox
                    objectName: "rail_box_" + modelData.kind
                    required property var modelData
                    width: col.width
                    // (Not `rail.visible`: a child's visible reads false
                    // while its parent is hidden, so that never comes back.)
                    // Nor the height by our own: hidden under an album the page
                    // folded up, and Home came back scrolled to its top.
                    // `lib` is torn down first on quit: guard the read.
                    readonly property bool filled: lib ? (lib.count > 0 || lib.loading) : false
                    visible: filled
                    height: filled ? rail.implicitHeight : 0
                Column {
                    id: rail
                    readonly property var modelData: railBox.modelData
                    width: parent.width
                    spacing: 6
                    topPadding: 0
                    bottomPadding: theme.terminal ? 6 : 0
                    LibraryModel { id: lib; kind: rail.modelData.kind }
                    Component.onCompleted: lib.reload()
                    // The page's error state: every rail failed to load.
                    readonly property bool failed: lib.error && lib.count === 0
                    onFailedChanged: page.failedRails += failed ? 1 : -1
                    Component.onDestruction: if (failed) page.failedRails -= 1
                    Connections {
                        target: page
                        function onRetryRails() { if (rail.failed) lib.retry() }
                    }

                    Label {
                        // Lined up with the tiles below it. The terminal look
                        // has no block labels, so the rail names itself here.
                        objectName: "rail_label_" + rail.modelData.kind
                        leftPadding: Math.round(row.centredX)
                        topPadding: 10
                        text: theme.terminal ? rail.modelData.label.toLowerCase() : rail.modelData.label
                        color: theme.terminal ? theme.textDim : theme.text
                        font.pixelSize: theme.terminal ? theme.sizeLabel : theme.px(17)
                        font.weight: theme.terminal ? Font.Normal : Font.DemiBold
                    }
                    ListView {
                        flickDeceleration: theme.scrollDeceleration
                        pressDelay: 100  // a scroll that starts at once never "presses" the item under it
                        maximumFlickVelocity: theme.scrollMaxVelocity
                        id: row
                        objectName: "rail_" + rail.modelData.kind
                        width: parent.width
                        // Whole tiles plus a peek of the neighbours, so the rail
                        // reads as scrollable (august, 2026-10-27): `cols` tiles
                        // centred, ~a sixth of a tile showing past each side.
                        // The side margins ARE that centred offset, so the first
                        // pair, every swipe and the last pair all sit in the same
                        // place — everything always lines up.
                        readonly property int cols: Math.max(2, Math.floor(width / 175))
                        readonly property real tileW: (width - (cols + 1) * spacing) / (cols + 0.36)
                        readonly property real pitch: tileW + spacing
                        // Where a settled tile starts, mid-rail: the group of
                        // `cols` tiles centred in the view.
                        readonly property real centredX: (width - cols * tileW - (cols - 1) * spacing) / 2
                        height: Math.round(tileW) + 50
                        orientation: ListView.Horizontal
                        spacing: 14
                        leftMargin: centredX
                        rightMargin: centredX
                        function settle() {
                            var maxX = Math.max(-leftMargin, contentWidth + rightMargin - width)
                            var i = Math.round((contentX + centredX) / pitch)
                            var target = i <= 0 ? -leftMargin : Math.min(i * pitch - centredX, maxX)
                            if (Math.abs(target - contentX) > 0.5) {
                                snapAnim.to = target
                                snapAnim.restart()
                            }
                        }
                        // Edge vignette: the peeking neighbours fade toward the
                        // page background (75% at the screen edge, so they still
                        // read as "more this way") up to where the whole tiles
                        // start. Parented to the view itself, not
                        // its content, so they stay put while it scrolls.
                        Rectangle {
                            parent: row
                            z: 2
                            anchors.left: parent.left
                            anchors.top: parent.top
                            anchors.bottom: parent.bottom
                            width: Math.round(row.centredX)
                            gradient: Gradient {
                                orientation: Gradient.Horizontal
                                GradientStop { position: 0.0; color: Qt.rgba(railFill.r, railFill.g, railFill.b, 0.75) }
                                GradientStop { position: 1.0; color: "transparent" }
                            }
                        }
                        Rectangle {
                            parent: row
                            z: 2
                            anchors.right: parent.right
                            anchors.top: parent.top
                            anchors.bottom: parent.bottom
                            width: Math.round(row.centredX)
                            gradient: Gradient {
                                orientation: Gradient.Horizontal
                                GradientStop { position: 0.0; color: "transparent" }
                                GradientStop { position: 1.0; color: Qt.rgba(railFill.r, railFill.g, railFill.b, 0.75) }
                            }
                        }
                        onMovementStarted: snapAnim.stop()  // a new grab wins
                        onMovementEnded: settle()
                        NumberAnimation on contentX {
                            id: snapAnim
                            running: false
                            duration: 220
                            easing.type: Easing.OutCubic
                        }
                        clip: true
                        model: lib
                        boundsBehavior: Flickable.DragAndOvershootBounds
                        delegate: Item {
                            id: tile
                            required property int index
                            required property string itemId
                            required property string name
                            required property string subtitle
                            required property string year
                            required property string cover
                            width: row.tileW
                            height: row.height
                            function info() {
                                return { kind: "album", id: tile.itemId, name: tile.name, artist: tile.subtitle,
                                         year: tile.year, cover: tile.cover }
                            }
                            Rectangle {  // the one that's open
                                visible: page.openKey === "album:" + tile.itemId
                                anchors.fill: parent
                                anchors.margins: -5
                                anchors.bottomMargin: 2
                                radius: theme.radiusControl
                                color: theme.raised
                            }
                            Column {
                                anchors.fill: parent
                                spacing: 4
                                scale: tap.pressed ? 0.97 : 1
                                Behavior on scale { NumberAnimation { duration: 90 } }
                                Cover {
                                    width: row.tileW; height: row.tileW; source: tile.cover
                                    pixels: row.tileW > 140 ? 400 : 320
                                }
                                Label {
                                    width: parent.width
                                    horizontalAlignment: theme.terminal ? Text.AlignHCenter : Text.AlignLeft
                                    text: tile.name
                                    color: theme.text
                                    elide: Text.ElideRight
                                    font.pixelSize: theme.px(13)
                                    font.weight: theme.phone ? Font.Normal : Font.Medium
                                }
                                Label {
                                    width: parent.width
                                    horizontalAlignment: theme.terminal ? Text.AlignHCenter : Text.AlignLeft
                                    text: tile.subtitle
                                    color: theme.textDim
                                    elide: Text.ElideRight
                                    font.pixelSize: theme.px(12)
                                }
                            }
                            TapHandler {
                                id: tap
                                onTapped: page.openItem("album", tile.info())
                                onLongPressed: menu.show(Object.assign(tile.info(), { favorite: lib.get(tile.index).favorite }),
                                                         tile, point.position.x, point.position.y)
                            }
                        }
                    }
                }  // rail
                }  // railBox
            }
        }
    }
    ItemMenu { id: menu }
}
