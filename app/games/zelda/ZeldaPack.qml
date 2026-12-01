// The Zelda pack (Profiles.js, pack "zelda"): the Map, Inventory and Recipes views of botw/1 and totk/1,
// wired to the app. main.qml loads it into the body with a Loader (setSource gives it the app, the theme, the
// link and the settings); the view files stay in the app folder. The tabs, the settings, the "not talking to
// a game" cover and the bottom bar belong to the app and work the same for every pack.
import QtQuick
import "../.."
import "../../Profiles.js" as Profiles

Item {
    id: pack
    required property var host        // main.qml's root: viewName, s, settingsOpen, gameUrl and its actions
    required property var theme
    required property var link
    required property var prefs       // the app's Settings: the map's zoom per game and layer, "Show everything"

    // What the app reaches into: the controller/keyboard handling, the scenes and the settings' switch.
    readonly property alias mapView: mapView
    readonly property alias invView: invView
    readonly property alias recipesView: recipesView

    MapView {
        id: mapView
        anchors.fill: parent
        visible: pack.host.viewName === "map"
        theme: pack.theme
        link: pack.link
        s: pack.host.s
        zooms: { try { return pack.prefs.mapZooms } catch (e) { return "{}" } }
        legacyZoom: { try { return Number(pack.prefs.mapZoom) } catch (e) { return 0 } }
        onZoomRemembered: (key, z) => pack.host.rememberZoom(key, z)
        showAll: { try { return pack.prefs.mapAll === true } catch (e) { return false } }
        paused: pack.host.settingsOpen
        gameUrl: pack.host.gameUrl
        onTravelAsked: p => pack.host.travel(p)
        onPinRemoveAsked: p => pack.link.command("pin_remove", { pin: p.id }, "Remove pin")
        onPinPlaceAsked: (x, z, icon) => { if (pack.link.command("pin_place", Profiles.placeArgs(pack.link.profile, mapView.layerId, x, z, icon), "Place pin")) mapView.selected = null }
    }
    InventoryView {
        id: invView
        anchors.fill: parent
        visible: pack.host.viewName === "inventory"
        theme: pack.theme
        link: pack.link
        s: pack.host.s
        onActionAsked: (action, it, count) => pack.host.itemAction(action, it, count)
    }
    RecipesView {
        id: recipesView
        anchors.fill: parent
        visible: pack.host.viewName === "recipes"
        theme: pack.theme
        link: pack.link
        s: pack.host.s
        reasonText: pack.host.reasonText
        onLeaveSearch: pack.host.forceActiveFocus()
    }
}
