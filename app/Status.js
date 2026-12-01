.pragma library
// What the status parts show, with no Qt in it (tools/selftest.py runs these
// same functions under node). The dot is shown all the time while it is red
// or yellow. When it turns green it stays for a while, then goes; the app
// starting counts as such a change, because it begins "not connected".
// A drop back to yellow or red shows it again at once.
//
// A state is {level, shown, hold}: level is "bad" (red), "waiting" (yellow)
// or "good" (green); hold is true while the green dot waits to be hidden,
// which is when the caller starts its timer (and stops it otherwise).

function level(moduleUp, channelUp) { return moduleUp ? "good" : channelUp ? "waiting" : "bad" }

// The state at app start.
function start() { return { level: "bad", shown: true, hold: false } }

// The level was just read. Returns the new state.
function observe(state, lvl) {
    if (lvl === state.level)
        return state
    if (lvl === "good")
        return { level: lvl, shown: true, hold: true }
    return { level: lvl, shown: true, hold: false }
}

// The timer ran out.
function expire(state) {
    return state.level === "good" ? { level: state.level, shown: false, hold: false } : state
}

// ---- hearts. `hearts` and `heartsMax` are quarter hearts (PROTOCOL.md). The game's HUD shows
// up to 30 containers, 15 to a row.
var HEARTS_MAX = 30
var HEARTS_ROW = 15

// How many containers: heartsMax / 4, at most the game's 30.
function heartCount(heartsMax) {
    return Math.max(0, Math.min(HEARTS_MAX, Math.floor((heartsMax || 0) / 4)))
}

// The filled quarters (0 to 4) of each container, in order: [4, 4, 3, 0, ...].
// hearts is clamped to what the containers hold; the rest of a part-quarter is dropped.
// `broken` (optional, quarters the gloom has taken, below) are not hearts to fill: hearts stop short of them.
function heartQuarters(hearts, heartsMax, broken) {
    const n = heartCount(heartsMax)
    let left = Math.max(0, Math.min(n * 4 - brokenTotal(broken, heartsMax), Math.floor(hearts || 0)))
    const out = []
    for (let i = 0; i < n; i++) {
        out.push(Math.min(4, left))
        left = Math.max(0, left - 4)
    }
    return out
}

// Gloom (Tears of the Kingdom's BreakLife, `status.heartsBroken`, quarter hearts like `hearts`): it takes quarters from the
// end of the last containers and they stay broken. The broken quarters in the whole count, at most all of them.
function brokenTotal(broken, heartsMax) {
    return Math.max(0, Math.min(heartCount(heartsMax) * 4, Math.floor(broken || 0)))
}

// The broken quarters (0 to 4) of each container, in order, the last container first to fill: [0, 0, 1, 4, 4].
function brokenQuarters(broken, heartsMax) {
    const n = heartCount(heartsMax)
    let left = brokenTotal(broken, heartsMax)
    const out = []
    for (let i = 0; i < n; i++) out.push(0)
    for (let i = n - 1; i >= 0 && left > 0; i--) {
        out[i] = Math.min(4, left)
        left -= out[i]
    }
    return out
}

// The extra hearts some games add (a food's, a Stamina/Heart upgrade's: yellow ones after the normal ones):
// `extra` is in quarter hearts too. Returns the filled quarters of each extra container, [4, 4, 2], cut so
// the normal and extra containers together stay within the game's 30.
function extraQuarters(extra, heartsMax) {
    const room = Math.max(0, HEARTS_MAX - heartCount(heartsMax))
    const n = Math.min(room, Math.ceil(Math.max(0, Math.floor(extra || 0)) / 4))
    let left = Math.max(0, Math.floor(extra || 0))
    const out = []
    for (let i = 0; i < n; i++) {
        out.push(Math.min(4, left))
        left = Math.max(0, left - 4)
    }
    return out
}

// The containers per row: one row up to 15, then 15 and the rest.
function heartRows(count) {
    return count > HEARTS_ROW ? [HEARTS_ROW, count - HEARTS_ROW] : count > 0 ? [count] : []
}

// What a screen reader says: "7 and 3/4 of 13 hearts".
function heartsLabel(hearts, heartsMax, extra, broken) {
    const q = heartQuarters(hearts, heartsMax, broken).reduce((t, v) => t + v, 0)
    const part = ["", " and 1/4", " and 1/2", " and 3/4"][q % 4]
    const x = extraQuarters(extra, heartsMax).reduce((t, v) => t + v, 0)
    const more = x > 0 ? ", and " + Math.floor(x / 4) + ["", " and 1/4", " and 1/2", " and 3/4"][x % 4] + " extra" : ""
    const b = brokenTotal(broken, heartsMax)
    const gloom = b > 0 ? ", " + (b < 4 ? ["", "1/4", "1/2", "3/4"][b] : Math.floor(b / 4) + ["", " and 1/4", " and 1/2", " and 3/4"][b % 4]) + " broken" : ""
    return Math.floor(q / 4) + part + " of " + heartCount(heartsMax) + " hearts" + more + gloom
}

// ---- the map's own build (the service's assetsBuild event, PROTOCOL.md): one quiet line while JiNX makes
// the map from the running game, one clear line when it could not; nothing otherwise.
function buildText(build) {
    if (!build) return ""
    if (build.state === "building")
        return "Building map from your game… " + Math.max(0, Math.min(99, build.percent | 0)) + "%"
    if (build.state === "failed")
        return "The map could not be built" + (build.message ? ": " + build.message : "")
    return ""
}
