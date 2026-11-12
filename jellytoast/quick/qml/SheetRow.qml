// An action row in a bottom sheet: icon + label, full width, 52 px tall.
// Terminal look: the icon's glyph sits dim in a fixed-width column so the
// labels line up, the app's own words go lowercase (set `own: false` for
// names from the server), and a SheetLine closes the cell.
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
    readonly property int glyphColumn: theme.terminal ? 40 : 22
    width: parent ? parent.width : 300
    height: visible ? 52 : 0
    focusPolicy: Qt.NoFocus
    hoverEnabled: false
    leftPadding: 4
    background: Rectangle { radius: theme.terminal ? 0 : 10; color: theme.text; opacity: row.pressed ? 0.08 : 0 }
    contentItem: Row {
        spacing: theme.terminal ? 8 : 16
        Item {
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
            width: row.availableWidth - row.glyphColumn - parent.spacing - row.trailing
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
