"""The game's UI look, from the player's RomFS: Layout/Common.sblarc (in
Pack/Bootup.pack) holds the UI layouts (BFLYT), their animations (BFLAN) and
every UI texture (timg/__Combined.bntx).

Nothing here is a guessed color. Each color is a material color of a named
pane in a named layout (or a frame of one of its color animations), and each
image is a game texture drawn with that material's colors, the way the game
draws it: out = black + (white - black) * texel, per channel.

theme.json names follow docs/DESIGN.md "Game theme names"; docs/ASSETS.md lists
where each one comes from.
"""
import json
import os
import shutil

from .. import bflan, bflyt, bntx
from ..formats import Sarc
from ..image import Image, resize, write_png

COMMON = "Layout/Common.sblarc"

# name: (layout, material, animation or None, frame[, alpha]). An alpha is given only where the
# layout keeps the material transparent and an animation fades it in (the "decide" flash).
COLORS = {
    "background": ("AppSystemWindow_00", "P_BG_03", None, 0),
    "surface": ("Pa_AppMapOpenEf_00", "P_DummyMapOpenBg_00", None, 0),
    "panel": ("PaIconBtn_00", "W_Base_01C", None, 0),
    "raised": ("PaCommonBtnThin_00", "W_Base_00C", None, 0),
    "pressed": ("PaCommonBtnThin_00", "W_BaseLine_02C", None, 0),
    "border": ("PaIconBtn_00", "W_BaseLine_00LT", "PaIconBtn_00_Select", 1),
    "borderQuiet": ("PaCommonBtnThin_00", "W_BaseLine_02LT", None, 0),
    "text": ("PaIconBtn_00", "T_ItemNum_00", None, 0),
    "textDim": ("AppMap_00", "T_Text_00", None, 0),
    "accent": ("PaAppMapCursor_00", "T_Name_00", None, 0),
    "select": ("PaIconBtn_00", "Window_00LT", None, 0),
    "lit": ("PaCommonBtnThin_00", "W_Decide_00C", None, 0, 255),
    "litText": ("PaCommonBtnThin_00", "W_Base_00C", None, 0),
    "icon": ("PaCategoryBtnS_00", "P_Icon_00", None, 0),
    "danger": ("AppCamera_00", "T_Full_00", None, 0),
    "heart": ("PaHeartTraceGaugeSlim_00", "P_Full_01", None, 0),
    "stamina": ("PaGanbariGauge_01", "P_FullL_00", None, 0),
    "good": ("MessageGet_00", "T_Text_00", None, 0),
    "bad": ("PaHeartTraceGaugeSlim_00", "P_Full_01", None, 0),
    "scrim": ("PaIconBtn_00", "W_Base_01C", None, 0),
    # extra names (not used by the app today)
    "equipped": ("PaIconBtn_00", "W_Equip_02C", None, 0),
    "newMark": ("PauseMenu_00", "T_New_00", None, 0),
    "mapPointOff": ("PaMapIconDungeon_00", "P_Icon_00", "PaMapIconDungeon_00_Color", 0),
    "mapPointOpen": ("PaMapIconDungeon_00", "P_Icon_00", "PaMapIconDungeon_00_Color", 2),
    "mapTown": ("PaMapIconVillage_00", "P_Icon_00", None, 0),
    "mapPlayer": ("PaMapIconPlayer_00", "P_Icon_00", None, 0),
    "mapStamp": ("PaMapIconBtn_00", "P_Stamp_00", None, 0),
    "mapName": ("AppMap_00", "T_Name_00", None, 0),
}

# Category tab icons: (texture, layout, material that tints it)
CATEGORY_ICONS = {
    "weapons": "Nt_PauseIconL_00^s", "bows": "Nt_PauseIconL_01^s", "shields": "Nt_PauseIconL_02^s",
    "armor": "Nt_PauseIconL_03^s", "materials": "Nt_PauseIconL_04^s", "food": "Nt_PauseIconL_05^s",
    "key": "Nt_PauseIconL_06^s", "arrows": "Nt_PauseIcon_08^s",
}

# Food effect icons, by botw/1 effect kind (PROTOCOL.md): the pause menu's own effect textures, picked by
# their shape in a render (sword and shield with an arrow, snowflake, sun, bolt, flame, arrow, waves,
# stamina wheel, wheel with an arrow). Drawn in the category icon color. Hearts use `heart`.
EFFECT_ICONS = {
    "attack_up": "Nt_PauseIconAttack_00^t", "defense_up": "Nt_PauseIconShieldUp_00^t",
    "cold_resist": "Nt_PauseIconCool_00^t", "heat_resist": "Nt_PauseIconHot_00^t",
    "shock_resist": "Nt_PauseIconElect_00^t", "fire_resist": "Nt_PauseIconFire_00^t",
    "speed": "Nt_PauseIconGoGo_00^t", "stealth": "Nt_PauseIconNoise_00^t",
    "stamina": "Nt_PauseIconGanbari_04^f", "extra_stamina": "Nt_PauseIconGanbariRe_00^t",
}

# Map point icons: type -> (layout, [(material, texture override or None)], anim for _Color or None)
MAP_ICONS = {
    "shrine": ("PaMapIconDungeon_00", ["P_Sh_00", "P_Icon_01", "P_Icon_00"], "PaMapIconDungeon_00_Color"),
    "tower": ("PaMapIconTower_00", ["P_Sh_00", "P_Icon_01", "P_Icon_00"], "PaMapIconTower_00_Color"),
    "lab": ("PaMapIconLabo_00", ["P_Sh_00", "P_Icon_01"], "PaMapIconLabo_00_Color"),
    "start": ("PaMapIconStartPoint_00", ["P_Sh_00", "P_Icon_01"], "PaMapIconStartPoint_00_Color"),
    "stable": ("PaMapIconHatago_00", ["P_Icon_00"], None),
    "village": ("PaMapIconVillage_00", ["P_Icon_00"], None),
    "castle": ("PaMapIconCastle_00", ["P_Icon_00"], None),
    "landmark": ("PaMapIconEtc_00", ["P_Icon_00"], None),
    "travel_medallion": ("PaMapIconWarpDLC_00", ["P_Sh_06", "P_Icon_07", "P_Icon_00"], None),
    "divine_beast": ("PaMapIconRemainsWind_00", ["P_Sh_00", "P_Icon_01"], "PaMapIconRemainsWind_00_Color"),
    "divine_beast_water": ("PaMapIconRemainsWater_00", ["P_Sh_00", "P_Icon_01"], "PaMapIconRemainsWater_00_Color"),
    "divine_beast_fire": ("PaMapIconRemainsFire_00", ["P_Sh_00", "P_Icon_01"], "PaMapIconRemainsFire_00_Color"),
    "divine_beast_electric": ("PaMapIconRemainsElectric_00", ["P_Sh_00", "P_Icon_01"], "PaMapIconRemainsElectric_00_Color"),
}

# Stamps (pins) on the map: drawn with the stamp material (PaMapIconBtn_00 P_Stamp_00).
PIN_ICONS = {
    "star": "Nt_PauseIconL_06^s", "skull": "Nt_StampIconDokuroL_00^s", "leaf": "Nt_StampIconLeafL_00^s",
    "gem": "Nt_StampIconStoneL_00^s", "chest": "Nt_StampIconTBoxL_00^s",
}

# The map's own markers (the game's PaMapIconBtn_00 draws every one): the user pins by color, each a shadow pane and
# a picture pane in the layout's N_MapPin_00..04 groups (the groups follow the enum Red, Blue, Yellow, Green, Purple:
# their glow colors are red, blue, orange-yellow, green and violet, and the stamp list's own color animation
# (PaAppMapStampListBtn_00_TexPattern frames 6..10) steps through the same five).
MARKER_PINS = {"red": ("P_Sh_06", "P_Icon_09"), "blue": ("P_Sh_08", "P_Icon_10"), "yellow": ("P_Sh_09", "P_Icon_24"),
               "green": ("P_Sh_10", "P_Icon_25"), "purple": ("P_Sh_11", "P_Icon_26")}
# Stamp kinds 27..35 (stamp_0..stamp_8) -> the frame of PaMapIconBtn_00_TexPattern that picks their picture. The
# animation has the frames 15..20 (the pause-menu pictures 00, 01, 02, 05, 06 and the chest) and 34..36 (skull,
# leaf, gem). The stamp menu's own slot order (PaAppMapStampListBtn_00_TexPattern, slots 0..5 then 11..13) gives
# the same picture order as the kinds, so kind - 12 for the first six and kind + 1 for the last three; kind 36
# (stamp_9, no menu button) would be frame 37, past the last key, so it shows the last picture.
MARKER_STAMP_FRAMES = (15, 16, 17, 18, 19, 20, 34, 35, 36, 37)


class Source:
    def __init__(self, romfs, common=COMMON):
        lay = Sarc(romfs.read(common))
        self.arc = lay
        self.textures = {t.name: t for t in bntx.parse(lay.get("timg/__Combined.bntx"))}
        self._layouts = {}
        self._anims = {}
        self._img = {}

    def layout(self, name):
        if name not in self._layouts:
            self._layouts[name] = bflyt.Layout(self.arc.get("blyt/%s.bflyt" % name))
        return self._layouts[name]

    def anim(self, name):
        if name not in self._anims:
            self._anims[name] = bflan.material_curves(self.arc.get("anim/%s.bflan" % name))
        return self._anims[name]

    def material(self, layout, mat, anim=None, frame=0):
        """(black, white, textures) of a material, at an animation frame."""
        m = self.layout(layout).material_named(mat)
        if m is None:
            raise KeyError("%s:%s" % (layout, mat))
        white, black = m.white, m.black
        if anim:
            cur = self.anim(anim)
            white = bflan.white_at(cur, mat, frame, white)
            c = cur.get(mat, {})
            b = list(black)
            for i in range(4):
                v = bflan.sample(c.get(i), frame)
                if v is not None:
                    b[i] = max(0, min(255, int(round(v))))
            black = tuple(b)
        return black, white, list(m.textures)

    def texture(self, name):
        if name not in self._img:
            w, h, px = self.textures[name].rgba()
            self._img[name] = Image(w, h, px)
        return self._img[name]


def hexcolor(c):
    return "#%02x%02x%02x" % tuple(c[:3]) if c[3] == 255 else "#%02x%02x%02x%02x" % (c[3], c[0], c[1], c[2])


def tint(img, black, white):
    """out = black + (white - black) * texel / 255, per channel (RGBA)."""
    out = bytearray(len(img.data))
    luts = []
    for ch in range(4):
        b, w = black[ch], white[ch]
        luts.append(bytes(max(0, min(255, (b * 255 + (w - b) * v + 127) // 255)) for v in range(256)))
    for ch in range(4):
        out[ch::4] = img.data[ch::4].translate(luts[ch])
    return Image(img.w, img.h, out)


def over(dst, src, x=0, y=0):
    """Alpha-composites src onto dst at (x, y)."""
    for yy in range(src.h):
        dy = y + yy
        if not 0 <= dy < dst.h:
            continue
        for xx in range(src.w):
            dx = x + xx
            if not 0 <= dx < dst.w:
                continue
            s = (yy * src.w + xx) * 4
            a = src.data[s + 3]
            if not a:
                continue
            d = (dy * dst.w + dx) * 4
            if a == 255:
                dst.data[d:d + 4] = src.data[s:s + 4]
                continue
            da = dst.data[d + 3]
            oa = a + da * (255 - a) // 255
            for k in range(3):
                dst.data[d + k] = min(255, (src.data[s + k] * a + dst.data[d + k] * da * (255 - a) // 255) // max(1, oa))
            dst.data[d + 3] = oa


def flip_h(img):
    out = Image(img.w, img.h)
    s = img.w * 4
    for y in range(img.h):
        row = img.data[y * s:(y + 1) * s]
        px = [row[i:i + 4] for i in range(0, s, 4)]
        out.data[y * s:(y + 1) * s] = b"".join(reversed(px))
    return out


def quadrant(img, k, overlap=2):
    """One quarter of an icon: the part of it in quadrant k, the rest cleared. The game's heart gauge
    is a sweep from the top, clockwise (PaHeartTraceGaugeSlim_00_GaugeRatio turns its half masks
    0 to 180 degrees, the right half first), so quarter 1 is top right, 2 bottom right, 3 bottom
    left, 4 top left. Each reaches `overlap` pixels past the middle lines, so no seam shows between
    quarters drawn side by side."""
    out = Image(img.w, img.h)
    s = img.w * 4
    hx, hy = img.w // 2, img.h // 2
    x0, x1 = (hx - overlap, img.w) if k in (1, 2) else (0, hx + overlap)
    y0, y1 = (0, hy + overlap) if k in (1, 4) else (hy - overlap, img.h)
    for y in range(y0, y1):
        out.data[y * s + x0 * 4:y * s + x1 * 4] = img.data[y * s + x0 * 4:y * s + x1 * 4]
    return out


def trimmed(img, min_alpha=16):
    """The icon cropped to its visible part (the game's textures keep an empty margin), so a row of
    them sits close together."""
    xs = [x for x in range(img.w) if max(img.data[3 + 4 * (y * img.w + x)] for y in range(img.h)) >= min_alpha]
    ys = [y for y in range(img.h) if max(img.row(y)[3::4]) >= min_alpha]
    if not xs or not ys:
        return img
    return img.crop(xs[0], ys[0], xs[-1] - xs[0] + 1, ys[-1] - ys[0] + 1)


def greyed(img, grey=(112, 112, 112), alpha=0.7):
    """The icon's shape in a neutral grey, for a quarter that is missing."""
    out = Image(img.w, img.h)
    for i in range(0, len(img.data), 4):
        a = img.data[i + 3]
        if a:
            out.data[i:i + 4] = bytes(grey + (int(a * alpha),))
    return out


def window(corner, fill, inner=8):
    """A 9-slice image the way the game's one-frame windows are drawn: the
    top-left corner texture mirrored to the four corners, its inner edge
    stretched along the sides, the content color in the middle.
    corner: a tinted Image or None; fill: RGBA or None. Returns (Image, slice)."""
    if corner is not None:
        corner = trim_outer(corner)
    cw = corner.w if corner else 8
    ch = corner.h if corner else 8
    W, H = 2 * cw + inner, 2 * ch + inner
    out = Image(W, H)
    if fill is not None and fill[3]:
        px = bytes(fill)
        x0, y0 = (cw, ch) if corner is not None else (0, 0)
        for y in range(y0, H - y0):
            out.data[(y * W + x0) * 4:(y * W + W - x0) * 4] = px * (W - 2 * x0)
    if corner is not None:
        lt = corner
        rt = flip_h(corner)
        lb = corner.flip_v()
        rb = flip_h(lb)
        # sides: the corner's last column / row, stretched
        top = Image(inner, ch)
        left = Image(cw, inner)
        for y in range(ch):
            p = lt.data[(y * cw + cw - 1) * 4:(y * cw + cw) * 4]
            top.data[y * inner * 4:(y + 1) * inner * 4] = bytes(p) * inner
        for y in range(inner):
            left.data[y * cw * 4:(y + 1) * cw * 4] = lt.data[(ch - 1) * cw * 4:ch * cw * 4]
        layers = [(lt, 0, 0), (rt, W - cw, 0), (lb, 0, H - ch), (rb, W - cw, H - ch),
                  (top, cw, 0), (top.flip_v(), cw, H - ch), (left, 0, ch), (flip_h(left), W - cw, ch)]
        for img, x, y in layers:
            over(out, img, x, y)
    return out, [cw, ch, cw, ch]


def trim_outer(corner, min_alpha=16):
    """Drops the corner texture's empty outer margin (top rows, left columns),
    so the visible frame starts at the image edge, as the app expects."""
    a = corner.data[3::4]
    top = 0
    while top < corner.h - 1 and max(a[top * corner.w:(top + 1) * corner.w]) < min_alpha:
        top += 1
    left = 0
    while left < corner.w - 1 and max(a[y * corner.w + left] for y in range(corner.h)) < min_alpha:
        left += 1
    if top or left:
        corner = corner.crop(left, top, corner.w - left, corner.h - top)
    return corner


def scaled(img, f):
    from ..image import resize
    return resize(img, max(1, round(img.w * f)), max(1, round(img.h * f)))


def pin_art(icon, shadow, icon_px, shadow_px, cap=1.5):
    """A map marker the way its layout stacks it: the soft shadow under the picture, both centered. `icon` and `shadow`
    are tinted Images; `icon_px` and `shadow_px` are the sizes the layout draws them at (pane size times scale), so
    the shadow keeps its proportion to the picture. Drawn at the picture's own pixels; the canvas is the shadow's
    size but at most `cap` times the picture (a shadow wider than that is faint at its edge, and a smaller canvas
    keeps the picture large in the app's fixed marker box). `shadow` may be None."""
    k = icon.w / icon_px
    side = icon.w
    if shadow is not None:
        side = max(icon.w, min(round(shadow_px * k), round(icon.w * cap)))
    out = Image(side, side)
    if shadow is not None:
        sw = max(1, round(shadow_px * k))
        sh = resize(shadow, sw, sw) if sw != shadow.w else shadow
        over(out, sh, (side - sh.w) // 2, (side - sh.h) // 2)
    over(out, icon, (side - icon.w) // 2, (side - icon.h) // 2)
    return out


def stepped(pattern, frame):
    """The texture a TexPattern animation shows at a frame: its last key at or before it (the game holds a
    texture until the next key). `pattern` is bflan.texture_pattern's list of (frame, name)."""
    best = None
    for f, name in sorted(pattern):
        if f <= frame:
            best = name
    return best


class Builder:
    def __init__(self, src, out_dir):
        self.src, self.dir = src, out_dir
        self.images = {}
        self.sources = {}

    def mat_layer(self, layout, mat, anim=None, frame=0, texture=None, alpha=None):
        black, white, texs = self.src.material(layout, mat, anim, frame)
        if alpha is not None:
            white = white[:3] + (alpha,)
        tex = texture or (texs[0] if texs else None)
        return tint(self.src.texture(tex), black, white) if tex else None, white, tex

    def put(self, name, img, src, slice_=None, scale=None, anchor=None, blank=False):
        """blank: the image is meant to be empty (marked "blank" in theme.json, so check() accepts it)."""
        fn = name + ".png"
        if img.is_blank() and not blank:
            raise ValueError("image %s is fully transparent (%s)" % (name, src))
        write_png(os.path.join(self.dir, fn), img, 9, alpha=True)
        e = {"file": fn, "size": [img.w, img.h]}
        if blank:
            e["blank"] = True
        if slice_:
            e["slice"] = slice_
        if scale:
            e["scale"] = scale
        if anchor:
            e["anchor"] = anchor
        self.images[name] = e
        self.sources[name] = src

    def win(self, name, parts, src):
        """parts: list of (layout, corner material, center material or None, anim, frame, alpha)."""
        base = None
        sl = None
        for layout, lt, c, anim, frame, alpha in parts:
            corner, _w, _t = self.mat_layer(layout, lt, anim, frame, alpha=alpha)
            fill = None
            if c:
                _b, fw, _ = self.src.material(layout, c, anim, frame)
                fill = fw if alpha is None else fw[:3] + (alpha,)
            img, s = window(corner, fill)
            if base is None:
                base, sl = img, s
            else:
                if (img.w, img.h) != (base.w, base.h):
                    pad = Image(base.w, base.h)
                    over(pad, img, (base.w - img.w) // 2, (base.h - img.h) // 2)
                    img = pad
                over(base, img)
        self.put(name, base, src, sl)

    def icon(self, name, layers, src, size=None):
        """layers: list of tinted Images, drawn centered on each other."""
        W = max(i.w for i in layers)
        H = max(i.h for i in layers)
        out = Image(W, H)
        for i in layers:
            over(out, i, (W - i.w) // 2, (H - i.h) // 2)
        if size and (out.w, out.h) != (size, size):
            out = scaled(out, size / max(out.w, out.h))
        self.put(name, out, src)

    def marker(self, name, layout, icon, shadow=None, icon_tex=None, shadow_tex=None, anim=None, frame=0,
               anchor=(0.5, 0.5), note=""):
        """A map marker the way its layout draws it: the picture pane `icon` (its material's colors, at an animation
        frame if `anim`; its texture or `icon_tex`) over the shadow pane `shadow`, each at the size its pane gives
        (size times scale) and at its pane alpha (the layout's own, not an animation's). Centered on the map
        point (`anchor`: the fractions of the image where the point is)."""
        panes = {p["name"]: p for p in bflyt.panes(self.src.arc.get("blyt/%s.bflyt" % layout))}

        def draw(pane, tex, anim_=None):
            black, white, texs = self.src.material(layout, pane, anim_, frame)
            p = panes[pane]
            white = white[:3] + (white[3] * p["alpha"] // 255,)
            tex = tex or texs[0]
            return tint(self.src.texture(tex), black, white), p["size"][0] * p["scale"][0], tex
        pic, pic_px, ptex = draw(icon, icon_tex, anim)
        sh, sh_px, stex = draw(shadow, shadow_tex) if shadow else (None, 0, None)
        self.put(name, pin_art(pic, sh, pic_px, sh_px), "%s %s%s%s" % (
            layout, icon, " over " + shadow if shadow else "", " (%s)" % note if note else ""), anchor=list(anchor))


# The pause menu's item tiles and description panel (PaIconBtn_00 and the PaPauseInfoParam* layouts). A tile's
# effect mark is the part PaIconBtnSpIcon_00, whose picture and color the animation PaIconBtnSpIcon_00_TexPattern
# picks per frame; the frames of the effects (by the module's effect kinds, read off the textures):
TILE_FX_FRAMES = {"extra_hearts": 1, "cold_resist": 2, "heat_resist": 3, "shock_resist": 4, "speed": 5,
                  "attack_up": 6, "defense_up": 7, "stealth": 8, "extra_stamina": 0, "stamina": 18, "fire_resist": 19}
SPICON = "PaIconBtnSpIcon_00"
TEXPATTERN = SPICON + "_TexPattern"


def _pane(panes, name, nth=0):
    return [p for p in panes if p["name"] == name][nth]


POWER_PART = "PaIconParamLB_00"
# The burst icon (x2, x3, x5) of a bow, the picture the part's animation PaIconParamLB_00_Number picks per frame.
BURST_FRAMES = {2: 1, 3: 2, 5: 3}


def power_part(b, src, par, param):
    """The tile's power badge (Pa_Param_00, the part PaIconParamLB_00): a black rounded pill (W_SubBase_00) with the
    number in it (T_Num_00, written with "%d" for weapons, bows, shields and armor), the burst icon of a bow above its
    right end (P_NumberIcon_00), and for materials and food the heart (the existing `heart`). Makes the pill and the
    burst icons as theme images and returns the part's tileLayout entry (positions as the other entries: `at`).
    The number is drawn in the text material's color with no change for a modified value: the game adds the modifier
    to the base power (the tile code) and marks the modification with the effect mark top left instead."""
    pill = _pane(param, "W_SubBase_00")
    num = _pane(param, "T_Num_00")
    mark = _pane(param, "P_NumberIcon_00")
    lay = src.layout(POWER_PART)
    box = bflyt.text_boxes(src.arc.get("blyt/%s.bflyt" % POWER_PART))["T_Num_00"]
    base = par["pos"]
    tw, th = (int(v) for v in _pane(bflyt.panes(src.arc.get("blyt/PaIconBtn_00.bflyt")), "W_BaseLine_00")["size"])

    def at(pos, size):
        cx, cy = base[0] + pos[0], base[1] + pos[1]
        return {"center": [round(cx, 1), round(cy, 1)], "size": [round(size[0], 1), round(size[1], 1)],
                "topLeft": [round(tw / 2 + cx - size[0] / 2, 1), round(th / 2 - cy - size[1] / 2, 1)]}
    # The pill: the window's vertex colors are black (the material's white is the color it is multiplied with), its
    # corner texture CornerR3_00 and, over it, the faint outline W_BaseLine_00 (pane alpha 8 of 255).
    black = (0, 0, 0, 0)
    corner = tint(src.texture("CornerR3_00^s"), black, (0, 0, 0, 255))
    img, sl = window(corner, (0, 0, 0, 255))
    line = _pane(param, "W_BaseLine_00")
    outline, _s = window(tint(src.texture("CornerLineR2_00^s"), black, (255, 255, 255, line["alpha"])), None)
    over(img, outline)
    b.put("tilePowerPill", img, "%s W_SubBase_00 (black, CornerR3_00) + W_BaseLine_00 (alpha %d)" % (POWER_PART, line["alpha"]), sl)
    pattern = bflan.texture_pattern(src.arc.get("anim/%s_Number.bflan" % POWER_PART))["P_NumberIcon_00"]
    by_frame = {int(f): t for f, t in pattern}
    for shots, frame in BURST_FRAMES.items():
        blk, wht, _t = src.material(POWER_PART, "P_NumberIcon_00")
        b.icon("tileBurst_%d" % shots, [tint(src.texture(by_frame[frame]), blk, wht)],
               "%s P_NumberIcon_00 at %s_Number frame %d (%s)" % (POWER_PART, POWER_PART, frame, by_frame[frame]))
    m = lay.materials[box["material"]]
    color = tuple(m.white[i] * box["top"][i] // 255 for i in range(4))
    return {
        "pill": at(pill["pos"], pill["size"]),
        "number": at(num["pos"], num["size"]),
        "burst": at(mark["pos"], [mark["size"][0] * mark["scale"][0], mark["size"][1] * mark["scale"][1]]),
        "fontSize": [round(box["fontSize"][0], 1), round(box["fontSize"][1], 1)], "color": hexcolor(color),
        "align": "center" if box["position"][0] == 0 else "left" if box["position"][0] == 1 else "right",
        "italic": box["tilt"] > 0,
        "note": "the number (T_Num_00) is centered in its pane inside the pill; weapons, bows (attack), shields "
                "(guard) and armor (defense); a bow with a burst of 2, 3 or 5 shots also shows tileBurst_N; "
                "the same style for a modified value (the game shows base + modifier in one number)",
    }


def info_art(b, src, problems):
    """Tile and description art, and where the game puts it in a tile (theme.json "tileLayout", "descLayout")."""
    arc = src.arc
    pattern = bflan.texture_pattern(arc.get("anim/%s.bflan" % TEXPATTERN))["P_Icon_00"]
    by_frame = {int(f): t for f, t in pattern}
    names = {}
    for kind, frame in TILE_FX_FRAMES.items():
        tex = by_frame[frame]
        black, white, _t = src.material(SPICON, "P_Icon_00", TEXPATTERN, frame)
        img = tint(src.texture(tex), black, white)
        why = "%s P_Icon_00 at %s frame %d (%s)" % (SPICON, TEXPATTERN, frame, tex)
        b.icon("tileFx_" + kind, [img], why)
        # the description row draws the same part, once per level
        b.images["descFx_" + kind] = dict(b.images["tileFx_" + kind])
        b.sources["descFx_" + kind] = why + ", the same part in PaPauseInfoParamCook_00 Pa_SpIcon_00..02"
        names[kind] = frame
    # the layout's own color for the mark is a dark red (64, 3, 3); the game's tile shows it in the red of the
    # description's hearts (the reference recording), so that material colors the tile's picture
    black, white, _t = src.material("PaPauseInfoParam_04", "P_Icon_00")
    b.icon("tileHeart", [tint(src.texture("Nt_HeartNewS_00^d"), black, white)],
           "PaIconParamLB_00 P_HeartMark_00's picture (Nt_HeartNewS_00) in PaPauseInfoParam_04 P_Icon_00's red")
    # description row: hearts (PaPauseInfoParam_04), yellow hearts and the clock (PaPauseInfoParamCook_00)
    black, white, _t = src.material("PaPauseInfoParam_04", "P_Icon_00")
    full = tint(src.texture("Nt_HeartNew_00^f"), black, white)
    b.icon("descHeart", [full], "PaPauseInfoParam_04 P_Icon_00 (Nt_HeartNew_00)")
    t = trimmed(full)
    for k in range(1, 5):
        b.icon("descHeartQuarter%d" % k, [quadrant(t, k)],
               "PaPauseInfoParam_04 P_Icon_00, quarter %d of 4, clockwise from the top right" % k)
    black, white, _t = src.material("PaPauseInfoParam_04", "P_IconInv_00")
    b.icon("descHeartNone", [tint(src.texture("Nt_HeartNew_00^f"), black, white)],
           "PaPauseInfoParam_04 P_IconInv_00 (the heart of an item that restores none)")
    black, white, _t = src.material("PaPauseInfoParamCook_00", "P_ExHeart_00")
    b.icon("descHeartExtra", [tint(src.texture("Nt_HeartNew_00^f"), black, white)],
           "PaPauseInfoParamCook_00 P_ExHeart_00 (the yellow heart of an extra-hearts dish)")
    black, white, _t = src.material("PaPauseInfoParamCook_00", "P_ClockIcon_00")
    b.icon("descTimer", [tint(src.texture("Nt_ClockIcon_00^s"), black, white)],
           "PaPauseInfoParamCook_00 P_ClockIcon_00 (Nt_ClockIcon_00)")
    # where things are (the game's own pane positions; y is up, the origin the center of the tile / row)
    tile = bflyt.panes(arc.get("blyt/PaIconBtn_00.bflyt"))
    param = bflyt.panes(arc.get("blyt/PaIconParamLB_00.bflyt"))
    sp = bflyt.panes(arc.get(  "blyt/%s.bflyt" % SPICON))
    cook = bflyt.panes(arc.get("blyt/PaPauseInfoParamCook_00.bflyt"))
    hrt = bflyt.panes(arc.get("blyt/PaPauseInfoParam_04.bflyt"))
    base = _pane(tile, "W_BaseLine_00")
    tw, th = (int(v) for v in base["size"])

    def at(center, size):
        cx, cy = center
        return {"center": [round(cx, 1), round(cy, 1)], "size": [round(size[0], 1), round(size[1], 1)],
                "topLeft": [round(tw / 2 + cx - size[0] / 2, 1), round(th / 2 - cy - size[1] / 2, 1)]}
    icon = _pane(tile, "Pa_Icon_00")
    spp = _pane(tile, "Pa_SpIcon_00")
    pic = _pane(sp, "P_Icon_00")
    hm = _pane(param, "P_HeartMark_00")
    par = _pane(tile, "Pa_Param_00")
    off = _pane(param, "N_HeartMarkOff_00")
    heart_center = (par["pos"][0] + off["t"][0] + hm["t"][0], par["pos"][1] + off["t"][1] + hm["t"][1])
    kak = _pane(tile, "T_Kakeru_00")
    num = _pane(tile, "T_ItemNum_00")
    layout = {
        "size": [tw, th], "unit": "px, y up from the tile's center; topLeft is from the tile's top-left corner, y down",
        "icon": at(icon["pos"], icon["size"]),
        "effect": at((spp["pos"][0] + pic["t"][0], spp["pos"][1] + pic["t"][1]), pic["size"]),
        "heart": at(heart_center, [hm["size"][0] * hm["scale"][0], hm["size"][1] * hm["scale"][1]]),
        "count": {"times": at(kak["pos"], kak["size"]), "number": at(num["pos"], num["size"]),
                  "align": "left", "note": "text panes of the pane size, the text starts at their left edge"},
    }
    layout["power"] = power_part(b, src, par, param)
    b.layout = {"tileLayout": layout}
    clock = _pane(cook, "P_ClockIcon_00")
    time = _pane(cook, "T_CookTime_00")
    sp0, sp1 = _pane(cook, "Pa_SpIcon_00"), _pane(cook, "Pa_SpIcon_01")
    h0, h1 = _pane(hrt, "P_Icon_00"), _pane(hrt, "P_Icon_01")
    exh = _pane(cook, "P_ExHeart_00")
    b.layout["descLayout"] = {
        "unit": "px; one row, x to the right, y up; the offsets are between the neighbours in the game's panes",
        "heart": {"size": [h0["size"][0], h0["size"][1]], "step": round(h1["t"][0] - h0["t"][0], 1)},
        "effect": {"size": [pic["size"][0], pic["size"][1]], "step": round(sp1["t"][0] - sp0["t"][0], 1),
                   "note": "one icon per effect level (1 to 3), the later ones over the earlier"},
        "extraHeart": {"size": [exh["size"][0], exh["size"][1]]},
        "timer": {"icon": [round(clock["size"][0] * clock["scale"][0], 1), round(clock["size"][1] * clock["scale"][1], 1)],
                  "textOffset": round(time["t"][0] - clock["t"][0], 1), "format": "m:ss"},
    }
    return names


def build(romfs, out_dir, log=print):
    src = Source(romfs)
    tmp = os.path.join(out_dir, "theme.tmp")
    final = os.path.join(out_dir, "theme")
    if os.path.exists(tmp):
        shutil.rmtree(tmp)
    os.makedirs(tmp)
    b = Builder(src, tmp)
    colors, csrc, problems = {}, {}, []
    for name, spec in COLORS.items():
        layout, mat, anim, frame = spec[:4]
        try:
            black, white, _ = src.material(layout, mat, anim, frame)
            if len(spec) > 4:
                white = white[:3] + (spec[4],)
            colors[name] = hexcolor(white)
            csrc[name] = "%s:%s%s%s" % (layout, mat, " (%s frame %d)" % (anim, frame) if anim else "",
                                        " (alpha %d)" % spec[4] if len(spec) > 4 else "")
        except Exception as ex:
            problems.append("color %s: %s" % (name, ex))

    def attempt(label, fn):
        try:
            fn()
        except Exception as ex:
            problems.append("%s: %s" % (label, ex))

    # Frames (9-slices). Inventory slot: PaIconBtn_00, normal and selected (its _Select animation).
    P = "PaIconBtn_00"
    attempt("slot", lambda: b.win("slot", [(P, "W_Base_01LT", "W_Base_01C", None, 0, None),
                                         (P, "W_BaseLine_00LT", None, None, 0, None)],
                                  "PaIconBtn_00 W_Base_01 + W_BaseLine_00"))
    attempt("slotPressed", lambda: b.win("slotPressed", [(P, "W_Base_01LT", "W_Base_01C", "PaIconBtn_00_Select", 1, None),
                                                       (P, "W_BaseLine_00LT", None, "PaIconBtn_00_Select", 1, None)],
                                         "PaIconBtn_00 W_Base_01 + W_BaseLine_00 at PaIconBtn_00_Select frame 1"))
    attempt("slotEquipped", lambda: b.win("slotEquipped", [(P, "W_Equip_02LT", "W_Equip_02C", None, 0, None),
                                                         (P, "W_BaseLine_00LT", None, None, 0, None)],
                                          "PaIconBtn_00 W_Equip_02 + W_BaseLine_00"))
    # The cursor: four corner brackets (Nt_CursorS_00), PaIconBtn_00 Window_00LT colors, no fill.
    attempt("select", lambda: b.win("select", [(P, "Window_00LT", None, None, 0, None)],
                                    "PaIconBtn_00 Window_00LT (Nt_CursorS_00)"))
    C = "PaCommonBtnThin_00"
    attempt("button", lambda: b.win("button", [(C, "W_Base_01LT", "W_Base_01C", None, 0, None),
                                             (C, "W_BaseLine_02LT", None, None, 0, None)],
                                    "PaCommonBtnThin_00 W_Base_01 + W_BaseLine_02"))
    attempt("buttonPressed", lambda: b.win("buttonPressed", [(C, "W_Base_00LT", "W_Base_00C", None, 0, None),
                                                           (C, "W_BaseLine_01LT", None, None, 0, None)],
                                           "PaCommonBtnThin_00 W_Base_00 + W_BaseLine_01"))
    attempt("buttonPrimary", lambda: b.win("buttonPrimary", [(C, "W_Decide_00LT", "W_Decide_00C", None, 0, 255)],
                                           "PaCommonBtnThin_00 W_Decide_00 (shown at full alpha)"))
    M = "PaAppMapStampListBtn_00"
    attempt("mapButton", lambda: b.win("mapButton", [(M, "W_Base_01LT", "W_Base_01C", None, 0, None),
                                                   (M, "W_BaseLine_03LT", None, None, 0, None)],
                                       "PaAppMapStampListBtn_00 W_Base_01 + W_BaseLine_03"))
    attempt("mapButtonPressed", lambda: b.win("mapButtonPressed", [(M, "W_Base_00LT", "W_Base_00C", None, 0, None),
                                                                 (M, "W_BaseLine_00LT", None, None, 0, None)],
                                              "PaAppMapStampListBtn_00 W_Base_00 + W_BaseLine_00"))
    attempt("mapButtonActive", lambda: b.win("mapButtonActive", [(M, "W_Decide_00LT", "W_Decide_00C", None, 0, None)],
                                             "PaAppMapStampListBtn_00 W_Decide_00"))
    attempt("panel", lambda: b.win("panel", [(P, "W_Base_01LT", "W_Base_01C", None, 0, None)],
                                   "PaIconBtn_00 W_Base_01"))
    attempt("dialog", lambda: b.win("dialog", [(M, "W_Base_01LT", "W_Base_01C", None, 0, None),
                                             (M, "W_BaseLine_00LT", None, None, 0, None)],
                                    "PaAppMapStampListBtn_00 W_Base_01 + W_BaseLine_00"))
    attempt("tab", lambda: b.win("tab", [(C, "W_Base_01LT", "W_Base_01C", None, 0, None)],
                                 "PaCommonBtnThin_00 W_Base_01"))
    # The app draws the chosen tab's label in litText, so the chosen tab is lit (W_Decide) like a primary button.
    attempt("tabActive", lambda: b.win("tabActive", [(C, "W_Decide_00LT", "W_Decide_00C", None, 0, 255)],
                                       "PaCommonBtnThin_00 W_Decide_00 (shown at full alpha)"))
    attempt("tabPressed", lambda: b.win("tabPressed", [(C, "W_Base_00LT", "W_Base_00C", None, 0, None)],
                                        "PaCommonBtnThin_00 W_Base_00"))

    def category_frames():
        # The pause menu's category tab: an icon with corner lines (Nt_PauseCorner_00) when chosen.
        black, white, _ = src.material("PaCategoryBtnS_00", "P_Line_00")
        corner = tint(src.texture("Nt_PauseCorner_00^s"), black, white)
        corner = scaled(corner, 0.5)
        black, white, _ = src.material("PaCommonBtnThin_00", "W_Decide_00LT")
        # The app draws the chosen category's label in litText and its icon in the icon color, so the
        # frame is the lit color at 40% alpha (our choice of alpha, so both stay readable) with the
        # game's corner lines on top.
        lit = tint(src.texture("CornerR3_00^s"), black, white[:3] + (102,))
        _b, fill, _ = src.material("PaCommonBtnThin_00", "W_Decide_00C")
        lines, sl = window(corner, None)
        img, _ = window(lit, fill[:3] + (102,), inner=lines.w - 2 * trim_outer(lit).w)
        over(img, lines)
        b.put("categoryTabActive", img, "PaCommonBtnThin_00 W_Decide_00 at 40% alpha + PaCategoryBtnS_00 P_Line_00 "
              "(Nt_PauseCorner_00, half size)", sl)
        img2, sl2 = window(corner, None)
        b.put("categoryTabCorners", img2, "PaCategoryBtnS_00 P_Line_00 (Nt_PauseCorner_00), half size: the game's own chosen-category look", sl2)
        clear, sl3 = window(None, None)
        b.put("categoryTab", clear, "PaCategoryBtnS_00: no frame when not chosen", sl3, blank=True)
    attempt("categoryTab", category_frames)

    # Icons
    for cat, tex in CATEGORY_ICONS.items():
        def one(cat=cat, tex=tex):
            black, white, _ = src.material("PaCategoryBtnS_00", "P_Icon_00")
            b.icon("icon_" + cat, [tint(src.texture(tex), black, white)], "PaCategoryBtnS_00 P_Icon_00 with %s" % tex)
        attempt("icon_" + cat, one)
    for kind, tex in EFFECT_ICONS.items():
        def fx(kind=kind, tex=tex):
            black, white, _ = src.material("PaCategoryBtnS_00", "P_Icon_00")
            b.icon("fx_" + kind, [tint(src.texture(tex), black, white)], "PaCategoryBtnS_00 P_Icon_00 with %s" % tex)
        attempt("fx_" + kind, fx)

    for typ, (layout, mats, anim) in MAP_ICONS.items():
        def one(typ=typ, layout=layout, mats=mats, anim=anim):
            states = [("", anim, 2), ("_off", anim, 0)] if anim else [("", None, 0)]
            for suffix, an, fr in states:
                layers = []
                for m in mats:
                    img, _w, tex = b.mat_layer(layout, m, an, fr)
                    if img is not None:
                        layers.append(img)
                b.icon("map_" + typ + suffix, layers,
                       "%s %s%s" % (layout, "+".join(mats), " at %s frame %d" % (an, fr) if an else ""))
            if not anim:
                b.images["map_" + typ + "_off"] = dict(b.images["map_" + typ])
                b.sources["map_" + typ + "_off"] = b.sources["map_" + typ] + " (one look for both states)"
        attempt("map_" + typ, one)

    def pins():
        img, _w, _t = b.mat_layer("PaMapIconBtn_00", "P_Icon_09")
        b.icon("pin_pin", [img], "PaMapIconBtn_00 P_Icon_09 (Nt_MapPinNewFL_00)")
        black, white, _ = src.material("PaMapIconBtn_00", "P_Stamp_00")
        for name, tex in PIN_ICONS.items():
            b.icon("pin_" + name, [tint(src.texture(tex), black, white)], "PaMapIconBtn_00 P_Stamp_00 with %s" % tex)
    attempt("pins", pins)

    def markers():
        L = "PaMapIconBtn_00"
        for name, (sh, ic) in MARKER_PINS.items():
            attempt("pin_" + name, lambda name=name, sh=sh, ic=ic: b.marker("pin_" + name, L, ic, sh, note="N_MapPin group"))
        pat = bflan.texture_pattern(src.arc.get("anim/%s_TexPattern.bflan" % L))
        for i, fr in enumerate(MARKER_STAMP_FRAMES):
            attempt("pin_stamp_%d" % i, lambda i=i, fr=fr: b.marker(
                "pin_stamp_%d" % i, L, "P_Stamp_00", "P_StampSh_00", icon_tex=stepped(pat["P_Stamp_00"], fr),
                shadow_tex=stepped(pat["P_StampSh_00"], fr), note="%s_TexPattern frame %d" % (L, fr)))
        attempt("pin_death", lambda: b.marker("pin_death", L, "P_IconDead_00", note="Nt_MapDeadIconL_00 in red"))
        attempt("pin_challenge", lambda: b.marker("pin_challenge", L, "P_Icon_08", "P_Sh_07", note="N_IconChallenge_00"))
        # PointGuide is the part Pa_MapIconPointGuide_00 of PaMapIcon_00, which instantiates PaMapIconChallenge_00 with
        # no override: that layout's own ring.
        attempt("pin_guide", lambda: b.marker("pin_guide", "PaMapIconChallenge_00", "P_Icon_00", "P_Sh_00"))

        def medallion():
            b.images["pin_medallion"] = dict(b.images["map_travel_medallion"], anchor=[0.5, 0.5])
            b.sources["pin_medallion"] = b.sources["map_travel_medallion"]
        attempt("pin_medallion", medallion)
    markers()

    attempt("player", lambda: b.icon("player", [b.mat_layer("PaMapIconPlayer_00", "P_IconSh_00")[0],
                                                b.mat_layer("PaMapIconPlayer_00", "P_Icon_00")[0]],
                                     "PaMapIconPlayer_00 P_IconSh_00 + P_Icon_00"))
    attempt("heart", lambda: b.icon("heart", [b.mat_layer("PaHeartTraceGaugeSlim_00", "P_Full_01")[0]],
                                    "PaHeartTraceGaugeSlim_00 P_Full_01 (Nt_HeartNew_00)"))
    attempt("heartEmpty", lambda: b.icon("heartEmpty", [b.mat_layer("PaHeartTraceGaugeSlim_00", "Nt_HeartNewEmpty_00")[0]],
                                         "PaHeartTraceGaugeSlim_00 Nt_HeartNewEmpty_00"))
    def heart_pieces():
        # The HUD heart in pieces (without its empty margin): four quarters (to draw over the grey heart, the filled ones in order)
        # and the grey heart for what is missing.
        full = trimmed(b.mat_layer("PaHeartTraceGaugeSlim_00", "P_Full_01")[0])
        for k in range(1, 5):
            b.icon("heartQuarter%d" % k, [quadrant(full, k)],
                   "PaHeartTraceGaugeSlim_00 P_Full_01 (Nt_HeartNew_00), quarter %d of 4, clockwise from the top" % k)
        b.icon("heartMissing", [greyed(full)], "PaHeartTraceGaugeSlim_00 P_Full_01 (Nt_HeartNew_00) in grey")
    attempt("heartPieces", heart_pieces)
    attempt("stamina", lambda: b.icon("stamina", [b.mat_layer("PaGanbariGauge_01", "P_FullL_00")[0]],
                                      "PaGanbariGauge_01 P_FullL_00 (Nt_GanbariLnnFull_00)"))
    attempt("rupee", lambda: b.icon("rupee", [b.mat_layer("PauseMenuInfo_00", "P_Icon_00")[0]],
                                    "PauseMenuInfo_00 P_Icon_00 (Nt_RupeeIconNew_00)"))

    attempt("tileInfo", lambda: info_art(b, src, problems))

    fonts = {}
    try:
        from .. import fonts as fontmod
        fonts = fontmod.build(romfs, tmp, log)
    except Exception as ex:
        problems.append("fonts: %s" % ex)

    doc = {"version": 1, "source": "BotW RomFS (owner's dump): Layout/Common.sblarc",
           "colors": colors, "fonts": fonts, "images": b.images,
           "colorSources": csrc, "imageSources": b.sources}
    doc.update(getattr(b, "layout", {}))
    if problems:
        doc["problems"] = problems
    with open(os.path.join(tmp, "theme.json"), "w") as fh:
        json.dump(doc, fh, indent=1)
    if os.path.exists(final):
        shutil.rmtree(final)
    os.rename(tmp, final)
    for p in problems:
        log("theme: " + p)
    return {"colors": len(colors), "images": len(b.images), "fonts": sorted(fonts), "problems": problems}


def check(out_dir):
    from ..image import png_info, read_png
    d = os.path.join(out_dir, "theme")
    try:
        with open(os.path.join(d, "theme.json")) as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as ex:
        return ["theme/theme.json: %s" % ex]
    probs = []
    if doc.get("version") != 1:
        probs.append("theme.json: version is not 1")
    for p in doc.get("problems", []):
        probs.append("theme.json: build problem: %s" % p)
    import re
    for k, v in doc.get("colors", {}).items():
        if not re.match(r"^#(?:[0-9a-f]{6}|[0-9a-f]{8})$", v):
            probs.append("theme.json: color %s = %r" % (k, v))
    for k, v in doc.get("images", {}).items():
        p = os.path.join(d, v.get("file", ""))
        try:
            with open(p, "rb") as fh:
                w, h, _ = png_info(fh.read(40))
            with open(p, "rb") as fh:
                if read_png(fh.read()).is_blank() and not v.get("blank"):
                    probs.append("theme image %s: fully transparent" % k)
            sl = v.get("slice")
            if sl and (sl[0] + sl[2] > w or sl[1] + sl[3] > h):
                probs.append("theme image %s: slice %s larger than %dx%d" % (k, sl, w, h))
        except (OSError, ValueError) as ex:
            probs.append("theme image %s: %s" % (k, ex))
    if any(k.startswith("tileFx_") for k in doc.get("images", {})) and not (doc.get("tileLayout") and doc.get("descLayout")):
        probs.append("theme.json: tile art without tileLayout / descLayout")
    for k, v in doc.get("fonts", {}).items():
        if not os.path.isfile(os.path.join(d, v.get("file", ""))):
            probs.append("theme font %s: file missing" % k)
    return probs
