"""Map tiles per layer from UI/Map/MainField (see mapdata.py): out/<layer>/tiles/, the pyramid
app/MapView.qml reads (level z splits the 12000-unit square from (-6000, -5000) into 2^z x 2^z
tiles of 256 px; level 7 = 3 px per unit). The pictures are decoded on all cores, one row of
cells at a time."""
import multiprocessing
import os

from . import mapdata
from .. import pyramid
from ..botw.tiles import check as _check

LAYERS = ("sky", "surface", "depths")
# (lod, halvings, cell px after halving): level <= 5 from the 840 px pictures, 6 and 7 from the 3000 px ones
SOURCES = [(1, 0, 840), (0, 1, 1500), (0, 0, 3000)]


def pick_source(level):
    ppu = pyramid.TILE * (1 << level) / mapdata.SIDE
    for lod, halvings, px in SOURCES:
        if px / mapdata.CELL >= ppu * 0.999:
            return lod, halvings, px
    return SOURCES[-1]


class Cells:
    """The cells of one picture set, decoded in a pool a row at a time. `file(c, r, lod)` names the
    picture of a cell (None: none)."""

    def __init__(self, romfs, file, lod, halvings, jobs=None):
        self.root, self.file, self.lod, self.halvings = romfs.root, file, lod, halvings
        self.cells = {}
        self.jobs = jobs or os.cpu_count() or 2
        self.pool = multiprocessing.Pool(self.jobs) if self.jobs > 1 else None
        self.decoded = 0

    def close(self):
        if self.pool:
            self.pool.close()
            self.pool.join()

    def prefetch(self, r):
        for k in [k for k in self.cells if k[1] < r]:
            del self.cells[k]
        todo = [(c, r) for c in range(mapdata.COLS) if (c, r) not in self.cells]
        work = []
        for c, rr in todo:
            f = self.file(c, rr, self.lod)
            if f is None:
                self.cells[(c, rr)] = None
            else:
                work.append(((c, rr), (self.root, f, self.halvings)))
        if not work:
            return
        args = [w[1] for w in work]
        res = self.pool.map(mapdata.decode, args) if self.pool else [mapdata.decode(a) for a in args]
        for (key, _), (w, data) in zip(work, res):
            self.cells[key] = (w, memoryview(data).cast("I"))
            self.decoded += 1

    def get(self, c, r):
        if (c, r) not in self.cells:
            self.prefetch(r)
        return self.cells[(c, r)]


def layer_file(cat, layer, mode):
    """file(c, r, lod) for the plain pictures (mode "plain": every region revealed) or the unrevealed
    ones (mode "hidden") of a layer."""
    prefix = mapdata.LAYER_PREFIX[layer]
    cells = cat[prefix]

    def file(c, r, lod):
        v = cells.get((c, r), {}).get(lod)
        if not v:
            return None
        n = max(len(l) for (l, s) in v)
        letters = ("T" if mode == "plain" else "F") * n
        state = mapdata.pick_state(v, n) if n else ""
        return v.get((letters, state))
    return file


def depths_hidden_file(cat):
    """The depths have no unrevealed pictures of their own; the game's unrevealed look (a dark blue grid)
    is the surface's one: the cell at the north-west corner has nothing but that grid (all cells of it are
    the same picture)."""
    src = cat["G"][(0, 0)]

    def file(c, r, lod):
        v = src.get(lod)
        return v.get(("F", "")) if v else None
    return file


def build_layer(romfs, out_dir, cat, layer, mode="plain", max_zoom=7, log=print, name="tiles", jobs=None, source_note=""):
    """out_dir/<name>/ for one layer; mode "plain" or "hidden"."""
    file = depths_hidden_file(cat) if (mode == "hidden" and layer == "depths") else layer_file(cat, layer, mode)
    lod, halv, px = pick_source(max_zoom)
    cells = Cells(romfs, file, lod, halv, jobs)
    try:
        res = pyramid.assemble(out_dir, cells.get, px, mapdata.BOUNDS, mapdata.SIDE, mapdata.CELL, max_zoom, log,
                               "%s/%s" % (layer, name), prefetch=cells.prefetch)
    finally:
        cells.close()
    meta = {"version": 1, "tileSize": pyramid.TILE, "minZoom": 0, "maxZoom": max_zoom, "bounds": mapdata.BOUNDS,
            "square": [mapdata.BOUNDS[0], mapdata.BOUNDS[1], mapdata.BOUNDS[0] + mapdata.SIDE, mapdata.BOUNDS[1] + mapdata.SIDE],
            "format": "png", "layer": layer,
            "source": "UI/Map/MainField/%s_<col>-<row>_%02d (%d px per 1000 units%s)%s" % (
                mapdata.LAYER_PREFIX[layer], lod, 3000 if lod == 0 else 840, ", halved" * halv, source_note),
            "grid": {"columns": mapdata.COLUMNS, "rows": mapdata.ROWS, "cell": mapdata.CELL}}
    pyramid.finish(res, meta)
    return {"tiles": res["tiles"], "maxZoom": max_zoom, "seconds": res["seconds"]}


def build_split(romfs, out_dir, cat, layer, mode, max_zoom, log, jobs=None):
    """The coarse levels (0 to 5) from the 840 px pictures, authored for the far views, the finer from
    the 3000 px ones. For the hidden look: its grid lines stay bold when small."""
    os.makedirs(os.path.join(out_dir, layer), exist_ok=True)
    low = build_layer(romfs, out_dir, cat, layer, mode, min(5, max_zoom), log, name="tiles_hidden" if mode == "hidden" else "tiles", jobs=jobs)
    if max_zoom > 5:
        hi = build_layer(romfs, out_dir, cat, layer, mode, max_zoom, log, name="tiles_hi", jobs=jobs)
        _graft(os.path.join(out_dir, layer), "tiles_hidden" if mode == "hidden" else "tiles", "tiles_hi", 6, max_zoom,
               "; levels 6 and up from the 3000 px pictures")
        low["tiles"] += hi["tiles"]
        low["seconds"] += hi["seconds"]
    return low


def build(romfs, out_dir, max_zoom=7, log=print, jobs=None):
    cat = mapdata.catalog(romfs)
    total, seconds = 0, 0.0
    for layer in LAYERS:
        os.makedirs(os.path.join(out_dir, layer), exist_ok=True)
        res = build_layer(romfs, out_dir, cat, layer, "plain", max_zoom, log, jobs=jobs)
        total += res["tiles"]
        seconds += res["seconds"]
    return {"tiles": total, "maxZoom": max_zoom, "seconds": round(seconds, 1)}


def _graft(layer_dir, low, hi, from_level, max_zoom, note):
    """Moves the levels from_level.. of the pyramid `hi` into `low`, deletes `hi`."""
    import json
    import shutil
    for lv in range(from_level, max_zoom + 1):
        os.rename(os.path.join(layer_dir, hi, str(lv)), os.path.join(layer_dir, low, str(lv)))
    shutil.rmtree(os.path.join(layer_dir, hi))
    mp = os.path.join(layer_dir, low, "meta.json")
    with open(mp) as fh:
        meta = json.load(fh)
    meta["maxZoom"] = max_zoom
    meta["source"] += note
    with open(mp, "w") as fh:
        json.dump(meta, fh, indent=1)


def check(out_dir):
    probs = []
    for layer in LAYERS:
        probs += ["%s/%s" % (layer, p) for p in _check(os.path.join(out_dir, layer), "tiles")]
    return probs


def size(out_dir):
    from ..cli import du
    return sum(du(os.path.join(out_dir, l, "tiles")) for l in LAYERS)
