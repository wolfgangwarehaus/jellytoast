// The open item's own header and bar, beside its list on a phone that lies
// sideways (its DESIGN.md, Layout: two panes). The mini player stands next to
// the bar: on a row of its own it took a third of the pane. With nothing open
// one faint line says so. Main lays it over `aside`, which holds the item.
import QtQuick
import QtQuick.Controls

Item {
    id: pane
    property var page: null      // the open page; null: nothing is open
    property string title
    property string value
    property string nothing      // "no album open"
    property bool canBack: false
    property bool footShown: true  // Now Playing puts its own bar there
    property Item frostBehind: null
    signal back()
    signal more()
    signal openPlayer()

    readonly property bool stripOn: player.hasTrack
    readonly property int rowHeight: theme.layered ? 48 : theme.pitch
    readonly property real insetTop: page ? head.implicitHeight : 0
    readonly property real insetBottom: stripOn || !bar.bare ? rowHeight + theme.floatFoot : 0

    Label {
        objectName: "nothingOpen"
        visible: pane.page === null
        anchors.horizontalCenter: parent.horizontalCenter
        y: Math.round((parent.height - pane.insetBottom - height) / 2)
        text: pane.nothing
        color: theme.textFaint
        font.pixelSize: theme.sizeBody
    }
    PhoneHeader {
        id: head
        objectName: "itemHeader"
        width: parent.width
        height: implicitHeight
        visible: pane.page !== null
        title: pane.title
        value: pane.value
    }

    Item {
        id: foot
        visible: pane.footShown
        x: theme.floatInset
        width: parent.width - 2 * theme.floatInset
        height: pane.rowHeight
        anchors.bottom: parent.bottom
        anchors.bottomMargin: theme.floatFoot
        readonly property int gap: theme.layered ? 6 : 0

        FrostedPane {  // flat: the ground the page scrolls beneath
            anchors.fill: parent
            visible: !theme.layered && pane.insetBottom > 0
            behind: theme.layered ? null : pane.frostBehind
            tintOpacity: 0.5
        }
        PhoneStrip {
            objectName: "itemStrip"
            visible: pane.stripOn
            width: bar.bare ? parent.width : parent.width - bar.width - foot.gap
            height: parent.height
            onOpen: pane.openPlayer()
        }
        PhoneBar {
            id: bar
            objectName: "itemBar"
            anchors.right: parent.right
            width: pane.stripOn ? implicitWidth : parent.width
            height: parent.height
            joined: pane.stripOn
            frostBehind: pane.frostBehind
            canBack: pane.page !== null && pane.canBack
            canSearch: false  // the list's bar has it
            canMore: !!(pane.page && pane.page.lib)  // sort, view, shuffle these
            actions: pane.page && pane.page.barActions ? pane.page.barActions : []
            primary: pane.page && pane.page.barPrimary ? pane.page.barPrimary : null
            onBack: pane.back()
            onMore: pane.more()
        }
    }

    Rectangle {  // flat: the line between the panes (layered: their floating bars set them apart)
        objectName: "paneLine"
        visible: !theme.layered
        width: 1
        height: parent.height
        color: theme.line
    }
}
