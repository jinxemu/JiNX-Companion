"""Static map points from the game data: Map/MainField/Static.smubin
(LocationMarker), names from the English (US) message file
StaticMsg/LocationMarker.msbt, and save-flag names from GameData/gamedata.
"""
import json
import os
import re

from .. import msbt
from ..formats import Byml, Sarc

TYPES = {
    "Dungeon": "shrine", "Tower": "tower", "Hatago": "stable", "Village": "village",
    "RemainsWind": "divine_beast", "RemainsWater": "divine_beast", "RemainsFire": "divine_beast",
    "RemainsElectric": "divine_beast", "Labo": "landmark", "StartPoint": "landmark",
    "CheckPoint": "landmark", "Castle": "landmark",
}

# The ids the game module sends for these types, exactly (botw/1 point ids).
ID_FORMS = {"tower": re.compile(r"^Tower\d\d$"), "shrine": re.compile(r"^Dungeon\d\d\d$")}


def _flag_names(romfs):
    names = set()
    gd = Sarc(romfs.read("GameData/gamedata.ssarc"))
    for n in gd.names():
        doc = Byml(gd.get(n)).root or {}
        for lst in doc.values():
            for f in lst or []:
                if isinstance(f, dict) and isinstance(f.get("DataName"), str):
                    names.add(f["DataName"])
    return names


def build(romfs, out_dir, log=print):
    static = Byml(romfs.read("Map/MainField/Static.smubin")).root
    msgs = Sarc(romfs.read("Message/Msg_USen.product.ssarc"))
    names = msbt.parse(msgs.get("StaticMsg/LocationMarker.msbt"))
    flags = _flag_names(romfs)
    log("points: %d markers, %d names, %d game-data flags" % (len(static.get("LocationMarker", [])), len(names), len(flags)))
    pts = []
    seen = {}
    for m in static.get("LocationMarker", []):
        icon, mid = m.get("Icon"), m.get("MessageID")
        typ = TYPES.get(icon)
        if typ is None or not mid:
            continue  # shops (no message id of their own) and unnamed areas
        t = m.get("Translate") or {}
        warp = m.get("WarpDestPosName")
        pid = mid
        if pid in seen:
            pid = "%s@%s" % (mid, warp or len(seen))
        seen[pid] = True
        save = m.get("SaveFlag")
        p = {"id": pid, "type": typ, "icon": icon, "name": names.get(mid),
             "x": round(t.get("X", 0.0), 2), "y": round(t.get("Y", 0.0), 2), "z": round(t.get("Z", 0.0), 2),
             "travel": bool(warp), "warpDest": warp}
        if warp and m.get("WarpDestMapName"):
            p["warpMap"] = m["WarpDestMapName"]
        fl = {}
        if save in flags:
            fl["found"] = save
        for kind, name in (("open", "Open_" + mid), ("clear", "Clear_" + mid), ("enter", "Enter_" + mid)):
            if name in flags:
                fl[kind] = name
        tower = re.match(r"^Tower(\d\d)$", mid) if typ == "tower" else None
        if tower and "MapTower_" + tower.group(1) in flags:
            fl["activated"] = "MapTower_" + tower.group(1)
        p["flags"] = fl
        if "activated" in fl:
            p["flag"] = fl["activated"]
            p["flagNote"] = "the tower's activation flag MapTower_<NN> (bool); the marker's own " \
                            "Location_MapTower<NN> only says the place was found"
        elif "open" in fl:
            p["flag"] = fl["open"]
            p["flagNote"] = "inferred: Open_<id> exists in game data next to the marker's save flag; " \
                            "taken as the travel unlock"
        elif "found" in fl:
            p["flag"] = fl["found"]
            p["flagNote"] = "the marker's own SaveFlag (an s32 location state, read from Static.smubin); " \
                            "which values mean unlocked is not in the static data"
        else:
            p["flag"] = None
        pts.append(p)
    # The travel medallion has no fixed place: the game keeps it in save data.
    tm = {"id": "TravelMedallion", "type": "travel_medallion", "icon": "WarpDLC", "name": None,
          "x": None, "y": None, "z": None, "travel": True, "warpDest": None, "flags": {}}
    for kind, name in (("found", "IsGet_Obj_WarpDLC"), ("position", "WarpDLC_DestPos")):
        if name in flags:
            tm["flags"][kind] = name
    tm["flag"] = tm["flags"].get("found")
    tm["flagNote"] = "inferred from flag names; its position is the save's WarpDLC_DestPos (vector3f)"
    pts.append(tm)
    doc = {"version": 1, "source": "Map/MainField/Static.smubin LocationMarker; names StaticMsg/LocationMarker.msbt (USen)",
           "bounds": [-6000, -5000, 6000, 5000], "points": pts}
    os.makedirs(out_dir, exist_ok=True)
    tmp = os.path.join(out_dir, "points.json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, os.path.join(out_dir, "points.json"))
    counts = {}
    for p in pts:
        counts[p["type"]] = counts.get(p["type"], 0) + 1
    return {"points": len(pts), "byType": counts, "named": sum(1 for p in pts if p["name"])}


def check(out_dir):
    try:
        with open(os.path.join(out_dir, "points.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as ex:
        return ["points.json: %s" % ex]
    probs = []
    ids = set()
    for p in doc.get("points", []):
        if p.get("id") in ids:
            probs.append("points.json: duplicate id %s" % p.get("id"))
        ids.add(p.get("id"))
        if p.get("x") is not None and not (-6000 <= p["x"] <= 6000 and -5000 <= p["z"] <= 5000):
            probs.append("points.json: %s outside the map" % p.get("id"))
        form = ID_FORMS.get(p.get("type"))
        if form and not form.match(str(p.get("id"))):
            probs.append("points.json: %s id %s is not the module's form" % (p.get("type"), p.get("id")))
    if not any(p.get("type") == "shrine" for p in doc.get("points", [])):
        probs.append("points.json: no shrines")
    return probs
