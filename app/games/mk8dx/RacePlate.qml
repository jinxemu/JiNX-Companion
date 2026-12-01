// One plate of the standings strip: the rank, the racer's face and the first item it holds (the roulette's "?" while one
// spins). The followed racer's plate has the player color. The strip moves the plate (y), and animates it.
import QtQuick

Item {
    id: plate
    required property var theme
    property int rank: 1
    property int slot: 0
    property bool mine: false
    property url faceSource: ""
    // RaceMap.plateItem: {state: "held", kind, count} | {state: "roulette"} | null
    property var heldItem: null
    property url itemSource: ""
    property string itemName: ""
    property color playerColor: "#f2c230"
    property string numberFont: ""
    readonly property real unit: height

    width: unit * 4.0

    Rectangle {
        anchors.fill: parent
        radius: plate.unit * 0.2
        color: plate.mine ? plate.playerColor : plate.theme.a(plate.theme.panel, 0.9)
        border.width: Math.max(1, plate.unit * 0.04)
        border.color: plate.mine ? Qt.lighter(plate.playerColor, 1.4) : plate.theme.border
    }
    Text {
        id: number
        x: plate.unit * 0.08
        width: plate.unit * 0.84
        height: plate.height
        fontSizeMode: Text.HorizontalFit
        minimumPixelSize: 8
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        text: plate.rank
        color: plate.mine ? "#1a1a1a" : plate.theme.text
        font { family: plate.numberFont || plate.theme.titleFont; pixelSize: plate.unit * 0.56; weight: Font.Bold }
    }
    RacerFace {
        x: plate.unit * 0.92
        anchors.verticalCenter: parent.verticalCenter
        width: plate.unit * 0.94
        slot: plate.slot
        source: plate.faceSource
    }
    // The item: the game's icon, or (no icon in the data folder) a plain square with the item's name's first letters.
    Item {
        id: itemBox
        visible: plate.heldItem !== null
        x: plate.width - width - plate.unit * 0.14
        anchors.verticalCenter: parent.verticalCenter
        width: plate.unit * 0.62
        height: width
        readonly property bool roulette: plate.heldItem !== null && plate.heldItem.state === "roulette"
        Image {
            id: itemImg
            anchors.fill: parent
            source: itemBox.roulette ? "" : plate.itemSource
            asynchronous: true
            smooth: true
            fillMode: Image.PreserveAspectFit
            visible: status === Image.Ready
        }
        Rectangle {
            visible: !itemImg.visible
            anchors.fill: parent
            radius: width * 0.22
            color: plate.mine ? Qt.rgba(0, 0, 0, 0.25) : plate.theme.raised
            border.width: Math.max(1, plate.unit * 0.03)
            border.color: plate.mine ? Qt.rgba(0, 0, 0, 0.5) : plate.theme.border
            Text {
                anchors.centerIn: parent
                text: itemBox.roulette ? "?" : plate.itemName.slice(0, 2)
                color: plate.mine ? "#1a1a1a" : plate.theme.text
                font { family: plate.theme.font; pixelSize: plate.unit * 0.36; weight: Font.Bold }
            }
        }
        // A triple item's uses left.
        Text {
            visible: plate.heldItem !== null && plate.heldItem.state === "held" && plate.heldItem.count > 1
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            text: plate.heldItem && plate.heldItem.count > 1 ? "×" + plate.heldItem.count : ""
            color: plate.mine ? "#1a1a1a" : plate.theme.text
            style: Text.Outline
            styleColor: plate.mine ? plate.playerColor : "#000000"
            font { family: plate.numberFont || plate.theme.font; pixelSize: plate.unit * 0.3; weight: Font.Bold }
        }
    }
}
