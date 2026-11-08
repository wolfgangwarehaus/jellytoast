// A small caps section heading inside a bottom sheet.
import QtQuick
import QtQuick.Controls

Label {
    width: parent ? parent.width : 300
    topPadding: 10
    bottomPadding: 2
    color: theme.textDim
    font.pixelSize: theme.px(12)
    font.weight: Font.DemiBold
    font.letterSpacing: theme.terminal ? 0 : 1
    // Terminal look: its own words are lowercase, like the panel titles.
    font.capitalization: theme.terminal ? Font.AllLowercase : Font.MixedCase
}
