// A small caps section heading inside a bottom sheet.
// Terminal look: the sheet's title, like the desktop's settings sections —
// lowercase, dim, centred, with a divider under it.
import QtQuick
import QtQuick.Controls

Label {
    width: parent ? parent.width : 300
    // The phone: a row high, at the left, in the heading's size. `section`: a
    // small faint one over a group of rows further down.
    property bool section: false
    topPadding: theme.phone ? (section ? 20 : 12) : theme.terminal ? 12 : 10
    bottomPadding: theme.phone ? (section ? 6 : 10) : theme.terminal ? 12 : 2
    horizontalAlignment: theme.terminal && !theme.phone ? Text.AlignHCenter : Text.AlignLeft
    elide: theme.phone ? Text.ElideRight : Text.ElideNone
    color: theme.phone ? (section ? theme.textFaint : theme.text) : theme.textDim
    font.pixelSize: theme.phone ? (section ? theme.sizeLabel : theme.sizeHeading) : theme.terminal ? theme.sizeBody : theme.px(12)
    font.weight: theme.phone ? (section ? Font.Normal : Font.Medium) : theme.terminal ? Font.Normal : Font.DemiBold
    font.letterSpacing: theme.terminal ? 0 : 1
    // Terminal look: its own words are lowercase, like the panel titles.
    font.capitalization: theme.terminal ? Font.AllLowercase : Font.MixedCase
    SheetLine { anchors.bottom: parent.bottom; visible: theme.terminal && !theme.phone }
}
