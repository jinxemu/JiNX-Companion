"""What the map shows once the player has revealed some of it, from the game's own pictures.

Surface and sky: the game keeps one flag per Skyview Tower region (15, rg:01..rg:15 = the game's
OpenMask numbers) and every cell has a finished picture for every state of the regions it touches
(mapdata.py). So, like the BotW parts, this writes per layer:
  tiles_hidden/   the unrevealed look (all letters F) as a tile pyramid
  tiles_cells/    per cell and proper subset s of its regions the picture for s, a pyramid of its own
                  (<cell>_<s>/<z>/<x>/<y>.png, as in docs/ASSETS.md), meta.json with every cell's mask
  regions.json    each region's outline in world units (traced from its OpenMask picture) and which
                  cells it touches
  labels.json     the area names (Banc LocationArea District and Spot* markers, English names)
The plain tiles are the picture where all the cell's regions are revealed (tiles.py).

Depths: no regions. The game shows the Depths by revealing circles around the Lightroots, so there
are no per-state pictures: tiles_hidden/ is the unrevealed look (the same dark grid), the plain
tiles are the full map, and reveal.json lists the Lightroots whose circles uncover it. The circle
radius is not in these files (null); the app draws the circle with its own radius until the game
module says.
"""
import json
import multiprocessing
import os
import shutil

from . import mapdata, places, tiles
from .. import trace
from ..botw.reveal import subsets, write_json
from ..image import Image, half, resize, write_png

VTILE = 375
VMIN = -2
CELLS_ZOOM = 1
HIDDEN_ZOOM = 6
MIN_RING = 24     # mask pixels (135 per cell); smaller islands and holes are noise
EPS = 1.0         # outline simplification, in mask pixels
MPX = mapdata.MASK_PX
W, H = mapdata.COLS * MPX, mapdata.ROWS * MPX
SOURCE = "UI/Map/MainField/<G|S>_<col>-<row>_<lod>_<letters>[_<state>], UI/Map/MainFieldOpenMask/G_OpenMask_NN"
SHOW_DISTRICT = places.DEFAULT_SHOW["District"]


def region_rasters(an):
    """{region: list of H byte rows (0/1)} of the 15 masks laid in the world grid (135 px per cell)."""
    out = {}
    for nn, (w, h, alpha) in an["masks"].items():
        ox, oy = an["placement"][nn]
        rows = [bytearray(W) for _ in range(H)]
        for y in range(h):
            row = rows[oy * MPX + y]
            base = y * w
            x0 = ox * MPX
            for x in range(w):
                if alpha[base + x] > 128:
                    row[x0 + x] = 1
        out[nn] = [bytes(r) for r in rows]
    return out


def region_polygons(rows):
    out = []
    unit = mapdata.CELL / MPX
    for ring in trace.rings(rows, W, H):
        if abs(trace.area(ring)) < MIN_RING:
            continue
        ring = trace.simplify(ring, EPS)
        if len(ring) < 3:
            continue
        flat = []
        for x, y in ring:
            flat.append(round(mapdata.BOUNDS[0] + x * unit, 1))
            flat.append(round(mapdata.BOUNDS[1] + y * unit, 1))
        out.append(flat)
    return out


def cell_states(an, nn):
    """120 characters (row by row from the north-west): 0 the region does not touch the cell, 1 it covers it, 2 part."""
    out = []
    for r in range(mapdata.ROWS):
        for c in range(mapdata.COLS):
            n = an["touch"].get((c, r), {}).get(nn, 0)
            out.append("0" if n == 0 else "1" if n >= 0.98 * MPX * MPX else "2")
    return "".join(out)


def region_at(rasters, x, z):
    """The region holding world point (x, z) (the first of the 15 that covers its pixel), or None."""
    px = int((x - mapdata.BOUNDS[0]) / mapdata.CELL * MPX)
    py = int((z - mapdata.BOUNDS[1]) / mapdata.CELL * MPX)
    if not (0 <= px < W and 0 <= py < H):
        return None
    for nn, rows in rasters.items():
        if rows[py][px]:
            return nn
    return None


def cell_masks(an, cat, layer):
    """{(c, r): mask} with bit nn-1 for each region that has a letter in the cell; cells whose number of
    letters in this layer is not the one found from the surface are left at 0."""
    out = {}
    prefix = mapdata.LAYER_PREFIX[layer]
    for r in range(mapdata.ROWS):
        for c in range(mapdata.COLS):
            letters = an["letters"].get((c, r))
            m = 0
            if letters and mapdata.letter_count(cat[prefix], c, r) == len(letters):
                for nn in letters:
                    if nn:
                        m |= 1 << (nn - 1)
            out[(c, r)] = m
    return out


def variant_letters(letters, s):
    """The letters of the picture for region subset s: T for a revealed region (and for a letter no region
    was found for), F for the others."""
    return "".join("T" if (nn == 0 or (s >> (nn - 1)) & 1) else "F" for nn in letters)


def _cell_worker(args):
    """Writes the pyramid of one cell picture into tmp/<key>/; returns (key, files)."""
    root, rel, key, tmp, max_level = args
    try:
        w, data = mapdata.decode((root, rel, 3 - max_level))
        img = Image(w, w, data)
        files = 0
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
        return key, files, None
    except Exception as ex:  # reported by the caller
        return key, 0, "%s: %s" % (rel, ex)


def build_cells(romfs, layer_dir, an, cat, layer, masks, max_level, log, jobs=None):
    name = "tiles_cells"
    tmp, final = os.path.join(layer_dir, name + ".tmp"), os.path.join(layer_dir, name)
    if os.path.exists(tmp):
        shutil.rmtree(tmp)
    os.makedirs(tmp)
    prefix = mapdata.LAYER_PREFIX[layer]
    work, keys = [], []
    for (c, r), m in sorted(masks.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        letters = an["letters"].get((c, r))
        v = cat[prefix][(c, r)].get(0, {})
        state = mapdata.pick_state(v, len(letters)) if letters else None
        for s in subsets(m):
            key = "%s_%d" % (mapdata.cell_name(c, r), s)
            f = v.get((variant_letters(letters, s), state))
            if f is None:
                log("reveal: no picture for %s/%s" % (layer, key))
                continue
            work.append((romfs.root, f, key, tmp, max_level))
            keys.append(key)
    files, bad = 0, []
    n = 0
    pool = multiprocessing.Pool(jobs or os.cpu_count() or 2) if (jobs or 2) != 1 else None
    try:
        it = pool.imap_unordered(_cell_worker, work, chunksize=2) if pool else map(_cell_worker, work)
        for key, nf, err in it:
            n += 1
            files += nf
            if err:
                bad.append(err)
            if n % 40 == 0 or n == len(work):
                log("reveal: %s %d/%d cell pictures" % (layer, n, len(work)))
    finally:
        if pool:
            pool.close()
            pool.join()
    if bad:
        raise RuntimeError("%d cell pictures failed, e.g. %s" % (len(bad), bad[0]))
    meta = {"version": 1, "tileSize": VTILE, "minZoom": VMIN, "maxZoom": max_level, "cell": mapdata.CELL,
            "masks": {mapdata.cell_name(c, r): m for (c, r), m in sorted(masks.items())},
            "variants": sorted(keys), "source": SOURCE}
    write_json(os.path.join(tmp, "meta.json"), meta)
    if os.path.exists(final):
        shutil.rmtree(final)
    os.rename(tmp, final)
    return {"cellPictures": len(keys), "cellTiles": files, "cellsMaxZoom": max_level}


def label_entries(markers, names, layer, rasters):
    out = []
    for m in markers:
        cat = m["category"]
        if m["layer"] != layer or not (cat == "District" or cat.startswith("Spot")):
            continue
        name = names.get(m["id"])
        if not name or not places.SAFE_ID.match(m["id"]):
            continue
        cls = "District" if cat == "District" else "SpotBig" if cat.startswith("SpotBig") else \
            "SpotMiddle" if cat.startswith("SpotMiddle") else "SpotSmall"
        show = m["zoom"] or places.DEFAULT_SHOW[cls]
        reg = region_at(rasters, m["x"], m["z"]) if rasters else None
        out.append({"id": m["id"], "name": name, "x": m["x"], "z": m["z"], "showLevel": show,
                    "type": 6 if cat == "District" else 0, "region": reg})
    out.sort(key=lambda l: l["id"])
    return out


def build(romfs, out_dir, log=print, max_zoom=HIDDEN_ZOOM, cells_zoom=CELLS_ZOOM, jobs=None):
    cat = mapdata.catalog(romfs)
    an = mapdata.analyze(romfs, cat, log)
    rasters = region_rasters(an)
    markers, names = places.load(romfs)
    result = {}
    regions = []
    for nn in range(1, 16):
        polys = region_polygons(rasters[nn])
        regions.append({"id": "rg:%02d" % nn, "tower": nn, "cells": cell_states(an, nn), "polygons": polys})
    result["regions"] = {"vertices": sum(len(p) // 2 for r in regions for p in r["polygons"]),
                         "unresolvedCells": [mapdata.cell_name(*k) for k in an["unresolved"]],
                         "placement": {str(k): list(v) for k, v in an["placement"].items()},
                         "meanIoU": an["fit"]}
    for layer in ("surface", "sky"):
        ld = os.path.join(out_dir, layer)
        os.makedirs(ld, exist_ok=True)
        masks = cell_masks(an, cat, layer)
        bad = [mapdata.cell_name(*k) for k, m in masks.items() if not m]
        write_json(os.path.join(ld, "regions.json"),
                   {"version": 1, "source": SOURCE, "bounds": mapdata.BOUNDS,
                    "grid": {"columns": mapdata.COLS, "rows": mapdata.ROWS, "cell": mapdata.CELL},
                    "regions": regions})
        labs = label_entries(markers, names, layer, rasters)
        write_json(os.path.join(ld, "labels.json"),
                   {"version": 1, "source": "Banc/MainField/LocationArea; Mals/USen LocationMsg/Location.msbt",
                    "showLevel": "bit k = shown at zoom step k (0 whole map .. 3 closest)", "labels": labs})
        res = tiles.build_split(romfs, out_dir, cat, layer, "hidden", max_zoom, log, jobs=jobs)
        cres = build_cells(romfs, ld, an, cat, layer, masks, cells_zoom, log, jobs=jobs)
        result[layer] = dict({"labels": len(labs), "hiddenTiles": res["tiles"], "cellsWithoutRegions": len(bad)}, **cres)
    # depths
    ld = os.path.join(out_dir, "depths")
    os.makedirs(ld, exist_ok=True)
    res = tiles.build_split(romfs, out_dir, cat, "depths", "hidden", max_zoom, log, jobs=jobs)
    lights = [m for m in markers if m["category"] == "CheckPoint"]
    write_json(os.path.join(ld, "reveal.json"),
               {"version": 1, "kind": "circles", "source": "Banc/MinusField LocationArea CheckPoint (the Lightroots)",
                "radius": None, "bounds": mapdata.BOUNDS,
                "circles": [{"id": m["id"], "x": m["x"], "z": m["z"]} for m in sorted(lights, key=lambda m: m["id"])]})
    labs = label_entries(markers, names, "depths", None)
    write_json(os.path.join(ld, "labels.json"),
               {"version": 1, "source": "Banc/MinusField LocationArea; Mals/USen LocationMsg/Location.msbt",
                "showLevel": "bit k = shown at zoom step k (0 whole map .. 3 closest)", "labels": labs})
    result["depths"] = {"labels": len(labs), "hiddenTiles": res["tiles"], "circles": len(lights)}
    return result


def check(out_dir):
    from ..botw import reveal as b
    probs = []
    for layer in ("surface", "sky", "depths"):
        ld = os.path.join(out_dir, layer)
        probs += ["%s/%s" % (layer, p) for p in tiles._check(ld, "tiles_hidden")]
        if layer == "depths":
            try:
                with open(os.path.join(ld, "reveal.json"), encoding="utf-8") as fh:
                    doc = json.load(fh)
                if len(doc.get("circles") or []) != 120:
                    probs.append("depths/reveal.json: not the 120 Lightroots")
            except (OSError, ValueError) as ex:
                probs.append("depths/reveal.json: %s" % ex)
            continue
        probs += ["%s/%s" % (layer, p) for p in b.check_cells(ld)]
        try:
            with open(os.path.join(ld, "regions.json"), encoding="utf-8") as fh:
                regs = json.load(fh).get("regions") or []
        except (OSError, ValueError) as ex:
            probs.append("%s/regions.json: %s" % (layer, ex))
            continue
        if [r.get("id") for r in regs] != ["rg:%02d" % n for n in range(1, 16)]:
            probs.append("%s/regions.json: not the 15 regions rg:01..rg:15" % layer)
        for r in regs:
            if not r.get("polygons"):
                probs.append("%s/regions.json: %s has no outline" % (layer, r.get("id")))
            if len(r.get("cells", "")) != 120:
                probs.append("%s/regions.json: %s cell table is not 120 long" % (layer, r.get("id")))
            for p in r.get("polygons") or []:
                if len(p) < 6 or len(p) % 2 or any(not (-6001 <= p[i] <= 6001 and -5001 <= p[i + 1] <= 5001)
                                                    for i in range(0, len(p), 2)):
                    probs.append("%s/regions.json: %s has a bad outline" % (layer, r.get("id")))
                    break
        try:
            with open(os.path.join(ld, "labels.json"), encoding="utf-8") as fh:
                labs = json.load(fh).get("labels") or []
            if not labs:
                probs.append("%s/labels.json: no labels" % layer)
        except (OSError, ValueError) as ex:
            probs.append("%s/labels.json: %s" % (layer, ex))
    return probs


def size(out_dir):
    from ..cli import du
    total = 0
    for layer in ("surface", "sky", "depths"):
        ld = os.path.join(out_dir, layer)
        total += du(os.path.join(ld, "tiles_hidden")) + du(os.path.join(ld, "tiles_cells"))
        for f in ("regions.json", "labels.json", "reveal.json"):
            if os.path.isfile(os.path.join(ld, f)):
                total += os.path.getsize(os.path.join(ld, f))
    return total
