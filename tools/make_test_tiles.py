#!/usr/bin/env python3
"""Writes a synthetic tile pyramid (plain colored squares with a border,
no game art) in the layout the app reads, to test the tile code:

  python3 tools/make_test_tiles.py <data dir> [max level, default 3]

<data dir>/tiles/meta.json and <data dir>/tiles/<z>/<x>/<y>.png, 256 px.
Standard library only.
"""
import json
import os
import struct
import sys
import zlib


def png(path, w, h, rgb_at):
    rows = b"".join(b"\x00" + b"".join(bytes(rgb_at(x, y)) for x in range(w)) for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def main():
    out = os.path.join(sys.argv[1], "tiles")
    top = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    for z in range(top + 1):
        n = 1 << z
        for tx in range(n):
            for ty in range(n):
                # A smooth green-brown field across the whole map, darker per level's tile edge.
                def at(x, y, tx=tx, ty=ty, n=n):
                    u, v = (tx + x / 256) / n, (ty + y / 256) / n
                    edge = x < 2 or y < 2
                    base = (int(60 + 90 * u), int(90 + 70 * (1 - v)), int(60 + 40 * v))
                    return tuple(c // 2 for c in base) if edge else base
                png(os.path.join(out, str(z), str(tx), f"{ty}.png"), 256, 256, at)
    with open(os.path.join(out, "meta.json"), "w") as fh:
        json.dump({"tileSize": 256, "maxZoom": top, "source": "synthetic test tiles"}, fh)
    print("wrote", out)


if __name__ == "__main__":
    main()
