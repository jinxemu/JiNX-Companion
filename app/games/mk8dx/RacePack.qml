// The race screen of Mario Kart 8 Deluxe (Profiles.js, pack "mk8dx"; docs/PROTOCOL-MK8DX.md, "The bottom screen"), after
// Mario Kart 7's bottom screen. main.qml loads it into the body with a Loader (setSource gives it the app, the theme, the
// link and the settings). Everything it shows comes from the game's state (link.race, link.racers) and the game's files
// the service reads from dataDir/mk8dx-1/ (link.assets.mk8dx; docs/ASSETS-MK8DX.md); what the files lack the screen draws
// in the app's own plain look, never invented game art.
//
//   - the map: the course's picture in one of two views, switched by a tap anywhere on it (Barry.Input's PanZoomArea gives the
//     tap, as on the Zelda map; there is no pan, no pinch and no button): "zoom" (a race starts in it; the picture at a fixed
//     close scale, centered on the followed racer, turned so that racer faces up) and "overview" (the whole course, fixed
//     orientation, a facing cone on the followed racer). Every racer with a position is a face, the followed one on top.
//   - the standings strip on the left (a plate per racer: rank, face, first held item; the followed racer's in the player
//     color; plates slide when ranks swap), hidden until the race is on
//   - lap and coins top right, the course banner during the intro
// The start line has no marker: neither camera.json nor the state says where it is (docs/ASSETS-MK8DX.md), so the overview
// shows none until the assets have a point for it.
// The logic (projection, views, smoothing, standings) is RaceMap.js, which tools/selftest.py tests; no controller or key
// input, and no close, zoom or locate buttons: Barry's menu closes the app.
import QtQuick
import Barry.Input
import "../../Status.js" as Status
import "RaceMap.js" as Race

Item {
    id: pack
    required property var host        // main.qml's root: s, gameUrl and its actions
    required property var theme
    required property var link
    required property var prefs       // the app's Settings (not used here)

    readonly property real s: host.s
    clip: true

    // ---- what the game says
    readonly property var race: link.race
    readonly property var racers: link.racers
    readonly property var mk: link.assets && link.assets.mk8dx ? link.assets.mk8dx : null
    readonly property bool inRace: race !== null && race !== undefined && race.scene === "race"
    readonly property var info: inRace ? Race.courseMap(race, mk) : null           // {map, camera}, or null: standings alone
    readonly property bool flip: Race.flipped(link.profile, race)
    readonly property var chief: Race.followed(racers)                              // the followed racer
    readonly property int chiefSlot: chief ? chief.slot : -1
    readonly property var size: ({ w: width, h: height })
    readonly property string stamp: link.assets && link.assets.stamp ? "?v=" + link.assets.stamp : ""
    function fileUrl(rel) { return rel ? host.gameUrl + rel + stamp : "" }

    // ---- the look: the game's theme.json names, else the app's own
    function playerColor(n) {
        const c = theme.colors["player" + n]
        return c ? c : "#f2c230"
    }
    readonly property color mine: playerColor(1)
    FontLoader { id: raceFont; source: pack.theme.fonts.race ? pack.theme.themeUrl(pack.theme.fonts.race) : "" }
    FontLoader { id: textFont; source: pack.theme.fonts.text ? pack.theme.themeUrl(pack.theme.fonts.text) : "" }
    readonly property string raceFontName: raceFont.status === FontLoader.Ready ? raceFont.name : ""
    readonly property string textFontName: textFont.status === FontLoader.Ready ? textFont.name : ""
    readonly property var coinArt: theme.image(["coin"])

    // ---- the view
    property string viewKind: "zoom"            // "zoom" | "overview"; back to zoom at each new race
    property var lastRace: null
    function toggle() { viewKind = Race.toggleView(viewKind) }
    onRaceChanged: {
        if (Race.newRace(lastRace, race)) {
            viewKind = "zoom"
            sm = null
            lastCenter = null
            plates = null
        }
        lastRace = race
    }

    // Where everything is drawn: the newest goal (RaceMap.target), the smoothed state that moves toward it every frame, and
    // the view built from it.
    readonly property var goal: info ? Race.target(info.camera, flip, racers, chiefSlot) : ({ racers: {}, deg: null })
    property var sm: null
    property var lastCenter: null
    property var view: ({ cx: 0, cy: 0, scale: 1, rotation: 0, sx: 0, sy: 0 })
    property real nowMs: 0
    function step(dt) {
        nowMs = Date.now()
        if (!info) return
        sm = Race.smooth(sm, goal, dt, Race.snapDistance(info.camera))
        const c = chiefSlot >= 0 ? sm.racers[chiefSlot] : undefined
        if (c) lastCenter = c
        // The overview fits the free area beside the standings strip (the whole screen while the strip is hidden) and slides
        // between the two; it keeps moving while the zoom shows, so a tap changes the view and nothing else. The zoom stays
        // centered on the whole screen.
        const left = strip ? stripEdge : 0
        const corner = Race.countersShown(race) ? counterBox : null
        ov = Race.approachView(ov, Race.overviewView(info.camera, flip, size, Race.overviewRect(info.camera, flip, size, left, corner)), dt, Race.constants().viewTau)
        if (viewKind === "zoom" && lastCenter) view = Race.zoomView(info.camera, size, lastCenter.u, lastCenter.v, sm.deg)
        else view = ov
    }
    property var ov: null
    FrameAnimation { running: pack.visible && pack.info !== null; onTriggered: pack.step(frameTime) }
    onInfoChanged: { sm = null; lastCenter = null }
    onViewKindChanged: if (info) step(0)
    onWidthChanged: if (info) step(0)
    onHeightChanged: if (info) step(0)

    // ---- the map
    Rectangle { anchors.fill: parent; color: pack.theme.background }
    Item {
        id: stage
        visible: pack.info !== null
        // The picture's pixels, drawn so that the view's center is at the middle of the screen, scaled and turned about it.
        x: pack.view.sx
        y: pack.view.sy
        scale: pack.view.scale
        rotation: pack.view.rotation
        transformOrigin: Item.TopLeft
        Image {
            x: -pack.view.cx
            y: -pack.view.cy
            width: pack.info ? pack.info.camera.width : 1
            height: pack.info ? pack.info.camera.height : 1
            source: pack.info ? pack.fileUrl(pack.info.map) : ""
            mirror: pack.flip
            asynchronous: true
            smooth: true          // linear filtering, and mipmaps below so the overview's reduction stays clean
            mipmap: true
        }
    }

    // A tap anywhere on the map toggles the view (Barry.Input's tap, as MapView's). Nothing else moves it: the pan and the
    // pinch of the area are not used (the zoom stays where it is, and the view is computed from the race, not from the area).
    PanZoomArea {
        anchors.fill: parent
        zoom: 1
        minZoom: 1
        maxZoom: 1
        onTapped: pack.toggle()
    }

    // ---- the racers, back to front, the followed one on top; the cone under the followed racer's face
    readonly property var drawn: Race.drawOrder(racers, chiefSlot)
    readonly property real faceSize: Race.iconSize(viewKind, size)
    Repeater {
        model: 12
        Item {
            id: dot
            required property int index
            readonly property var racer: { for (const r of pack.racers) if (r && r.slot === index) return r; return null }
            readonly property var at: pack.sm && pack.info ? pack.sm.racers[index] : undefined
            readonly property var pos: at ? Race.toScreen(pack.view, pack.size, at) : ({ x: 0, y: 0 })
            readonly property int order: pack.drawn.indexOf(index)
            visible: pack.info !== null && at !== undefined && racer !== null
            x: pos.x - pack.faceSize / 2
            y: pos.y - pack.faceSize / 2
            width: pack.faceSize
            height: width
            z: order
            RacerFace {
                anchors.fill: parent
                slot: dot.index
                source: dot.racer ? pack.fileUrl(Race.faceIcon(pack.mk, dot.racer)) : ""
            }
        }
    }
    RaceCone {
        // Overview only (in the zoom view the heading is up already); under the followed racer's face, over the others.
        visible: pack.info !== null && pack.viewKind === "overview" && pack.chiefSlot >= 0 && pack.sm !== null
                 && pack.sm.deg !== null && pack.sm.racers[pack.chiefSlot] !== undefined
        readonly property var at: visible ? Race.toScreen(pack.view, pack.size, pack.sm.racers[pack.chiefSlot]) : ({ x: 0, y: 0 })
        reach: pack.faceSize * 1.4
        x: at.x - reach
        y: at.y - reach
        heading: visible ? Race.screenHeading(pack.view, pack.sm.deg) : 0
        color: pack.mine
        z: Math.max(0, pack.drawn.length - 0.5)
    }

    // ---- the standings strip (hidden until the race is on)
    property var plates: null
    onRacersChanged: plates = Race.plateStep(plates, racers, Date.now())
    readonly property bool strip: Race.standingsShown(race)
    readonly property real plateGap: 6 * s
    readonly property real stripEdge: 14 * s + plateH * 4.0 + 16 * s          // the strip's right edge, and a gap
    readonly property var counterBox: ({ w: 26 * s + 290 * s, h: 60 * s + 190 * s })
    readonly property real plateH: Math.max(24 * s, Math.min(96 * s, (height - 24 * s - 11 * plateGap) / 12))
    Item {
        id: strip
        z: 100
        x: 14 * pack.s
        y: 12 * pack.s
        width: parent.width * 0.5
        height: parent.height - 24 * pack.s
        visible: opacity > 0.01
        opacity: pack.strip ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 220 } }
        Repeater {
            model: 12
            RacePlate {
                id: pl
                required property int index
                readonly property var racer: { for (const r of pack.racers) if (r && r.slot === index) return r; return null }
                readonly property int row: pack.plates && pack.plates.rows[index] !== undefined ? pack.plates.rows[index] : -1
                readonly property var held: Race.plateItem(racer)
                visible: racer !== null && row >= 0
                theme: pack.theme
                height: pack.plateH
                y: Math.max(0, row) * (pack.plateH + pack.plateGap)
                z: Race.plateZ(pack.plates, index, pack.nowMs)
                // The plates slide past each other when ranks swap.
                Behavior on y { NumberAnimation { duration: 380; easing.type: Easing.OutCubic } }
                rank: racer ? racer.rank : 0
                slot: index
                mine: index === pack.chiefSlot
                playerColor: pack.mine
                numberFont: pack.raceFontName
                faceSource: racer ? pack.fileUrl(Race.faceIcon(pack.mk, racer)) : ""
                heldItem: held
                itemSource: held && held.state === "held" ? pack.fileUrl(Race.itemIcon(pack.mk, held.kind)) : ""
                itemName: held && held.state === "held" && pack.mk && pack.mk.items[held.kind] && pack.mk.items[held.kind].name
                          ? pack.mk.items[held.kind].name : held && held.state === "held" ? String(held.kind).replace(/_/g, " ") : ""
            }
        }
    }

    // ---- lap and coins, top right, for the followed racer
    readonly property var counts: Race.counters(race, chief)
    RaceCounters {
        visible: Race.countersShown(pack.race) && pack.chief !== null
        z: 100
        anchors.right: parent.right
        anchors.rightMargin: 26 * pack.s
        y: 60 * pack.s
        theme: pack.theme
        s: pack.s
        lap: pack.counts.lap
        coins: pack.counts.coins
        coinSource: pack.coinArt ? pack.coinArt.url : ""
        numberFont: pack.raceFontName
    }

    // ---- the course banner of the intro
    readonly property var bannerInfo: Race.banner(race, mk)
    RaceBanner {
        visible: opacity > 0.01
        z: 101
        opacity: Race.bannerShown(pack.race) ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 260 } }
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 40 * pack.s
        width: Math.min(parent.width - 60 * pack.s, 980 * pack.s)
        theme: pack.theme
        s: pack.s
        course: pack.bannerInfo.course
        cup: pack.bannerInfo.cup
        cc: pack.bannerInfo.cc
        cupSource: pack.fileUrl(pack.bannerInfo.cupIcon)
        titleFont: pack.theme.fonts.title ? pack.theme.titleFont : ""
        textFont: pack.textFontName
    }

    // ---- nothing to draw: no race yet, or a course the game files have no map for
    Text {
        visible: !pack.inRace
        anchors.centerIn: parent
        text: "Waiting for a race"
        color: pack.theme.textDim
        font { family: pack.theme.font; pixelSize: 40 * pack.s }
    }
    Rectangle {
        // A race on a course with no map picture in the data folder (not built yet, or the game has none for it): the standings
        // and counters alone, and a quiet line saying why.
        visible: pack.inRace && pack.info === null
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: 20 * pack.s
        height: 56 * pack.s
        width: noMap.implicitWidth + 40 * pack.s
        radius: pack.theme.radius
        color: pack.theme.a(pack.theme.panel, 0.92)
        Text {
            id: noMap
            anchors.centerIn: parent
            readonly property string build: Status.buildText(pack.link.build)
            text: build !== "" ? build : "No map for this course"
            color: pack.link.build && pack.link.build.state === "failed" ? pack.theme.bad : pack.theme.textDim
            font { family: pack.theme.font; pixelSize: 24 * pack.s }
        }
    }

    // ---- for screenshots and tests (tools/render): the same paths a tap takes
    function demo(scene) {
        if (scene === "race-overview" && viewKind !== "overview") toggle()
    }
}
