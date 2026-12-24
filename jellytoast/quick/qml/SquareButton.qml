// The kit's button: square, 1 px border, an icon and / or text. `filled`
// is the accent tier (play, the primary action); `ghost` drops the border
// (a tertiary action). 44 px tall by default: the phone's touch floor.
import QtQuick
import QtQuick.Controls

AbstractButton {
    id: root
    property string iconName: ""
    property bool filled: false
    property bool ghost: false
    property color tint: filled && !theme.terminal ? theme.onAccent : theme.text
    property int iconSize: 18

    // The terminal look draws the button as characters in the one button
    // spelling, `[ > play ]` / `[ dl ]`; the accent for the filled tier.
    // `boxed` is a cell in a row of joined boxes (the transport): it draws
    // its own 1 px outline, which stands in for the brackets.
    property bool boxed: false
    readonly property string glyph: iconName !== "" ? (theme.glyphs[iconName] || iconName.substring(0, 4)) : ""
    readonly property string bareText: glyph !== "" && text !== "" ? glyph + " " + text : glyph + text
    readonly property string asciiText: boxed ? bareText : "[ " + bareText + " ]"
    // A caller's own tint (shuffle on, a liked song) shows under the look too.
    readonly property color asciiInk: filled ? theme.accent
        : (!Qt.colorEqual(tint, theme.text) ? tint : (ghost ? theme.textDim : theme.text))
    // A boxed, filled cell is the one accent fill (the cassette's play key).
    readonly property bool accentCell: theme.terminal && boxed && filled

    // The phone: a glyph button where it is a glyph alone (no fill, raised
    // under the finger), the phone's word button where it has a word.
    readonly property bool phoneWord: theme.phone && text !== ""
    Accessible.name: text !== "" ? text : iconName

    focusPolicy: Qt.NoFocus
    hoverEnabled: false
    // the layered feel: a boxed key's fill (its press, the accent pill) inset, 44 px high
    readonly property real insetSide: theme.layered && boxed ? 6 : 0
    readonly property real insetEnd: theme.layered && boxed ? Math.max(6, (height - 44) / 2) : 0
    leftInset: insetSide
    rightInset: insetSide
    topInset: insetEnd
    bottomInset: insetEnd
    implicitHeight: 44
    implicitWidth: Math.max(44, theme.phone ? row.implicitWidth + (text !== "" ? 28 : 8)
        : theme.terminal ? asciiLabel.implicitWidth + 8 : row.implicitWidth + 24)

    background: Rectangle {
        // the layered feel: a boxed key has no box (it sits in a round pane),
        // its press a fill and the accent one an inset pill
        radius: theme.layered ? Math.min(Math.min(height, width) / 2, theme.radiusControl) : (theme.radius > 0 ? 6 : 0)
        color: theme.phone
            ? (root.pressed ? theme.raised
               : !root.phoneWord ? "transparent"
               : root.filled ? (root.enabled ? theme.accent : theme.raised)
               : root.ghost || theme.outline > 0 ? "transparent" : theme.raised)
            : theme.terminal
            ? (root.accentCell ? theme.accent
               : (root.boxed && root.pressed ? Qt.rgba(theme.text.r, theme.text.g, theme.text.b, 0.08) : "transparent"))
            : (root.filled ? theme.accent : "transparent")
        border.width: theme.phone ? (root.phoneWord && !root.filled && !root.ghost ? theme.outline : 0)
            : theme.terminal ? (root.boxed && !theme.layered ? 1 : 0) : (root.ghost || root.filled ? 0 : 1)
        border.color: theme.line
        opacity: theme.terminal ? 1 : (root.enabled ? (root.pressed ? 0.75 : 1) : 0.4)
        // The accent cell keeps its neighbours' lines (it sits over them).
        Rectangle {
            visible: root.accentCell && !theme.layered && !theme.phone
            anchors.fill: parent
            radius: parent.radius
            color: "transparent"
            border.width: theme.layered ? theme.outline : theme.border
            border.color: theme.line
        }
    }
    contentItem: Item {
        Label {
            id: asciiLabel
            visible: theme.terminal && !theme.phone
            anchors.centerIn: parent
            text: root.asciiText
            // disabled reads as disabled: the background that carried it is not drawn here
            color: root.accentCell ? theme.onAccent
                : (!root.enabled ? theme.textFaint : (root.pressed ? theme.accent : root.asciiInk))
            opacity: root.accentCell && (root.pressed || !root.enabled) ? 0.6 : 1
            font.pixelSize: theme.sizeBody
            font.weight: root.filled ? Font.DemiBold : Font.Normal
        }
        Row {
            id: row
            readonly property color ink: !theme.phone ? root.tint
                : !root.enabled ? theme.textFaint : root.pressed ? theme.accent
                : root.phoneWord && root.filled ? theme.onAccent
                : root.filled ? theme.accent : root.tint
            visible: !theme.terminal || theme.phone
            anchors.centerIn: parent
            spacing: 8
            Icon {
                anchors.verticalCenter: parent.verticalCenter
                visible: root.iconName !== ""
                name: root.iconName
                size: root.iconSize
                tint: row.ink
            }
            Label {
                anchors.verticalCenter: parent.verticalCenter
                visible: root.text !== ""
                text: root.text
                color: row.ink
                font.pixelSize: theme.sizeBody
                font.weight: root.filled && !theme.phone ? Font.DemiBold : Font.Normal
            }
        }
    }
}
