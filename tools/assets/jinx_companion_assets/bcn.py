"""Block-compressed texture decoders (BC1 to BC5, BC7) to RGBA8, pure Python.

Each decoder takes linear block data (rows of blocks), the width and height in
blocks, and returns RGBA8 bytes of (bw*4) x (bh*4) pixels.
"""
import struct


def _out_put(out, stride, bx, by, px):
    """Writes 16 RGBA pixels (a 64-byte bytes object, row-major 4x4) into out."""
    base = by * 4 * stride + bx * 16
    out[base:base + 16] = px[0:16]
    out[base + stride:base + stride + 16] = px[16:32]
    out[base + 2 * stride:base + 2 * stride + 16] = px[32:48]
    out[base + 3 * stride:base + 3 * stride + 16] = px[48:64]


def _565(c):
    r, g, b = c >> 11, (c >> 5) & 63, c & 31
    return (r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)


def _color_palette(c0, c1, four):
    r0, g0, b0 = _565(c0)
    r1, g1, b1 = _565(c1)
    if four:
        return (bytes((r0, g0, b0, 255)), bytes((r1, g1, b1, 255)),
                bytes(((2 * r0 + r1) // 3, (2 * g0 + g1) // 3, (2 * b0 + b1) // 3, 255)),
                bytes(((r0 + 2 * r1) // 3, (g0 + 2 * g1) // 3, (b0 + 2 * b1) // 3, 255)))
    return (bytes((r0, g0, b0, 255)), bytes((r1, g1, b1, 255)),
            bytes(((r0 + r1) // 2, (g0 + g1) // 2, (b0 + b1) // 2, 255)), bytes(4))


def _color_block(data, off, force_four, cache):
    key = data[off:off + 8]
    px = cache.get(key)
    if px is None:
        c0, c1, bits = struct.unpack_from("<HHI", data, off)
        pal = _color_palette(c0, c1, force_four or c0 > c1)
        px = b"".join(pal[(bits >> (2 * i)) & 3] for i in range(16))
        if len(cache) < 65536:
            cache[key] = px
    return px


def bc1(data, bw, bh):
    stride = bw * 16
    out = bytearray(stride * bh * 4)
    cache = {}
    off = 0
    for by in range(bh):
        for bx in range(bw):
            _out_put(out, stride, bx, by, _color_block(data, off, False, cache))
            off += 8
    return bytes(out)


def _alpha_values(a0, a1):
    if a0 > a1:
        return [a0, a1] + [((7 - i) * a0 + i * a1) // 7 for i in range(1, 7)]
    return [a0, a1] + [((5 - i) * a0 + i * a1) // 5 for i in range(1, 5)] + [0, 255]


def _alpha_block(data, off, cache):
    key = data[off:off + 8]
    v = cache.get(key)
    if v is None:
        a0, a1 = data[off], data[off + 1]
        bits = int.from_bytes(data[off + 2:off + 8], "little")
        pal = _alpha_values(a0, a1)
        v = bytes(pal[(bits >> (3 * i)) & 7] for i in range(16))
        if len(cache) < 65536:
            cache[key] = v
    return v


def bc3(data, bw, bh):
    stride = bw * 16
    out = bytearray(stride * bh * 4)
    ccache, acache = {}, {}
    off = 0
    for by in range(bh):
        for bx in range(bw):
            a = _alpha_block(data, off, acache)
            px = bytearray(_color_block(data, off + 8, True, ccache))
            px[3::4] = a
            _out_put(out, stride, bx, by, px)
            off += 16
    return bytes(out)


def bc2(data, bw, bh):
    stride = bw * 16
    out = bytearray(stride * bh * 4)
    ccache = {}
    off = 0
    for by in range(bh):
        for bx in range(bw):
            bits = int.from_bytes(data[off:off + 8], "little")
            px = bytearray(_color_block(data, off + 8, True, ccache))
            px[3::4] = bytes(((bits >> (4 * i)) & 15) * 17 for i in range(16))
            _out_put(out, stride, bx, by, px)
            off += 16
    return bytes(out)


def _snorm_alpha_block(data, off):
    a0 = data[off] - 256 if data[off] > 127 else data[off]
    a1 = data[off + 1] - 256 if data[off + 1] > 127 else data[off + 1]
    a0, a1 = max(a0, -127), max(a1, -127)
    if a0 > a1:
        pal = [a0, a1] + [((7 - i) * a0 + i * a1) / 7 for i in range(1, 7)]
    else:
        pal = [a0, a1] + [((5 - i) * a0 + i * a1) / 5 for i in range(1, 5)] + [-127, 127]
    pal = [int(round((p + 127) * 255 / 254)) for p in pal]
    bits = int.from_bytes(data[off + 2:off + 8], "little")
    return bytes(pal[(bits >> (3 * i)) & 7] for i in range(16))


def bc4(data, bw, bh, snorm=False):
    """One channel, written to R, G and B (alpha 255): a grey image."""
    stride = bw * 16
    out = bytearray(stride * bh * 4)
    cache = {}
    off = 0
    ff = b"\xff" * 16
    for by in range(bh):
        for bx in range(bw):
            v = _snorm_alpha_block(data, off) if snorm else _alpha_block(data, off, cache)
            px = bytearray(64)
            px[0::4] = v
            px[1::4] = v
            px[2::4] = v
            px[3::4] = ff
            _out_put(out, stride, bx, by, px)
            off += 8
    return bytes(out)


def bc5(data, bw, bh, snorm=False):
    """Two channels to R and G; B 0, alpha 255."""
    stride = bw * 16
    out = bytearray(stride * bh * 4)
    cache = {}
    off = 0
    ff = b"\xff" * 16
    for by in range(bh):
        for bx in range(bw):
            if snorm:
                r, g = _snorm_alpha_block(data, off), _snorm_alpha_block(data, off + 8)
            else:
                r, g = _alpha_block(data, off, cache), _alpha_block(data, off + 8, cache)
            px = bytearray(64)
            px[0::4] = r
            px[1::4] = g
            px[3::4] = ff
            _out_put(out, stride, bx, by, px)
            off += 16
    return bytes(out)


# ---------------------------------------------------------------------------
# BC7 (tables from the BC7 format specification)

from .bc7tables import P2 as _P2S, P3 as _P3S, A2 as _A2, A3A as _A3a, A3B as _A3b

_W2 = [0, 21, 43, 64]
_W3 = [0, 9, 18, 27, 37, 46, 55, 64]
_W4 = [0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64]
_W = {2: _W2, 3: _W3, 4: _W4}

# mode: (subsets, partition bits, rotation bits, index-select bit, color bits, alpha bits,
#        endpoint p-bits, shared p-bits, index bits, second index bits)
_MODES = [
    (3, 4, 0, 0, 4, 0, 1, 0, 3, 0),
    (2, 6, 0, 0, 6, 0, 0, 1, 3, 0),
    (3, 6, 0, 0, 5, 0, 0, 0, 2, 0),
    (2, 6, 0, 0, 7, 0, 1, 0, 2, 0),
    (1, 0, 2, 1, 5, 6, 0, 0, 2, 3),
    (1, 0, 2, 0, 7, 8, 0, 0, 2, 2),
    (1, 0, 0, 0, 7, 7, 1, 0, 4, 0),
    (2, 6, 0, 0, 5, 5, 1, 0, 2, 0),
]


def _interp(a, b, w):
    return (a * (64 - w) + b * w + 32) >> 6


def bc7_block(blk):
    """One 16-byte BC7 block to 64 bytes of RGBA."""
    v = int.from_bytes(blk, "little")
    mode = 0
    while mode < 8 and not (v >> mode) & 1:
        mode += 1
    if mode == 8:
        return bytes(64)
    ns, pb, rb, isb, cb, ab, epb, spb, ib, ib2 = _MODES[mode]
    pos = mode + 1

    def take(n):
        nonlocal pos
        r = (v >> pos) & ((1 << n) - 1)
        pos += n
        return r
    part = take(pb)
    rot = take(rb)
    isel = take(isb)
    ne = ns * 2
    ep = [[0, 0, 0, 255] for _ in range(ne)]
    for c in range(3):
        for i in range(ne):
            ep[i][c] = take(cb)
    if ab:
        for i in range(ne):
            ep[i][3] = take(ab)
    bits_c, bits_a = cb, ab
    if epb:
        for i in range(ne):
            p = take(1)
            for c in range(3):
                ep[i][c] = ep[i][c] << 1 | p
            if ab:
                ep[i][3] = ep[i][3] << 1 | p
        bits_c += 1
        if ab:
            bits_a += 1
    if spb:
        for s in range(ns):
            p = take(1)
            for i in (2 * s, 2 * s + 1):
                for c in range(3):
                    ep[i][c] = ep[i][c] << 1 | p
        bits_c += 1
    for i in range(ne):
        for c in range(3):
            x = ep[i][c] << (8 - bits_c)
            ep[i][c] = x | (x >> bits_c)
        if ab:
            x = ep[i][3] << (8 - bits_a)
            ep[i][3] = x | (x >> bits_a)
    # Subset of each pixel and anchor indexes.
    if ns == 1:
        sub = [0] * 16
        anchors = {0}
    elif ns == 2:
        sub = [int(ch) for ch in _P2S[part]]
        anchors = {0, _A2[part]}
    else:
        sub = [int(ch) for ch in _P3S[part]]
        anchors = {0, _A3a[part], _A3b[part]}
    idx = []
    for i in range(16):
        n = ib - 1 if i in anchors else ib
        idx.append(take(n))
    idx2 = None
    if ib2:
        idx2 = []
        for i in range(16):
            n = ib2 - 1 if i == 0 else ib2
            idx2.append(take(n))
    out = bytearray(64)
    for i in range(16):
        s = sub[i]
        e0, e1 = ep[2 * s], ep[2 * s + 1]
        if idx2 is None:
            w = _W[ib][idx[i]]
            px = [_interp(e0[c], e1[c], w) for c in range(4)]
        else:
            ci, ai, cbits, abits = (idx2[i], idx[i], ib2, ib) if isel else (idx[i], idx2[i], ib, ib2)
            wc, wa = _W[cbits][ci], _W[abits][ai]
            px = [_interp(e0[0], e1[0], wc), _interp(e0[1], e1[1], wc), _interp(e0[2], e1[2], wc),
                  _interp(e0[3], e1[3], wa)]
        if rot:
            px[3], px[rot - 1] = px[rot - 1], px[3]
        out[4 * i:4 * i + 4] = bytes(px)
    return bytes(out)


def bc7(data, bw, bh):
    stride = bw * 16
    out = bytearray(stride * bh * 4)
    cache = {}
    off = 0
    for by in range(bh):
        for bx in range(bw):
            blk = data[off:off + 16]
            px = cache.get(blk)
            if px is None:
                px = bc7_block(blk)
                if len(cache) < 65536:
                    cache[blk] = px
            _out_put(out, stride, bx, by, px)
            off += 16
    return bytes(out)
