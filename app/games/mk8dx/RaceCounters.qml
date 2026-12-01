// The followed racer's lap ("LAP 2/3") and coins, top right. The digits use the game's race number font when theme.json has
// one, the coin its icon (images.coin); without them a plain gold coin of the app's own.
import QtQuick

Column {
    id: counters
    required property var theme
    property real s: 1
    property string lap: ""
    property string coins: ""
    property url coinSource: ""
    property string numberFont: ""
    spacing: 6 * s

    Text {
        anchors.right: parent.right
        visible: counters.lap !== ""
        text: counters.lap
        color: counters.theme.text
        style: Text.Outline
        styleColor: "#000000"
        font { family: counters.numberFont || counters.theme.titleFont; pixelSize: 54 * counters.s; weight: Font.Bold }
    }
    Row {
        anchors.right: parent.right
        visible: counters.coins !== ""
        spacing: 10 * counters.s
        Item {
            anchors.verticalCenter: parent.verticalCenter
            width: 46 * counters.s
            height: width
            Image {
                id: coinImg
                anchors.fill: parent
                source: counters.coinSource
                asynchronous: true
                smooth: true
                fillMode: Image.PreserveAspectFit
                visible: status === Image.Ready
            }
            Rectangle {
                visible: !coinImg.visible
                anchors.fill: parent
                radius: width / 2
                color: "#f2c230"
                border.width: 3 * counters.s
                border.color: "#a8801a"
            }
        }
        Text {
            text: counters.coins
            color: counters.theme.text
            style: Text.Outline
            styleColor: "#000000"
            font { family: counters.numberFont || counters.theme.titleFont; pixelSize: 54 * counters.s; weight: Font.Bold }
        }
    }
}
