// The bottom bar, always there: the hearts (HeartRow) on the left, once the
// game has reported them, and the settings gear on the right. It is the game
// theme's `bottomBar` frame, or a panel color with a line on top.
import QtQuick

Item {
    id: bar
    required property var theme
    required property var vitals
    property real s: 1
    property bool settingsOpen: false
    signal settingsAsked()

    height: 88 * s

    Frame {
        anchors.fill: parent
        theme: bar.theme; s: bar.s
        images: ["bottomBar"]
        color: bar.theme.panel
        borderWidth: 0
        radius: 0
    }
    Rectangle {
        visible: !bar.theme.has("bottomBar")
        anchors.top: parent.top; width: parent.width; height: 2 * bar.s; color: bar.theme.border
    }

    HeartRow {
        id: heartRow
        x: 24 * bar.s
        anchors.verticalCenter: parent.verticalCenter
        visible: bar.vitals.hearts !== undefined
        theme: bar.theme; s: bar.s
        hearts: bar.vitals.hearts !== undefined ? bar.vitals.hearts : 0
        heartsMax: bar.vitals.heartsMax !== undefined ? bar.vitals.heartsMax : 0
        extra: bar.vitals.extraHearts !== undefined ? bar.vitals.extraHearts : 0
        broken: bar.vitals.heartsBroken !== undefined ? bar.vitals.heartsBroken : 0
        maxHeight: bar.height - 16 * bar.s
        maxWidth: gear.x - 48 * bar.s
    }

    // The app's settings (main.qml): on every tab.
    Frame {
        id: gear
        theme: bar.theme; s: bar.s
        x: bar.width - width - 20 * bar.s
        anchors.verticalCenter: parent.verticalCenter
        width: 64 * bar.s; height: width
        images: gearTap.pressed || bar.settingsOpen ? ["buttonPressed", "button"] : ["button"]
        color: gearTap.pressed || bar.settingsOpen ? bar.theme.pressed : bar.theme.a(bar.theme.panel, 0.94)
        Glyph {
            anchors.centerIn: parent
            width: 36 * bar.s; height: width
            kind: "gear"
            color: bar.theme.text
            line: 2.2
        }
        TapHandler { id: gearTap; margin: 30 * bar.s; onTapped: bar.settingsAsked() }     // a bigger target than the button
    }
}
