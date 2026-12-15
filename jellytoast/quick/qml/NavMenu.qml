// The terminal look's section picker: rises from the bottom bar (tap the
// section box, "albums ^"). Just the words, centred, one cell each; the
// section you're on is the highlighted one. Tap outside, Esc or Back to close.
// (The classic look keeps the bottom sheet in Main.qml.)
import QtQuick
import QtQuick.Controls

Popup {
    id: menu
    property var sections: []
    property string current: ""
    // Where the bottom bar starts, in window coordinates (set on open).
    property real barTop: 800
    signal picked(string key)

    parent: Overlay.overlay
    // the layered feel: a round pane floating 8 px over the floating bar
    x: theme.floatInset
    y: barTop - height - (theme.layered ? 8 : 0)
    width: parent ? parent.width - 2 * theme.floatInset : 400
    height: Math.min(col.implicitHeight + 2 * padding, barTop)
    padding: theme.layered ? 6 : 0
    modal: true
    focus: true
    BackKey { popup: menu }
    // Dim only above the bar, so it stays readable under the menu.
    Overlay.modal: Item {
        Rectangle {
            anchors.fill: parent
            anchors.bottomMargin: parent ? Math.max(0, parent.height - menu.barTop) : 0
            color: "#80000000"
        }
    }

    enter: Transition {
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 120; easing.type: Easing.OutCubic }
    }
    exit: Transition {
        NumberAnimation { property: "opacity"; from: 1; to: 0; duration: 100 }
    }

    background: Item {
        FloatPane {
            anchors.fill: parent
            behind: menu.visible && ApplicationWindow.window ? ApplicationWindow.window.frostBehind : null
        }
        FrostedPane {
            visible: !theme.layered
            anchors.fill: parent
            behind: menu.visible && ApplicationWindow.window ? ApplicationWindow.window.frostBehind : null
            radius: 0
            tint: theme.surface
            tintOpacity: 0.78
        }
        Rectangle {  // the block's outline
            visible: !theme.layered
            anchors.fill: parent
            color: "transparent"
            border.width: theme.outline
            border.color: theme.line
        }
    }

    contentItem: Flickable {
        contentHeight: col.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        clip: true
        Column {
            id: col
            width: parent.width
            Repeater {
                model: menu.sections
                ItemDelegate {
                    id: row
                    required property var modelData
                    required property int index
                    readonly property bool here: menu.current === modelData.key
                    objectName: "section_" + modelData.key
                    width: col.width
                    height: 52
                    focusPolicy: Qt.NoFocus
                    hoverEnabled: false
                    background: Rectangle {
                        color: theme.accent
                        opacity: row.here ? 0.16 : (row.pressed ? 0.08 : 0)
                        // layered: the current one an inset pill
                        radius: theme.layered ? theme.radiusLarge - 6 : 0
                    }
                    contentItem: Label {
                        text: row.modelData.label
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        color: row.here ? theme.accent : theme.text
                        font.pixelSize: theme.sizeBody
                        font.capitalization: Font.AllLowercase
                    }
                    Rectangle {  // the cell's divider (layered: a hairline, in from the sides)
                        visible: row.index < menu.sections.length - 1
                        anchors.bottom: parent.bottom
                        x: theme.layered ? 12 : 0
                        width: parent.width - 2 * x
                        height: 1
                        color: theme.layered ? theme.hairline : theme.line
                    }
                    onClicked: {
                        menu.close()
                        menu.picked(modelData.key)
                    }
                }
            }
        }
    }
}
