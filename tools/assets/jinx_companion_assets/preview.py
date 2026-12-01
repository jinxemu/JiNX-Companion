"""Preview sheets (for checking the output by eye): images on a checkerboard,
each with an index number drawn under it. Standard library only."""
from .image import Image, resize

_DIGITS = {
    "0": "111101101101111", "1": "010110010010111", "2": "111001111100111", "3": "111001111001111",
    "4": "101101111001001", "5": "111100111001111", "6": "111100111101111", "7": "111001010010010",
    "8": "111101111101111", "9": "111101111001111",
}


def _blend(dst, i, px):
    a = px[3]
    if a == 255:
        dst[i:i + 3] = bytes(px[:3])
    elif a:
        for k in range(3):
            dst[i + k] = (px[k] * a + dst[i + k] * (255 - a)) // 255


def _draw_number(img, x, y, text, scale=2, color=(255, 230, 120)):
    for n, ch in enumerate(text):
        pat = _DIGITS.get(ch)
        if not pat:
            continue
        for r in range(5):
            for c in range(3):
                if pat[r * 3 + c] == "1":
                    for dy in range(scale):
                        for dx in range(scale):
                            px, py = x + (n * 4 + c) * scale + dx, y + r * scale + dy
                            if 0 <= px < img.w and 0 <= py < img.h:
                                i = (py * img.w + px) * 4
                                img.data[i:i + 4] = bytes(color + (255,))


def sheet(images, cell=112, cols=12, label=True):
    """images: list of Image. Returns one RGBA image."""
    rows = (len(images) + cols - 1) // cols
    lab = 14 if label else 0
    W, H = cols * cell, rows * (cell + lab)
    out = Image(W, H)
    # checkerboard background
    for y in range(H):
        row = bytearray()
        for x in range(0, W, 8):
            v = 70 if ((x // 8) + (y // 8)) % 2 else 50
            row += bytes((v, v, v + 6, 255)) * min(8, W - x)
        out.data[y * W * 4:(y + 1) * W * 4] = row
    for n, img in enumerate(images):
        cx, cy = (n % cols) * cell, (n // cols) * (cell + lab)
        if img.w > cell - 4 or img.h > cell - 4:
            f = (cell - 4) / max(img.w, img.h)
            img = resize(img, max(1, int(img.w * f)), max(1, int(img.h * f)))
        ox, oy = cx + (cell - img.w) // 2, cy + (cell - img.h) // 2
        for y in range(img.h):
            for x in range(img.w):
                s = (y * img.w + x) * 4
                _blend(out.data, ((oy + y) * W + ox + x) * 4, img.data[s:s + 4])
        if label:
            _draw_number(out, cx + 4, cy + cell + 2, str(n))
    return out
