// The selection frame around what is chosen: the game theme's cursor
// ("select", a 9-slice), else a bright outline. It fills its parent, a little
// outside it (`out`), and takes no touches.
import QtQuick

Frame {
    id: sel
    property real out: 4 * s
    anchors.fill: parent
    anchors.margins: -out
    images: ["select"]
    color: "transparent"
    borderColor: theme.select
    borderWidth: 4 * s
    radius: theme.radius + out
    z: 2
}
