// The places on the phone (its DESIGN.md, Sidebar): a pane from the left over
// the page behind a scrim, built up from the foot — the most used lowest, by
// the thumb. The back swipe on a first page opens it (Main.backKey); it closes
// on a tap outside, back, Escape or a push to the left. The one you are on is
// in the accent, with no fill.
import QtQuick
import QtQuick.Controls
import QtQuick.Effects

Drawer {
    id: side
    property var sections: []  // { key, label, icon, gap }: gap starts a new group
    property string current: ""
    property string heading: "jellytoast"
    signal picked(string key)

    readonly property int paneWidth: Math.round(Math.min((parent ? parent.width : 360) * 0.62, theme.pitch * 6.5))
    parent: Overlay.overlay
    edge: Qt.LeftEdge
    dragMargin: 0  // the edge swipe is the phone's (it comes as the Back key)
    modal: true
    focus: true
    width: paneWidth + theme.floatInset
    height: parent ? parent.height : 800
    padding: 0
    Overlay.modal: Rectangle { color: theme.scrim }
    BackKey { popup: side }
    enter: Transition { NumberAnimation { duration: theme.slow; easing.type: Easing.OutCubic } }
    exit: Transition { NumberAnimation { duration: theme.quick; easing.type: Easing.InCubic } }

    background: Item {
        RectangularShadow {
            anchors.fill: pane
            visible: theme.layered && theme.shadowColor.a > 0
            radius: pane.radius
            offset: Qt.vector2d(0, theme.shadowY)
            blur: theme.shadowBlur
            color: theme.shadowColor
        }
        Rectangle {
            id: pane
            objectName: "sidebarPane"
            anchors.fill: parent
            anchors.leftMargin: theme.floatInset
            anchors.topMargin: theme.layered ? 8 : 0
            anchors.bottomMargin: theme.floatFoot
            radius: theme.layered ? theme.radiusLarge : 0
            color: theme.side
            border.width: theme.layered ? theme.outline : 0
            border.color: theme.line
            Rectangle {  // flat: the pane's edge
                visible: !theme.layered
                anchors.right: parent.right
                width: 1
                height: parent.height
                color: theme.line
            }
        }
    }

    contentItem: Item {
        Item {
            id: inside
            anchors.fill: parent
            anchors.leftMargin: theme.floatInset
            anchors.topMargin: theme.layered ? 8 : 0
            anchors.bottomMargin: theme.floatFoot

            Label {
                id: head
                x: 12
                width: parent.width - 24
                height: theme.pitch
                verticalAlignment: Text.AlignVCenter
                text: side.heading
                elide: Text.ElideRight
                color: theme.textDim
                font.pixelSize: theme.sizeHeading
                font.weight: Font.Normal
            }
            Rectangle {
                x: theme.layered ? 12 : 0
                y: head.height
                width: parent.width - 2 * x
                height: 1
                color: theme.layered ? theme.hairline : theme.line
            }
            ListView {
                objectName: "sidebarList"
                anchors.fill: parent
                anchors.topMargin: head.height + 1
                // the last row's press fill stays inside the pane's corners
                anchors.bottomMargin: theme.layered ? 6 : 0
                clip: true
                verticalLayoutDirection: ListView.BottomToTop
                boundsBehavior: Flickable.StopAtBounds
                model: side.sections
                delegate: Item {
                    id: slot
                    required property var modelData
                    required property int index
                    readonly property bool here: side.current === modelData.key
                    width: ListView.view.width
                    height: 48 + (modelData.gap ? 16 : 0)
                    AbstractButton {
                        id: row
                        objectName: "section_" + slot.modelData.key
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: parent.top
                        height: 48
                        focusPolicy: Qt.NoFocus
                        hoverEnabled: false
                        text: slot.modelData.label
                        onClicked: { side.close(); side.picked(slot.modelData.key) }
                        background: Rectangle { color: row.pressed ? theme.sidePress : "transparent" }
                        contentItem: Item {
                            Item {
                                x: 12
                                width: 28
                                height: parent.height
                                Icon {
                                    anchors.centerIn: parent
                                    name: slot.modelData.icon
                                    phoneName: slot.modelData.phoneIcon || slot.modelData.icon
                                    size: 22
                                    phoneSize: Math.round(theme.sizeGlyph * 1.2)
                                    tint: slot.here || row.pressed ? theme.accent : theme.textDim
                                }
                            }
                            Label {
                                x: 48
                                width: parent.width - x - 12
                                height: parent.height
                                verticalAlignment: Text.AlignVCenter
                                text: row.text.toLowerCase()
                                elide: Text.ElideRight
                                color: slot.here ? theme.accent : theme.text
                                font.pixelSize: theme.sizeBody
                                font.weight: Font.Normal
                            }
                        }
                        Rectangle {  // the line over each row
                            x: theme.layered ? 12 : 0
                            width: parent.width - 2 * x
                            height: 1
                            color: theme.layered ? theme.hairline : theme.line
                        }
                    }
                }
            }
        }
    }
}
