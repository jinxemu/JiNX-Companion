// The map: tiles (or a plain grid until they are built), fog over the
// regions not yet revealed, travel points, pins and the player. Drag to pan,
// pinch or wheel to zoom, tap a point for its card, hold an empty spot to
// place a pin.
//
// Layers: a game may have several maps stacked (Sky / Surface / Depths); each has
// its own tiles, points and reveal, and a small switcher at the top right picks
// one (shown only with more than one layer). The map follows the layer the player
// is on when that changes; the zoom is remembered per game and layer.
//
// Tiles: <game folder>/<layer folder>/tiles/<z>/<x>/<y>.png, made later on the device from the
// player's own game files (docs/DESIGN.md, "Map tiles"). Level z splits the square of side
// max(width, height) of map.bounds, from its top-left corner, into 2^z x 2^z
// tiles of tileSize pixels. tiles/meta.json may give {"tileSize", "maxZoom"}.
//
// What it shows is what the game's map shows (MapReveal.js): per cell the
// picture the game picks for the activated towers (the plain one, the hidden
// look from tiles_hidden/, or the one for the subset from tiles_cells/), only
// the points the game has discovered, the area names of revealed regions.
// Every picture is a plain Image: no mask, blur or shader effect, so it
// looks the same on any graphics driver. "Show everything" in the app's
// settings draws the whole map instead.
//
// JiNX may still be building the pictures while the game runs (PROTOCOL.md, "Assets from the
// emulator"): a picture that is not there yet leaves what is under it (a coarser level, the
// map's background) and is tried again when the files' stamp moves, on every layer and inside
// the Depths' lit circles; a quiet line at the bottom left says how far the build is.
import QtQuick
import QtQuick.Shapes
import Barry.Input
import "MapEdge.js" as Edge
import "MapReveal.js" as Reveal
import "MapZoom.js" as Zoom
import "Profiles.js" as Profiles
import "Status.js" as Status

Item {
    id: view
    required property var theme
    required property var link
    property real s: 1
    property url gameUrl: ""           // the game's data folder as a file:// URL
    readonly property var profile: link.profile
    // The layer shown (Profiles.js) and its folder; its files come from the assets event.
    property string layerId: profile.layers[0].id
    readonly property var layerInfo: Profiles.layerById(profile, layerId)
    readonly property url layerUrl: gameUrl.toString() ? gameUrl + (layerInfo.dir ? layerInfo.dir + "/" : "") : ""
    readonly property var layerAssets: link.assets && link.assets.layers ? link.assets.layers[layerId] || null : null
    readonly property url tilesUrl: layerUrl.toString() ? layerUrl + "tiles/" : ""
    readonly property var tilesMeta: layerAssets ? layerAssets.tiles : null   // tiles/meta.json: {tileSize, maxZoom}; null: no tiles
    // Moves when new pictures may be there (a rebuilt folder, or JiNX adding tiles): a picture that failed tries again.
    readonly property string tileStamp: link.assets ? link.assets.stamp + "." + (link.assets.tilesStamp || 0) : ""
    readonly property string buildLine: Status.buildText(link.build)
    signal travelAsked(var point)
    signal pinRemoveAsked(var pin)
    signal pinPlaceAsked(real x, real z, string icon)

    readonly property var map: link.mapData
    readonly property var player: link.player
    // The points on this layer, and whether the player is on it.
    readonly property var points: map ? Profiles.pointsOn(profile, map.points, layerId) : []
    readonly property string playerLayer: player ? Profiles.layerId(profile, player) : ""
    readonly property bool playerHere: player !== null && playerLayer === layerId
    readonly property var pins: map ? Profiles.pinsOn(profile, map.pins, layerId) : []
    readonly property var regions: map ? Profiles.regionsOn(profile, map.regions, layerId) : []
    readonly property var bounds: Profiles.boundsOf(profile, map)
    // A game with closed areas that have no map says so in player.area; one that sends none is always on the map.
    readonly property bool playerOnMap: player !== null && (player.area === undefined || player.area === "overworld")
    readonly property real worldW: bounds[2] - bounds[0]
    readonly property real worldH: bounds[3] - bounds[1]
    readonly property real fitZoom: Math.min(width / worldW, height / worldH)

    // The view is Barry.Input's PanZoomArea's (touch below): one source of truth.
    property alias zoom: pz.zoom       // screen pixels per world unit
    property alias cx: pz.centerX      // the world point at the view's center
    property alias cz: pz.centerY
    property bool follow: true         // keep the player in the middle
    property bool placed: false        // first fit done
    // The card: {kind: "point"|"pin"|"spot", item: ..., x, z}
    property var selected: null
    property bool hasTiles: probe.status === Image.Ready
    readonly property alias card: card
    // The reveal: regions.json + labels.json, tiles_hidden/ and tiles_cells/
    // (all built together), else the whole map as before. `showAll` is the saved option.
    property bool showAll: false
    readonly property url hiddenUrl: layerUrl.toString() ? layerUrl + "tiles_hidden/" : ""
    readonly property var hiddenMeta: layerAssets ? layerAssets.hidden : null
    readonly property url cellsUrl: layerUrl.toString() ? layerUrl + "tiles_cells/" : ""   // the partly revealed cells' pictures
    readonly property var cellsMeta: layerAssets ? layerAssets.cells : null      // its meta.json: {tileSize, maxZoom, masks, variants}
    readonly property var reveal: link.reveals[layerId] || null
    readonly property var revealed: Reveal.revealedSet(regions)
    readonly property bool circleReveal: reveal !== null && reveal.kind === "circles"
    readonly property bool revealOn: !showAll && reveal !== null && !circleReveal && hiddenMeta !== null && cellsMeta !== null && hasTiles
    // The Depths (reveal.json): the hidden look everywhere, the real map in a circle around each Lightroot
    // the game says is on. The radius is the reveal's own, else MapReveal.DEFAULT_LIGHT_RADIUS (a stand-in).
    readonly property bool circleOn: !showAll && circleReveal && hiddenMeta !== null && hasTiles
    readonly property real lightRadius: reveal && reveal.radius ? reveal.radius : Reveal.DEFAULT_LIGHT_RADIUS
    readonly property var litList: circleReveal && map ? Reveal.litCircles(reveal.circles, map.points) : []
    readonly property string litKey: litList.map(c => c.id).join(",")
    property var circles: []
    property var circleTried: ({})      // a lit circle's tile -> the stamp it last tried again with (TileLayer.qml's `tried`)
    readonly property int revealBits: Reveal.revealMask(regions)
    readonly property int labelStep: Reveal.zoomStep(zoom, fitZoom)
    readonly property var labelList: !reveal || !map ? []
        : circleReveal ? Reveal.visibleLabelsLit(reveal.labels, litList, lightRadius, labelStep, showAll)
        : Reveal.visibleLabels(reveal.labels, revealed, labelStep, showAll)

    clip: true

    function sx(x) { return (x - cx) * zoom + width / 2 }
    function sy(z) { return (z - cz) * zoom + height / 2 }
    function wx(px) { return (px - width / 2) / zoom + cx }
    function wz(py) { return (py - height / 2) / zoom + cz }
    // Screen pixels per world unit: the tiles are 3 per unit at full detail,
    // so past 3 the art is scaled up (smoothly). The map opens at `savedZoom` (what
    // the user last set; 0 = none yet) or else at the walk-around start.
    readonly property real maxZoom: 4.5
    readonly property real startZoom: 1.0
    property var zooms: ({})        // the zoom remembered per game and layer (MapZoom.js), from the settings
    property real legacyZoom: 0     // what older versions saved for BotW's map
    readonly property string zoomKey: Zoom.key(link.schema, layerId)
    signal zoomRemembered(string key, real zoom)
    property string rememberKey: ""
    function savedZoom() { return Zoom.lookup(zooms, zoomKey, legacyZoom) }
    // Saved a moment after the zoom settles, not on every pinch frame.
    Timer { id: rememberTimer; interval: 600; onTriggered: view.remember() }
    function remember() {
        rememberTimer.stop()
        if (placed && rememberKey) view.zoomRemembered(rememberKey, zoom)
    }
    function clampZoom(z) { return Zoom.clamp(z, fitZoom * 0.9, maxZoom) }
    function zoomBy(f) { zoom = clampZoom(zoom * f) }
    function pan(dxPx, dyPx) { follow = false; cx += dxPx / zoom; cz += dyPx / zoom; touched() }
    function centerOnPlayer() { follow = true; if (playerHere) { cx = player.x; cz = player.z } }
    // Back to the player (on their layer; the zoom stays): when the map tab opens, when a save has
    // loaded, and after 10 s with the map moved away and left alone. An open card holds it off.
    // The 10 s return pans there (any touch stops it where it is); the others jump.
    function focusPlayer() { panBack.stop(); if (playerLayer && playerLayer !== layerId) showLayer(playerLayer); centerOnPlayer() }
    function panToPlayer() {
        if (!playerHere) { focusPlayer(); return }      // another layer: the switch shows them at once
        panX.to = player.x; panZ.to = player.z
        panBack.restart()
    }
    // Settings open over the map: no touch reaches it and the 10 s return waits.
    property bool paused: false
    onPausedChanged: if (paused) { panBack.stop(); idleTimer.stop() } else touched()
    function touched() { panBack.stop(); if (!follow && !paused) idleTimer.restart() }
    Timer { id: idleTimer; interval: 10000; onTriggered: if (view.visible && !view.paused && !view.follow && view.selected === null) view.panToPlayer() }
    ParallelAnimation {
        id: panBack
        NumberAnimation { id: panX; target: view; property: "cx"; duration: 700; easing.type: Easing.InOutCubic }
        NumberAnimation { id: panZ; target: view; property: "cz"; duration: 700; easing.type: Easing.InOutCubic }
        onFinished: view.centerOnPlayer()
    }
    onFollowChanged: { leftAt = !follow && player ? { x: player.x, z: player.z } : null; if (follow) idleTimer.stop(); else touched() }
    onSelectedChanged: touched()
    onVisibleChanged: if (visible) focusPlayer()
    Connections {
        target: view.link
        function onLoadingChanged() { if (!view.link.loading) view.focusPlayer() }
        function onHelloChanged() { view.focusPlayer() }
    }

    onMapChanged: if (map && !placed && width > 0) firstFit()
    onWidthChanged: { restack(); if (map && !placed && width > 0) firstFit() }
    function firstFit() {
        placed = true
        zoom = Zoom.initial(savedZoom(), startZoom, fitZoom * 0.9, maxZoom)
        if (playerHere) { cx = player.x; cz = player.z } else { cx = (bounds[0] + bounds[2]) / 2; cz = (bounds[1] + bounds[3]) / 2 }
    }
    // Another layer: the old one's zoom is kept, the new one's comes back, and the view goes to
    // the player if they are there, else stays where it is.
    function showLayer(id) {
        if (id === layerId || !profile.layers.some(l => l.id === id)) return
        remember()
        selected = null
        layerId = id
        zoom = Zoom.initial(savedZoom(), startZoom, fitZoom * 0.9, maxZoom)
        rememberKey = ""
        if (playerHere) { follow = true; cx = player.x; cz = player.z } else follow = false
    }
    // The player went to another layer (a sky island, a chasm): the map goes with them.
    onPlayerLayerChanged: if (playerLayer) showLayer(playerLayer)
    // With the map away from the player, walking more than `walkBack` units (4 m; a stick bump moves
    // well under one) from where they stood pans back to them, as the 10 s return does.
    readonly property real walkBack: 4
    property var leftAt: null           // the player's x, z when the map left them
    onPlayerChanged: {
        if (follow) { if (playerHere) { cx = player.x; cz = player.z } leftAt = null; return }
        if (!player) return
        if (!leftAt) { leftAt = { x: player.x, z: player.z }; return }
        if (Math.hypot(player.x - leftAt.x, player.z - leftAt.z) > walkBack && !paused && selected === null
                && !panBack.running && !pz.active)
            panToPlayer()
    }
    // A selection that went away (a pin removed, a point gone) closes its card;
    // a point's card follows the point's newest data.
    Connections {
        target: view.link
        function onMapDataChanged() {
            const sel = view.selected
            if (!sel || !view.map) return
            if (sel.kind === "point") {
                const p = view.map.points.find(q => q.id === sel.item.id)
                view.selected = p ? { kind: "point", item: p } : null
            } else if (sel.kind === "pin") {
                const p = view.map.pins.find(q => q.id === sel.item.id)
                view.selected = p ? { kind: "pin", item: p } : null
            }
        }
    }

    // Which kinds show at this zoom (small ones only when close).
    function shows(p) {
        return Reveal.pointShown(p, showAll) && Profiles.kindShown(profile, p.type, zoom, fitZoom)
    }
    function sizeOf(p) { return Profiles.kindOf(profile, p.type).size * s }

    // The nearest thing to a screen position, within reach of a finger.
    function pick(px, py) {
        let best = null, bestD = 56 * s
        if (map) {
            for (const p of pins) {
                const d = Math.hypot(sx(p.x) - px, sy(p.z) - py)
                if (d < bestD) { bestD = d; best = { kind: "pin", item: p } }
            }
            for (const p of points) {
                if (!shows(p)) continue
                const d = Math.hypot(sx(p.x) - px, sy(p.z) - py)
                if (d < bestD) { bestD = d; best = { kind: "point", item: p } }
            }
        }
        return best
    }
    // Controller: the travel point nearest the middle of the view.
    function pickCenter() {
        if (!map) return
        let best = null, bestD = 1e9
        for (const p of points) {
            if (!p.travel || !shows(p)) continue
            const d = Math.hypot(p.x - cx, p.z - cz)
            if (d < bestD) { bestD = d; best = p }
        }
        if (best) { selected = { kind: "point", item: best }; follow = false; cx = best.x; cz = best.z }
    }
    function selectPoint(id) {
        const p = map ? map.points.find(q => q.id === id) : null
        if (p) showLayer(Profiles.layerId(profile, p))
        if (p) { selected = { kind: "point", item: p }; follow = false; cx = p.x; cz = p.z + 120 / zoom * s }
    }

    Rectangle { anchors.fill: parent; color: view.theme.surface }

    // ---- the world, in world units
    Item {
        id: world
        x: view.width / 2 - view.cx * view.zoom
        y: view.height / 2 - view.cz * view.zoom
        scale: view.zoom
        transformOrigin: Item.TopLeft

        // Plain grid until tiles exist: lines every 500 units.
        Item {
            visible: !view.hasTiles
            Rectangle {
                x: view.bounds[0]; y: view.bounds[1]; width: view.worldW; height: view.worldH
                color: view.theme.a(view.theme.panel, 0.55)
                border.color: view.theme.border
                border.width: 3 / view.zoom
            }
            Repeater {
                model: Math.floor(view.worldW / 500) + 1
                Rectangle {
                    required property int index
                    x: view.bounds[0] + index * 500 - width / 2
                    y: view.bounds[1]
                    width: (index % 2 ? 1 : 2) / view.zoom
                    height: view.worldH
                    color: view.theme.a(view.theme.ink, index % 2 ? 0.06 : 0.12)
                }
            }
            Repeater {
                model: Math.floor(view.worldH / 500) + 1
                Rectangle {
                    required property int index
                    x: view.bounds[0]
                    y: view.bounds[1] + index * 500 - height / 2
                    width: view.worldW
                    height: (index % 2 ? 1 : 2) / view.zoom
                    color: view.theme.a(view.theme.ink, index % 2 ? 0.06 : 0.12)
                }
            }
        }

        // The map's pictures, one per cell as the game picks them (MapReveal.layerTiles).
        TileLayer {
            id: layer
            visible: view.hasTiles
            stamp: view.tileStamp
            onLoadedChanged: Qt.callLater(view.settle)
        }

        // The Depths: the real tiles inside a circle around each lit Lightroot, over the hidden look. Each circle is
        // strips (MapReveal.stripCount), each an Item that clips to its rectangle: plain QML, no mask or shader.
        Repeater {
            model: view.circles
            Item {
                required property var modelData
                Repeater {
                    model: parent.modelData.strips
                    Item {
                        id: strip
                        required property var modelData
                        x: modelData.x
                        y: modelData.y
                        width: modelData.w
                        height: modelData.h
                        clip: true
                        Repeater {
                            model: strip.modelData.tiles
                            Image {
                                id: lit
                                required property var modelData
                                readonly property string file: modelData.base + modelData.path
                                property string v: view.circleTried[file] || ""   // as a TileLayer tile tries again
                                x: modelData.x - strip.x
                                y: modelData.y - strip.y
                                width: modelData.size; height: modelData.size
                                source: file + (v ? "?v=" + v : "")
                                asynchronous: true
                                cache: true
                                smooth: true
                                Connections {
                                    target: view
                                    function onTileStampChanged() {
                                        if (lit.status !== Image.Error || !view.tileStamp) return
                                        view.circleTried[lit.file] = view.tileStamp
                                        lit.v = view.tileStamp
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        // A region the game sent with its own outline (no region data
        // built): fog over it until revealed.
        Repeater {
            model: view.map && !view.revealOn && !view.showAll ? view.regions : []
            Shape {
                required property var modelData
                visible: modelData.polygon !== undefined
                ShapePath {
                    strokeColor: view.theme.a(view.theme.ink, 0.22)
                    strokeWidth: 2 / view.zoom
                    fillColor: modelData.revealed ? "transparent"
                               : view.theme.a(view.theme.background, view.hasTiles ? 0.72 : 0.5)
                    PathPolyline {
                        path: modelData.polygon ? modelData.polygon.map(p => Qt.point(p[0], p[1])).concat([Qt.point(modelData.polygon[0][0], modelData.polygon[0][1])]) : []
                    }
                }
            }
        }
    }

    // Is there a tile pyramid at all?
    Image {
        id: probe
        property string v: ""           // the stamp it tried again with (TileLayer.qml)
        visible: false
        source: view.tilesMeta && view.tilesUrl.toString() ? view.tilesUrl + "0/0/0.png" + (v ? "?v=" + v : "") : ""
    }
    onTileStampChanged: if (probe.status === Image.Error) probe.v = tileStamp

    // The tiles to draw (MapReveal.tileStack): the level that fits the zoom,
    // under it the last level that finished loading (until the wanted one has),
    // and a backdrop two levels up, so there is never a bare square inside
    // the map while tiles load. The lists are rebuilt only when the set of
    // tiles changes, not on every pan frame.
    property int level: 0
    property int settled: -1
    property string stackKey: ""
    function restack() {
        if (!hasTiles || width <= 0) return
        const side = Math.max(worldW, worldH)
        const lv = Reveal.levelFor(zoom, side, tilesMeta.tileSize || 256, tilesMeta.maxZoom)
        const x0 = wx(0), x1 = wx(width), z0 = wz(0), z1 = wz(height)
        const cur = Reveal.tilesAt(lv, bounds, side, x0, z0, x1, z1)
        const key = [layerId, lv, settled, revealOn, revealBits, circleOn ? litKey + "|" + lightRadius + "|" + Reveal.stripCount(lightRadius, zoom) : "", cur.length,
                     cur.length ? cur[0].path + cur[cur.length - 1].path : ""].join("|")
        if (key === stackKey) return
        stackKey = key
        level = lv
        if (settled < 0) settled = lv
        // Set directly, not bound: the layer's loading feeds back into settled.
        if (circleOn) {
            layer.tiles = Reveal.hiddenTiles({ level: lv, settled: settled, bounds: bounds, side: side, x0: x0, z0: z0, x1: x1, z1: z1,
                                               hidden: { base: hiddenUrl.toString(), maxZoom: hiddenMeta.maxZoom } })
            const a = cur[0], b = cur[cur.length - 1]
            circles = cur.length ? Reveal.circleLayers({ level: lv, settled: settled, bounds: bounds, side: side,
                                                         u: [a.x, a.y, b.x + b.size, b.y + b.size], lit: litList, radius: lightRadius, n: Reveal.stripCount(lightRadius, zoom),
                                                         plain: { base: tilesUrl.toString(), maxZoom: tilesMeta.maxZoom } }) : []
            return
        }
        circles = []
        layer.tiles = Reveal.layerTiles({
            level: lv, settled: settled, zoom: zoom, bounds: bounds, side: side, x0: x0, z0: z0, x1: x1, z1: z1,
            R: revealBits, masks: revealOn ? cellsMeta.masks : null, variants: revealOn ? cellsMeta.variants : [],
            plain: { base: tilesUrl.toString(), maxZoom: tilesMeta.maxZoom },
            hidden: revealOn ? { base: hiddenUrl.toString(), maxZoom: hiddenMeta.maxZoom } : null,
            cells: revealOn ? { base: cellsUrl.toString(), maxZoom: cellsMeta.maxZoom, tileSize: cellsMeta.tileSize } : null })
    }
    // The wanted level is fully loaded: it becomes the one kept underneath next time.
    function settle() {
        if (layer.loaded && settled !== level) { settled = level; restack() }
    }
    // zoom, cx and cz change together (the area's one view signal), so this moves the tiles on a pan
    // too; only a new zoom is remembered.
    property real lastZoom: 0
    onZoomChanged: {
        restack()
        if (zoom === lastZoom) return
        lastZoom = zoom
        if (placed) { rememberKey = zoomKey; rememberTimer.restart() }
    }
    onHeightChanged: restack()
    onHasTilesChanged: restack()
    onRevealOnChanged: restack()
    onCircleOnChanged: restack()
    onLitKeyChanged: restack()
    onRevealBitsChanged: restack()
    onCellsMetaChanged: restack()
    onTilesMetaChanged: { settled = -1; restack() }
    onLayerIdChanged: { settled = -1; restack() }

    // ---- points, pins and the player, in screen pixels (they don't scale)
    Repeater {
        model: view.points
        Item {
            id: pt
            required property var modelData
            readonly property bool sel: view.selected && view.selected.kind === "point" && view.selected.item.id === modelData.id
            readonly property bool open: modelData.unlocked && modelData.travel
            visible: view.shows(modelData) || sel
            opacity: Reveal.pointDim(modelData, view.showAll) ? 0.4 : 1
            width: view.sizeOf(modelData)
            height: width
            x: view.sx(modelData.x) - width / 2
            y: view.sy(modelData.z) - height / 2
            z: sel ? 3 : modelData.type === "tower" ? 2 : 1
            // The game's map icon when the theme has one (it brings its own
            // shape); else a disc with the app's line icon.
            readonly property var art: view.theme.image(pt.open ? ["map_" + modelData.type]
                                                                : ["map_" + modelData.type + "_off", "map_" + modelData.type])
            Rectangle {
                visible: pt.art === null
                anchors.centerIn: parent
                width: parent.width + (pt.sel ? 16 : 0) * view.s
                height: width
                radius: width / 2
                color: pt.open ? view.theme.panel : view.theme.a(view.theme.panel, 0.75)
                border.width: (pt.sel ? 5 : 2.5) * view.s
                border.color: pt.sel ? view.theme.select : pt.open ? view.theme.a(view.theme.accent, 0.9) : view.theme.border
            }
            Rectangle {
                visible: pt.art !== null && pt.sel
                anchors.centerIn: parent
                width: parent.width + 22 * view.s
                height: width
                radius: width / 2
                color: "transparent"
                border.width: 5 * view.s
                border.color: view.theme.select
            }
            ThemeIcon {
                anchors.centerIn: parent
                theme: view.theme
                width: pt.art !== null ? parent.width : parent.width * 0.66
                height: width
                opacity: pt.art !== null && !pt.open ? 0.55 : 1
                images: pt.art !== null ? (pt.open ? ["map_" + pt.modelData.type]
                                                   : ["map_" + pt.modelData.type + "_off", "map_" + pt.modelData.type]) : []
                kind: pt.modelData.type
                color: pt.open ? view.theme.accent : view.theme.textDim
                fill: pt.open ? view.theme.a(view.theme.accent, 0.25) : "transparent"
                line: 2
            }
        }
    }
    // Area names of the revealed regions, at the zoom steps the game shows
    // them at. Text outlined in the map's dark so it reads on any tile.
    Repeater {
        model: view.labelList
        Text {
            required property var modelData
            readonly property real px: view.sx(modelData.x)
            readonly property real py: view.sy(modelData.z)
            visible: px > -width && px < view.width + width && py > -height && py < view.height + height
            x: px - width / 2
            y: py - height / 2
            z: 0.5
            text: modelData.name
            color: view.theme.text
            opacity: 0.92
            horizontalAlignment: Text.AlignHCenter
            style: Text.Outline
            styleColor: view.theme.a(view.theme.background, 0.95)
            font { family: view.theme.titleFont; pixelSize: (modelData.type === 6 ? 40 : 24) * view.s; weight: Font.DemiBold
                   letterSpacing: modelData.type === 6 ? 4 * view.s : 0 }
        }
    }
    Repeater {
        model: view.pins
        Item {
            required property var modelData
            readonly property bool sel: view.selected && view.selected.kind === "pin" && view.selected.item.id === modelData.id
            width: (sel ? 64 : 52) * view.s
            height: width
            // The game's marker art says where its map point is (`anchor`, fractions of the image: the game's pin
            // runes, stamps and quest markers are centered on it); without it the point is the pin's tip.
            readonly property var anchor: { const a = view.theme.image(["pin_" + modelData.icon]); return a ? a.anchor : null }
            x: view.sx(modelData.x) - width * (anchor ? anchor[0] : 0.5)
            y: view.sy(modelData.z) - (anchor ? height * anchor[1] : height - 6 * view.s)
            z: 4
            readonly property bool gameArt: view.theme.has("pin_" + modelData.icon)
            // A colored pin (the games' pin colors) without its art: the app's pin in that color.
            readonly property string tint: ({ red: "#e5483a", blue: "#3f7fe0", yellow: "#f2c230", green: "#4cbb52",
                                              purple: "#9b59d0", lightblue: "#5fd0f0" })[modelData.icon] || ""
            ThemeIcon {
                anchors.fill: parent
                theme: view.theme
                images: ["pin_" + parent.modelData.icon]
                kind: "pin"
                color: view.theme.text
                fill: parent.sel ? view.theme.select : parent.tint || view.theme.lit
                line: 1.6
            }
            Glyph {
                visible: parent.modelData.icon !== "pin" && !parent.tint && !parent.gameArt
                x: parent.width * 0.3; y: parent.height * 0.17
                width: parent.width * 0.4; height: width
                kind: Profiles.pinGlyph(parent.modelData.icon)
                color: view.theme.litText
                line: 2.4
            }
        }
    }
    // A spot held for a new pin.
    Rectangle {
        visible: view.selected !== null && view.selected.kind === "spot"
        width: 30 * view.s; height: width; radius: width / 2
        x: visible ? view.sx(view.selected.x) - width / 2 : 0
        y: visible ? view.sy(view.selected.z) - height / 2 : 0
        color: "transparent"
        border.color: view.theme.select
        border.width: 5 * view.s
    }
    // The player.
    Item {
        id: me
        visible: view.playerHere
        width: 76 * view.s
        height: width
        x: view.player ? view.sx(view.player.x) - width / 2 : 0
        y: view.player ? view.sy(view.player.z) - height / 2 : 0
        z: 5
        Rectangle {
            visible: !view.theme.has("player")
            anchors.centerIn: parent
            width: parent.width; height: width; radius: width / 2
            color: view.theme.a(view.theme.accent, 0.22)
            border.color: view.theme.a(view.theme.accent, 0.6)
            border.width: 2 * view.s
        }
        PlayerArrow {
            anchors.fill: parent
            theme: view.theme
            facing: view.player ? view.player.facing : 0
        }
    }

    // ---- touch: Barry.Input's PanZoomArea pans, pinches and flings the view (the Launcher's touch
    // rules, GESTURES.md); the map only says what a tap or a hold means. Moving it leaves the player.
    PanZoomArea {
        id: pz
        anchors.fill: parent
        interactive: !view.paused
        zoom: 0.25
        minZoom: view.fitZoom * 0.9
        maxZoom: view.maxZoom
        onMovingChanged: { if (moving) view.follow = false; view.touched() }
        onTapped: (x, y) => {
            view.touched()
            view.selected = view.pick(x, y)
        }
        onLongPressed: (x, y) => {
            if (!view.profile.pinEdit) return      // a game that lets the app change no pins has no spot to hold
            const p = pz.mapToContent(x, y)
            view.selected = { kind: "spot", x: p.x, z: p.y }
        }
    }

    // ---- on top: where the player is
    Frame {
        id: where
        visible: view.playerHere && whereText.text !== ""
        theme: view.theme; s: view.s
        x: 20 * view.s; y: 20 * view.s
        height: 64 * view.s
        width: whereText.implicitWidth + 48 * view.s
        images: ["chip", "panel"]
        color: view.theme.a(view.theme.panel, 0.92)
        Text {
            id: whereText
            anchors.centerIn: parent
            text: view.player ? (!view.playerOnMap ? "Inside: no map here" : view.player.region || "") : ""
            color: view.theme.text
            font { family: view.theme.font; pixelSize: 28 * view.s; weight: Font.DemiBold }
        }
    }
    Frame {
        visible: (!view.hasTiles || view.buildLine !== "") && view.selected === null
        theme: view.theme; s: view.s
        anchors.left: parent.left; anchors.bottom: parent.bottom
        anchors.margins: 20 * view.s
        height: 56 * view.s
        width: noTiles.width + 40 * view.s
        images: ["chip", "panel"]
        color: view.theme.a(view.theme.panel, 0.92)
        borderWidth: 0
        Text {
            id: noTiles
            anchors.centerIn: parent
            width: Math.min(implicitWidth, view.width - 80 * view.s)
            elide: Text.ElideRight
            text: view.buildLine || "Map art not built yet: showing a grid"
            color: view.link.build && view.link.build.state === "failed" ? view.theme.bad : view.theme.textDim
            font { family: view.theme.font; pixelSize: 24 * view.s }
        }
    }
    // The player off the view: a dark circle at the edge, on the line to
    // them, with their arrow in it. Tap: back to the player. It keeps clear
    // of the card and the place chip.
    readonly property real markerSize: 88 * s
    readonly property var edge: {
        if (!playerHere || !playerOnMap || width <= 0) return null
        const r = markerSize / 2 + 8 * s, m = r + 4 * s
        const inset = { l: m, t: m, r: m, b: m + (card.visible ? height - card.y : 0) }
        let p = Edge.edgeMarker(width, height, cx, cz, zoom, player.x, player.z, inset)
        if (!p) return null
        return Edge.clearOf(p, { l: where.x, t: where.y, r: where.x + where.width, b: where.y + where.height }, r, width, height, inset)
    }
    Frame {
        id: away
        visible: view.edge !== null
        theme: view.theme; s: view.s
        width: view.markerSize; height: width
        radius: width / 2
        x: view.edge ? view.edge.x - width / 2 : 0
        y: view.edge ? view.edge.y - height / 2 : 0
        z: 6
        images: []
        color: view.theme.a(view.theme.panel, 0.96)
        borderWidth: 3 * view.s
        PlayerArrow {
            anchors.centerIn: parent
            width: parent.width * 0.78; height: width
            theme: view.theme
            facing: view.player ? view.player.facing : 0
        }
        TapHandler { onTapped: view.centerOnPlayer() }
    }

    // ---- the layers: a small switcher, only for a game that has more than one. A dot marks the one
    // the player is on.
    Row {
        id: layerSwitch
        visible: view.profile.layers.length > 1
        anchors.right: parent.right; anchors.top: parent.top
        anchors.margins: 20 * view.s
        spacing: 8 * view.s
        z: 7
        Repeater {
            model: view.profile.layers
            Frame {
                id: layerTab
                required property var modelData
                readonly property bool on: modelData.id === view.layerId
                theme: view.theme; s: view.s
                width: tabText.implicitWidth + 44 * view.s + (view.playerLayer === modelData.id ? 22 * view.s : 0)
                height: 64 * view.s
                images: on ? ["tabActive", "tab", "chip", "panel"] : ["tab", "chip", "panel"]
                color: on ? view.theme.lit : view.theme.a(view.theme.panel, 0.92)
                borderColor: on ? view.theme.accent : view.theme.border
                Row {
                    anchors.centerIn: parent
                    spacing: 10 * view.s
                    Text {
                        id: tabText
                        anchors.verticalCenter: parent.verticalCenter
                        text: layerTab.modelData.name
                        color: layerTab.on ? view.theme.litText : view.theme.text
                        font { family: view.theme.font; pixelSize: 26 * view.s; weight: Font.DemiBold }
                    }
                    Rectangle {
                        visible: view.playerLayer === layerTab.modelData.id
                        anchors.verticalCenter: parent.verticalCenter
                        width: 12 * view.s; height: width; radius: width / 2
                        color: view.theme.accent
                    }
                }
                TapHandler { onTapped: view.showLayer(layerTab.modelData.id) }
            }
        }
    }

    // ---- the card for what is selected
    MapCard {
        id: card
        z: 10
        theme: view.theme
        link: view.link
        s: view.s
        selected: view.selected
        player: view.player
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: 20 * view.s
        onCloseAsked: view.selected = null
        onTravelAsked: p => view.travelAsked(p)
        onPinRemoveAsked: p => view.pinRemoveAsked(p)
        onPinPlaceAsked: (x, z, icon) => view.pinPlaceAsked(x, z, icon)
    }
}
