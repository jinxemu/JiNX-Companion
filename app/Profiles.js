.pragma library
// The games the app speaks for, keyed by the schema the emulator's hello names
// (PROTOCOL.md; "botw/1", "totk/1", "mk8dx/1"), with no Qt in it (tools/selftest.py runs
// these same functions under node). A profile gives what differs per game:
//   titleId      the game's title id (16 hex digits, upper case; service.py's BUILDS has the same ids), which
//                names the game before its module has said hello
//   pack         the set of screens that shows the game (games/<pack>/, packSource below): "zelda" = the Map,
//                Inventory and Recipes views; `views` lists the pack's tabs; "mk8dx" = the race screen (no tabs)
//   target       the game version the module is made for ("1.9"); the app compares
//                major.minor with startsWith(target + ".")
//   dir          the game's data folder, dataDir/<dir>/ (service.py has the same table)
//   layers       the map's layers, each {id, name, dir}: dir is its folder under the game's
//                ("" = the game folder itself); a state's player.layer and a point's layer name one;
//                with more than one layer the map shows a switcher
//   views        the tabs, in order
//   categories   the inventory categories' names
//   pointKinds   the map points: name, glyph (Glyph.qml), size (px at scale 1) and `at`, the zoom
//                (in multiples of the fit-the-map zoom) from which they show; 0 = always
//   status       the bottom bar's parts ("hearts")
//   pinEdit      does the game let the app place and remove pins? (false: the map offers neither)
//   pinIcons     the icons the app can place (the module's names: pin colors, then the stamps)
//   bounds       the map's world rectangle [minX, minZ, maxX, maxZ] for a game whose state sends none (the
//                module's totk/1 sends no map.bounds; the service takes them from points.json when it has
//                them), else null
//   mapHelp      the Map section of the settings
//   mirrorFlipsMap  (mk8dx/1 only) does the game's mirror mode flip the world coordinates the module sends, or only the
//                picture? true: the app flips the map picture and the projected points itself (docs/PROTOCOL-MK8DX.md,
//                "Map and mirror"; the value is the one seen in the running game)
// A kind the profile does not list shows with its own name, small, and only close up.

var DEFAULT_SCHEMA = "botw/1"

var VIEWS = [
    { id: "map", t: "Map", g: "map", i: ["icon_map"] },
    { id: "inventory", t: "Inventory", g: "bag", i: ["icon_inventory"] },
    { id: "recipes", t: "Recipes", g: "food", i: ["icon_recipes", "icon_food"] }
]

var profiles = {
    "botw/1": {
        schema: "botw/1",
        dir: "botw-1",
        titleId: "01007EF00011E000",
        pack: "zelda",
        game: "Breath of the Wild",
        target: "1.9",
        layers: [{ id: "surface", name: "Surface", dir: "" }],
        views: VIEWS,
        categories: { weapons: "Weapons", bows: "Bows", arrows: "Arrows", shields: "Shields",
                      armor: "Armor", materials: "Materials", food: "Food", key: "Key Items" },
        pointKinds: {
            tower: { name: "Tower", glyph: "tower", size: 62, at: 0 },
            divine_beast: { name: "Colossus", glyph: "divine_beast", size: 62, at: 0 },
            travel_medallion: { name: "Travel medallion", glyph: "travel_medallion", size: 44, at: 0 },
            shrine: { name: "Shrine", glyph: "shrine", size: 52, at: 1.6 },
            stable: { name: "Stable", glyph: "stable", size: 44, at: 3.2 },
            village: { name: "Village", glyph: "village", size: 44, at: 3.2 },
            landmark: { name: "Landmark", glyph: "landmark", size: 44, at: 3.2 }
        },
        status: ["hearts"],
        pinEdit: true,
        pinIcons: ["red", "blue", "yellow", "green", "purple", "stamp_0", "stamp_1", "stamp_2", "stamp_3",
                   "stamp_4", "stamp_5", "stamp_6", "stamp_7", "stamp_8"],
        bounds: null,
        mapHelp: "Like the game's map: a region shows once its tower is activated, a place once you have found it, "
                 + "and names only in revealed regions. Tap a place for its card; hold an empty spot to place a pin."
    },
    // The kinds, categories and names follow docs/PROTOCOL-TOTK.md (not yet confirmed against the running game).
    "totk/1": {
        schema: "totk/1",
        dir: "totk-1",
        titleId: "0100F2C0115B6000",
        pack: "zelda",
        game: "Tears of the Kingdom",
        target: "1.4",
        layers: [{ id: "sky", name: "Sky", dir: "sky" }, { id: "surface", name: "Surface", dir: "surface" },
                 { id: "depths", name: "Depths", dir: "depths" }],
        views: VIEWS,
        categories: { weapons: "Weapons", bows: "Bows", arrows: "Arrows", shields: "Shields", armor: "Armor",
                      materials: "Materials", food: "Food", devices: "Zonai", key: "Key Items" },
        pointKinds: {
            tower: { name: "Skyview Tower", glyph: "tower", size: 62, at: 0 },
            lightroot: { name: "Lightroot", glyph: "lightroot", size: 52, at: 1.6 },
            shrine: { name: "Shrine", glyph: "shrine", size: 52, at: 1.6 },
            sky_island: { name: "Sky island", glyph: "sky_island", size: 52, at: 1.6 },
            chasm: { name: "Chasm", glyph: "chasm", size: 52, at: 1.6 },
            stable: { name: "Stable", glyph: "stable", size: 44, at: 3.2 },
            village: { name: "Settlement", glyph: "village", size: 44, at: 3.2 },
            landmark: { name: "Landmark", glyph: "landmark", size: 44, at: 3.2 },
            temple: { name: "Temple", glyph: "divine_beast", size: 62, at: 0 },
            cave: { name: "Cave", glyph: "cave", size: 44, at: 3.2 },
            well: { name: "Well", glyph: "well", size: 44, at: 3.2 }
        },
        status: ["hearts"],
        pinEdit: true,
        // The pin colors, then the stamps (the module's names; the theme's art is pin_<name>).
        pinIcons: ["red", "blue", "yellow", "green", "purple", "lightblue", "stamp_sword", "stamp_pot", "stamp_human",
                   "stamp_rhombus", "stamp_heart", "stamp_star", "stamp_treasurebox", "stamp_skull", "stamp_leaf", "stamp_ore"],
        bounds: [-5000, -4000, 5000, 4000],
        mapHelp: "Like the game's map: each layer shows what you have found there. Switch between Sky, Surface and "
                 + "Depths at the top right. Tap a place for its card; hold an empty spot to place a pin or a stamp."
    },
    // The race screen of Mario Kart 8 Deluxe (docs/PROTOCOL-MK8DX.md): no tabs, no
    // inventory, no points; the pack (games/mk8dx/RacePack.qml) draws the course's map picture with the racers on it, the
    // standings, and the lap and coins. The game's files come from JiNX's builder into dataDir/mk8dx-1/
    // (docs/ASSETS-MK8DX.md); the service sends the app what it reads there.
    "mk8dx/1": {
        schema: "mk8dx/1",
        dir: "mk8dx-1",
        titleId: "0100152000022000",
        pack: "mk8dx",
        game: "Mario Kart 8 Deluxe",
        target: "4.0",
        layers: [{ id: "course", name: "", dir: "" }],
        views: [],
        categories: {},
        pointKinds: {},
        status: [],
        pinEdit: false,
        pinIcons: [],
        bounds: null,
        mirrorFlipsMap: true,
        mapHelp: "Tap the map to switch between the close view, which follows the racer you drive and turns with them, and the whole course."
    }
}

// What the app shows for a running game it has no profile for: no pack (so no tabs and no game screens), no
// game folder of its own (the built-in look), and a schema that no hello can match. It is not in `profiles`, so
// the app never offers it to the emulator.
var NEUTRAL = {
    schema: "",
    dir: "neutral",
    game: "",
    titleId: "",
    pack: "",
    target: "",
    layers: [{ id: "none", name: "", dir: "" }],
    views: [],
    categories: {},
    pointKinds: {},
    status: [],
    pinEdit: false,
    pinIcons: [],
    bounds: null,
    mirrorFlipsMap: false,
    mapHelp: ""
}

// The schemas the app offers in its hello.
function schemas() { return Object.keys(profiles) }

// The profile of a schema, or null when the app has none for it.
function profile(schema) {
    return typeof schema === "string" && Object.prototype.hasOwnProperty.call(profiles, schema) ? profiles[schema] : null
}

// The profile to show: the one for `schema`, else the default's (before a game says what it is).
function profileOrDefault(schema) { return profile(schema) || profiles[DEFAULT_SCHEMA] }

// The profile of a title id (any case), or null when the app has none for it.
function profileByTitle(id) {
    if (typeof id !== "string") return null
    for (const k of Object.keys(profiles)) if (profiles[k].titleId === id.toUpperCase()) return profiles[k]
    return null
}

// The profile to show for what the app knows of the game. `hello` is the emulator's hello (or null) and `lastGame` the
// schema the service's assets event names (or null):
//   - a hello whose schema has a profile: that one;
//   - a game running (hello.title not null) whose title id has a profile: that one, even before its module says hello;
//   - a game running that no profile knows: NEUTRAL (never the default's look);
//   - no game running: the service's last game, else the default (today's behavior before a game starts).
function resolve(hello, lastGame) {
    const known = profile(hello ? hello.schema : null)
    if (known) return known
    if (hello && hello.title !== null && hello.title !== undefined)
        return profileByTitle(hello.title.id) || NEUTRAL
    return profile(lastGame) || profiles[DEFAULT_SCHEMA]
}

// The QML file of a pack's screens, relative to the app folder, or "" for no pack.
var PACKS = { zelda: "games/zelda/ZeldaPack.qml", mk8dx: "games/mk8dx/RacePack.qml" }
function packSource(prof) {
    return prof && Object.prototype.hasOwnProperty.call(PACKS, prof.pack) ? PACKS[prof.pack] : ""
}

// Is the game's version one the profile is made for? An unknown version passes, and so does any version for a
// profile with no target (NEUTRAL).
function versionMatches(prof, version) {
    return !version || !prof.target || version === prof.target || String(version).startsWith(prof.target + ".")
}

// The id of the layer a map point or the player is on: its `layer` if the profile has one by that name, else the first.
function layerId(prof, thing) {
    const id = thing ? thing.layer : undefined
    for (const l of prof.layers) if (l.id === id) return id
    return prof.layers[0].id
}

// The layer of the profile by id, or the first.
function layerById(prof, id) {
    for (const l of prof.layers) if (l.id === id) return l
    return prof.layers[0]
}

// The points on one layer. A one-layer profile returns the list itself.
function pointsOn(prof, points, id) {
    if (!points) return []
    if (prof.layers.length < 2) return points
    return points.filter(p => layerId(prof, p) === id)
}

// The pins on one layer (a pin without a layer is on the first; a one-layer profile returns the list itself).
function pinsOn(prof, pins, id) {
    if (!pins) return []
    if (prof.layers.length < 2) return pins
    return pins.filter(p => layerId(prof, p) === id)
}

// The map regions that count on one layer: with several layers a region that names a layer is that layer's
// own; one that names none (totk/1's {id, revealed}) counts on every layer, matched to the layer's reveal by id.
function regionsOn(prof, regions, id) {
    if (!regions) return []
    if (prof.layers.length < 2) return regions
    return regions.filter(r => r.layer === undefined || layerId(prof, r) === id)
}

// The map's world rectangle: the state's own, else the profile's, else BotW's.
function boundsOf(prof, mapData) {
    if (mapData && Array.isArray(mapData.bounds) && mapData.bounds.length === 4) return mapData.bounds
    return prof.bounds || [-6000, -5000, 6000, 5000]
}

// How a point kind shows: {name, glyph, size, at}.
function kindOf(prof, type) {
    const k = prof.pointKinds[type]
    return k ? k : { name: String(type), glyph: String(type), size: 44, at: 3.2 }
}

// Does a point of this kind show at this zoom? (fit is the zoom that fits the whole map.)
function kindShown(prof, type, zoom, fit) {
    const at = kindOf(prof, type).at
    return at === 0 || zoom > fit * at
}

// The slots across the inventory's category row: eight (the game's) or more if the profile has more categories.
function categorySlots(count) { return Math.max(8, count) }

// The inventory tabs to show: a category the module marks `visible: false` is one the game does not show yet (no bows
// before the first one); while the game's pause menu is open (`menu.visibleTabs`, ids) only the tabs it lists. Never none.
function shownCategories(cats, menu) {
    if (!Array.isArray(cats)) return []
    const tabs = menu && Array.isArray(menu.visibleTabs) ? menu.visibleTabs : null
    const out = cats.filter(c => c && c.visible !== false && (tabs === null || tabs.indexOf(c.id) >= 0))
    return out.length ? out : cats
}

// Where the map draws the player. Inside a shrine (`interior: true`) the game's x and z are the shrine's own, so the
// player is drawn at the point `place` names (its x, z and layer; `region` takes the point's name); without such a point
// there is no place on the map ("Inside: no map here"). Any other player is returned as it is.
function playerSpot(prof, player, mapData) {
    if (!player || player.interior !== true) return player || null
    const pts = mapData && Array.isArray(mapData.points) ? mapData.points : []
    for (const p of pts) {
        if (p && p.id === player.place && typeof p.x === "number" && typeof p.z === "number")
            return Object.assign({}, player, { x: p.x, z: p.z, layer: p.layer !== undefined ? p.layer : player.layer,
                                               region: p.name || player.region, area: "overworld" })
    }
    return Object.assign({}, player, { area: "interior" })
}

// The args of pin_place. A game with several layers also gets the layer the spot is on (a stamp is kept per layer).
function placeArgs(prof, layer, x, z, icon) {
    const a = { x: Math.round(x), z: Math.round(z), icon: icon }
    if (prof.layers.length > 1) a.layer = layer
    return a
}

// The app's own line icon for a pin icon the app has no game art for: a TotK stamp by its picture, else the name itself.
var STAMP_GLYPHS = { stamp_heart: "heart", stamp_star: "star", stamp_skull: "skull", stamp_leaf: "leaf",
                     stamp_treasurebox: "chest", stamp_rhombus: "gem", stamp_ore: "gem" }
function pinGlyph(icon) { return Object.prototype.hasOwnProperty.call(STAMP_GLYPHS, icon) ? STAMP_GLYPHS[icon] : icon }
