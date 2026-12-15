// A floating control's ground in the layered feel (theme.layered): glass
// (FrostedPane: the pages blurred under the panel's wash), a 1 px line, the
// glass's light top edge and a soft shadow with a real offset. The bottom bar
// and the mini player stand on it. Without the layered feel it draws nothing:
// their joined boxes keep their own lines over the bottom area's frost.
import QtQuick
import QtQuick.Effects

Item {
    id: pane
    property Item behind: null
    property real radius: theme.radiusLarge
    // the frost's region follows a pane that moves without its own x / y moving
    property real track: 0
    visible: theme.layered

    RectangularShadow {
        anchors.fill: parent
        visible: theme.shadowColor.a > 0
        radius: pane.radius
        offset: Qt.vector2d(0, theme.shadowY)
        blur: theme.shadowBlur
        color: theme.shadowColor
    }
    FrostedPane {
        anchors.fill: parent
        behind: pane.visible ? pane.behind : null
        radius: pane.radius
        tint: theme.panel
        tintOpacity: theme.glassTint
        track: pane.track
    }
    // the line, and the glass's light edge along the top
    Rectangle {
        anchors.fill: parent
        radius: pane.radius
        color: "transparent"
        border.width: theme.outline
        border.color: theme.line
    }
    Rectangle {
        anchors.fill: parent
        anchors.margins: theme.outline
        radius: Math.max(0, pane.radius - 1)
        color: "transparent"
        visible: theme.glassTint < 1
        border.width: 1
        border.color: theme.glassEdge
        // only the top edge: fade the ring out below the corners
        layer.enabled: visible
        layer.effect: MultiEffect {
            maskEnabled: true
            maskSource: topEdge
        }
    }
    Item {
        id: topEdge
        anchors.fill: parent
        visible: false
        layer.enabled: true
        Rectangle {
            width: parent.width
            height: Math.min(parent.height, pane.radius + 2)
            gradient: Gradient {
                GradientStop { position: 0.0; color: "white" }
                GradientStop { position: 1.0; color: "transparent" }
            }
        }
    }
}
