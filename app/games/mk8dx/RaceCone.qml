// The followed racer's facing cone on the overview: a wedge fanning out from the racer's face in the direction it faces.
// `heading` is degrees clockwise from up; the item is centered on the racer's point (the caller sets x and y to that point
// minus reach), so it turns around the face.
import QtQuick
import QtQuick.Shapes

Item {
    id: cone
    property real heading: 0
    property real reach: 100
    property color color: "#f2c230"
    width: reach * 2
    height: width
    rotation: heading

    Shape {
        anchors.fill: parent
        ShapePath {
            fillColor: Qt.rgba(cone.color.r, cone.color.g, cone.color.b, 0.55)
            strokeColor: Qt.rgba(cone.color.r, cone.color.g, cone.color.b, 0.9)
            strokeWidth: Math.max(1, cone.reach * 0.02)
            joinStyle: ShapePath.RoundJoin
            startX: cone.reach
            startY: cone.reach
            PathLine { x: cone.reach - cone.reach * 0.53; y: cone.reach - cone.reach * 0.848 }
            PathArc {
                x: cone.reach + cone.reach * 0.53
                y: cone.reach - cone.reach * 0.848
                radiusX: cone.reach
                radiusY: cone.reach
            }
            PathLine { x: cone.reach; y: cone.reach }
        }
    }
}
