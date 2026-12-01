"""RGBA8 images in plain bytes, PNG read/write, and the few operations the
builder needs (crop, paste, 2x downscale, resize). Standard library only.

An image is (w, h, data) with data = w*h*4 bytes, rows top to bottom.
"""
import struct
import zlib


class Image:
    __slots__ = ("w", "h", "data")

    def __init__(self, w, h, data=None):
        self.w, self.h = w, h
        self.data = bytearray(data) if data is not None else bytearray(w * h * 4)
        if len(self.data) != w * h * 4:
            raise ValueError("image size mismatch")

    def row(self, y):
        s = self.w * 4
        return self.data[y * s:(y + 1) * s]

    def crop(self, x, y, w, h):
        out = Image(w, h)
        s, d = self.w * 4, w * 4
        for r in range(h):
            out.data[r * d:(r + 1) * d] = self.data[(y + r) * s + x * 4:(y + r) * s + (x + w) * 4]
        return out

    def paste(self, img, x, y):
        """Copies img at (x, y), clipped to this image (no blending)."""
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.w, x + img.w), min(self.h, y + img.h)
        if x0 >= x1 or y0 >= y1:
            return
        s, d = self.w * 4, img.w * 4
        for yy in range(y0, y1):
            sy = yy - y
            self.data[yy * s + x0 * 4:yy * s + x1 * 4] = img.data[sy * d + (x0 - x) * 4:sy * d + (x1 - x) * 4]

    def pixel(self, x, y):
        i = (y * self.w + x) * 4
        return tuple(self.data[i:i + 4])

    def is_blank(self):
        """True when every pixel is fully transparent."""
        return not any(self.data[3::4])

    def flip_v(self):
        s = self.w * 4
        rows = [self.data[y * s:(y + 1) * s] for y in range(self.h)]
        return Image(self.w, self.h, b"".join(reversed(rows)))


_M_FE = {}


def _mask(nbytes):
    m = _M_FE.get(nbytes)
    if m is None:
        m = int.from_bytes(b"\xfe" * nbytes, "little")
        _M_FE[nbytes] = m
    return m


def _avg_floor(a, b, n):
    return (a & b) + (((a ^ b) & _mask(n)) >> 1)


def _avg_ceil(a, b, n):
    return (a | b) - (((a ^ b) & _mask(n)) >> 1)


def half(img):
    """2x box downscale (odd sizes lose the last row/column). Per-byte averages are
    done on whole rows as big integers, which keeps this fast in pure Python."""
    w2, h2 = img.w // 2, img.h // 2
    out = bytearray(w2 * h2 * 4)
    s = img.w * 4
    n = w2 * 4
    src = img.data
    for y in range(h2):
        r0 = memoryview(src[2 * y * s:2 * y * s + w2 * 8]).cast("I")
        r1 = memoryview(src[(2 * y + 1) * s:(2 * y + 1) * s + w2 * 8]).cast("I")
        a = _avg_floor(int.from_bytes(r0[0::2].tobytes(), "little"), int.from_bytes(r0[1::2].tobytes(), "little"), n)
        b = _avg_floor(int.from_bytes(r1[0::2].tobytes(), "little"), int.from_bytes(r1[1::2].tobytes(), "little"), n)
        out[y * n:(y + 1) * n] = _avg_ceil(a, b, n).to_bytes(n, "little")
    return Image(w2, h2, out)


def premultiplied_half(img):
    """2x downscale that weighs color by alpha (no dark fringes at transparent edges)."""
    w2, h2 = img.w // 2, img.h // 2
    out = bytearray(w2 * h2 * 4)
    d = img.data
    s = img.w * 4
    for y in range(h2):
        for x in range(w2):
            i0 = 2 * y * s + 8 * x
            px = (d[i0:i0 + 8], d[i0 + s:i0 + s + 8])
            at = 0
            r = g = b = 0
            for row in px:
                for k in (0, 4):
                    a = row[k + 3]
                    at += a
                    r += row[k] * a
                    g += row[k + 1] * a
                    b += row[k + 2] * a
            o = (y * w2 + x) * 4
            if at:
                out[o:o + 4] = bytes(((r + at // 2) // at, (g + at // 2) // at, (b + at // 2) // at, (at + 2) // 4))
    return Image(w2, h2, out)


def resize(img, w, h):
    """Area-average resize (downscale) with alpha weighting; nearest when upscaling."""
    if (w, h) == (img.w, img.h):
        return Image(w, h, img.data)
    while img.w >= 2 * w and img.h >= 2 * h and img.w % 2 == 0 and img.h % 2 == 0:
        img = premultiplied_half(img)
    if (w, h) == (img.w, img.h):
        return img
    out = bytearray(w * h * 4)
    d, sw = img.data, img.w
    fx, fy = img.w / w, img.h / h
    for y in range(h):
        y0, y1 = y * fy, (y + 1) * fy
        for x in range(w):
            x0, x1 = x * fx, (x + 1) * fx
            at = r = g = b = 0.0
            area = 0.0
            yy = int(y0)
            while yy < y1 and yy < img.h:
                wy = min(y1, yy + 1) - max(y0, yy)
                xx = int(x0)
                while xx < x1 and xx < img.w:
                    wgt = wy * (min(x1, xx + 1) - max(x0, xx))
                    i = (yy * sw + xx) * 4
                    a = d[i + 3] * wgt
                    at += a
                    r += d[i] * a
                    g += d[i + 1] * a
                    b += d[i + 2] * a
                    area += wgt
                    xx += 1
                yy += 1
            o = (y * w + x) * 4
            if at > 0:
                out[o:o + 4] = bytes((min(255, int(r / at + 0.5)), min(255, int(g / at + 0.5)),
                                      min(255, int(b / at + 0.5)), min(255, int(at / area + 0.5))))
    return Image(w, h, out)


# ---------------------------------------------------------------------------
# PNG

def _chunk(t, d):
    return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)


def png_bytes(img, level=6, alpha=True):
    s = img.w * 4
    if alpha:
        raw = b"".join(b"\0" + bytes(img.data[y * s:(y + 1) * s]) for y in range(img.h))
        ctype = 6
    else:
        rows = []
        for y in range(img.h):
            mv = memoryview(img.data[y * s:(y + 1) * s])
            row = bytearray(img.w * 3)
            row[0::3], row[1::3], row[2::3] = mv[0::4], mv[1::4], mv[2::4]
            rows.append(b"\0" + bytes(row))
        raw = b"".join(rows)
        ctype = 2
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", struct.pack(">IIBBBBB", img.w, img.h, 8, ctype, 0, 0, 0))
            + _chunk(b"IDAT", zlib.compress(raw, level)) + _chunk(b"IEND", b""))


def write_png(path, img, level=6, alpha=None):
    """Writes atomically (temp file + rename). alpha=None: RGBA only if any pixel is not opaque."""
    import os
    if alpha is None:
        alpha = img.data[3::4] != b"\xff" * (img.w * img.h)
    data = png_bytes(img, level, alpha)
    tmp = path + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)


def read_png(data):
    """Reads 8-bit RGB/RGBA/grey/grey+alpha PNGs (non-interlaced) to an Image."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not PNG")
    p = 8
    idat = bytearray()
    w = h = ctype = None
    while p < len(data):
        n = struct.unpack_from(">I", data, p)[0]
        t = data[p + 4:p + 8]
        body = data[p + 8:p + 8 + n]
        if zlib.crc32(t + body) & 0xFFFFFFFF != struct.unpack_from(">I", data, p + 8 + n)[0]:
            raise ValueError("PNG CRC error in %r" % t)
        if t == b"IHDR":
            w, h, depth, ctype, _c, _f, inter = struct.unpack(">IIBBBBB", body)
            if depth != 8 or inter:
                raise ValueError("PNG depth/interlace not supported")
        elif t == b"IDAT":
            idat += body
        elif t == b"IEND":
            break
        p += 12 + n
    ch = {0: 1, 2: 3, 4: 2, 6: 4}[ctype]
    raw = zlib.decompress(bytes(idat))
    stride = w * ch
    prev = bytearray(stride)
    out = bytearray(w * h * 4)
    pos = 0
    for y in range(h):
        f = raw[pos]
        line = bytearray(raw[pos + 1:pos + 1 + stride])
        pos += 1 + stride
        for i in range(stride):
            a = line[i - ch] if i >= ch else 0
            b = prev[i]
            c = prev[i - ch] if i >= ch else 0
            if f == 1:
                line[i] = (line[i] + a) & 255
            elif f == 2:
                line[i] = (line[i] + b) & 255
            elif f == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif f == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pr = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 255
        prev = line
        for x in range(w):
            o = (y * w + x) * 4
            if ch == 4:
                out[o:o + 4] = line[x * 4:x * 4 + 4]
            elif ch == 3:
                out[o:o + 4] = bytes(line[x * 3:x * 3 + 3]) + b"\xff"
            elif ch == 2:
                out[o:o + 4] = bytes((line[2 * x],) * 3 + (line[2 * x + 1],))
            else:
                out[o:o + 4] = bytes((line[x],) * 3 + (255,))
    return Image(w, h, out)


def png_info(data):
    """(w, h, color type) from a PNG header, checking the signature and IHDR CRC."""
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("not PNG")
    body = data[16:29]
    if zlib.crc32(b"IHDR" + body) & 0xFFFFFFFF != struct.unpack_from(">I", data, 29)[0]:
        raise ValueError("PNG header CRC error")
    w, h, _d, ctype = struct.unpack(">IIBB", body[:10])
    return w, h, ctype
