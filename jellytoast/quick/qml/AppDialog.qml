// A centred dialog in the app's look. The Basic style's own dialog ignored
// the theme: pale grey buttons with near-invisible text, OK before Cancel.
// Here Cancel comes first and the main action is the accent one; under the
// terminal look it's a square outlined box, a centred lowercase title over a
// divider, and `[ cancel ]  [ save ]` buttons.
// Use it like Dialog: title, standardButtons, content, onAccepted.
import QtQuick
import QtQuick.Controls

Dialog {
    id: dlg
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min((parent ? parent.width : 400) - 32, 380)
    modal: true
    padding: theme.terminal ? 12 : 20
    topPadding: theme.terminal ? 12 : 8
    Overlay.modal: Rectangle { color: "#80000000" }
    BackKey { popup: dlg }

    background: Rectangle {
        color: theme.terminal ? theme.background : theme.surface
        radius: theme.layered ? theme.radiusLarge : (theme.terminal ? 0 : 16)  // the layered feel: a round pane
        border.width: theme.terminal ? (theme.layered ? theme.outline : 1) : 0
        border.color: theme.line
    }

    // Inset by SheetLine's gutter, so its divider runs exactly box-wide.
    header: Item {
        visible: dlg.title !== ""
        implicitHeight: heading.implicitHeight
        SheetHeading {
            id: heading
            x: 12
            width: parent.width - 24
            text: dlg.title
            color: theme.terminal ? theme.textDim : theme.text
            font.pixelSize: theme.terminal ? theme.sizeBody : theme.px(18)
            leftPadding: theme.terminal ? 0 : 8
            topPadding: theme.terminal ? 12 : 20
            bottomPadding: 12
        }
    }

    footer: DialogButtonBox {
        visible: count > 0
        // Cancel first, the main action last (MacLayout puts them so).
        buttonLayout: DialogButtonBox.MacLayout
        alignment: Qt.AlignRight
        spacing: theme.terminal ? 4 : 8
        padding: theme.terminal ? 8 : 16
        topPadding: 0
        background: Item {}
        delegate: PillButton {
            objectName: "dialogButton_" + text.toLowerCase()
            bracket: true
            filled: DialogButtonBox.buttonRole === DialogButtonBox.AcceptRole
                    || DialogButtonBox.buttonRole === DialogButtonBox.YesRole
        }
    }
}
