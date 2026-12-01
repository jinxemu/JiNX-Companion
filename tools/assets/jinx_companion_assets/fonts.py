"""Fonts. The game keeps its OpenType fonts lightly obfuscated (.bfotf /
.bfttf: an 8-byte header, then the font XORed with a 32-bit key; the same
scheme as the Switch shared fonts). Decoding them gives a plain OTF/TTF. The key
is worked out from the file: a plain font starts with one of a few standard tags,
and the tag whose key yields a whole font (size word and table directory) wins.
No key or header value is stored here.

The Latin UI text of the US version is a bitmap font (Font/Font_US.bfarc:
Normal_00.bffnt), handled in bffnt.py when present."""
import os
import struct

from .formats import maybe_yaz0

TAGS = (b"OTTO", b"\x00\x01\x00\x00", b"true")


def _looks_like_font(font, size):
    """A plain font of `size` bytes: a sane table count, every table record inside it."""
    if size < 12 or size > len(font):
        return False
    tables = struct.unpack_from(">H", font, 4)[0]
    if tables == 0 or tables > 256 or 12 + 16 * tables > size:
        return False
    for i in range(tables):
        off, length = struct.unpack_from(">II", font, 12 + 16 * i + 8)
        if off + length > size:
            return False
    return True


def decode_obfuscated(data):
    """Plain font bytes from a .bfotf/.bfttf (already Yaz0-decompressed)."""
    w1 = struct.unpack_from("<I", data, 4)[0]
    body = data[8:]
    n = len(body) // 4
    if n == 0:
        raise ValueError("unknown font obfuscation")
    words = struct.unpack_from("<%dI" % n, body)
    for tag in TAGS:
        key = words[0] ^ struct.unpack("<I", tag)[0]
        size = int.from_bytes((w1 ^ key).to_bytes(4, "little"), "big")
        out = struct.pack("<%dI" % n, *(w ^ key for w in words)) + body[n * 4:]
        if _looks_like_font(out, size):
            return out[:size]
    raise ValueError("unknown font obfuscation")


def obfuscate(font, key=0x12345678):
    """The reverse (for tests)."""
    pad = font + bytes(-len(font) % 4)
    n = len(pad) // 4
    words = struct.unpack("<%dI" % n, pad)
    size_word = int.from_bytes(len(font).to_bytes(4, "big"), "little")
    return struct.pack("<II", key, size_word ^ key) + struct.pack("<%dI" % n, *(w ^ key for w in words))


def build(romfs, theme_dir, log=print):
    fonts = {}
    fdir = os.path.join(theme_dir, "fonts")
    os.makedirs(fdir, exist_ok=True)
    # Latin body text: the bitmap font, converted to an outline TTF.
    try:
        from . import bffnt
        f = bffnt.build_ttf(romfs, fdir, log)
        if f:
            fonts["body"] = {"file": "fonts/" + f["file"], "family": f["family"], "source": f["source"]}
            fonts["title"] = dict(fonts["body"])
    except ImportError:
        pass
    except Exception as ex:
        log("fonts: body font not converted: %s" % ex)
    # The decorative glyph font (OpenType).
    rel = "Font/ZeldaGlyphs-v2-Deco.sbfotf"
    if romfs.exists(rel):
        with open(romfs.path(rel), "rb") as fh:
            otf = decode_obfuscated(maybe_yaz0(fh.read()))
        with open(os.path.join(fdir, "ZeldaGlyphs-v2-Deco.otf"), "wb") as fh:
            fh.write(otf)
        fonts["glyphs"] = {"file": "fonts/ZeldaGlyphs-v2-Deco.otf", "family": "ZeldaGlyphs-v2-Deco",
                           "source": rel + " (decoded)"}
    return fonts
