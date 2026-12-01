// Simple line icons, drawn for this app (no game art): map points, pins,
// item categories and the app's own buttons. Paths are in a 24 x 24 box.
import QtQuick
import QtQuick.Shapes

Item {
    id: g
    property string kind: "dot"
    property color color: "white"
    property color fill: "transparent"
    property real line: 1.8
    implicitWidth: 48
    implicitHeight: 48

    readonly property var paths: ({
        // Map points.
        tower: "M12 2.5 L16.5 21 H7.5 Z M9.6 13.5 H14.4 M8.6 17.5 H15.4",
        shrine: "M12 2.5 L20.5 12 L12 21.5 L3.5 12 Z M12 8 L15.5 12 L12 16 L8.5 12 Z",
        stable: "M3 11 L12 4 L21 11 V20 H3 Z M9 20 V14 H15 V20",
        village: "M3.5 20 V11 L8.5 7 L13.5 11 V20 Z M13.5 13 L17 10 L20.5 13 V20 H13.5",
        divine_beast: "M12 2.5 L20.5 7.25 V16.75 L12 21.5 L3.5 16.75 V7.25 Z M12 8 V16 M8.5 10 L15.5 14 M15.5 10 L8.5 14",
        travel_medallion: "M4 12 A8 8 0 1 0 20 12 A8 8 0 1 0 4 12 Z M12 7.5 L14 12 L12 16.5 L10 12 Z",
        landmark: "M8.5 12 A3.5 3.5 0 1 0 15.5 12 A3.5 3.5 0 1 0 8.5 12 Z",
        // Tears of the Kingdom's (docs/PROTOCOL-TOTK.md).
        lightroot: "M12 2.5 C12 7 8.5 9 8.5 13 A3.5 3.5 0 0 0 15.5 13 C15.5 9 12 7 12 2.5 Z M12 17 V21.5 M8.5 21.5 H15.5",
        chasm: "M3 8 L9 6 L11.5 11 L10 15 L13 21 M21 9 L15 7 L13 12 L14.5 16 L12 21",
        sky_island: "M4 11 H20 C20 14 16.5 15.5 14 16 L12 21 L10 16 C7.5 15.5 4 14 4 11 Z M8 11 C8 8 10 6.5 12 6.5 C14 6.5 16 8 16 11",
        cave: "M3 20.5 H21 M5 20.5 V12.5 C5 7 8 4 12 4 C16 4 19 7 19 12.5 V20.5 M9 20.5 V16.5 A3 3 0 0 1 15 16.5 V20.5",
        well: "M5 12 H19 V20.5 H5 Z M7.5 12 V5 M16.5 12 V5 M5.5 5.5 L12 2.5 L18.5 5.5 Z M12 5.5 V9.5",
        devices: "M12 3 L20.5 7.5 V16.5 L12 21 L3.5 16.5 V7.5 Z M12 12 L20.5 7.5 M12 12 V21 M12 12 L3.5 7.5",
        // Pins (the game's stamp set, drawn our way).
        pin: "M12 21.5 C12 21.5 5 14.5 5 9.5 A7 7 0 0 1 19 9.5 C19 14.5 12 21.5 12 21.5 Z M9.5 9.5 A2.5 2.5 0 1 0 14.5 9.5 A2.5 2.5 0 1 0 9.5 9.5 Z",
        star: "M12 3 L14.6 9.2 L21 9.6 L16 13.8 L17.6 20.4 L12 16.8 L6.4 20.4 L8 13.8 L3 9.6 L9.4 9.2 Z",
        heart: "M12 20 C5 15 3 11.5 3 8.5 A4.5 4.5 0 0 1 12 6.5 A4.5 4.5 0 0 1 21 8.5 C21 11.5 19 15 12 20 Z",
        skull: "M7 18 V15.5 C5 14 4 12 4 9.5 A8 7 0 0 1 20 9.5 C20 12 19 14 17 15.5 V18 Z M8 10.5 A1.6 1.6 0 1 0 11.2 10.5 A1.6 1.6 0 1 0 8 10.5 Z M12.8 10.5 A1.6 1.6 0 1 0 16 10.5 A1.6 1.6 0 1 0 12.8 10.5 Z M10.5 18 V16 M13.5 18 V16",
        leaf: "M5 19 C5 9 11 4 20 4 C20 13 15 19 5 19 Z M5 19 L13 11",
        gem: "M7 4 H17 L21 9 L12 20 L3 9 Z M3 9 H21 M9.5 4 L8 9 L12 20 L16 9 L14.5 4",
        chest: "M3 11 C3 6 21 6 21 11 V19 H3 Z M3 12 H21 M11 11 H13 V14.5 H11 Z",
        eye: "M2 12 C5 6.5 19 6.5 22 12 C19 17.5 5 17.5 2 12 Z M9 12 A3 3 0 1 0 15 12 A3 3 0 1 0 9 12 Z",
        // Item categories.
        weapons: "M19 3 H21 V5 L10.5 15.5 L8.5 13.5 Z M6.5 11.5 L12.5 17.5 M9.5 14.5 L4.5 19.5 M3 18 L6 21",
        bows: "M5 3 C15 4 20 9 21 19 M5 3 L21 19 M3 21 L14 10 M11 10 H14 V13",
        arrows: "M4 20 L19 5 M14 4.5 H19.5 V10 M4 20 V15.5 M4 20 H8.5 M7 17 V13 M7 17 H11",
        shields: "M12 3 L20 6 V11 C20 16 16.5 19.5 12 21 C7.5 19.5 4 16 4 11 V6 Z M12 3 V21",
        armor: "M8.5 3 L4 6 L6 10.5 L8 9.5 V21 H16 V9.5 L18 10.5 L20 6 L15.5 3 C14.5 5 9.5 5 8.5 3 Z",
        materials: "M12 7.5 C6.5 5.5 4 10 5 14 C6 18 9 21 12 19.5 C15 21 18 18 19 14 C20 10 17.5 5.5 12 7.5 Z M12 7.5 C12 5 13 3.5 15.5 3",
        food: "M3 11 H21 C21 16 17 20 12 20 C7 20 3 16 3 11 Z M8 8 C8 6.5 9 6 9 4 M12 8 C12 6.5 13 6 13 4 M16 8 C16 6.5 17 6 17 4",
        key: "M3.5 15 A4.5 4.5 0 1 0 12.5 15 A4.5 4.5 0 1 0 3.5 15 Z M11.2 11.8 L20 3 M17 6 L19.5 8.5 M14.5 8.5 L16.5 10.5",
        // Food effects (when the game's own icon is missing).
        fx_cold: "M12 3 V21 M4.2 7.5 L19.8 16.5 M4.2 16.5 L19.8 7.5 M9.5 3.8 L12 6.5 L14.5 3.8 M9.5 20.2 L12 17.5 L14.5 20.2",
        fx_heat: "M8 12 A4 4 0 1 0 16 12 A4 4 0 1 0 8 12 Z M12 2.5 V5 M12 19 V21.5 M2.5 12 H5 M19 12 H21.5 M5.3 5.3 L7 7 M17 17 L18.7 18.7 M5.3 18.7 L7 17 M17 7 L18.7 5.3",
        fx_fire: "M12 21 C6.5 21 5 16.5 7.5 12.5 C8 14 9.5 14.5 9.5 14.5 C9 10 11 6 13 3 C14 7 19 10 17.5 15.5 C17 19 14.5 21 12 21 Z",
        fx_speed: "M5 19 L19 5 M9 5 H19 V15",
        fx_stealth: "M3 9 C6 6 9 12 12 9 C15 6 18 12 21 9 M3 15 C6 12 9 18 12 15 C15 12 18 18 21 15",
        fx_stamina: "M3 12 A9 9 0 1 0 21 12 A9 9 0 1 0 3 12 Z M12 12 V3 M12 12 L19.5 15",
        // The app's own.
        map: "M3 6 L9 3 L15 6 L21 3 V18 L15 21 L9 18 L3 21 Z M9 3 V18 M15 6 V21",
        bag: "M5 8 H19 L18 21 H6 Z M9 8 V6 A3 3 0 0 1 15 6 V8",
        close: "M6 6 L18 18 M18 6 L6 18",
        plus: "M12 5 V19 M5 12 H19",
        minus: "M5 12 H19",
        gear: "M5.5 12 A6.5 6.5 0 1 0 18.5 12 A6.5 6.5 0 1 0 5.5 12 Z M9.2 12 A2.8 2.8 0 1 0 14.8 12 A2.8 2.8 0 1 0 9.2 12 Z M12 2.5 V5.5 M12 18.5 V21.5 M2.5 12 H5.5 M18.5 12 H21.5 M5.3 5.3 L7.4 7.4 M16.6 16.6 L18.7 18.7 M5.3 18.7 L7.4 16.6 M16.6 7.4 L18.7 5.3",
        search: "M10.5 3.5 A7 7 0 1 0 10.5 17.5 A7 7 0 1 0 10.5 3.5 Z M15.5 15.5 L21 21",
        target: "M12 2.5 V6.5 M12 17.5 V21.5 M2.5 12 H6.5 M17.5 12 H21.5 M7.5 12 A4.5 4.5 0 1 0 16.5 12 A4.5 4.5 0 1 0 7.5 12 Z",
        bolt: "M13 2.5 L5 13.5 H11.5 L10.5 21.5 L19 10 H12.5 Z",
        warn: "M12 3 L22 20 H2 Z M12 9.5 V14 M12 16.8 V17",
        hand: "M8 12 V5.5 A1.5 1.5 0 0 1 11 5.5 V11 M11 10.5 V4 A1.5 1.5 0 0 1 14 4 V11 M14 10.5 V5.5 A1.5 1.5 0 0 1 17 5.5 V13 C17 18 14.5 21 11 21 C8 21 6.5 19 5 16 L3.6 13 A1.4 1.4 0 0 1 6 11.6 L8 14",
        dot: "M9 12 A3 3 0 1 0 15 12 A3 3 0 1 0 9 12 Z"
    })

    Shape {
        width: 24
        height: 24
        transform: Scale { xScale: g.width / 24; yScale: g.height / 24 }
        ShapePath {
            strokeColor: g.color
            fillColor: g.fill
            strokeWidth: g.line
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: g.paths[g.kind] || g.paths.dot }
        }
    }
}
