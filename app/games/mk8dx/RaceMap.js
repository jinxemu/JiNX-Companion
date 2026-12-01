.pragma library
// The race screen's logic for Mario Kart 8 Deluxe (games/mk8dx/RacePack.qml), with no Qt in it (tools/selftest.py runs
// these same functions under node). It follows docs/PROTOCOL-MK8DX.md, "The bottom screen", which follows Mario Kart 7's
// bottom screen; nothing here knows anything of the game beyond what that document and docs/ASSETS-MK8DX.md say.
//
// Space. A course's map picture has pixels (u to the right, v down). `camera` is the course's camera.json
// ({width, height, toMap, fit}); the module's world positions land on the picture with toMap. Mirror mode (`flip`, see
// flipped) turns the picture around its vertical middle line: the picture is drawn mirrored and every projected point
// is mirrored with it (u becomes width - u), so everything below works in the picture as it is drawn. A direction on the
// screen is a heading in degrees, 0 = up the picture, clockwise (so 90 = right).
//
// The two views of the bottom screen, as view objects {cx, cy, scale, rotation}: the picture point (cx, cy) is at the
// middle of the screen, `scale` is screen pixels per picture pixel, and the picture is turned by `rotation` degrees
// (clockwise) around that point; toScreen puts a picture point on the screen. The racers' icons are drawn upright at
// their screen points, never turned with the picture.
//   zoom      a fixed close scale (zoomScale, ZOOM_FACTOR times the overview's), centered on the followed racer and turned so that racer's forward
//             direction points up (rotation = - the racer's heading)
//   overview  the whole course (camera.fit) fitted to the screen, fixed orientation (rotation 0)

// The zoom view's scale as a multiple of the overview's (the whole course fitted to the screen). Mario Kart 7 drew its zoom
// view from a separate high-resolution aerial picture, at 1 texel per pixel (240/1024 of the course across the screen's
// shorter side). Mario Kart 8 Deluxe has only the 480 to 512 pixel road-outline map, so at that share it would be magnified
// about 11 times: a black field with a blurry white blob. A fixed multiple of the overview scale keeps the road crisp
// enough and still shows a stretch of track around the racer (about 40 percent of the box across the shorter side).
var ZOOM_FACTOR = 2.5
// Smoothing between updates (the module sends about 15 a second): an icon or the view's angle goes toward its newest
// value with these time constants (seconds), so it is about a frame behind at 15 Hz and never overshoots; a move longer
// than SNAP_SHARE of the course's box (a respawn, a new race) jumps instead.
var POS_TAU = 0.08
var ANGLE_TAU = 0.12
var SNAP_SHARE = 0.2
// A plate that changed places keeps its sliding look (on top of the others) for this long, milliseconds.
var SLIDE_MS = 420
// The overview's move when the strip or the counters come and go (time constant, seconds).
var VIEW_TAU = 0.12
var PHASE_RANK = { loading: 0, intro: 1, countdown: 2, racing: 3, finished: 4 }

function zoomFactor() { return ZOOM_FACTOR }
function constants() { return { zoomFactor: ZOOM_FACTOR, posTau: POS_TAU, angleTau: ANGLE_TAU, snapShare: SNAP_SHARE, slideMs: SLIDE_MS, viewTau: VIEW_TAU } }

function isNum(v) { return typeof v === "number" && isFinite(v) }
function hasPos(r) { return !!r && isNum(r.x) && isNum(r.y) && isNum(r.z) }
function hasDir(r) { return hasPos(r) && Array.isArray(r.fwd) && r.fwd.length === 3 && r.fwd.every(isNum) && (r.fwd[0] !== 0 || r.fwd[1] !== 0 || r.fwd[2] !== 0) }

// Is this a camera.json the projection can use?
function validCamera(c) {
    return !!c && isNum(c.width) && isNum(c.height) && c.width > 0 && c.height > 0 && Array.isArray(c.toMap) && c.toMap.length === 2
        && c.toMap.every(r => Array.isArray(r) && r.length === 4 && r.every(isNum))
        && Array.isArray(c.fit) && c.fit.length === 4 && c.fit.every(isNum) && c.fit[2] > c.fit[0] && c.fit[3] > c.fit[1]
}

// ---- who and what

// The racer the screen follows: the local racer on split-screen view 0, else the first local racer, else rank 1 (else the
// best rank there is, else the first racer), never a Time Trial ghost. null without racers.
function followed(racers) {
    if (!Array.isArray(racers)) return null
    const all = racers.filter(r => !!r && r.ghost !== true)       // a Time Trial ghost is never the one followed
    if (all.length === 0) return null
    const locals = all.filter(r => r.local === true).sort((a, b) => a.slot - b.slot)
    const first = locals.find(r => r.screen === 0)
    if (first) return first
    if (locals.length) return locals[0]
    const ranked = all.filter(r => isNum(r.rank)).sort((a, b) => a.rank - b.rank || a.slot - b.slot)
    return ranked.length ? ranked[0] : all[0]
}

// Does the app flip the map for this race? Mirror mode on, and the profile says the game flips the map (mirrorFlipsMap).
function flipped(prof, race) {
    return !!prof && prof.mirrorFlipsMap === true && !!race && race.mirror === true
}

// A new race (the view goes back to zoom): the first race state, a race scene after another scene, another course, or a
// phase that goes back (the finish or the race to the intro or the countdown).
function newRace(prev, next) {
    if (!next || next.scene !== "race") return false
    if (!prev || prev.scene !== "race") return true
    if (prev.course !== next.course) return true
    const a = PHASE_RANK[prev.phase], b = PHASE_RANK[next.phase]
    return a !== undefined && b !== undefined && b < a
}

function toggleView(view) { return view === "zoom" ? "overview" : "zoom" }

// ---- the projection

// A world position on the picture as drawn: {u, v}.
function project(camera, flip, p) {
    const m = camera.toMap
    const u = m[0][0] * p.x + m[0][1] * p.y + m[0][2] * p.z + m[0][3]
    const v = m[1][0] * p.x + m[1][1] * p.y + m[1][2] * p.z + m[1][3]
    return { u: flip ? camera.width - u : u, v: v }
}

// The racer's forward direction on the picture as drawn, as a heading in degrees in (-180, 180] (0 = up, clockwise): the
// projection of position + fwd minus that of the position. null without a direction. (fwd may be any length, so it is made
// one world unit long first.)
function heading(camera, flip, racer) {
    if (!hasDir(racer)) return null
    const f = racer.fwd
    const n = Math.sqrt(f[0] * f[0] + f[1] * f[1] + f[2] * f[2])
    if (!(n > 0) || !isFinite(n)) return null
    const a = project(camera, flip, racer)
    const b = project(camera, flip, { x: racer.x + f[0] / n, y: racer.y + f[1] / n, z: racer.z + f[2] / n })
    const du = b.u - a.u, dv = b.v - a.v
    if (Math.sqrt(du * du + dv * dv) < 1e-12) return null
    return wrapDeg(Math.atan2(du, -dv) * 180 / Math.PI)
}

// What the screen wants this update: {racers: {slot: {u, v, deg}}, deg} for every racer with a position (deg: its
// heading or null; the racers' height is ignored), and `deg` the followed racer's heading (null when it has none).
function target(camera, flip, racers, followedSlot) {
    const out = { racers: {}, deg: null }
    for (const r of Array.isArray(racers) ? racers : []) {
        if (!hasPos(r)) continue
        const p = project(camera, flip, r)
        const d = heading(camera, flip, r)
        out.racers[r.slot] = { u: p.u, v: p.v, deg: d }
        if (r.slot === followedSlot) out.deg = d
    }
    return out
}

// The racers drawn on the map, back to front: every racer with a position in slot order, the followed one last (on top).
function drawOrder(racers, followedSlot) {
    const list = (Array.isArray(racers) ? racers : []).filter(r => hasPos(r)).sort((a, b) => a.slot - b.slot)
    return list.filter(r => r.slot !== followedSlot).concat(list.filter(r => r.slot === followedSlot)).map(r => r.slot)
}

// ---- the views

// The course's box as drawn (camera.fit, mirrored with the picture): {u0, v0, u1, v1, w, h}.
function fitBox(camera, flip) {
    const f = camera.fit
    const u0 = flip ? camera.width - f[2] : f[0], u1 = flip ? camera.width - f[0] : f[2]
    return { u0: u0, v0: f[1], u1: u1, v1: f[3], w: u1 - u0, h: f[3] - f[1] }
}

// The zoom view's scale: ZOOM_FACTOR times the overview's.
function zoomScale(camera, size) {
    const b = fitBox(camera, false)
    return ZOOM_FACTOR * Math.min(size.w / b.w, size.h / b.h)
}

// The zoom view centered on the picture point (cu, cv), turned so heading `deg` points up.
function zoomView(camera, size, cu, cv, deg) {
    return { cx: cu, cy: cv, scale: zoomScale(camera, size), rotation: -(isNum(deg) ? deg : 0), sx: size.w / 2, sy: size.h / 2 }
}

// The overview: the whole box fitted into `rect` {x, y, w, h} of the screen (default: all of it), in the middle of it, not
// turned. (sx, sy) is where on the screen the view's center is: the middle of the rect.
function overviewView(camera, flip, size, rect) {
    const b = fitBox(camera, flip)
    const r = rect || { x: 0, y: 0, w: size.w, h: size.h }
    return { cx: (b.u0 + b.u1) / 2, cy: (b.v0 + b.v1) / 2, scale: Math.min(r.w / b.w, r.h / b.h), rotation: 0,
             sx: r.x + r.w / 2, sy: r.y + r.h / 2 }
}

// The part of the screen the overview may use: the screen right of the standings strip (`left` pixels from the left edge, 0
// with the strip hidden, as in the intro and the countdown), like Mario Kart 7's overview beside its strip. `corner` {w, h}
// is the lap and coin counters' box in the top right corner (null when hidden): if the fitted course would touch it, the
// better of two cuts is made, a band of the counters' width off the right or of their height off the top (the one that
// leaves the larger course). The zoom view is not fitted this way (Mario Kart 7 centers it on the whole screen).
function overviewRect(camera, flip, size, left, corner) {
    const b = fitBox(camera, flip)
    const l = Math.max(0, Math.min(left || 0, size.w * 0.6))
    const full = { x: l, y: 0, w: size.w - l, h: size.h }
    const fits = r => Math.min(r.w / b.w, r.h / b.h)
    if (!corner || !(corner.w > 0) || !(corner.h > 0)) return full
    // Where the course lies in `full`, and whether it reaches the counters' corner.
    const sc = fits(full), cw = b.w * sc, ch = b.h * sc
    const right = full.x + full.w / 2 + cw / 2, top = full.y + full.h / 2 - ch / 2
    if (!(right > size.w - corner.w && top < corner.h)) return full
    const byRight = { x: full.x, y: 0, w: full.w - corner.w, h: size.h }
    const byTop = { x: full.x, y: corner.h, w: full.w, h: size.h - corner.h }
    return fits(byRight) >= fits(byTop) ? byRight : byTop
}

// A view moved toward another over dt seconds (every number exponentially, tau seconds): the overview slides and grows or
// shrinks when the strip comes or goes. `cur` null starts on the target.
function approachView(cur, target, dt, tau) {
    if (!cur) return target
    const out = {}
    for (const k of Object.keys(target)) out[k] = isNum(cur[k]) && isNum(target[k]) ? approach(cur[k], target[k], dt, tau) : target[k]
    return out
}

// A picture point {u, v} on a screen of `size` {w, h} in a view: {x, y}.
function toScreen(view, size, p) {
    const dx = p.u - view.cx, dy = p.v - view.cy
    const r = view.rotation * Math.PI / 180
    const c = Math.cos(r), s = Math.sin(r)
    return { x: (isNum(view.sx) ? view.sx : size.w / 2) + view.scale * (dx * c - dy * s),
             y: (isNum(view.sy) ? view.sy : size.h / 2) + view.scale * (dx * s + dy * c) }
}

// A heading on the picture as the heading on the screen in a view (the view's turn added).
function screenHeading(view, deg) { return wrapDeg(deg + view.rotation) }

// The size of a racer's face icon, in screen pixels: a share of the screen's shorter side (Mario Kart 7: 32 of 240 in
// both views; the overview here is a little smaller as the whole field is on it).
function iconSize(kind, size) { return Math.min(size.w, size.h) * (kind === "zoom" ? 0.12 : 0.085) }

// ---- smoothing

// An angle in degrees into (-180, 180].
function wrapDeg(a) {
    const r = ((a % 360) + 540) % 360 - 180
    return r === -180 ? 180 : r
}

// `cur` moved toward `target` over dt seconds with time constant tau (exponential, no overshoot).
function approach(cur, target, dt, tau) {
    if (!(dt > 0)) return cur
    if (!(tau > 0)) return target
    return cur + (target - cur) * (1 - Math.exp(-dt / tau))
}

// The same for an angle: by the shortest way round (350 -> 10 turns 20 degrees, not 340).
function approachAngle(cur, target, dt, tau) {
    if (!(dt > 0)) return cur
    if (!(tau > 0)) return wrapDeg(target)
    return wrapDeg(cur + wrapDeg(target - cur) * (1 - Math.exp(-dt / tau)))
}

// The new smoothed state after dt seconds. `state` and `goal` are {racers: {slot: {u, v}}, deg} (goal as target() gives it):
// a racer is drawn where it was moved toward its goal; one that is new, or whose goal is further away than `snap` picture
// pixels, is put on its goal at once; one with no goal is gone. `deg` (the zoom view's turn) goes the shortest way round
// toward the goal's, and stays where it is when the goal has none. `state` null starts from the goal.
function smooth(state, goal, dt, snap) {
    const out = { racers: {}, deg: null }
    const prev = state && state.racers ? state.racers : {}
    for (const k of Object.keys(goal.racers)) {
        const g = goal.racers[k], p = prev[k]
        if (!p || !(Math.hypot(g.u - p.u, g.v - p.v) <= snap)) out.racers[k] = { u: g.u, v: g.v }
        else out.racers[k] = { u: approach(p.u, g.u, dt, POS_TAU), v: approach(p.v, g.v, dt, POS_TAU) }
    }
    const was = state ? state.deg : null
    if (!isNum(goal.deg)) out.deg = isNum(was) ? was : null
    else if (!isNum(was)) out.deg = goal.deg
    else out.deg = approachAngle(was, goal.deg, dt, ANGLE_TAU)
    return out
}

// How far a move may be and still be smoothed, in picture pixels (SNAP_SHARE of the course's box).
function snapDistance(camera) {
    const b = fitBox(camera, false)
    return SNAP_SHARE * Math.max(b.w, b.h)
}

// ---- the standings strip

// The racers in rank order (a tie by slot), as slots; a Time Trial ghost (`ghost: true`) is left out (it is still drawn on the map).
function order(racers) {
    return (Array.isArray(racers) ? racers : []).filter(r => !!r && r.ghost !== true).slice()      // a ghost has no place in the standings
        .sort((a, b) => (isNum(a.rank) ? a.rank : 99) - (isNum(b.rank) ? b.rank : 99) || a.slot - b.slot).map(r => r.slot)
}

// What a plate shows beside the face: the first held item ({state: "held", kind, count}), else {state: "roulette"} while
// a slot spins, else null.
function plateItem(racer) {
    const items = racer && Array.isArray(racer.items) ? racer.items : []
    const held = items.find(i => i && i.state === "held" && typeof i.kind === "string")
    if (held) return { state: "held", kind: held.kind, count: isNum(held.count) && held.count > 0 ? Math.floor(held.count) : 1 }
    return items.some(i => i && i.state === "roulette") ? { state: "roulette" } : null
}

// The plates' places after an update: {rows: {slot: row (0 = first place)}, dir: {slot: -1 moved up | 1 moved down}, until:
// {slot: ms}}. A plate whose row changed since `prev` (null at the start: nothing slides) is marked as sliding until
// now + SLIDE_MS; one still sliding keeps its mark. The strip draws plate y from `rows` with an animation, so plates slide
// past each other; plateZ says which one passes over.
function plateStep(prev, racers, now) {
    const rows = {}
    order(racers).forEach((slot, i) => { rows[slot] = i })
    const out = { rows: rows, dir: {}, until: {} }
    const was = prev || { rows: {}, dir: {}, until: {} }
    for (const k of Object.keys(rows)) {
        const before = was.rows[k]
        if (before !== undefined && before !== rows[k]) {
            out.dir[k] = rows[k] < before ? -1 : 1
            out.until[k] = now + SLIDE_MS
        } else if (was.until[k] !== undefined && was.until[k] > now) {
            out.dir[k] = was.dir[k]
            out.until[k] = was.until[k]
        }
    }
    return out
}

// The stacking of a plate: 1; a plate that is moving up over the others (the one that overtook) 3; one pushed down 2.
function plateZ(state, slot, now) {
    const u = state && state.until ? state.until[slot] : undefined
    if (u === undefined || !(u > now)) return 1
    return state.dir[slot] < 0 ? 3 : 2
}

// ---- what is shown when

function sceneOf(race) { return race && race.scene === "race" ? "race" : "none" }
// The standings strip: hidden until the race is on (racing, and after the finish).
function standingsShown(race) { return !!race && race.scene === "race" && (race.phase === "racing" || race.phase === "finished") }
// The lap and coin counters: from the countdown on.
function countersShown(race) {
    return !!race && race.scene === "race" && (race.phase === "countdown" || race.phase === "racing" || race.phase === "finished")
}
// The course banner: during the intro.
function bannerShown(race) { return !!race && race.scene === "race" && race.phase === "intro" }

// The counters' text for the followed racer: {lap: "LAP 2/3" ("" without a lap count), coins: "7"}.
function counters(race, racer) {
    if (!racer) return { lap: "", coins: "" }
    const laps = race && isNum(race.laps) ? race.laps : 0
    return { lap: laps > 0 && isNum(racer.lap) ? "LAP " + racer.lap + "/" + laps : "", coins: isNum(racer.coins) ? String(racer.coins) : "" }
}

// "made_up_oval" -> "Made Up Oval": what the banner says for a course the game files do not name.
function prettyKey(k) {
    return String(k || "").split("_").filter(w => w !== "").map(w => w[0].toUpperCase() + w.slice(1)).join(" ")
}

// The course banner: {course, cup, cupIcon (a path in the game folder or ""), cc ("150cc" or "")}. `mk` is the service's
// mk8dx assets ({courses, cups, ...}); a missing course or cup gives what the key says.
function banner(race, mk) {
    const key = race ? race.course : ""
    const c = mk && mk.courses && mk.courses[key] ? mk.courses[key] : null
    const cup = c && c.cup && mk && mk.cups && mk.cups[c.cup] ? mk.cups[c.cup] : null
    return { course: c && c.name ? c.name : prettyKey(key),
             cup: c && c.cupName ? c.cupName : cup && cup.name ? cup.name : "",
             cupIcon: cup && cup.icon ? cup.icon : "",
             cc: race && isNum(race.cc) && race.cc > 0 ? race.cc + "cc" : "" }
}

// The course's map picture and camera, or null when the game files have none for it (the screen then shows the standings alone).
function courseMap(race, mk) {
    const c = race && mk && mk.courses ? mk.courses[race.course] : null
    return c && c.map && validCamera(c.camera) ? { map: c.map, camera: c.camera } : null
}

// A racer's face icon (a path in the game folder), or "" (the app draws its own round marker): the variant's, else variant 0's.
function faceIcon(mk, racer) {
    if (!racer) return ""
    const d = mk && mk.drivers ? mk.drivers[racer.driver] : null
    const icons = d && d.icons ? d.icons : {}
    return icons[String(racer.variant)] || icons["0"] || ""
}

// An item's icon path, or "".
function itemIcon(mk, kind) {
    const i = mk && mk.items ? mk.items[kind] : null
    return i && i.icon ? i.icon : ""
}
