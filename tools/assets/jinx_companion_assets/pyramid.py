"""Writes a tile pyramid row by row (shared by the games' tile parts)."""
import os

from .image import Image, half, write_png

TILE = 256


class Pyramid:
    """Writes tiles row by row and builds every lower level on the way, so only
    one row of tiles per level is held in memory."""

    def __init__(self, root, top, level_png):
        self.root, self.top, self.level_png = root, top, level_png
        self.pending = {}  # level -> {(px, py): {(qx, qy): Image}}
        self.count = 0

    def put(self, level, tx, ty, img):
        if img is not None and not img.is_blank():
            d = os.path.join(self.root, str(level), str(tx))
            os.makedirs(d, exist_ok=True)
            write_png(os.path.join(d, "%d.png" % ty), img, self.level_png)
            self.count += 1
        else:
            img = None
        if level > 0:
            parent = self.pending.setdefault(level - 1, {}).setdefault((tx // 2, ty // 2), {})
            parent[(tx % 2, ty % 2)] = half(img) if img is not None else None

    def row_done(self, level, ty, last):
        if level == 0 or (ty % 2 == 0 and not last):
            return
        pl = level - 1
        py = ty // 2
        parents = self.pending.get(pl, {})
        for (px, ppy) in sorted(k for k in parents if k[1] == py):
            quads = parents.pop((px, ppy))
            img = None
            if any(q is not None for q in quads.values()):
                img = Image(TILE, TILE)
                for (qx, qy), q in quads.items():
                    if q is not None:
                        img.paste(q, qx * (TILE // 2), qy * (TILE // 2))
            self.put(pl, px, ppy, img)
        self.row_done(pl, py, last)


def assemble(out_dir, get_cell, cell_px, bounds, side, cell, max_zoom, log, name, level_png=6,
             prefetch=None, columns=12, rows=10):
    """Builds out_dir/<name>/<z>/<x>/<y>.png from a grid of square map cells, rows of tiles at a
    time (so only the cells of one row are alive). get_cell(c, r) returns (width, memoryview of
    RGBA words) or None; cell_px is the width the cells have after any halving; prefetch(r) is told
    which cell row is about to be read. Writes through a temp folder swapped in at the end and
    returns {"tiles": n, "maxZoom": L, "seconds": s}; meta.json is the caller's."""
    import operator
    import shutil
    import time
    from array import array
    t0 = time.time()
    tmp = os.path.join(out_dir, name + ".tmp")
    final = os.path.join(out_dir, name)
    if os.path.exists(tmp):
        shutil.rmtree(tmp)
    os.makedirs(tmp)
    L = max_zoom
    n = 1 << L
    wpp = side / (TILE * n)  # world units per pixel
    rows_used = int((bounds[3] - bounds[1]) / (TILE * wpp) + 0.999999)
    cols_used = int((bounds[2] - bounds[0]) / (TILE * wpp) + 0.999999)
    pyr = Pyramid(tmp, L, level_png)
    for ty in range(rows_used):
        src_rows = []
        for y in range(TILE):
            wz = bounds[1] + ((ty * TILE + y) + 0.5) * wpp
            if wz >= bounds[3]:
                src_rows.append(None)
                continue
            r = int((wz - bounds[1]) // cell)
            src_rows.append((r, min(cell_px - 1, int((wz - bounds[1] - r * cell) / cell * cell_px))))
        needed = sorted({s[0] for s in src_rows if s})
        if prefetch:
            for r in needed:
                prefetch(r)
        for tx in range(cols_used):
            runs = []
            for x in range(TILE):
                wx = bounds[0] + ((tx * TILE + x) + 0.5) * wpp
                if wx >= bounds[2]:
                    runs.append((None, x))
                    continue
                c = int((wx - bounds[0]) // cell)
                runs.append((c, min(cell_px - 1, int((wx - bounds[0] - c * cell) / cell * cell_px))))
            segs = []
            for x, (c, sx) in enumerate(runs):
                if segs and segs[-1][0] == c:
                    segs[-1][2].append(sx)
                else:
                    segs.append([c, x, [sx]])
            segs = [(c, x0, operator.itemgetter(*sxs) if len(sxs) > 1 else (lambda m, i=sxs[0]: (m[i],)), len(sxs))
                    for c, x0, sxs in segs]
            out = bytearray(TILE * TILE * 4)
            any_px = False
            for y, sr in enumerate(src_rows):
                if sr is None:
                    continue
                r, sy = sr
                o = y * TILE * 4
                for c, x0, getter, cnt in segs:
                    if c is None:
                        continue
                    got = get_cell(c, r)
                    if got is None:
                        continue
                    w, mv = got
                    if w != cell_px:
                        raise ValueError("map cell %d-%d is %d px, expected %d" % (c, r, w, cell_px))
                    vals = getter(mv[sy * w:(sy + 1) * w])
                    out[o + x0 * 4:o + (x0 + cnt) * 4] = array("I", vals).tobytes()
                    any_px = True
            pyr.put(L, tx, ty, Image(TILE, TILE, out) if any_px else None)
        pyr.row_done(L, ty, last=(ty == rows_used - 1))
        log("%s: level %d row %d/%d (%.0fs)" % (name, L, ty + 1, rows_used, time.time() - t0))
    return {"tmp": tmp, "final": final, "tiles": pyr.count, "maxZoom": L, "seconds": round(time.time() - t0, 1)}


def finish(res, meta):
    """Writes meta.json into the temp folder and swaps it in."""
    import json
    import shutil
    with open(os.path.join(res["tmp"], "meta.json"), "w") as fh:
        json.dump(meta, fh, indent=1)
    final = res["final"]
    if os.path.exists(final):
        old = final + ".old"
        if os.path.exists(old):
            shutil.rmtree(old)
        os.rename(final, old)
        os.rename(res["tmp"], final)
        shutil.rmtree(old)
    else:
        os.rename(res["tmp"], final)
