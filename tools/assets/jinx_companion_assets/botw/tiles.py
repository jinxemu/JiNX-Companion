"""Map tiles from the game's own map textures (UI/MapTex/MainField).

The game's map is a grid of 12 x 10 cells, columns Z, A..K (west to east),
rows 0..9 (north to south). Each cell covers 1000 x 1000 world units, so the
map spans x -6000..6000 and z -5000..5000. MapTex_<col>-<row> is the full
color map of a cell at 3000 px (BC1); MapTex1_ is the same at 840 px. The
variants with a "_<n>" suffix are the not-yet-revealed looks; the app draws
its own fog, so only the plain cells are used.

The pyramid is the one app/MapView.qml reads: level z splits the square of
side 12000 from (-6000, -5000) into 2^z x 2^z tiles of 256 px.
"""
import json
import operator
import os
import shutil
import time
from array import array

from .. import bntx, pyramid
from ..formats import yaz0_decompress
from ..image import Image, half, write_png

COLUMNS = "ZABCDEFGHIJK"
ROWS = 10
CELL = 1000.0
BOUNDS = [-6000, -5000, 6000, 5000]
SIDE = 12000.0
TILE = 256

# (file prefix, pixels per cell, halvings after decoding)
SOURCES = [("MapTex1_", 840, 0), ("MapTex_", 3000, 1), ("MapTex_", 3000, 0)]


def world_to_pixel(x, z, level, tile=TILE):
    """Pixel of world point (x, z) in the full image of a level."""
    f = tile * (1 << level) / SIDE
    return (x - BOUNDS[0]) * f, (z - BOUNDS[1]) * f


def pick_source(level):
    ppu = TILE * (1 << level) / SIDE
    for prefix, px, halvings in SOURCES:
        if px / (2 ** halvings) / CELL >= ppu * 0.999:
            return prefix, px, halvings
    return SOURCES[-1]


class CellCache:
    def __init__(self, romfs, prefix, halvings, log, suffix=""):
        self.romfs, self.prefix, self.halvings, self.log = romfs, prefix, halvings, log
        self.suffix = suffix  # "_0": the unrevealed look of each cell
        self.cells = {}
        self.decoded = 0

    def get(self, c, r):
        key = (c, r)
        if key not in self.cells:
            rel = "UI/MapTex/MainField/%s%s-%d%s.sbmaptex" % (self.prefix, COLUMNS[c], r, self.suffix)
            if not self.romfs.exists(rel):
                self.cells[key] = None
            else:
                with open(self.romfs.path(rel), "rb") as fh:
                    tex = bntx.find_bntx(yaz0_decompress(fh.read()))[0]
                w, h, px = tex.rgba()
                img = Image(w, h, px)
                for _ in range(self.halvings):
                    img = half(img)
                self.cells[key] = (img.w, memoryview(bytes(img.data)).cast("I"))
                self.decoded += 1
        return self.cells[key]

    def drop_rows_before(self, r):
        for k in [k for k in self.cells if k[1] < r]:
            del self.cells[k]


def build(romfs, out_dir, max_zoom=7, log=print, level_png=6, suffix="", name="tiles"):
    """Writes out_dir/<name> (via a temp folder swapped in at the end): the
    plain cells, or with suffix "_0" the unrevealed looks (reveal.py)."""
    t0 = time.time()
    prefix, cell_px, halvings = pick_source(max_zoom)
    tmp = os.path.join(out_dir, name + ".tmp")
    final = os.path.join(out_dir, name)
    if os.path.exists(tmp):
        shutil.rmtree(tmp)
    os.makedirs(tmp)
    cache = CellCache(romfs, prefix, halvings, log, suffix)
    L = max_zoom
    n = 1 << L
    world_per_px = SIDE / (TILE * n)
    rows_used = int((BOUNDS[3] - BOUNDS[1]) / (TILE * world_per_px) + 0.999999)
    cols_used = int((BOUNDS[2] - BOUNDS[0]) / (TILE * world_per_px) + 0.999999)
    pyr = Pyramid(tmp, L, level_png)
    written = 0
    for ty in range(rows_used):
        # Output rows -> (cell row, source pixel row), or None outside the map.
        src_rows = []
        for y in range(TILE):
            wz = BOUNDS[1] + ((ty * TILE + y) + 0.5) * world_per_px
            if wz >= BOUNDS[3]:
                src_rows.append(None)
                continue
            r = int((wz - BOUNDS[1]) // CELL)
            spx = cell_px >> halvings
            src_rows.append((r, min(spx - 1, int((wz - BOUNDS[1] - r * CELL) / CELL * spx))))
        rmin = min(s[0] for s in src_rows if s)
        cache.drop_rows_before(rmin)
        for tx in range(cols_used):
            # Output columns grouped into runs on one source cell.
            runs = []
            for x in range(TILE):
                wx = BOUNDS[0] + ((tx * TILE + x) + 0.5) * world_per_px
                if wx >= BOUNDS[2]:
                    runs.append((None, x))
                    continue
                c = int((wx - BOUNDS[0]) // CELL)
                spx = cell_px >> halvings
                runs.append((c, min(spx - 1, int((wx - BOUNDS[0] - c * CELL) / CELL * spx))))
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
                    cell = cache.get(c, r)
                    if cell is None:
                        continue
                    w, mv = cell
                    if w != cell_px >> halvings:
                        raise ValueError("map cell %s-%d is %d px, expected %d" % (COLUMNS[c], r, w, cell_px >> halvings))
                    rowmv = mv[sy * w:(sy + 1) * w]
                    vals = getter(rowmv)
                    out[o + x0 * 4:o + (x0 + cnt) * 4] = array("I", vals).tobytes()
                    any_px = True
            pyr.put(L, tx, ty, Image(TILE, TILE, out) if any_px else None)
            written += 1
        pyr.row_done(L, ty, last=(ty == rows_used - 1))
        log("%s: level %d row %d/%d (%d cells decoded, %.0fs)" % (name, L, ty + 1, rows_used, cache.decoded, time.time() - t0))
    meta = {"version": 1, "tileSize": TILE, "minZoom": 0, "maxZoom": L, "bounds": BOUNDS,
            "square": [BOUNDS[0], BOUNDS[1], BOUNDS[0] + SIDE, BOUNDS[1] + SIDE], "format": "png",
            "source": "UI/MapTex/MainField/%s<col>-<row> (%d px per 1000 units%s)" % (
                prefix, cell_px, ", halved" * halvings),
            "grid": {"columns": COLUMNS, "rows": ROWS, "cell": CELL}}
    with open(os.path.join(tmp, "meta.json"), "w") as fh:
        json.dump(meta, fh, indent=1)
    if os.path.exists(final):
        old = final + ".old"
        if os.path.exists(old):
            shutil.rmtree(old)
        os.rename(final, old)
        os.rename(tmp, final)
        shutil.rmtree(old)
    else:
        os.rename(tmp, final)
    return {"tiles": pyr.count, "maxZoom": L, "seconds": round(time.time() - t0, 1)}


Pyramid = pyramid.Pyramid


def check(out_dir, name="tiles"):
    """Problems found in out_dir/<name> (empty list = fine)."""
    from ..image import png_info
    probs = []
    meta_p = os.path.join(out_dir, name, "meta.json")
    try:
        with open(meta_p) as fh:
            meta = json.load(fh)
    except (OSError, ValueError) as ex:
        return ["%s/meta.json: %s" % (name, ex)]
    for k in ("tileSize", "maxZoom", "bounds"):
        if k not in meta:
            probs.append("%s/meta.json: no %s" % (name, k))
    if probs:
        return probs
    if not os.path.isfile(os.path.join(out_dir, name, "0", "0", "0.png")):
        probs.append("%s/0/0/0.png missing" % name)
    for z in range(meta["maxZoom"] + 1):
        d = os.path.join(out_dir, name, str(z))
        if not os.path.isdir(d):
            probs.append("%s/%d missing" % (name, z))
            continue
        nt = 0
        for x in os.listdir(d):
            for y in os.listdir(os.path.join(d, x)):
                nt += 1
                if nt % 97 == 1:
                    try:
                        with open(os.path.join(d, x, y), "rb") as fh:
                            w, h, _ = png_info(fh.read(40))
                        if (w, h) != (meta["tileSize"], meta["tileSize"]):
                            probs.append("%s/%d/%s/%s: %dx%d" % (name, z, x, y, w, h))
                    except (OSError, ValueError) as ex:
                        probs.append("%s/%d/%s/%s: %s" % (name, z, x, y, ex))
        if nt == 0:
            probs.append("%s/%d is empty" % (name, z))
    return probs
