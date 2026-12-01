"""Unit tests with synthetic inputs only (no game data):

    python3 -m unittest discover -s tools/assets/tests
"""
import json
import os
import struct
import sys
import tempfile
import unittest
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from jinx_companion_assets import bcn, bffnt, bflan, bntx, cli, fonts, formats, image, msbt  # noqa: E402
from jinx_companion_assets.botw import reveal, theme, tiles  # noqa: E402
import synth  # noqa: E402


def _load(path):
    with open(path) as fh:
        return json.load(fh)


class TestContainers(unittest.TestCase):
    def test_yaz0_literals(self):
        data = bytes(range(256)) * 3 + b"tail"
        self.assertEqual(formats.yaz0_decompress(formats.yaz0_compress_stored(data)), data)

    def test_yaz0_backrefs(self):
        # "abc" then copy 9 bytes from distance 3 (overlapping), then 0x12+ long copy.
        body = bytes([0b11100000]) + b"abc" + bytes([0x70, 0x02]) + bytes([0x00, 0x02, 0x00])
        stream = b"Yaz0" + (3 + 9 + 0x12).to_bytes(4, "big") + bytes(8) + body
        out = formats.yaz0_decompress(stream)
        self.assertEqual(out, (b"abc" * 20)[:30])

    def test_sarc_roundtrip(self):
        files = {"a/b.bin": b"hello", "Map/x.smubin": bytes(100), "z": b"1"}
        for little in (True, False):
            s = formats.Sarc(formats.sarc_build(files, little))
            self.assertEqual(sorted(s.names()), sorted(files))
            for k, v in files.items():
                self.assertEqual(s.get(k), v)

    def test_byml_roundtrip(self):
        doc = {"List": [{"X": 1.5, "Name": "Tower01", "On": True, "N": -3}, [1, 2, "s"]], "Empty": None}
        for little in (True, False):
            got = formats.byml_load(formats.byml_build(doc, little))
            self.assertEqual(got["List"][0]["Name"], "Tower01")
            self.assertAlmostEqual(got["List"][0]["X"], 1.5)
            self.assertIs(got["List"][0]["On"], True)
            self.assertEqual(got["List"][0]["N"], -3)
            self.assertEqual(got["List"][1], [1, 2, "s"])
            self.assertIsNone(got["Empty"])

    def test_msbt(self):
        m = msbt.build({"Dungeon001": "Test Shrine", "Tower01": "Test Tower"})
        self.assertEqual(msbt.parse(m), {"Dungeon001": "Test Shrine", "Tower01": "Test Tower"})


class TestTextures(unittest.TestCase):
    def test_deswizzle_inverse(self):
        # Swizzle a linear buffer with the GOB address formula, then deswizzle it.
        w_units, h_units, bpu, bh = 40, 72, 4, 2
        lin = bytes((i * 7) & 255 for i in range(w_units * h_units * bpu))
        pitch = w_units * bpu
        gobs_x = (pitch + 63) // 64
        size = gobs_x * 512 * bh * ((h_units + 8 * bh - 1) // (8 * bh))
        sw = bytearray(size)
        for y in range(h_units):
            for xb in range(pitch):
                a = ((y // (8 * bh)) * 512 * bh * gobs_x + (xb // 64) * 512 * bh + ((y % (8 * bh)) // 8) * 512
                     + ((xb % 64) // 32) * 256 + ((y % 8) // 2) * 64 + ((xb % 32) // 16) * 32 + (y % 2) * 16 + xb % 16)
                sw[a] = lin[y * pitch + xb]
        self.assertEqual(bntx.deswizzle(w_units, h_units, bpu, bh, bytes(sw)), lin)

    def test_bc1(self):
        blk = struct.pack("<HHI", 0xF800, 0x001F, 0x55555555)  # every pixel index 1 = blue
        px = bcn.bc1(blk, 1, 1)
        self.assertEqual(px[:4], bytes((0, 0, 255, 255)))
        blk = struct.pack("<HHI", 0xF800, 0x001F, 0)
        self.assertEqual(bcn.bc1(blk, 1, 1)[:4], bytes((255, 0, 0, 255)))

    def test_bc4(self):
        blk = bytes([200, 100]) + bytes(6)  # all index 0 -> 200
        px = bcn.bc4(blk, 1, 1)
        self.assertEqual(px[:4], bytes((200, 200, 200, 255)))

    def test_bc7_mode6_white(self):
        v = 1 << 6  # mode 6
        pos = 7
        for _ in range(8):  # R0 R1 G0 G1 B0 B1 A0 A1, 7 bits each
            v |= 0x7F << pos
            pos += 7
        v |= 0b11 << pos  # p-bits
        px = bcn.bc7(v.to_bytes(16, "little"), 1, 1)
        self.assertEqual(px[:4], b"\xff\xff\xff\xff")

    def test_bntx_linear(self):
        rgba = synth.pattern(5, 3)
        tex = bntx.find_bntx(b"FRES" + bytes(12) + synth.bntx_linear_rgba("t", 5, 3, rgba))[0]
        w, h, px = tex.rgba()
        self.assertEqual((w, h, px), (5, 3, rgba))

    def test_comp_sel_bc4_mask(self):
        # comp_sel 0x02010101: RGB = one, A = red (the game's white alpha masks)
        out = bntx.apply_comp_sel(bytes((10, 20, 30, 255)), 0x02010101)
        self.assertEqual(out, bytes((255, 255, 255, 10)))


class TestImages(unittest.TestCase):
    def test_png_roundtrip(self):
        img = image.Image(7, 5, synth.pattern(7, 5))
        img.data[3] = 0
        back = image.read_png(image.png_bytes(img))
        self.assertEqual(bytes(back.data), bytes(img.data))

    def test_half(self):
        img = image.Image(4, 2, bytes([10] * 16 + [20] * 16))
        self.assertEqual(bytes(image.half(img).data), bytes([15] * 8))

    def test_tint(self):
        img = image.Image(1, 1, bytes((255, 255, 255, 128)))
        out = theme.tint(img, (0, 0, 0, 0), (255, 252, 198, 255))
        self.assertEqual(bytes(out.data), bytes((255, 252, 198, 128)))

    def test_heart_quadrants(self):
        img = image.Image(4, 4, bytes((255, 0, 0, 255)) * 16)
        parts = [theme.quadrant(img, k, 0) for k in (1, 2, 3, 4)]
        opaque = [{(x, y) for y in range(4) for x in range(4) if p.pixel(x, y)[3]} for p in parts]
        self.assertEqual(opaque[0], {(x, y) for y in (0, 1) for x in (2, 3)})    # 1: top right
        self.assertEqual(opaque[1], {(x, y) for y in (2, 3) for x in (2, 3)})    # 2: bottom right
        self.assertEqual(opaque[2], {(x, y) for y in (2, 3) for x in (0, 1)})    # 3: bottom left
        self.assertEqual(opaque[3], {(x, y) for y in (0, 1) for x in (0, 1)})    # 4: top left
        self.assertEqual(set().union(*opaque), {(x, y) for y in range(4) for x in range(4)})
        self.assertEqual(sum(len(o) for o in opaque), 16)                        # no overlap

    def test_heart_quadrants_overlap(self):
        img = image.Image(8, 8, bytes((255, 0, 0, 255)) * 64)
        q1 = theme.quadrant(img, 1)             # top right, two pixels past the middle lines
        self.assertEqual([x for x in range(8) if q1.pixel(x, 0)[3]], [2, 3, 4, 5, 6, 7])
        self.assertEqual([y for y in range(8) if q1.pixel(7, y)[3]], [0, 1, 2, 3, 4, 5])

    def test_trimmed_drops_the_margin(self):
        img = image.Image(6, 6)
        for y in range(2, 5):
            for x in range(1, 4):
                img.data[(y * 6 + x) * 4:(y * 6 + x) * 4 + 4] = bytes((9, 9, 9, 255))
        out = theme.trimmed(img)
        self.assertEqual((out.w, out.h), (3, 3))
        self.assertTrue(all(out.pixel(x, y)[3] == 255 for y in range(3) for x in range(3)))

    def test_greyed_keeps_shape(self):
        img = image.Image(2, 1, bytes((255, 0, 0, 200, 9, 9, 9, 0)))
        out = theme.greyed(img)
        self.assertEqual(out.pixel(0, 0), (112, 112, 112, 140))
        self.assertEqual(out.pixel(1, 0)[3], 0)

    def test_window_slices(self):
        corner = image.Image(8, 8, bytes((255, 255, 255, 255)) * 64)
        img, sl = theme.window(corner, (0, 0, 0, 255))
        self.assertEqual(sl, [8, 8, 8, 8])
        self.assertEqual((img.w, img.h), (24, 24))


class TestFonts(unittest.TestCase):
    @staticmethod
    def _font(tag, payload):
        # A font with one table holding the payload (made-up bytes)
        return tag + struct.pack(">HHHH", 1, 16, 0, 0) + struct.pack(">4sIII", b"glyf", 0, 28, len(payload)) + payload

    def test_obfuscation_roundtrip(self):
        for tag in (b"OTTO", b"\x00\x01\x00\x00", b"true"):
            for key in (0xA5A5F00D, 0, 0xFFFFFFFF):
                font = self._font(tag, bytes(range(37)))
                self.assertEqual(fonts.decode_obfuscated(fonts.obfuscate(font, key)), font)

    def test_obfuscation_refuses_non_fonts(self):
        for data in (fonts.obfuscate(b"OTTO" + bytes(range(37)), 0x1234),  # table record outside the font
                     fonts.obfuscate(b"NOPE" + bytes(40), 0x1234), b"12345678", b"short"):
            with self.assertRaises((ValueError, struct.error)):
                fonts.decode_obfuscated(data)

    def test_trace_square(self):
        w = h = 10
        cov = bytearray(w * h)
        for y in range(2, 8):
            for x in range(3, 7):
                cov[y * w + x] = 255
        cs = bffnt.trace(bytes(cov), w, h)
        self.assertEqual(len(cs), 1)
        self.assertAlmostEqual(abs(bffnt.area(cs[0])), 4 * 6, delta=1.0)

    def test_ttf_tables(self):
        sq = [[(100, 0), (100, 700), (600, 700), (600, 0)]]
        data = bffnt.write_ttf([(500, []), (700, sq)], {0x41: 1}, 1000, 800, 200, "Test Font")
        n = struct.unpack(">H", data[4:6])[0]
        tags = {data[12 + 16 * i:16 + 16 * i] for i in range(n)}
        self.assertTrue({b"head", b"glyf", b"cmap", b"loca", b"hmtx", b"maxp", b"name", b"OS/2"} <= tags)
        # whole-file checksum is the magic the head adjustment aims for
        b = data + bytes(-len(data) % 4)
        self.assertEqual(sum(struct.unpack(">%dI" % (len(b) // 4), b)) & 0xFFFFFFFF, 0xB1B0AFBA)


class TestAnimation(unittest.TestCase):
    def test_step_sample(self):
        keys = [(1.0, 255.0, 0.0), (2.0, 255.0, 0.0), (2.0, 0.0, 0.0)]
        self.assertEqual(bflan.sample(keys, 0), 255.0)
        self.assertEqual(bflan.sample(keys, 2), 0.0)


class TestBuild(unittest.TestCase):
    def test_world_mapping(self):
        self.assertEqual(tiles.world_to_pixel(-6000, -5000, 0), (0.0, 0.0))
        x, y = tiles.world_to_pixel(6000, 5000, 0)
        self.assertAlmostEqual(x, 256.0)
        self.assertAlmostEqual(y, 256.0 * 10000 / 12000)

    def test_cli_end_to_end(self):
        old = tiles.SOURCES
        tiles.SOURCES = [("MapTex1_", 8, 0)]
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = synth.make_romfs(os.path.join(tmp, "romfs"))
                out = os.path.join(tmp, "data")
                rc = cli.main(["build", "--romfs", root, "--out", out, "--only", "tiles,icons,points,items",
                               "--max-zoom", "3", "--jobs", "1"])
                self.assertEqual(rc, 0)
                meta = _load((os.path.join(out, "tiles", "meta.json")))
                self.assertEqual(meta["bounds"], [-6000, -5000, 6000, 5000])
                self.assertTrue(os.path.isfile(os.path.join(out, "tiles", "3", "0", "0.png")))
                # level 3: 8 x 7 tiles cover the 12000 x 10000 map (row 6 partly)
                self.assertFalse(os.path.exists(os.path.join(out, "tiles", "3", "0", "7.png")))
                idx = _load((os.path.join(out, "icons", "index.json")))
                self.assertEqual(idx["items"], ["Item_Test_A", "Weapon_Test_001"])
                pts = _load((os.path.join(out, "points.json")))["points"]
                shrine = next(p for p in pts if p["id"] == "Dungeon900")
                self.assertEqual((shrine["type"], shrine["name"], shrine["flag"]), ("shrine", "Test Shrine", "Open_Dungeon900"))
                self.assertTrue(shrine["travel"])
                names = _load(os.path.join(out, "items.json"))["names"]
                self.assertEqual(names, {"Item_Test_A": "Test Fruit", "Weapon_Test_001": "Test Blade"})
                tower = next(p for p in pts if p["type"] == "tower")
                self.assertEqual((tower["id"], tower["flag"]), ("Tower90", "MapTower_90"))
                self.assertEqual(tower["flags"]["found"], "Location_MapTower90")
                self.assertEqual(next(p for p in pts if p["id"] == "TestHatago")["travel"], False)
                self.assertFalse(any(p["icon"] == "ShopYorozu" for p in pts))
                # second run: nothing to do
                self.assertEqual(cli.main(["build", "--romfs", root, "--out", out, "--only", "tiles,icons,points,items",
                                           "--max-zoom", "3", "--jobs", "1"]), 0)
                self.assertEqual(cli.main(["check", "--out", out, "--only", "tiles,icons,points,items"]), 0)
                # a damaged tile is found by --check
                with open(os.path.join(out, "points.json"), encoding="utf-8") as fh:
                    doc = json.load(fh)
                good = json.dumps(doc)
                doc["points"][0]["id"] = "Dungeon9001"  # not the module's form
                with open(os.path.join(out, "points.json"), "w", encoding="utf-8") as fh:
                    json.dump(doc, fh)
                self.assertEqual(cli.main(["check", "--out", out, "--only", "points"]), 1)
                with open(os.path.join(out, "points.json"), "w", encoding="utf-8") as fh:
                    fh.write(good)
                with open(os.path.join(out, "tiles", "0", "0", "0.png"), "wb") as fh:
                    fh.write(b"not a png")
                self.assertEqual(cli.main(["check", "--out", out, "--only", "tiles"]), 1)
        finally:
            tiles.SOURCES = old


class TestRecipes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = synth.make_romfs(os.path.join(cls.tmp.name, "romfs"), cooking=True)
        cls.out = os.path.join(cls.tmp.name, "data")
        cls.root = root
        cls.rc = cli.main(["build", "--romfs", root, "--out", cls.out, "--only", "items,icons,recipes", "--jobs", "1"])
        cls.doc = _load(os.path.join(cls.out, "recipes.json"))
        cls.dish = {d["name"]: d for d in cls.doc["dishes"]}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_build_and_check(self):
        self.assertEqual(self.rc, 0)
        self.assertEqual(cli.main(["check", "--out", self.out, "--only", "recipes"]), 0)
        self.assertEqual(self.doc["heartsMul"], 2.0)

    def test_dishes_named_and_made_from_what_the_inventory_holds(self):
        self.assertEqual(sorted(self.dish), ["Syn Fruit Mix", "Syn Pair", "Syn Salted Shroom", "Syn Shroom Plate"])
        self.assertNotIn("Syn Ghost Dish", self.dish)  # its only ingredient has no name or icon

    def test_tile_facts(self):
        from jinx_companion_assets.botw import items
        doc = _load(os.path.join(self.out, "items.json"))
        self.assertEqual(doc["power"], {"Armor_Syn_Head": 4, "Weapon_Syn_Bow": 12, "Weapon_Syn_Shield": 9, "Weapon_Syn_Sword": 7})
        self.assertTrue(doc["stack"]["Item_Syn_FruitA"])           # the tag CanStack
        self.assertFalse(doc["stack"]["Item_Syn_FruitB"])
        self.assertFalse(doc["stack"]["Item_Cook_Syn_01"])         # a cooked dish
        self.assertFalse(doc["stack"]["Weapon_Syn_Sword"])
        self.assertEqual(doc["shots"], {"Weapon_Syn_Bow": 3})
        self.assertEqual(items.check(self.out), [])

    def test_groups_hold_only_named_items(self):
        g = self.doc["groups"]
        self.assertEqual(sorted(g), ["CookFruit", "CookMeat", "CookMushroom"])
        self.assertEqual(g["CookFruit"], {"label": "fruit", "items": ["Item_Syn_FruitA", "Item_Syn_FruitB"]})
        self.assertEqual(g["CookMushroom"]["items"], ["Item_Syn_ShroomA", "Item_Syn_ShroomB"])

    def test_slots(self):
        mix = self.dish["Syn Fruit Mix"]["variants"]
        # the one-fruit recipe first (fewest slots), then the two-fruit one
        self.assertEqual([len(v["slots"]) for v in mix], [1, 2])
        self.assertTrue(mix[0].get("single"))
        self.assertEqual(mix[1]["slots"], [{"groups": ["CookFruit"]}] * 2)
        salted = self.dish["Syn Salted Shroom"]["variants"][0]
        self.assertEqual(salted["slots"], [{"items": ["Item_Syn_Salt"]}, {"groups": ["CookMushroom"]}])
        self.assertEqual(salted["hb"], 4)
        pair = self.dish["Syn Pair"]["variants"]
        self.assertEqual(pair[0]["slots"], [{"items": ["Item_Syn_FruitA", "Item_Syn_Salt"]}])  # one slot, two ways
        self.assertEqual(pair[1]["slots"], [{"items": ["Item_Syn_FruitA", "Item_Syn_FruitB"]}, {"groups": ["CookMeat"]}])
        # a slot of a known group and an unknown one keeps the known one
        self.assertEqual(self.dish["Syn Shroom Plate"]["variants"][0]["slots"], [{"groups": ["CookMushroom"]}])

    def test_ingredient_values(self):
        i = self.doc["ingredients"]
        self.assertEqual(i["Item_Syn_FruitA"], {"hp": 2, "fx": "cold_resist", "pts": 1})
        self.assertEqual(i["Item_Syn_ShroomA"], {"hp": 2, "fx": "stamina", "pts": 2})
        self.assertEqual(i["Item_Syn_Salt"], {})
        self.assertEqual(i["Item_Syn_Meat"], {"hp": 6})
        self.assertNotIn("Item_Syn_Odd", i)  # in no slot, in no group
        self.assertEqual(self.doc["names"]["Item_Cook_Syn_01"], "Syn Fruit Mix")

    def test_up_to_date_and_damage_found(self):
        self.assertEqual(cli.main(["build", "--romfs", self.root, "--out", self.out, "--only", "recipes", "--jobs", "1"]), 0)
        path = os.path.join(self.out, "recipes.json")
        with open(path, encoding="utf-8") as fh:
            good = fh.read()
        try:
            for damage in (lambda d: d["dishes"][0]["variants"][0]["slots"].append({"groups": ["CookNone"]}),
                           lambda d: d["dishes"][0]["variants"][0].update(slots=[]),
                           lambda d: d["names"].pop(d["dishes"][0]["id"]),
                           lambda d: d["dishes"].clear()):
                doc = json.loads(good)
                damage(doc)
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(doc, fh)
                self.assertEqual(cli.main(["check", "--out", self.out, "--only", "recipes"]), 1)
        finally:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(good)


if __name__ == "__main__":
    unittest.main()


class TestReveal(unittest.TestCase):
    """The reveal part on a made-up map: 15 towers, tower n alone in its own cell, and the
    first cell (Z-0) shared by towers 1 and 2 (tower 1 on its left half, tower 2 on its right)."""
    COLS = "ZABCDEFGHIJK"

    def make(self, root):
        px = 8
        gray = bytes([40, 40, 60, 255]) * (px * px)

        def put(name, rgba):
            tex = synth.bntx_linear_rgba("cell", px, px, rgba)
            synth.write(os.path.join(root, "UI/MapTex/MainField/MapTex1_%s.sbmaptex" % name),
                        formats.yaz0_compress_stored(b"FRES" + bytes(60) + tex))

        def halves(left, right):
            return bytes(v for y in range(px) for x in range(px) for v in (left if x < px // 2 else right))

        lit = [200, 150, 50, 255]
        dark = [40, 40, 60, 255]
        cells = ["Z-0"] + ["%s-0" % c for c in self.COLS[1:]] + ["Z-1", "A-1", "B-1"]
        lists = [[cells[n]] for n in range(15)]
        lists[1].append("Z-0")                      # tower 2 shares the first cell
        for n, c in enumerate(cells):
            if c == "Z-0":
                put("Z-0_0", gray)
                put("Z-0_1", halves(lit, dark))     # tower 1 alone: the left half
                put("Z-0_2", halves(dark, lit))     # tower 2 alone: the right half
            else:
                put(c, bytes(lit * (px * px)))
                put(c + "_0", gray)
        os.makedirs(os.path.join(root, "UI/StockItem"), exist_ok=True)
        area = {"List": lists, "Mask": {"Z-0": 3}, "SubList": [], "SubMask": {}, "SubMaskInfo": {}}
        loc = [{"MessageID": "WestSpot", "ShowLevel": 4, "Translate": {"X": -5800.0, "Y": 0.0, "Z": -4500.0}, "Type": 5},
               {"MessageID": "EastSpot", "ShowLevel": 8, "Translate": {"X": -5100.0, "Y": 0.0, "Z": -4500.0}, "Type": 0},
               {"MessageID": "MapRegion_Test", "ShowLevel": 1, "Translate": {"X": 3000.0, "Y": 0.0, "Z": 0.0}, "Type": 6}]
        packed = {"UI/MapTex/MainFieldArea.byaml": formats.yaz0_compress_stored(formats.byml_build(area)),
                  "Map/MainField/Location.smubin": formats.yaz0_compress_stored(formats.byml_build(loc))}
        synth.write(os.path.join(root, "Pack/Bootup.pack"), formats.sarc_build(packed))
        msgs = formats.sarc_build({"StaticMsg/LocationMarker.msbt": msbt.build(
            {"WestSpot": "West Spot", "EastSpot": "East Spot", "MapRegion_Test": "Test Region"})})
        synth.write(os.path.join(root, "Pack/Bootup_USen.pack"),
                    formats.sarc_build({"Message/Msg_USen.product.ssarc": formats.yaz0_compress_stored(msgs)}))

    def test_mask_picture_choice_and_outlines(self):
        old = (tiles.SOURCES, reveal.CELL_PX, reveal.W, reveal.H, reveal.UNIT, reveal.MIN_RING, reveal.VTILE)
        tiles.SOURCES = [("MapTex1_", 8, 0)]
        reveal.CELL_PX, reveal.W, reveal.H, reveal.UNIT, reveal.MIN_RING, reveal.VTILE = 4, 48, 40, 250.0, 2, 2
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = os.path.join(tmp, "romfs")
                self.make(root)
                out = os.path.join(tmp, "data")
                os.makedirs(out)
                rc = cli.main(["build", "--romfs", root, "--out", out, "--only", "reveal", "--hidden-zoom", "3"])
                self.assertEqual(rc, 0)
                regs = _load(os.path.join(out, "regions.json"))["regions"]
                self.assertEqual([r["id"] for r in regs], ["rg:%02d" % n for n in range(1, 16)])

                def inside(n, x, z):  # even-odd over the region's rings
                    ins = False
                    for ring in regs[n - 1]["polygons"]:
                        k = len(ring) // 2
                        for i in range(k):
                            xi, zi, xj, zj = ring[2 * i], ring[2 * i + 1], ring[2 * i - 2], ring[2 * i - 1]
                            if (zi > z) != (zj > z) and x < (xj - xi) * (z - zi) / (zj - zi) + xi:
                                ins = not ins
                    return ins
                # the shared cell: tower 1 holds its left half, tower 2 its right half
                self.assertTrue(inside(1, -5800, -4500) and not inside(1, -5100, -4500))
                self.assertTrue(inside(2, -5100, -4500) and not inside(2, -5800, -4500))
                # a tower alone in its cell covers all of it, and nothing of the others
                self.assertTrue(inside(3, -3500, -4500) and not inside(3, -5100, -4500) and not inside(4, -3500, -4500))
                # the cell table: covered (1) or partly (2) or untouched (0), row by row from the north-west
                self.assertEqual(regs[0]["cells"][0], "2")
                self.assertEqual(regs[2]["cells"][2], "1")
                self.assertEqual(regs[2]["cells"][1], "0")
                labs = _load(os.path.join(out, "labels.json"))["labels"]
                by = {l["name"]: l for l in labs}
                self.assertEqual((by["West Spot"]["region"], by["East Spot"]["region"]), (1, 2))
                self.assertEqual((by["West Spot"]["showLevel"], by["Test Region"]["type"]), (4, 6))
                self.assertTrue(os.path.isfile(os.path.join(out, "tiles_hidden", "3", "0", "0.png")))
                # the shared cell has a picture per proper subset; a cell with one tower has none
                meta = _load(os.path.join(out, "tiles_cells", "meta.json"))
                self.assertEqual(sorted(meta["variants"]), ["Z-0_1", "Z-0_2"])
                self.assertEqual((meta["masks"]["Z-0"], meta["masks"]["A-0"], meta["tileSize"], meta["maxZoom"]), (3, 2, 2, 1))

                def tile_px(v, tx):
                    with open(os.path.join(out, "tiles_cells", v, "1", str(tx), "0.png"), "rb") as fh:
                        im = image.read_png(fh.read())
                    self.assertEqual((im.w, im.h), (2, 2))
                    return im.pixel(0, 0)[:3]
                # the tower alone: its half lit, the other dark
                self.assertEqual((tile_px("Z-0_1", 0), tile_px("Z-0_1", 1)), ((200, 150, 50), (40, 40, 60)))
                self.assertEqual((tile_px("Z-0_2", 0), tile_px("Z-0_2", 1)), ((40, 40, 60), (200, 150, 50)))
                self.assertTrue(os.path.isfile(os.path.join(out, "tiles_cells", "Z-0_1", "0", "0", "0.png")))
                self.assertTrue(os.path.isfile(os.path.join(out, "tiles_cells", "Z-0_1", "-2", "0", "0.png")))  # the whole-map look
                self.assertEqual(meta["minZoom"], -2)
                self.assertFalse(os.path.exists(os.path.join(out, "tiles_cells", "A-0_2")))
                self.assertEqual(cli.main(["check", "--out", out, "--only", "reveal"]), 0)
                with open(os.path.join(out, "regions.json"), "w") as fh:
                    fh.write('{"version":1,"regions":[]}')
                self.assertEqual(cli.main(["check", "--out", out, "--only", "reveal"]), 1)
        finally:
            tiles.SOURCES = old[0]
            reveal.CELL_PX, reveal.W, reveal.H, reveal.UNIT, reveal.MIN_RING, reveal.VTILE = old[1:]

    def test_rings_and_simplify(self):
        old = (reveal.W, reveal.H)
        reveal.W, reveal.H = 12, 8
        try:
            rows = [bytearray(12) for _ in range(8)]
            for y in range(1, 7):
                for x in range(1, 11):
                    rows[y][x] = 1
            for y in range(3, 5):
                for x in range(4, 8):
                    rows[y][x] = 0                  # a hole
            rs = reveal.rings([bytes(r) for r in rows])
            areas = sorted(reveal.area(r) for r in rs)
            self.assertEqual(len(rs), 2)
            self.assertEqual(sorted(abs(a) for a in areas), [8.0, 60.0])
            self.assertLess(areas[0] * areas[1], 0)  # outer and hole run the opposite ways
            line = [(x, 0) for x in range(10)] + [(9, y) for y in range(1, 10)] + [(x, 9) for x in range(8, -1, -1)] + [(0, y) for y in range(8, 0, -1)]
            self.assertEqual(len(reveal.simplify(line, 0.5)), 4)
        finally:
            reveal.W, reveal.H = old


class TestMarkers(unittest.TestCase):
    def solid(self, n, rgba):
        return image.Image(n, n, bytearray(bytes(rgba) * (n * n)))

    def test_pin_art_keeps_the_layouts_proportions(self):
        icon = self.solid(64, (255, 0, 0, 255))
        shadow = self.solid(64, (0, 0, 0, 255))
        # picture 36 px, shadow 62 px in the layout: the shadow is 1.7 times the picture, so wider than the
        # canvas cap (1.5 times the picture), and the canvas is the cap
        out = theme.pin_art(icon, shadow, 36, 62)
        self.assertEqual((out.w, out.h), (96, 96))
        self.assertEqual(bytes(out.data[(48 * 96 + 48) * 4:(48 * 96 + 48) * 4 + 4]), bytes((255, 0, 0, 255)))   # picture on top
        self.assertEqual(out.data[3], 255)                                                                        # shadow at the corner
        # no shadow: the picture alone, at its own size
        self.assertEqual(theme.pin_art(icon, None, 36, 0).w, 64)

    def test_stepped_pattern_holds_the_last_key(self):
        pat = [(15.0, "a"), (16.0, "b"), (34.0, "c")]
        self.assertEqual([theme.stepped(pat, f) for f in (15, 16, 20, 34, 37)], ["a", "b", "b", "c", "c"])
        self.assertIsNone(theme.stepped(pat, 3))
