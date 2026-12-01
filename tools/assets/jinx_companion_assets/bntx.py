"""BNTX textures: header parsing, Tegra X1 block-linear deswizzle, and decoding
of the pixel formats the game's UI and map use, to RGBA8.

Python standard library only.
"""
import struct

from .formats import FormatError
from . import astc, bcn

# BNTX format codes: high byte = layout, low byte = component type
# (1 unorm, 2 snorm, 5 float, 6 srgb).
FMT_NAMES = {
    0x02: "R8", 0x07: "R5G6B5", 0x09: "R8G8", 0x0B: "R8G8B8A8", 0x0C: "B8G8R8A8",
    0x0E: "R10G10B10A2", 0x1A: "BC1", 0x1B: "BC2", 0x1C: "BC3", 0x1D: "BC4", 0x1E: "BC5",
    0x1F: "BC6H", 0x20: "BC7",
}
# ASTC: format code -> block width x height (16 bytes per block). The layout field is the
# NN texture format list; the 2D LDR decoder is astc.py.
ASTC_DIMS = {0x2D: (4, 4), 0x2E: (5, 4), 0x2F: (5, 5), 0x30: (6, 5), 0x31: (6, 6), 0x32: (8, 5),
             0x33: (8, 6), 0x34: (8, 8), 0x35: (10, 5), 0x36: (10, 6), 0x37: (10, 8),
             0x38: (10, 10), 0x39: (12, 10), 0x3A: (12, 12)}
for _k, (_bw, _bh) in ASTC_DIMS.items():
    FMT_NAMES[_k] = "ASTC%dx%d" % (_bw, _bh)
BLOCK = {0x1A: 8, 0x1B: 16, 0x1C: 16, 0x1D: 8, 0x1E: 16, 0x1F: 16, 0x20: 16}
PLAIN_BPP = {0x02: 1, 0x07: 2, 0x09: 2, 0x0B: 4, 0x0C: 4, 0x0E: 4}


class Texture:
    __slots__ = ("name", "width", "height", "fmt", "mips", "block_height_log2",
                 "tile_mode", "comp_sel", "data", "image_size", "depth", "array_length", "dim")

    @property
    def fmt_name(self):
        return FMT_NAMES.get(self.fmt >> 8, "0x%04x" % self.fmt) + {1: "", 2: "_SNORM", 5: "_FLOAT", 6: "_SRGB"}.get(self.fmt & 0xFF, "_%d" % (self.fmt & 0xFF))

    def rgba(self, mip=0, layer=0):
        """Mip `mip` (and array layer `layer`) as (w, h, RGBA8 bytes)."""
        return decode(self, mip, layer)


def _str(d, off, e):
    """BNTX string: u16 length then chars."""
    n = struct.unpack_from(e + "H", d, off)[0]
    return d[off + 2:off + 2 + n].decode("utf-8", "replace")


def parse(data):
    """Returns the list of Textures in a BNTX file (data may start elsewhere:
    pass the bytes starting at 'BNTX')."""
    if data[:4] != b"BNTX":
        raise FormatError("not BNTX")
    e = "<" if data[0xC:0xE] == b"\xff\xfe" else ">"
    if data[0x20:0x24] != b"NX  ":
        raise FormatError("BNTX without NX header")
    count = struct.unpack_from(e + "I", data, 0x24)[0]
    info_arr = struct.unpack_from(e + "Q", data, 0x28)[0]
    out = []
    for i in range(count):
        p = struct.unpack_from(e + "Q", data, info_arr + 8 * i)[0]
        if data[p:p + 4] != b"BRTI":
            raise FormatError("BRTI expected")
        (flags, dim, tile_mode, swizzle, mips, samples, fmt, access, w, h, depth, arr,
         layout, layout2) = struct.unpack_from(e + "BBHHHH2xIIiiiIII", data, p + 0x10)
        q = p + 0x10 + 0x2C + 20
        image_size, align, comp_sel, ttype = struct.unpack_from(e + "IIIB", data, q)
        q += 16
        name_addr, parent_addr, ptrs_addr = struct.unpack_from(e + "QQQ", data, q)
        t = Texture()
        t.name = _str(data, name_addr, e)
        t.width, t.height, t.fmt = w, h, fmt
        t.mips = list(struct.unpack_from(e + "%dQ" % mips, data, ptrs_addr))
        t.block_height_log2 = layout & 7
        t.tile_mode = tile_mode
        t.comp_sel = comp_sel
        t.image_size = image_size
        t.depth = depth
        t.array_length = arr
        t.dim = dim
        t.data = data
        out.append(t)
    return out


def find_bntx(data):
    """Textures of the first BNTX embedded anywhere in data (BFRES, SARC member...)."""
    i = data.find(b"BNTX")
    while i >= 0:
        if data[i + 0x20:i + 0x24] == b"NX  ":
            return parse(data[i:])
        i = data.find(b"BNTX", i + 4)
    raise FormatError("no BNTX inside")


def _div_up(a, b):
    return (a + b - 1) // b


def _round_up(a, b):
    return _div_up(a, b) * b


def deswizzle(width_units, height_units, bpu, block_height, src, src_off=0):
    """Block-linear (GOB 64 B x 8 rows) to linear. Units are pixels or 4x4 blocks;
    bpu = bytes per unit. Returns linear bytes (rows of width_units*bpu)."""
    pitch = width_units * bpu
    gobs_x = _div_up(pitch, 64)
    out = bytearray(pitch * height_units)
    gob_rows = 8 * block_height
    # Each 16-byte column piece of a row is contiguous in both layouts.
    # Precompute the in-GOB offset of each (row%8, xbyte//16) piece.
    piece = [[((xb % 64) // 32) * 256 + (r // 2) * 64 + ((xb % 32) // 16) * 32 + (r % 2) * 16
              for xb in range(0, 64, 16)] for r in range(8)]
    full16 = pitch // 16 * 16
    for y in range(height_units):
        row_base = src_off + (y // gob_rows) * 512 * block_height * gobs_x + ((y % gob_rows) // 8) * 512
        prow = piece[y % 8]
        o = y * pitch
        for xb in range(0, full16, 16):
            s = row_base + (xb // 64) * 512 * block_height + prow[(xb % 64) // 16]
            out[o + xb:o + xb + 16] = src[s:s + 16]
        for xb in range(full16, pitch):
            s = row_base + (xb // 64) * 512 * block_height + prow[(xb % 64) // 16] + (xb % 16)
            out[o + xb] = src[s]
    return bytes(out)


def _mip_block_height(bh_log2, height_units):
    """The block height shrinks for small mips (as the GPU does)."""
    bh = 1 << bh_log2
    while bh > 1 and height_units <= (bh // 2) * 8:
        bh //= 2
    return bh


def raw_mip(tex, mip=0, layer=0):
    """(w, h, unit width, unit height, bytes per unit, linear bytes) of one mip."""
    kind = tex.fmt >> 8
    w = max(1, tex.width >> mip)
    h = max(1, tex.height >> mip)
    if kind in BLOCK:
        uw, uh, bpu = _div_up(w, 4), _div_up(h, 4), BLOCK[kind]
    elif kind in ASTC_DIMS:
        uw, uh, bpu = _div_up(w, ASTC_DIMS[kind][0]), _div_up(h, ASTC_DIMS[kind][1]), 16
    elif kind in PLAIN_BPP:
        uw, uh, bpu = w, h, PLAIN_BPP[kind]
    else:
        raise FormatError("texture format %s not supported" % tex.fmt_name)
    if tex.tile_mode == 1:  # linear (pitch)
        start = tex.mips[mip] + layer * (tex.image_size // max(1, tex.array_length))
        pitch = _round_up(uw * bpu, 32)
        lin = b"".join(tex.data[start + y * pitch:start + y * pitch + uw * bpu] for y in range(uh))
        return w, h, uw, uh, bpu, lin
    bh = (1 << tex.block_height_log2) if mip == 0 else _mip_block_height(tex.block_height_log2, uh)
    start = tex.mips[mip]
    if layer:
        start = tex.mips[0] + layer * (tex.image_size // max(1, tex.array_length)) + (tex.mips[mip] - tex.mips[0])
    return w, h, uw, uh, bpu, deswizzle(uw, uh, bpu, bh, tex.data, start)


def decode(tex, mip=0, layer=0):
    w, h, uw, uh, bpu, lin = raw_mip(tex, mip, layer)
    kind = tex.fmt >> 8
    srgb = (tex.fmt & 0xFF) == 6
    if kind in BLOCK:
        fn = {0x1A: bcn.bc1, 0x1B: bcn.bc2, 0x1C: bcn.bc3, 0x1D: bcn.bc4, 0x1E: bcn.bc5, 0x20: bcn.bc7}.get(kind)
        if fn is None:
            raise FormatError("texture format %s not supported" % tex.fmt_name)
        snorm = (tex.fmt & 0xFF) == 2
        rgba = fn(lin, uw, uh, snorm) if kind in (0x1D, 0x1E) else fn(lin, uw, uh)
        full_w, full_h = uw * 4, uh * 4
        if (full_w, full_h) != (w, h):
            rgba = crop(rgba, full_w, w, h)
    elif kind in ASTC_DIMS:
        rgba = astc.decode_image(lin, w, h, ASTC_DIMS[kind][0], ASTC_DIMS[kind][1], srgb)
    else:
        rgba = plain_to_rgba(kind, lin, w, h)
    rgba = apply_comp_sel(rgba, tex.comp_sel)
    # sRGB data is stored as sRGB already: the bytes stay as they are.
    return w, h, rgba


def crop(rgba, full_w, w, h):
    rs = full_w * 4
    return b"".join(rgba[y * rs:y * rs + w * 4] for y in range(h))


def plain_to_rgba(kind, lin, w, h):
    n = w * h
    if kind == 0x0B:
        return bytes(lin[:n * 4])
    if kind == 0x0C:
        out = bytearray(lin[:n * 4])
        out[0::4], out[2::4] = lin[2:n * 4:4], lin[0:n * 4:4]
        return bytes(out)
    if kind == 0x02:
        out = bytearray(n * 4)
        r = lin[:n]
        out[0::4] = r
        out[1::4] = bytes(n)
        out[2::4] = bytes(n)
        out[3::4] = b"\xff" * n
        return bytes(out)
    if kind == 0x09:
        out = bytearray(n * 4)
        out[0::4] = lin[0:2 * n:2]
        out[1::4] = lin[1:2 * n:2]
        out[3::4] = b"\xff" * n
        return bytes(out)
    if kind == 0x07:
        out = bytearray(n * 4)
        for i in range(n):
            v = lin[2 * i] | lin[2 * i + 1] << 8
            r, g, b = v >> 11, (v >> 5) & 63, v & 31
            out[4 * i:4 * i + 4] = bytes(((r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2), 255))
        return bytes(out)
    raise FormatError("plain format 0x%02x not supported" % kind)


# Channel sources in comp_sel: 0 zero, 1 one, 2 R, 3 G, 4 B, 5 A. The low byte holds the source
# of R, then G, B, A (identity = 0x05040302, as the game's textures carry it).
def apply_comp_sel(rgba, comp_sel):
    sel = [(comp_sel >> (8 * i)) & 0xFF for i in range(4)]  # targets R, G, B, A
    if sel == [2, 3, 4, 5] or comp_sel == 0:
        return rgba
    n = len(rgba) // 4
    src = [rgba[0::4], rgba[1::4], rgba[2::4], rgba[3::4]]
    out = bytearray(len(rgba))
    for ch, s in enumerate(sel):
        if s == 0:
            out[ch::4] = bytes(n)
        elif s == 1:
            out[ch::4] = b"\xff" * n
        elif 2 <= s <= 5:
            out[ch::4] = src[s - 2]
        else:
            out[ch::4] = src[ch]
    return bytes(out)
