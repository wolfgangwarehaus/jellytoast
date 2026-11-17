// Rounded text + icon button (album Play / Shuffle).
import QtQuick
import QtQuick.Controls

AbstractButton {
    id: root
    property string iconName
    property bool filled: false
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
    readonly property string shown: theme.terminal ? "[ " + (own ? text.toLowerCase() : text) + " ]" : text
    // Width with the icon and full padding, whatever `compact` is — so a
    // caller can decide on compact without a binding loop.
    readonly property real fullWidth: theme.terminal
        ? label.implicitWidth + 16
        : Math.max(96, label.implicitWidth + (iconName !== "" ? 26 : 0) + 40)
    focusPolicy: Qt.NoFocus
    hoverEnabled: false
    implicitWidth: compact && !theme.terminal ? Math.max(80, label.implicitWidth + 28) : fullWidth
    implicitHeight: 44

    // Under the terminal look this is plain text, the accent when `filled`
    // (so every page's pills follow the look).
    background: Rectangle {
        visible: !theme.terminal
        radius: height / 2
        color: root.filled ? theme.accent : "transparent"
        border.width: root.filled ? 0 : 1
        border.color: theme.terminal ? theme.line : theme.textFaint
        opacity: root.enabled ? (root.pressed ? 0.75 : 1) : 0.4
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
                color: theme.terminal
                    ? (!root.enabled ? theme.textFaint : (root.filled || root.pressed ? theme.accent : theme.text))
                    : (root.filled ? theme.onAccent : theme.text)
                font.pixelSize: root.textSize
                font.weight: theme.terminal && !root.filled ? Font.Normal : Font.DemiBold
            }
        }
    }
}
