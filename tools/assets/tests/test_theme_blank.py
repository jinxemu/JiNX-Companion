"""A theme image that is fully transparent shows nothing in the app (TotK's inventory cursor did): the
builder refuses to write one and the check reports one that is on disk. Fixtures are made up here."""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from jinx_companion_assets.botw import theme  # noqa: E402
from jinx_companion_assets.image import Image, write_png  # noqa: E402


def solid(a):
    img = Image(4, 4)
    for i in range(0, len(img.data), 4):
        img.data[i:i + 4] = bytes((200, 180, 90, a))
    return img


class BlankImageTest(unittest.TestCase):
    def test_builder_refuses_blank(self):
        with tempfile.TemporaryDirectory() as d:
            b = theme.Builder(None, d)
            with self.assertRaises(ValueError):
                b.put("select", solid(0), "made up")
            self.assertFalse(os.path.exists(os.path.join(d, "select.png")))
            b.put("ok", solid(255), "made up")
            self.assertIn("ok", b.images)

    def test_check_reports_blank(self):
        with tempfile.TemporaryDirectory() as out:
            d = os.path.join(out, "theme")
            os.makedirs(d)
            write_png(os.path.join(d, "good.png"), solid(255), 9, alpha=True)
            write_png(os.path.join(d, "select.png"), solid(0), 9, alpha=True)
            with open(os.path.join(d, "theme.json"), "w") as fh:
                json.dump({"version": 1, "colors": {}, "fonts": {},
                           "images": {"good": {"file": "good.png", "size": [4, 4]},
                                      "select": {"file": "select.png", "size": [4, 4]}}}, fh)
            probs = theme.check(out)
            self.assertEqual(len(probs), 1)
            self.assertIn("select", probs[0])
            self.assertIn("fully transparent", probs[0])


if __name__ == "__main__":
    unittest.main()
