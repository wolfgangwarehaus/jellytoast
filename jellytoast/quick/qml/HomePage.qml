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
    signal openItem(string kind, var item)
    // What the rails' edge fades blend into: the block's fill under the
    // terminal look, the page otherwise.
    readonly property color railFill: theme.terminal ? theme.panel : theme.background

    Flickable {
        id: flick
        anchors.fill: parent
        contentHeight: page.insetTop + col.implicitHeight + 24 + page.insetBottom
        boundsBehavior: Flickable.DragAndOvershootBounds
        maximumFlickVelocity: theme.scrollMaxVelocity
        flickDeceleration: theme.scrollDeceleration
        pressDelay: 100  // a scroll that starts at once never "presses" the item under it
        clip: true

        Column {
            id: col
            y: page.insetTop
            width: flick.width
            spacing: 8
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
                // Terminal look: each rail is a block (the heading sits inside it). The block is a
                // sibling of the rail's column, not a child: a child anchored
                // to the column it sizes is a loop (Home came up blank).
                delegate: Item {
                    id: railBox
                    required property var modelData
                    x: theme.terminal ? 8 : 0
                    width: col.width - (theme.terminal ? 16 : 0)
                    // (Not `rail.visible`: a child's visible reads false
                    // while its parent is hidden, so that never comes back.)
                    visible: lib.count > 0 || lib.loading
                    height: visible ? rail.implicitHeight : 0
                    Panel {
                        objectName: "rail_panel_" + railBox.modelData.kind
                        visible: theme.terminal
                        anchors.fill: parent
                        z: -1
                        title: railBox.modelData.label.toLowerCase()
                    }
                Column {
                    id: rail
                    readonly property var modelData: railBox.modelData
                    // Inside the block's 1 px line, so the rail never paints over it.
                    x: theme.terminal ? 1 : 0
                    width: parent.width - (theme.terminal ? 2 : 0)
                    spacing: 6
                    topPadding: 0
                    bottomPadding: theme.terminal ? 10 : 0
                    LibraryModel { id: lib; kind: rail.modelData.kind }
                    Component.onCompleted: lib.reload()

                    Label {
                        // Lined up with the tiles below it. The terminal look
                        // has no block labels, so the rail names itself here.
                        leftPadding: Math.round(row.centredX)
                        topPadding: 10
                        text: theme.terminal ? rail.modelData.label.toLowerCase() : rail.modelData.label
                        color: theme.terminal ? theme.textDim : theme.text
                        font.pixelSize: theme.terminal ? theme.sizeLabel : theme.px(17)
                        font.weight: Font.DemiBold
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
                                    text: tile.name
                                    color: theme.text
                                    elide: Text.ElideRight
                                    font.pixelSize: theme.px(13)
                                    font.weight: Font.Medium
                                }
                                Label {
                                    width: parent.width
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
