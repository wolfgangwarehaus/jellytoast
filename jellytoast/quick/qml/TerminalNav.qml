// The terminal look's bottom bar (it replaces the top bar): four joined,
// equally wide outlined boxes —
//   `<` back (or `~` home when there's nowhere to go back to)
//   the section, `albums ^` — opens the section menu above the bar
//   `search` — on the search page it becomes the field you type in
//   `...` — the page's options (settings live there)
// On the search page the field takes the nav box's room too.
// Joined like the page's blocks: no gaps, edge to edge, neighbours share
// one 1 px line, and the bar's top line is the block's above it.
import QtQuick
import QtQuick.Controls

Item {
    id: bar
    property string section: ""
    property bool canBack: false
    property bool searching: false
    property alias text: field.text
    property alias field: field
    signal back()
    signal home()
    signal nav()
    signal search()
    signal more()
    signal submitted(string text)
    signal edited(string text)

    function focusField() { field.forceActiveFocus() }
    function clear() { field.text = "" }

    // One box's width: four across the full width, sharing their side lines.
    readonly property real unit: (width + 3) / 4
    readonly property int boxHeight: 48

    implicitHeight: boxHeight - 1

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
            border.width: theme.border
            border.color: theme.line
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
        y: -1  // over the line of the block above
        spacing: -1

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
            width: visible ? 2 * bar.unit - 1 : 0
            height: bar.boxHeight
            color: "transparent"
            border.width: theme.border
            border.color: field.activeFocus ? theme.accent : theme.line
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
