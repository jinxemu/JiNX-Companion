"""BFLYT layouts (Switch, version 8): the parts the theme needs. Materials with
their black/white colors and texture names, and picture panes with their
vertex colors and material. Standard library only.

A material's color is lerp(black, white, texture): with the game's white
alpha-mask textures, the white color is the color the player sees.
"""
import struct

from .formats import FormatError


class Material:
    __slots__ = ("name", "black", "white", "textures", "flags")

    def __repr__(self):
        return "Material(%s, black=%s, white=%s, tex=%s)" % (self.name, hexc(self.black), hexc(self.white), self.textures)


class Picture:
    __slots__ = ("name", "material", "vertex_colors", "alpha", "size")


class Layout:
    def __init__(self, data):
        if data[:4] != b"FLYT":
            raise FormatError("not BFLYT")
        e = "<" if data[4:6] == b"\xff\xfe" else ">"
        hsize = struct.unpack_from(e + "H", data, 6)[0]
        self.version = struct.unpack_from(e + "I", data, 8)[0]
        count = struct.unpack_from(e + "H", data, 0x10)[0]
        self.textures = []
        self.materials = []
        self.pictures = []
        p = hsize
        for _ in range(count):
            magic = data[p:p + 4]
            size = struct.unpack_from(e + "I", data, p + 4)[0]
            if size < 8:
                break
            if magic == b"txl1":
                self.textures = _names(data, p, e)
            elif magic == b"mat1":
                self._materials(data, p, size, e)
            elif magic == b"pic1":
                self._picture(data, p, e)
            p += size

    def _materials(self, data, p, size, e):
        n = struct.unpack_from(e + "H", data, p + 8)[0]
        offs = struct.unpack_from(e + "%dI" % n, data, p + 12)
        for i in range(n):
            q = p + offs[i]
            m = Material()
            m.name = data[q:q + 28].split(b"\0")[0].decode("ascii", "replace").strip()
            m.flags = struct.unpack_from(e + "I", data, q + 28)[0]
            # q+32: four bytes of color-layout info; black and white RGBA8 follow.
            m.black = tuple(data[q + 36:q + 40])
            m.white = tuple(data[q + 40:q + 44])
            ntex = m.flags & 3
            m.textures = []
            for k in range(ntex):
                idx = struct.unpack_from(e + "H", data, q + 44 + 4 * k)[0]
                if idx < len(self.textures):
                    m.textures.append(self.textures[idx])
            self.materials.append(m)

    def _picture(self, data, p, e):
        # pane header: flags(1) origin(1) alpha(1) scale(1) name(24) user(8) trans(12) rot(12) scale(8) size(8)
        b = p + 8
        pic = Picture()
        pic.alpha = data[b + 2]
        pic.name = data[b + 4:b + 28].split(b"\0")[0].decode("ascii", "replace")
        pic.size = struct.unpack_from(e + "ff", data, b + 68)
        c = b + 76
        pic.vertex_colors = [tuple(data[c + 4 * i:c + 4 * i + 4]) for i in range(4)]
        pic.material = struct.unpack_from(e + "H", data, c + 16)[0]
        self.pictures.append(pic)

    def material_named(self, name):
        for m in self.materials:
            if m.name == name:
                return m
        return None


def _names(data, p, e):
    n = struct.unpack_from(e + "H", data, p + 8)[0]
    base = p + 12
    offs = struct.unpack_from(e + "%dI" % n, data, base)
    out = []
    for o in offs:
        s = base + o
        out.append(data[s:data.index(b"\0", s)].decode("ascii", "replace"))
    return out


def hexc(c):
    if c[3] == 255:
        return "#%02x%02x%02x" % c[:3]
    return "#%02x%02x%02x%02x" % (c[3], c[0], c[1], c[2])


def panes(data):
    """Every pane of a layout, in file order: {"type", "name", "visible", "alpha", "t": (x, y), "size": (w, h), "scale",
    "path": [parent names], "pos": (x, y)}. Positions are the pane's translation (the origin is the layout's
    center, y up); "pos" adds the translations of its parents (their scales and rotations are not applied,
    which is right for the layouts that keep them at 1 and 0)."""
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
                stack.pop()
        elif magic in (b"pan1", b"pic1", b"txt1", b"wnd1", b"bnd1", b"prt1"):
            b = p + 8
            name = data[b + 4:b + 28].split(b"\0")[0].decode("ascii", "replace")
            t = struct.unpack_from(e + "ff", data, b + 36)
            parents = [s for s in stack if s is not None]
            pos = (t[0] + sum(s["t"][0] for s in parents), t[1] + sum(s["t"][1] for s in parents))
            last = {"type": magic.decode(), "name": name, "visible": bool(data[b] & 1), "alpha": data[b + 2], "t": t,
                    "size": struct.unpack_from(e + "ff", data, b + 68),
                    "scale": struct.unpack_from(e + "ff", data, b + 60), "path": [s["name"] for s in parents], "pos": pos}
            out.append(last)
        p += size
    return out


def text_boxes(data):
    """The text panes of a layout: {pane name: {"material": index, "font": index, "position": (horizontal, vertical)
    as the pane origin codes (0 center, 1 left or top, 2 right or bottom), "tilt", "top"/"bottom": RGBA, "fontSize":
    (w, h), "charSpace", "lineSpace", "text"}}. The material index is the one of the layout's `materials`."""
    if data[:4] != b"FLYT":
        raise FormatError("not BFLYT")
    e = "<" if data[4:6] == b"\xff\xfe" else ">"
    p = struct.unpack_from(e + "H", data, 6)[0]
    count = struct.unpack_from(e + "H", data, 0x10)[0]
    out = {}
    for _ in range(count):
        magic = data[p:p + 4]
        size = struct.unpack_from(e + "I", data, p + 4)[0]
        if size < 8:
            break
        if magic == b"txt1":
            b = p + 8
            name = data[b + 4:b + 28].split(b"\0")[0].decode("ascii", "replace")
            o = b + 0x4C   # after the pane header
            length, _max, mat, font = struct.unpack_from(e + "HHHH", data, o)
            pos = data[o + 8]
            tilt, text_at = struct.unpack_from(e + "fI", data, o + 12)
            w, h, cs, ls = struct.unpack_from(e + "ffff", data, o + 28)
            out[name] = {"material": mat, "font": font, "position": (pos & 3, pos >> 2 & 3), "tilt": tilt,
                         "top": tuple(data[o + 20:o + 24]), "bottom": tuple(data[o + 24:o + 28]), "fontSize": (w, h),
                         "charSpace": cs, "lineSpace": ls,
                         "text": data[p + text_at:p + text_at + length].decode("utf-16-le", "replace").rstrip("\0")}
        p += size
    return out
