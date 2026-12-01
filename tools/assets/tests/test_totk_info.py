"""TotK's items.json (descriptions, dish and elixir names, power, stack, bow bursts) and the pause-menu layout reader that
the theme's tileLayout comes from. Every name, number and pane here is made up."""
import json
import os
import struct
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from jinx_companion_assets import formats, msbt, totk, zstd  # noqa: E402
from jinx_companion_assets.image import Image, write_png  # noqa: E402
from jinx_companion_assets.romfs import RomFS  # noqa: E402
from jinx_companion_assets.totk import items, layout, theme  # noqa: E402
import synth  # noqa: E402

DICTS = {"zs.zsdic": b"common words " * 20, "pack.zsdic": b"pack words " * 20, "bcett.byml.zsdic": b"bcett words " * 20}
needs_zstd = unittest.skipUnless(zstd.available(), "no zstd decoder on this machine")


def zs(path, data, kind="zs.zsdic"):
    synth.write(path + ".zs", zstd.compress(data, dictionary=DICTS[kind]))


def make_romfs(root):
    synth.write(os.path.join(root, "Pack", "ZsDic.pack.zs"), zstd.compress(formats.sarc_build(DICTS)))
    msgs = formats.sarc_build({
        "ActorMsg/PouchContent.msbt": msbt.build({
            "Weapon_Sword_001_Name": "Test Sword", "Weapon_Sword_001_Caption": "A test sword.\nIt is made up.",
            "Weapon_Bow_001_Name": "Test Bow", "Armor_001_Head_Name": "Test Hood", "Shield_001_Name": "Test Shield",
            "Item_Cook_A_01_Name": "Test Skewer", "Item_Cook_A_01_Caption": "A test dish.",
            "Item_Cook_C_17_Name": "Elixir", "Item_Cook_C_17_Caption": "",
            "Item_Fruit_A_Name": "Test Apple", "Item_Fruit_A_Caption": "A test fruit.",
            "Item_Missing_Caption": "no actor"}),
        "StaticMsg/CookEffect.msbt": msbt.build({
            "AttackUp_Name": "Mighty ", "AttackUp_Desc": "low.\n", "AttackUp_Desc_02": "mid.\n", "AttackUp_Desc_03": "high.\n",
            "AttackUp_MedicineDesc": "low elixir", "HeartRepair_Name": "Sunny ", "HeartRepair_Desc": "repairs.\n",
            "Unknown_Name": "Never "})})
    zs(os.path.join(root, "Mals", "USen.Product.142.sarc"), msgs)
    pouch = [{"__RowId": "Weapon_Sword_001", "PouchCategory": "Weapon", "EquipmentPerformance": 7},
             {"__RowId": "Weapon_Bow_001", "PouchCategory": "Bow", "EquipmentPerformance": 5, "BowShotNum": 3},
             {"__RowId": "Armor_001_Head", "PouchCategory": "Armor", "EquipmentPerformance": 3},
             {"__RowId": "Shield_001", "PouchCategory": "Shield", "EquipmentPerformance": 2},
             {"__RowId": "Item_Fruit_A", "PouchCategory": "Material", "PouchStockable": True},
             {"__RowId": "Item_Cook_A_01", "PouchCategory": "Food"},
             {"__RowId": "Item_Cook_C_17", "PouchCategory": "Food", "PouchStockable": True}]
    zs(os.path.join(root, "RSDB", "PouchActorInfo.Product.143.rstbl.byml"), formats.byml_build(pouch, version=7))
    for n in ("Weapon_Sword_001", "Item_Cook_C_17_AttackUp"):
        zs(os.path.join(root, "UI", "Tex", "Icon", n + ".bntx"), synth.bntx_linear_rgba(n, 4, 4, synth.pattern(4, 4)))


@needs_zstd
class ItemsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = os.path.join(cls.tmp.name, "romfs")
        make_romfs(root)
        cls.out = os.path.join(cls.tmp.name, "out")
        items.build(RomFS(root, totk), cls.out, log=lambda m: None)
        with open(os.path.join(cls.out, "items.json"), encoding="utf-8") as fh:
            cls.doc = json.load(fh)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_power_is_the_pouch_value_of_gear_only(self):
        self.assertEqual(self.doc["power"], {"Armor_001_Head": 3, "Shield_001": 2, "Weapon_Bow_001": 5, "Weapon_Sword_001": 7})

    def test_stack_and_the_cooked_dish_left_out(self):
        st = self.doc["stack"]
        self.assertIs(st["Item_Fruit_A"], True)             # stockable: the tile shows "x1"
        self.assertIs(st["Weapon_Sword_001"], False)        # gear never shows a count
        self.assertNotIn("Item_Cook_A_01", st)              # a cooked dish / elixir keeps the app's count > 1 rule
        self.assertNotIn("Item_Cook_C_17", st)

    def test_bow_burst(self):
        self.assertEqual(self.doc["shots"], {"Weapon_Bow_001": 3})

    def test_descriptions_are_the_captions_with_their_line_breaks(self):
        self.assertEqual(self.doc["desc"]["Weapon_Sword_001"], "A test sword.\nIt is made up.")
        self.assertEqual(self.doc["desc"]["Item_Cook_A_01"], "A test dish.")
        self.assertNotIn("Item_Cook_C_17", self.doc["desc"])      # empty caption
        self.assertNotIn("Item_Missing", self.doc["desc"])        # not an actor of the pouch or the icons

    def test_dish_and_elixir_words(self):
        self.assertEqual(self.doc["dishNames"], {"attack_up": "Mighty", "life_repair": "Sunny"})   # LifeRepair is HeartRepair in the messages
        self.assertEqual(self.doc["elixirs"], {"attack_up": {"name": "Mighty Elixir", "icon": "icons/Item_Cook_C_17_AttackUp.png"}})
        self.assertEqual(self.doc["effectDesc"]["attack_up"], {"1": "low.\n", "2": "mid.\n", "3": "high.\n"})
        self.assertEqual(self.doc["effectDesc"]["life_repair"], {"1": "repairs.\n"})
        self.assertEqual(self.doc["elixirDesc"], {"attack_up": {"1": "low elixir"}})

    def test_check(self):
        self.assertEqual(items.check(self.out), [])
        bad = dict(self.doc, power={"Weapon_Sword_001": -1}, shots={"Weapon_Bow_001": 4}, stack={"Item_Fruit_A": 1})
        with open(os.path.join(self.out, "items.json"), "w", encoding="utf-8") as fh:
            json.dump(bad, fh)
        probs = items.check(self.out)
        self.assertEqual(len(probs), 3)
        with open(os.path.join(self.out, "items.json"), "w", encoding="utf-8") as fh:
            json.dump(self.doc, fh)


def pane(magic, name, t=(0.0, 0.0), scale=(1.0, 1.0), size=(10.0, 10.0), origin=0, alpha=255, visible=True):
    body = bytes([1 if visible else 0, origin, alpha, 0]) + name.encode().ljust(24, b"\0") + bytes(8)
    body += struct.pack("<3f", t[0], t[1], 0.0) + struct.pack("<3f", 0, 0, 0) + struct.pack("<2f", *scale) + struct.pack("<2f", *size)
    return magic + struct.pack("<I", 8 + len(body)) + body


def flyt(sections):
    head = b"FLYT" + b"\xff\xfe" + struct.pack("<H", 0x14) + bytes(8) + struct.pack("<H", len(sections)) + bytes(2)
    return head + b"".join(sections)


class LayoutTreeTest(unittest.TestCase):
    def tree(self):
        S, E = b"pas1\x08\0\0\0", b"pae1\x08\0\0\0"
        return layout.tree(flyt([
            pane(b"pan1", "Root", size=(100, 100)),
            S, pane(b"pan1", "A", t=(10, 20), scale=(0.5, 0.5)),
            S, pane(b"pic1", "B", t=(8, -4), size=(40, 20)),
            pane(b"pic1", "B2", t=(0, 0)),
            E,
            b"ali1" + pane(b"ali1", "Align", t=(-6, 0), size=(30, 65))[4:],     # after the block: still A's
            S, pane(b"pan1", "C", t=(2, 2)), E,
            pane(b"pic1", "R", t=(30, 0), size=(20, 10), origin=2),
            E]))

    def test_parents_and_geometry(self):
        tr = {p["name"]: p for p in self.tree()}
        self.assertIsNone(tr["Root"]["parent"])
        self.assertEqual(self.tree()[tr["B"]["parent"]]["name"], "A")
        # a child's translation is in its parent's scale: A is half size, so B is (10 + 8 * .5, 20 - 4 * .5)
        self.assertEqual((tr["B"]["x"], tr["B"]["y"]), (14.0, 18.0))
        self.assertEqual((tr["B"]["w"], tr["B"]["h"]), (20.0, 10.0))

    def test_a_pane_can_own_a_second_block_after_an_alignment_pane(self):
        tr = self.tree()
        names = [p["name"] for p in tr]
        # the alignment pane is a pane (it is parsed), the block after it belongs to it, not to B2
        self.assertEqual(tr[names.index("Align")]["type"], "ali1")
        self.assertEqual(tr[tr[names.index("C")]["parent"]]["name"], "Align")

    def test_origin_names_the_edge(self):
        r = [p for p in self.tree() if p["name"] == "R"][0]
        self.assertEqual(r["origin"], (2, 0))
        cx, cy, w, h = layout.box(r)
        self.assertEqual((cx, cy, w, h), (20.0, 0.0, 20.0, 10.0))      # right edge at 30, so the center is 10 left of it


class ThemeGuardTest(unittest.TestCase):
    def test_check_wants_the_layouts_with_the_tile_art_and_refuses_blank_art(self):
        with tempfile.TemporaryDirectory() as out:
            d = os.path.join(out, "theme")
            os.makedirs(d)
            img = Image(4, 4)
            for i in range(0, len(img.data), 4):
                img.data[i:i + 4] = bytes((255, 200, 100, 255))
            write_png(os.path.join(d, "tileFx_speed.png"), img, 9, alpha=True)
            doc = {"version": 1, "colors": {}, "fonts": {}, "images": {"tileFx_speed": {"file": "tileFx_speed.png", "size": [4, 4]}}}
            with open(os.path.join(d, "theme.json"), "w") as fh:
                json.dump(doc, fh)
            self.assertEqual(len(theme.check(out)), 1)
            self.assertIn("without tileLayout", theme.check(out)[0])
            doc.update(tileLayout={"size": [90, 90]}, descLayout={"heart": {"step": 30}})
            with open(os.path.join(d, "theme.json"), "w") as fh:
                json.dump(doc, fh)
            self.assertEqual(theme.check(out), [])
            blank = Image(4, 4)
            write_png(os.path.join(d, "tileFx_speed.png"), blank, 9, alpha=True)
            self.assertIn("fully transparent", theme.check(out)[0])

    def test_builder_refuses_a_blank_pill(self):
        with tempfile.TemporaryDirectory() as d:
            b = theme.Builder(None, d)
            with self.assertRaises(ValueError):
                b.put("tilePowerPill", Image(4, 4), "made up")


if __name__ == "__main__":
    unittest.main()
