// The terminal look's page frame: a titled block the page's list sits in,
// clear of the chrome. Off (classic), it draws nothing and every offset is
// what the page used before — so a page anchors to these numbers once and
// looks right under both looks.
//
//   BlockFrame { id: frame; insetTop: page.insetTop; insetBottom: page.insetBottom; title: "songs · 1,284" }
//   ListView { anchors.fill: parent; anchors.topMargin: frame.contentTop; …; topMargin: frame.listTop }
import QtQuick

Panel {
    id: frame
    property real insetTop: 0
    property real insetBottom: 0
    // Where a view inside should start / stop (its anchor margins)…
    // The block touches the chrome: its top line is the prompt bar's bottom
    // line, its bottom line the mini player's top (or the screen's edge).
    readonly property real edgeTop: insetTop > 0 ? insetTop - 1 : 0
    readonly property real edgeBottom: insetBottom > 0 ? insetBottom - 1 : 0
    readonly property real contentTop: theme.terminal ? edgeTop + 1 : 0
    readonly property real contentBottom: theme.terminal ? edgeBottom + 1 : 0
    readonly property real contentSide: theme.terminal ? 1 : 0
    // …and the view's own top / bottom margins (the chrome insets, classic).
    readonly property real listTop: theme.terminal ? 4 : insetTop
    readonly property real listBottom: theme.terminal ? 4 : insetBottom

    titled: false  // the prompt line already says where you are
    // the layered feel: no frame, the rows lie on the ground on hairlines
    visible: theme.terminal && !theme.layered
    anchors.fill: parent
    anchors.topMargin: edgeTop
    anchors.bottomMargin: edgeBottom
}
