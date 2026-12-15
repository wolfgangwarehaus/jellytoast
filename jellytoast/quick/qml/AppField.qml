// A text field in the app's look: readable placeholder, and under the
// terminal look a square 1 px outline that turns accent while typing.
// (The Basic style's placeholder was near-invisible on the dark grounds.)
import QtQuick
import QtQuick.Controls

TextField {
    id: field
    implicitHeight: 44
    placeholderTextColor: theme.terminal ? theme.textDim : theme.textFaint
    color: theme.text
    selectionColor: theme.accent
    selectedTextColor: theme.onAccent
    font.pixelSize: theme.px(15)
    leftPadding: 12
    rightPadding: 12
    background: Rectangle {
        radius: theme.layered ? Math.min(height / 2, theme.radiusBar) : (theme.terminal ? 0 : 10)  // the layered feel: the bar's corner
        color: theme.terminal ? "transparent" : theme.background
        border.width: theme.terminal || field.activeFocus ? 1 : 0
        border.color: field.activeFocus ? theme.accent : theme.line
    }
}
