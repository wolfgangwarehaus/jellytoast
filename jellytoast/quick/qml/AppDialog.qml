// A centred dialog in the app's look. The Basic style's own dialog ignored
// the theme: pale grey buttons with near-invisible text, OK before Cancel.
// Here Cancel comes first and the main action is the accent one; under the
// terminal look it's a square outlined box, a centred lowercase title over a
// divider, and `[ cancel ]  [ save ]` buttons.
// On the phone it is a sheet (its DESIGN.md, Confirm and Prompt sheet): at the
// foot, the question as its heading, and two equal halves — cancel at the
// left, the verb at the right. `verb` names what it does ("delete", not "ok").
// Use it like Dialog: title, standardButtons, content, onAccepted.
import QtQuick
import QtQuick.Controls

Dialog {
    id: dlg
    property string verb
    property bool destructive: false
    property bool asWritten: false  // the title holds a name: its case stays
    parent: Overlay.overlay
    anchors.centerIn: theme.phone ? undefined : parent
    width: theme.phone ? sheetWidth : Math.min((parent ? parent.width : 400) - 32, 380)
    readonly property real sheetWidth: !parent ? 360
        : parent.width > parent.height ? Math.min(parent.width, Math.max(360, parent.width * 0.62)) : parent.width
    // Said outright: a message that wraps once it is open grew the content and
    // not the dialog, which then drew its buttons over the last line.
    height: implicitHeight
    x: theme.phone && parent ? Math.round((parent.width - width) / 2) : 0
    y: theme.phone && parent ? parent.height - height : 0
    modal: true
    focus: true
    padding: theme.terminal ? 12 : 20
    topPadding: theme.phone ? 0 : theme.terminal ? 12 : 8
    Overlay.modal: Rectangle { color: theme.scrim }
    enter: Transition {
        enabled: theme.phone
        NumberAnimation { property: "y"; from: dlg.parent ? dlg.parent.height : 0; duration: theme.slow; easing.type: Easing.OutCubic }
    }
    exit: Transition {
        enabled: theme.phone
        NumberAnimation { property: "y"; to: dlg.parent ? dlg.parent.height : 0; duration: theme.quick; easing.type: Easing.InCubic }
    }

    background: Rectangle {
        // Here, not among the content: with two children there the dialog took
        // its content for 0 px high and drew the buttons over it.
        BackKey { popup: dlg }
        color: theme.phone ? theme.panel : theme.terminal ? theme.background : theme.surface
        // the phone: only the top corners round
        topLeftRadius: radius
        topRightRadius: radius
        bottomLeftRadius: theme.phone ? 0 : radius
        bottomRightRadius: theme.phone ? 0 : radius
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
            text: theme.phone && !dlg.asWritten ? dlg.title.toLowerCase() : dlg.title
            font.capitalization: theme.terminal && !theme.phone ? Font.AllLowercase : Font.MixedCase
            color: theme.terminal && !theme.phone ? theme.textDim : theme.text
            font.pixelSize: theme.phone ? theme.sizeHeading : theme.terminal ? theme.sizeBody : theme.px(18)
            leftPadding: theme.terminal ? 0 : 8
            topPadding: theme.terminal ? 12 : 20
            bottomPadding: 12
        }
    }

    footer: Loader { sourceComponent: theme.phone ? halves : boxes }
    readonly property Component halves: Component { Item {
        visible: theme.phone && dlg.standardButtons !== Dialog.NoButton
        implicitHeight: theme.pitch + 8
        Rectangle { width: parent.width; height: 1; color: theme.layered ? theme.hairline : theme.line }
        Row {
            anchors.fill: parent
            anchors.bottomMargin: 8
            readonly property bool two: (dlg.standardButtons & Dialog.Cancel) !== 0
            PillButton {
                visible: parent.two
                objectName: "dialogButton_cancel"
                cell: true
                width: parent.width / 2
                height: parent.height
                text: qsTr("Cancel")
                onClicked: dlg.reject()
            }
            PillButton {
                objectName: dlg.standardButtons & Dialog.Save ? "dialogButton_save" : "dialogButton_ok"
                cell: true
                danger: dlg.destructive
                filled: parent.two && !dlg.destructive
                width: parent.two ? parent.width / 2 : parent.width
                height: parent.height
                text: dlg.verb !== "" ? dlg.verb : dlg.standardButtons & Dialog.Save ? qsTr("Save") : qsTr("OK")
                onClicked: dlg.accept()
            }
        }
    } }
    readonly property Component boxes: Component { DialogButtonBox {
        visible: !theme.phone && count > 0
        standardButtons: dlg.standardButtons
        onAccepted: dlg.accept()
        onRejected: dlg.reject()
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
    } }
}
