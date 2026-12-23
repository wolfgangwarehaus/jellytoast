// A text field in the app's look: readable placeholder, and under the
// terminal look a square 1 px outline that turns accent while typing.
// (The Basic style's placeholder was near-invisible on the dark grounds.)
// On the phone it is its prompt field (DESIGN.md, Prompt field): a `❯` in the
// second accent, the panel's fill with the bar's corners, a line only while it
// has the focus. `bare`: laid on a pane already there (the bottom bar).
import QtQuick
import QtQuick.Controls

TextField {
    id: field
    property bool bare: false
    property bool prompt: true  // the phone's `❯`; off for a password's dots
    implicitHeight: theme.phone ? theme.pitch : 44
    placeholderTextColor: theme.terminal && !theme.phone ? theme.textDim : theme.textFaint
    color: theme.text
    selectionColor: theme.phone ? theme.selection : theme.accent
    selectedTextColor: theme.phone ? theme.selectionText : theme.onAccent
    font.pixelSize: theme.px(15)
    leftPadding: theme.phone ? (prompt ? 12 + mark.implicitWidth + 8 : 12) : 12
    rightPadding: 12
    Label {
        id: mark
        visible: theme.phone && field.prompt
        x: 12
        height: parent.height
        verticalAlignment: Text.AlignVCenter
        text: "❯"
        color: theme.second
        font.pixelSize: theme.sizeBody
        Accessible.ignored: true
    }
    background: Rectangle {
        visible: !field.bare
        radius: theme.layered ? Math.min(height / 2, theme.radiusBar) : (theme.terminal ? 0 : 10)  // the layered feel: the bar's corner
        color: theme.phone ? (theme.layered ? theme.raised : theme.background)
            : theme.terminal ? "transparent" : theme.background
        border.width: field.activeFocus ? 1 : theme.phone ? theme.outline : theme.terminal ? 1 : 0
        border.color: field.activeFocus ? theme.accent : theme.line
    }
}
