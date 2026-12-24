// The terminal look's bottom bar (it replaces the top bar): four joined,
// equally wide outlined boxes —
//   `<` back (or `~` home when there's nowhere to go back to)
//   the section, `albums ^` — opens the section menu above the bar
//   `search` — on the search page it becomes the field you type in
//   `...` — the page's options (settings live there)
// On the search page the field takes the nav box's room too.
// Joined like the page's blocks: no gaps, edge to edge, neighbours share
// one 1 px line, and the bar's top line is the block's above it.
// In the layered feel (theme.layered) the bar is a floating glass capsule
// instead (FloatPane, over `frostBehind`), its cells parted by hairlines.
import QtQuick
import QtQuick.Controls

Item {
    id: bar
    property string section: ""
    property bool canBack: false
    property bool searching: false
    property alias text: field.text
    property alias field: field
    // what the glass blurs in the layered feel (the pages)
    property Item frostBehind: null
    signal back()
    signal home()
    signal nav()
    signal search()
    signal more()
    signal submitted(string text)
    signal edited(string text)

    function focusField() { field.forceActiveFocus() }
    // Hidden, a field keeps the focus: the phone's keyboard stayed up over every
    // page after a search, and a closing dialog handed the focus back to it.
    onSearchingChanged: if (!searching) field.focus = false
    function clear() { field.text = "" }

    // One box's width: four across the full width, sharing their side lines.
    readonly property real unit: theme.layered ? width / 4 : (width + 3) / 4
    readonly property int boxHeight: 48

    implicitHeight: theme.layered ? boxHeight : boxHeight - 1

    FloatPane {
        anchors.fill: parent
        radius: theme.radiusBar
        behind: bar.frostBehind
    }

    component Box: AbstractButton {
        id: box
        property string label
        property color tint: theme.text
        width: bar.unit
        height: bar.boxHeight
        focusPolicy: Qt.NoFocus
        hoverEnabled: false
        background: Rectangle {
            color: box.pressed ? Qt.rgba(theme.text.r, theme.text.g, theme.text.b, 0.08) : "transparent"
            border.width: theme.layered ? 0 : theme.border
            border.color: theme.line
            radius: theme.layered ? theme.radiusBar : 0
            // the layered capsule's cells part by a hairline at their left
            Rectangle {
                visible: theme.layered && box.x > 0
                width: 1
                height: parent.height - 20
                anchors.verticalCenter: parent.verticalCenter
                color: theme.hairline
            }
        }
        contentItem: Label {
            text: box.label
            color: box.pressed ? theme.accent : box.tint
            font.pixelSize: theme.sizeBody
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
    }

    Row {
        y: theme.layered ? 0 : -1  // over the line of the block above
        spacing: theme.layered ? 0 : -1

        Box {
            objectName: bar.canBack ? "termBack" : "termHome"
            label: bar.canBack ? "<" : "~"
            tint: theme.textDim
            onClicked: bar.canBack ? bar.back() : bar.home()
        }
        Box {
            objectName: "promptPath"
            visible: !bar.searching
            width: visible ? bar.unit : 0
            label: bar.section + " ^"
            onClicked: bar.nav()
        }
        Box {
            objectName: "termSearch"
            visible: !bar.searching
            width: visible ? bar.unit : 0
            label: qsTr("search")
            tint: theme.textDim
            onClicked: bar.search()
        }
        // The search field: the search and nav boxes' room, while searching.
        Rectangle {
            visible: bar.searching
            width: visible ? 2 * bar.unit - (theme.layered ? 0 : 1) : 0
            height: bar.boxHeight
            color: "transparent"
            border.width: theme.layered ? 0 : theme.border
            border.color: field.activeFocus ? theme.accent : theme.line
            // layered: a hairline at the left, the focus an accent underline
            Rectangle {
                visible: theme.layered
                width: 1
                height: parent.height - 20
                anchors.verticalCenter: parent.verticalCenter
                color: theme.hairline
            }
            Rectangle {
                visible: theme.layered && field.activeFocus
                height: 2
                radius: 1
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: 12
                anchors.bottomMargin: 8
                color: theme.accent
            }
            TextField {
                id: field
                objectName: "promptField"
                anchors.fill: parent
                leftPadding: 10
                rightPadding: 10
                placeholderText: qsTr("search")
                placeholderTextColor: theme.textDim
                color: theme.text
                font.pixelSize: theme.sizeBody
                inputMethodHints: Qt.ImhNoPredictiveText
                background: null
                onAccepted: bar.submitted(text)
                onTextEdited: bar.edited(text)
            }
        }
        Box {
            objectName: "termMore"
            label: "..."
            tint: theme.textDim
            onClicked: bar.more()
        }
    }
}
