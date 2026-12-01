"""Container formats of the game's RomFS: Yaz0, SARC and BYML (v2 to v4).

Python standard library only. Everything here reads bytes the caller passes in;
nothing is written.
"""
import struct


class FormatError(ValueError):
    pass


# ---------------------------------------------------------------------------
# Yaz0

def is_yaz0(data):
    return data[:4] == b"Yaz0"


def yaz0_decompress(data):
    """Decompresses a Yaz0 stream (16-byte header, big-endian size)."""
    if data[:4] != b"Yaz0":
        raise FormatError("not Yaz0")
    size = int.from_bytes(data[4:8], "big")
    out = bytearray(size)
    src, dst, n_in = 16, 0, len(data)
    while dst < size:
        if src >= n_in:
            raise FormatError("Yaz0 stream ends early")
        code = data[src]
        src += 1
        if code == 0xFF and dst + 8 <= size:
            # Eight literals in a row: one slice copy.
            out[dst:dst + 8] = data[src:src + 8]
            src += 8
            dst += 8
            continue
        mask = 0x80
        while mask and dst < size:
            if code & mask:
                out[dst] = data[src]
                src += 1
                dst += 1
            else:
                b1 = data[src]
                b2 = data[src + 1]
                src += 2
                dist = ((b1 & 0x0F) << 8 | b2) + 1
                n = b1 >> 4
                if n == 0:
                    n = data[src] + 0x12
                    src += 1
                else:
                    n += 2
                s = dst - dist
                if s < 0:
                    raise FormatError("Yaz0 back-reference before start")
                if n > size - dst:
                    n = size - dst
                if dist >= n:
                    out[dst:dst + n] = out[s:s + n]
                else:
                    chunk = bytes(out[s:dst])
                    out[dst:dst + n] = (chunk * (n // dist + 1))[:n]
                dst += n
            mask >>= 1
    return bytes(out)


def yaz0_compress_stored(data):
    """A valid Yaz0 stream with literals only (for tests; no compression)."""
    out = bytearray(b"Yaz0" + len(data).to_bytes(4, "big") + bytes(8))
    for i in range(0, len(data), 8):
        part = data[i:i + 8]
        out.append(0xFF)
        out += part
    return bytes(out)


def maybe_yaz0(data):
    return yaz0_decompress(data) if is_yaz0(data) else data


# ---------------------------------------------------------------------------
# SARC

class Sarc:
    """A SARC archive: name -> bytes (read lazily from the archive buffer)."""

    def __init__(self, data):
        data = maybe_yaz0(data)
        if data[:4] != b"SARC":
            raise FormatError("not SARC")
        bom = data[6:8]
        self.e = "<" if bom == b"\xff\xfe" else ">"
        e = self.e
        hdr_len, _bom, _fsize, data_off = struct.unpack_from(e + "HHII", data, 4)
        sfat = hdr_len
        if data[sfat:sfat + 4] != b"SFAT":
            raise FormatError("SARC without SFAT")
        sfat_len, count, _key = struct.unpack_from(e + "HHI", data, sfat + 4)
        nodes = sfat + sfat_len
        sfnt = nodes + count * 16
        if data[sfnt:sfnt + 4] != b"SFNT":
            raise FormatError("SARC without SFNT")
        names_off = sfnt + struct.unpack_from(e + "H", data, sfnt + 4)[0]
        self.data = data
        self.files = {}
        for i in range(count):
            h, attr, start, end = struct.unpack_from(e + "IIII", data, nodes + i * 16)
            if attr >> 24:
                p = names_off + (attr & 0xFFFF) * 4
                q = data.index(b"\0", p)
                name = data[p:q].decode("utf-8")
            else:
                name = "%08x" % h
            self.files[name] = (data_off + start, data_off + end)

    def names(self):
        return list(self.files)

    def __contains__(self, name):
        return name in self.files

    def get(self, name):
        a, b = self.files[name]
        return self.data[a:b]


def sarc_build(files, little=True):
    """Builds a SARC from {name: bytes} (for tests). Names sorted by hash like the game."""
    e = "<" if little else ">"

    def h(name):
        v = 0
        for c in name.encode():
            v = (v * 0x65 + c) & 0xFFFFFFFF
        return v
    items = sorted(files.items(), key=lambda kv: h(kv[0]))
    names = bytearray()
    name_offs = []
    for n, _ in items:
        name_offs.append(len(names) // 4)
        names += n.encode() + b"\0"
        while len(names) % 4:
            names += b"\0"
    blobs = bytearray()
    ranges = []
    for _, d in items:
        while len(blobs) % 8:
            blobs += b"\0"
        ranges.append((len(blobs), len(blobs) + len(d)))
        blobs += d
    sfat = struct.pack(e + "4sHHI", b"SFAT", 12, len(items), 0x65)
    for (n, _), no, (a, b) in zip(items, name_offs, ranges):
        sfat += struct.pack(e + "IIII", h(n), 0x01000000 | no, a, b)
    sfnt = struct.pack(e + "4sHH", b"SFNT", 8, 0) + bytes(names)
    head_len = 0x14
    data_off = head_len + len(sfat) + len(sfnt)
    data_off = (data_off + 0x7F) & ~0x7F
    pad = data_off - (head_len + len(sfat) + len(sfnt))
    total = data_off + len(blobs)
    bom = b"\xff\xfe" if little else b"\xfe\xff"
    head = b"SARC" + struct.pack(e + "H", head_len) + bom + struct.pack(e + "IIHH", total, data_off, 0x100, 0)
    return head + sfat + sfnt + bytes(pad) + bytes(blobs)


# ---------------------------------------------------------------------------
# BYML

class Byml:
    """Reads a BYML document (v1 to v7, either byte order) into Python values. The newer games
    use v5 to v7, which keep the v4 node layout and add the 0xA2 file node and wide integers."""

    def __init__(self, data):
        data = maybe_yaz0(data)
        if data[:2] == b"BY":
            self.e = ">"
        elif data[:2] == b"YB":
            self.e = "<"
        else:
            raise FormatError("not BYML")
        e = self.e
        self.d = data
        self.version, keys_off, strs_off = struct.unpack_from(e + "HII", data, 2)
        if self.version == 1:
            root_off = struct.unpack_from(e + "I", data, 16)[0]  # v1 has a path table at 12
        else:
            root_off = struct.unpack_from(e + "I", data, 12)[0]
        self.keys = self._strtab(keys_off) if keys_off else []
        self.strs = self._strtab(strs_off) if strs_off else []
        self.root = self._node(data[root_off], root_off) if root_off else None

    def _u24(self, off):
        b = self.d[off:off + 3]
        return int.from_bytes(b, "little" if self.e == "<" else "big")

    def _strtab(self, off):
        d, e = self.d, self.e
        if d[off] != 0xC2:
            raise FormatError("BYML string table expected")
        n = self._u24(off + 1)
        offs = struct.unpack_from(e + "%dI" % (n + 1), d, off + 4)
        out = []
        for i in range(n):
            a = off + offs[i]
            b = d.index(b"\0", a)
            out.append(d[a:b].decode("utf-8", "replace"))
        return out

    def _value(self, t, off):
        """t: node type; off: where the 4-byte value field is."""
        d, e = self.d, self.e
        if t in (0xC0, 0xC1):
            p = struct.unpack_from(e + "I", d, off)[0]
            return self._node(t, p)
        if t == 0xA0:
            return self.strs[struct.unpack_from(e + "I", d, off)[0]]
        if t == 0xD0:
            return struct.unpack_from(e + "I", d, off)[0] != 0
        if t == 0xD1:
            return struct.unpack_from(e + "i", d, off)[0]
        if t == 0xD2:
            return struct.unpack_from(e + "f", d, off)[0]
        if t == 0xD3:
            return struct.unpack_from(e + "I", d, off)[0]
        if t in (0xD4, 0xD5, 0xD6):
            p = struct.unpack_from(e + "I", d, off)[0]
            return struct.unpack_from(e + {0xD4: "q", 0xD5: "Q", 0xD6: "d"}[t], d, p)[0]
        if t == 0xA1:
            p = struct.unpack_from(e + "I", d, off)[0]
            n = struct.unpack_from(e + "I", d, p)[0]
            return bytes(d[p + 4:p + 4 + n])
        if t == 0xA2:  # binary with an alignment: size, alignment, then the data aligned to it
            p = struct.unpack_from(e + "I", d, off)[0]
            n, al = struct.unpack_from(e + "II", d, p)
            start = (p + 8 + max(1, al) - 1) // max(1, al) * max(1, al)
            return bytes(d[start:start + n])
        if t == 0xFF:
            return None
        raise FormatError("BYML node type 0x%02x" % t)

    def _node(self, t, off):
        d, e = self.d, self.e
        if d[off] != t:
            raise FormatError("BYML node mismatch at 0x%x" % off)
        n = self._u24(off + 1)
        if t == 0xC0:
            types = d[off + 4:off + 4 + n]
            vals = off + 4 + ((n + 3) & ~3)
            return [self._value(types[i], vals + 4 * i) for i in range(n)]
        if t == 0xC1:
            out = {}
            p = off + 4
            for i in range(n):
                k = self._u24(p)
                vt = d[p + 3]
                out[self.keys[k]] = self._value(vt, p + 4)
                p += 8
            return out
        raise FormatError("BYML container type 0x%02x" % t)


def byml_load(data):
    return Byml(data).root


def byml_build(root, little=True, version=2):
    """Writes a BYML (for tests): dicts, lists, str, bool, int, float, None."""
    e = "<" if little else ">"
    keys, strs = set(), set()

    def walk(v):
        if isinstance(v, dict):
            for k, x in v.items():
                keys.add(k)
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
        elif isinstance(v, str):
            strs.add(v)
    walk(root)
    keys, strs = sorted(keys), sorted(strs)
    ki = {k: i for i, k in enumerate(keys)}
    si = {s: i for i, s in enumerate(strs)}

    def u24(n):
        return n.to_bytes(3, "little" if little else "big")

    def strtab(lst):
        head = bytes([0xC2]) + u24(len(lst))
        offs = []
        body = bytearray()
        base = 4 + 4 * (len(lst) + 1)
        for s in lst:
            offs.append(base + len(body))
            body += s.encode() + b"\0"
        offs.append(base + len(body))
        out = head + struct.pack(e + "%dI" % len(offs), *offs) + bytes(body)
        while len(out) % 4:
            out += b"\0"
        return out

    out = bytearray(16)

    def tcode(v):
        if isinstance(v, dict):
            return 0xC1
        if isinstance(v, list):
            return 0xC0
        if isinstance(v, str):
            return 0xA0
        if isinstance(v, bool):
            return 0xD0
        if isinstance(v, (bytes, bytearray)):
            return 0xA1
        if isinstance(v, int):
            if v >= 1 << 32:
                return 0xD5  # a u64
            if v < -(1 << 31):
                return 0xD4  # an s64
            return 0xD3 if v >= 1 << 31 else 0xD1  # a u32 (the game's hashes) or an s32
        if isinstance(v, float):
            return 0xD2
        if v is None:
            return 0xFF
        raise TypeError(type(v))

    def blob(v):
        """Appends the out-of-line data of a 64-bit or binary value; returns its offset."""
        while len(out) % 4:
            out.append(0)
        here = len(out)
        t = tcode(v)
        if t == 0xD5:
            out.extend(struct.pack(e + "Q", v))
        elif t == 0xD4:
            out.extend(struct.pack(e + "q", v))
        else:
            out.extend(struct.pack(e + "I", len(v)) + bytes(v))
        return here

    def scalar(v):
        t = tcode(v)
        if t == 0xA0:
            return struct.pack(e + "I", si[v])
        if t == 0xD0:
            return struct.pack(e + "I", 1 if v else 0)
        if t == 0xD1:
            return struct.pack(e + "i", v)
        if t == 0xD3:
            return struct.pack(e + "I", v)
        if t == 0xD2:
            return struct.pack(e + "f", v)
        return b"\0\0\0\0"

    def field(x):
        t = tcode(x)
        if t in (0xC0, 0xC1):
            return struct.pack(e + "I", emit(x))
        if t in (0xD4, 0xD5, 0xA1):
            return struct.pack(e + "I", blob(x))
        return scalar(x)

    def emit(v):
        """Appends container v to out and returns its offset."""
        while len(out) % 4:
            out.append(0)
        here = len(out)
        if isinstance(v, list):
            items = v
            out.extend(bytes([0xC0]) + u24(len(items)))
            out.extend(bytes(tcode(x) for x in items))
            while len(out) % 4:
                out.append(0)
            slots = len(out)
            out.extend(bytes(4 * len(items)))
            for i, x in enumerate(items):
                val = field(x)
                out[slots + 4 * i:slots + 4 * i + 4] = val
        else:
            items = sorted(v.items(), key=lambda kv: ki[kv[0]])
            out.extend(bytes([0xC1]) + u24(len(items)))
            slots = len(out)
            out.extend(bytes(8 * len(items)))
            for i, (k, x) in enumerate(items):
                out[slots + 8 * i:slots + 8 * i + 4] = u24(ki[k]) + bytes([tcode(x)])
                val = field(x)
                out[slots + 8 * i + 4:slots + 8 * i + 8] = val
        return here

    koff = len(out)
    out += strtab(keys)
    soff = len(out) if strs else 0
    if strs:
        out += strtab(strs)
    roff = emit(root)
    magic = b"YB" if little else b"BY"
    out[0:16] = magic + struct.pack(e + "HIII", version, koff, soff, roff)
    return bytes(out)
