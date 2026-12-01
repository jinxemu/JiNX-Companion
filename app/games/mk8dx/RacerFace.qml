// A racer's face, on the map and on a standings plate: the game's own icon when the data folder has it
// (racers/<driver>_<variant>.png), else a round marker of the app's own (a plain disk in a color of the slot with a white
// rim; a driver whose icons the game does not have, a Mii, looks like this too). Never invented game art.
import QtQuick

Item {
    id: face
    property url source: ""
    property int slot: 0
    property color tint: Qt.hsla((slot * 0.618) % 1, 0.55, 0.52, 1)
    width: 40
    height: width
    readonly property bool art: img.status === Image.Ready

    Image {
        id: img
        anchors.fill: parent
        source: face.source
        asynchronous: true
        smooth: true
        fillMode: Image.PreserveAspectFit
        visible: face.art
    }
    Rectangle {
        visible: !face.art
        anchors.fill: parent
        radius: width / 2
        color: face.tint
        border.width: Math.max(1, face.width * 0.07)
        border.color: Qt.rgba(1, 1, 1, 0.9)
    }
}
