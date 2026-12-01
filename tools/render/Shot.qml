// Renders the app in Barry Launcher's real AppHost.qml, offscreen, to a PNG:
// it loads AppHost (which loads the app with `barry`, service and all),
// waits for the state to arrive, calls the app's demo(scene), waits, saves.
//   qml Shot.qml -- <AppHost args: appDir main id name dataDir windowed url token> <scene> <out.png>
import QtQuick

Item {
    id: shot
    readonly property var args: {
        const a = Qt.application.arguments
        return a.slice(a.indexOf("--") + 1)
    }
    readonly property string scene: (args[8] || "map").replace(/^tiles-/, "")
    readonly property string out: args[9] || "/out/shot.png"
    property var host: null

    function loader() {
        const kids = host.contentItem.children
        for (let i = 0; i < kids.length; i++)
            if (kids[i].setSource !== undefined) return kids[i]
        return null
    }
    Component.onCompleted: {
        const c = Qt.createComponent("file:///usr/share/barry_launcher/shell/AppHost.qml")
        if (c.status !== Component.Ready) { console.log("AppHost:", c.errorString()); Qt.exit(2); return }
        host = c.createObject(null)
        first.start()
    }
    Timer {
        id: first
        interval: 2500
        onTriggered: {
            const l = shot.loader()
            if (!l || !l.item) { console.log("app did not load"); Qt.exit(3); return }
            if (["offline", "plain", "waiting", "neutral", "nogame"].indexOf(shot.scene) < 0) l.item.demo(shot.scene)
            second.start()
        }
    }
    Timer {
        id: second
        interval: shot.scene.startsWith("result") ? 3200 : 4500
        onTriggered: shot.host.contentItem.grabToImage(function (r) {
            r.saveToFile(shot.out)
            console.log("saved", shot.out)
            Qt.quit()
        })
    }
}
