"""MSBT message files: label -> plain text (control tags removed).

Python standard library only.
"""
import struct

from .formats import FormatError


def parse(data):
    if data[:8] != b"MsgStdBn":
        raise FormatError("not MSBT")
    e = "<" if data[8:10] == b"\xff\xfe" else ">"
    enc = data[0x0C]
    nsec = struct.unpack_from(e + "H", data, 0x0E)[0]
    p = 0x20
    labels = {}
    texts = []
    for _ in range(nsec):
        magic = data[p:p + 4]
        size = struct.unpack_from(e + "I", data, p + 4)[0]
        body = p + 16
        if magic == b"LBL1":
            slots = struct.unpack_from(e + "I", data, body)[0]
            for i in range(slots):
                n, off = struct.unpack_from(e + "II", data, body + 4 + 8 * i)
                q = body + off
                for _ in range(n):
                    ln = data[q]
                    name = data[q + 1:q + 1 + ln].decode("utf-8", "replace")
                    idx = struct.unpack_from(e + "I", data, q + 1 + ln)[0]
                    labels[name] = idx
                    q += 1 + ln + 4
        elif magic == b"TXT2":
            n = struct.unpack_from(e + "I", data, body)[0]
            offs = list(struct.unpack_from(e + "%dI" % n, data, body + 4)) + [size]
            for i in range(n):
                raw = data[body + offs[i]:body + offs[i + 1]]
                texts.append(_text(raw, e, enc))
        p = (body + size + 15) & ~15
    return {k: texts[v] for k, v in labels.items() if v < len(texts)}


def _text(raw, e, enc):
    out = []
    if enc == 0:  # UTF-8
        i = 0
        while i < len(raw):
            c = raw[i]
            if c == 0x0E:
                psize = struct.unpack_from(e + "H", raw, i + 5)[0]
                i += 7 + psize
            elif c == 0x0F:
                i += 5
            elif c == 0:
                break
            else:
                j = i
                while j < len(raw) and raw[j] not in (0, 0x0E, 0x0F):
                    j += 1
                out.append(raw[i:j].decode("utf-8", "replace"))
                i = j
        return "".join(out)
    i = 0
    u = "utf-16-le" if e == "<" else "utf-16-be"
    while i + 1 < len(raw):
        c = struct.unpack_from(e + "H", raw, i)[0]
        if c == 0x0E:
            psize = struct.unpack_from(e + "H", raw, i + 6)[0]
            i += 8 + psize
        elif c == 0x0F:
            i += 6
        elif c == 0:
            break
        else:
            out.append(raw[i:i + 2].decode(u, "replace"))
            i += 2
    return "".join(out)


def build(entries, little=True):
    """A UTF-16 MSBT with LBL1 + TXT2 from {label: text} (for tests)."""
    e = "<" if little else ">"
    names = list(entries)
    slots = 101
    buckets = [[] for _ in range(slots)]
    for i, n in enumerate(names):
        h = 0
        for ch in n.encode():
            h = (h * 0x492 + ch) & 0xFFFFFFFF
        buckets[h % slots].append((n, i))
    head = struct.pack(e + "I", slots)
    table = bytearray()
    blob = bytearray()
    base = 4 + 8 * slots
    for b in buckets:
        table += struct.pack(e + "II", len(b), base + len(blob))
        for n, i in b:
            nb = n.encode()
            blob += bytes([len(nb)]) + nb + struct.pack(e + "I", i)
    lbl = head + bytes(table) + bytes(blob)
    u = "utf-16-le" if little else "utf-16-be"
    strs = [entries[n].encode(u) + b"\0\0" for n in names]
    offs = []
    pos = 4 + 4 * len(strs)
    for s in strs:
        offs.append(pos)
        pos += len(s)
    txt = struct.pack(e + "I", len(strs)) + struct.pack(e + "%dI" % len(offs), *offs) + b"".join(strs)

    def sec(magic, body):
        out = magic + struct.pack(e + "I", len(body)) + bytes(8) + body
        while len(out) % 16:
            out += b"\xab"
        return out
    secs = sec(b"LBL1", lbl) + sec(b"TXT2", txt)
    bom = b"\xff\xfe" if little else b"\xfe\xff"
    total = 0x20 + len(secs)
    hdr = b"MsgStdBn" + bom + b"\0\0" + bytes([1, 3]) + struct.pack(e + "H", 2) + b"\0\0" + struct.pack(e + "I", total) + bytes(10)
    return hdr + secs
