.pragma library
// Where the off-screen player marker goes (MapView.qml), with no Qt in it
// (tools/selftest.py runs these same functions under node). Screen pixels
// throughout; the view is w x h, centered on the world point (cx, cz) at
// `zoom` pixels per world unit.

// The player at world (px, pz). Returns null while the player is on the
// view, else {x, y, angle}: the marker's center and the direction from the
// view's center to the player in degrees (0 = up, 90 = right, as the player
// arrow's facing). The center is pinned to the edge of the view shrunk by
// `inset` {l, t, r, b}, on the line from the view's center to the player.
function edgeMarker(w, h, cx, cz, zoom, px, pz, inset) {
    const dx = (px - cx) * zoom, dy = (pz - cz) * zoom
    if (Math.abs(dx) <= w / 2 && Math.abs(dy) <= h / 2)
        return null
    const mx = w / 2, my = h / 2
    const l = inset.l, t = inset.t, r = w - inset.r, b = h - inset.b
    // How far along the line to each side of the shrunk view.
    let k = Infinity
    if (dx > 0) k = Math.min(k, (r - mx) / dx)
    if (dx < 0) k = Math.min(k, (l - mx) / dx)
    if (dy > 0) k = Math.min(k, (b - my) / dy)
    if (dy < 0) k = Math.min(k, (t - my) / dy)
    return { x: mx + dx * k, y: my + dy * k, angle: Math.atan2(dx, -dy) * 180 / Math.PI }
}

// A marker center p {x, y} of radius r that overlaps the box {l, t, r, b}
// (the zoom buttons, the place chip) slides along the edge to the nearest spot
// clear of it, staying inside the view shrunk by `inset`.
function clearOf(p, box, r, w, h, inset) {
    if (p.x <= box.l - r || p.x >= box.r + r || p.y <= box.t - r || p.y >= box.b + r)
        return p
    const lo = { x: inset.l, y: inset.t }, hi = { x: w - inset.r, y: h - inset.b }
    const moves = [{ x: box.l - r, y: p.y }, { x: box.r + r, y: p.y }, { x: p.x, y: box.t - r }, { x: p.x, y: box.b + r }]
    let best = p, bestD = Infinity
    for (const m of moves) {
        if (m.x < lo.x || m.x > hi.x || m.y < lo.y || m.y > hi.y) continue
        const d = Math.abs(m.x - p.x) + Math.abs(m.y - p.y)
        if (d < bestD) { best = m; bestD = d }
    }
    return { x: best.x, y: best.y, angle: p.angle }
}
