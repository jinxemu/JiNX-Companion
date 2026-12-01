.pragma library
// The map's zoom limits and the zoom it opens at (MapView.qml), with no Qt
// in it (tools/selftest.py runs these same functions under node). Zoom is
// screen pixels per world unit.

// z held between lo and hi.
function clamp(z, lo, hi) { return Math.max(lo, Math.min(hi, z)) }

// The zoom the map opens at: the one saved last time, else `start`; always
// inside lo..hi. A saved value that is missing, not a number or not
// positive counts as missing.
function initial(saved, start, lo, hi) {
    const ok = typeof saved === "number" && isFinite(saved) && saved > 0
    return clamp(ok ? saved : start, lo, hi)
}

// ---- the zoom remembered per game and layer. The table is a JSON text {"botw/1/surface": 1.2, ...}
// (one string in the app's settings).
var LEGACY_KEY = "botw/1/surface"      // the one zoom older versions saved is this map's

function key(schema, layer) { return schema + "/" + layer }

// The zoom saved under `k`, or 0 for none. An older version's single saved zoom (`legacy`)
// stands for BotW's map until that one is saved again.
function lookup(table, k, legacy) {
    let t = {}
    try { t = JSON.parse(table || "{}") || {} } catch (e) { t = {} }
    const v = t[k]
    const ok = typeof v === "number" && isFinite(v) && v > 0
    if (ok) return v
    return k === LEGACY_KEY && typeof legacy === "number" && isFinite(legacy) && legacy > 0 ? legacy : 0
}

// The table with `z` saved under `k`; a bad table starts over.
function store(table, k, z) {
    let t = {}
    try { t = JSON.parse(table || "{}") || {} } catch (e) { t = {} }
    if (typeof t !== "object" || Array.isArray(t)) t = {}
    t[k] = z
    return JSON.stringify(t)
}
