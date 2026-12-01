"""Tears of the Kingdom 1.4.3: the game profile of the asset builder (schema totk/1).

Files are zstd compressed with the game's dictionaries (Pack/ZsDic.pack.zs). The parts are
see docs/ASSETS.md, "Tears of the Kingdom"."""
import importlib

GAME = "totk"
SCHEMA = "totk/1"
TITLE_ID = "0100F2C0115B6000"
ZS = True

PACKED = {}
REQUIRED = ["Pack/ZsDic.pack.zs"]
ROOT_MARKER = "Pack/ZsDic.pack.zs"

PARTS = ["points", "items", "icons", "recipes", "tiles", "reveal", "theme"]

INPUTS = {
    "points": ["Banc/MainField/LocationArea", "Banc/MinusField/LocationArea", "Mals"],
    "items": ["Mals", "RSDB", "UI/Tex/Icon"],
    "icons": ["UI/Tex/Icon"],
    "recipes": ["Cooking", "Cooking/RecipeCardTable", "RSDB", "Mals", "UI/Tex/Icon"],
    "tiles": ["UI/Map/MainField"],
    "reveal": ["UI/Map/MainField", "UI/Map/MainFieldOpenMask", "Banc/MainField/LocationArea",
               "Banc/MinusField/LocationArea", "Mals"],
    "theme": ["UI/LayoutArchive", "Font", "UI/Tex"],
}


def part_module(part):
    return importlib.import_module(__name__ + "." + part)
