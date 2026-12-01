.pragma library
// What the map shows of the world (MapView.qml), with no Qt in it
// (tools/selftest.py runs these same functions under node): which points and
// area labels are shown, and which finished picture each map cell shows (the
// game's own rule, below). Region data is regions.json (docs/ASSETS.md): per
// tower {id, cells, polygons} (the outlines are not drawn; the labels use the
// tower numbers), cells a 120-character table (row by row from the north-west
// cell of the 12 x 10 grid of 1000-unit cells starting at the map's corner).

var COLUMNS = 12, ROWS = 10, CELL = 1000, ORIGIN = [-6000, -5000]

// {region id: true} for the regions the game says are revealed.
function revealedSet(regions) {
    const out = {}
    for (const r of regions || [])
        if (r && r.revealed === true && typeof r.id === "string") out[r.id] = true
    return out
}

// Is a point drawn? `discovered` missing counts as discovered (a module that
// cannot read it); "show everything" draws all of them.
function pointShown(p, showAll) {
    return showAll || p.discovered !== false
}
// Drawn dimmed: only in "show everything", for what the game would not show.
function pointDim(p, showAll) {
    return showAll && p.discovered === false
}

// The map's zoom step 0 (the whole map) to 3 (closest), from the zoom as a
// multiple of the whole-map zoom. The game's own step sizes are not known;
// these put the walk-around start at the closest step.
var STEP_AT = [1.6, 4, 10]
function zoomStep(zoom, fitZoom) {
    const k = fitZoom > 0 ? zoom / fitZoom : 0
    let step = 0
    for (const at of STEP_AT) if (k >= at) step++
    return step
}

// Does a label's ShowLevel (bit k = shown at step k; the game shows a 4 as
// 4 | 8) allow this zoom step?
function stepAllows(showLevel, step) {
    const lvl = (showLevel | 0) | (((showLevel | 0) & 4) ? 8 : 0)
    return ((lvl >> step) & 1) === 1
}

// The labels shown: with `showAll` every label whose step allows; else also
// only those whose region is revealed (a label in no known region shows once
// any region is).
function visibleLabels(labels, revealed, step, showAll) {
    const any = Object.keys(revealed || {}).length > 0
    const out = []
    for (const l of labels || []) {
        if (!stepAllows(l.showLevel, step)) continue
        if (!showAll) {
            const ok = l.region ? revealed[regionId(l.region)] === true : any
            if (!ok) continue
        }
        out.push(l)
    }
    return out
}

function regionId(n) { return "rg:" + (n < 10 ? "0" : "") + n }

// The tiles of one level in view: world rectangle x0..x1, z0..z1 (map
// `bounds`, square side `side`), as {x, y, size, level, path}.
function tilesAt(level, bounds, side, x0, z0, x1, z1) {
    const n = level > 0 ? 1 << level : 1, size = side / n   // a level below 0: the whole square in one tile
    const tx0 = Math.max(0, Math.floor((x0 - bounds[0]) / size)), tx1 = Math.min(n - 1, Math.floor((x1 - bounds[0]) / size))
    const ty0 = Math.max(0, Math.floor((z0 - bounds[1]) / size)), ty1 = Math.min(n - 1, Math.floor((z1 - bounds[1]) / size))
    const out = []
    for (let ty = ty0; ty <= ty1; ty++)
        for (let tx = tx0; tx <= tx1; tx++)
            out.push({ x: bounds[0] + tx * size, y: bounds[1] + ty * size, size: size, level: level,
                       path: level + "/" + tx + "/" + ty + ".png" })
    return out
}

// The level a zoom wants: the first with at least one tile pixel per screen pixel.
function levelFor(zoom, side, tileSize, maxLevel) {
    return Math.max(0, Math.min(maxLevel || 0, Math.ceil(Math.log2(zoom * side / tileSize))))
}

// The tiles to draw, coarse first: the coarsest level (a few tiles, always
// loaded: a fast zoom moves every other level faster than it loads), a backdrop
// two levels up (so the map never shows bare background while finer tiles
// load), the settled level (the last one fully loaded) while it differs from
// the wanted one, then the wanted level. `keep` filters tiles (the revealed
// picture's tiles).
function tileStack(level, settled, bounds, side, x0, z0, x1, z1, keep, minLevel) {
    const levels = []
    const root = minLevel || 0
    const back = Math.max(root, level - 2)
    if (root < back) levels.push(root)
    if (back < level) levels.push(back)
    if (settled >= (minLevel || 0) && settled !== level && settled <= level + 1 && levels.indexOf(settled) < 0) levels.push(settled)
    levels.push(level)
    const out = []
    for (const l of levels)
        for (const t of tilesAt(l, bounds, side, x0, z0, x1, z1))
            if (!keep || keep(t)) out.push(t)
    return out
}

// ---- the picture of each cell, as the game picks it. The game keeps a mask R
// (bit n-1 = tower n activated); a cell has the mask of the towers that can
// reveal it, and shows its plain picture when all of them are on, its "_0"
// (hidden) picture when none is, else the picture "_<s>" for s = R & mask.
// Nothing is masked or blurred on screen: each cell just draws its picture.
var PLAIN = -1, HIDDEN = 0          // a look is PLAIN, HIDDEN or the subset s (> 0)

// R from the regions the game says are revealed ("rg:07" is tower 7).
function revealMask(regions) {
    let r = 0
    for (const g of regions || [])
        if (g && g.revealed === true && typeof g.id === "string") {
            const n = parseInt(g.id.slice(3), 10)
            if (n >= 1 && n <= 15) r |= 1 << (n - 1)
        }
    return r
}

function cellName(c, r) { return "ZABCDEFGHIJK".charAt(c) + "-" + r }

function lookOf(mask, R) {
    if (!mask) return PLAIN
    const s = R & mask
    return s === mask ? PLAIN : s
}

// The tiles to draw, as {x, y, size, level, path (under `base`), base, wanted,
// clip} in world units; clip is null or the {x, y, w, h} the tile is cut to.
// Plain and hidden cells use the whole-map pyramids (a tile over cells of both
// is drawn once for each, cut to its cells; a tile over cells of one look is
// drawn whole), a partly revealed cell the pyramid of its own picture.
//   o: level, settled (-1 none), zoom, bounds, side, x0 z0 x1 z1 (the view),
//      R, masks {cell: mask} (null: the whole map plain), variants [names],
//      plain {base, maxZoom}, hidden {base, maxZoom}, cells {base, maxZoom, tileSize}
function layerTiles(o) {
    const out = []
    const c0 = Math.max(0, Math.floor((o.x0 - ORIGIN[0]) / CELL)), c1 = Math.min(COLUMNS - 1, Math.floor((o.x1 - ORIGIN[0]) / CELL))
    const r0 = Math.max(0, Math.floor((o.z0 - ORIGIN[1]) / CELL)), r1 = Math.min(ROWS - 1, Math.floor((o.z1 - ORIGIN[1]) / CELL))
    const looks = {}
    const lookAt = (c, r) => {
        if (c < 0 || r < 0 || c >= COLUMNS || r >= ROWS) return null
        const n = cellName(c, r)
        if (!(n in looks)) looks[n] = o.masks ? lookOf(o.masks[n], o.R) : PLAIN
        return looks[n]
    }
    const have = {}
    for (const v of o.variants || []) have[v] = true
    for (const src of [{ look: PLAIN, p: o.plain }, { look: HIDDEN, p: o.hidden }]) {
        if (!src.p) continue
        let any = false
        for (let r = r0; r <= r1 && !any; r++)
            for (let c = c0; c <= c1; c++) if (lookAt(c, r) === src.look) { any = true; break }
        if (!any) continue
        const lv = Math.min(o.level, src.p.maxZoom), st = o.settled < 0 ? -1 : Math.min(o.settled, src.p.maxZoom)
        for (const t of tileStack(lv, st, o.bounds, o.side, o.x0, o.z0, o.x1, o.z1, null)) {
            const tc0 = Math.floor((t.x - ORIGIN[0]) / CELL + 1e-9), tc1 = Math.ceil((t.x + t.size - ORIGIN[0]) / CELL - 1e-9) - 1
            const tr0 = Math.floor((t.y - ORIGIN[1]) / CELL + 1e-9), tr1 = Math.ceil((t.y + t.size - ORIGIN[1]) / CELL - 1e-9) - 1
            let all = true, some = false
            const mine = []
            for (let r = tr0; r <= tr1; r++)
                for (let c = tc0; c <= tc1; c++) {
                    const k = lookAt(c, r)
                    if (k === null) continue
                    if (k === src.look) {
                        some = true
                        // a run of cells along a row is one clip
                        const last = mine[mine.length - 1], x = ORIGIN[0] + c * CELL, y = ORIGIN[1] + r * CELL
                        if (last && last.y === y && last.x + last.w === x) last.w += CELL
                        else mine.push({ x: x, y: y, w: CELL, h: CELL })
                    }
                    else all = false
                }
            if (!some) continue
            const base = { x: t.x, y: t.y, size: t.size, level: t.level, path: t.path, base: src.p.base, wanted: t.level === lv }
            if (all) out.push(Object.assign({ clip: null, key: base.base + t.path }, base))
            else for (const cl of mine) out.push(Object.assign({ clip: cl, key: base.base + t.path + "@" + cl.x + "," + cl.y }, base))
        }
    }
    // Partly revealed cells: the picture for the subset, its own pyramid.
    if (o.cells) {
        const ppu = o.zoom, lo = o.cells.minZoom || 0
        const jl = Math.max(lo, Math.min(o.cells.maxZoom, Math.ceil(Math.log2(ppu * CELL / o.cells.tileSize))))
        const sppu = o.settled < 0 ? -1 : 256 * (1 << o.settled) / o.side
        const js = sppu < 0 ? -999 : Math.max(lo, Math.min(o.cells.maxZoom, Math.ceil(Math.log2(sppu * CELL / o.cells.tileSize))))
        for (let r = r0; r <= r1; r++)
            for (let c = c0; c <= c1; c++) {
                const k = lookAt(c, r)
                if (k === null || k <= 0) continue
                const name = cellName(c, r) + "_" + k
                if (!have[name]) continue
                const cx = ORIGIN[0] + c * CELL, cz = ORIGIN[1] + r * CELL
                for (const t of tileStack(jl, js, [cx, cz], CELL, o.x0, o.z0, o.x1, o.z1, null, lo))
                    out.push({ x: t.x, y: t.y, size: t.size, level: t.level, path: name + "/" + t.path, base: o.cells.base,
                               wanted: t.level === jl, clip: null, key: o.cells.base + name + "/" + t.path })
            }
    }
    return out
}

// ---- the Depths: dark everywhere (the hidden look), the real map inside a circle around each Lightroot the
// game says is activated. The reveal's `radius` (world units) is null until the module reports the game's own;
// until then this stand-in is used. 450 units is about the size of the lit patch on the game's Depths map.
var DEFAULT_LIGHT_RADIUS = 450

// The circles of `circles` ({id, x, z}) whose Lightroot is activated: a map point with the same id that is
// unlocked or discovered (flag-only points from the module are merged with points.json by id, service.py).
function litCircles(circles, points) {
    const byId = {}
    for (const p of points || []) if (p && typeof p.id === "string") byId[p.id] = p
    const out = []
    for (const c of circles || []) {
        const p = byId[c.id]
        if (p && (p.unlocked === true || p.discovered === true)) out.push(c)
    }
    return out
}

// The labels shown on a circle layer: those whose step allows, inside a lit circle (all with `showAll`).
function visibleLabelsLit(labels, lit, radius, step, showAll) {
    const out = []
    for (const l of labels || []) {
        if (!stepAllows(l.showLevel, step)) continue
        if (!showAll && !lit.some(c => Math.hypot(c.x - l.x, c.z - l.z) <= radius)) continue
        out.push(l)
    }
    return out
}

// The hidden look over the whole view (the base of a circle layer), as layerTiles' items.
//   o: level, settled (-1 none), bounds, side, x0 z0 x1 z1 (the view), hidden {base, maxZoom}
function hiddenTiles(o) {
    const lv = Math.min(o.level, o.hidden.maxZoom), st = o.settled < 0 ? -1 : Math.min(o.settled, o.hidden.maxZoom)
    return tileStack(lv, st, o.bounds, o.side, o.x0, o.z0, o.x1, o.z1, null).map(t =>
        ({ x: t.x, y: t.y, size: t.size, level: t.level, path: t.path, base: o.hidden.base, wanted: t.level === lv,
           clip: null, key: o.hidden.base + t.path }))
}

// How many horizontal strips make up a circle on screen: about one per 10 px of its diameter, 8 to 64. A
// circle is drawn as strips, each a rectangle that clips (no mask or shader: a rounded Rectangle does not clip
// to its corners in Qt Quick), so the edge is a fine staircase.
function stripCount(r, zoom) { return Math.max(8, Math.min(64, Math.ceil(2 * r * zoom / 10))) }

// The lit circles to draw: [{id, x, z, r, strips: [{x, y, w, h, tiles}]}], each strip (world units) with the
// plain tiles over it. Only circles that touch the rectangle u (x0 z0 x1 z1: the tiles in view, so the list
// changes only when that set does).
//   o: level, settled, bounds, side, u, lit [{id, x, z}], radius, n (strips per circle), plain {base, maxZoom}
function circleLayers(o) {
    const lv = Math.min(o.level, o.plain.maxZoom), st = o.settled < 0 ? -1 : Math.min(o.settled, o.plain.maxZoom)
    const out = []
    for (const c of o.lit) {
        const r = o.radius
        if (c.x + r < o.u[0] || c.x - r > o.u[2] || c.z + r < o.u[1] || c.z - r > o.u[3]) continue
        const strips = []
        for (let i = 0; i < o.n; i++) {
            const y0 = c.z - r + 2 * r * i / o.n, y1 = c.z - r + 2 * r * (i + 1) / o.n
            const dy = (y0 + y1) / 2 - c.z, half = Math.sqrt(Math.max(0, r * r - dy * dy))
            const x0 = c.x - half, x1 = c.x + half
            if (x1 < o.u[0] || x0 > o.u[2] || y1 < o.u[1] || y0 > o.u[3]) continue
            const tiles = tileStack(lv, st, o.bounds, o.side, Math.max(x0, o.u[0]), Math.max(y0, o.u[1]),
                                    Math.min(x1, o.u[2]), Math.min(y1, o.u[3]), null)
            strips.push({ x: x0, y: y0, w: x1 - x0, h: y1 - y0,
                          tiles: tiles.map(t => ({ x: t.x, y: t.y, size: t.size, path: t.path, base: o.plain.base })) })
        }
        out.push({ id: c.id, x: c.x, z: c.z, r: r, strips: strips })
    }
    return out
}
