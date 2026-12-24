// What's kept offline: progress while downloading, size when done.
// Swipe left to remove; tap to open.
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
    objectName: "downloadsPage"
    property string title: qsTr("Downloads")
    readonly property bool loading: false
    // The row that's open beside the list (sideways, see Main).
    readonly property string openKey: StackView.view ? StackView.view.openKey : ""
    signal openItem(string kind, var item)
    readonly property string headValue: dl.count > 0 ? (dl.storageUsed || String(dl.count)) : ""
    readonly property var barActions: dl.count === 0 ? [] : [
        { name: "termPauseDownloads", icon: dl.paused ? "play" : "pause", text: dl.paused ? qsTr("Resume") : qsTr("Pause"),
          run: () => dl.togglePause() }
    ]

    DownloadsModel { id: dl }
    Component.onCompleted: dl.reload()

    BlockFrame {
        id: frame
        objectName: "downloadsFrame"
        insetTop: page.insetTop
        insetBottom: page.insetBottom
        title: page.title.toLowerCase() + (dl.count > 0 ? " · " + dl.count : "")
    }

    RowLayout {
        id: bar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.topMargin: theme.terminal ? frame.contentTop : page.insetTop
        anchors.leftMargin: 16 + frame.contentSide
        anchors.rightMargin: 8 + frame.contentSide
        height: theme.phone ? 0 : 48
        visible: !theme.phone  // the phone: in its header and bar
        Label {
            Layout.fillWidth: true
            text: dl.count > 0 && dl.storageUsed ? qsTr("%1 on this device").arg(dl.storageUsed) : ""
            color: theme.textDim
            font.pixelSize: theme.px(13)
        }
        PillButton {
            objectName: "pauseDownloads"
            visible: dl.count > 0 && !theme.terminal
            iconName: dl.paused ? "play" : "pause"
            text: dl.paused ? qsTr("Resume") : qsTr("Pause")
            onClicked: dl.togglePause()
        }
        SquareButton {
            objectName: theme.phone ? "" : "termPauseDownloads"
            visible: dl.count > 0 && theme.terminal
            Layout.preferredHeight: 36
            iconName: dl.paused ? "play" : "pause"
            text: dl.paused ? qsTr("resume") : qsTr("pause")
            onClicked: dl.togglePause()
        }
    }

    Label {
        anchors.centerIn: parent
        width: parent.width - 48
        visible: dl.count === 0
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        color: theme.textDim
        text: theme.phone ? qsTr("nothing downloaded yet") : qsTr("Nothing downloaded yet. Long-press an album or playlist and choose Download.")
        font.capitalization: theme.terminal ? Font.AllLowercase : Font.MixedCase
    }

    ListView {
        flickDeceleration: theme.scrollDeceleration
        pressDelay: 100  // a scroll that starts at once never "presses" the item under it
        maximumFlickVelocity: theme.scrollMaxVelocity
        id: list
        objectName: "downloadList"
        anchors.top: theme.phone ? parent.top : bar.bottom
        topMargin: theme.phone ? frame.listTop : 0
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.leftMargin: frame.contentSide
        anchors.rightMargin: frame.contentSide
        anchors.bottomMargin: frame.contentBottom
        bottomMargin: frame.listBottom
        clip: true
        model: dl
        boundsBehavior: Flickable.DragAndOvershootBounds
        delegate: SwipeDelegate {
            id: drow
            required property int index
            required property string name
            required property string subtitle
            required property string kind
            required property string itemId
            required property string state
            required property real progress
            required property string size
            required property string cover
            width: list.width
            height: 68
            padding: 0
            leftPadding: theme.phone ? theme.listInset : 12
            rightPadding: theme.phone ? theme.listInset : 16
            focusPolicy: Qt.NoFocus
            hoverEnabled: false
            background: Rectangle {
                color: theme.background  // the ground: blocks have no fill under the look
                Rectangle { anchors.fill: parent; color: theme.phone ? theme.raised : theme.text; opacity: drow.pressed || page.openKey === drow.kind + ":" + drow.itemId ? (theme.phone ? 1 : 0.08) : 0 }
            }
            onClicked: if (drow.kind !== "track") page.openItem(drow.kind, dl.get(drow.index))
            swipe.right: Rectangle {
                width: parent.width; height: parent.height
                color: theme.danger
                Label {
                    anchors.right: parent.right; anchors.rightMargin: 20
                    anchors.verticalCenter: parent.verticalCenter
                    text: qsTr("Remove download"); color: theme.onDanger; font.pixelSize: theme.px(14); font.weight: Font.DemiBold
                }
            }
            swipe.onCompleted: dl.remove(drow.index)
            RowRule { visible: theme.phone }
            contentItem: RowLayout {
                spacing: 12
                Cover {
                    Layout.preferredWidth: 48; Layout.preferredHeight: 48
                    radius: drow.kind === "artist" ? 24 : 6
                    glyph: drow.kind === "artist" ? "user" : "music_note"
                    pixels: 144
                    source: drow.cover
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 3
                    Label {
                        Layout.fillWidth: true
                        text: drow.name
                        color: theme.text
                        elide: Text.ElideRight
                        font.pixelSize: theme.px(15)
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: drow.state === "complete" || drow.state === "failed"
                        text: drow.state === "failed" ? qsTr("Download failed — will retry")
                                                      : [drow.subtitle, drow.size].filter(s => s).join(" · ")
                        color: drow.state === "failed" ? theme.danger : theme.textDim
                        elide: Text.ElideRight
                        font.pixelSize: theme.px(12)
                    }
                    Rectangle {  // progress while it downloads
                        Layout.fillWidth: true
                        Layout.preferredHeight: 4
                        visible: !theme.terminal && (drow.state === "pending" || drow.state === "downloading")
                        radius: 2
                        color: theme.groove
                        Rectangle {
                            width: parent.width * Math.max(0.02, drow.progress)
                            height: parent.height
                            radius: 2
                            color: theme.accent
                            Behavior on width { NumberAnimation { duration: 200 } }
                        }
                    }
                    BlockMeter {  // the same, as blocks, under the terminal look
                        Layout.fillWidth: true
                        Layout.preferredHeight: theme.phone ? 12 : 6
                        visible: theme.terminal && (drow.state === "pending" || drow.state === "downloading")
                        segments: 24
                        value: Math.max(0.02, drow.progress)
                    }
                }
                Icon {
                    visible: drow.state === "complete"
                    name: "download"
                    phoneName: "downloaded"
                    tint: theme.accent
                    size: 18
                }
            }
        }
    }
}
