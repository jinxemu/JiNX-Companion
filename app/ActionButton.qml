// A big touch button in the game's look: the theme's button frames
// ("button", "buttonPressed", "buttonPrimary", "buttonDanger") and its
// selection frame ("select") when chosen. kind: "normal", "primary" or "danger".
import QtQuick

Item {
    id: b
    required property var theme
    property real s: 1
    property string text: ""
    property string glyph: ""
    property string kind: "normal"
    property bool focused: false   // chosen with the controller
    signal clicked()

    implicitHeight: 92 * s
    implicitWidth: label.implicitWidth + (glyph ? 120 : 72) * s
    opacity: enabled ? 1 : 0.4

    Frame {
        anchors.fill: parent
        theme: b.theme
        s: b.s
        images: tap.pressed ? ["buttonPressed", "button"]
              : b.kind === "primary" ? ["buttonPrimary", "button"]
              : b.kind === "danger" ? ["buttonDanger", "button"]
              : ["button"]
        color: tap.pressed ? b.theme.pressed
             : b.kind === "primary" ? b.theme.lit
             : b.kind === "danger" ? b.theme.danger
             : b.theme.raised
        borderColor: b.kind === "primary" ? b.theme.accent : b.kind === "danger" ? b.theme.dangerText : b.theme.border
    }
    Selection {
        theme: b.theme
        s: b.s
        visible: b.focused
    }

    Row {
        anchors.centerIn: parent
        spacing: 14 * b.s
        Glyph {
            visible: b.glyph !== ""
            kind: b.glyph
            width: 40 * b.s
            height: width
            anchors.verticalCenter: parent.verticalCenter
            color: label.color
        }
        Text {
            id: label
            text: b.text
            color: b.kind === "primary" ? b.theme.litText : b.kind === "danger" ? b.theme.dangerText : b.theme.text
            font { family: b.theme.font; pixelSize: 34 * b.s; weight: Font.DemiBold }
            anchors.verticalCenter: parent.verticalCenter
        }
    }
    TapHandler {
        id: tap
        enabled: b.enabled
        onTapped: b.clicked()
    }
}
