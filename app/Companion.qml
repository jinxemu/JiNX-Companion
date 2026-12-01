// The connection to the game (PROTOCOL.md): a WebSocket to the app's
// service, which bridges to the emulator's companion channel. It keeps the
// newest state, sends commands, and tracks the one command in flight
// until both its result and the fresh state after it have arrived. It never
// changes the state on its own guess.
import QtQuick
import QtWebSockets
import "Profiles.js" as Profiles
import "Status.js" as Status

QtObject {
    id: link

    // From AppHost: barry.serviceUrl ("http://127.0.0.1:PORT/") and token.
    property string serviceUrl: ""
    property string token: ""
    // The game: the profile (Profiles.js) of the schema in the emulator's hello, else of the running game's
    // title id (before its module has said hello). A running game no profile knows gets the neutral profile
    // (schema "": no pack, no game's look). With no game running: the service's last game (its assets event
    // names it), else the default.
    readonly property var profile: Profiles.resolve(hello, assets !== null ? assets.game : null)
    readonly property string schema: profile.schema
    readonly property string targetVersion: profile.target

    // What we know.
    property bool serviceUp: false       // the WebSocket to the service is open
    property bool channelUp: false       // the service reaches the emulator
    property var hello: null             // the emulator's hello
    readonly property bool moduleUp: hello !== null && hello.schema === schema
    readonly property bool gameRunning: hello !== null && hello.title !== null && hello.title !== undefined
    readonly property bool versionMatches: !gameRunning || Profiles.versionMatches(profile, hello.title.version)
    // The connection dot (Status.js): shown while red or yellow, and for
    // dotHoldMs after it turns green. The start counts as "not connected".
    readonly property string level: Status.level(moduleUp, channelUp)
    property int dotHoldMs: 15000       // the tests and renders may shorten it
    property var dot: Status.start()
    readonly property bool dotShown: dot.shown
    onLevelChanged: {
        dot = Status.observe(dot, level)
        if (dot.hold) dotHold.restart(); else dotHold.stop()
    }
    readonly property Timer dotHold: Timer {
        interval: link.dotHoldMs
        onTriggered: link.dot = Status.expire(link.dot)
    }
    property int seq: -1
    property var playerRaw: null     // payload "player" as the game sent it
    // Where the map draws the player: inside a shrine (player.interior) the game's coordinates are the shrine's own, so
    // the player stands at the shrine's point (player.place) on the map (Profiles.playerSpot).
    readonly property var player: Profiles.playerSpot(profile, playerRaw, mapData)
    property var menu: null          // payload "menu": {page, visibleTabs} while the game's pause menu is open, else null
    property var vitals: null       // payload "status"
    property var mapData: null
    property var inventory: null
    property var race: null          // payload "race" (mk8dx/1): the race's scene, phase, course, laps; null before the game says
    property var racers: []          // payload "racers" (mk8dx/1): the racers with their ranks, places, laps, coins and items
    property bool loading: false         // the game shows a loading screen
    property var assets: null            // the game assets in the data folder, from the service
    property var reveals: ({})           // per layer id: regions.json + labels.json (the map's reveal), from the service; absent without them
    property var recipes: null           // the cooking table (recipes.json), from the service; null without one
    // JiNX making the map from the running game (the service's assetsBuild event): {state: "building" | "failed",
    // percent, part, reason, message} while it builds or after it failed; null otherwise.
    property var build: null

    // The command in flight: {id, action, args, label, phase: "sent"|"acked"|"result"}.
    property var pending: null
    // The newest result to show: {status, reason, message, label, action, at}.
    property var lastResult: null
    signal resultArrived(var r)

    property int nextId: 1
    property int missedPongs: 0

    readonly property WebSocket socket: WebSocket {
        url: link.serviceUrl
             ? link.serviceUrl.replace(/^http/, "ws") + "ws?token=" + encodeURIComponent(link.token)
             : ""
        active: url !== ""
        onStatusChanged: function (st) {
            link.serviceUp = st === WebSocket.Open
            if (st === WebSocket.Open) {
                link.missedPongs = 0
                link.send({ type: "hello", client: "wayfarer", clientVersion: "0.1.0", schemas: Profiles.schemas() })
            } else if (st === WebSocket.Closed || st === WebSocket.Error) {
                link.channelUp = false
                link.build = null
                link.forget()
                link.retry.restart()
            }
        }
        onTextMessageReceived: function (text) { link.receive(text) }
    }

    readonly property Timer retry: Timer {
        interval: 2000
        onTriggered: { link.socket.active = false; link.socket.active = link.socket.url !== "" }
    }
    readonly property Timer pinger: Timer {
        interval: 5000
        repeat: true
        running: link.serviceUp
        onTriggered: {
            if (++link.missedPongs > 3) {
                link.missedPongs = 0
                link.socket.active = false
                link.retry.restart()
                return
            }
            link.send({ type: "ping", t: Date.now() })
        }
    }
    // A command with no result in time: the module has its own limits (15 s
    // travel, 5 s others); this is the app's last resort.
    readonly property Timer giveUp: Timer {
        interval: 25000
        onTriggered: if (link.pending) link.finish({ id: link.pending.id, status: "timeout",
                                                     message: "The game did not answer." })
    }

    function forget() {
        hello = null; seq = -1; playerRaw = null; menu = null; vitals = null; mapData = null; inventory = null
        race = null; racers = []
        loading = false
        if (pending) finish({ id: pending.id, status: "error", reason: "no_game", message: "The connection was lost." })
    }

    function send(obj) {
        obj.v = 1
        if (socket.status === WebSocket.Open)
            socket.sendTextMessage(JSON.stringify(obj))
    }

    function receive(text) {
        let m
        try { m = JSON.parse(text) } catch (e) { return }
        if (!m || typeof m !== "object")
            return
        if (m.v > 1) {
            console.log("protocol version", m.v, "is newer than this app's")
            return
        }
        switch (m.type) {
        case "hello":
            forget()
            hello = m
            break
        case "state": {
            if (m.schema && m.schema !== schema)
                return
            seq = m.seq
            const p = m.payload || {}
            // A section present replaces ours whole.
            if (p.player !== undefined) playerRaw = p.player
            if (p.menu !== undefined) menu = p.menu
            if (p.status !== undefined) vitals = p.status
            if (p.map !== undefined) mapData = p.map
            if (p.inventory !== undefined) inventory = p.inventory
            if (p.race !== undefined) race = p.race
            if (p.racers !== undefined) racers = Array.isArray(p.racers) ? p.racers : []
            if (pending && pending.phase === "result" && m.full)
                clearPending()
            break
        }
        case "ack":
            if (pending && m.id === pending.id)
                pending = Object.assign({}, pending, { phase: "acked" })
            break
        case "result":
            if (pending && m.id === pending.id)
                finish(m)
            break
        case "event":
            if (m.kind === "channel") {
                channelUp = m.connected === true
                if (!channelUp) { build = null; forget() }
            } else if (m.kind === "loading") {
                loading = m.active === true
            } else if (m.kind === "assets") {
                if (assets !== null && assets.game !== m.game) {   // another game's files follow
                    reveals = ({})
                    recipes = null
                }
                assets = m
            } else if (m.kind === "reveal") {
                const r = Object.assign({}, reveals)         // files, not game state: kept when the game goes away
                if (m.reveal) r[m.layer || profile.layers[0].id] = m.reveal; else delete r[m.layer || profile.layers[0].id]
                reveals = r
            } else if (m.kind === "assetsBuild") {
                build = m.state === "building" || m.state === "failed" ? m : null
            } else if (m.kind === "recipes") {
                recipes = m.recipes || null      // a file, not game state: kept when the game goes away
            }
            break
        case "pong":
            missedPongs = 0
            break
        case "error":
            console.log("companion error:", m.code, m.message)
            break
        }
    }

    function finish(r) {
        giveUp.stop()
        const label = pending ? pending.label : ""
        const action = pending ? pending.action : ""
        lastResult = { status: r.status, reason: r.reason || "", message: r.message || "",
                       label: label, action: action, at: Date.now() }
        // done/refused/timeout: a fresh state follows; wait for it.
        if (pending && (r.status === "done" || r.status === "refused" || r.status === "timeout"))
            pending = Object.assign({}, pending, { phase: "result" })
        else
            clearPending()
        settle.restart()
        resultArrived(lastResult)
    }
    // The fresh state should follow at once; don't hang if it doesn't.
    readonly property Timer settle: Timer {
        interval: 3000
        onTriggered: if (link.pending && link.pending.phase === "result") link.clearPending()
    }
    function clearPending() { pending = null; settle.stop() }

    // Send one command. label: what the player sees ("Eat Apple").
    function command(action, args, label) {
        if (pending || !moduleUp)
            return false
        const id = "c-" + (nextId++)
        pending = { id: id, action: action, args: args, label: label, phase: "sent" }
        send({ type: "command", id: id, basedOn: seq, action: action, args: args })
        giveUp.restart()
        return true
    }
}
