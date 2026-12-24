// The terminal look's rule between list rows: 1 px in the block's line
// colour, at the bottom of the row it closes (sheets and the section menu
// draw theirs with SheetLine). Draws nothing under the classic look.
import QtQuick

Rectangle {
    property int phoneInset: theme.listInset  // a list in a pane has its own edge
    visible: theme.terminal
    anchors.left: parent ? parent.left : undefined
    anchors.right: parent ? parent.right : undefined
    anchors.bottom: parent ? parent.bottom : undefined
    // the layered feel: rows on hairlines, in from the text's edge
    // (on the phone in from the text's own edge, 22 px)
    anchors.leftMargin: theme.phone ? phoneInset : theme.layered ? 12 : 0
    anchors.rightMargin: theme.phone ? phoneInset : theme.layered ? 12 : 0
    height: 1
    z: 1
    color: theme.layered ? theme.hairline : theme.line
}
