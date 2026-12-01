// The tiles of MapReveal.layerTiles drawn in world units (MapView.qml), coarse
// ones under fine ones, so a tile that is still loading shows what is under it
// and never an empty square. A tile over cells that look different is cut to
// its cell (an Item that clips, no effect). `loaded` says every tile of the
// wanted level is in, so the map can drop the settled level beneath.
//
// Tiles may not be there yet (JiNX builds them while the game runs): a tile
// that failed to load tries again when `stamp` moves, with "?v=<stamp>" on
// that tile only (a new URL past the image cache), and keeps that URL when it
// is drawn again. Until then what is under it shows (a coarser level, or the
// map's background).
import QtQuick

Item {
    id: tl
    property var tiles: []              // MapReveal.layerTiles
    property bool loaded: false
    property string stamp: ""           // moves when new tiles may be there (the service's assets event)
    property var tried: ({})            // a tile's file -> the stamp it last tried again with (not watched: no rebuild)

    function check() {
        let ok = true
        for (let i = 0; i < rep.count; i++) {
            const it = rep.itemAt(i)
            if (it && it.wanted && it.status !== Image.Ready && it.status !== Image.Error) { ok = false; break }
        }
        loaded = ok
    }
    onTilesChanged: Qt.callLater(check)

    Repeater {
        id: rep
        model: tl.tiles
        Item {
            id: tile
            required property var modelData
            readonly property string file: modelData.base + modelData.path
            property string v: tl.tried[file] || ""
            readonly property bool wanted: modelData.wanted
            readonly property int status: img.status
            x: modelData.clip ? modelData.clip.x : modelData.x
            y: modelData.clip ? modelData.clip.y : modelData.y
            width: modelData.clip ? modelData.clip.w : modelData.size
            height: modelData.clip ? modelData.clip.h : modelData.size
            z: modelData.level
            clip: modelData.clip !== null
            Image {
                id: img
                x: modelData.x - parent.x; y: modelData.y - parent.y
                width: modelData.size; height: modelData.size
                source: tile.file + (tile.v ? "?v=" + tile.v : "")
                asynchronous: true
                cache: true
                smooth: true
                // A tile still loading shows nothing and what is under it stays; no flash of an empty square.
                onStatusChanged: Qt.callLater(tl.check)
            }
            Connections {
                target: tl
                function onStampChanged() {
                    if (img.status !== Image.Error || !tl.stamp) return
                    tl.tried[tile.file] = tl.stamp
                    tile.v = tl.stamp
                }
            }
        }
    }
}
