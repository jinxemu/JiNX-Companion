"""ASTC (2D, LDR) block decoder in pure Python, for the textures of newer games.

Written from the ASTC specification (Khronos Data Format Spec, "ASTC") and checked block for
block against the Arm astc-encoder reference decoder (Apache-2.0, whose tables astc_tables.py
carries). LDR only: the HDR endpoint modes and the 3D block sizes are not used by the
games' UI and map textures and decode to the error color (magenta).

decode_image(data, width, height, bw, bh, srgb=False) -> RGBA bytes, width x height.
Switch ASTC is block-linear (swizzled), so callers deswizzle the blocks first (bntx.py).
"""
from .astc_tables import COLOR_UNQUANT, WEIGHT_UNQUANT

ERROR = (255, 0, 255, 255)

# (levels, trits?, quints?, extra bits) per quant method, ascending
_LEVELS = [(2, 0, 0, 1), (3, 1, 0, 0), (4, 0, 0, 2), (5, 0, 1, 0), (6, 1, 0, 1), (8, 0, 0, 3),
           (10, 0, 1, 1), (12, 1, 0, 2), (16, 0, 0, 4), (20, 0, 1, 2), (24, 1, 0, 3),
           (32, 0, 0, 5), (40, 0, 1, 3), (48, 1, 0, 4), (64, 0, 0, 6), (80, 0, 1, 4),
           (96, 1, 0, 5), (128, 0, 0, 7), (160, 0, 1, 5), (192, 1, 0, 6), (256, 0, 0, 8)]
_LEVEL_INFO = {lv: (t, q, b) for lv, t, q, b in _LEVELS}
# (scale, divisor) of the bit count: bits = ceil(scale * count / (2 * divisor + 1))
_ISE_SIZE = {2: (1, 0), 3: (8, 2), 4: (2, 0), 5: (7, 1), 6: (13, 2), 8: (3, 0), 10: (10, 1),
             12: (18, 2), 16: (4, 0), 20: (13, 1), 24: (23, 2), 32: (5, 0), 40: (16, 1),
             48: (28, 2), 64: (6, 0), 80: (19, 1), 96: (33, 2), 128: (7, 0), 160: (22, 1),
             192: (38, 2), 256: (8, 0)}


def ise_bits(count, level):
    scale, div = _ISE_SIZE[level]
    d = (div << 1) + 1
    return (scale * count + d - 1) // d


def _trits(t):
    """Eight packed bits -> five trits."""
    if (t >> 2) & 7 == 7:
        c = (((t >> 5) & 7) << 2) | (t & 3)
        t4, t3 = 2, 2
    else:
        c = t & 0x1F
        if (t >> 5) & 3 == 3:
            t4, t3 = 2, (t >> 7) & 1
        else:
            t4, t3 = (t >> 7) & 1, (t >> 5) & 3
    if c & 3 == 3:
        t2, t1 = 2, (c >> 4) & 1
        t0 = (((c >> 3) & 1) << 1) | (((c >> 2) & 1) & (~(c >> 3) & 1))
    elif (c >> 2) & 3 == 3:
        t2, t1, t0 = 2, 2, c & 3
    else:
        t2, t1 = (c >> 4) & 1, (c >> 2) & 3
        t0 = (((c >> 1) & 1) << 1) | ((c & 1) & (~(c >> 1) & 1))
    return (t0, t1, t2, t3, t4)


def _quints(q):
    """Seven packed bits -> three quints."""
    if (q >> 1) & 3 == 3 and (q >> 5) & 3 == 0:
        n0 = ~q & 1
        return (4, 4, ((q & 1) << 2) | ((((q >> 4) & 1) & n0) << 1) | (((q >> 3) & 1) & n0))
    if (q >> 1) & 3 == 3:
        q2 = 4
        c = (((q >> 3) & 3) << 3) | (((~(q >> 5)) & 3) << 1) | (q & 1)
    else:
        q2 = (q >> 5) & 3
        c = q & 0x1F
    if c & 7 == 5:
        q1, q0 = 4, (c >> 3) & 3
    else:
        q1, q0 = (c >> 3) & 3, c & 7
    return (q0, q1, q2)


_TRIT_TAB = [_trits(i) for i in range(256)]
_QUINT_TAB = [_quints(i) for i in range(128)]


def decode_ise(bits, count, level):
    """The first `count` values of an integer sequence held in `bits` (an int, LSB first), as
    (trit or quint value << extra bits | extra bits), the index the unquantize tables use."""
    t, q, b = _LEVEL_INFO[level]
    nbits = ise_bits(count, level)
    bits &= (1 << nbits) - 1
    out = []
    pos = 0
    mask = (1 << b) - 1
    if t:
        while len(out) < count:
            n = min(5, count - len(out))
            ms = []
            packed = 0
            # fields in order: m0 T0-1 | m1 T2-3 | m2 T4 | m3 T5-6 | m4 T7
            for i, (tb, tw) in enumerate(((0, 2), (2, 2), (4, 1), (5, 2), (7, 1))):
                if i < n:
                    ms.append((bits >> pos) & mask)
                    pos += b
                    packed |= ((bits >> pos) & ((1 << tw) - 1)) << tb
                    pos += tw
            tr = _TRIT_TAB[packed]
            for i in range(n):
                out.append((tr[i] << b) | ms[i])
    elif q:
        while len(out) < count:
            n = min(3, count - len(out))
            ms = []
            packed = 0
            for i, (qb, qw) in enumerate(((0, 3), (3, 2), (5, 2))):
                if i < n:
                    ms.append((bits >> pos) & mask)
                    pos += b
                    packed |= ((bits >> pos) & ((1 << qw) - 1)) << qb
                    pos += qw
            qs = _QUINT_TAB[packed]
            for i in range(n):
                out.append((qs[i] << b) | ms[i])
    else:
        for i in range(count):
            out.append((bits >> (i * b)) & mask)
    return out


def _hash52(p):
    p &= 0xFFFFFFFF
    p ^= p >> 15
    p = (p * 0xEEDE0891) & 0xFFFFFFFF
    p ^= p >> 5
    p = (p + (p << 16)) & 0xFFFFFFFF
    p ^= p >> 7
    p ^= p >> 3
    p ^= (p << 6) & 0xFFFFFFFF
    p ^= p >> 17
    return p


def _select_partition(seed, x, y, count, small):
    if small:
        x <<= 1
        y <<= 1
    seed += (count - 1) * 1024
    r = _hash52(seed)
    s = [(r >> sh) & 0xF for sh in (0, 4, 8, 12, 16, 20, 24, 28, 18, 22, 26)]
    s.append(((r >> 30) | (r << 2)) & 0xF)
    s = [v * v for v in s]
    if seed & 1:
        sh1 = 4 if seed & 2 else 5
        sh2 = 6 if count == 3 else 5
    else:
        sh1 = 6 if count == 3 else 5
        sh2 = 4 if seed & 2 else 5
    sh3 = sh1 if seed & 0x10 else sh2
    s1, s2, s3, s4, s5, s6, s7, s8 = (s[0] >> sh1, s[1] >> sh2, s[2] >> sh1, s[3] >> sh2,
                                      s[4] >> sh1, s[5] >> sh2, s[6] >> sh1, s[7] >> sh2)
    s9, s10, s11, s12 = s[8] >> sh3, s[9] >> sh3, s[10] >> sh3, s[11] >> sh3
    a = (s1 * x + s2 * y + (r >> 14)) & 0x3F
    b = (s3 * x + s4 * y + (r >> 10)) & 0x3F
    c = (s5 * x + s6 * y + (r >> 6)) & 0x3F
    d = (s7 * x + s8 * y + (r >> 2)) & 0x3F
    del s9, s10, s11, s12  # only used by 3D blocks
    if count <= 3:
        d = 0
    if count <= 2:
        c = 0
    if count <= 1:
        b = 0
    if a >= b and a >= c and a >= d:
        return 0
    if b >= c and b >= d:
        return 1
    if c >= d:
        return 2
    return 3


_PART_CACHE = {}


def partitions(count, index, bw, bh):
    key = (count, index, bw, bh)
    p = _PART_CACHE.get(key)
    if p is None:
        small = bw * bh < 31
        p = [_select_partition(index, x, y, count, small) for y in range(bh) for x in range(bw)]
        _PART_CACHE[key] = p
    return p


_INFILL_CACHE = {}


def infill(bw, bh, wx, wy):
    """Per texel: (first weight index, w00, w01, w10, w11), weights in sixteenths."""
    key = (bw, bh, wx, wy)
    t = _INFILL_CACHE.get(key)
    if t is not None:
        return t
    ds = (1024 + bw // 2) // (bw - 1)
    dt = (1024 + bh // 2) // (bh - 1)
    t = []
    for y in range(bh):
        for x in range(bw):
            gs = (ds * x * (wx - 1) + 32) >> 6
            gt = (dt * y * (wy - 1) + 32) >> 6
            js, fs = gs >> 4, gs & 15
            jt, ft = gt >> 4, gt & 15
            v0 = js + jt * wx
            w11 = (fs * ft + 8) >> 4
            w10 = ft - w11
            w01 = fs - w11
            w00 = 16 - fs - ft + w11
            t.append((v0, w00, w01, w10, w11))
    _INFILL_CACHE[key] = t
    return t


def block_mode(m):
    """-> (weights x, weights y, dual plane, weight quant level) or None for a reserved mode."""
    base = (m >> 4) & 1
    h = (m >> 9) & 1
    d = (m >> 10) & 1
    a = (m >> 5) & 3
    if m & 3:
        base |= (m & 3) << 1
        b = (m >> 7) & 3
        lay = (m >> 2) & 3
        if lay == 0:
            wx, wy = b + 4, a + 2
        elif lay == 1:
            wx, wy = b + 8, a + 2
        elif lay == 2:
            wx, wy = a + 2, b + 8
        else:
            b &= 1
            if m & 0x100:
                wx, wy = b + 2, a + 2
            else:
                wx, wy = a + 2, b + 6
    else:
        base |= ((m >> 2) & 3) << 1
        if (m >> 2) & 3 == 0:
            return None
        b = (m >> 9) & 3
        lay = (m >> 7) & 3
        if lay == 0:
            wx, wy = 12, a + 2
        elif lay == 1:
            wx, wy = a + 2, 12
        elif lay == 2:
            wx, wy = a + 6, b + 6
            d = h = 0
        else:
            if a == 0:
                wx, wy = 6, 10
            elif a == 1:
                wx, wy = 10, 6
            else:
                return None
    qi = (base - 2) + 6 * h  # index into the weight quant levels (2..32)
    levels = (2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 24, 32)
    if qi < 0 or qi >= len(levels):
        return None
    return wx, wy, bool(d), levels[qi]


def _bit_transfer(delta, base):
    base = (base >> 1) | (delta & 0x80)
    delta = (delta >> 1) & 0x3F
    if delta & 0x20:
        delta -= 0x40
    return delta, base


def _uncontract(c):
    return ((c[0] + c[2]) >> 1, (c[1] + c[2]) >> 1, c[2], c[3])


def _clamp(c):
    return tuple(0 if v < 0 else 255 if v > 255 else v for v in c)


def _endpoints(fmt, v):
    """-> (low, high) RGBA 8-bit endpoints, or None for the HDR modes."""
    if fmt == 0:
        return (v[0], v[0], v[0], 255), (v[1], v[1], v[1], 255)
    if fmt == 1:
        l0 = (v[0] >> 2) | (v[1] & 0xC0)
        l1 = min(l0 + (v[1] & 0x3F), 255)
        return (l0, l0, l0, 255), (l1, l1, l1, 255)
    if fmt == 4:
        return (v[0], v[0], v[0], v[2]), (v[1], v[1], v[1], v[3])
    if fmt == 5:
        l0, l1, a0, a1 = v[0], v[1], v[2], v[3]
        l0 |= (l1 & 0x80) << 1
        a0 |= (a1 & 0x80) << 1
        l1 &= 0x7F
        a1 &= 0x7F
        if l1 & 0x40:
            l1 -= 0x80
        if a1 & 0x40:
            a1 -= 0x80
        l0 >>= 1
        l1 >>= 1
        a0 >>= 1
        a1 >>= 1
        l1 = min(max(l1 + l0, 0), 255)
        a1 = min(max(a1 + a0, 0), 255)
        return (l0, l0, l0, a0), (l1, l1, l1, a1)
    if fmt == 6:
        s = v[3]
        return ((v[0] * s) >> 8, (v[1] * s) >> 8, (v[2] * s) >> 8, 255), (v[0], v[1], v[2], 255)
    if fmt == 10:
        s = v[3]
        return ((v[0] * s) >> 8, (v[1] * s) >> 8, (v[2] * s) >> 8, v[4]), (v[0], v[1], v[2], v[5])
    if fmt in (8, 12):
        lo = [v[0], v[2], v[4], v[6] if fmt == 12 else 255]
        hi = [v[1], v[3], v[5], v[7] if fmt == 12 else 255]
        if lo[0] + lo[1] + lo[2] > hi[0] + hi[1] + hi[2]:
            lo, hi = _uncontract(hi), _uncontract(lo)
        return tuple(lo), tuple(hi)
    if fmt in (9, 13):
        base = [v[0], v[2], v[4], v[6] if fmt == 13 else 0]
        delta = [v[1], v[3], v[5], v[7] if fmt == 13 else 0]
        for i in range(4):
            delta[i], base[i] = _bit_transfer(delta[i], base[i])
        s = delta[0] + delta[1] + delta[2]
        hi = [base[i] + delta[i] for i in range(4)]
        lo = base
        if s < 0:
            lo, hi = _uncontract(hi), _uncontract(lo)
            lo, hi = list(lo), list(hi)
        if fmt == 9:
            lo[3] = hi[3] = 255
        return _clamp(lo), _clamp(hi)
    return None


def decode_block(block, bw, bh, srgb=False):
    """16 bytes -> list of bw*bh RGBA tuples (8-bit)."""
    n = bw * bh
    v = int.from_bytes(block, "little")
    mode = v & 0x7FF
    if mode & 0x1FF == 0x1FC:  # void extent
        if mode & 0x200:
            return [ERROR] * n
        c = tuple((v >> (64 + 16 * i)) & 0xFFFF for i in range(4))
        px = tuple(x >> 8 for x in c)
        return [px] * n
    bm = block_mode(mode)
    if bm is None:
        return [ERROR] * n
    wx, wy, dual, wlevel = bm
    if wx > bw or wy > bh:
        return [ERROR] * n
    wcount = wx * wy * (2 if dual else 1)
    wbits = ise_bits(wcount, wlevel)
    if wbits < 24 or wbits > 96:
        return [ERROR] * n
    nparts = ((v >> 11) & 3) + 1
    if dual and nparts == 4:
        return [ERROR] * n
    # the weights are stored bit-reversed from the end of the block
    wrev = _bitrev128(v)
    widx = decode_ise(wrev, wcount, wlevel)
    wtab = WEIGHT_UNQUANT[wlevel]
    below = 128 - wbits
    if nparts == 1:
        fmts = [(v >> 13) & 15]
        pindex = 0
        cstart = 17
        highsize = 0
    else:
        highsize = 3 * nparts - 4
        below -= highsize
        et = ((v >> 23) & 0x3F) | (((v >> below) & ((1 << highsize) - 1)) << 6)
        base = et & 3
        pindex = (v >> 13) & 0x3FF
        cstart = 29
        if base == 0:
            fmts = [(et >> 2) & 15] * nparts
            below += highsize
            highsize = 0
        else:
            base -= 1
            fmts = []
            bp = 2
            for i in range(nparts):
                fmts.append((((et >> bp) & 1) + base) << 2)
                bp += 1
            for i in range(nparts):
                fmts[i] |= (et >> bp) & 3
                bp += 2
    ncolor = sum(((f >> 2) + 1) * 2 for f in fmts)
    if ncolor > 18:
        return [ERROR] * n
    cbits = (115 - 4 if nparts == 1 else 113 - 4 - 10) - wbits - highsize
    if dual:
        cbits -= 2
    if cbits < 0:
        cbits = 0
    level = 0
    for lv in (256, 192, 160, 128, 96, 80, 64, 48, 40, 32, 24, 20, 16, 12, 10, 8, 6):
        if ise_bits(ncolor, lv) <= cbits:
            level = lv
            break
    if not level:
        return [ERROR] * n
    cvals = decode_ise(v >> cstart, ncolor, level)
    ctab = COLOR_UNQUANT[level]
    cvals = [ctab[i] for i in cvals]
    plane2 = (v >> (below - 2)) & 3 if dual else -1
    eps = []
    k = 0
    for f in fmts:
        cnt = ((f >> 2) + 1) * 2
        e = _endpoints(f, cvals[k:k + cnt])
        k += cnt
        if e is None:
            e = ((255, 0, 255, 255), (255, 0, 255, 255))
        lo, hi = e
        if srgb:
            lo = tuple(((c << 8) | 0x80) if i < 3 else c * 257 for i, c in enumerate(lo))
            hi = tuple(((c << 8) | 0x80) if i < 3 else c * 257 for i, c in enumerate(hi))
        else:
            lo = tuple(c * 257 for c in lo)
            hi = tuple(c * 257 for c in hi)
        eps.append((lo, hi))
    # unquantized weights, then infill to texels
    if dual:
        w1 = [wtab[widx[2 * i]] for i in range(wx * wy)]
        w2 = [wtab[widx[2 * i + 1]] for i in range(wx * wy)]
    else:
        w1 = [wtab[i] for i in widx]
        w2 = None
    inf = infill(bw, bh, wx, wy)
    part = partitions(nparts, pindex, bw, bh) if nparts > 1 else None
    out = []
    for t in range(n):
        i0, a, b, c, d = inf[t]
        wt = (w1[i0] * a + w1[min(i0 + 1, len(w1) - 1)] * b + w1[min(i0 + wx, len(w1) - 1)] * c +
              w1[min(i0 + wx + 1, len(w1) - 1)] * d + 8) >> 4
        if dual:
            w2t = (w2[i0] * a + w2[min(i0 + 1, len(w2) - 1)] * b + w2[min(i0 + wx, len(w2) - 1)] * c +
                   w2[min(i0 + wx + 1, len(w2) - 1)] * d + 8) >> 4
        lo, hi = eps[part[t] if part else 0]
        px = []
        for ch in range(4):
            w = w2t if (dual and ch == plane2) else wt
            px.append(((lo[ch] * (64 - w) + hi[ch] * w + 32) >> 6) >> 8)
        out.append(tuple(px))
    return out


def _bitrev128(v):
    r = 0
    for i in range(16):
        byte = (v >> (8 * i)) & 0xFF
        r |= int(format(byte, "08b")[::-1], 2) << (8 * (15 - i))
    return r


def decode_blocks(data, blocks_x, blocks_y, bw, bh, srgb=False):
    """Linear (not swizzled) blocks -> RGBA of blocks_x * bw by blocks_y * bh."""
    w = blocks_x * bw
    out = bytearray(w * blocks_y * bh * 4)
    cache = {}
    for by in range(blocks_y):
        for bx in range(blocks_x):
            off = (by * blocks_x + bx) * 16
            blk = bytes(data[off:off + 16])
            px = cache.get(blk)
            if px is None:
                px = decode_block(blk, bw, bh, srgb)
                if len(cache) < 4096:
                    cache[blk] = px
            for y in range(bh):
                row = ((by * bh + y) * w + bx * bw) * 4
                for x in range(bw):
                    out[row + 4 * x:row + 4 * x + 4] = bytes(px[y * bw + x])
    return bytes(out)


def decode_image(data, width, height, bw, bh, srgb=False):
    bx = (width + bw - 1) // bw
    by = (height + bh - 1) // bh
    full = decode_blocks(data, bx, by, bw, bh, srgb)
    if bx * bw == width and by * bh == height:
        return full
    out = bytearray()
    fw = bx * bw
    for y in range(height):
        out += full[y * fw * 4:(y * fw + width) * 4]
    return bytes(out)

