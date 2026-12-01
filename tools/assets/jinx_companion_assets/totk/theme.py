"""The game's UI look for totk/1, from the player's RomFS: UI/LayoutArchive/Common.Product.*.blarc holds
the UI layouts (BFLYT), their animations (BFLAN) and every UI texture (timg/__Combined.bntx), the same
kind of archive as BotW's Layout/Common.sblarc, so the BotW helpers (tinting, 9-slice windows, icon
layers) are used with TotK's own layout and material names. Nothing here is a guessed color: each is a
material color of a named pane in a named layout (or a frame of one of its color animations).

Fonts are the game's OpenType fonts (UI text: Rodin, regular and bold; the decorative glyph font),
decoded from the .bfotf files (Font/Font.Nin_NX_NVN.bfarc.zs)."""
import json
import os
import re
import shutil
import struct

from .. import fonts as fontmod
from ..botw import theme as base
from .. import bflan
from ..botw.theme import Builder, Source, hexcolor, quadrant, scaled, stepped, tint, trimmed, greyed, window, over
from .. import bflyt
from . import layout as lt
from ..formats import Sarc
from ..image import Image, write_png

COMMON = "UI/LayoutArchive/Common.Product.140.Nin_NX_NVN.blarc"
FONT_ARC = "Font/Font.Nin_NX_NVN.bfarc"

T = "PaIconBtn_01"
C = "PaCommonBtnThin_00"
M = "PaAppMapStampListBtn_00"
H = "PaHeartGaugeChildGauge_00"

# name: (layout, material, animation or None, frame[, alpha])
COLORS = {
    "background": ("AppMenuBG_00", "P_BG_01", None, 0),
    "surface": ("PaMapTab_00", "P_Base_01", None, 0),
    "panel": (C, "W_Base_01C", None, 0),
    "raised": (C, "W_Base_00C", None, 0),
    "pressed": (C, "W_BaseLine_02C", None, 0),
    "border": (C, "W_BaseLine_03LT", None, 0),
    "borderQuiet": (C, "W_BaseLine_02LT", None, 0),
    "text": (T, "T_Num_00", None, 0),
    "textDim": ("AppMap_00", "T_Text_00", None, 0),
    "accent": ("PaAppMapCursor_00", "T_Name_00", None, 0),
    "select": (C, "W_Decide_00C", None, 0, 255),
    "lit": (C, "W_Decide_00C", None, 0, 255),
    "litText": (T, "P_Base_02", None, 0),
    "icon": (T, "P_CategoryIcon_00", None, 0),
    "danger": (H, "P_Pinch_00", None, 0),
    "heart": (H, "P_HeartNormal_00", None, 0),
    "heartExtra": (H, "P_HeartExtra_00", None, 0),
    "stamina": ("PaStaminaGauge_00", "P_GaugeMain_00", None, 0),
    "good": ("PaStaminaGauge_00", "P_GaugeMain_00", None, 0),
    "bad": (H, "P_HeartNormal_00", None, 0),
    "scrim": (C, "W_Base_01C", None, 0),
    # extras
    "equipped": (T, "P_Equip_00", None, 0),
    "newMark": (C, "T_New_00", None, 0),
    "mapPointOff": ("PaMapIconDungeon_00", "P_Icon_00", None, 0),
    "mapPointOpen": ("PaMapIconDungeon_00", "P_Icon_01", None, 0),
    "mapTown": ("PaMapIconBuilding_00", "P_Icon_00", None, 0),
    "mapPlayer": ("PaMapIconPlayer_00", "P_Icon_01", None, 0),
    "mapStamp": (M, "P_Stamp_00", None, 0),
    "mapName": ("PaMapIconBuilding_00", "P_Icon_00", None, 0),
}

# category icons (inventory tabs): 72 px textures, in the pouch icon color
CATEGORY_ICONS = {
    "weapons": "IconWeapon_72x72^s", "bows": "IconBow_72x72^s", "shields": "IconShield_72x72^s",
    "armor": "IconEquipment_72x72^s", "materials": "IconMaterial_72x72^s", "food": "IconCuisine_72x72^s",
    "key": "IconTreasure_72x72^s", "arrows": "IconArrow_72x72^s",
}

# food effect icons by effect kind (recipes.EFFECT_KINDS): the bonus icons of the pouch
EFFECT_ICONS = {
    "attack_up": "BonusIcon72_AttackCook_00^w", "defense_up": "BonusIcon72_ShieldCook_00^w",
    "cold_resist": "BonusIcon72_Cool_00^s", "heat_resist": "BonusIcon72_Hot_00^s",
    "shock_resist": "BonusIcon72_Elect_00^s", "fire_resist": "BonusIcon72_Fire_00^s",
    "speed": "BonusIcon72_GoGo_00^s", "stealth": "BonusIcon72_Noise_00^s",
    "stamina": "BonusIcon72_Ganbari_00^s", "extra_stamina": "BonusIcon72_GanbariEx_00^w",
    "extra_hearts": "BonusIcon72_Heart_00^s", "life_repair": "BonusIcon72_HeartRepair_00^w",
    "glow": "BonusIcon72_Luminous_00^s", "grip": "BonusIcon72_Slip_00^s", "swim_speed": "BonusIcon72_Swim_00^s",
    "gloom_guard": "BonusIcon72_MiasmaGuard_00^w", "attack_up_hot": "BonusIcon72_AttackHot_00^w",
    "attack_up_cold": "BonusIcon72_AttackCold_00^w", "attack_up_thunderstorm": "BonusIcon72_AttackThun_00^w",
}

# map icons: type -> (layout, [(material, texture override)], color animation or None)
MAP_ICONS = {
    "shrine": ("PaMapIconDungeon_00", [("P_Sh_00", None), ("P_Icon_01", None), ("P_Icon_00", None)], "PaMapIconDungeon_00_Color"),
    "tower": ("PaMapIconTower_00", [("P_Sh_00", None), ("P_IconB_00", None), ("P_IconT_00", None)], "PaMapIconTower_00_Color"),
    "lightroot": ("PaMapIconDungeonCheckPoint_00", [("P_Sh_00", None), ("P_Icon_00", None)], None),
    "cave": ("PaMapIconCave_00", [("P_Stamp_00", None)], None),
    "dragon_tears": ("PaMapIconDragonTears_00", [("P_BtnSh_00", None), ("P_BtnIcon_00", None)], None),
    "stable": ("PaMapIconBuilding_00", [("P_IconSh_00", None), ("P_Icon_00", "MapIconBuildingStableInn_58x58^w")], None),
    "village": ("PaMapIconBuilding_00", [("P_IconSh_00", None), ("P_Icon_00", None)], None),
    "castle": ("PaMapIconBuilding_00", [("P_IconSh_00", None), ("P_Icon_00", "MapIconBuildingCastle_58x58^w")], None),
    "landmark": ("PaMapIconBuilding_00", [("P_IconSh_00", None), ("P_Icon_00", "MapIconBuildingEtc_58x58^w")], None),
    "lab": ("PaMapIconLabo_00", [("P_Sh_00", None), ("P_Icon_00", None)], None),
    "start": ("PaMapIconStartPoint_00", [("P_BtnSh_00", None), ("P_BtnIcon_00", None)], None),
    "korok": ("PaMapIconKorok_00", [("P_Korok_00", None)], None),
    "sage": ("PaMapIconSage_00", [("P_Icon_00", None)], None),
    "warp": ("PaMapIconWarpMarker_00", [("P_Sh_00", None), ("P_Icon_01", None), ("P_Icon_00", None)], None),
}

# layer switcher icons: (shadow texture, icon texture) in PaMapTab_00 P_Icon_00's color
LAYER_ICONS = {
    "sky": ("MapTabIconSh_Sky^s", "MapTabIcon_Sky^s"),
    "surface": ("MapTabIconSh_Ground^s", "MapTabIcon_Ground^s"),
    "depths": ("MapTabIconSh_Cave^s", "MapTabIcon_Cave^s"),
}

# stamps (pins) in the stamp material color
PIN_ICONS = {
    "star": "MapIconStar_72x72^w", "skull": "MapIconSkull_72x72^w", "leaf": "MapIconLeaf_72x72^w",
    "gem": "MapIconOre_72x72^w", "chest": "MapIconTreasureBox_72x72^w", "weapon": "MapIconWeapon_72x72^w",
    "heart": "MapIconHeart_72x72^w", "fairy": "MapIconFairy_72x72^w", "human": "MapIconHuman_72x72^w",
    "square": "MapIconSquare_72x72^w",
}

# Pin colors in the enum's order (Red, Blue, Yellow, Green, Purple, LightBlue) = the frames 0..5 of the animation
# PaAppMapPinBtn_00_Pattern, which switches the pin's pictures (Nt_MapPinNew<N>FL_00 and its shadow) and its
# white colors; the colors it steps through are salmon red, blue, orange-yellow, green, violet and light blue.
PIN_COLORS = ("red", "blue", "yellow", "green", "purple", "lightblue")
# Stamps in the enum's order (Sword, Pot, Human, Rhombus, Heart, Star, TreasureBox, Skull, Leaf, Ore) = the frames
# 0..9 of PaMapIconStamp_00_Pattern (their textures MapIconWeapon, Cuisine, Human, Square, ...).
STAMP_NAMES = ("sword", "pot", "human", "rhombus", "heart", "star", "treasurebox", "skull", "leaf", "ore")

FONT_FILES = {   # theme font name -> (path inside the archive, file name written)
    "body": ("scft/ninP_RodinNTLG-M_DH_003_subset.bfotf", "RodinNTLG-M.otf"),
    "title": ("scft/ninP_RodinNTLG-B_DH_003_subset.bfotf", "RodinNTLG-B.otf"),
    "glyphs": ("scft/Nin-ZeldaGlyphs-v2-Deco.bfotf", "ZeldaGlyphs-v2-Deco.otf"),
}


def font_family(otf):
    """The family name (name id 1, or 16) of an OpenType font, or None."""
    try:
        n = struct.unpack_from(">H", otf, 4)[0]
        for i in range(n):
            tag, _cs, off, _ln = struct.unpack_from(">4sIII", otf, 12 + 16 * i)
            if tag == b"name":
                count, soff = struct.unpack_from(">HH", otf, off + 2)
                best = None
                for k in range(count):
                    pid, _eid, _lid, nid, ln, so = struct.unpack_from(">6H", otf, off + 6 + 12 * k)
                    if nid in (1, 16) and pid in (0, 3):
                        s = otf[off + soff + so:off + soff + so + ln].decode("utf-16-be", "replace")
                        if best is None or nid == 1:
                            best = s
                return best
    except (struct.error, ValueError):
        return None
    return None


def build_fonts(romfs, theme_dir, log):
    fdir = os.path.join(theme_dir, "fonts")
    os.makedirs(fdir, exist_ok=True)
    arc = Sarc(romfs.read(FONT_ARC))
    out = {}
    for name, (member, fn) in FONT_FILES.items():
        otf = fontmod.decode_obfuscated(arc.get(member))
        with open(os.path.join(fdir, fn), "wb") as fh:
            fh.write(otf)
        out[name] = {"file": "fonts/" + fn, "family": font_family(otf) or os.path.splitext(fn)[0],
                     "source": "%s %s (decoded)" % (FONT_ARC, member)}
    return out


# ---- the pause menu's tile and description art, and where the game puts it -------------------------------------------
TILE = "PaIconBtn_01"              # the item tile (148 px); its parts are panes of this layout, not separate layouts
BONUS = "PaBonusIcon_00"           # the effect mark (tile and description): P_Icon_00, a picture per effect by animation
BONUS_PATTERN = BONUS + "_Pattern"
BURST_FRAMES = {2: 2, 3: 3, 5: 4}  # PaIconBtn_01_ParamType frames of P_NumberIcon_00: x2, x3, x5
NORM = 90.0 / 148.0                # the app lays tiles out for 90 px (BotW's size): the layout is scaled to that (below)


def effect_frames(src):
    """{texture: first frame of PaBonusIcon_00_Pattern that shows it}."""
    pat = bflan.texture_pattern(src.arc.get("anim/%s.bflan" % BONUS_PATTERN))["P_Icon_00"]
    out = {}
    for f, tex in sorted(pat):
        out.setdefault(tex, int(f))
    return out


def info_art(b, src, problems):
    """Tile and description art, and where the game puts it (theme.json "tileLayout", "descLayout"): the same keys
    as BotW's builder, from TotK's own layouts. See the module doc of jinx_companion_assets.totk.layout for the pane tree."""
    arc = src.arc
    frames = effect_frames(src)
    names = {}
    for kind, tex in EFFECT_ICONS.items():
        f = frames.get(tex)
        if f is None:
            problems.append("tileFx_%s: %s is in no frame of %s" % (kind, tex, BONUS_PATTERN))
            continue
        black, white, _t = src.material(BONUS, "P_Icon_00", BONUS_PATTERN, f)
        why = "%s P_Icon_00 at %s frame %d (%s)" % (BONUS, BONUS_PATTERN, f, tex)
        b.icon("tileFx_" + kind, [tint(src.texture(tex), black, white)], why)
        b.images["descFx_" + kind] = dict(b.images["tileFx_" + kind])
        b.sources["descFx_" + kind] = why + ", the same part in PaBonusStatus_00 Pa_SpIcon_00..02 (one per level)"
        names[kind] = f
    # the mark of a food that restores hearts: P_HeartMark_00's picture in the red of the description's hearts (as BotW's)
    H4 = "PaPauseInfoParam_04"
    black, white, _t = src.material(H4, "P_Icon_00")
    _b2, _w2, tex = src.material(TILE, "P_HeartMark_00")
    b.icon("tileHeart", [tint(src.texture(tex[0]), black, white)],
           "%s P_HeartMark_00's picture (%s) in %s P_Icon_00's red" % (TILE, tex[0], H4))
    # description row: hearts (PaPauseInfoParam_04), yellow hearts (PaPauseInfoParamCook_00), the armor star, the time
    full = tint(src.texture("Nt_HeartNew_00^f"), black, white)
    b.icon("descHeart", [full], "%s P_Icon_00 (Nt_HeartNew_00)" % H4)
    t = trimmed(full)
    for k in range(1, 5):
        b.icon("descHeartQuarter%d" % k, [quadrant(t, k)],
               "%s P_Icon_00, quarter %d of 4, clockwise from the top right" % (H4, k))
    black, white, _t = src.material(H4, "P_IconInv_00")
    b.icon("descHeartNone", [tint(src.texture("Nt_HeartNew_00^f"), black, white)],
           "%s P_IconInv_00 (the heart of an item that restores none)" % H4)
    black, white, _t = src.material("PaPauseInfoParamCook_00", "P_ExHeart_00")
    b.icon("descHeartExtra", [tint(src.texture("Nt_HeartNew_00^f"), black, white)],
           "PaPauseInfoParamCook_00 P_ExHeart_00 (the yellow heart of an extra-hearts dish)")
    black, white, _t = src.material("PaPauseStar_00", "P_Star_00")
    b.icon("descStar", [tint(src.texture("Nt_StarIcon_00^d"), black, white)],
           "PaPauseStar_00 P_Star_00 (Nt_StarIcon_00): one per armor upgrade level")
    # TotK's description draws the time as text only (PaBonusStatus_00 T_Time_00); the app needs a mark before it, so the
    # game's clock texture is drawn in that text's color
    black, white, _t = src.material("PaBonusStatus_00", "T_Time_00")
    b.icon("descTimer", [tint(src.texture("Nt_ClockIcon_00^s"), black, white)],
           "Nt_ClockIcon_00 in PaBonusStatus_00 T_Time_00's color (the game draws no clock here)")

    # ---- where things are: the tile (148 px, y up from its center), scaled to the app's 90 px tile
    data = arc.get("blyt/%s.bflyt" % TILE)
    tree = lt.tree(data)
    base = lt.find(tree, "P_Base_00")
    tw, th = base["w"], base["h"]

    def at(box):
        cx, cy, w, h = box
        return {"center": [round(cx * NORM, 1), round(cy * NORM, 1)], "size": [round(w * NORM, 1), round(h * NORM, 1)],
                "topLeft": [round((tw / 2 + cx - w / 2) * NORM, 1), round((th / 2 - cy - h / 2) * NORM, 1)]}
    cap = lt.tree(arc.get("blyt/PaPauseIconCapture_00.bflyt"))
    pic = lt.find(cap, "P_IconEdge_00")
    sp = lt.find(tree, "Pa_SpIcon_00")
    bonus = lt.find(lt.tree(arc.get("blyt/%s.bflyt" % BONUS)), "P_Icon_00")
    heart = lt.find(tree, "P_HeartMark_00")
    kak = lt.find(tree, "T_Kakeru_00")
    num = lt.find(tree, "T_ItemNum_00")
    pill = lt.find(tree, "W_ParamBase_00")
    tnum = lt.find(tree, "T_Num_01")
    burst = lt.find(tree, "P_NumberIcon_00")
    power = power_part(b, src, tree, pill, tnum, burst, at)
    b.layout = {"tileLayout": {
        "size": [round(tw * NORM), round(th * NORM)], "gameSize": [tw, th],
        "unit": "px of a 90 px tile: the game's 148 px tile (PaIconBtn_01), every number scaled by 90/148 so the app's fixed-size "
                "count text and pill art fit; y up from the tile's center; topLeft is from the tile's top-left corner, y down",
        "icon": at((0.0, 0.0, pic["size"][0], pic["size"][1])),
        "effect": at((sp["x"], sp["y"], bonus["size"][0], bonus["size"][1])),
        "heart": at((heart["x"], heart["y"], heart["w"], heart["h"])),
        "count": {"times": at(lt.box(kak)), "number": at(lt.box(num)), "align": "left",
                  "note": "text panes of the pane size, the text starts at their left edge"},
        "power": power,
    }}
    # description row: PaPauseInfoParam_04 hearts (P_Icon_00 .. 04, one step apart), PaBonusStatus_00 effect icons
    # (Pa_SpIcon_00 .. 02 in N_SpIconSize_00 / N_On2_00 / N_On3_00), PaPauseInfoParamCook_00 P_ExHeart_00, the star
    hp = lt.tree(arc.get("blyt/%s.bflyt" % H4))
    h0, h1 = lt.find(hp, "P_Icon_00"), lt.find(hp, "P_Icon_01")
    bs = lt.tree(arc.get("blyt/PaBonusStatus_00.bflyt"))
    e1, e2 = lt.find(bs, "N_On2_00"), lt.find(bs, "N_On3_00")
    sp0 = lt.find(bs, "Pa_SpIcon_00")
    cook = lt.tree(arc.get("blyt/PaPauseInfoParamCook_00.bflyt"))
    exh = lt.find(cook, "P_ExHeart_00")
    star = lt.tree(arc.get("blyt/PaPauseStar_00.bflyt"))
    s0, s1 = lt.find(star, "P_Star_00"), lt.find(star, "P_Star_01")
    b.layout["descLayout"] = {
        "unit": "px; one row, x to the right, y up; the offsets are between the neighbours in the game's panes",
        "heart": {"size": [round(h0["w"], 1), round(h0["h"], 1)], "step": round(h1["x"] - h0["x"], 1)},
        "effect": {"size": [round(bonus["size"][0] * sp0["sx"], 1), round(bonus["size"][1] * sp0["sy"], 1)],
                   "step": round(e2["x"] - e1["x"], 1),
                   "note": "one icon per effect level (1 to 3), the later ones over the earlier"},
        "extraHeart": {"size": [round(exh["w"], 1), round(exh["h"], 1)]},
        "star": {"size": [round(s0["w"], 1), round(s0["h"], 1)], "step": round(s1["x"] - s0["x"], 1),
                 "note": "one star per armor upgrade level (descStar)"},
        "timer": {"icon": [20, 20], "textOffset": 7, "format": "m:ss",
                  "note": "ours: the game's description writes the time as text only (T_Time_00), so the gap is not from a pane"},
    }
    return names


def power_part(b, src, tree, pill, tnum, burst, at):
    """The tile's power badge: a black rounded pill (W_ParamBase_00 of PaIconBtn_01) with the number in it (T_Num_01,
    shown for weapons, bows, shields and armor), and above its right end a bow's burst icon (P_NumberIcon_00, the
    picture the animation PaIconBtn_01_ParamType picks: x2, x3, x5). Makes the pill and the burst icons as theme
    images and returns the tileLayout entry. The pill is the narrow one (WeaponType frame 0); the wide one (W_ParamBase_01)
    holds the weapon-type picture beside the number, which the app has no data for."""
    lay = src.layout(TILE)
    box = bflyt.text_boxes(src.arc.get("blyt/%s.bflyt" % TILE))["T_Num_01"]
    # the pill: the window's corner texture in the layout's color (black) and its pane alpha
    _bk, wh, _t = src.material(TILE, "W_ParamBase_00LT")
    corner = scaled(tint(src.texture("IconBtnParamBase_00^t"), (0, 0, 0, 0), (wh[0], wh[1], wh[2], 255)), NORM)
    img, sl = window(corner, (wh[0], wh[1], wh[2], pill["alpha"]))
    b.put("tilePowerPill", img, "%s W_ParamBase_00 (black, IconBtnParamBase_00, pane alpha %d)" % (TILE, pill["alpha"]), sl)
    pat = bflan.texture_pattern(src.arc.get("anim/%s_ParamType.bflan" % TILE))["P_NumberIcon_00"]
    by_frame = {int(f): t for f, t in pat}
    for shots, frame in BURST_FRAMES.items():
        blk, wht, _t = src.material(TILE, "P_NumberIcon_00")
        b.icon("tileBurst_%d" % shots, [tint(src.texture(by_frame[frame]), blk, wht)],
               "%s P_NumberIcon_00 at %s_ParamType frame %d (%s)" % (TILE, TILE, frame, by_frame[frame]))
    m = lay.materials[box["material"]]
    color = tuple(m.white[i] * box["top"][i] // 255 for i in range(4))
    pb = lt.box(pill)
    fs = round(tnum["h"] * NORM, 1)
    return {
        "pill": at(pb), "number": at(lt.box(tnum)), "burst": at((burst["x"], burst["y"], burst["w"], burst["h"])),
        "fontSize": [fs, fs], "color": hexcolor(color), "align": "center", "italic": box["tilt"] > 0,
        "note": "the number (T_Num_01) is centered in its pane inside the pill; weapons, bows (attack), shields (guard) and armor "
                "(defense, its upgrade level is in the actor); a bow with a burst of 2, 3 or 5 shots also shows tileBurst_N; "
                "the same style for a modified value (the game shows base + modifier in one number); fontSize is the text "
                "pane's height",
    }


def broken_hearts(b, src):
    """The gloom-broken heart (PaHeartGaugeChildBreak_00 P_BreakHeart_00: HeartBreakW_00 in the game's violet), whole and in
    quarters like `heart`. The status bar draws it for the hearts the gloom has taken (BreakLife)."""
    black, white, _t = src.material("PaHeartGaugeChildBreak_00", "P_BreakHeart_00")
    full = trimmed(tint(src.texture("HeartBreakW_00^s"), black, white))
    b.icon("heartBroken", [full], "PaHeartGaugeChildBreak_00 P_BreakHeart_00 (HeartBreakW_00)")
    for k in range(1, 5):
        b.icon("heartBrokenQuarter%d" % k, [quadrant(full, k)],
               "PaHeartGaugeChildBreak_00 P_BreakHeart_00, quarter %d of 4, clockwise from the top right" % k)


def build(romfs, out_dir, log=print):
    src = Source(romfs, COMMON)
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
            _black, white, _ = src.material(layout, mat, anim, frame)
            if len(spec) > 4:
                white = white[:3] + (spec[4],)
            colors[name] = hexcolor(white)
            csrc[name] = "%s:%s%s" % (layout, mat, " (alpha %d)" % spec[4] if len(spec) > 4 else "")
        except Exception as ex:
            problems.append("color %s: %s" % (name, ex))

    def attempt(label, fn):
        try:
            fn()
        except Exception as ex:
            problems.append("%s: %s" % (label, ex))

    # frames: the common button and the map stamp button have the same pane names as in BotW
    attempt("button", lambda: b.win("button", [(C, "W_Base_01LT", "W_Base_01C", None, 0, None),
                                             (C, "W_BaseLine_02LT", None, None, 0, None)],
                                    "PaCommonBtnThin_00 W_Base_01 + W_BaseLine_02"))
    attempt("buttonPressed", lambda: b.win("buttonPressed", [(C, "W_Base_00LT", "W_Base_00C", None, 0, None),
                                                           (C, "W_BaseLine_02LT", None, None, 0, None)],
                                           "PaCommonBtnThin_00 W_Base_00 + W_BaseLine_02"))
    attempt("buttonPrimary", lambda: b.win("buttonPrimary", [(C, "W_Decide_00LT", "W_Decide_00C", None, 0, 255)],
                                           "PaCommonBtnThin_00 W_Decide_00 (shown at full alpha)"))
    attempt("tab", lambda: b.win("tab", [(C, "W_Base_01LT", "W_Base_01C", None, 0, None)], "PaCommonBtnThin_00 W_Base_01"))
    attempt("tabActive", lambda: b.win("tabActive", [(C, "W_Decide_00LT", "W_Decide_00C", None, 0, 255)],
                                       "PaCommonBtnThin_00 W_Decide_00 (shown at full alpha)"))
    attempt("tabPressed", lambda: b.win("tabPressed", [(C, "W_Base_00LT", "W_Base_00C", None, 0, None)],
                                        "PaCommonBtnThin_00 W_Base_00"))
    attempt("panel", lambda: b.win("panel", [(C, "W_Base_01LT", "W_Base_01C", None, 0, None)], "PaCommonBtnThin_00 W_Base_01"))
    attempt("mapButton", lambda: b.win("mapButton", [(M, "W_Base_01LT", "W_Base_01C", None, 0, None),
                                                   (M, "W_BaseLine_03LT", None, None, 0, None)],
                                       "PaAppMapStampListBtn_00 W_Base_01 + W_BaseLine_03"))
    attempt("mapButtonPressed", lambda: b.win("mapButtonPressed", [(M, "W_Base_00LT", "W_Base_00C", None, 0, None),
                                                                 (M, "W_BaseLine_00LT", None, None, 0, None)],
                                              "PaAppMapStampListBtn_00 W_Base_00 + W_BaseLine_00"))
    attempt("mapButtonActive", lambda: b.win("mapButtonActive", [(M, "W_Decide_00LT", "W_Decide_00C", None, 0, None)],
                                             "PaAppMapStampListBtn_00 W_Decide_00"))
    attempt("dialog", lambda: b.win("dialog", [(M, "W_Base_01LT", "W_Base_01C", None, 0, None),
                                             (M, "W_BaseLine_00LT", None, None, 0, None)],
                                    "PaAppMapStampListBtn_00 W_Base_01 + W_BaseLine_00"))

    # inventory slots: PaIconBtn_01 draws its slot as one rounded square texture (Btn01_74x74), not a window
    def slots():
        def rounded(name, mat, anim=None, frame=0, alpha=None):
            black, white, _t = src.material(T, mat, anim, frame)
            if alpha is not None:
                white = white[:3] + (alpha,)
            img = tint(src.texture("Btn01_74x74^s"), black, white)
            # the corner radius: where the left edge becomes opaque
            r = next((y for y in range(img.h) if img.data[3 + 4 * (y * img.w)] > 128), img.h // 4)
            b.put(name, img, "PaIconBtn_01 %s (Btn01_74x74)" % mat, [r, r, r, r])
        rounded("slot", "P_Base_00", alpha=200)
        rounded("slotPressed", "P_Base_01", alpha=60)
        rounded("slotEquipped", "P_Equip_00")
    attempt("slots", slots)
    # The cursor: Window_01LT's own white alpha is 0 in the layout and in its _Select animation (the
    # game fades the pane in with its pane alpha, which is not a material color), so the material is drawn at
    # full alpha: the colors are the layout's (255, 252, 198) over the Nt_CursorS_01 corner brackets.
    attempt("select", lambda: b.win("select", [(T, "Window_01LT", None, None, 0, 255)],
                                    "PaIconBtn_01 Window_01LT at full alpha (Nt_CursorS_01)"))

    # icons
    for cat, tex in CATEGORY_ICONS.items():
        def one(cat=cat, tex=tex):
            black, white, _ = src.material(T, "P_CategoryIcon_00")
            b.icon("icon_" + cat, [tint(src.texture(tex), black, white)], "PaIconBtn_01 P_CategoryIcon_00 with %s" % tex)
        attempt("icon_" + cat, one)
    for kind, tex in EFFECT_ICONS.items():
        def fx(kind=kind, tex=tex):
            black, white, _ = src.material(T, "P_CategoryIcon_00")
            b.icon("fx_" + kind, [tint(src.texture(tex), black, white)], "PaIconBtn_01 P_CategoryIcon_00 with %s" % tex)
        attempt("fx_" + kind, fx)
    for typ, (layout, mats, anim) in MAP_ICONS.items():
        def one(typ=typ, layout=layout, mats=mats, anim=anim):
            states = [("", anim, 2), ("_off", anim, 0)] if anim else [("", None, 0)]
            for suffix, an, fr in states:
                layers = []
                for m, texture in mats:
                    img, _w, _t = b.mat_layer(layout, m, an, fr, texture=texture)
                    if img is not None:
                        layers.append(img)
                b.icon("map_" + typ + suffix, layers, "%s %s%s" % (layout, "+".join(m for m, _ in mats),
                                                                   " at %s frame %d" % (an, fr) if an else ""))
            if not anim:
                b.images["map_" + typ + "_off"] = dict(b.images["map_" + typ])
                b.sources["map_" + typ + "_off"] = b.sources["map_" + typ] + " (one look for both states)"
        attempt("map_" + typ, one)
    for lid, (sh, ic) in LAYER_ICONS.items():
        def one(lid=lid, sh=sh, ic=ic):
            black, white, _ = src.material("PaMapTab_00", "P_Icon_00")
            b.icon("layer_" + lid, [tint(src.texture(sh), (0, 0, 0, 0), (0, 0, 0, 255)),
                                    tint(src.texture(ic), black, white)], "PaMapTab_00 P_Icon_00 with %s" % ic)
        attempt("layer_" + lid, one)

    def pins():
        black, white, _ = src.material(M, "P_Icon_01")
        b.icon("pin_pin", [tint(src.texture("Nt_MapPinNew6F_00^s"), black, white)], "PaAppMapStampListBtn_00 P_Icon_01 (Nt_MapPinNew6F_00)")
        black, white, _ = src.material(M, "P_Stamp_00")
        for name, tex in PIN_ICONS.items():
            b.icon("pin_" + name, [tint(src.texture(tex), black, white)], "PaAppMapStampListBtn_00 P_Stamp_00 with %s" % tex)
    attempt("pins", pins)

    def markers():
        P = "PaAppMapPinBtn_00"
        pat = bflan.texture_pattern(src.arc.get("anim/%s_Pattern.bflan" % P))
        for n, name in enumerate(PIN_COLORS):
            # IsCurrent group: the pin on the layer being shown (P_IconSh_00 under P_IconMain_00), the picture and
            # the color of frame n
            attempt("pin_" + name, lambda n=n, name=name: b.marker(
                "pin_" + name, P, "P_IconMain_00", "P_IconSh_00", icon_tex=stepped(pat["P_IconMain_00"], n),
                shadow_tex=stepped(pat["P_IconSh_00"], n), anim=P + "_Pattern", frame=n,
                note="%s_Pattern frame %d" % (P, n)))
        S = "PaMapIconStamp_00"
        spat = bflan.texture_pattern(src.arc.get("anim/%s_Pattern.bflan" % S))["P_Stamp_00"]
        for n, name in enumerate(STAMP_NAMES):
            attempt("pin_stamp_" + name, lambda n=n, name=name: b.marker(
                "pin_stamp_" + name, S, "P_Stamp_00", icon_tex=stepped(spat, n), note="%s_Pattern frame %d" % (S, n)))

        def medallion():
            b.images["pin_medallion"] = dict(b.images["map_warp"], anchor=[0.5, 0.5])
            b.sources["pin_medallion"] = b.sources["map_warp"]
        attempt("pin_medallion", medallion)
    markers()
    attempt("player", lambda: b.icon("player", [b.mat_layer("PaMapIconPlayer_00", "P_IconSh_00")[0],
                                                b.mat_layer("PaMapIconPlayer_00", "P_Icon_01")[0]],
                                     "PaMapIconPlayer_00 P_IconSh_00 + P_Icon_01"))

    def hearts():
        full = trimmed(b.mat_layer(H, "P_HeartNormal_00")[0])
        b.icon("heart", [full], "PaHeartGaugeChildGauge_00 P_HeartNormal_00 (HeartW_00)")
        for k in range(1, 5):
            b.icon("heartQuarter%d" % k, [quadrant(full, k)],
                   "PaHeartGaugeChildGauge_00 P_HeartNormal_00, quarter %d of 4, clockwise from the top right" % k)
        b.icon("heartMissing", [greyed(full)], "PaHeartGaugeChildGauge_00 P_HeartNormal_00 in grey")
        extra = trimmed(b.mat_layer(H, "P_HeartExtra_00")[0])
        b.icon("heartExtra", [extra], "PaHeartGaugeChildGauge_00 P_HeartExtra_00 (yellow heart)")
        for k in range(1, 5):
            b.icon("heartExtraQuarter%d" % k, [quadrant(extra, k)],
                   "PaHeartGaugeChildGauge_00 P_HeartExtra_00, quarter %d of 4" % k)
        b.icon("heartEmpty", [trimmed(b.mat_layer(H, "P_Base_00")[0])], "PaHeartGaugeChildGauge_00 P_Base_00 (HeartW_00 in black)")
    attempt("hearts", hearts)
    attempt("stamina", lambda: b.icon("stamina", [b.mat_layer("PaStaminaGauge_00", "P_GaugeMain_00")[0]],
                                      "PaStaminaGauge_00 P_GaugeMain_00 (Stamina_00)"))

    def rupee():
        black, white, _ = src.material(T, "T_Num_00")
        b.icon("rupee", [tint(src.texture("Nt_RupeeIconNew_00^w"), black, white)], "PaIconBtn_01 T_Num_00 with Nt_RupeeIconNew_00")
    attempt("rupee", rupee)
    attempt("tileInfo", lambda: info_art(b, src, problems))
    attempt("gloom hearts", lambda: broken_hearts(b, src))
    attempt("death marker", lambda: b.marker("pin_death", "PaMapIconDead_00", "P_Icon_00",
                                             note="MapIconDead_64x64 in the layout's red"))
    # quest markers: the yellow ring of PaMapIconChallenge_00 (P_Icon_00 over its shadow P_Sh_00); PaMapIcon_00's part
    # Pa_MapIconPointGuide_00 draws the same layout in BotW, and TotK has no other ring in its map layouts
    for nm in ("pin_challenge", "pin_guide"):
        attempt(nm, lambda nm=nm: b.marker(nm, "PaMapIconChallenge_00", "P_Icon_00", "P_Sh_00"))

    fonts = {}
    try:
        fonts = build_fonts(romfs, tmp, log)
    except Exception as ex:
        problems.append("fonts: %s" % ex)

    doc = {"version": 1, "source": "TotK RomFS (owner's dump): UI/LayoutArchive/Common.Product.*.blarc",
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
    from ..botw.theme import check as c
    return c(out_dir)


def size(out_dir):
    from ..cli import du
    return du(os.path.join(out_dir, "theme"))
