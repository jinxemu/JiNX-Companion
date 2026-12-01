"""Tracing of raster masks into closed outlines (corner rings), shared by the games' reveal parts."""
import re


def rings(rows, W, H):
    """The outlines of the 1 pixels of a raster (list of byte rows): closed
    rings of corner points, the inside always on the right-hand side (so the
    outer rings run one way and the holes the other)."""
    nxt = {}

    def edge(a, b):
        nxt.setdefault(a, []).append(b)

    runs = re.compile(b"\x01+")
    zero = bytes(W)
    for y in range(H + 1):
        above = rows[y - 1] if y else zero
        below = rows[y] if y < H else zero
        a, b = int.from_bytes(above, "big"), int.from_bytes(below, "big")
        top = (b & (a ^ b)).to_bytes(W, "big")
        bottom = (a & (a ^ b)).to_bytes(W, "big")
        for m in runs.finditer(top):
            edge((m.start(), y), (m.end(), y))
        for m in runs.finditer(bottom):
            edge((m.end(), y), (m.start(), y))
        if y < H:
            row = rows[y]
            left = int.from_bytes(b"\x00" + row, "big")
            right = int.from_bytes(row + b"\x00", "big")
            x = left & (left ^ right)
            for m in runs.finditer(x.to_bytes(W + 1, "big")):
                edge((m.start(), y), (m.start(), y + 1))
            x = right & (left ^ right)
            for m in runs.finditer(x.to_bytes(W + 1, "big")):
                edge((m.start(), y + 1), (m.start(), y))
    out = []
    for start in list(nxt):
        while nxt.get(start):
            ring = [start]
            cur = nxt[start].pop()
            while cur != start:
                ring.append(cur)
                cur = nxt[cur].pop()
            out.append(ring)
    return out


def area(ring):
    s = 0
    for i in range(len(ring)):
        x0, y0 = ring[i - 1]
        x1, y1 = ring[i]
        s += x0 * y1 - x1 * y0
    return s / 2.0


def simplify(ring, eps):
    """Douglas-Peucker on a closed ring (split at its two farthest corners)."""
    n = len(ring)
    if n < 8:
        return ring
    a = 0
    b = max(range(n), key=lambda i: (ring[i][0] - ring[a][0]) ** 2 + (ring[i][1] - ring[a][1]) ** 2)
    keep = {a, b}

    def run(i0, i1):  # indexes into the ring, i0 < i1 (the part after i1 wraps)
        stack = [(i0, i1)]
        while stack:
            lo, hi = stack.pop()
            if hi - lo < 2:
                continue
            (x0, y0), (x1, y1) = ring[lo % n], ring[hi % n]
            dx, dy = x1 - x0, y1 - y0
            norm = (dx * dx + dy * dy) ** 0.5 or 1.0
            best, bi = -1.0, -1
            for i in range(lo + 1, hi):
                px, py = ring[i % n]
                d = abs(dy * (px - x0) - dx * (py - y0)) / norm
                if d > best:
                    best, bi = d, i
            if best > eps:
                keep.add(bi % n)
                stack.append((lo, bi))
                stack.append((bi, hi))
    run(a, b)
    run(b, a + n)
    return [ring[i] for i in sorted(keep)]
