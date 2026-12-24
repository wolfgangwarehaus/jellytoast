// One of the app's SVG glyphs (jellytoast/icons.py), tinted.
//
// An Item around the Image, not a bare Image: layouts size children by
// their implicit size, and an Image's (read-only) implicit size is its pixel
// size — size × the screen scale. On a 2.5× phone a 24 px icon laid out at
// 60 px and spilled over its row (the cast sheet, 2026-10-27).
import QtQuick

Item {
    id: root
    property string name
    property color tint: theme.text
    property int size: 24
    // Terminal look: these characters instead of the icon's shared glyph
    // (when one icon stands in for several things, e.g. the section list).
    property string chars
    // On the phone (theme.phone): its Nerd Font glyph for this name; another
    // name where one icon stands in for several things.
    property string phoneName: name
    // …and its size there: 0 = the look's glyph size, or `size` when that's a picture's.
    property int phoneSize: 0
    readonly property string nerdGlyph: theme.glyphFamily !== "" ? (theme.nerd[phoneName] || theme.nerd[name] || "") : ""

    function hex(c) {
        return [c.r, c.g, c.b].map(v => ("0" + Math.round(v * 255).toString(16)).slice(-2)).join("")
    }

    // The terminal look: the icon's characters instead (jellytoast/glyphs.py).
    readonly property string glyph: nerdGlyph !== "" ? nerdGlyph
        : !theme.terminal || theme.phone ? ""
        : chars !== "" ? chars
        : name ? (theme.glyphs[name] || name.substring(0, 4)) : ""

    width: implicitWidth
    height: size
    implicitWidth: glyph !== "" ? Math.max(size, glyphLabel.implicitWidth) : size
    implicitHeight: size

    Text {
        id: glyphLabel
        visible: root.glyph !== ""
        anchors.centerIn: parent
        text: root.glyph
        color: root.tint
        font.family: root.nerdGlyph !== "" ? theme.glyphFamily : Qt.application.font.family
        font.pixelSize: root.nerdGlyph !== ""
            ? (root.phoneSize > 0 ? root.phoneSize : root.size > 28 ? root.size : Math.min(root.size, theme.sizeGlyph))
            : (root.size >= 40 ? Math.round(root.size * 0.6) : theme.sizeBody)
    }
    Image {
        visible: root.glyph === ""
        anchors.fill: parent
        sourceSize.width: root.size * Screen.devicePixelRatio
        sourceSize.height: root.size * Screen.devicePixelRatio
        source: root.name && root.glyph === "" ? "image://icon/" + root.name + "/" + root.hex(root.tint) : ""
        smooth: true
    }
}
