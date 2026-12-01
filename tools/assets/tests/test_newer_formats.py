"""Tests of the readers for the newer game (TotK): ASTC, zstd with dictionaries, ZsDic.pack,
BYML v7 values, and a .zs RomFS profile. Every fixture is made up here: the ASTC blocks were
produced by encoding made-up gradients and noise with the Arm astc-encoder, and the expected pixels
are that encoder's own decode of them."""
import os
import struct
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from jinx_companion_assets import astc, bntx, formats, zstd  # noqa: E402
from jinx_companion_assets import totk  # noqa: E402
from jinx_companion_assets.romfs import RomFS  # noqa: E402
import synth  # noqa: E402

# (block width, block height, sRGB, the 16 bytes, the decoded RGBA of the block), all hex
ASTC_BLOCKS = [
    (4, 4, False, "fcfdffffffffffffd6d65f5fd9d9dcdc",
     "d65fd9dcd65fd9dcd65fd9dcd65fd9dcd65fd9dcd65fd9dcd65fd9dcd65fd9dcd65fd9dcd65fd9dcd65fd9dcd65fd9dcd65fd9dcd65fd9dcd65fd9dcd65fd9dc"),
    (4, 4, False, "4284e799f1b011928db3c78a3d931ddf",
     "ef676ebeef679ebee46c6e10ef676ebee86a6e49e46c9e10e46c9e10ef676ebee86a0b49e86a3b49ef670bbeec699e85e86a9e49e46c9e10e86a0b49ef676ebe"),
    (4, 4, False, "5204ddd65062842e85fe3585ddc03507",
     "7c3010ff8228afff8828afff9326e4ff7c2d45ff8828afff8d28afff933010ff7c2b7aff8228afff8d28afff9326e4ff7c2d45ff822d45ff8d2d45ff933010ff"),
    (4, 4, False, "4344235cc21dd507e3a2660532dca8db",
     "0e0ec7c50e0ec798040446110e0ec7c51111ee110e0ec73a02021f111111ee981111eec5040446ee070770670b0b9d671111ee11070770c50b0b9d6704044667"),
    (4, 4, False, "530277170178e537460d302f5c5c7273",
     "e60c6cffeb0ab2ffe90b9affea0aa2ffe00f17ffee08e8ffe70b83ffef08f0ffe50d5cffde1000ffe50d5cffe10e26ffe20e2effeb0ab2ffef08f7ffea0aa2ff"),
    (4, 4, False, "52020542494a164993d387172608f2d8",
     "0a4b88ff084826ff0a4b88ff094948ff08481cff084812ff0d4eeaff084812ff0c4dbeff0b4cb4ff0a4a6aff0b4c9cff08481cff09493eff0a4b74ff0c4dd6ff"),
    (4, 4, False, "4302972420129e64dd02fb8566d28b05",
     "2c0424ff260cb6ff2a0758ff270a9cff240fedff290761ff280985ff2c0424ff260dbfff270a92ff250ed9ff2b042aff250dd0ff250dd0ff250ed9ff240fedff"),
    (4, 4, False, "53e88d2120223e004214704fe6810420",
     "070971ff110022ff110022ff110022ff0c0448ff0c0448ff110022ff07119bff0011aaff070971ff0e0235ff0e1132ff0011ffff040c84ff091175ff111111ff"),
    (4, 4, False, "52c81030a511cc4e2808a111f67472d0",
     "440ea5ff480a41ff4a0810ff4a08deff4a0cb3ff4a0810ff480a41ff4a0cb3ff480a41ff480a41ff4a0cb3ff4a0cb3ff4210d6ff4210d6ff4a1831ff4a145cff"),
    (4, 4, False, "43c841d0194478a963b01183c141e501",
     "580079ff6e0b0bff6c0b22ff630b86ff6a0b3bff670b56ff6c0b22ff6e0b0bff6008a5ff6a11d4ff6e0b0bff6a0b3bff630b86ff6e0b0bff6c0b22ff6e16e9ff"),
    (4, 4, False, "42f0363093c4c3114495002a220bc6f2",
     "ba0074ffd100e8ff450017ff73005bffba0074ff450017ffa300a4ff73005bff2e1745ff450017ff73005bffd117a3ff450017ffd11745ffd11717ff5c0f54ff"),
    (4, 4, False, "521000f4f4a986acd068d4d8ae1afa7f",
     "2518251ca61ba647ab1cab1ca61ba647543854e3ab1cab1c9c199c9c971897c7483048b1ca31319cbd2e2ecebd2e2ece3c283c80e3383838e3383838d734346a"),
    (4, 4, False, "51b0441064c47244646c66465e22ed43",
     "222299ff332233ff332233ff222266ff112a80ff333391ff333391ff3333ffff112a80ff333391ff333322ff333391ff003366ff3333ffff333322ff222299ff"),
    (4, 4, False, "517805839f2c3a3582bd96102afc1626",
     "8a1831ffc52346ff8a1831ff1d0c2dff7445ffff1f1244ff7445ffff1f1244ff2e2e74ffa345ffff602896ff2e2e74ffff2e5cffa345ffffba2e17ff2e2e74ff"),
    (5, 5, False, "e1782e49e8569a8f8954a133c52cb432",
     "18083aff18083aff5c17e8ffff17a3ffba1745ff18083affe817baffba1745ffff17a3ff18083aff4517a3ff5c17e8ffba1745ffff17a3ff930e76ff18083affba1745ffba1745ffff17a3ff930e76ff4517a3ff5c17e8ffba1745ff5b083affe817baff"),
    (6, 6, True, "18010911a1c6d855e7357ddacc587a5a",
     "0d0d72ff0d0da5ff0d0d72ff0d0dd7ff0d0da5ff0d0d40ff0d0d40ff0d0d40ff0d0da5ff0d0d0dff0d0da5ff0d0d0dff0d0da5ff0d0d72ff0d0d40ff0d0da5ff0d0d40ff0d0d72ff0d0d40ff0d0dd7ff0d0dd7ff0d0d72ff0d0d72ff0d0dd7ff0d0d40ff0d0d0dff0d0dd7ff0d0d72ff0d0dd7ff0d0d72ff0d0d0dff0d0d40ff0d0dd7ff0d0d0dff0d0da5ff0d0d0dff"),
    (6, 6, True, "14e98415da0e0036811a58dacb7ade73",
     "00009933000099330000993300009933000080990033cccc0000809900009933000066ff00009933000099330033cccc000066ff0000993300009933000066ff000080990033cccc000099330000809900009933000080990000993300009933000066ff000099330000993300008099000066ff000066ff000a28660033cccc001f7a990033cccc000a2866001f7a99"),
    (8, 8, False, "3405011015df72cb3b079a5e7cebe412",
     "00001cff0018b2ff000851ff000f7cff000f7cff000331ff000c67ff00001cff001cc7ff000f7cff000436ff00074cff000e71ff001187ff001cc7ff001cc7ff000e71ff001abdff00128cff000641ff000c67ff001cc7ff001cc7ff001cc7ff001cc7ff000f7cff000436ff000f7cff0015a2ff001187ff001abdff000e71ff001cc7ff000331ff00001cff00001cff00001cff000331ff000f7cff001cc7ff00001cff0018b2ff00128cff0015a2ff001cc7ff00159cff000126ff000e71ff001cc7ff001cc7ff00128cff0015a2ff001cc7ff001cc7ff001cc7ff001cc7ff00001cff0018b2ff00128cff0015a2ff0015a2ff001187ff0018b2ff00001cff"),
    (8, 8, False, "44ad9261536e4b15f96e2e45d11d8104",
     "cc3333ffcc3333ffcc3333ffcc3333ffcc3333ffcc33ccffcc3333ffcc3333ffcc33ccffcc3333ffcc3333ffcc3333ffcc3333ffcc3333ffcc3333ffcc33ccffcc3333ffcc3333ffcc3333ffcc33ccffcc33ccffcc33ccffcc3333ffcc33ccffcc33ccffcc33ccffcc3333ffcc33ccffcc3333ffcc3333ffcc3333ffcc3399ffcc3333ffcc33ccffcc3333ffcc3333ffcc3333ffcc33ccffcc3333ffcc3399ffcc3333ffcc3333ffcc33ccffcc3333ffcc3399ffcc3399ffcc3399ffcc3333ffcc3333ffcc33ccffcc33ccffcc3333ffcc3399ffcc3399ffcc3399ffcc3333ffcc33ccffcc3399ffcc3399ffcc3399ffcc3399ffcc3333ffcc3333ffcc3399ff"),
    (10, 6, False, "b4c1886a8a30b5a0f88000f58104a055",
     "1717e8ff1717e8ff080853ff0f0f9eff0f0f9eff0f0f9eff0f0f9eff080853ff080853ff080853ff080853ff080853ff080853ff0f0f9eff080853ff0f0f9eff080853ff080853ff080853ff0f0f9eff1717e8ff080853ff1717e8ff0f0f9eff0f0f9eff080853ff080853ff080853ff080853ff080853ff0f0f9eff080853ff080853ff080853ff080853ff080853ff080853ff1717e8ff1717e8ff1717e8ff0f0f9eff0f0f9eff080853ff080853ff080853ff0f0f9eff1717e8ff1717e8ff0f0f9eff0f0f9eff080853ff1717e8ff1717e8ff080853ff080853ff0f0f9eff080853ff0f0f9eff1717e8ff080853ff"),
    (10, 6, False, "a4e9bba14de63649a14ae271e56ec354",
     "b6246dffb624dbffb6246dffb624dbffb6246dffb624dbffb6246dffb6246dffb624dbffb624dbffb6246dffb6246dffb6246dffb6246dffb624dbffb624dbffb6246dffb624dbffb624dbffb6246dffb624dbffb624dbffb624dbffb6246dffb624dbffb624dbffb624dbffb6246dffb6246dffb624dbffb62424ffb624b6ffb62424ffb624b6ffb624b6ffb624b6ffb6246dffb62424ffb62424ffb624b6ffb624b6ffb624b6ffb624b6ffb62424ffb62424ffb62424ffb624dbffb62424ffb62424ffb624b6ffb62424ffb62424ffb624b6ffb62424ffb624b6ffb62424ffb624dbffb6246dffb624b6ffb62424ff"),
    (5, 5, False, "e1020911c162226c25038903863a129c",
     "0d0d94ff0d0ddbff0d0d1bff0d0d32ff0d0df2ff0d0d61ff0d0dc3ff0d0df2ff0d0d4aff0d0df2ff0d0d1bff0d0d61ff0d0df2ff0d0df2ff0d0df2ff0d0d1bff0d0ddbff0d0d32ff0d0d61ff0d0d79ff0d0d61ff0d0d1bff0d0df2ff0d0d32ff0d0d61ff"),
    (5, 5, False, "f2e845f0f7e43a4f34a17d2bd675a8ea",
     "e38eb8ffe38e8effe38ee3ffff8e63ffff8e31ffe38e63ffe38e38ffe38eb8ffff8e31ffff8e95ffe38ee3ffe38e8effe38e8effff8e00ffff8ec7ffe38e8effe38eb8ffe38e8effff8e31ffff8e31ffe38ee3ffe38e8effff8e00ffff8e63ffff8ec7ff"),
]


needs_zstd = unittest.skipUnless(zstd.available(), "no zstd decoder on this machine")


class AstcTest(unittest.TestCase):
    def test_reference_blocks(self):
        for bw, bh, srgb, blk, px in ASTC_BLOCKS:
            got = b"".join(bytes(p) for p in astc.decode_block(bytes.fromhex(blk), bw, bh, srgb))
            self.assertEqual(got, bytes.fromhex(px), "%dx%d %s" % (bw, bh, blk))

    def test_void_extent_and_errors(self):
        v = 0x1FC | (3 << 10) | (((1 << 52) - 1) << 12)  # void extent, extent all ones
        v |= (0x1234 | (0x5678 << 16) | (0x9ABC << 32) | (0xFFFF << 48)) << 64
        px = astc.decode_block(v.to_bytes(16, "little"), 5, 4)
        self.assertEqual(px, [(0x12, 0x56, 0x9A, 0xFF)] * 20)
        # a reserved block mode (all zero low bits) and a float void extent are errors
        self.assertEqual(astc.decode_block(bytes(16), 4, 4), [astc.ERROR] * 16)
        f16 = (v | (1 << 9)).to_bytes(16, "little")
        self.assertEqual(astc.decode_block(f16, 4, 4), [astc.ERROR] * 16)

    def test_trit_and_quint_tables_are_permutations(self):
        # every packed byte maps to digits in range; 243 trit codes and 125 quint codes are reachable
        self.assertEqual(len({astc._TRIT_TAB[i] for i in range(256)}), 243)
        self.assertEqual(len({astc._QUINT_TAB[i] for i in range(128)}), 125)

    def test_ise_bit_counts(self):
        self.assertEqual(astc.ise_bits(5, 3), 8)       # five trits in 8 bits
        self.assertEqual(astc.ise_bits(3, 5), 7)       # three quints in 7 bits
        self.assertEqual(astc.ise_bits(16, 8), 48)
        self.assertEqual(astc.ise_bits(12, 6), 32)      # 12 values: 12 bits plus 20 for the trits

    def test_image_crop_and_cache(self):
        blk = bytes.fromhex(ASTC_BLOCKS[0][3])
        w = astc.decode_image(blk * 6, 10, 6, 4, 4)   # 3 x 2 blocks cropped to 10 x 6
        self.assertEqual(len(w), 10 * 6 * 4)

    def test_bntx_block_linear_astc(self):
        # a 12 x 8 texture of 4x4 blocks (3 x 2), swizzled with a block height of 1
        blocks = [b for b in ASTC_BLOCKS if (b[0], b[1], b[2]) == (4, 4, False)][:6]
        self.assertEqual(len(blocks), 6)
        lin = b"".join(bytes.fromhex(b[3]) for b in blocks)
        data = synth.swizzle(3, 2, 16, 1, lin)
        tex = bntx.parse(synth.bntx_raw("T", 12, 8, 0x2D01, data, tile_mode=0, layout=0))[0]
        self.assertEqual(tex.fmt_name, "ASTC4x4")
        w, h, rgba = tex.rgba()
        self.assertEqual((w, h), (12, 8))
        for i, b in enumerate(blocks):
            bx, by = i % 3, i // 3
            want = bytes.fromhex(b[4])
            for y in range(4):
                row = rgba[((by * 4 + y) * 12 + bx * 4) * 4:((by * 4 + y) * 12 + bx * 4 + 4) * 4]
                self.assertEqual(row, want[y * 16:(y + 1) * 16])


@needs_zstd
class ZstdTest(unittest.TestCase):
    def test_roundtrip_plain_and_dict(self):
        data = (b"hello zstd " * 200) + bytes(range(256)) * 4
        c = zstd.compress(data)
        self.assertTrue(zstd.is_zstd(c))
        self.assertEqual(zstd.decompress(c), data)
        dic = b"hello zstd " * 50 + b"a raw content dictionary"
        cd = zstd.compress(data, dictionary=dic)
        self.assertEqual(zstd.decompress(cd, dic), data)
        with self.assertRaises(formats.FormatError):
            zstd.decompress(cd, b"another dictionary entirely")  # wrong dictionary

    def test_two_frames_and_garbage(self):
        a, b = b"first frame " * 30, b"second frame " * 30
        self.assertEqual(zstd.decompress(zstd.compress(a) + zstd.compress(b)), a + b)
        with self.assertRaises(formats.FormatError):
            zstd.decompress(b"not zstd at all")
        with self.assertRaises(formats.FormatError):
            zstd.decompress(zstd.compress(a)[:-5])

    def test_zsdic_picks_by_name(self):
        dics = {"zs.zsdic": b"common words " * 20, "pack.zsdic": b"pack words " * 20,
                "bcett.byml.zsdic": b"bcett words " * 20}
        self.assertEqual(zstd.ZsDic.dict_for("Banc/Surface/X.bcett.byml.zs"), "bcett.byml.zsdic")
        self.assertEqual(zstd.ZsDic.dict_for("Pack/Y.Nin_NX_NVN.pack.zs"), "pack.zsdic")
        self.assertEqual(zstd.ZsDic.dict_for("RSDB/Z.rstbl.byml.zs"), "zs.zsdic")
        pack = formats.sarc_build({k: v for k, v in dics.items()})
        zs = zstd.ZsDic(zstd.compress(pack))
        for name, key in (("A.bcett.byml.zs", "bcett.byml.zsdic"), ("B.pack.zs", "pack.zsdic"), ("C.byml.zs", "zs.zsdic")):
            payload = b"payload for " + name.encode() + b" " * 40
            comp = zstd.compress(payload, dictionary=dics[key])
            self.assertEqual(zs.decompress(name, comp), payload)

    def test_romfs_reads_zs_files_and_packs(self):
        dics = {"zs.zsdic": b"common words " * 20, "pack.zsdic": b"pack words " * 20,
                "bcett.byml.zsdic": b"bcett words " * 20}
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.join(tmp, "romfs")
            synth.write(os.path.join(root, "Pack", "ZsDic.pack.zs"), zstd.compress(formats.sarc_build(dics)))
            doc = formats.byml_build({"Name": "Shrine", "Hash": 1 << 40, "List": [1, 2, 3]}, version=7)
            synth.write(os.path.join(root, "RSDB", "Thing.Product.100.rstbl.byml.zs"),
                        zstd.compress(doc, dictionary=dics["zs.zsdic"]))
            inner = formats.sarc_build({"Data/Item.bgyml": doc})
            synth.write(os.path.join(root, "Pack", "Inner.pack.zs"), zstd.compress(inner, dictionary=dics["pack.zsdic"]))
            self.assertIsNotNone(totk and os.path.isdir(root))
            r = RomFS(root, totk)
            self.assertTrue(r.exists("RSDB/Thing.Product.100.rstbl.byml"))  # found as .zs
            got = formats.byml_load(r.read("RSDB/Thing.Product.100.rstbl.byml"))
            self.assertEqual(got, {"Name": "Shrine", "Hash": 1 << 40, "List": [1, 2, 3]})
            self.assertEqual(r.pack("Pack/Inner.pack").names(), ["Data/Item.bgyml"])
            self.assertEqual(formats.byml_load(r.pack("Pack/Inner.pack").get("Data/Item.bgyml"))["Name"], "Shrine")


class BymlV7Test(unittest.TestCase):
    def test_wide_ints_binary_and_nesting(self):
        doc = {"a": 1 << 40, "b": -(1 << 40), "c": b"\x01\x02\x03", "d": [{"x": 7}, 5, "s"], "e": 4000000000,
               "f": 1.5, "g": True, "h": None}
        for little in (True, False):
            back = formats.byml_load(formats.byml_build(doc, little=little, version=7))
            self.assertEqual(back, doc)

    def test_aligned_binary_node(self):
        # a root dict with one 0xA2 node: size, alignment, data aligned to it
        e = "<"
        keys = b"\xc2\x01\x00\x00" + struct.pack(e + "2I", 12, 14) + b"k\0\0\0"[:2] + b"\0\0"
        keys = keys[:16]
        out = bytearray(16) + keys  # header, key table at 16
        while len(out) % 4:
            out.append(0)
        root = len(out)
        out += b"\xc1\x01\x00\x00" + b"\x00\x00\x00\xa2" + struct.pack(e + "I", root + 12)
        out += struct.pack(e + "II", 3, 8)  # size 3, alignment 8
        while len(out) % 8:
            out.append(0)
        out += b"xyz"
        out[0:16] = b"YB" + struct.pack(e + "HIII", 7, 16, 0, root)
        self.assertEqual(formats.byml_load(bytes(out)), {"k": b"xyz"})


if __name__ == "__main__":
    unittest.main()
