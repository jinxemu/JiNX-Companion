// The game's own look: colors, fonts, 9-slice frames and icons, read at run
// time from the app's data folder (dataDir/theme/theme.json, dataDir/icons/;
// docs/ASSETS.md). The asset builder makes them on the device from the
// player's own game files; nothing of the game is in this repo.
//
// The app's service watches the data folder and sends what is there (an
// "event" of kind "assets"; service.py), at connect and whenever the builder
// writes it, so a theme built after install shows up without a restart.
// Every name is optional: a color, font, image or icon the theme lacks falls
// back to the built-in look below (dark, slate-like colors, the system font,
// the app's own line icons), and the app works the same with no assets.
//
// The names the app uses are listed in docs/DESIGN.md ("Game theme names").
import QtQuick

QtObject {
    id: theme

    property url dataDirUrl: ""
    // {theme: {colors, fonts, images} | null, icons: [names], tiles, stamp} from the service.
    property var assets: null
    property real s: 1

    readonly property var given: assets && assets.theme ? assets.theme : null
    readonly property bool game: given !== null
    readonly property string stamp: assets && assets.stamp ? "?v=" + assets.stamp : ""
    readonly property var colors: given && given.colors ? given.colors : ({})
    readonly property var images: given && given.images ? given.images : ({})
    readonly property var fonts: given && given.fonts ? given.fonts : ({})
    // Where the game puts the parts of an inventory tile (90 x 90) and of the description row, from theme.json
    // (the game's own pane positions; px at the game's size), else the same numbers.
    readonly property var tileLayout: given && given.tileLayout ? given.tileLayout : ({
        size: [90, 90], icon: { topLeft: [6.6, 4], size: [76.8, 82] }, effect: { topLeft: [1, 0], size: [32, 32] },
        heart: { topLeft: [64, 4], size: [22, 22] }, count: { times: { topLeft: [10, 62.5], size: [50, 23] } } })
    // A theme's descLayout may lack parts (TotK's has no star on BotW, a game may draw no timer): each missing part is the default's.
    readonly property var descLayout: Object.assign({
        heart: { size: [32, 32], step: 20 }, effect: { size: [32, 32], step: 20 }, extraHeart: { size: [32, 32] },
        star: { size: [32, 32], step: 24 }, timer: { icon: [18, 18], textOffset: 7 } },
        given && given.descLayout ? given.descLayout : {})
    readonly property var iconSet: {
        const m = {}
        for (const n of (assets && assets.icons ? assets.icons : [])) m[n] = true
        return m
    }

    // The built-in look: plain colors only, slate-like.
    readonly property var builtIn: ({
        background: "#05080b", surface: "#0a1015", panel: "#0f171e", raised: "#16222c",
        pressed: "#23394a", border: "#2b4252", borderQuiet: "#1a2832", text: "#eeebdc",
        accent: "#45c8ee", select: "#f2dc8a", lit: "#123848", litText: "#ffffff",
        icon: "#a6dcef", danger: "#5e221c", dangerText: "#ff8f7d", heart: "#e5483a",
        stamina: "#6ccf5a", mapGlow: "#7cc8ff", good: "#6ccf5a", warn: "#f2c230", bad: "#e5483a", scrim: "#000000"
    })
    function role(n) { return colors[n] || builtIn[n] }

    readonly property color background: role("background")
    readonly property color surface: role("surface")
    readonly property color panel: role("panel")
    readonly property color raised: role("raised")
    readonly property color pressed: role("pressed")
    readonly property color border: role("border")
    readonly property color borderQuiet: role("borderQuiet")
    readonly property color text: role("text")
    readonly property color textDim: colors.textDim ? colors.textDim : Qt.rgba(text.r, text.g, text.b, 0.62)
    readonly property color accent: role("accent")
    readonly property color select: role("select")
    readonly property color lit: role("lit")
    readonly property color litText: role("litText")
    readonly property color icon: role("icon")
    readonly property color mapGlow: role("mapGlow")
    readonly property color danger: role("danger")
    readonly property color dangerText: role("dangerText")
    readonly property color heart: role("heart")
    readonly property color stamina: role("stamina")
    readonly property color good: role("good")
    readonly property color warn: role("warn")      // connection waiting: a true yellow, unlike select
    readonly property color bad: role("bad")
    readonly property color scrim: role("scrim")
    readonly property color ink: "#ffffff"           // fog and grid lines on the dark map
    // The game's menus are nearly square; the built-in look rounds a little.
    readonly property real radius: (game ? 4 : 10) * s

    // ---- fonts: the game's, when the builder could convert them
    readonly property FontLoader bodyLoader: FontLoader {
        source: theme.fonts.body ? theme.themeUrl(theme.fonts.body) : ""
    }
    readonly property FontLoader titleLoader: FontLoader {
        source: theme.fonts.title ? theme.themeUrl(theme.fonts.title) : ""
    }
    readonly property string font: bodyLoader.status === FontLoader.Ready ? bodyLoader.name : "Noto Sans"
    readonly property string titleFont: titleLoader.status === FontLoader.Ready ? titleLoader.name : font

    // ---- images
    function themeUrl(file) { return dataDirUrl.toString() ? dataDirUrl + "theme/" + file + stamp : "" }
    // The first of the names the theme has, as {url, slice, anchor}, or null (`anchor`: [x, y] fractions of a marker
    // image where its map point is, or null for the app's own placement).
    function image(names) {
        for (const n of (Array.isArray(names) ? names : [names])) {
            const im = images[n]
            if (im && im.file) return { url: themeUrl(im.file), slice: im.slice || null, anchor: im.anchor || null }
        }
        return null
    }
    function has(name) { return !!images[name] }
    // An item's icon from dataDir/icons/, or "": the name is the game's
    // internal item name, the part of the key after "item:" and before "|"
    // (PROTOCOL.md; "#" for the stand-in's keys).
    function itemIconName(key) { return String(key || "").replace(/^[^:]*:/, "").split(/[|#]/)[0] }
    // The icon of an item: its own `icon` (a cooked elixir's bottle for its effect, set by service.py) else by key.
    function iconOf(it) { return it ? itemIcon(it.icon ? "item:" + it.icon : it.key) : "" }
    function itemIcon(key) {
        const n = itemIconName(key)
        return n && iconSet[n] && dataDirUrl.toString() ? dataDirUrl + "icons/" + n + ".png" + stamp : ""
    }

    // A color with an alpha.
    function a(c, alpha) { return Qt.rgba(c.r, c.g, c.b, alpha) }
}
