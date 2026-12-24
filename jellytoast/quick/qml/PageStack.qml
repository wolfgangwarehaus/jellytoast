// A stack of pages with the app's push / pop moves. Main has two: `stack`, the
// sections, and `aside`, what was opened from one on the phone. The pages read
// what they need of where they lie from here (StackView.view).
import QtQuick
import QtQuick.Controls

StackView {
    id: view
    // What floats over the top and the foot: pages keep their content clear of it.
    property real insetTop: 0
    property real insetBottom: 0
    // Beside what was opened from it: its pages are lists, and `openKey`
    // ("album:<id>") is the row that's open.
    property bool listPane: false
    property string openKey: ""
    // Holds what was opened, over its list (or beside it).
    property bool over: false
    clip: true

    pushEnter: Transition {
        ParallelAnimation {
            NumberAnimation { property: "x"; from: view.width * 0.3; to: 0; duration: theme.slow; easing.type: Easing.OutCubic }
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 160 }
        }
    }
    pushExit: Transition {
        NumberAnimation { property: "opacity"; from: 1; to: 0; duration: 160 }
    }
    popEnter: Transition {
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 160 }
    }
    popExit: Transition {
        ParallelAnimation {
            NumberAnimation { property: "x"; from: 0; to: view.width * 0.3; duration: 200; easing.type: Easing.InCubic }
            NumberAnimation { property: "opacity"; from: 1; to: 0; duration: 200 }
        }
    }
}
