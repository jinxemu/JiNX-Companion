"""The game's Latin UI font (Font/Font_US.sbfarc: Normal_00.bffnt), a bitmap
font of anti-aliased glyphs on BC4 sheets, converted to an outline TrueType
font: each glyph's coverage is traced at 50% with marching squares (sub-pixel
edges from the anti-aliasing), simplified, and written as straight-line
TrueType contours. Standard library only.

Sheet layout found in this game's files: Tegra block-linear (block height 16),
stored upside down, and the glyph grid starts part-way down the sheet. The
start row is found from the font's own width table (CWDH) instead of being
hard-coded, so a sheet that differs is detected, not silently misread.
"""
import struct
import time

from . import bcn
from .bntx import deswizzle
from .formats import FormatError, Sarc, maybe_yaz0
from .image import Image

FONT_ARCHIVE = "Font/Font_US.sbfarc"
FONT_FILE = "Normal_00.bffnt"
FAMILY = "Wayfarer Game Font"  # data contract: JiNX's builder writes the same family (companion_assets/bffnt.h)


class Font:
    def __init__(self, d):
        if d[:4] != b"FFNT":
            raise FormatError("not BFFNT")
        hs = struct.unpack_from("<H", d, 6)[0]
        nblocks = struct.unpack_from("<H", d, 0x10)[0]
        self.d = d
        self.widths = {}
        self.cmap = {}
        p = hs
        for _ in range(nblocks):
            magic = d[p:p + 4]
            size = struct.unpack_from("<I", d, p + 4)[0]
            if magic == b"FINF":
                (_t, self.height, self.width, self.ascent, self.linefeed, _alt, dl, dg, dc,
                 _enc) = struct.unpack_from("<BBBBHHbBBB", d, p + 8)
                self.default_width = (dl, dg, dc)
            elif magic == b"TGLP":
                (self.cw, self.ch, self.nsheets, _mw, self.sheet_size, self.baseline, self.fmt,
                 self.cpr, self.cpc, self.sw, self.sh, self.sheet_off) = struct.unpack_from("<BBBBIHHHHHHI", d, p + 8)
            elif magic == b"CWDH":
                s, e = struct.unpack_from("<HH", d, p + 8)
                for i in range(e - s + 1):
                    self.widths[s + i] = struct.unpack_from("<bBB", d, p + 16 + 3 * i)
            elif magic == b"CMAP":
                self._cmap(p)
            if size == 0:
                break
            p += size

    def _cmap(self, p):
        d = self.d
        lo, hi, method = struct.unpack_from("<IIH", d, p + 8)
        q = p + 8 + 16
        if method == 0:
            first = struct.unpack_from("<H", d, q)[0]
            for c in range(lo, hi + 1):
                self.cmap[c] = first + c - lo
        elif method == 1:
            for i, c in enumerate(range(lo, hi + 1)):
                g = struct.unpack_from("<H", d, q + 2 * i)[0]
                if g != 0xFFFF:
                    self.cmap[c] = g
        elif method == 2:
            n = struct.unpack_from("<H", d, q)[0]
            q += 4
            for i in range(n):
                c, g = struct.unpack_from("<IH", d, q + 8 * i)
                if g != 0xFFFF:
                    self.cmap[c] = g

    def sheet(self, s, shift_gobs=0):
        """Coverage (one byte per pixel, rows top to bottom) of sheet s. Sheets
        are read back to back from the data offset plus shift_gobs GOBs (512
        bytes): see find_layout()."""
        if (self.fmt & 0x3FFF) != 0x0C:
            raise FormatError("font sheet format 0x%x not supported" % self.fmt)
        bw, bh = self.sw // 4, self.sh // 4
        n = bw * bh * 8
        start = self.sheet_off + shift_gobs * 512 + s * n
        raw = self.d[start:start + n]
        if len(raw) < n:
            raw += bytes(n - len(raw))
        lin = deswizzle(bw, bh, 8, 16, raw)
        img = Image(self.sw, self.sh, bcn.bc4(lin, bw, bh)).flip_v()
        return bytes(img.data[0::4])


def _ink_width(cov, sw, sh, x0, y0, cw, ch):
    lo, hi = 999, -1
    for y in range(ch):
        yy = (y0 + y) % sh
        row = cov[yy * sw + x0:yy * sw + x0 + cw]
        for i, v in enumerate(row):
            if v > 96:
                if i < lo:
                    lo = i
                if i > hi:
                    hi = i
    return hi - lo + 1 if hi >= 0 else 0


def find_layout(font):
    """(shift in GOBs, y of glyph row 0, mismatch). In this game's files the
    sheets start 4 KiB after the data offset in the header; the shift is found
    by matching the first two glyph rows against the font's own width table
    (CWDH) rather than assumed."""
    pitch_x = font.sw // font.cpr
    want = [font.widths.get(i, font.default_width)[1] for i in range(2 * font.cpr)]
    best = None
    for k in [8, 0] + [j for i in range(1, 17) for j in (i, -i) if j != 8]:
        cov = font.sheet(0, k)
        for y0 in range(4):
            got = [_ink_width(cov, font.sw, font.sh, (i % font.cpr) * pitch_x, y0 + (i // font.cpr) * (font.ch + 1),
                              font.cw, font.ch) for i in range(2 * font.cpr)]
            score = sum(abs(a - b) for a, b in zip(got, want))
            if best is None or score < best[2]:
                best = (k, y0, score)
        if best[2] <= font.cpr:
            break
    return best

# ---------------------------------------------------------------------------
# Tracing

def trace(cov, w, h, iso=128):
    """Closed contours (lists of (x, y) in pixel units, y down) of cov >= iso,
    by marching squares over pixel centers."""
    W, H = w + 2, h + 2

    def v(x, y):
        x -= 1
        y -= 1
        return cov[y * w + x] if 0 <= x < w and 0 <= y < h else 0
    nxt = {}
    pts = {}

    def edge_point(eid):
        if eid in pts:
            return pts[eid]
        kind, x, y = eid
        if kind == "h":
            a, b = v(x, y), v(x + 1, y)
            t = (iso - a) / (b - a)
            p = (x + t - 0.5, y - 0.5)
        else:
            a, b = v(x, y), v(x, y + 1)
            t = (iso - a) / (b - a)
            p = (x - 0.5, y + t - 0.5)
        pts[eid] = p
        return p
    for y in range(H - 1):
        for x in range(W - 1):
            ins = [v(x, y) >= iso, v(x + 1, y) >= iso, v(x + 1, y + 1) >= iso, v(x, y + 1) >= iso]
            if all(ins) or not any(ins):
                continue
            edges = [("h", x, y), ("v", x + 1, y), ("h", x, y + 1), ("v", x, y)]  # top, right, bottom, left
            # crossings clockwise; a run of inside corners starts at an "enter" edge
            enters, exits = [], []
            for k in range(4):
                a, b = ins[k], ins[(k + 1) % 4]
                if not a and b:
                    enters.append(k)
                elif a and not b:
                    exits.append(k)
            for en in enters:
                # the exit that closes this run: the first exit after en, going clockwise
                ex = min(exits, key=lambda e: (e - en) % 4)
                nxt[edges[ex]] = edges[en]
    contours = []
    while nxt:
        start, cur = next(iter(nxt.items()))
        loop = [start]
        del nxt[start]
        while cur != start and cur in nxt:
            loop.append(cur)
            cur = nxt.pop(cur)
        if len(loop) >= 3:
            contours.append([edge_point(e) for e in loop])
    return contours


def simplify(poly, tol=0.12):
    """Douglas-Peucker on a closed polygon."""
    if len(poly) < 4:
        return poly

    def rdp(pts):
        if len(pts) < 3:
            return pts
        (x0, y0), (x1, y1) = pts[0], pts[-1]
        dx, dy = x1 - x0, y1 - y0
        n = (dx * dx + dy * dy) ** 0.5 or 1e-9
        best, bi = -1, 0
        for i in range(1, len(pts) - 1):
            d = abs(dy * (pts[i][0] - x0) - dx * (pts[i][1] - y0)) / n
            if d > best:
                best, bi = d, i
        if best <= tol:
            return [pts[0], pts[-1]]
        return rdp(pts[:bi + 1])[:-1] + rdp(pts[bi:])
    # split at the point farthest from the first one
    far = max(range(len(poly)), key=lambda i: (poly[i][0] - poly[0][0]) ** 2 + (poly[i][1] - poly[0][1]) ** 2)
    a = rdp(poly[:far + 1])
    b = rdp(poly[far:] + [poly[0]])
    return a[:-1] + b[:-1]


def area(poly):
    return sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
               for i in range(len(poly))) / 2


# ---------------------------------------------------------------------------
# TrueType writer (straight-line glyf outlines)

def _checksum(b):
    b = b + bytes(-len(b) % 4)
    return sum(struct.unpack(">%dI" % (len(b) // 4), b)) & 0xFFFFFFFF


def _glyf(contours):
    """contours: lists of integer (x, y), y up. Returns glyf bytes and bbox."""
    if not contours:
        return b"", (0, 0, 0, 0)
    xs = [p[0] for c in contours for p in c]
    ys = [p[1] for c in contours for p in c]
    bbox = (min(xs), min(ys), max(xs), max(ys))
    out = struct.pack(">hhhhh", len(contours), *bbox)
    ends, n = [], 0
    for c in contours:
        n += len(c)
        ends.append(n - 1)
    out += struct.pack(">%dH" % len(ends), *ends) + struct.pack(">H", 0)
    flags, xd, yd = bytearray(), bytearray(), bytearray()
    px = py = 0
    for c in contours:
        for x, y in c:
            dx, dy = x - px, y - py
            px, py = x, y
            f = 0x01
            if dx == 0:
                f |= 0x10
            elif -255 <= dx <= 255:
                f |= 0x02 | (0x10 if dx > 0 else 0)
                xd.append(abs(dx))
            else:
                xd += struct.pack(">h", dx)
            if dy == 0:
                f |= 0x20
            elif -255 <= dy <= 255:
                f |= 0x04 | (0x20 if dy > 0 else 0)
                yd.append(abs(dy))
            else:
                yd += struct.pack(">h", dy)
            flags.append(f)
    out += bytes(flags) + bytes(xd) + bytes(yd)
    return out + bytes(-len(out) % 4), bbox


def write_ttf(glyphs, cmap, upm, ascent, descent, family, style="Regular"):
    """glyphs: list of (advance, lsb-ignored, contours); glyph 0 = .notdef.
    cmap: {codepoint: glyph index}."""
    glyf = bytearray()
    loca = []
    hmtx = bytearray()
    xmin = ymin = 1 << 30
    xmax = ymax = -(1 << 30)
    maxpts = maxc = 0
    adv_max = 0
    for adv, contours in glyphs:
        loca.append(len(glyf))
        g, bb = _glyf(contours)
        glyf += g
        if contours:
            xmin, ymin = min(xmin, bb[0]), min(ymin, bb[1])
            xmax, ymax = max(xmax, bb[2]), max(ymax, bb[3])
            maxpts = max(maxpts, sum(len(c) for c in contours))
            maxc = max(maxc, len(contours))
        hmtx += struct.pack(">Hh", adv, bb[0] if contours else 0)
        adv_max = max(adv_max, adv)
    loca.append(len(glyf))
    if xmin > xmax:
        xmin = ymin = xmax = ymax = 0
    n = len(glyphs)
    head = struct.pack(">IIIIHHqqhhhhHHhhh", 0x00010000, 0x00010000, 0, 0x5F0F3CF5, 0x000B, upm,
                       0, 0, xmin, ymin, xmax, ymax, 0, 8, 2, 1, 0)
    hhea = struct.pack(">IhhhHhhhhhhhhhhhH", 0x00010000, ascent, -descent, 0, adv_max, 0, 0, xmax, 1, 0, 0,
                       0, 0, 0, 0, 0, n)
    maxp = struct.pack(">IHHHHHHHHHHHHHH", 0x00010000, n, maxpts, maxc, 0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0)
    loca_b = struct.pack(">%dI" % len(loca), *loca)
    # cmap: format 4 (BMP) + format 12 (all)
    codes = sorted(c for c in cmap if c <= 0xFFFF)
    segs = []
    for c in codes:
        if segs and segs[-1][1] == c - 1 and cmap[c] - c == cmap[segs[-1][0]] - segs[-1][0]:
            segs[-1][1] = c
        else:
            segs.append([c, c])
    segs.append([0xFFFF, 0xFFFF])
    sc = len(segs)
    ends = [s[1] for s in segs]
    starts = [s[0] for s in segs]
    deltas = [((cmap[s[0]] - s[0]) & 0xFFFF) if s[0] != 0xFFFF else 1 for s in segs]
    sr = 2 ** (sc.bit_length() - 1) * 2
    f4 = struct.pack(">HHH", sc * 2, sr, (sr // 2).bit_length() - 1) + struct.pack(">H", sc * 2 - sr)
    body = f4 + struct.pack(">%dH" % sc, *ends) + b"\0\0" + struct.pack(">%dH" % sc, *starts) + \
        struct.pack(">%dH" % sc, *deltas) + struct.pack(">%dH" % sc, *([0] * sc))
    sub4 = struct.pack(">HHH", 4, 6 + len(body), 0) + body
    groups = []
    for c in sorted(cmap):
        if groups and groups[-1][1] == c - 1 and groups[-1][2] + (c - groups[-1][0]) == cmap[c]:
            groups[-1][1] = c
        else:
            groups.append([c, c, cmap[c]])
    sub12 = struct.pack(">HHIII", 12, 0, 16 + 12 * len(groups), 0, len(groups)) + \
        b"".join(struct.pack(">III", *g) for g in groups)
    cmap_t = struct.pack(">HH", 0, 2) + struct.pack(">HHI", 3, 1, 4 + 16) + \
        struct.pack(">HHI", 3, 10, 4 + 16 + len(sub4)) + sub4 + sub12
    # name
    names = {1: family, 2: style, 3: family + " " + style, 4: family + " " + style, 6: family.replace(" ", "") + "-" + style}
    recs, strs = [], bytearray()
    for nid, s in sorted(names.items()):
        b = s.encode("utf-16-be")
        recs.append(struct.pack(">HHHHHH", 3, 1, 0x409, nid, len(b), len(strs)))
        strs += b
    name = struct.pack(">HHH", 0, len(recs), 6 + 12 * len(recs)) + b"".join(recs) + bytes(strs)
    post = struct.pack(">IIhhIIIII", 0x00030000, 0, -descent // 2, upm // 20, 0, 0, 0, 0, 0)
    avg = int(sum(g[0] for g in glyphs) / max(1, n))
    first = min(codes) if codes else 0x20
    last = min(0xFFFF, max(cmap) if cmap else 0x7E)
    os2 = (struct.pack(">HhHHH", 4, avg, 400, 5, 0)
           + struct.pack(">10h", upm // 2, upm // 2, 0, upm // 7, upm // 2, upm // 2, 0, upm // 3, upm // 20, upm // 4)
           + struct.pack(">h", 0) + bytes(10) + bytes(16) + b"WAYF"
           + struct.pack(">HHH", 0x40, first, last)
           + struct.pack(">hhhHH", ascent, -descent, 0, ascent, descent)
           + struct.pack(">II", 1, 0)
           + struct.pack(">hhHHH", int(ascent * 0.55), int(ascent * 0.75), 0, 0x20, 1))
    tables = {b"OS/2": os2, b"cmap": cmap_t, b"glyf": bytes(glyf), b"head": head, b"hhea": hhea,
              b"hmtx": bytes(hmtx), b"loca": loca_b, b"maxp": maxp, b"name": name, b"post": post}
    tags = sorted(tables)
    nt = len(tags)
    es = (2 ** (nt.bit_length() - 1))
    out = struct.pack(">IHHHH", 0x00010000, nt, es * 16, es.bit_length() - 1, nt * 16 - es * 16)
    off = 12 + 16 * nt
    dirs, blobs = [], []
    for t in tags:
        b = tables[t]
        dirs.append(struct.pack(">4sIII", t, _checksum(b), off, len(b)))
        blobs.append(b + bytes(-len(b) % 4))
        off += len(blobs[-1])
    font = bytearray(out + b"".join(dirs) + b"".join(blobs))
    # head.checkSumAdjustment
    hoff = struct.unpack_from(">I", font, 12 + 16 * tags.index(b"head") + 8)[0]
    adj = (0xB1B0AFBA - _checksum(bytes(font))) & 0xFFFFFFFF
    struct.pack_into(">I", font, hoff + 8, adj)
    return bytes(font)


def convert(bffnt_bytes, log=print, family=FAMILY):
    f = Font(bffnt_bytes)
    t0 = time.time()
    rot, y0, score = find_layout(f)
    log("fonts: %s sheet data shifted %d GOBs, first row at y=%d (width mismatch %d px over 2 rows)" % (FONT_FILE, rot, y0, score))
    sheets = [f.sheet(s, rot) for s in range(f.nsheets)]
    if score > 2 * f.cpr:
        raise FormatError("font sheet layout not recognized (width mismatch %d)" % score)
    pitch_x = f.sw // f.cpr
    pitch_y = f.ch + 1
    per_sheet = f.cpr * f.cpc
    scale = 2048 / f.height  # font units per pixel; em = cell height
    upm = 2048
    asc = int(round(f.baseline * scale))
    desc = upm - asc
    glyphs = [(int(f.default_width[2] * scale), [])]  # .notdef (empty)
    cmap = {}
    index = {}
    for code, gi in sorted(f.cmap.items()):
        if gi in index:
            cmap[code] = index[gi]
            continue
        sheet, r = divmod(gi, per_sheet)
        if sheet >= len(sheets):
            continue
        row, col = divmod(r, f.cpr)
        cov = sheets[sheet]
        x0 = col * pitch_x
        cy = (y0 + row * pitch_y) % f.sh
        cell = bytearray(f.cw * f.ch)
        for yy in range(f.ch):
            sy = (cy + yy) % f.sh
            cell[yy * f.cw:(yy + 1) * f.cw] = cov[sy * f.sw + x0:sy * f.sw + x0 + f.cw]
        left, _gw, adv = f.widths.get(gi, f.default_width)
        contours = []
        polys = [simplify(p) for p in trace(cell, f.cw, f.ch)]
        for p in polys:
            if len(p) < 3 or abs(area(p)) < 0.3:
                continue
            pts = []
            for x, y in p:
                q = (int(round((x + left) * scale)), int(round((f.baseline - y) * scale)))
                if not pts or pts[-1] != q:
                    pts.append(q)
            if len(pts) >= 3:
                contours.append(pts)
        index[gi] = len(glyphs)
        glyphs.append((int(round(adv * scale)), contours))
        cmap[code] = index[gi]
    # TrueType: outer contours clockwise (y up). Our tracing is consistent; fix the sign once.
    big = max((c for _a, cs in glyphs for c in cs), key=lambda c: abs(area(c)), default=None)
    if big is not None and area(big) > 0:
        glyphs = [(a, [list(reversed(c)) for c in cs]) for a, cs in glyphs]
    data = write_ttf(glyphs, cmap, upm, asc, desc, family)
    log("fonts: %d glyphs traced in %.0fs" % (len(glyphs), time.time() - t0))
    return data, len(glyphs)


def build_ttf(romfs, fdir, log=print):
    import os
    if not romfs.exists(FONT_ARCHIVE):
        return None
    with open(romfs.path(FONT_ARCHIVE), "rb") as fh:
        arc = Sarc(maybe_yaz0(fh.read()))
    data, n = convert(arc.get(FONT_FILE), log)
    fn = "WayfarerGameFont.ttf"  # data contract: the same file name as JiNX's builder (companion_assets/fonts.cpp)
    with open(os.path.join(fdir, fn), "wb") as fh:
        fh.write(data)
    return {"file": fn, "family": FAMILY, "source": "%s:%s (bitmap, traced to outlines)" % (FONT_ARCHIVE, FONT_FILE),
            "glyphs": n}
