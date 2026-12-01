"""Tests of the TotK parts on a made-up RomFS: every name, picture and table here is invented."""
import json
import os
import struct
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from jinx_companion_assets import cli, formats, msbt, totk, zstd  # noqa: E402
from jinx_companion_assets.romfs import RomFS  # noqa: E402
from jinx_companion_assets.totk import icons, items, mapdata, places, points, recipes, reveal  # noqa: E402
import synth  # noqa: E402

DICTS = {"zs.zsdic": b"common words " * 20, "pack.zsdic": b"pack words " * 20, "bcett.byml.zsdic": b"bcett words " * 20}


def zs(path, data, kind="zs.zsdic"):
    synth.write(path + ".zs", zstd.compress(data, dictionary=DICTS[kind]))


def make_romfs(root):
    synth.write(os.path.join(root, "Pack", "ZsDic.pack.zs"), zstd.compress(formats.sarc_build(DICTS)))
    msgs = formats.sarc_build({
        "LocationMsg/Location.msbt": msbt.build({"Dungeon001": "Test Shrine", "Tower01": "Test Tower",
                                                 "CheckPoint000": "Test Lightroot", "MapRegion_A": "Test District",
                                                 "SpotA": "Test Spot"}),
        "ActorMsg/PouchContent.msbt": msbt.build({"Weapon_Sword_001_Name": "Test Sword", "Weapon_Sword_001_BaseName": "Sword",
                                                  "Item_Fruit_A_Name": "Test Apple", "Item_Cook_A_01_Name": "Test Pie",
                                                  "Animal_Insect_F_Name": "Test Bug"})})
    zs(os.path.join(root, "Mals", "USen.Product.142.sarc"), msgs)
    main = {"Shrine": [{"InstanceID": ["1"], "LocationName": "Work/Location/Dungeon001.game__location__Location.gyml",
                        "TargetZoomLevel": [""], "Trans": [10.5, 20.0, -30.25]}],
            "Tower": [{"InstanceID": ["2"], "LocationName": "Work/Location/Tower01.game__location__Location.gyml",
                       "TargetZoomLevel": [""], "Trans": [[100.0, 300.0, 5.0]]}],
            "SkyArchipelago": [{"InstanceID": ["3"], "LocationName": "Work/Location/Sky1.game__location__Location.gyml",
                                "TargetZoomLevel": [""], "Trans": [0.0, 1900.0, 0.0]}],
            "District": [{"InstanceID": ["4"], "LocationName": "Work/Location/MapRegion_A.game__location__Location.gyml",
                          "TargetZoomLevel": [""], "Trans": [5.0, 0.0, 5.0]}],
            "SpotSmallWater": [{"InstanceID": ["5"], "LocationName": "Work/Location/SpotA.game__location__Location.gyml",
                                "TargetZoomLevel": ["Near,Nearest"], "Trans": [7.0, 90.0, 7.0]}]}
    minus = {"CheckPoint": [{"InstanceID": ["6"], "LocationName": "Work/Location/CheckPoint000.game__location__Location.gyml",
                             "TargetZoomLevel": [""], "Trans": [[-1.0, -500.0, 2.0]]}]}
    zs(os.path.join(root, "Banc", "MainField", "LocationArea", "MainField.locationarea.byml"), formats.byml_build(main, version=7))
    zs(os.path.join(root, "Banc", "MinusField", "LocationArea", "MinusField.locationarea.byml"), formats.byml_build(minus, version=7))
    pouch = [{"__RowId": "Weapon_Sword_001", "PouchCategory": "Weapon"},
             {"__RowId": "Item_Fruit_A", "PouchCategory": "Material", "HitPointRecover": 2, "CureEffectType": "AttackUp", "CureEffectLevel": 1},
             {"__RowId": "Item_Cook_A_01", "PouchCategory": "Food"}, {"__RowId": "Animal_Insect_F", "PouchCategory": "Material"}]
    zs(os.path.join(root, "RSDB", "PouchActorInfo.Product.143.rstbl.byml"), formats.byml_build(pouch, version=7))
    for n in ("Weapon_Sword_001", "Item_Fruit_A", "Item_Cook_A_01"):
        zs(os.path.join(root, "UI", "Tex", "Icon", n + ".bntx"), synth.bntx_linear_rgba(n, 4, 4, synth.pattern(4, 4)))
    # tags: rows (Item_Fruit_A: CookFruit; Animal_Insect_F: CookOther), 4 tags, bits in row order, lowest first
    tags = ["Cook", "CookFruit", "CookOther", "Other"]
    rows = {"Item_Fruit_A": {1}, "Animal_Insect_F": {2}, "Weapon_Sword_001": set()}
    path, bits = [], 0
    for i, (name, ts) in enumerate(rows.items()):
        path += ["Work/Actor/", name, ".engine__actor__ActorParam.gyml"]
        for t in ts:
            bits |= 1 << (i * len(tags) + t)
    nbytes = (len(rows) * len(tags) + 7) // 8
    zs(os.path.join(root, "RSDB", "Tag.Product.143.rstbl.byml"), formats.byml_build(
        {"TagList": tags, "PathList": path, "BitTable": bits.to_bytes(nbytes, "little"), "RankTable": b"\0"}, version=7))
    cook = {"RecipeList": [{"Bonus": {"Heart": 4}, "ResultActorName": "Item_Cook_A_01", "SingleRecipeMaterialNum": 1,
                            "MaterialList": [{"TargetList": [{"Name": "CookFruit", "Type": "Tag"}]},
                                             {"TargetList": [{"Name": "Animal_Insect_F", "Type": "Actor"}]}]}],
            "SingleRecipeList": [{"ResultActorName": "Item_Cook_A_01", "SingleRecipeMaterialNum": 1,
                                  "MaterialList": [{"TargetList": [{"Name": "Item_Fruit_A", "Type": "Actor"}]}]}],
            "SystemData": {"LifeRecoverRate": 2.0}}
    synth.write(os.path.join(root, "Cooking", "CookingTable.game__cooking__Table.bgyml"), formats.byml_build(cook, version=7))
    synth.write(os.path.join(root, "Cooking", "RecipeCardTable", "RecipeCardTable.game__cooking__RecipeCardTable.bgyml"),
                formats.byml_build({"RecipeArray": ["Item_Cook_A_01", "Item_Missing"]}, version=7))


needs_zstd = unittest.skipUnless(zstd.available(), "no zstd decoder on this machine")


class PlacesTest(unittest.TestCase):
    def test_helpers(self):
        self.assertEqual(places.place_id("Work/Location/AagetoMt.game__location__Location.gyml"), "AagetoMt")
        self.assertEqual(places.position([1, 2, 3]), [1.0, 2.0, 3.0])
        self.assertEqual(places.position([[4, 5, 6], [7, 8, 9]]), [4.0, 5.0, 6.0])
        self.assertEqual(places.layer_of("MinusField", "CheckPoint", -500), "depths")
        self.assertEqual(places.layer_of("MainField", "SkyArchipelago", 10), "sky")
        self.assertEqual(places.layer_of("MainField", "Shrine", 1500), "sky")
        self.assertEqual(places.layer_of("MainField", "Shrine", 999), "surface")
        self.assertTrue(places.SAFE_ID.match("Dungeon001") and not places.SAFE_ID.match("bad id"))


class MapdataTest(unittest.TestCase):
    def test_pick_state_prefers_the_deepest(self):
        v = {("T", "A"): "a", ("T", "B"): "b", ("F", "A"): "c", ("T", "A_A"): "d", ("T", "A_B"): "e"}
        self.assertEqual(mapdata.pick_state(v, 1), "A_A")
        self.assertEqual(mapdata.pick_state({("TT", ""): "x"}, 2), "")
        self.assertIsNone(mapdata.pick_state({("F", ""): "x"}, 1))

    def test_variant_letters_and_subsets(self):
        self.assertEqual(reveal.variant_letters([2, 5], 0b10), "TF")       # region 2 is bit 1
        self.assertEqual(reveal.variant_letters([0, 3], 0), "TF")          # an unresolved letter stays revealed
        self.assertEqual(sorted(reveal.subsets(0b101)), [0b001, 0b100])

    def test_region_geometry(self):
        an = {"touch": {(0, 0): {1: 18225}, (1, 0): {1: 100}}}
        s = reveal.cell_states(an, 1)
        self.assertEqual(len(s), 120)
        self.assertEqual((s[0], s[1], s[2]), ("1", "2", "0"))


@needs_zstd
class PartsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = os.path.join(cls.tmp.name, "romfs")
        make_romfs(cls.root)
        cls.out = os.path.join(cls.tmp.name, "out")
        cls.romfs = RomFS(cls.root, totk)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_points(self):
        res = points.build(self.romfs, self.out, log=lambda m: None)
        self.assertEqual(res["points"], 4)
        with open(os.path.join(self.out, "points.json"), encoding="utf-8") as fh:
            pts = {p["id"]: p for p in json.load(fh)["points"]}
        self.assertEqual(pts["Dungeon001"]["layer"], "surface")
        self.assertEqual(pts["Dungeon001"]["name"], "Test Shrine")
        self.assertEqual((pts["Dungeon001"]["x"], pts["Dungeon001"]["z"]), (10.5, -30.25))
        self.assertTrue(pts["Dungeon001"]["travel"] and pts["Tower01"]["travel"] and pts["CheckPoint000"]["travel"])
        self.assertEqual(pts["CheckPoint000"]["layer"], "depths")
        self.assertEqual(pts["Sky1"]["layer"], "sky")
        self.assertIsNone(pts["Sky1"]["name"])
        self.assertEqual(pts["Tower01"]["y"], 300.0)
        # the real game has 152 / 15 / 120 of them, so a small fixture is reported by check
        self.assertTrue(any("shrine" in p for p in points.check(self.out)))

    def test_items_and_icons(self):
        res = items.build(self.romfs, self.out, log=lambda m: None)
        self.assertEqual(res["named"], 4)
        with open(os.path.join(self.out, "items.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
        self.assertEqual(doc["names"]["Weapon_Sword_001"], "Test Sword")
        self.assertEqual(doc["baseNames"]["Weapon_Sword_001"], "Sword")
        self.assertEqual(items.check(self.out), [])
        r = icons.build(self.romfs, self.out, jobs=1, log=lambda m: None)
        self.assertEqual((r["icons"], r["errorCount"]), (3, 0))
        self.assertEqual(icons.check(self.out), [])

    def test_recipes(self):
        tg = recipes.tag_table(self.romfs)
        self.assertEqual(tg["Item_Fruit_A"], {"CookFruit"})
        self.assertEqual(tg["Animal_Insect_F"], {"CookOther"})
        self.assertNotIn("Weapon_Sword_001", tg)
        res = recipes.build(self.romfs, self.out, log=lambda m: None)
        self.assertEqual(res["dishes"], 1)
        with open(os.path.join(self.out, "recipes.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
        d = doc["dishes"][0]
        self.assertEqual(d["id"], "Item_Cook_A_01")
        slots = [v["slots"] for v in d["variants"] if not v.get("single")][0]
        self.assertEqual(slots, [{"groups": ["CookFruit"]}, {"items": ["Animal_Insect_F"]}])
        self.assertEqual(doc["book"], ["Item_Cook_A_01"])   # the unknown card is left out
        self.assertEqual(doc["ingredients"]["Item_Fruit_A"], {"hp": 2, "fx": "attack_up", "pts": 1})
        self.assertEqual(recipes.check(self.out), [])


@needs_zstd
class AnalyzeTest(unittest.TestCase):
    """The regions: 15 full-cell masks laid on 15 cells, and one cell with two letters."""

    def test_placement_and_letters(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.join(tmp, "romfs")
            synth.write(os.path.join(root, "Pack", "ZsDic.pack.zs"), zstd.compress(formats.sarc_build(DICTS)))
            P = mapdata.FOOT_PX
            cells = {nn: ((nn - 1) % 12, (nn - 1) // 12) for nn in range(1, 16)}
            for nn, (c, r) in cells.items():
                s = nn + 3   # each region has a square of its own size, so only the right cell fits it
                mask = bytearray(135 * 135 * 4)
                for y in range(5 * s):
                    for x in range(5 * s):
                        mask[(y * 135 + x) * 4:(y * 135 + x) * 4 + 4] = b"\xff\xff\xff\xff"
                zs(os.path.join(root, "UI", "Map", "MainFieldOpenMask", "G_OpenMask_%02d.bntx" % nn),
                   synth.bntx_linear_rgba("m", 135, 135, bytes(mask)))
                dark = bytes((20, 20, 20, 255)) * (P * P)
                lit = bytearray(dark)
                for y in range(s):
                    for x in range(s):
                        lit[(y * P + x) * 4:(y * P + x) * 4 + 3] = b"\xc8\xc8\xc8"
                light = bytes(lit)
                for letter, px in (("F", dark), ("T", light)):
                    zs(os.path.join(root, "UI", "Map", "MainField", "G_%02d-%02d_04_%s.bntx" % (c, r, letter)),
                       synth.bntx_linear_rgba("c", P, P, px))
            r = RomFS(root, totk)
            cat = mapdata.catalog(r)
            self.assertEqual(sorted(cat["G"]), sorted(cells.values()))
            an = mapdata.analyze(r, cat, log=lambda m: None)
            self.assertEqual(an["placement"], {nn: cells[nn] for nn in cells})
            self.assertEqual(an["letters"][(0, 0)], [1])
            self.assertEqual(an["unresolved"], [])
            self.assertEqual(an["touch"][(2, 0)], {3: (5 * 6) ** 2})


if __name__ == "__main__":
    unittest.main()
