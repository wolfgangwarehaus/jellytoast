// Rounded text + icon button (album Play / Shuffle).
import QtQuick
import QtQuick.Controls

AbstractButton {
    id: root
    property string iconName
    property bool filled: false
    property bool picked: false  // the phone: the one chosen of a few, by its colour
    // Compact: no icon and tighter padding, for a row of pills that
    // wouldn't otherwise fit a narrow phone (Radio at 360 px).
    property bool compact: false
    // Terminal look: every button reads ``[ sign out ]`` — one spelling.
    // (`bracket` is kept for the callers that set it; it no longer matters.)
    property bool bracket: true
    // The label is the app's words (lowercased under the look); false for
    // a name that keeps its case (a server kind).
    property bool own: true
    // Label size (settings' actions run a step smaller than the rows).
    property int textSize: theme.terminal ? theme.sizeBody : 15
    // The phone's button (its DESIGN.md, Bracket button): the word alone on a
    // raised fill, the accent for the main action, bold and accent while
    // pressed. `cell`: one half of a sheet's foot, no fill of its own.
    property bool danger: false
    property bool cell: false
    readonly property string shown: theme.phone ? (own ? text.toLowerCase() : text) : theme.terminal ? "[ " + (own ? text.toLowerCase() : text) + " ]" : text
    // Width with the icon and full padding, whatever `compact` is — so a
    // caller can decide on compact without a binding loop.
    readonly property real fullWidth: theme.phone
        ? Math.max(theme.pitch * 1.5, metrics.advanceWidth + 28)
        : theme.terminal
        ? label.implicitWidth + 16
        : Math.max(96, label.implicitWidth + (iconName !== "" ? 26 : 0) + 40)
    focusPolicy: Qt.NoFocus
    hoverEnabled: false
    implicitWidth: compact && !theme.terminal ? Math.max(80, label.implicitWidth + 28) : fullWidth
    implicitHeight: theme.phone ? theme.pitch : 44
    TextMetrics {  // the pressed word is bold: sized for it, nothing moves
        id: metrics
        font.family: label.font.family
        font.pixelSize: root.textSize
        font.weight: Font.Bold
        text: root.shown
    }

    // Under the terminal look this is plain text, the accent when `filled`
    // (so every page's pills follow the look).
    background: Rectangle {
        visible: !theme.terminal || theme.phone
        radius: theme.phone ? (root.cell ? 0 : Math.min(height / 2, theme.radiusControl)) : height / 2
        color: theme.phone
            ? (root.pressed ? theme.raised
               : root.filled ? (root.enabled ? theme.accent : theme.raised)
               : root.cell || theme.outline > 0 ? "transparent" : theme.raised)
            : (root.filled ? theme.accent : "transparent")
        border.width: theme.phone ? (root.cell || root.filled ? 0 : theme.outline) : (root.filled ? 0 : 1)
        border.color: theme.terminal ? theme.line : theme.textFaint
        opacity: theme.phone || root.enabled ? (root.pressed && !theme.phone ? 0.75 : 1) : 0.4
    }
    contentItem: Item {
        Row {
            id: content
            anchors.centerIn: parent
            spacing: 8
            Icon {
                anchors.verticalCenter: parent.verticalCenter
                visible: root.iconName !== "" && !root.compact && !theme.terminal
                name: root.iconName
                size: 18
                tint: root.filled ? theme.onAccent : theme.text
            }
            Label {
                id: label
                anchors.verticalCenter: parent.verticalCenter
                text: root.shown
                color: theme.phone
                    ? (!root.enabled ? theme.textFaint : root.pressed || root.picked ? theme.accent
                       : root.filled ? theme.onAccent : root.danger ? theme.danger : theme.text)
                    : theme.terminal
                    ? (!root.enabled ? theme.textFaint : (root.filled || root.pressed ? theme.accent : theme.text))
                    : (root.filled ? theme.onAccent : theme.text)
                font.pixelSize: root.textSize
                font.weight: theme.phone ? (root.pressed ? Font.Bold : Font.Normal)
                    : theme.terminal && !root.filled ? Font.Normal : Font.DemiBold
            }
        }
    }
}
