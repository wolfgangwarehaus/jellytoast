// The terminal look's divider inside a sheet: 1 px, the block's line
// colour, run out through the sheet's side padding to its outline, so a
// sheet reads as one box cut into cells (like the desktop's settings
// sections). Anchor it to the bottom of the cell it closes. Draws nothing
// under the classic look.
import QtQuick

Rectangle {
    // Sheet.qml's side padding under the look.
    readonly property int gutter: 12
    visible: theme.terminal
    // the layered feel: a hairline, in from the sheet's sides to the text's edge
    x: theme.layered ? 0 : -gutter
    width: (parent ? parent.width : 0) + (theme.layered ? 0 : 2 * gutter)
    height: 1
    color: theme.layered ? theme.hairline : theme.line
}
