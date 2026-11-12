// A small caps section heading inside a bottom sheet.
// Terminal look: the sheet's title, like the desktop's settings sections —
// lowercase, dim, centred, with a divider under it.
import QtQuick
import QtQuick.Controls

Label {
    width: parent ? parent.width : 300
    topPadding: theme.terminal ? 12 : 10
    bottomPadding: theme.terminal ? 12 : 2
    horizontalAlignment: theme.terminal ? Text.AlignHCenter : Text.AlignLeft
    color: theme.textDim
    font.pixelSize: theme.terminal ? theme.sizeBody : theme.px(12)
    font.weight: theme.terminal ? Font.Normal : Font.DemiBold
    font.letterSpacing: theme.terminal ? 0 : 1
    // Terminal look: its own words are lowercase, like the panel titles.
    font.capitalization: theme.terminal ? Font.AllLowercase : Font.MixedCase
    SheetLine { anchors.bottom: parent.bottom }
}
