// The hearts like the game's HUD: one icon per container, each in four
// quarters (`hearts` is in quarter hearts, Status.js; `extra` quarters more come after them, in yellow, as
// the game shows extra hearts). A filled quarter is the
// game's `heartQuarter<n>` image or, without it, the app's heart in the theme's
// heart color; what is missing is grey. More than 15 containers wrap to a
// second row. The icons shrink to fit `maxWidth` and `maxHeight`.
import QtQuick
import "Status.js" as Status

Item {
    id: row
    required property var theme
    property int hearts: 0
    property int heartsMax: 0
    property int extra: 0
    property int broken: 0           // quarters the gloom has taken (Tears of the Kingdom), from the last container back
    property real maxWidth: 0
    property real maxHeight: 0
    property real s: 1

    readonly property var normal: Status.heartQuarters(hearts, heartsMax, broken)
    readonly property var gloom: Status.brokenQuarters(broken, heartsMax)
    readonly property var quarters: normal.concat(Status.extraQuarters(extra, heartsMax))
    readonly property var rows: Status.heartRows(quarters.length)
    readonly property int perRow: rows.length ? rows[0] : 1
    readonly property real gap: 3 * s
    readonly property real size: rows.length === 0 ? 0 : Math.max(1, Math.min(
        48 * s,
        (maxHeight - gap * (rows.length - 1)) / rows.length,
        (maxWidth - gap * (perRow - 1)) / perRow))

    width: rows.length ? perRow * size + (perRow - 1) * gap : 0
    height: rows.length ? rows.length * size + (rows.length - 1) * gap : 0

    Accessible.role: Accessible.StaticText
    Accessible.name: Status.heartsLabel(hearts, heartsMax, extra, broken)

    Repeater {
        model: row.quarters.length
        delegate: Item {
            required property int index
            x: (index % row.perRow) * (row.size + row.gap)
            y: Math.floor(index / row.perRow) * (row.size + row.gap)
            width: row.size; height: row.size
            readonly property bool plus: index >= row.normal.length      // an extra container
            readonly property int lost: plus ? 0 : row.gloom[index]      // its quarters broken by gloom

            ThemeIcon {
                anchors.fill: parent
                theme: row.theme
                images: ["heartMissing"]
                kind: "heart"
                color: row.theme.a(row.theme.text, 0.35)
                fill: row.theme.a(row.theme.text, 0.18)
                line: 1.4
            }
            // Quarters 1 to 4: top right, bottom right, bottom left, top left. A missing quarter greys
            // from the top right first (as on the device), so quarter n shows when more than n - 1 are lost.
            // Each reaches a little past the middle lines, so no grey seam shows between two.
            Repeater {
                model: 4
                delegate: Item {
                    required property int index
                    visible: 3 - index < row.quarters[parent.index]
                    readonly property real over: row.size / 24
                    x: index < 2 ? parent.width / 2 - over : 0
                    y: index === 1 || index === 2 ? parent.height / 2 - over : 0
                    width: parent.width / 2 + over; height: parent.height / 2 + over
                    clip: true
                    ThemeIcon {
                        x: -parent.x; y: -parent.y
                        width: parent.parent.width; height: parent.parent.height
                        theme: row.theme
                        images: [(parent.parent.plus ? "heartExtraQuarter" : "heartQuarter") + (parent.index + 1)]
                        kind: "heart"
                        color: parent.parent.plus ? row.theme.warn : row.theme.heart
                        fill: parent.parent.plus ? row.theme.warn : row.theme.heart
                        line: 1.4
                    }
                }
            }
            // Gloom: the game's broken heart over the whole container, else over the quarters it took (they follow the filled
            // ones in the same order). Without the art the quarters are drawn in violet.
            ThemeIcon {
                anchors.fill: parent
                visible: lost === 4 && row.theme.has("heartBroken")
                theme: row.theme
                images: ["heartBroken"]
                kind: "dot"
            }
            Repeater {
                model: lost > 0 && !(lost === 4 && row.theme.has("heartBroken")) ? 4 : 0
                delegate: Item {
                    required property int index
                    readonly property int slot: 3 - index              // 0 = the first quarter to fill
                    visible: slot >= row.quarters[parent.index] && slot < row.quarters[parent.index] + parent.lost
                    readonly property real over: row.size / 24
                    x: index < 2 ? parent.width / 2 - over : 0
                    y: index === 1 || index === 2 ? parent.height / 2 - over : 0
                    width: parent.width / 2 + over; height: parent.height / 2 + over
                    clip: true
                    ThemeIcon {
                        x: -parent.x; y: -parent.y
                        width: parent.parent.width; height: parent.parent.height
                        theme: row.theme
                        images: ["heartBrokenQuarter" + (parent.index + 1)]
                        kind: "heart"
                        color: Qt.rgba(0.56, 0.24, 0.72, 1)
                        fill: Qt.rgba(0.56, 0.24, 0.72, 1)
                        line: 1.4
                    }
                }
            }
        }
    }
}
