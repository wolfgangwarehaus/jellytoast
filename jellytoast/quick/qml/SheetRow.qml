// An action row in a bottom sheet: icon + label, full width, 52 px tall.
// Terminal look: the icon's glyph sits dim in a fixed-width column so the
// labels line up, the app's own words go lowercase (set `own: false` for
// names from the server), and a SheetLine closes the cell.
// The phone (its DESIGN.md, Action sheet): the words at the left, the glyph dim
// at the right, 40 px high; `value` in the glyph's place.
import QtQuick
import QtQuick.Controls

ItemDelegate {
    id: row
    property string iconName
    // Terminal look: characters to show instead of the icon's own glyph.
    property string glyph
    property color tint: theme.text
    // Room kept free on the right (for a count or check the caller adds).
    property int trailing: 0
    // The label is the app's words (not a playlist / station name).
    property bool own: true
    // The cell's divider (terminal look).
    property bool divided: true
    property string value
    property string phoneIcon: iconName
    readonly property int glyphColumn: theme.phone ? 0 : theme.terminal ? 40 : 22
    width: parent ? parent.width : 300
    height: visible ? (theme.phone ? theme.pitch : 52) : 0
    focusPolicy: Qt.NoFocus
    hoverEnabled: false
    leftPadding: theme.phone ? 0 : 4
    rightPadding: theme.phone ? 0 : 4
    topPadding: 0
    bottomPadding: 0
    background: Item {
        Rectangle {
            anchors.fill: parent
            // the phone: across the sheet, the raised fill
            anchors.leftMargin: theme.phone ? -12 : 0
            anchors.rightMargin: theme.phone ? -12 : 0
            radius: theme.terminal ? 0 : 10
            color: theme.phone ? theme.raised : theme.text
            opacity: row.pressed || row.highlighted ? (theme.phone ? 1 : 0.08) : 0
        }
    }
    Item {
        visible: theme.phone && row.trailing === 0
        anchors.right: parent.right
        width: row.value !== "" ? worth.implicitWidth : 18
        height: parent.height
        Icon {
            visible: row.value === ""
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            name: row.iconName
            phoneName: row.phoneIcon
            size: 18
            tint: !row.enabled ? theme.textFaint : row.tint === theme.text ? theme.textDim : row.tint
        }
        Label {
            id: worth
            anchors.verticalCenter: parent.verticalCenter
            text: row.value
            color: row.tint === theme.text ? theme.textDim : row.tint
            font.pixelSize: theme.sizeBody
        }
    }
    contentItem: Row {
        spacing: theme.phone ? 0 : theme.terminal ? 8 : 16
        Item {
            visible: !theme.phone
            width: row.glyphColumn
            height: parent.height
            Icon {
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                name: row.iconName
                chars: row.glyph
                size: 22
                // Dim glyphs keep the label the thing you read; an accent /
                // warning tint still shows.
                tint: theme.terminal && row.tint === theme.text ? theme.textDim : row.tint
            }
        }
        Label {
            anchors.verticalCenter: parent.verticalCenter
            width: row.availableWidth - row.glyphColumn - parent.spacing
                   - (theme.phone && row.trailing === 0 ? (row.value !== "" ? worth.implicitWidth : 24) + 8 : row.trailing)
            text: row.text
            color: row.tint
            elide: Text.ElideRight
            font.pixelSize: theme.terminal ? theme.sizeBody : theme.px(16)
            font.capitalization: theme.terminal && row.own ? Font.AllLowercase : row.font.capitalization
        }
    }
    SheetLine {
        anchors.bottom: parent.bottom
        visible: theme.terminal && row.divided
    }
}
