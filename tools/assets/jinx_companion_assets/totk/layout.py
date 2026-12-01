"""The pane tree of a BFLYT with real parents and absolute geometry. A pas1 .. pae1 block holds the children of the
current pane, and after its pae1 the pane that owned the block is the current one again (a pane can own several blocks:
TotK's tile PaIconBtn_01 has one for N_ParamInvalid_00 and, after an ali1 tag, a second). bflyt.panes() keeps the last
child as current instead, which gives the wrong parents (and so wrong positions) for such a layout."""
import struct

from ..formats import FormatError

PANES = (b"pan1", b"pic1", b"txt1", b"wnd1", b"bnd1", b"prt1", b"ali1")   # ali1: an alignment pane, a pane that arranges its children


def tree(data):
    """The panes in file order: {"name", "type", "visible", "alpha", "t", "size", "scale", "origin": (horizontal,
    vertical) codes (0 center, 1 left / top, 2 right / bottom), "parent": index or None,
    "x", "y": the center in layout units (y up) with every parent's scale applied, "w", "h": the drawn size}."""
    if data[:4] != b"FLYT":
        raise FormatError("not BFLYT")
    e = "<" if data[4:6] == b"\xff\xfe" else ">"
    p = struct.unpack_from(e + "H", data, 6)[0]
    count = struct.unpack_from(e + "H", data, 0x10)[0]
    out, stack, last = [], [], None
    for _ in range(count):
        magic = data[p:p + 4]
        size = struct.unpack_from(e + "I", data, p + 4)[0]
        if size < 8:
            break
        if magic == b"pas1":
            stack.append(last)
        elif magic == b"pae1":
            if stack:
                last = stack.pop()     # the pane that owned the block is the current one again
        elif magic in PANES:
            b = p + 8
            t = struct.unpack_from(e + "ff", data, b + 36)
            sc = struct.unpack_from(e + "ff", data, b + 60)
            sz = struct.unpack_from(e + "ff", data, b + 68)
            par = stack[-1] if stack else None
            pane = {"name": data[b + 4:b + 28].split(b"\0")[0].decode("ascii", "replace"), "type": magic.decode(),
                    "visible": bool(data[b] & 1), "alpha": data[b + 2], "t": t, "size": sz, "scale": sc,
                    "origin": (data[b + 1] & 3, data[b + 1] >> 2 & 3), "parent": par}
            if par is None:
                px, py, psx, psy = 0.0, 0.0, 1.0, 1.0
            else:
                q = out[par]
                px, py, psx, psy = q["x"], q["y"], q["sx"], q["sy"]
            pane.update(x=px + t[0] * psx, y=py + t[1] * psy, sx=psx * sc[0], sy=psy * sc[1],
                        w=sz[0] * psx * sc[0], h=sz[1] * psy * sc[1])
            out.append(pane)
            last = len(out) - 1
        p += size
    return out


def find(panes, name, nth=0):
    got = [q for q in panes if q["name"] == name]
    return got[nth]


def box(p):
    """(cx, cy, w, h) of a pane: the center, unless the pane's origin says left / right / top / bottom (its translation
    then names that edge)."""
    ox, oy = p["origin"]
    cx = p["x"] + (p["w"] / 2 if ox == 1 else -p["w"] / 2 if ox == 2 else 0)
    cy = p["y"] + (-p["h"] / 2 if oy == 1 else p["h"] / 2 if oy == 2 else 0)
    return cx, cy, p["w"], p["h"]
