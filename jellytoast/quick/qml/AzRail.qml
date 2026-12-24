// A–Z scrubber on the right edge of a long grid / list: a thin grey line
// with a small marker for where you are. Quiet until the list moves or the
// rail is touched; hold and drag along it to jump by letter (a big letter
// bubble shows which).
// Terminal look: the same rail in characters — a `·` column (like the seek
// meter), where you are bracketed `┌┐` above and `└┘` below, and a square
// outlined letter box instead of the round bubble — brackets, end letters
// and box in the dividers' line colour. Behaviour is identical.
import QtQuick
import QtQuick.Controls

Item {
    id: rail
    objectName: "azRail"
    property var model            // a LibraryModel (seekLetter / letterFound)
    property var view             // the GridView / ListView to position
    property bool reversed: false // the list runs Z → A
    // Distance from the page's right edge to the centre of the line: half
    // the gap between the content and the edge, so the rail sits centred
    // in it (it hugged the grid side, august 2026-10-27).
    property real inset: 12
    readonly property var letters: {
        var l = "#ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("")
        return reversed ? l.reverse() : l
    }
    property string current: ""
    signal jumped(int row)
    readonly property bool engaged: area.pressed
    readonly property bool awake: engaged || (view && view.moving)
    // Terminal look: one character cell per row of the rail.
    readonly property int cell: 14
    readonly property int rows: Math.max(1, Math.floor(track.height / cell))
    // Terminal look: bracket row, the spot itself, bracket row.
    readonly property int markRows: theme.terminal ? 3 : Math.max(1, Math.round(marker.height / cell))
    readonly property int markFirst: Math.round(Math.max(0, Math.min(1, marker.frac)) * (rows - markRows))

    // Wide enough to grab; only the line itself is drawn.
    width: 28
    opacity: awake ? 1 : 0
    Behavior on opacity { NumberAnimation { duration: awake ? 120 : 600 } }

    Connections {
        target: rail.model
        function onLetterFound(letter, row) {
            if (letter !== rail.current || !rail.view)
                return
            rail.view.positionViewAtIndex(row, GridView.Beginning)
            if (theme.phone) {  // clear of the header that floats over it
                rail.view.contentY -= rail.view.topMargin
                rail.view.returnToBounds()
            }
            rail.jumped(row)
        }
    }

    // The track: a thin grey line, shorter than the list and centred,
    // with a faint first / last letter at its ends.
    Rectangle {
        id: track
        anchors.right: parent.right
        anchors.rightMargin: rail.inset - width / 2
        anchors.verticalCenter: parent.verticalCenter
        height: Math.min(parent.height * 0.6, 460)
        width: rail.engaged ? 6 : 4
        radius: width / 2
        visible: !theme.terminal
        color: theme.textFaint
        opacity: rail.engaged ? 0.6 : 0.35
        Behavior on width { NumberAnimation { duration: 100 } }
    }
    Text {
        anchors.horizontalCenter: track.horizontalCenter
        anchors.bottom: track.top
        anchors.bottomMargin: 4
        text: rail.reversed ? "Z" : "A"
        color: theme.terminal ? theme.line : theme.textDim
        opacity: theme.terminal ? 1 : 0.7
        font.pixelSize: theme.px(10)
        font.weight: theme.terminal ? Font.Normal : Font.DemiBold
    }
    Text {
        anchors.horizontalCenter: track.horizontalCenter
        anchors.top: track.bottom
        anchors.topMargin: 4
        text: rail.reversed ? "A" : "Z"
        color: theme.terminal ? theme.line : theme.textDim
        opacity: theme.terminal ? 1 : 0.7
        font.pixelSize: theme.px(10)
        font.weight: theme.terminal ? Font.Normal : Font.DemiBold
    }
    // Where you are: a pill the same width as the line, inside it — under
    // the finger while scrubbing, else the list's scroll position.
    Rectangle {
        id: marker
        readonly property real frac: rail.engaged
            ? Math.max(0, Math.min(1, (area.mouseY - track.y) / track.height))
            : (rail.view && rail.view.visibleArea.heightRatio < 1
               ? rail.view.visibleArea.yPosition / Math.max(0.0001, 1 - rail.view.visibleArea.heightRatio)
               : 0)
        x: track.x
        y: track.y + Math.max(0, Math.min(1, frac)) * (track.height - height)
        width: track.width
        height: Math.max(24, Math.min(40, track.height * 0.12))
        radius: width / 2
        visible: !theme.terminal
        color: rail.engaged ? theme.accent : theme.textDim
    }

    // Terminal look: the track and marker as a column of characters.
    Column {
        visible: theme.terminal
        anchors.horizontalCenter: track.horizontalCenter
        anchors.verticalCenter: track.verticalCenter
        Repeater {
            model: theme.terminal ? rail.rows : 0
            Text {
                required property int index
                readonly property bool opens: index === rail.markFirst
                readonly property bool closes: index === rail.markFirst + rail.markRows - 1
                width: 14
                height: rail.cell
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                text: opens ? "\u250c\u2510" : closes ? "\u2514\u2518" : "\u00b7"
                color: opens || closes ? theme.line : theme.textFaint
                font.pixelSize: theme.px(13)
            }
        }
    }

    MouseArea {
        id: area
        anchors.fill: parent
        anchors.leftMargin: -8
        preventStealing: true
        function pick(y) {
            var f = Math.max(0, Math.min(0.9999, (y - track.y) / track.height))
            var l = rail.letters[Math.floor(f * rail.letters.length)]
            if (l !== rail.current || !pressed) {
                rail.current = l
                rail.model.seekLetter(l)
            }
        }
        onPressed: mouse => pick(mouse.y)
        onPositionChanged: mouse => pick(mouse.y)
    }

    // Big letter bubble while scrubbing (terminal look: a square outlined
    // box on the page's ground, the letter in the accent).
    Rectangle {
        visible: rail.engaged
        width: 64; height: 64; radius: theme.layered ? theme.radiusLarge : (theme.terminal ? 0 : 32)
        color: theme.terminal ? theme.background : theme.accent
        border.width: theme.terminal ? 1 : 0
        border.color: theme.line
        anchors.right: parent.left
        anchors.rightMargin: 12
        y: Math.max(0, Math.min(rail.height - height, area.mouseY - height / 2))
        Text {
            anchors.centerIn: parent
            text: rail.current
            color: theme.terminal ? theme.accent : theme.onAccent
            font.pixelSize: 30
            font.weight: theme.terminal ? Font.Normal : Font.Bold
        }
    }
}
