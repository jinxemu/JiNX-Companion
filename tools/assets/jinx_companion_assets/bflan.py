"""BFLAN layout animations: material color curves (FLMC). The game switches
map icon states (for example a shrine before and after it is opened) with
"_Color" animations whose frames are the states; sampling a curve at a frame
gives that state's color. Standard library only."""
import struct

from .formats import FormatError

# FLMC targets: 0-3 black RGBA, 4-7 white RGBA.


def material_curves(data):
    """{material name: {target: [(frame, value, slope), ...]}} from FLMC tags."""
    if data[:4] != b"FLAN":
        raise FormatError("not BFLAN")
    e = "<" if data[4:6] == b"\xff\xfe" else ">"
    hsize = struct.unpack_from(e + "H", data, 6)[0]
    count = struct.unpack_from(e + "H", data, 0x10)[0]
    p = hsize
    out = {}
    for _ in range(count):
        magic = data[p:p + 4]
        size = struct.unpack_from(e + "I", data, p + 4)[0]
        if magic == b"pai1":
            _pai1(data, p, e, out)
        p += size
    return out


def _pai1(data, p, e, out):
    # pai1: frame size u16, loop u8, pad u8, file count u16, entry count u16, entry offsets offset u32
    nfiles, nentries = struct.unpack_from(e + "HH", data, p + 0x0C)
    offs_at = struct.unpack_from(e + "I", data, p + 0x10)[0]
    q = p + 0x14
    for _ in range(nfiles):
        q += 4  # file name offsets (unused)
    offs = struct.unpack_from(e + "%dI" % nentries, data, p + offs_at)
    for o in offs:
        ent = p + o
        name = data[ent:ent + 28].split(b"\0")[0].decode("ascii", "replace")
        ntags = data[ent + 28]
        toffs = struct.unpack_from(e + "%dI" % ntags, data, ent + 32)
        for to in toffs:
            tag = ent + to
            if data[tag:tag + 4] != b"FLMC":
                continue
            nt = data[tag + 4]
            tgo = struct.unpack_from(e + "%dI" % nt, data, tag + 8)
            for go in tgo:
                t = tag + go
                _idx, target, ctype = data[t], data[t + 1], data[t + 2]
                nkeys = struct.unpack_from(e + "H", data, t + 4)[0]
                koff = struct.unpack_from(e + "I", data, t + 8)[0]
                keys = []
                for k in range(nkeys):
                    if ctype == 2:
                        keys.append(struct.unpack_from(e + "fff", data, t + koff + 12 * k))
                    else:
                        f, v = struct.unpack_from(e + "fH", data, t + koff + 8 * k)
                        keys.append((f, float(v), 0.0))
                out.setdefault(name, {})[target] = keys
    return out


def sample(keys, frame):
    """Value of a curve at a frame (keys at exact frames win; else linear)."""
    if not keys:
        return None
    hit = [v for f, v, _s in keys if abs(f - frame) < 1e-6]
    if hit:
        return hit[-1]  # a step: the value after it
    if frame <= keys[0][0]:
        return keys[0][1]
    if frame >= keys[-1][0]:
        return keys[-1][1]
    for (f0, v0, _), (f1, v1, _) in zip(keys, keys[1:]):
        if f0 <= frame <= f1:
            return v0 + (v1 - v0) * (frame - f0) / (f1 - f0)
    return keys[-1][1]


def white_at(curves, material, frame, base):
    """The white color (RGBA tuple) of a material at a frame, from base where no curve."""
    c = curves.get(material, {})
    out = list(base)
    for i in range(4):
        v = sample(c.get(4 + i), frame)
        if v is not None:
            out[i] = max(0, min(255, int(round(v))))
    return tuple(out)


def texture_pattern(data):
    """{pane name: [(frame, texture name), ...]} from the FLTP tags of a BFLAN: the "TexPattern" animations
    switch a picture's texture by frame (an effect icon, a character...)."""
    if data[:4] != b"FLAN":
        raise FormatError("not BFLAN")
    e = "<" if data[4:6] == b"\xff\xfe" else ">"
    p = struct.unpack_from(e + "H", data, 6)[0]
    for _ in range(struct.unpack_from(e + "H", data, 0x10)[0]):
        size = struct.unpack_from(e + "I", data, p + 4)[0]
        if data[p:p + 4] == b"pai1":
            break
        p += size
    else:
        return {}
    nfiles, nent = struct.unpack_from(e + "HH", data, p + 12)
    offs = struct.unpack_from(e + "I", data, p + 16)[0]
    names = []
    for i in range(nfiles):
        o = struct.unpack_from(e + "I", data, p + 20 + 4 * i)[0]
        s = p + 20 + o
        names.append(data[s:data.index(b"\0", s)].decode("ascii", "replace"))
    out = {}
    for o in struct.unpack_from(e + "%dI" % nent, data, p + offs):
        ent = p + o
        pane = data[ent:ent + 28].split(b"\0")[0].decode("ascii", "replace")
        for to in struct.unpack_from(e + "%dI" % data[ent + 28], data, ent + 32):
            tag = ent + to
            if data[tag:tag + 4] != b"FLTP":
                continue
            t = tag + struct.unpack_from(e + "I", data, tag + 8)[0]
            cnt = struct.unpack_from(e + "H", data, t + 4)[0]
            ko = struct.unpack_from(e + "I", data, t + 8)[0]
            keys = []
            for i in range(cnt):
                f = struct.unpack_from(e + "f", data, t + ko + 8 * i)[0]
                idx = struct.unpack_from(e + "H", data, t + ko + 8 * i + 4)[0]
                keys.append((f, names[idx]))
            out.setdefault(pane, []).extend(keys)
    return out
