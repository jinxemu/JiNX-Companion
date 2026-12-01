// A panel, button or slot: the game theme's 9-slice image for the first of
// `images` the theme has, else a plain rounded rectangle in the given colors.
// Children go on top.
import QtQuick

Item {
    id: f
    required property var theme
    property real s: 1
    property var images: []             // theme image names, the first one present wins
    property color color: theme.panel
    property color borderColor: theme.border
    property real borderWidth: 2 * s
    property real radius: theme.radius
    property real artOpacity: 1

    readonly property var art: images.length ? theme.image(images) : null
    readonly property bool showsArt: art !== null && img.status === Image.Ready

    Rectangle {
        anchors.fill: parent
        visible: !f.showsArt
        radius: f.radius
        color: f.color
        border.color: f.borderColor
        border.width: f.borderWidth
    }
    // The art in its own pixels, scaled to the screen, so its borders keep
    // their thickness relative to the rest of the app.
    Item {
        visible: f.showsArt
        opacity: f.artOpacity
        width: f.width / f.s
        height: f.height / f.s
        scale: f.s
        transformOrigin: Item.TopLeft
        BorderImage {
            id: img
            anchors.fill: parent
            asynchronous: true
            smooth: true
            cache: true
            source: f.art ? f.art.url : ""
            border.left: f.art && f.art.slice ? f.art.slice[0] : 0
            border.top: f.art && f.art.slice ? f.art.slice[1] : 0
            border.right: f.art && f.art.slice ? f.art.slice[2] : 0
            border.bottom: f.art && f.art.slice ? f.art.slice[3] : 0
        }
    }
}
