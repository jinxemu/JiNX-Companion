"""Builders of small synthetic game files for the tests. Nothing here comes
from the game: every texture is a made-up pattern, every name invented."""
import os
import struct
import zlib

from jinx_companion_assets import formats, msbt


def bntx_raw(name, w, h, fmt, data, tile_mode=1, layout=0, comp_sel=0x05040302):
    """A BNTX with one texture whose bytes are given (linear pitch data or already swizzled)."""
    out = bytearray(0x200)
    out[0:4] = b"BNTX"
    out[0x0C:0x0E] = b"\xff\xfe"
    out[0x20:0x24] = b"NX  "
    struct.pack_into("<IQ", out, 0x24, 1, 0x40)
    struct.pack_into("<Q", out, 0x40, 0x60)  # info pointer -> BRTI at 0x60
    p = 0x60
    out[p:p + 4] = b"BRTI"
    struct.pack_into("<BBHHHH2xIIiiiIII", out, p + 0x10, 0, 2, tile_mode, 0, 1, 1, fmt, 0, w, h, 1, 1, layout, 0)
    q = p + 0x10 + 0x2C + 20
    struct.pack_into("<IIIB", out, q, len(data), 512, comp_sel, 1)
    name_at, ptrs_at, data_at = 0x140, 0x180, 0x200
    struct.pack_into("<QQQ", out, q + 16, name_at, 0, ptrs_at)
    nb = name.encode()
    struct.pack_into("<H", out, name_at, len(nb))
    out[name_at + 2:name_at + 2 + len(nb)] = nb
    struct.pack_into("<Q", out, ptrs_at, data_at)
    return bytes(out) + bytes(data)


def bntx_linear_rgba(name, w, h, rgba, comp_sel=0x05040302):
    """A BNTX with one linear (pitch) R8G8B8A8 texture."""
    pitch = (w * 4 + 31) // 32 * 32
    data = bytearray()
    for y in range(h):
        row = rgba[y * w * 4:(y + 1) * w * 4]
        data += row + bytes(pitch - len(row))
    return bntx_raw(name, w, h, 0x0B01, bytes(data), 1, 0, comp_sel)


def swizzle(width_units, height_units, bpu, block_height, lin):
    """Linear rows -> Tegra X1 block-linear (the inverse of bntx.deswizzle), 16-byte pieces."""
    pitch = width_units * bpu
    gobs_x = (pitch + 63) // 64
    gob_rows = 8 * block_height
    total = ((height_units + gob_rows - 1) // gob_rows) * 512 * block_height * gobs_x
    out = bytearray(total)
    piece = [[((xb % 64) // 32) * 256 + (r // 2) * 64 + ((xb % 32) // 16) * 32 + (r % 2) * 16
              for xb in range(0, 64, 16)] for r in range(8)]
    for y in range(height_units):
        row_base = (y // gob_rows) * 512 * block_height * gobs_x + ((y % gob_rows) // 8) * 512
        for xb in range(0, pitch, 16):
            s = row_base + (xb // 64) * 512 * block_height + piece[y % 8][(xb % 64) // 16]
            n = min(16, pitch - xb)
            out[s:s + n] = lin[y * pitch + xb:y * pitch + xb + n]
    return bytes(out)


def pattern(w, h, seed=0):
    """A made-up RGBA pattern."""
    return bytes(v for y in range(h) for x in range(w)
                 for v in ((x * 7 + seed) & 255, (y * 5 + seed) & 255, ((x ^ y) * 3) & 255, 255))


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def make_romfs(root, cell_px=8, cooking=False):
    """A tiny RomFS with the layout the builder reads: map cells, two item
    icons, the static map markers, game-data flags and the US message file.
    cooking=True adds a made-up cooking table (see make_cooking)."""
    cols = "ZABCDEFGHIJK"
    for c in cols:
        for r in range(10):
            tex = bntx_linear_rgba("cell", cell_px, cell_px, pattern(cell_px, cell_px, seed=cols.index(c) * 10 + r))
            write(os.path.join(root, "UI/MapTex/MainField/MapTex1_%s-%d.sbmaptex" % (c, r)),
                  formats.yaz0_compress_stored(b"FRES" + bytes(60) + tex))
    for item in ("Weapon_Test_001", "Item_Test_A"):
        tex = bntx_linear_rgba(item, 16, 16, pattern(16, 16, seed=len(item)))
        write(os.path.join(root, "UI/StockItem/%s.sbitemico" % item), formats.yaz0_compress_stored(b"FRES" + bytes(28) + tex))
    static = {"LocationMarker": [
        {"Icon": "Dungeon", "MessageID": "Dungeon900", "SaveFlag": "Location_Dungeon900",
         "Translate": {"X": -1000.0, "Y": 100.0, "Z": 500.0}, "WarpDestMapName": "MainField/E-5",
         "WarpDestPosName": "StartPos_Dungeon900", "Priority": 1},
        {"Icon": "Tower", "MessageID": "Tower90", "SaveFlag": "Location_MapTower90",
         "Translate": {"X": 2000.0, "Y": 300.0, "Z": -1500.0}, "WarpDestMapName": "MainField/H-3",
         "WarpDestPosName": "StartPos_Tower90", "Priority": 1},
        {"Icon": "Hatago", "MessageID": "TestHatago", "SaveFlag": "Location_TestHatago",
         "Translate": {"X": 0.0, "Y": 0.0, "Z": 0.0}, "Priority": 1},
        {"Icon": "ShopYorozu", "SaveFlag": "Location_TestHatago", "Translate": {"X": 1.0, "Y": 0.0, "Z": 1.0}},
    ]}
    flags = {"bool_data": [{"DataName": "Open_Dungeon900"}, {"DataName": "Clear_Dungeon900"},
                           {"DataName": "MapTower_90"}],
             "s32_data": [{"DataName": "Location_Dungeon900"}, {"DataName": "Location_MapTower90"},
                          {"DataName": "Location_TestHatago"}]}
    gamedata = formats.sarc_build({"/bool_data_0.bgdata": formats.byml_build({"bool_data": flags["bool_data"]}),
                                   "/s32_data_0.bgdata": formats.byml_build({"s32_data": flags["s32_data"]})})
    packed = {
        "Map/MainField/Static.smubin": formats.yaz0_compress_stored(formats.byml_build(static)),
        "GameData/gamedata.ssarc": formats.yaz0_compress_stored(gamedata),
    }
    item_names = {"Item_Test_A_Name": "Test Fruit"}
    if cooking:
        item_names.update(make_cooking(root, packed))
    write(os.path.join(root, "Pack/Bootup.pack"), formats.sarc_build(packed))
    msgs = formats.sarc_build({"StaticMsg/LocationMarker.msbt": msbt.build(
        {"Dungeon900": "Test Shrine", "Tower90": "Test Tower", "TestHatago": "Test Stable"}),
        "ActorType/WeaponSmallSword.msbt": msbt.build(
            {"Weapon_Test_001_Name": "Test Blade", "Weapon_Test_001_Desc": "Made up.",
             "Weapon_NoIcon_001_Name": "No Icon"}),
        "ActorType/Item.msbt": msbt.build(item_names)})
    write(os.path.join(root, "Pack/Bootup_USen.pack"),
          formats.sarc_build({"Message/Msg_USen.product.ssarc": formats.yaz0_compress_stored(msgs)}))
    return root


def crc(name):
    return zlib.crc32(name.encode()) & 0xFFFFFFFF


def make_cooking(root, packed):
    """A made-up cooking table: Cooking/CookData.sbyml goes into `packed` (the
    files of Pack/Bootup.pack), the actor list and the item icons into root.
    Returns the display names of the made-up items and dishes."""
    A = lambda name, hp=0, fx=None, pts=0, tags=(), **kw: dict(
        {"name": name, "profile": "Item", "tags": {"tag%08x" % crc(t): crc(t) for t in tags},
         "cureItemHitPointRecover": hp, "cureItemEffectType": fx or "None", "cureItemEffectLevel": pts}, **kw)
    actors = [
        A("Item_Syn_FruitA", 2, "ResistCold", 1, ["CookFruit", "CanStack"]), A("Item_Syn_FruitB", 2, None, 0, ["CookFruit"]),
        A("Item_Syn_ShroomA", 2, "GutsRecover", 2, ["CookMushroom"]), A("Item_Syn_ShroomB", 4, None, 0, ["CookMushroom"]),
        A("Item_Syn_Salt"), A("Item_Syn_Meat", 6, None, 0, ["CookMeat"]), A("Item_Syn_Ghost", 1, tags=["CookFruit"]),
        A("Item_Syn_Odd", 3, "Strange", 5),
        A("Item_Cook_Syn_01"), A("Item_Cook_Syn_02"), A("Item_Cook_Syn_03"), A("Item_Cook_Syn_04"),
        A("Item_Cook_Syn_05"), A("Item_Cook_Syn_06"),
    ]
    for a in actors:
        if a["name"].startswith("Item_Cook"):
            a["profile"] = "CookResult"
    actors.append({"name": "Item_Syn_ShadowFruit", "profile": "Item", "tags": {}})
    # what a tile shows: a sword and a bow (attackPower, a burst of 3), a shield (guard), an armor (defense)
    actors += [{"name": "Weapon_Syn_Sword", "profile": "WeaponSmallSword", "attackPower": 7, "tags": {}},
               {"name": "Weapon_Syn_Bow", "profile": "WeaponBow", "attackPower": 12, "bowIsLeadShot": True,
                "bowLeadShotNum": 3, "bowIsRapidFire": False, "bowRapidFireNum": 0, "tags": {}},
               {"name": "Weapon_Syn_Shield", "profile": "WeaponShield", "attackPower": 0, "weaponCommonGuardPower": 9, "tags": {}},
               {"name": "Armor_Syn_Head", "profile": "ArmorHead", "armorDefenceAddLevel": 4, "tags": {}}]
    info = {"Actors": actors, "Hashes": [crc(a["name"]) for a in actors]}
    write(os.path.join(root, "Actor/ActorInfo.product.sbyml"), formats.yaz0_compress_stored(formats.byml_build(info)))
    tbl = {
        "Recipes": [
            # two fruits; the same dish cooked from one fruit is a single recipe below
            {"Recipe": crc("Item_Cook_Syn_01"), "Tags": [[crc("CookFruit")], [crc("CookFruit")]]},
            # a named ingredient, a group, and a hearts bonus
            {"Recipe": crc("Item_Cook_Syn_02"), "Actors": [[crc("Item_Syn_Salt")]], "Tags": [[crc("CookMushroom")]], "HB": 4},
            # one of two named fruits plus one meat
            {"Recipe": crc("Item_Cook_Syn_03"),
             "Actors": [[crc("Item_Syn_FruitA"), crc("Item_Syn_FruitB")]], "Tags": [[crc("CookMeat")]]},
            # a slot of two groups (one of them nobody knows)
            {"Recipe": crc("Item_Cook_Syn_04"), "Tags": [[crc("CookMushroom"), 12345]]},
            # an ingredient with no name: the dish cannot be made from anything the inventory holds
            {"Recipe": crc("Item_Cook_Syn_05"), "Actors": [[crc("Item_Syn_ShadowFruit")]]},
            # a dish with no name
            {"Recipe": crc("Item_Cook_Syn_06"), "Actors": [[crc("Item_Syn_Salt")]]},
        ],
        "SingleRecipes": [
            {"Recipe": crc("Item_Cook_Syn_01"), "Tags": [crc("CookFruit")], "Num": 1},
            {"Recipe": crc("Item_Cook_Syn_03"), "Actors": [crc("Item_Syn_FruitA"), crc("Item_Syn_Salt")], "Num": 1},
        ],
        "System": {"LRMR": 2.0},
    }
    packed["Cooking/CookData.sbyml"] = formats.yaz0_compress_stored(formats.byml_build(tbl))
    for item in ("Item_Syn_FruitA", "Item_Syn_FruitB", "Item_Syn_ShroomA", "Item_Syn_ShroomB", "Item_Syn_Salt",
                 "Item_Syn_Meat", "Item_Syn_Odd", "Weapon_Syn_Sword", "Weapon_Syn_Bow", "Weapon_Syn_Shield", "Armor_Syn_Head", "Item_Cook_Syn_01", "Item_Cook_Syn_02", "Item_Cook_Syn_03",
                 "Item_Cook_Syn_04", "Item_Cook_Syn_05"):
        tex = bntx_linear_rgba(item, 16, 16, pattern(16, 16, seed=len(item)))
        write(os.path.join(root, "UI/StockItem/%s.sbitemico" % item), formats.yaz0_compress_stored(b"FRES" + bytes(28) + tex))
    return {"Item_Syn_FruitA_Name": "Syn Fruit A", "Item_Syn_FruitB_Name": "Syn Fruit B",
            "Item_Syn_ShroomA_Name": "Syn Shroom A", "Item_Syn_ShroomB_Name": "Syn Shroom B",
            "Item_Syn_Salt_Name": "Syn Salt", "Item_Syn_Meat_Name": "Syn Meat", "Item_Syn_Odd_Name": "Syn Odd",
            "Item_Cook_Syn_01_Name": "Syn Fruit Mix", "Item_Cook_Syn_02_Name": "Syn Salted Shroom",
            "Item_Cook_Syn_03_Name": "Syn Pair", "Item_Cook_Syn_04_Name": "Syn Shroom Plate",
            "Item_Cook_Syn_05_Name": "Syn Ghost Dish"}
