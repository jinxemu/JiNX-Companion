// The course banner of the intro: the cup's icon and name, the cc, and the course's name, on a band over the map.
// The fonts are the game's when theme.json names them (title: the course name; text: the rest).
import QtQuick

Item {
    id: banner
    required property var theme
    property real s: 1
    // RaceMap.banner: {course, cup, cupIcon (a url or ""), cc}
    property string course: ""
    property string cup: ""
    property string cc: ""
    property url cupSource: ""
    property string titleFont: ""
    property string textFont: ""

    implicitHeight: 190 * s

    Rectangle {
        anchors.fill: parent
        radius: 16 * banner.s
        color: banner.theme.a(banner.theme.panel, 0.92)
        border.width: 3 * banner.s
        border.color: banner.theme.accent
    }
    // The cup's icon, when the data folder has it; the text alone otherwise.
    Image {
        id: cupImg
        x: 26 * banner.s
        anchors.verticalCenter: parent.verticalCenter
        width: 120 * banner.s
        height: width
        source: banner.cupSource
        asynchronous: true
        smooth: true
        fillMode: Image.PreserveAspectFit
        visible: status === Image.Ready
    }
    Column {
        x: cupImg.visible ? cupImg.x + cupImg.width + 26 * banner.s : 40 * banner.s
        width: parent.width - x - 30 * banner.s
        anchors.verticalCenter: parent.verticalCenter
        spacing: 6 * banner.s
        Text {
            width: parent.width
            elide: Text.ElideRight
            visible: text !== ""
            text: (banner.cc + (banner.cc !== "" && banner.cup !== "" ? " " : "") + banner.cup).trim()
            color: banner.theme.accent
            font { family: banner.textFont || banner.theme.font; pixelSize: 36 * banner.s; weight: Font.DemiBold }
        }
        Text {
            width: parent.width
            elide: Text.ElideRight
            text: banner.course
            color: banner.theme.text
            font { family: banner.titleFont || banner.theme.titleFont; pixelSize: 62 * banner.s; weight: Font.Bold }
        }
    }
}
