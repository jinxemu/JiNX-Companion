"""The map's pictures and what is known about them, from UI/Map/MainField.

The surface (G), the sky (S) and the depths (U) each have a 12 x 10 grid of 1000-unit cells
(x -6000..6000, z -5000..5000, like the BotW map), five levels of detail per cell
(<layer>_<col>-<row>_<lod>: lod 0 = 3000 px, 1 = 840, 2 = 300, 3 = 135, 4 = 27; ASTC) and, for the
surface and the sky, one picture per state of the regions the cell touches. A picture's name ends
in a letter per region (T revealed, F not: "G_05-05_00_TF"), the letters in the order of the
regions' numbers, and for some cells in _A or _B (two looks of the terrain, the sky also _A_A ...).
The depths have one picture per cell and no letters.

UI/Map/MainFieldOpenMask/G_OpenMask_NN holds, per region NN (1..15, one per Skyview Tower), the
alpha mask of where it lies, 135 px per cell and a whole number of cells wide and high; its place
in the grid is not stored, so it is found by laying the mask where the "region NN revealed"
pictures differ from the unrevealed ones (LOD 4) and keeping the best fit. The sky uses the same
regions: its cells carry the same letters.
"""
import os
import re
from collections import defaultdict

from .. import bntx

COLUMNS = "ZABCDEFGHIJK"   # the app's cell names (ROWS 0..9): "H-4"
COLS, ROWS = 12, 10
CELL = 1000.0
BOUNDS = [-6000, -5000, 6000, 5000]
SIDE = 12000.0
LAYER_PREFIX = {"surface": "G", "sky": "S", "depths": "U"}
LOD_PX = {0: 3000, 1: 840, 2: 300, 3: 135, 4: 27}
MAP_DIR = "UI/Map/MainField"
NAME = re.compile(r"^([GSU])_(\d\d)-(\d\d)_(\d\d)(?:_([A-Z_]+))?\.bntx\.zs$")


def cell_name(c, r):
    return "%s-%d" % (COLUMNS[c], r)


def catalog(romfs):
    """{prefix: {(col, row): {lod: {(letters, state): file name without .zs}}}}.  The "state" is the
    part after the letters ("", "A", "B", "A_A" ...)."""
    out = {p: defaultdict(lambda: defaultdict(dict)) for p in "GSU"}
    for f in romfs.listdir(MAP_DIR):
        m = NAME.match(f)
        if not m:
            continue
        p, x, y, lod, rest = m.groups()
        rest = rest or ""
        letters = re.match(r"^[TF]*", rest).group(0)
        state = rest[len(letters):].lstrip("_")
        out[p][(int(x), int(y))][int(lod)][(letters, state)] = f[:-3]
    return out


def pick_state(variants, n):
    """The look of a cell used for the plain and hidden pictures: the first state (A before B) that
    has the all-revealed picture. A cell with two levels of state (_A_A, _A_B ...) has overlays under
    the shorter names (the islands alone on black), so the deepest states win."""
    states = sorted({s for (l, s) in variants if l == "T" * n}, key=lambda s: (-len(s), s))
    return states[0] if states else None


def decode(args):
    """(romfs root, relative file, halvings) -> (width, RGBA bytes); a pool worker."""
    from ..image import Image, half
    from ..romfs import RomFS
    from .. import totk
    root, rel, halvings = args
    r = _ROMS.get(root)
    if r is None:
        r = _ROMS[root] = RomFS(root, totk)
    tex = bntx.find_bntx(r.read(MAP_DIR + "/" + rel))[0]
    w, h, px = tex.rgba()
    img = Image(w, h, px)
    for _ in range(halvings):
        img = half(img)
    return img.w, bytes(img.data)


_ROMS = {}


def letter_count(cells, c, r):
    v = cells.get((c, r))
    if not v:
        return 0
    return max(len(l) for lod in v.values() for (l, s) in lod)


# --- regions ---------------------------------------------------------------------------------

MASK_PX = 135            # pixels per cell in the OpenMask pictures (= LOD 3)
FOOT_PX = 27             # the working resolution of the placement search (= LOD 4)
FOOT_THRESHOLD = 40      # summed channel difference that counts as "differs"
MIN_TOUCH = 3            # mask pixels (of 18225) that make a region touch a cell


def _popcount(x):
    return bin(x).count("1")


def load_masks(romfs):
    """{region number: (width, height, alpha bytes)} of the 15 surface OpenMask pictures."""
    out = {}
    for nn in range(1, 16):
        tex = bntx.find_bntx(romfs.read("UI/Map/MainFieldOpenMask/G_OpenMask_%02d.bntx" % nn))[0]
        w, h, px = tex.rgba()
        out[nn] = (w, h, bytes(px[3::4]))
    return out


def _footprints(romfs, cat, log):
    """{(c, r): [bit mask of the pixels (27 x 27) where letter i alone revealed differs from none revealed]}."""
    foot = {}
    for (c, r), lods in sorted(cat["G"].items()):
        v = lods.get(4, {})
        n = max((len(l) for (l, s) in v), default=0)
        state = pick_state(v, n)
        if n == 0 or state is None:
            continue

        def load(letters):
            tex = bntx.find_bntx(romfs.read(MAP_DIR + "/" + v[(letters, state)]))[0]
            w, h, px = tex.rgba()
            if w != FOOT_PX:
                raise ValueError("map cell %d-%d LOD 4 is %d px" % (c, r, w))
            return px
        base = load("F" * n)
        fs = []
        for i in range(n):
            px = load("F" * i + "T" + "F" * (n - i - 1))
            bits = 0
            for j in range(FOOT_PX * FOOT_PX):
                o = 4 * j
                if abs(px[o] - base[o]) + abs(px[o + 1] - base[o + 1]) + abs(px[o + 2] - base[o + 2]) > FOOT_THRESHOLD:
                    bits |= 1 << j
            fs.append(bits)
        foot[(c, r)] = fs
    log("regions: %d cells compared" % len(foot))
    return foot


def _crop_bits(grid, w, cx, cy):
    """The 27 x 27 block (cx, cy) of a boolean grid (list of rows) as a bit mask."""
    bits = 0
    for y in range(FOOT_PX):
        row = grid[cy * FOOT_PX + y]
        for x in range(FOOT_PX):
            if row[cx * FOOT_PX + x]:
                bits |= 1 << (y * FOOT_PX + x)
    return bits


def _down(alpha, w, h, f):
    """Box downsample by f, a pixel is set when more than half of the box is (alpha > 128)."""
    out = []
    half = f * f // 2
    for y in range(h // f):
        row = []
        for x in range(w // f):
            n = 0
            for yy in range(f):
                base = (y * f + yy) * w + x * f
                for v in alpha[base:base + f]:
                    if v > 128:
                        n += 1
            row.append(n > half)
        out.append(row)
    return out


def analyze(romfs, cat, log=print):
    """Finds where each region's mask lies and which region each letter of each cell stands for.
    Returns {"masks": {nn: (w, h, alpha)}, "placement": {nn: (col, row)}, "letters": {(c, r): [region or 0]},
    "unresolved": [(c, r), ...], "fit": {nn: mean IoU}}."""
    masks = load_masks(romfs)
    foot = _footprints(romfs, cat, log)
    placement, fit = {}, {}
    for nn, (w, h, alpha) in masks.items():
        cw, ch = w // MASK_PX, h // MASK_PX
        small = _down(alpha, w, h, MASK_PX // FOOT_PX)
        crops = {(i, j): _crop_bits(small, w, i, j) for i in range(cw) for j in range(ch)}
        best = None
        for ox in range(0, COLS - cw + 1):
            for oy in range(0, ROWS - ch + 1):
                score = 0.0
                for (i, j), crop in crops.items():
                    fs = foot.get((ox + i, oy + j))
                    n = _popcount(crop)
                    if fs is None:
                        if n > 8:
                            score -= 2
                        continue
                    if n < 2:
                        continue
                    top = 0.0
                    for f in fs:
                        u = _popcount(crop | f)
                        top = max(top, _popcount(crop & f) / u if u else 0.0)
                    score += top
                if best is None or score > best[0]:
                    best = (score, ox, oy)
        placement[nn] = (best[1], best[2])
        fit[nn] = round(best[0] / max(1, sum(1 for c in crops.values() if _popcount(c) >= 2)), 2)
    # which regions touch which cell (full resolution masks), and by how many pixels
    touch = defaultdict(dict)
    for nn, (w, h, alpha) in masks.items():
        ox, oy = placement[nn]
        for j in range(h // MASK_PX):
            for i in range(w // MASK_PX):
                n = 0
                for y in range(MASK_PX):
                    base = (j * MASK_PX + y) * w + i * MASK_PX
                    n += sum(1 for v in alpha[base:base + MASK_PX] if v > 128)
                if n >= MIN_TOUCH:
                    touch[(ox + i, oy + j)][nn] = n
    letters, unresolved = {}, []
    for key, fs in foot.items():
        n = len(fs)
        regs = sorted(touch.get(key, {}), key=lambda k: -touch[key][k])[:n]
        regs.sort()
        if len(regs) == n:
            letters[key] = regs
            continue
        unresolved.append(key)
        # fewer regions than letters: put each region on the letter whose footprint it matches best
        seq = [0] * n
        crops = {}
        for nn in regs:
            w, h, alpha = masks[nn]
            ox, oy = placement[nn]
            small = _down(alpha, w, h, MASK_PX // FOOT_PX)
            crops[nn] = _crop_bits(small, w, key[0] - ox, key[1] - oy)
        used = set()
        for nn in regs:
            scored = sorted(((_popcount(crops[nn] & f) / max(1, _popcount(crops[nn] | f)), i) for i, f in enumerate(fs)),
                            reverse=True)
            for s, i in scored:
                if i not in used:
                    used.add(i)
                    seq[i] = nn
                    break
        letters[key] = seq
    log("regions: placed %d masks, %d cells with letters, %d with an unresolved letter" % (len(placement), len(letters), len(unresolved)))
    return {"masks": masks, "placement": placement, "letters": letters, "unresolved": sorted(unresolved), "fit": fit,
            "touch": {k: dict(v) for k, v in touch.items()}}
