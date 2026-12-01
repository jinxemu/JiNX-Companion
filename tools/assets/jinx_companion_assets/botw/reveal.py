"""What the game's map shows once towers are activated, from its own files.

The game keeps a 15-bit mask, bit n-1 = tower n activated. Each map cell has
a finished picture for every subset of the towers that touch it: the plain
one when all of them are on, "_0" when none is, "_<subset>" otherwise
(UI/MapTex/MainField, cells and towers from UI/MapTex/MainFieldArea.byaml).
"_0" is the unrevealed look: a dark blue grid, no icons, no names.

This part builds what the app needs to draw the same thing:
  tiles_hidden/   a tile pyramid of the "_0" pictures
  tiles_cells/    per cell and proper subset s of its towers (both nonzero) the
                  picture "_<s>" as a pyramid of its own: <cell>_<s>/<z>/<x>/<y>.png,
                  VTILE px tiles, level z splits the cell into 2^z x 2^z (z < 0: the
                  whole cell in one smaller tile); meta.json holds every cell's tower mask
  regions.json    per tower the outline of its region in world units, traced
                  from where its picture differs from "_0"; plus a table of
                  which cells each region touches (fully / partly)
  labels.json     the area names (Map/MainField/Location.smubin, names from
                  StaticMsg/LocationMarker.msbt) with the region each lies in
                  and the zoom steps it shows at

The app picks per cell, like the game: the plain tiles where all of the
cell's towers are on, tiles_hidden where none is, and tiles_cells/<cell>_<s>/
for the subsets in between (its own small pyramid per picture, so no mask or
effect is needed on screen). The few cells with extra looks (H-2, I-3, J-3)
are left out. Pure Python, no image library.
"""
import json
import os
import re
import shutil

from .. import msbt, trace
from . import tiles
from ..formats import Byml, Sarc
from ..image import Image, half, resize, write_png

COLS = tiles.COLUMNS
BOUNDS = tiles.BOUNDS
CELL_PX = 420              # a cell in the working raster: 2.4 world units per pixel
UNIT = tiles.CELL / CELL_PX
W, H = 12 * CELL_PX, 10 * CELL_PX
THRESHOLD = 12             # summed channel difference that counts as "differs"
MIN_RING = 24              # pixels; smaller islands and holes are noise
EPS = 1.0                  # outline simplification, in raster pixels
HIDDEN_ZOOM = 6            # deepest hidden-look level (1.4 px per unit; the sources hold 3)
CELLS_ZOOM = 1             # deepest level of a cell's own tiles (VTILE << 1 = 750 px, 0.75 px per unit; 2 = 1.5, 3 = 3)
VTILE = 375                # tile size of a cell's own pyramid: 1, 2, 4, 8 tiles a side
VMIN = -2                  # coarser levels: the whole cell in one tile of VTILE / 2^-z px (a whole-map view
                           # minifies a cell to ~90 px; without them the screen would sample the 375 px picture sparsely)

SOURCE = "UI/MapTex/MainFieldArea.byaml, UI/MapTex/MainField/MapTex1_<cell>[_<subset>]"


def cell_name(c, r):
    return "%s-%d" % (COLS[c], r)


def cell_table(romfs):
    """{(col, row): mask} for all 120 cells, and the list of towers' cell names."""
    doc = Byml(romfs.read("UI/MapTex/MainFieldArea.byaml")).root
    masks = {}
    for name, m in (doc.get("Mask") or {}).items():
        masks[name] = int(m)
    for i, cells in enumerate(doc.get("List") or []):
        for name in cells:
            masks.setdefault(name, 1 << i)
    out = {}
    for name, m in masks.items():
        out[(COLS.index(name[0]), int(name[2:]))] = m
    return out, doc.get("List") or []


def load_cell(romfs, c, r, suffix):
    """A cell picture (840 px, halved to 420) as 32-bit pixels, or None."""
    rel = "UI/MapTex/MainField/MapTex1_%s%s.sbmaptex" % (cell_name(c, r), suffix)
    if not romfs.exists(rel):
        return None
    from .. import bntx
    from ..formats import yaz0_decompress
    from ..image import Image
    with open(romfs.path(rel), "rb") as fh:
        t = bntx.find_bntx(yaz0_decompress(fh.read()))[0]
    w, h, px = t.rgba()
    img = half(Image(w, h, px))
    if img.w != CELL_PX:
        raise ValueError("map cell %s is %d px, expected %d" % (cell_name(c, r), w, CELL_PX * 2))
    return memoryview(bytes(img.data)).cast("I")


def differs(a, b):
    """One byte per pixel: 1 where picture b differs from a by more than noise."""
    out = bytearray(CELL_PX * CELL_PX)
    for y in range(CELL_PX):
        o = y * CELL_PX
        if a[o:o + CELL_PX] == b[o:o + CELL_PX]:
            continue
        for i in range(o, o + CELL_PX):
            x, z = a[i], b[i]
            if x != z and (abs((x & 255) - (z & 255)) + abs(((x >> 8) & 255) - ((z >> 8) & 255))
                           + abs(((x >> 16) & 255) - ((z >> 16) & 255))) > THRESHOLD:
                out[i] = 1
    return out


def cell_diffs(romfs, masks, log):
    """{tower: {(c, r): diff bytes}} (towers 1..15), from the pictures."""
    out = {}
    for n, ((c, r), mask) in enumerate(sorted(masks.items(), key=lambda kv: (kv[0][1], kv[0][0]))):
        zero = load_cell(romfs, c, r, "_0")
        if zero is None:
            continue
        bits = [b for b in range(15) if mask >> b & 1]
        for b in bits:
            pic = load_cell(romfs, c, r, "" if len(bits) == 1 else "_%d" % (1 << b))
            if pic is None:
                log("reveal: no picture for %s with tower %d alone" % (cell_name(c, r), b + 1))
                continue
            d = differs(zero, pic)
            if any(d):
                out.setdefault(b + 1, {})[(c, r)] = d
        if n % 20 == 19:
            log("reveal: %d/%d cells compared" % (n + 1, len(masks)))
    return out


def raster(cells):
    """The whole map as one byte per pixel for one tower, grown by a pixel so
    that neighboring regions overlap instead of leaving a hairline."""
    g = [bytearray(W) for _ in range(H)]
    for (c, r), d in cells.items():
        for y in range(CELL_PX):
            g[r * CELL_PX + y][c * CELL_PX:(c + 1) * CELL_PX] = d[y * CELL_PX:(y + 1) * CELL_PX]
    rows = [int.from_bytes(row, "big") for row in g]
    mask = int.from_bytes(b"\x01" * W, "big")
    grown = []
    for y in range(H):
        v = rows[y] | (rows[y - 1] if y else 0) | (rows[y + 1] if y + 1 < H else 0)
        v |= ((v >> 8) | (v << 8)) & mask
        grown.append(v & mask)
    return [v.to_bytes(W, "big") for v in grown]


def rings(rows):
    """The outlines of the 1 pixels of a raster (list of byte rows), see trace.rings."""
    return trace.rings(rows, W, H)


area = trace.area
simplify = trace.simplify


def tower_polygons(cells):
    """One tower's region as flat world-unit rings [x0, z0, x1, z1, ...]."""
    out = []
    for ring in rings(raster(cells)):
        if abs(area(ring)) < MIN_RING:
            continue
        ring = simplify(ring, EPS)
        if len(ring) < 3:
            continue
        flat = []
        for x, y in ring:
            flat.append(round(BOUNDS[0] + x * UNIT, 1))
            flat.append(round(BOUNDS[1] + y * UNIT, 1))
        out.append(flat)
    return out


def cell_states(cells):
    """120 characters (row by row, west to east): 0 the tower's region does not
    touch the cell, 1 it covers the cell, 2 it covers part of it."""
    out = []
    for r in range(10):
        for c in range(12):
            d = cells.get((c, r))
            n = sum(d) if d else 0
            out.append("0" if n == 0 else "1" if n >= 0.98 * CELL_PX * CELL_PX else "2")
    return "".join(out)


def region_at(diffs, x, z, reach=24):
    """The tower whose region holds world point (x, z): the nearest region
    pixel within `reach` pixels, else the tower with most pixels in the cell."""
    px = int((x - BOUNDS[0]) / UNIT)
    pz = int((z - BOUNDS[1]) / UNIT)
    px, pz = max(0, min(W - 1, px)), max(0, min(H - 1, pz))
    c, r = px // CELL_PX, pz // CELL_PX
    best, bd = 0, 1e9
    for tower, cells in diffs.items():
        for dc in (-1, 0, 1):
            for dr in (-1, 0, 1):
                d = cells.get((c + dc, r + dr))
                if d is None:
                    continue
                ox, oy = (c + dc) * CELL_PX, (r + dr) * CELL_PX
                for yy in range(max(0, pz - reach), min(H, pz + reach + 1)):
                    ly = yy - oy
                    if not 0 <= ly < CELL_PX:
                        continue
                    for xx in range(max(0, px - reach), min(W, px + reach + 1)):
                        lx = xx - ox
                        if 0 <= lx < CELL_PX and d[ly * CELL_PX + lx]:
                            dist = (xx - px) ** 2 + (yy - pz) ** 2
                            if dist < bd:
                                best, bd = tower, dist
    if best:
        return best
    cell_best = 0
    n_best = -1
    for tower, cells in diffs.items():
        d = cells.get((c, r))
        if d is not None and sum(d) > n_best:
            cell_best, n_best = tower, sum(d)
    return cell_best or None


def labels(romfs, diffs, log):
    """The area labels with the tower region each lies in (the region the game
    looks up for its position, found here from the pictures)."""
    rec = Byml(romfs.read("Map/MainField/Location.smubin")).root
    msgs = Sarc(romfs.read("Message/Msg_USen.product.ssarc"))
    names = msbt.parse(msgs.get("StaticMsg/LocationMarker.msbt"))
    out = []
    for i, m in enumerate(rec):
        mid = m.get("MessageID")
        t = m.get("Translate") or {}
        nm = names.get(mid) or names.get(str(mid).strip())
        if not nm:
            continue
        x, z = float(t.get("X", 0.0)), float(t.get("Z", 0.0))
        out.append({"id": "%s#%d" % (str(mid).strip(), i), "name": nm, "x": round(x, 1), "z": round(z, 1),
                    "showLevel": int(m.get("ShowLevel", 0)), "type": int(m.get("Type", 0)),
                    "region": region_at(diffs, x, z)})
    return out


def subsets(mask):
    """The proper nonempty subsets of a tower mask, as masks."""
    out = []
    s = (mask - 1) & mask
    while s:
        out.append(s)
        s = (s - 1) & mask
    return out


def load_variant(romfs, c, r, s, px):
    """The picture of cell (c, r) for tower subset s at px x px, or None."""
    for prefix, spx, halvings in tiles.SOURCES:
        if spx >> halvings >= px:
            break
    rel = "UI/MapTex/MainField/%s%s_%d.sbmaptex" % (prefix, cell_name(c, r), s)
    if not romfs.exists(rel):
        return None
    from .. import bntx
    from ..formats import yaz0_decompress
    with open(romfs.path(rel), "rb") as fh:
        t = bntx.find_bntx(yaz0_decompress(fh.read()))[0]
    w, h, data = t.rgba()
    img = Image(w, h, data)
    for _ in range(halvings):
        img = half(img)
    return img if img.w == px else resize(img, px, px)


def build_cells(romfs, out_dir, masks, max_level, log):
    """out_dir/tiles_cells: a pyramid per (cell, subset) picture, written into a
    temp folder and swapped in at the end."""
    name = "tiles_cells"
    tmp, final = os.path.join(out_dir, name + ".tmp"), os.path.join(out_dir, name)
    if os.path.exists(tmp):
        shutil.rmtree(tmp)
    os.makedirs(tmp)
    todo = [(c, r, s) for (c, r), m in sorted(masks.items(), key=lambda kv: (kv[0][1], kv[0][0])) for s in subsets(m)]
    have, files = [], 0
    px = VTILE << max_level
    for n, (c, r, s) in enumerate(todo):
        img = load_variant(romfs, c, r, s, px)
        key = "%s_%d" % (cell_name(c, r), s)
        if img is None:
            log("reveal: no picture %s" % key)
            continue
        have.append(key)
        base = None
        for z in range(max_level, -1, -1):
            k = 1 << z
            for ty in range(k):
                for tx in range(k):
                    t = img.crop(tx * VTILE, ty * VTILE, VTILE, VTILE)
                    if t.is_blank():
                        continue
                    d = os.path.join(tmp, key, str(z), str(tx))
                    os.makedirs(d, exist_ok=True)
                    write_png(os.path.join(d, "%d.png" % ty), t, 6)
                    files += 1
            if z == 0:
                base = img
            if z:
                img = half(img)
        for z in range(-1, VMIN - 1, -1):
            sz = max(1, VTILE >> -z)
            t = resize(base, sz, sz)
            if not t.is_blank():
                d = os.path.join(tmp, key, str(z), "0")
                os.makedirs(d, exist_ok=True)
                write_png(os.path.join(d, "0.png"), t, 6)
                files += 1
        if n % 20 == 19:
            log("reveal: %d/%d cell pictures" % (n + 1, len(todo)))
    meta = {"version": 1, "tileSize": VTILE, "minZoom": VMIN, "maxZoom": max_level, "cell": tiles.CELL,
            "masks": {cell_name(c, r): m for (c, r), m in sorted(masks.items())}, "variants": have,
            "source": SOURCE}
    write_json(os.path.join(tmp, "meta.json"), meta)
    if os.path.exists(final):
        shutil.rmtree(final)
    os.rename(tmp, final)
    return {"cellPictures": len(have), "cellTiles": files, "cellsMaxZoom": max_level}


def write_json(path, doc):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, separators=(",", ":"), ensure_ascii=False)
    os.replace(tmp, path)


def build(romfs, out_dir, log=print, max_zoom=HIDDEN_ZOOM, cells_zoom=CELLS_ZOOM):
    masks, towers = cell_table(romfs)
    log("reveal: %d cells, %d towers" % (len(masks), len(towers)))
    diffs = cell_diffs(romfs, masks, log)
    regions = []
    nverts = 0
    for n in range(1, 16):
        polys = tower_polygons(diffs.get(n, {}))
        nverts += sum(len(p) // 2 for p in polys)
        regions.append({"id": "rg:%02d" % n, "tower": n, "cells": cell_states(diffs.get(n, {})), "polygons": polys})
        log("reveal: tower %d: %d outline(s)" % (n, len(polys)))
    write_json(os.path.join(out_dir, "regions.json"),
               {"version": 1, "source": SOURCE, "bounds": BOUNDS, "grid": {"columns": COLS, "rows": 10, "cell": tiles.CELL},
                "regions": regions})
    labs = labels(romfs, diffs, log)
    write_json(os.path.join(out_dir, "labels.json"),
               {"version": 1, "source": "Map/MainField/Location.smubin; names StaticMsg/LocationMarker.msbt (USen)",
                "showLevel": "bit k = shown at zoom step k (0 whole map .. 3 closest); the game shows a 4 as 4|8",
                "labels": labs})
    # Like the game, the coarse levels come from the 840 px pictures (MapTex1_, authored for the far views: their
    # grid lines stay bold; box-averaging the big pictures down to a far view loses them), the finest from the
    # big ones. That one is built a level deeper and its top level dropped, so it is a box average, not a sparse sample.
    res = tiles.build(romfs, out_dir, max_zoom=min(5, max_zoom), log=log, suffix="_0", name="tiles_hidden")
    if max_zoom > 5:
        hi = tiles.build(romfs, out_dir, max_zoom=min(7, max_zoom + 1), log=log, suffix="_0", name="tiles_hidden_hi")
        top, src = os.path.join(out_dir, "tiles_hidden"), os.path.join(out_dir, "tiles_hidden_hi")
        for lv in range(6, max_zoom + 1):
            os.rename(os.path.join(src, str(lv)), os.path.join(top, str(lv)))
        shutil.rmtree(src)
        mp = os.path.join(top, "meta.json")
        with open(mp) as fh:
            meta = json.load(fh)
        meta["maxZoom"] = max_zoom
        meta["source"] += "; levels 6 and up from MapTex_ (3000 px per 1000 units)"
        with open(mp, "w") as fh:
            json.dump(meta, fh, indent=1)
        res["tiles"] += hi["tiles"]
    cres = build_cells(romfs, out_dir, masks, cells_zoom, log)
    return dict({"regions": len(regions), "vertices": nverts, "labels": len(labs), "hiddenTiles": res["tiles"],
                 "hiddenMaxZoom": max_zoom}, **cres)


def check_cells(out_dir):
    try:
        with open(os.path.join(out_dir, "tiles_cells", "meta.json"), encoding="utf-8") as fh:
            meta = json.load(fh)
    except (OSError, ValueError) as ex:
        return ["tiles_cells/meta.json: %s" % ex]
    probs = []
    masks = meta.get("masks") or {}
    if not masks:
        probs.append("tiles_cells/meta.json: no cell masks")
    want = {"%s_%d" % (n, s) for n, m in masks.items() for s in subsets(m)}
    have = set(meta.get("variants") or [])
    if want - have:
        probs.append("tiles_cells: %d cell pictures missing, e.g. %s" % (len(want - have), sorted(want - have)[0]))
    for v in sorted(have)[:: max(1, len(have) // 40)]:
        if not os.path.isfile(os.path.join(out_dir, "tiles_cells", v, "0", "0", "0.png")):
            probs.append("tiles_cells/%s/0/0/0.png missing" % v)
    return probs


def check(out_dir):
    probs = [p for p in tiles.check(out_dir, "tiles_hidden")]
    probs += check_cells(out_dir)
    try:
        with open(os.path.join(out_dir, "regions.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as ex:
        return probs + ["regions.json: %s" % ex]
    regs = doc.get("regions") or []
    if [r.get("id") for r in regs] != ["rg:%02d" % n for n in range(1, 16)]:
        probs.append("regions.json: not the 15 regions rg:01..rg:15")
    for r in regs:
        if not r.get("polygons"):
            probs.append("regions.json: %s has no outline" % r.get("id"))
        if len(r.get("cells", "")) != 120:
            probs.append("regions.json: %s cell table is not 120 long" % r.get("id"))
        for p in r.get("polygons") or []:
            if len(p) < 6 or len(p) % 2:
                probs.append("regions.json: %s has a bad outline" % r.get("id"))
                break
            if any(not (-6001 <= p[i] <= 6001 and -5001 <= p[i + 1] <= 5001) for i in range(0, len(p), 2)):
                probs.append("regions.json: %s outline outside the map" % r.get("id"))
                break
    try:
        with open(os.path.join(out_dir, "labels.json"), encoding="utf-8") as fh:
            lab = json.load(fh).get("labels") or []
    except (OSError, ValueError) as ex:
        return probs + ["labels.json: %s" % ex]
    if not lab:
        probs.append("labels.json: no labels")
    for l in lab:
        if l.get("region") is not None and l["region"] not in range(1, 16):
            probs.append("labels.json: %s has region %r" % (l.get("id"), l["region"]))
    return probs
