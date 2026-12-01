// The card at the bottom of the map for what the player tapped: a point
// (Travel), a pin (Remove, in a game that lets the app change pins) or an empty
// spot (Place a pin).
import QtQuick
import "Profiles.js" as Profiles

Frame {
    id: card
    required property var link
    property var selected: null
    property var player: null
    property string pinIcon: "pin"
    property int focusIndex: 0          // controller: which button
    signal closeAsked()
    signal travelAsked(var point)
    signal pinRemoveAsked(var pin)
    signal pinPlaceAsked(real x, real z, string icon)

    readonly property string kind: selected ? selected.kind : ""
    readonly property var item: selected && selected.item ? selected.item : null
    readonly property bool canAct: link.moduleUp && !link.pending
    readonly property var profile: link.profile
    readonly property bool pinEdit: profile.pinEdit
    readonly property int closeFocus: kind === "pin" && !pinEdit ? 0 : 1   // the close button is first when nothing else is there
    readonly property var pinIcons: profile.pinIcons || ["pin"]
    // A colored pin without its art: the app's pin in that color (as on the map).
    readonly property var tints: ({ red: "#e5483a", blue: "#3f7fe0", yellow: "#f2c230", green: "#4cbb52",
                                    purple: "#9b59d0", lightblue: "#5fd0f0" })

    visible: selected !== null
    height: 210 * s
    images: ["card", "panel"]
    color: theme.a(theme.panel, 0.97)
    onSelectedChanged: { focusIndex = 0; if (pinIcons.indexOf(pinIcon) < 0) pinIcon = pinIcons[0] }

    function distanceText(x, z) {
        if (!player) return ""
        const d = Math.hypot(x - player.x, z - player.z)
        return d >= 1000 ? (d / 1000).toFixed(1) + " km away" : Math.round(d) + " m away"
    }
    // Controller A on the card: the focused button.
    function activate() {
        if (kind === "point" && focusIndex === 0 && travelBtn.enabled) travelBtn.clicked()
        else if (kind === "pin" && pinEdit && focusIndex === 0 && removeBtn.enabled) removeBtn.clicked()
        else if (kind === "spot" && focusIndex === 0 && placeBtn.enabled) placeBtn.clicked()
        else closeAsked()
    }

    // Swallow touches so the map under the card neither pans nor takes the tap (which would close the card).
    MouseArea { anchors.fill: parent }

    Frame {
        id: badge
        theme: card.theme; s: card.s
        x: 28 * card.s
        anchors.verticalCenter: parent.verticalCenter
        width: 130 * card.s
        height: width
        images: ["slot"]
        radius: width / 2
        color: card.theme.surface
        borderColor: card.item && card.item.unlocked ? card.theme.accent : card.theme.border
        borderWidth: 3 * card.s
        ThemeIcon {
            readonly property string what: card.kind === "point" && card.item ? card.item.type
                                          : card.kind === "pin" && card.item ? card.item.icon
                                          : card.pinIcon
            readonly property bool off: card.kind === "point" && card.item !== null && !card.item.unlocked
            anchors.centerIn: parent
            theme: card.theme
            width: (card.theme.has(images[0] || "") ? 96 : 78) * card.s; height: width
            images: card.kind === "point" ? (off ? ["map_" + what + "_off", "map_" + what] : ["map_" + what]) : ["pin_" + what]
            opacity: off ? 0.6 : 1
            kind: what
            color: off ? card.theme.textDim : card.theme.accent
            line: 1.8
        }
    }

    Column {
        anchors.left: badge.right
        anchors.leftMargin: 28 * card.s
        anchors.right: buttons.left
        anchors.rightMargin: 20 * card.s
        anchors.verticalCenter: parent.verticalCenter
        spacing: 8 * card.s
        Text {
            width: parent.width
            elide: Text.ElideRight
            text: card.kind === "point" && card.item ? card.item.name
                : card.kind === "pin" ? (card.item && (String(card.item.id).indexOf("stamp:") === 0
                                                      || String(card.item.icon).indexOf("stamp_") === 0) ? "Stamp" : "Pin")
                : "Place a pin here"
            color: card.theme.text
            font { family: card.theme.titleFont; pixelSize: 40 * card.s; weight: Font.Bold }
        }
        Text {
            width: parent.width
            elide: Text.ElideRight
            visible: text !== ""
            text: {
                if (card.kind === "point" && card.item) {
                    const p = card.item
                    const st = !p.travel ? "Not a travel point" : p.unlocked ? "Activated" : "Not activated yet"
                    return Profiles.kindOf(card.profile, p.type).name + "  ·  " + st + "  ·  " + card.distanceText(p.x, p.z)
                }
                if (card.kind === "pin" && card.item) return card.distanceText(card.item.x, card.item.z)
                return ""
            }
            color: card.theme.textDim
            font { family: card.theme.font; pixelSize: 28 * card.s }
        }
        // A hint, not a rule: the game decides.
        Text {
            width: parent.width
            wrapMode: Text.Wrap
            visible: card.kind === "point" && card.item && card.item.unlocked && card.item.travel
                     && card.link.vitals && card.link.vitals.canWarp === false
            text: card.link.vitals && card.link.vitals.inCombat ? "Enemies are near: the game will likely say no."
                                                                : "The game may not allow travel right now."
            color: card.theme.text
            font { family: card.theme.font; pixelSize: 26 * card.s; italic: true }
        }
        Flow {
            visible: card.kind === "spot"
            width: parent.width
            spacing: 8 * card.s
            Repeater {
                model: card.pinIcons
                Frame {
                    id: pinChoice
                    required property string modelData
                    required property int index
                    readonly property bool on: card.pinIcon === modelData
                    theme: card.theme; s: card.s
                    width: 54 * card.s; height: width
                    images: ["slot"]
                    color: on ? card.theme.lit : card.theme.raised
                    borderColor: on ? card.theme.accent : card.theme.border
                    ThemeIcon {
                        anchors.centerIn: parent
                        theme: card.theme
                        readonly property string tint: card.tints[pinChoice.modelData] || ""
                        width: (card.theme.has("pin_" + pinChoice.modelData) ? 44 : 32) * card.s; height: width
                        images: ["pin_" + pinChoice.modelData]
                        kind: tint ? "pin" : Profiles.pinGlyph(pinChoice.modelData)
                        color: pinChoice.on ? card.theme.litText : card.theme.text
                        fill: tint || "transparent"
                    }
                    Selection { theme: card.theme; s: card.s; visible: pinChoice.on; out: 2 * card.s }
                    TapHandler { gesturePolicy: TapHandler.WithinBounds; onTapped: card.pinIcon = pinChoice.modelData }
                }
            }
        }
    }

    Row {
        id: buttons
        anchors.right: parent.right
        anchors.rightMargin: 24 * card.s
        anchors.verticalCenter: parent.verticalCenter
        spacing: 16 * card.s
        ActionButton {
            id: travelBtn
            visible: card.kind === "point"
            theme: card.theme; s: card.s
            text: "Travel"
            glyph: "bolt"
            kind: "primary"
            focused: card.focusIndex === 0
            enabled: card.canAct && card.item !== null && card.item.travel === true && card.item.unlocked === true
            onClicked: card.travelAsked(card.item)
        }
        ActionButton {
            id: removeBtn
            visible: card.kind === "pin" && card.pinEdit && !(card.item && card.item.fixed)   // not the game's own markers
            theme: card.theme; s: card.s
            text: "Remove pin"
            kind: "danger"
            focused: card.focusIndex === 0
            enabled: card.canAct
            onClicked: card.pinRemoveAsked(card.item)
        }
        ActionButton {
            id: placeBtn
            visible: card.kind === "spot"
            theme: card.theme; s: card.s
            text: "Place"
            kind: "primary"
            focused: card.focusIndex === 0
            enabled: card.canAct
            onClicked: card.pinPlaceAsked(card.selected.x, card.selected.z, card.pinIcon)
        }
        ActionButton {
            theme: card.theme; s: card.s
            implicitWidth: 92 * card.s
            glyph: "close"
            focused: card.focusIndex === card.closeFocus
            onClicked: card.closeAsked()
        }
    }
}
