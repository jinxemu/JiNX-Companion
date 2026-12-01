// The player's arrow, turned to the facing direction: the game's own arrow
// when the theme has it (it points up at facing 0), else a plain one. Fills
// its parent's box; the map's player and the off-screen marker both use it.
import QtQuick
import QtQuick.Shapes

Item {
    id: a
    required property var theme
    property real facing: 0
    readonly property bool gameArt: theme.has("player")

    ThemeIcon {
        visible: a.gameArt
        anchors.fill: parent
        theme: a.theme
        images: ["player"]
        rotation: a.facing
    }
    Shape {
        visible: !a.gameArt
        anchors.centerIn: parent
        width: 24; height: 24
        scale: a.width / 24 * 0.78
        rotation: a.facing
        ShapePath {
            strokeColor: a.theme.text
            strokeWidth: 1.4
            fillColor: a.theme.accent
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: "M12 2 L20 21 L12 16.5 L4 21 Z" }
        }
    }
}
