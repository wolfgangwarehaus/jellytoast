// The terminal look's rule between list rows: 1 px in the block's line
// colour, at the bottom of the row it closes (sheets and the section menu
// draw theirs with SheetLine). Draws nothing under the classic look.
import QtQuick

Rectangle {
    visible: theme.terminal
    anchors.left: parent ? parent.left : undefined
    anchors.right: parent ? parent.right : undefined
    anchors.bottom: parent ? parent.bottom : undefined
    height: 1
    z: 1
    color: theme.line
}
