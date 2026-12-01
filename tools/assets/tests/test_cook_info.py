"""Tests of the item-tile art readers (BFLAN texture patterns, BFLYT pane positions) and of the item
descriptions, on made-up files."""
import os
import struct
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from jinx_companion_assets import bflan, bflyt, formats, msbt  # noqa: E402
from jinx_companion_assets.botw import items  # noqa: E402
from jinx_companion_assets.romfs import RomFS  # noqa: E402
import synth  # noqa: E402


def make_bflan(pane, textures, keys):
    """A BFLAN with one pai1 whose entry `pane` has an FLTP: keys = [(frame, texture index)]."""
    e = "<"
    names = b"".join(t.encode() + b"\0" for t in textures)
    name_offs, o = [], 4 * len(textures)
    for t in textures:
        name_offs.append(o)
        o += len(t) + 1
    table = struct.pack(e + "%dI" % len(textures), *name_offs) + names
    table += bytes(-len(table) % 4)
    ent_off_at = 20 + len(table)           # where the entry offset table starts (relative to the section)
    ent = bytearray(pane.encode().ljust(28, b"\0") + bytes([1, 0, 0, 0]) + struct.pack(e + "I", 36))
    tag = bytearray(b"FLTP" + bytes([1, 0, 0, 0]) + struct.pack(e + "I", 12))
    tag += bytes([0, 0, 1, 0]) + struct.pack(e + "HHI", len(keys), 0, 12)
    for f, i in keys:
        tag += struct.pack(e + "fHH", f, i, 0)
    ent += tag
    body = struct.pack(e + "HBBHHI", 10, 0, 0, len(textures), 1, ent_off_at) + table
    body += struct.pack(e + "I", ent_off_at + 4) + bytes(ent)
    sec = b"pai1" + struct.pack(e + "I", 8 + len(body)) + body
    return b"FLAN" + b"\xff\xfe" + struct.pack(e + "HIIH", 0x14, 0, 0x14 + len(sec), 1) + b"\0\0" + sec


def make_bflyt(panes):
    """panes: list of ("pan1", name, (x, y), (w, h)) or "pas1" / "pae1"."""
    e = "<"
    out = b""
    n = 0
    for p in panes:
        if p in ("pas1", "pae1"):
            out += p.encode() + struct.pack(e + "I", 8)
        else:
            _t, name, (x, y), (w, h) = p
            body = bytes([1, 4, 255, 0]) + name.encode().ljust(24, b"\0") + bytes(8)
            body += struct.pack(e + "fff", x, y, 0) + struct.pack(e + "fff", 0, 0, 0) + struct.pack(e + "ff", 1, 1) + struct.pack(e + "ff", w, h)
            out += b"pan1" + struct.pack(e + "I", 8 + len(body)) + body
        n += 1
    return b"FLYT" + b"\xff\xfe" + struct.pack(e + "HIIH", 0x14, 0, 0x14 + len(out), n) + b"\0\0" + out


class ArtReadersTest(unittest.TestCase):
    def test_texture_pattern(self):
        d = make_bflan("P_Icon_00", ["Dummy^r", "Nt_A^t", "Nt_B^t"], [(0.0, 1), (1.0, 2), (2.0, 1)])
        self.assertEqual(bflan.texture_pattern(d), {"P_Icon_00": [(0.0, "Nt_A^t"), (1.0, "Nt_B^t"), (2.0, "Nt_A^t")]})
        with self.assertRaises(formats.FormatError):
            bflan.texture_pattern(b"nope")

    def test_pane_positions_add_up_through_parents(self):
        d = make_bflyt([("pan1", "Root", (0, 0), (100, 100)), "pas1", ("pan1", "N_A", (10, -5), (30, 40)), "pas1",
                        ("pan1", "P_Icon", (3, 4), (32, 32)), "pae1", ("pan1", "N_B", (1, 1), (5, 5)), "pae1"])
        ps = bflyt.panes(d)
        by = {p["name"]: p for p in ps}
        self.assertEqual(by["P_Icon"]["pos"], (13.0, -1.0))
        self.assertEqual(by["P_Icon"]["path"], ["Root", "N_A"])
        self.assertEqual(by["N_B"]["pos"], (1.0, 1.0))
        self.assertEqual(by["N_A"]["size"], (30.0, 40.0))


class DescriptionsTest(unittest.TestCase):
    def test_descriptions_and_effect_sentences(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.join(tmp, "romfs")
            msgs = formats.sarc_build({
                "ActorType/Item.msbt": msbt.build({"Item_Fruit_A_Name": "Apple", "Item_Fruit_A_Desc": "A fruit.\\nSweet.",
                                                   "Item_Hidden_Desc": "no icon", "Item_Fruit_B_Desc": ""}),
                "StaticMsg/CookEffect.msbt": msbt.build({
                    "AttackUp_Name": "Mighty ", "AttackUp_Desc": "Grants low-level attack.\\n", "AttackUp_Desc_03": "Grants high-level attack.\\n",
                    "AttackUp_MedicineDesc": "Elixir text.", "GutsRecover_Desc": "Refills stamina.\\n"}),
                "ActorType/CookResult.msbt": msbt.build({"Item_Cook_C_17_BaseName": "Elixir"})})
            synth.write(os.path.join(root, "Message", "Msg_USen.product.ssarc"), msgs)
            for n in ("Item_Fruit_A", "Item_Fruit_B"):
                synth.write(os.path.join(root, "UI", "StockItem", n + ".sbitemico"), b"x")
            r = type("R", (), {"listdir": lambda s, rel: sorted(os.listdir(os.path.join(root, rel))),
                               "read": lambda s, rel: open(os.path.join(root, rel), "rb").read()})()
            desc, effect, elixir = items.descriptions(r)
            self.assertEqual(desc, {"Item_Fruit_A": "A fruit.\\nSweet."})   # no empty text, none without an icon
            self.assertEqual(effect["attack_up"], {"1": "Grants low-level attack.\\n", "3": "Grants high-level attack.\\n"})
            self.assertEqual(effect["stamina"], {"1": "Refills stamina.\\n"})
            self.assertEqual(elixir["attack_up"], {"1": "Elixir text."})
            self.assertNotIn("fire_resist", effect)


if __name__ == "__main__":
    unittest.main()
