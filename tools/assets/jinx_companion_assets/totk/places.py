"""The named places of the map: Banc/<field>/LocationArea/<field>.locationarea.byml holds the
markers by category (Shrine, Tower, CheckPoint = Lightroot, Stable, City, the Spot* areas ...),
each with the game's Location name and a position; the English names are the labels of
LocationMsg/Location.msbt. Shared by the points and the reveal parts."""
import re

from .. import msbt
from ..formats import Byml

LAYERS = ("sky", "surface", "depths")
SKY_FROM_Y = 1000.0   # the sky islands start at 1000; the highest surface ground is below that
SAFE_ID = re.compile(r"^[A-Za-z0-9_@:.#/+\-]{1,128}$")

# category -> (point type, the game's icon name); the types the app knows (docs/PROTOCOL-TOTK.md)
POINT_CATEGORIES = {
    "Shrine": ("shrine", "Shrine"),
    "Tower": ("tower", "Tower"),
    "CheckPoint": ("lightroot", "Lightroot"),
    "Stable": ("stable", "Stable"),
    "City": ("village", "City"),
    "Dungeon": ("landmark", "Dungeon"),
    "DragonTears": ("landmark", "DragonTears"),
    "SkyArchipelago": ("sky_island", "SkyArchipelago"),
    "CaveEntranceSpecial": ("chasm", "Chasm"),
    "CaveEntranceNormal": ("cave", "Cave"),
    "CaveEntranceWell": ("well", "Well"),
}
# fast travel targets the app may offer once unlocked: the ones the game lets the player jump to
TRAVEL_TYPES = ("shrine", "tower", "lightroot")

# TargetZoomLevel names -> bit k = shown at zoom step k (0 whole map .. 3 closest)
ZOOM_BITS = {"Farthest": 1, "Far": 2, "Near": 4, "Nearest": 8}
# no TargetZoomLevel: by the size class of the category (an assumption, see docs/ASSETS.md)
DEFAULT_SHOW = {"District": 3, "City": 6, "SpotBig": 6, "SpotMiddle": 12, "SpotSmall": 8}


def place_id(location_name):
    """'Work/Location/AagetoMt.game__location__Location.gyml' -> 'AagetoMt'."""
    return location_name.rsplit("/", 1)[-1].split(".", 1)[0]


def position(trans):
    """The first position of an entry's Trans: [x, y, z] or a list of them."""
    if trans and isinstance(trans[0], (list, tuple)):
        trans = trans[0]
    return [float(v) for v in trans[:3]]


def layer_of(field, category, y):
    if field == "MinusField":
        return "depths"
    if category == "SkyArchipelago" or y >= SKY_FROM_Y:
        return "sky"
    return "surface"


def load(romfs):
    """(markers, names): markers = [{field, category, id, x, y, z, layer, zoom}], names = {id: English}."""
    names = msbt.parse(romfs.pack("Mals/USen.Product.142.sarc").get("LocationMsg/Location.msbt"))
    out = []
    for field in ("MainField", "MinusField"):
        doc = Byml(romfs.read("Banc/%s/LocationArea/%s.locationarea.byml" % (field, field))).root
        for cat, entries in doc.items():
            for e in entries:
                if not e.get("Trans"):
                    continue
                x, y, z = position(e["Trans"])
                zoom = 0
                for t in e.get("TargetZoomLevel") or []:
                    for w in t.split(","):
                        zoom |= ZOOM_BITS.get(w.strip(), 0)
                out.append({"field": field, "category": cat, "id": place_id(e["LocationName"]),
                            "x": round(x, 2), "y": round(y, 2), "z": round(z, 2),
                            "layer": layer_of(field, cat, y), "zoom": zoom})
    return out, names
