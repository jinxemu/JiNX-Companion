"""Breath of the Wild 1.9.0: the game profile of the asset builder (schema botw/1)."""
import importlib

GAME = "botw"
SCHEMA = "botw/1"
TITLE_ID = "01007EF00011E000"
ZS = False  # no zstd: BotW files are Yaz0 (".s*" names) or plain

# Files inside packs that the builder reads: path -> the pack that holds it.
PACKED = {
    "Map/MainField/Static.smubin": "Pack/Bootup.pack",
    "Map/MainField/Location.smubin": "Pack/Bootup.pack",
    "UI/MapTex/MainFieldArea.byaml": "Pack/Bootup.pack",
    "Layout/Common.sblarc": "Pack/Bootup.pack",
    "GameData/gamedata.ssarc": "Pack/Bootup.pack",
    "Message/Msg_USen.product.ssarc": "Pack/Bootup_USen.pack",
    "Cooking/CookData.sbyml": "Pack/Bootup.pack",
}

REQUIRED = ["Pack/Bootup.pack", "Pack/Bootup_USen.pack", "UI/MapTex/MainField", "UI/StockItem"]
ROOT_MARKER = "Pack/Bootup.pack"

PARTS = ["tiles", "icons", "points", "items", "theme", "recipes", "reveal"]

INPUTS = {
    "tiles": ["UI/MapTex/MainField"],
    "icons": ["UI/StockItem"],
    "points": ["Pack/Bootup.pack", "Pack/Bootup_USen.pack"],
    "items": ["Pack/Bootup_USen.pack", "UI/StockItem", "Actor/ActorInfo.product.sbyml"],
    "theme": ["Pack/Bootup.pack", "Font/Font_US.sbfarc", "Font/ZeldaGlyphs-v2-Deco.sbfotf"],
    "recipes": ["Pack/Bootup.pack", "Pack/Bootup_USen.pack", "UI/StockItem", "Actor/ActorInfo.product.sbyml"],
    "reveal": ["UI/MapTex/MainField", "Pack/Bootup.pack", "Pack/Bootup_USen.pack"],
}


def part_module(part):
    return importlib.import_module(__name__ + "." + part)
