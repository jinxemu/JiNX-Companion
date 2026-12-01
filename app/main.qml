// JiNX Companion: the game's map and inventory on the handheld's second screen,
// with actions (travel, eat, equip, hold, drop, pins) carried out by the
// game's own menus. It talks to the game through its service and the
// emulator's companion channel (PROTOCOL.md); it shows only what the game
// reports and never changes anything on its own guess.
//
// Touch: the tabs at the top switch Map / Inventory / Recipes.
// Controller or keyboard (when Barry Launcher routes them to the app; docs/DESIGN.md):
//   Tab, F1/F2/F3      switch view (L1/R1); Tab goes round Map, Inventory, Recipes
//   PageUp/PageDown    Map: zoom; Inventory: category; Recipes: a page of dishes
//   arrows             Map: pan; Inventory: move; in a card or the actions: choose; Recipes: up/down
//   Return/Space       A: Map: the travel point nearest the middle, then its button;
//                         Inventory: to the actions, then the action; Recipes: Hold ingredients
//   Escape/Backspace   B: back (close a card, the actions, the help); the app has no close of its own,
//                         Barry's menu closes it
import QtQuick
import QtCore
import "Cooking.js" as Cooking
import "MapZoom.js" as Zoom
import "Status.js" as Status
import "Food.js" as Food
import "Profiles.js" as Profiles

Rectangle {
    id: app
    required property var barry
    readonly property real s: barry.scale
    color: gt.background
    focus: true

    property string viewName: "map"
    // A confirm dialog: {title, text, ok, kind, run}
    property var confirm: null
    property bool settingsOpen: false
    // The Zelda pack's views (games/zelda/ZeldaPack.qml), for the keys, the scenes and the settings; null in any other pack.
    readonly property var mapView: packLoader.item && packLoader.item.mapView ? packLoader.item.mapView : null
    readonly property var invView: packLoader.item && packLoader.item.invView ? packLoader.item.invView : null
    readonly property var recipesView: packLoader.item && packLoader.item.recipesView ? packLoader.item.recipesView : null

    // The map's zoom per game and layer (MapZoom.js) and "Show everything", kept between runs in the
    // app's own data folder. mapZoom is what older versions saved, for BotW's map.
    Settings {
        id: prefs
        location: app.barry.dataDirUrl ? app.barry.dataDirUrl + "settings.ini" : ""
        property real mapZoom: 0
        property string mapZooms: "{}"
        property bool mapAll: false        // the map's "Show everything"
    }
    // The game's own data folder (dataDir/<game>/, service.py).
    readonly property url gameUrl: app.barry.dataDirUrl ? app.barry.dataDirUrl + link.profile.dir + "/" : ""
    // A folder that cannot be written costs the memory, never the map.
    function rememberZoom(key, z) {
        try { prefs.mapZooms = Zoom.store(prefs.mapZooms, key, z) } catch (e) { console.warn("zoom not saved:", e) }
    }
    GameTheme {
        id: gt
        assets: link.assets
        dataDirUrl: app.gameUrl
        s: app.s
    }
    Companion {
        id: link
        serviceUrl: app.barry.serviceUrl || ""
        token: app.barry.serviceToken || ""
    }

    // ---- actions: every one goes through link.command; the result shows
    // in the banner, the new state comes from the game.
    function setShowAll(on) {
        try { prefs.mapAll = on } catch (e) { console.warn("option not saved:", e) }
    }
    function travel(p) {
        confirm = { title: "Travel to " + p.name + "?", text: "The game opens its map and travels there.",
                    ok: "Travel", kind: "primary", run: function () { link.command("travel", { point: p.id }, "Travel to " + p.name) } }
    }
    function itemAction(action, it, count) {
        const nm = it.name || "item"         // a game's items have no name until the asset tool has made items.json
        const label = Food.verb(it, action) + " " + nm      // the game's word for this item ("Drink Hasty Elixir")
                      + (action === "hold" && count > 1 ? " ×" + count : "")
        const args = action === "hold" ? { item: it.key, count: count } : { item: it.key }
        // An item the game asks about reaches "eat" only through the question (InventoryView eatAsk): the answer rides along.
        if (action === "eat" && it.confirm === true) args.confirmed = true
        if (action === "drop")
            confirm = { title: Food.verb(it, "drop") + " " + nm + "?", text: "It lands next to the player in the game.", ok: Food.verb(it, "drop"), kind: "danger",
                        run: function () { link.command("drop", args, label) } }
        else
            link.command(action, args, label)
    }

    // ---- header: views and the connection dot
    Item {
        id: header
        z: 5
        readonly property bool tabless: link.profile.pack !== "" && link.profile.views.length === 0
        width: parent.width
        // A pack with no tabs (the race screen; not the neutral cover, which has no pack) gives the whole screen to its own; the connection dot still shows in the corner.
        height: header.tabless ? 0 : 112 * app.s
        Frame {
            visible: !header.tabless
            anchors.fill: parent
            theme: gt; s: app.s
            images: ["topBar"]
            color: gt.panel
            borderWidth: 0
            radius: 0
        }
        Rectangle {
            visible: !gt.has("topBar") && !header.tabless
            anchors.bottom: parent.bottom; width: parent.width; height: 2 * app.s; color: gt.border
        }

        // The tabs take the header's width, less the dot's corner.
        Row {
            id: tabs
            x: 20 * app.s
            anchors.verticalCenter: parent.verticalCenter
            spacing: 12 * app.s
            readonly property real tabWidth: (header.width - 20 * app.s - 80 * app.s - (link.profile.views.length - 1) * spacing) / Math.max(1, link.profile.views.length)
            Repeater {
                model: link.profile.views
                Frame {
                    id: viewTab
                    required property var modelData
                    readonly property bool on: app.viewName === modelData.id
                    theme: gt; s: app.s
                    width: tabs.tabWidth
                    height: 84 * app.s
                    images: on ? ["tabActive", "tab"] : tabTap.pressed ? ["tabPressed", "tab"] : ["tab"]
                    color: on ? gt.lit : tabTap.pressed ? gt.pressed : gt.raised
                    borderColor: on ? gt.accent : gt.border
                    Row {
                        anchors.centerIn: parent
                        spacing: 10 * app.s
                        ThemeIcon {
                            anchors.verticalCenter: parent.verticalCenter
                            theme: gt
                            width: 38 * app.s; height: width
                            images: viewTab.modelData.i
                            kind: viewTab.modelData.g
                            color: viewTab.on ? gt.litText : gt.icon
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: viewTab.modelData.t
                            color: viewTab.on ? gt.litText : gt.text
                            font { family: gt.titleFont; pixelSize: 30 * app.s; weight: Font.DemiBold }
                        }
                    }
                    TapHandler { id: tabTap; onTapped: app.viewName = viewTab.modelData.id }
                }
            }
        }

        // Connection: shown while yellow or red, and for a while after it
        // turns green (Companion.dotShown, Status.js).
        Rectangle {
            id: dot
            anchors.right: parent.right
            anchors.rightMargin: 26 * app.s
            y: (112 * app.s - height) / 2
            width: 22 * app.s; height: width; radius: width / 2
            color: link.level === "good" ? gt.good : link.level === "waiting" ? gt.warn : gt.bad
            opacity: link.dotShown ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 300 } }
        }
    }

    // ---- the bottom bar: the hearts once the game reports them, the settings gear
    StatusBar {
        id: statusBar
        anchors.bottom: parent.bottom
        width: parent.width
        z: 5
        theme: gt
        s: app.s
        vitals: link.vitals || ({})
        settingsOpen: app.settingsOpen
        onSettingsAsked: app.settingsOpen = !app.settingsOpen
    }

    // ---- the views
    Item {
        id: body
        anchors.top: header.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: statusBar.top

        // The game's own screens: the pack the profile names (Profiles.js; games/<pack>/), none for a game
        // the app has no profile for. The pack gets what it needs; main.qml reaches its views through
        // mapView, invView and recipesView (null without the Zelda pack).
        Loader {
            id: packLoader
            anchors.fill: parent
            readonly property string src: Profiles.packSource(link.profile)
            function load() {
                if (src === "") source = ""
                else setSource(src, { host: app, theme: gt, link: link, prefs: prefs })
            }
            onSrcChanged: load()
            Component.onCompleted: load()
        }

        // Not (yet) talking to a game.
        Rectangle {
            anchors.fill: parent
            visible: !link.moduleUp || !link.versionMatches && link.mapData === null
            color: gt.a(gt.background, 0.94)
            Column {
                anchors.centerIn: parent
                width: parent.width * 0.78
                spacing: 22 * app.s
                ThemeIcon {
                    anchors.horizontalCenter: parent.horizontalCenter
                    theme: gt
                    width: 120 * app.s; height: width
                    images: link.gameRunning && !link.moduleUp ? [] : ["icon_map"]
                    kind: link.gameRunning && !link.moduleUp ? "warn" : "map"
                    color: gt.icon
                    line: 1.4
                }
                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                    text: !app.barry.serviceUrl ? "This app needs its service"
                        : !link.serviceUp ? "Starting…"
                        : !link.channelUp ? "Waiting for the emulator"
                        : !link.gameRunning ? "No game running"
                        : link.profile.pack === "" ? "This game has no companion"
                        : link.moduleUp && !link.versionMatches ? "This game version is not supported"
                        : "This game has no companion module"
                    color: gt.text
                    font { family: gt.titleFont; pixelSize: 46 * app.s; weight: Font.Bold }
                }
                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                    text: !app.barry.serviceUrl ? "Run it from Barry Launcher or the Barry Simulator, which start the service with it."
                        : !link.serviceUp ? ""
                        : !link.channelUp ? (link.assets && !link.assets.tiles ? "Start the game in JiNX to build the map."
                                             : "Start the game in the emulator. The map and inventory show up here while it runs.")
                        : !link.gameRunning ? "Start the game. The map and inventory show up here while it runs."
                        : link.profile.pack === "" ? "JiNX Companion has no screens for the game that is running."
                        : link.moduleUp && !link.versionMatches ? "Made for version " + link.targetVersion + ", but the game is " + link.hello.title.version + "."
                        : "The emulator runs a game, but no companion module for it is loaded."
                    color: gt.textDim
                    font { family: gt.font; pixelSize: 30 * app.s }
                }
                // JiNX builds the map with or without a module: how far it is, or why it could not.
                Text {
                    readonly property string line: Status.buildText(link.build)
                    visible: line !== ""
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    elide: Text.ElideRight
                    text: line
                    color: link.build && link.build.state === "failed" ? gt.bad : gt.textDim
                    font { family: gt.font; pixelSize: 26 * app.s }
                }
            }
        }

        // The version warning. (No progress note: the app shows only what went wrong.)
        Column {
            anchors.horizontalCenter: parent.horizontalCenter
            y: 20 * app.s
            spacing: 12 * app.s
            Frame {
                visible: false      // no progress notes for now; kept for a later choice
                anchors.horizontalCenter: parent.horizontalCenter
                theme: gt; s: app.s
                width: workText.implicitWidth + 60 * app.s
                height: 64 * app.s
                images: ["toast", "panel"]
                color: gt.lit
                borderColor: gt.accent
                Text {
                    id: workText
                    anchors.centerIn: parent
                    text: link.loading ? "Loading…" : link.pending ? link.pending.label + "…" : ""
                    color: gt.has("toast") || gt.has("panel") ? gt.text : gt.litText
                    font { family: gt.font; pixelSize: 28 * app.s; weight: Font.DemiBold }
                }
            }
            Frame {
                visible: link.moduleUp && !link.versionMatches
                anchors.horizontalCenter: parent.horizontalCenter
                theme: gt; s: app.s
                width: verText.implicitWidth + 50 * app.s
                height: 56 * app.s
                images: ["chipDanger", "chip"]
                color: gt.danger
                borderColor: gt.dangerText
                Text {
                    id: verText
                    anchors.centerIn: parent
                    text: link.hello && link.hello.title ? "Game version " + link.hello.title.version + "; made for " + link.targetVersion : ""
                    color: gt.dangerText
                    font { family: gt.font; pixelSize: 24 * app.s }
                }
            }
        }
    }

    // ---- the result of the last action, only when it did not work (a success shows nothing)
    Frame {
        id: banner
        property var r: null
        readonly property bool good: r !== null && r.status === "done"
        anchors.horizontalCenter: parent.horizontalCenter
        // Over the header (the least needed part while it shows); a tap hides it.
        y: shown ? 10 * app.s : -height - 20 * app.s
        property bool shown: false
        Behavior on y { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
        width: Math.min(parent.width - 80 * app.s, Math.max(560 * app.s, bannerCol.implicitWidth + 150 * app.s))
        height: bannerCol.implicitHeight + 44 * app.s
        theme: gt; s: app.s
        images: good ? ["toast", "panel"] : ["toastBad", "toast", "panel"]
        color: gt.panel
        borderColor: good ? gt.accent : r && r.status === "refused" ? gt.bad : gt.border
        borderWidth: 4 * app.s
        z: 10
        Glyph {
            x: 30 * app.s
            anchors.verticalCenter: parent.verticalCenter
            width: 56 * app.s; height: width
            kind: banner.good ? "star" : "warn"
            color: banner.good ? gt.accent : gt.bad
            fill: banner.good ? gt.a(gt.accent, 0.3) : "transparent"
        }
        Column {
            id: bannerCol
            x: 110 * app.s
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width - 140 * app.s
            spacing: 4 * app.s
            Text {
                width: parent.width
                wrapMode: Text.Wrap
                // With a reason below, the title is just the action; the generic status words only stand in when there is no reason.
                text: !banner.r ? "" : banner.r.message || app.reasonText(banner.r.reason) ? banner.r.label
                      : banner.r.label + ": " + ({ done: "done", refused: "not possible right now", busy: "the game is busy",
                                                   stale: "that changed, pick again", timeout: "no answer from the game",
                                                   error: "it did not work" })[banner.r.status]
                color: gt.text
                font { family: gt.titleFont; pixelSize: 32 * app.s; weight: Font.Bold }
            }
            Text {
                width: parent.width
                wrapMode: Text.Wrap
                visible: text !== ""
                text: banner.r ? (banner.r.message || app.reasonText(banner.r.reason)) : ""
                color: gt.textDim
                font { family: gt.font; pixelSize: 27 * app.s }
            }
        }
        TapHandler { onTapped: banner.shown = false }
        Timer { id: bannerTimer; interval: 4500; onTriggered: banner.shown = false }
        Connections {
            target: link
            function onResultArrived(r) { if (r.status === "done") return; banner.r = r; banner.shown = true; bannerTimer.restart() }
        }
    }
    function reasonText(reason) {
        return ({ in_combat: "Enemies are near.", cannot_warp_here: "You can't travel from or to here.",
                  not_unlocked: "That place isn't activated yet.", in_cutscene: "A scene is playing.",
                  in_menu: "A menu is open in the game.", hands_full: "Your hands are full.",
                  not_edible: "That can't be eaten.", cannot_drop: "That can't be dropped.",
                  cannot_equip: "That can't be equipped.", pin_limit: "No more pins can be placed.",
                  no_game: "No game is connected." })[reason] || ""
    }

    // ---- confirm
    Rectangle {
        anchors.fill: parent
        visible: app.confirm !== null
        color: gt.a(gt.scrim, 0.7)
        z: 20
        TapHandler { onTapped: app.confirm = null }
        Frame {
            anchors.centerIn: parent
            theme: gt; s: app.s
            width: 760 * app.s
            height: confirmCol.implicitHeight + 70 * app.s
            images: ["dialog", "panel"]
            color: gt.panel
            TapHandler {}
            Column {
                id: confirmCol
                anchors.centerIn: parent
                width: parent.width - 80 * app.s
                spacing: 22 * app.s
                Text {
                    width: parent.width
                    wrapMode: Text.Wrap
                    text: app.confirm ? app.confirm.title : ""
                    color: gt.text
                    font { family: gt.titleFont; pixelSize: 42 * app.s; weight: Font.Bold }
                }
                Text {
                    width: parent.width
                    wrapMode: Text.Wrap
                    text: app.confirm ? app.confirm.text : ""
                    color: gt.textDim
                    font { family: gt.font; pixelSize: 29 * app.s }
                }
                Row {
                    anchors.right: parent.right
                    spacing: 18 * app.s
                    ActionButton {
                        theme: gt; s: app.s
                        text: "Cancel"
                        onClicked: app.confirm = null
                    }
                    ActionButton {
                        theme: gt; s: app.s
                        text: app.confirm ? app.confirm.ok : ""
                        kind: app.confirm ? app.confirm.kind : "primary"
                        focused: true
                        onClicked: { const c = app.confirm; app.confirm = null; c.run() }
                    }
                }
            }
        }
    }

    // ---- the app's settings: a section per tab, opened by the bar's gear
    Rectangle {
        anchors.fill: parent
        visible: app.settingsOpen
        color: gt.a(gt.scrim, 0.7)
        z: 20
        MouseArea { anchors.fill: parent }          // touch stays with the settings until the X closes them
        Frame {
            anchors.centerIn: parent
            theme: gt; s: app.s
            width: Math.min(820 * app.s, parent.width - 40 * app.s)
            height: settingsCol.implicitHeight + 70 * app.s
            images: ["dialog", "panel"]
            color: gt.panel
            MouseArea { anchors.fill: parent }      // a tap in the panel stays in it (only the X or outside closes)
            ThemeIcon {
                anchors.top: parent.top
                anchors.right: parent.right
                anchors.margins: 22 * app.s
                width: 56 * app.s; height: width
                theme: gt
                images: ["icon_close"]
                kind: "close"
                color: closeTap.pressed ? gt.accent : gt.text
                line: 2.4
                TapHandler { id: closeTap; gesturePolicy: TapHandler.WithinBounds; margin: 14 * app.s; onTapped: app.settingsOpen = false }
            }
            Column {
                id: settingsCol
                anchors.centerIn: parent
                width: parent.width - 80 * app.s
                spacing: 20 * app.s
                Text {
                    text: "Settings"
                    color: gt.text
                    font { family: gt.titleFont; pixelSize: 40 * app.s; weight: Font.Bold }
                }
                Text {
                    text: "Map"
                    color: gt.accent
                    font { family: gt.titleFont; pixelSize: 30 * app.s; weight: Font.DemiBold }
                }
                Text {
                    width: parent.width
                    wrapMode: Text.Wrap
                    text: link.profile.mapHelp
                    color: gt.textDim
                    font { family: gt.font; pixelSize: 26 * app.s }
                }
                Row {
                    visible: app.mapView !== null
                    width: parent.width
                    spacing: 22 * app.s
                    Text {
                        width: parent.width - switchBox.width - 22 * app.s
                        anchors.verticalCenter: parent.verticalCenter
                        wrapMode: Text.Wrap
                        text: "Show everything\nThe whole map and every place; what the game would not show is dimmed."
                        color: gt.text
                        font { family: gt.font; pixelSize: 28 * app.s }
                    }
                    Rectangle {
                        id: switchBox
                        anchors.verticalCenter: parent.verticalCenter
                        width: 104 * app.s; height: 56 * app.s; radius: height / 2
                        color: mapView && mapView.showAll ? gt.accent : gt.raised
                        border.width: 2 * app.s
                        border.color: gt.border
                        Rectangle {
                            width: parent.height - 12 * app.s; height: width; radius: width / 2
                            anchors.verticalCenter: parent.verticalCenter
                            x: mapView && mapView.showAll ? parent.width - width - 6 * app.s : 6 * app.s
                            color: gt.text
                        }
                        TapHandler { gesturePolicy: TapHandler.WithinBounds; onTapped: app.setShowAll(!(mapView && mapView.showAll)) }
                    }
                }
            }
        }
    }

    // ---- controller / keyboard
    Keys.onPressed: function (e) {
        const k = e.key
        const onMap = viewName === "map"
        e.accepted = true
        if (confirm) {
            if (k === Qt.Key_Return || k === Qt.Key_Enter || k === Qt.Key_Space) { const c = confirm; confirm = null; c.run() }
            else if (k === Qt.Key_Escape || k === Qt.Key_Backspace) confirm = null
            return
        }
        if (mapView === null)
            return                                  // another pack: no keys of the Zelda views
        if (settingsOpen)
            return                                  // touch only: the X closes the settings
        if (k === Qt.Key_Tab || k === Qt.Key_Backtab) {
            const views = link.profile.views.map(v => v.id)
            viewName = views[(views.indexOf(viewName) + (k === Qt.Key_Backtab ? views.length - 1 : 1)) % views.length]
            return
        }
        if (k === Qt.Key_F1) { viewName = "map"; return }
        if (k === Qt.Key_F2) { viewName = "inventory"; return }
        if (k === Qt.Key_F3) { viewName = "recipes"; return }
        if (viewName === "recipes") {
            switch (k) {
            case Qt.Key_Up: recipesView.moveSel(-1); break
            case Qt.Key_Down: recipesView.moveSel(1); break
            case Qt.Key_PageUp: recipesView.moveSel(-8); break
            case Qt.Key_PageDown: recipesView.moveSel(8); break
            case Qt.Key_Return: case Qt.Key_Enter: case Qt.Key_Space: recipesView.startHold(); break
            case Qt.Key_Escape: case Qt.Key_Backspace: recipesView.helpOpen = false; break
            default: e.accepted = false
            }
            return
        }
        const step = 160 * s
        if (onMap) {
            const card = mapView.selected !== null
            switch (k) {
            case Qt.Key_PageUp: mapView.zoomBy(1.5); break
            case Qt.Key_PageDown: mapView.zoomBy(1 / 1.5); break
            case Qt.Key_Left: if (card) cardFocus(-1); else mapView.pan(-step, 0); break
            case Qt.Key_Right: if (card) cardFocus(1); else mapView.pan(step, 0); break
            case Qt.Key_Up: mapView.selected = null; mapView.pan(0, -step); break
            case Qt.Key_Down: mapView.selected = null; mapView.pan(0, step); break
            case Qt.Key_Return: case Qt.Key_Enter: case Qt.Key_Space:
                if (card) mapCard().activate(); else mapView.pickCenter(); break
            case Qt.Key_Escape: case Qt.Key_Backspace: mapView.selected = null; break
            default: e.accepted = false
            }
        } else {
            const inActions = invView.actionFocus >= 0
            switch (k) {
            case Qt.Key_PageUp: invView.category_(-1); break
            case Qt.Key_PageDown: invView.category_(1); break
            case Qt.Key_Left: if (!inActions) invView.moveSel(-1); break
            case Qt.Key_Right: if (!inActions) invView.moveSel(1); break
            case Qt.Key_Up:
                if (inActions) invView.actionFocus = Math.max(0, invView.actionFocus - 1)
                else invView.moveSel(-invView.columns()); break
            case Qt.Key_Down:
                if (inActions) invView.actionFocus = Math.min((invView.eatAsk ? 2 : invView.actions.length) - 1, invView.actionFocus + 1)
                else invView.moveSel(invView.columns()); break
            case Qt.Key_Return: case Qt.Key_Enter: case Qt.Key_Space: invView.activate(); break
            case Qt.Key_Escape: case Qt.Key_Backspace: invView.back(); break
            default: e.accepted = false
            }
        }
    }
    function mapCard() { return mapView.card }
    function cardFocus(d) { const c = mapCard(); if (c) c.focusIndex = Math.max(0, Math.min(1, c.focusIndex + d)) }

    // ---- for screenshots and tests (tools/render): put the app in a
    // known place, through the same paths touch and the controller use.
    function demo(scene) {
        switch (scene) {
        case "map": viewName = "map"; break
        case "map-card": {
            viewName = "map"
            const p = link.mapData.points.find(q => q.type === "shrine" && q.unlocked
                                               && Math.hypot(q.x - link.player.x, q.z - link.player.z) < 1500)
                      || link.mapData.points.find(q => q.type === "tower" && q.unlocked)
            mapView.zoom = mapView.clampZoom(mapView.fitZoom * 4)
            mapView.selectPoint(p.id)
            break
        }
        case "map-confirm":
            demo("map-card")
            travel(mapView.selected.item)
            break
        case "map-pin":
            viewName = "map"
            mapView.selected = { kind: "spot", x: link.player.x + 300, z: link.player.z - 200 }
            mapCard().pinIcon = "star"
            break
        // The game's cell C-3 (x -3000..-2000, z -2000..-1000) filling the view, to compare with its own picture.
        case "map-c3": viewName = "map"; mapView.follow = false; mapView.zoom = mapView.clampZoom(0.88)
            mapView.cx = -2500; mapView.cz = -1500; break
        // The race screen (games/mk8dx/RacePack.qml; the stand-in's phase and options come from the render script).
        case "race": case "race-intro": case "race-countdown": case "race-split": case "race-finished": case "race-mirror": break
        case "race-overview": packLoader.item.demo(scene); break
        case "settings": viewName = "map"; settingsOpen = true; break
        case "settings-inventory": viewName = "inventory"; settingsOpen = true; break
        case "map-all": viewName = "map"; setShowAll(true); break
        case "map-max": viewName = "map"; mapView.zoom = mapView.clampZoom(1e9); break
        // The view scrolled away from the player: they are off to the west / the north.
        case "map-away":
            viewName = "map"; mapView.follow = false
            mapView.cx = link.player.x + 1800; mapView.cz = link.player.z + 300; break
        case "map-away-north":
            viewName = "map"; mapView.follow = false
            mapView.cx = link.player.x - 200; mapView.cz = link.player.z + 1500; break
        case "map-away-card":
            demo("map-away-north")
            mapView.selectPoint(link.mapData.points.find(q => q.type === "tower").id)
            break
        // A game with layers: the map looks at another layer than the player's.
        case "map-sky": viewName = "map"; mapView.showLayer("sky"); break
        case "map-depths": viewName = "map"; mapView.showLayer("depths"); break
        case "map-sky-card": {
            viewName = "map"
            mapView.showLayer("sky")
            mapView.selectPoint(link.mapData.points.find(q => q.layer === "sky" && q.unlocked && q.travel).id)
            break
        }
        case "map-far": viewName = "map"; mapView.zoom = mapView.fitZoom; mapView.follow = false
            mapView.cx = 0; mapView.cz = 0; break
        case "inventory": viewName = "inventory"; invView.catIndex = 0; invView.selectedKey = invView.items[4].key; break
        // A game with more to show on an item (totk/1): a fused part, an upgraded and dyed piece of armor, a food's effect, a Zonai device.
        case "inventory-fused": viewName = "inventory"; invView.catIndex = 0; invView.selectedKey = invView.items[0].key; break
        case "inventory-armor": viewName = "inventory"; invView.catIndex = 4; invView.selectedKey = invView.items[1].key; break
        case "inventory-effect": viewName = "inventory"; invView.catIndex = 6; invView.selectedKey = invView.items[2].key; break
        case "inventory-devices": viewName = "inventory"; invView.catIndex = 7; invView.selectedKey = invView.items[0].key; break
        // Actions not enabled yet: the game answers every action with the same refusal.
        case "result-not-enabled":
            demo("inventory-effect")
            link.send({ type: "mock", set: { notEnabled: true } })
            notEnabledTimer.start()
            break
        // A stamp (a pin of the game's) tapped on the map: its card has no Remove.
        case "map-stamp-card":
            viewName = "map"
            mapView.selected = { kind: "pin", item: mapView.pins[0] }
            break
        case "inventory-food": viewName = "inventory"; invView.catIndex = 6; invView.selectedKey = invView.items[0].key; break
        case "inventory-materials": viewName = "inventory"; invView.catIndex = 5; invView.selectedKey = invView.items[0].key
            invView.holdCount = 3; break
        case "recipes": viewName = "recipes"; recipesView.select(demoDish(d => d.level === 2).id); break
        case "recipes-some": viewName = "recipes"; recipesView.select(demoDish(d => d.level === 1).id); recipesView.showLevel(1); break
        case "recipes-none": viewName = "recipes"; recipesView.select(demoDish(d => d.level === 0).id); recipesView.showLevel(0); break
        case "recipes-group":
            // An all-carried dish with a slot that takes several of what is carried, and more than one recipe if there is one.
            viewName = "recipes"
            recipesView.select(demoDish(d => d.level === 2 && demoRows(d).some(r => r.items.length > 1)).id)
            break
        case "recipes-big":
            // The all-carried dish with the most to show: rows plus what is carried for each.
            viewName = "recipes"
            recipesView.select(demoDishBy(d => d.level === 2, rows => rows.reduce((t, r) => t + r.items.length + 1, 0)).id)
            break
        case "recipes-mixed":
            // An all-carried dish whose ingredients have more than one kind of effect.
            viewName = "recipes"
            recipesView.select(demoDish(d => d.level === 2 && recipesView.mixedFor(d)).id)
            scrollTimer.start()
            break
        case "recipes-help": demo("recipes"); recipesView.helpOpen = true; break
        case "recipes-search": demo("recipes"); recipesView.query = "pie"; break
        case "result-recipes-hold":
            demo("recipes-group")
            recipesView.startHold()
            break
        case "result-recipes-refused":
            // The hands are full of apples first, then Hold ingredients for another dish: the game says no.
            demo("recipes-group")
            demoHands()
            refuseHoldTimer.start()
            break
        case "result-done":
            demo("inventory-food")
            invView.actionAsked("eat", invView.item, 1)
            break
        case "result-refused":
            // Through the real chain: the stand-in starts a fight, then the
            // game refuses travel.
            link.send({ type: "mock", set: { inCombat: true } })
            demo("map-card")
            refuseTimer.start()
            break
        }
    }
    // For the Recipes scenes: the first listed dish a test accepts, and its rows.
    function demoDish(test) {
        const d = recipesView.dishes.find(test) || recipesView.dishes[0]
        return d
    }
    function demoDishBy(test, score) {
        let best = null, top = -1
        for (const d of recipesView.dishes.filter(test)) {
            const sc = score(demoRows(d))
            if (sc > top) { top = sc; best = d }
        }
        return best || recipesView.dishes[0]
    }
    function demoRows(d) {
        const dish = Cooking.dishById(link.recipes, d.id)
        return Cooking.variantView(dish.variants[d.variant], link.recipes, Cooking.carried(link.inventory), null).rows
    }
    // Fill the hands: five of the biggest stack that can be held.
    function demoHands() {
        let big = null
        for (const cat of link.inventory.categories)
            for (const it of cat.items)
                if ((it.actions || []).indexOf("hold") >= 0 && it.count >= 5 && (!big || it.count > big.count)) big = it
        if (big) link.command("hold", { item: big.key, count: 5 }, "Hold " + big.name + " ×5")
    }
    Timer { id: scrollTimer; interval: 300; onTriggered: recipesView.scrollEnd() }
    Timer { id: refuseHoldTimer; interval: 1500; onTriggered: recipesView.startHold() }
    Timer { id: notEnabledTimer; interval: 400; onTriggered: invView.actionAsked("eat", invView.item, 1) }
    Timer { id: refuseTimer; interval: 400; onTriggered: link.command("travel", { point: mapView.selected.item.id }, "Travel to " + mapView.selected.item.name) }
}
