// An icon: an image file (`source`, e.g. an item icon) or the game theme's
// image for the first of `images` it has, else the app's own line icon
// (Glyph `kind`, in `color`).
import QtQuick

Item {
    id: ic
    required property var theme
    property url source: ""
    property var images: []
    property string kind: "dot"
    property color color: theme.icon
    property color fill: "transparent"
    property real line: 1.8

    readonly property var art: images.length ? theme.image(images) : null
    readonly property url url: source.toString() ? source : art ? art.url : ""
    readonly property bool showsArt: img.status === Image.Ready

    Image {
        id: img
        anchors.fill: parent
        source: ic.url
        visible: ic.showsArt
        asynchronous: true
        cache: true
        smooth: true
        mipmap: true
        fillMode: Image.PreserveAspectFit
    }
    Glyph {
        anchors.fill: parent
        visible: !ic.showsArt
        kind: ic.kind
        color: ic.color
        fill: ic.fill
        line: ic.line
    }
}
