// The description row of the game's pause menu for something edible: the hearts it restores (full ones, a
// part-heart in quarters, a black heart for none, yellow ones for extra hearts) in one box, and in another the
// effect's icon once per level and the hourglass with the time as m:ss. Pictures and sizes are the game's
// (theme `descHeart*`, `descFx_<kind>`, `descTimer`, `descLayout`); without them the app's own hearts and
// line icons. View only: Food.js says what to draw.
import QtQuick
import "Food.js" as Food

Item {
    id: row
    required property var theme
    required property var item
    property real s: 1
    readonly property var e: item && item.effect ? item.effect : null
    readonly property var hr: Food.heartRow(item)
    readonly property int fxCount: Food.effectIcons(e)
    readonly property bool timed: !!e && e.duration > 0
    // One pane of the game is 32 px; the row is drawn a little smaller than the game's 32 at 1:1.
    readonly property real u: 36 * s
    readonly property var lay: theme.descLayout
    readonly property real heartStep: lay.heart.step * u / lay.heart.size[0]
    readonly property real fxStep: lay.effect.step * u / lay.effect.size[0]
    readonly property int heartCount: hr.none ? 1 : hr.full + (hr.quarter ? 1 : 0) + hr.extra
    readonly property real boxH: 46 * s
    readonly property real pad: 8 * s
    // The hearts shrink their step when there are many (a dish can restore twenty).
    readonly property real stepUsed: heartCount > 1 ? Math.min(heartStep, (width * 0.9 - 2 * pad - u) / (heartCount - 1)) : heartStep
    readonly property real heartsW: u + (heartCount - 1) * stepUsed + 2 * pad
    height: boxH

    Rectangle {
        id: heartsBox
        width: row.heartsW; height: row.boxH
        color: row.theme.a(row.theme.scrim, 0.55)
        border.width: 1.5 * row.s; border.color: row.theme.border
        Repeater {
            model: row.heartCount
            Item {
                id: hp
                required property int index
                x: row.pad + index * row.stepUsed
                anchors.verticalCenter: parent.verticalCenter
                width: row.u; height: row.u
                readonly property int kind: row.hr.none ? 3 : index < row.hr.full ? 0
                                          : index < row.hr.full + (row.hr.quarter ? 1 : 0) ? 1 : 2   // 0 full, 1 part, 2 yellow, 3 none
                ThemeIcon {
                    anchors.fill: parent
                    theme: row.theme
                    images: hp.kind === 0 ? ["descHeart"] : hp.kind === 2 ? ["descHeartExtra"] : ["descHeartNone"]
                    kind: "heart"
                    color: hp.kind === 3 ? row.theme.a(row.theme.text, 0.35) : hp.kind === 2 ? row.theme.warn : row.theme.heart
                    fill: hp.kind === 0 ? row.theme.heart : hp.kind === 2 ? row.theme.warn : row.theme.a(row.theme.text, 0.15)
                    line: 1.4
                }
                Repeater {
                    model: hp.kind === 1 ? row.hr.quarter : 0
                    ThemeIcon {
                        required property int index
                        anchors.fill: parent
                        theme: row.theme
                        images: ["descHeartQuarter" + (index + 1)]
                        visible: showsArt
                        kind: "dot"
                    }
                }
            }
        }
    }

    Rectangle {
        id: fxBox
        visible: row.fxCount > 0
        x: row.heartsW + 8 * row.s
        height: row.boxH
        width: row.pad * 2 + row.u + (row.fxCount - 1) * row.fxStep + (row.timed ? 10 * row.s + timerRow.width : 0)
        color: row.theme.a(row.theme.scrim, 0.55)
        border.width: 1.5 * row.s; border.color: row.theme.border
        Repeater {
            model: row.fxCount
            ThemeIcon {
                required property int index
                x: row.pad + index * row.fxStep
                anchors.verticalCenter: parent.verticalCenter
                width: row.u; height: row.u
                theme: row.theme
                images: row.e ? ["descFx_" + row.e.kind, "fx_" + row.e.kind] : []
                kind: row.e && row.e.kind ? "fx_" + (row.e.kind === "cold_resist" ? "cold" : row.e.kind === "heat_resist" ? "heat"
                                                      : row.e.kind === "fire_resist" ? "fire" : row.e.kind === "speed" ? "speed"
                                                      : row.e.kind === "stealth" ? "stealth" : "stamina") : "dot"
                color: row.theme.text
            }
        }
        Row {
            id: timerRow
            visible: row.timed
            x: row.pad + row.u + (row.fxCount - 1) * row.fxStep + 10 * row.s
            anchors.verticalCenter: parent.verticalCenter
            spacing: (row.lay.timer && row.lay.timer.textOffset !== undefined ? row.lay.timer.textOffset : 7) * row.s
            ThemeIcon {
                anchors.verticalCenter: parent.verticalCenter
                width: 20 * row.s; height: width
                theme: row.theme
                images: ["descTimer"]
                kind: "dot"
                visible: showsArt
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: row.timed ? Food.duration(row.e.duration) : ""
                color: row.theme.good
                font { family: row.theme.font; pixelSize: 26 * row.s; weight: Font.DemiBold }
            }
        }
    }
}
