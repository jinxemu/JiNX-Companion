// How much of a recipe is carried, as a shape and not as text or color alone:
// a filled disc = everything, a half-filled disc = some, an empty ring = none.
// (RecipesView.qml; the legend is in the tab's help.)
import QtQuick
import QtQuick.Shapes

Item {
    id: m
    property int level: 0               // 0 none, 1 some, 2 all
    property color color: "white"
    property real line: 2
    implicitWidth: 36
    implicitHeight: 36

    Shape {
        width: 24
        height: 24
        transform: Scale { xScale: m.width / 24; yScale: m.height / 24 }
        ShapePath {
            strokeColor: "transparent"
            fillColor: m.level > 0 ? m.color : "transparent"
            PathSvg {
                path: m.level === 2 ? "M3.5 12 A8.5 8.5 0 1 0 20.5 12 A8.5 8.5 0 1 0 3.5 12 Z"
                    : m.level === 1 ? "M12 3.5 A8.5 8.5 0 0 0 12 20.5 Z" : "M0 0"
            }
        }
        ShapePath {
            strokeColor: m.color
            strokeWidth: m.line * 24 / Math.max(1, m.width)
            fillColor: "transparent"
            PathSvg { path: "M3.5 12 A8.5 8.5 0 1 0 20.5 12 A8.5 8.5 0 1 0 3.5 12 Z" }
        }
    }
}
