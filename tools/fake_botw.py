#!/usr/bin/env python3
"""A stand-in for the emulator's companion channel, with a made-up game
behind it, so the app can be built and shown without any game.

It listens where the emulator will (a Unix socket, one JSON object per
line, PROTOCOL.md) and plays the game module's part for the "botw/1"
schema: it pushes state (the player walks around, now and then a fight
starts) and answers commands the way the game's menus would, refusals
included. Every name, place and item here is invented; there is no game
data in it.

  python3 tools/fake_botw.py [--socket PATH] [--fight-every 90] [--fight-for 20]
                             [--flag-only [--points FILE]] [--recipes FILE] [--towers LIST]

--flag-only sends map points the way the real game module will: only
{id, unlocked, travel} per point, which the app's service merges with the
data folder's points.json (PROTOCOL.md). The ids (and, inside the stand-in,
the places travel goes to) come from FILE (default:
$BARRY_APP_DATA/botw-1/points.json) when it is there; without it the invented
world's ids are sent, flag-only. The default sends full invented points.

--towers LIST (default 7,4,12) are the towers activated, 1..15: the map's regions
rg:01..rg:15 are revealed for them, and points get `discovered` the way the real
module sends it (the ones in a revealed region mostly, the others rarely). With
--flag-only the regions carry no outline (the app has them in regions.json, and
the stand-in reads that, if the game's data folder has it, to place `discovered`).

--recipes FILE (default: $BARRY_APP_DATA/botw-1/recipes.json when it is there) puts the
cooking ingredients that file names into the stand-in's materials, in stacks of
made-up size, so the Recipes tab has something to show for the real recipes:
about half of them are carried, so some dishes are all, some, and none.

--assets plays JiNX's asset builder too (PROTOCOL.md, "Assets from the emulator"): it answers
assets.build, writes a few made-up files into the folder it is given over a few seconds (the
meta.json files, regions.json and labels.json for the invented world's regions, then tiny tiles), and
sends assets.progress events with a rising stamp and assets.done at the end. --assets-fail makes it
stop with assets.failed after the region files; --assets-log FILE appends every assets.build it gets
(one JSON per line), for tests. --title ID is the title id in the hello (default "mock"; Breath of the
Wild's is 01007EF00011E000).

Default socket: $XDG_RUNTIME_DIR/JiNX/companion.sock (the emulator's).
The Barry Simulator's Start button runs it beside the app (tools/fake_*.py).

Mock-only message (for tests and demos, not part of the protocol):
  {"type": "mock", "set": {"inCombat": true, "area": "shrine", "busy": true, "towers": [4, 7]}}
("towers": the activated towers from now on; the map section follows)

Standard library only.
"""
import argparse
import asyncio
import copy
import json
import math
import os
import random
import re
import sys
import struct
import tempfile
import time
import zlib

V = 1
SCHEMA = "botw/1"
TARGET_VERSION = "1.9"
BOUNDS = [-6000, -5000, 6000, 5000]

rng = random.Random(7)

# ---------------------------------------------------------------- the world

WORDS_A = ["Ash", "Birch", "Cinder", "Dune", "Ember", "Frost", "Gale", "Hollow", "Iron", "Juniper",
           "Kestrel", "Lantern", "Moss", "North", "Oak", "Pine", "Quarry", "Reed", "Slate", "Thorn",
           "Umber", "Vale", "Willow", "Yarrow", "Zephyr"]
WORDS_B = ["Ridge", "Hollow", "Crossing", "Falls", "Basin", "Heights", "Marsh", "Bluff", "Glen", "Point",
           "Reach", "Steppe", "Ford", "Cove", "Mesa"]


def name(i, kind):
    a = WORDS_A[(i * 7 + 3) % len(WORDS_A)]
    b = WORDS_B[(i * 5 + 1) % len(WORDS_B)]
    return {"tower": f"{a} Tower", "shrine": f"{a} {b} Shrine", "stable": f"{a} Stable",
            "village": f"{a} {b}", "divine_beast": f"The {a} Colossus", "landmark": f"{a} {b}",
            "region": f"{a} {b}"}[kind]


TOWERS = [7, 4, 12]  # activated by default: a partial reveal


def make_world(towers=None):
    towers = TOWERS if towers is None else towers
    regions, points = [], []
    cols, rows = 5, 3
    minx, minz, maxx, maxz = BOUNDS
    w, h = (maxx - minx) / cols, (maxz - minz) / rows
    n = 0
    for r in range(rows):
        for c in range(cols):
            x0, z0 = minx + c * w, minz + r * h
            j = lambda v, s: v + rng.uniform(-s, s)
            poly = [[x0, z0], [x0 + w, z0], [x0 + w, z0 + h], [x0, z0 + h]]
            regions.append({"id": f"rg:{n + 1:02d}", "name": name(n, "region"),
                            "revealed": n + 1 in towers,
                            "polygon": [[round(px), round(pz)] for px, pz in poly]})
            cx, cz = x0 + w / 2, z0 + h / 2
            unlocked_region = regions[-1]["revealed"]
            points.append({"id": f"pt:tower-{n:02d}", "type": "tower", "name": name(n, "tower"),
                           "x": round(j(cx, w / 6)), "y": round(rng.uniform(200, 600)), "z": round(j(cz, h / 6)),
                           "unlocked": unlocked_region, "travel": True})
            for k in range(rng.randint(5, 9)):
                sid = n * 10 + k
                points.append({"id": f"pt:shrine-{sid:03d}", "type": "shrine", "name": name(sid, "shrine"),
                               "x": round(rng.uniform(x0 + 120, x0 + w - 120)), "y": round(rng.uniform(50, 500)),
                               "z": round(rng.uniform(z0 + 120, z0 + h - 120)),
                               "unlocked": unlocked_region and rng.random() < 0.55, "travel": True})
            if rng.random() < 0.5:
                points.append({"id": f"pt:stable-{n:02d}", "type": "stable", "name": name(n + 3, "stable"),
                               "x": round(rng.uniform(x0 + 200, x0 + w - 200)), "y": 120,
                               "z": round(rng.uniform(z0 + 200, z0 + h - 200)), "unlocked": True, "travel": False})
            if rng.random() < 0.35:
                points.append({"id": f"pt:village-{n:02d}", "type": "village", "name": name(n + 9, "village"),
                               "x": round(rng.uniform(x0 + 200, x0 + w - 200)), "y": 140,
                               "z": round(rng.uniform(z0 + 200, z0 + h - 200)), "unlocked": True, "travel": False})
            n += 1
    for i, (bx, bz) in enumerate([(-4300, -3200), (4100, -3500), (4400, 3300), (-4200, 3600)]):
        points.append({"id": f"pt:colossus-{i}", "type": "divine_beast", "name": name(i + 11, "divine_beast"),
                       "x": bx, "y": 400, "z": bz, "unlocked": i == 0, "travel": True})
    points.append({"id": "pt:medallion", "type": "travel_medallion", "name": "Travel Medallion",
                   "x": -300, "y": 160, "z": 800, "unlocked": True, "travel": True})
    pins = [{"id": "pin:1", "icon": "pin", "x": -900, "z": 1300},
            {"id": "pin:2", "icon": "star", "x": 1500, "z": -400},
            {"id": "pin:3", "icon": "chest", "x": -2600, "z": -200},
            {"id": "pin:4", "icon": "skull", "x": 300, "z": 2300}]
    for p in points:  # found: what is unlocked, and most of what lies in a revealed region
        p["discovered"] = p["unlocked"] or p["type"] in ("stable", "village") or rng.random() < 0.12
    return {"bounds": BOUNDS, "points": points, "pins": pins, "pinsMax": 100, "regions": regions}


def item(key, nm, cat, count=1, **kw):
    # `stack` as the service adds it from items.json: the game shows "xN" for materials and arrows (also "x1"), not for gear
    stack = cat in ("materials", "arrows") if cat in ("materials", "arrows", "weapons", "bows", "shields", "armor") else None
    it = {"key": key, "name": nm, "category": cat, "count": count, "equipped": False}
    if stack is not None:
        it["stack"] = stack
    it.update(kw)
    return it


def make_inventory():
    W = lambda k, n, p, d, dm, mod=None: item(f"mock:{k}", n, "weapons", power=p,
                                              durability={"value": d, "max": dm},
                                              **({"modifier": mod} if mod else {}))
    weapons = [W("sword-iron#1", "Iron Sword", 14, 18, 30),
               W("sword-iron#2", "Iron Sword", 14, 30, 30),
               W("spear-ash#1", "Ash Spear", 9, 7, 25),
               W("club-oak#1", "Oak Club", 6, 3, 20),
               W("blade-twin#1", "Twin Blade", 22, 26, 34, {"kind": "attack_up", "value": 10}),
               W("axe-wood#1", "Woodcutter Axe", 5, 19, 22),
               W("great-slate#1", "Slate Greatsword", 30, 11, 26),
               W("wand-ember#1", "Ember Rod", 10, 40, 40)]
    weapons[0]["equipped"] = True
    bows = [item("mock:bow-wood#1", "Wood Bow", "bows", power=4, durability={"value": 12, "max": 20}, equipped=True),
            item("mock:bow-long#1", "Longbow", "bows", power=10, durability={"value": 28, "max": 35}),
            item("mock:bow-twin#1", "Twin-Shot Bow", "bows", power=8, shots=2, durability={"value": 4, "max": 30})]
    arrows = [item("mock:arrow#1", "Arrow", "arrows", 46, equipped=True),
              item("mock:arrow-fire#1", "Fire Arrow", "arrows", 12),
              item("mock:arrow-ice#1", "Ice Arrow", "arrows", 7),
              item("mock:arrow-bomb#1", "Bomb Arrow", "arrows", 3)]
    shields = [item("mock:shield-pot#1", "Pot Lid", "shields", power=2, durability={"value": 5, "max": 12}, equipped=True),
               item("mock:shield-iron#1", "Iron Shield", "shields", power=12, durability={"value": 22, "max": 25}),
               item("mock:shield-kite#1", "Kite Shield", "shields", power=18, durability={"value": 30, "max": 30},
                    modifier={"kind": "durability_up", "value": 0})]
    A = lambda k, n, slot, d, eq=False, fx=None: item(f"mock:{k}", n, "armor", power=d, slot=slot, equipped=eq,
                                                      **({"effect": fx} if fx else {}))
    armor = [A("cap-trav#1", "Traveler Cap", "head", 2, True),
             A("tunic-trav#1", "Traveler Tunic", "body", 3, True),
             A("pants-trav#1", "Traveler Trousers", "legs", 2, True),
             A("hood-snow#1", "Snow Hood", "head", 3, fx={"kind": "cold_resist", "value": 1, "duration": 0}),
             A("vest-desert#1", "Desert Vest", "body", 2, fx={"kind": "heat_resist", "value": 1, "duration": 0}),
             A("mask-shade#1", "Shade Mask", "head", 1, fx={"kind": "stealth", "value": 1, "duration": 0}),
             A("boots-climb#1", "Climbing Boots", "legs", 3, fx={"kind": "speed", "value": 1, "duration": 0})]
    for a in armor:
        a["actions"] = ["unequip"] if a["equipped"] else ["equip"]
    # An effect is {kind, hearts (quarter hearts restored), level, duration (s), typeId, value (= hearts, old shape)};
    # extra_hearts adds extraHearts, stamina wheels, extra_stamina extraWheels (PROTOCOL.md).
    def fx(kind, hearts=0, level=1, duration=0, **more):
        return {"kind": kind, "hearts": hearts, "level": level, "duration": duration, "typeId": 0, "value": hearts, **more}
    M = lambda k, n, c, edible=None: item(f"mock:{k}", n, "materials", c,
                                          **({"effect": edible} if edible else {}))
    materials = [M("apple#1", "Apple", 23, fx("hearts", 2)),
                 M("mushroom#1", "Field Mushroom", 11, fx("hearts", 4)),
                 M("pepper#1", "Spicy Pepper", 6, fx("cold_resist", 0, 1, 150)),
                 M("herb-swift#1", "Swift Herb", 4, fx("speed", 0, 1, 60)),
                 M("wood#1", "Wood Bundle", 18),
                 M("flint#1", "Flint", 9),
                 M("amber#1", "Amber", 14),
                 M("ore-blue#1", "Blue Ore", 1),
                 M("horn-small#1", "Small Horn", 5),
                 M("wing-moth#1", "Moth Wing", 3),
                 M("salt#1", "Rock Salt", 8),
                 M("egg#1", "Bird Egg", 6, fx("hearts", 3)),
                 M("fairy#1", "Fairy", 2, fx("hearts", 40))]
    for it in materials:   # the game asks first when the vital is already full (here: a few stand-ins)
        if it.get("name") in ("Fairy", "Field Mushroom"):
            it["confirm"] = True
    F = lambda k, n, c, e: item(f"mock:{k}", n, "food", c, effect=e)
    food = [F("skewer-meat#1", "Meat Skewer", 4, fx("hearts", 14)),
            F("stew-veg#1", "Vegetable Stew", 2, fx("hearts", 16)),
            F("omelet#1", "Herb Omelet", 3, fx("hearts", 6)),
            F("soup-warm#1", "Warming Soup", 2, fx("cold_resist", 8, 2, 600)),
            F("pie-fruit#1", "Fruit Pie", 1, fx("extra_hearts", 0, 1, 0, extraHearts=3)),
            F("tonic-run#1", "Runner Tonic", 3, fx("stamina", 0, 800, 0, wheels=0.8)),
            F("tonic-last#1", "Enduring Tonic", 2, fx("extra_stamina", 0, 5, 180, extraWheels=1.0)),
            F("elixir-might#1", "Mighty Elixir", 2, fx("attack_up", 6, 3, 330)),
            F("steak-tough#1", "Tough Steak", 2, fx("defense_up", 10, 2, 450)),
            F("soup-chill#1", "Chilly Soup", 1, fx("heat_resist", 4, 2, 600)),
            F("pie-fire#1", "Fireproof Pie", 1, fx("fire_resist", 4, 1, 300)),
            F("rice-shock#1", "Electro Rice", 1, fx("shock_resist", 0, 2, 150)),
            F("elixir-sneak#1", "Sneaky Elixir", 2, fx("stealth", 0, 3, 150)),
            F("elixir-hasty#1", "Hasty Elixir", 2, fx("speed", 0, 2, 140)),
            F("rock-hard#1", "Rock-Hard Food", 1, fx("hearts", 1))]
    # Cooked by the game's own names: the module sends no `name`, the app's service makes it from items.json
    # ("dishNames" + "names"; the elixir from "elixirs"), as it does for every item of the real module.
    for k, c, e in (("Item_Cook_A_01|n:1", 2, fx("attack_up", 6, 3, 330)), ("Item_Cook_C_17|n:1", 2, fx("speed", 0, 2, 140))):
        cooked = F(k, "", c, e)
        cooked["key"] = "item:" + k
        del cooked["name"]
        food.append(cooked)
    # The game's own items (internal names; the app's service makes the name and the text from items.json), laid out
    # like the pause menu's Food tab for a comparison of the look (tools/render).
    n = [0]
    def real(base, count, e):
        n[0] += 1
        it = F(f"{base}|n:{n[0]}", "", count, e)
        it["key"] = f"item:{base}|n:{n[0]}"
        del it["name"]
        food.append(it)
    real("Item_Roast_01", 3, fx("hearts", 8))
    real("Item_Cook_A_07", 1, fx("hearts", 12))
    real("Item_Cook_A_01", 1, fx("stamina", 8, 600, 0, wheels=0.6))
    real("Item_Cook_A_01", 1, fx("stamina", 8, 800, 0, wheels=0.8))
    real("Item_Cook_A_01", 1, fx("hearts", 12))
    real("Item_Cook_A_01", 1, fx("extra_hearts", 0, 1, 0, extraHearts=3))
    real("Item_Cook_A_01", 1, fx("heat_resist", 12, 2, 450))
    real("Item_Cook_A_01", 1, fx("cold_resist", 12, 2, 450))
    real("Item_Cook_A_01", 1, fx("shock_resist", 12, 3, 450))
    real("Item_Cook_A_01", 1, fx("attack_up", 12, 2, 450))
    real("Item_Cook_A_01", 1, fx("defense_up", 12, 2, 450))
    real("Item_Cook_A_01", 1, fx("stealth", 12, 2, 360))
    real("Item_Cook_A_01", 1, fx("speed", 12, 1, 180))
    real("Item_Cook_C_17", 1, fx("speed", 0, 1, 90))
    real("Item_Cook_C_17", 1, fx("fire_resist", 0, 1, 180))
    for it in food:
        if it.get("name") in ("Meat Skewer", "Runner Tonic"):
            it["confirm"] = True
    key_items = [item("mock:key-glider#1", "Glider", "key"),
                 item("mock:key-tablet#1", "Field Tablet", "key"),
                 item("mock:key-camera#1", "Picture Box", "key")]
    cats = [("weapons", 12, weapons), ("bows", 8, bows), ("arrows", 0, arrows), ("shields", 8, shields),
            ("armor", 0, armor), ("materials", 0, materials), ("food", 0, food), ("key", 0, key_items)]
    return {"categories": [{"id": c, "slotsMax": m, "items": its} for c, m, its in cats], "held": []}


def refresh_actions(inv):
    """The actions the game's menu would offer now, per item."""
    for cat in inv["categories"]:
        for it in cat["items"]:
            c = it["category"]
            if c in ("weapons", "bows", "shields"):
                it["actions"] = (["unequip"] if it["equipped"] else ["equip"]) + ["drop"]
            elif c == "arrows":
                it["actions"] = [] if it["equipped"] else ["equip"]
            elif c == "armor":
                it["actions"] = ["unequip"] if it["equipped"] else ["equip"]
            elif c == "materials":
                it["actions"] = (["eat"] if "effect" in it else []) + ["hold"]
            elif c == "food":
                it["actions"] = ["eat"]
            else:
                it["actions"] = []
            # The game's word for each action of this item (the module sends them): an elixir is drunk, unequip is "Remove".
            words = {"eat": "Drink" if it["key"].startswith("item:Item_Cook_C_17") else "Eat", "equip": "Equip",
                     "unequip": "Remove", "drop": "Drop", "hold": "Hold"}
            it["labels"] = {a: words[a] for a in it["actions"]}
            if it.get("confirm"):
                kind = (it.get("effect") or {}).get("kind")
                it["confirmText"] = "You cannot recover any more %s." % ("stamina" if kind == "stamina" else "hearts")


def in_rings(rings, x, z):
    """Even-odd point in flat [x0, z0, x1, z1, ...] rings."""
    inside = False
    for ring in rings:
        n = len(ring) // 2
        j = n - 1
        for i in range(n):
            xi, zi, xj, zj = ring[2 * i], ring[2 * i + 1], ring[2 * j], ring[2 * j + 1]
            if (zi > z) != (zj > z) and x < (xj - xi) * (z - zi) / (zj - zi) + xi:
                inside = not inside
            j = i
    return inside


def regions_from(path):
    """{tower number: rings} from a regions.json (docs/ASSETS.md), or None."""
    try:
        with open(path, "rb") as fh:
            doc = json.loads(fh.read(8 << 20))
        return {int(r["id"][3:]): r["polygons"] for r in doc["regions"]}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def points_from(path, towers=None, regions=None):
    """The points of a points.json (docs/ASSETS.md) with made-up flags, or None.
    A tower is unlocked when its number is in `towers`; `discovered` is likely
    for what lies in a revealed region (`regions`: tower -> rings) and for
    anything unlocked, rare elsewhere."""
    towers = TOWERS if towers is None else towers
    try:
        with open(path, "rb") as fh:
            pj = json.loads(fh.read(4 << 20))
        pts = pj["points"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    r = random.Random(11)
    odds = {"tower": 0.5, "shrine": 0.45, "divine_beast": 0.25, "travel_medallion": 0.0}
    out = []
    for p in pts if isinstance(pts, list) else []:
        if isinstance(p, dict) and isinstance(p.get("id"), str):
            unlocked = r.random() < odds.get(p.get("type"), 1.0)
            tw = re.match(r"^Tower(\d\d)$", p["id"])
            if tw:
                unlocked = int(tw.group(1)) in towers
            inside = bool(regions) and isinstance(p.get("x"), (int, float)) and isinstance(p.get("z"), (int, float)) \
                and any(n in towers and in_rings(rg, p["x"], p["z"]) for n, rg in regions.items())
            found = unlocked or r.random() < (0.55 if inside else 0.04 if regions else 0.3)
            out.append({"id": p["id"], "type": p.get("type"), "name": p.get("name"),
                        "x": p.get("x"), "y": p.get("y"), "z": p.get("z"), "travel": p.get("travel") is True,
                        "unlocked": unlocked, "discovered": found})
    return out or None


def ingredients_from(path):
    """Materials for the ingredients a recipes.json (docs/ASSETS.md) names: items keyed the
    way the real module keys them ("item:<internal name>|n:1"), about half of them carried,
    in stacks of made-up size. Or None."""
    try:
        with open(path, "rb") as fh:
            doc = json.loads(fh.read(4 << 20))
        names = doc["names"]
        ingr = sorted(doc["ingredients"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    r = random.Random(5)
    out = []
    for n in ingr:
        if isinstance(n, str) and isinstance(names.get(n), str) and r.random() < 0.55:
            out.append(item(f"item:{n}|n:1", names[n], "materials", r.choice([1, 2, 3, 5, 8, 12, 20])))
    return out or None


# ---------------------------------------------------------------- the game

class Game:
    SCHEMA = SCHEMA          # a stand-in for another game (fake_totk.py) says its own
    VERSION = TARGET_VERSION
    MODULE = "mock"          # the module's name in the hello

    def __init__(self, fight_every, fight_for, flag_only=False, points=None, recipes=None, hearts=None, towers=None):
        self.map = make_world(towers)
        self.flag_only = flag_only
        if flag_only and points:
            regions = regions_from(os.path.join(os.path.dirname(points), "regions.json"))
            pts = points_from(points, towers, regions)
            if pts:
                self.map["points"] = pts
                print(f"flag-only points from {points} ({len(pts)})", flush=True)
        self.inv = make_inventory()
        if recipes:
            extra = ingredients_from(recipes)
            if extra:
                next(c for c in self.inv["categories"] if c["id"] == "materials")["items"].extend(extra)
                print(f"ingredients from {recipes} ({len(extra)})", flush=True)
        refresh_actions(self.inv)
        self.player = {"x": -1033.0, "y": 241.0, "z": 1792.0, "facing": 135.0,
                       "region": "", "area": "overworld"}
        self.status = {"hearts": 31, "heartsMax": 52, "stamina": 1.0, "staminaMax": 1.6, "rupees": 1230,
                       "inCombat": False, "canWarp": True, "busy": False}
        if hearts:
            self.status["hearts"], self.status["heartsMax"] = hearts
        self.seq = 0
        self.clients = set()
        self.everybody = set()  # every connection, also before a module (the emulator's own events go to all)
        self.running = None  # the command in progress
        self.gone = set()  # keys of items that existed and are gone: "stale", not "error"
        self.fight_every, self.fight_for = fight_every, fight_for
        self.forced = {}
        self.t0 = time.monotonic()
        self.home = (self.player["x"], self.player["z"])
        self.update_region()

    # -- state
    def update_region(self):
        for rg in self.map["regions"]:
            xs = [p[0] for p in rg["polygon"]]
            zs = [p[1] for p in rg["polygon"]]
            if min(xs) <= self.player["x"] <= max(xs) and min(zs) <= self.player["z"] <= max(zs):
                self.player["region"] = rg["name"]
                return

    def payload(self, sections):
        all_ = {"player": self.player, "status": self.status, "map": self.map, "inventory": self.inv}
        out = {k: copy.deepcopy(all_[k]) for k in sections}
        if self.flag_only and "map" in out:  # as the real module: live flags only, regions without outlines
            out["map"]["points"] = [{"id": p["id"], "unlocked": p["unlocked"], "travel": p["travel"],
                                     "discovered": p["discovered"]} for p in out["map"]["points"]]
            out["map"]["regions"] = [{"id": r["id"], "revealed": r["revealed"]} for r in out["map"]["regions"]]
        return out

    def state_msg(self, sections=None):
        self.seq += 1
        full = sections is None
        return {"v": V, "type": "state", "schema": self.SCHEMA, "seq": self.seq, "full": full,
                "payload": self.payload(sections or ["player", "status", "map", "inventory"])}

    async def push(self, sections=None):
        msg = self.state_msg(sections)
        await self.broadcast(msg)

    async def broadcast(self, msg):
        for c in list(self.clients):
            await c.send(msg)

    async def everyone(self, msg):
        for c in list(self.everybody):
            await c.send(msg)

    async def set_towers(self, towers):
        """The activated towers from now on (mock): their regions are revealed, the towers unlocked."""
        for rg in self.map["regions"]:
            rg["revealed"] = int(rg["id"][3:]) in towers
        for p in self.map["points"]:
            m = re.match(r"^pt:tower-(\d\d)$", p["id"])
            if m:
                p["unlocked"] = p["discovered"] = int(m.group(1)) + 1 in towers
        await self.push(["map"])

    # -- the world moving on its own
    async def tick(self):
        while True:
            await asyncio.sleep(0.1)
            if self.running and self.running.get("loading"):
                continue
            t = time.monotonic() - self.t0
            # A slow walk around a loop near the last place the player arrived at.
            hx, hz = self.home
            a = t * 0.05
            nx, nz = hx + 260 * math.cos(a) - 260, hz + 180 * math.sin(2 * a)
            dx, dz = nx - self.player["x"], nz - self.player["z"]
            if abs(dx) + abs(dz) > 0.01:
                self.player["facing"] = round((math.degrees(math.atan2(dx, -dz)) + 360) % 360, 1)
            self.player["x"], self.player["z"] = round(nx, 1), round(nz, 1)
            self.update_region()
            changed = ["player"]
            fight = self.fight_every > 0 and (t % self.fight_every) > (self.fight_every - self.fight_for)
            fight = self.forced.get("inCombat", fight)
            area = self.forced.get("area", "overworld")
            busy = self.forced.get("busy", False)
            if (fight, area, busy) != (self.status["inCombat"], self.player["area"], self.status["busy"]):
                self.status["inCombat"], self.player["area"], self.status["busy"] = fight, area, busy
                self.status["canWarp"] = not fight and area == "overworld" and not busy
                changed.append("status")
            # Stamina refills.
            if self.status["stamina"] < self.status["staminaMax"]:
                self.status["stamina"] = round(min(self.status["staminaMax"], self.status["stamina"] + 0.01), 3)
                if "status" not in changed:
                    changed.append("status")
            await self.push(changed)

    # -- commands
    def find_item(self, key):
        for cat in self.inv["categories"]:
            for it in cat["items"]:
                if it["key"] == key:
                    return cat, it
        return None, None

    def find_point(self, pid):
        return next((p for p in self.map["points"] if p["id"] == pid), None)

    async def command(self, client, msg):
        cid = msg.get("id")
        action = msg.get("action")
        args = msg.get("args") or {}
        based = msg.get("basedOn", self.seq)

        async def result(status, reason=None, message=None, state=True):
            r = {"v": V, "type": "result", "id": cid, "status": status}
            if reason:
                r["reason"] = reason
            if message:
                r["message"] = message
            await client.send(r)
            if state:
                await self.push()

        if not isinstance(cid, str) or not isinstance(action, str):
            return await result("error", "unknown", "A command needs an id and an action.", False)
        if self.running:
            return await result("busy", "in_menu", "Another action is still running.", False)
        if self.status["busy"]:
            return await result("busy", "in_cutscene", "The game is busy right now.", False)
        self.running = {"id": cid}
        try:
            await client.send({"v": V, "type": "ack", "id": cid})
            await self.run(action, args, based, result)
        finally:
            self.running = None

    async def run(self, action, args, based, result):
        menu = lambda s=0.6: asyncio.sleep(s)  # the game's menu opening and confirming

        if action == "travel":
            p = self.find_point(args.get("point"))
            if not p:
                return await result("error", "unknown", "No such place.", False)
            if not p["travel"]:
                return await result("refused", "cannot_warp_here", "You can't travel to this place.")
            if not p["unlocked"]:
                return await result("refused", "not_unlocked", "You haven't activated this place yet.")
            if self.status["inCombat"]:
                await menu()
                return await result("refused", "in_combat", "You can't warp while enemies are near.")
            if self.player["area"] != "overworld":
                await menu()
                return await result("refused", "cannot_warp_here", "You can't warp from here.")
            await menu(0.8)
            self.running["loading"] = True
            await self.broadcast({"v": V, "type": "event", "kind": "loading", "active": True})
            await asyncio.sleep(2.5)
            if p["x"] is not None and p["z"] is not None:  # the medallion may have no place yet
                self.player.update({"x": float(p["x"]) + 30, "y": float(p["y"] or 0), "z": float(p["z"]) + 30})
            self.home = (self.player["x"] + 260, self.player["z"])  # the walk loop starts here
            self.t0 = time.monotonic()
            self.update_region()
            await self.broadcast({"v": V, "type": "event", "kind": "loading", "active": False})
            return await result("done")

        if action in ("pin_place", "pin_remove"):
            await menu(0.5)
            pins = self.map["pins"]
            if action == "pin_place":
                x, z = args.get("x"), args.get("z")
                if not isinstance(x, (int, float)) or not isinstance(z, (int, float)):
                    return await result("error", "unknown", "A pin needs x and z.", False)
                if len(pins) >= self.map["pinsMax"]:
                    return await result("refused", "pin_limit", "You can't place any more pins.")
                n = max([int(p["id"].split(":")[1]) for p in pins] + [0]) + 1
                pins.append({"id": f"pin:{n}", "icon": args.get("icon") or "pin", "x": round(x), "z": round(z)})
                return await result("done")
            pin = next((p for p in pins if p["id"] == args.get("pin")), None)
            if not pin:
                return await result("stale" if based < self.seq else "error", "unknown", "That pin is gone.")
            pins.remove(pin)
            return await result("done")

        key = args.get("item")
        cat, it = self.find_item(key)
        if not it:
            if key in self.gone:
                return await result("stale", "unknown", "That item has changed. Pick it again.")
            return await result("error", "unknown", "No such item.", False)
        if action not in it.get("actions", []):
            reason = {"eat": "not_edible", "drop": "cannot_drop", "equip": "cannot_equip",
                      "unequip": "not_equipped", "hold": "cannot_drop"}.get(action, "unknown")
            return await result("refused", reason, "The game doesn't offer that for this item.")
        await menu()

        if action == "eat":
            if self.status["inCombat"] and it["category"] == "food" and self.forced.get("noEatInCombat"):
                return await result("refused", "in_combat", "Not now.")
            fx = it.get("effect") or {}
            self.status["hearts"] = min(self.status["heartsMax"], self.status["hearts"] + fx.get("hearts", 0))
            if fx.get("kind") == "stamina":
                self.status["stamina"] = min(self.status["staminaMax"], self.status["stamina"] + fx.get("wheels", 0))
            elif fx.get("kind") == "extra_hearts":
                self.status["hearts"] = self.status["heartsMax"] + fx.get("extraHearts", 0) * 4
            self.take(cat, it, 1)
            return await result("done")

        if action == "hold":
            n = args.get("count", 1)
            if not isinstance(n, int) or not 1 <= n <= 5:
                return await result("error", "unknown", "Hold 1 to 5.", False)
            held = sum(h["count"] for h in self.inv["held"])
            if held + n > 5:
                return await result("refused", "hands_full", "Your hands are full.")
            if n > it["count"]:
                return await result("refused", "unknown", "You don't have that many.")
            h = next((h for h in self.inv["held"] if h["item"] == key), None)
            if h:
                h["count"] += n
            else:
                self.inv["held"].append({"item": key, "name": it.get("name"), "count": n})
            self.take(cat, it, n)
            return await result("done")

        if action == "equip":
            for other in cat["items"]:
                if other is not it and other["equipped"] and other.get("slot") == it.get("slot"):
                    other["equipped"] = False
            it["equipped"] = True
            refresh_actions(self.inv)
            return await result("done")

        if action == "unequip":
            it["equipped"] = False
            refresh_actions(self.inv)
            return await result("done")

        if action == "drop":
            cat["items"].remove(it)
            self.gone.add(it["key"])
            refresh_actions(self.inv)
            return await result("done")

        return await result("error", "unknown", f"Unknown action {action}.", False)

    def take(self, cat, it, n):
        it["count"] -= n
        if it["count"] <= 0:
            cat["items"].remove(it)
            self.gone.add(it["key"])
        refresh_actions(self.inv)


# ---------------------------------------------------------------- the asset builder (JiNX's part)

COLUMNS = "ZABCDEFGHIJK"  # the map's 12 x 10 cells of 1000 units (docs/ASSETS.md)


def tiny_png(rgb):
    """A 2 x 2 PNG of one color: a stand-in tile."""
    raw = b"".join(b"\0" + bytes(rgb) * 2 for _ in range(2))
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def syn_regions(world):
    """regions.json for the invented world's regions: each rectangle's cells, 1 inside, 2 at its edge."""
    out = []
    for rg in world["regions"]:
        xs, zs = [p[0] for p in rg["polygon"]], [p[1] for p in rg["polygon"]]
        x0, x1, z0, z1 = min(xs), max(xs), min(zs), max(zs)
        cells = ""
        for r in range(10):
            for c in range(12):
                cx0, cz0 = -6000 + c * 1000, -5000 + r * 1000
                ix = min(x1, cx0 + 1000) - max(x0, cx0)
                iz = min(z1, cz0 + 1000) - max(z0, cz0)
                cells += "0" if ix <= 0 or iz <= 0 else "1" if ix >= 1000 and iz >= 1000 else "2"
        out.append({"id": rg["id"], "tower": int(rg["id"][3:]), "cells": cells,
                    "polygons": [[v for p in rg["polygon"] for v in p]]})
    return {"version": 1, "regions": out}


class AssetBuilder:
    """JiNX's assets.build, played with made-up files: one build at a time, the same out again only
    changes the priority."""

    def __init__(self, game, fail=False, log=None, step=0.3):
        self.game, self.fail, self.logpath, self.step = game, fail, log, step
        self.task, self.out, self.priority, self.stamp = None, None, [], 0

    def log(self, msg):
        if self.logpath:
            with open(self.logpath, "a") as fh:
                fh.write(json.dumps(msg) + "\n")

    async def request(self, client, msg):
        self.log(msg)
        rid = msg.get("id")
        def refuse(reason, text):
            return client.send({"v": V, "type": "result", "id": rid, "status": "error", "reason": reason, "message": text})
        if msg.get("schema") != self.game.SCHEMA:
            return await refuse("bad_schema", "Only " + self.game.SCHEMA + " is built here.")
        out = msg.get("out")
        if not isinstance(out, str) or not os.path.isabs(out):
            return await refuse("bad_out", "The folder must be an absolute path.")
        pr = (msg.get("priority") or {}).get("cells") or []
        if not isinstance(pr, list) or not all(isinstance(c, str) and re.match(r"^[ZA-K]-\d$", c) for c in pr):
            return await refuse("bad_priority", "Bad priority cells.")
        self.priority = pr
        again = self.task is not None and not self.task.done() and out == self.out
        await client.send({"v": V, "type": "ack", "id": rid, "status": "ok", "state": "reprioritized" if again else "started",
                           "schema": self.game.SCHEMA, "out": out})
        if not again:
            if self.task and not self.task.done():
                self.task.cancel()
            self.out = out
            self.task = asyncio.create_task(self.build(out))

    def write(self, out, rel, data):
        path = os.path.join(out, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "wb") as fh:
            fh.write(data if isinstance(data, bytes) else json.dumps(data).encode())
        os.replace(path + ".tmp", path)

    async def progress(self, out, part, done, total):
        self.stamp += 1
        self.write(out, "assets-progress.json", {"version": 1, "stamp": self.stamp, "parts": {}})
        await self.game.everyone({"v": V, "type": "event", "kind": "assets.progress", "schema": self.game.SCHEMA,
                                  "part": part, "done": done, "total": total, "stamp": self.stamp})

    async def build(self, out):
        await asyncio.sleep(self.step * 3)   # reading the game's files
        meta = {"version": 1, "tileSize": 256, "minZoom": 0, "maxZoom": 2, "bounds": BOUNDS,
                "square": [-6000, -5000, 6000, 7000], "format": "png"}
        self.write(out, "tiles/meta.json", meta)
        self.write(out, "tiles_hidden/meta.json", dict(meta, maxZoom=1))
        regions = syn_regions(self.game.map)
        masks = {}
        for rg in regions["regions"]:
            for i, ch in enumerate(rg["cells"]):
                if ch in "12":   # the towers that reveal the cell
                    cn = COLUMNS[i % 12] + "-" + str(i // 12)
                    masks[cn] = masks.get(cn, 0) | 1 << (rg["tower"] - 1)
        self.write(out, "tiles_cells/meta.json", {"tileSize": 375, "minZoom": -2, "maxZoom": 0, "cell": 1000,
                                                  "masks": {COLUMNS[c] + "-" + str(r): masks.get(COLUMNS[c] + "-" + str(r), 0)
                                                            for r in range(10) for c in range(12)}, "variants": []})
        self.write(out, "regions.json", regions)
        await self.progress(out, "regions", 1, 1)
        self.write(out, "labels.json", {"version": 1, "labels": [
            {"id": "L%d" % n, "name": name(n, "region"), "x": -6000 + 2400 * (n % 5) + 1200, "z": -5000 + 3333 * (n // 5) + 1600,
             "showLevel": 15, "type": 6, "region": n + 1} for n in range(15)]})
        await self.progress(out, "labels", 1, 1)
        if self.fail:
            await asyncio.sleep(self.step)
            await self.game.everyone({"v": V, "type": "event", "kind": "assets.failed", "schema": self.game.SCHEMA,
                                      "reason": "build", "message": "The map pictures could not be read."})
            return
        # The plain tiles: level 0, then level 1 (the priority cells' quarter first), then level 2.
        tiles = ["0/0/0.png"] + ["1/%d/%d.png" % (x, y) for y in range(2) for x in range(2)] + ["2/1/1.png", "2/0/0.png"]
        for i, t in enumerate(tiles):
            await asyncio.sleep(self.step)
            self.write(out, "tiles/" + t, tiny_png((40 + 30 * i, 120, 60)))
            await self.progress(out, "tiles", i + 1, len(tiles))
        for i, t in enumerate(["0/0/0.png", "1/0/0.png"]):
            await asyncio.sleep(self.step)
            self.write(out, "tiles_hidden/" + t, tiny_png((10, 20, 60)))
            await self.progress(out, "tiles_hidden", i + 1, 2)
        await asyncio.sleep(self.step)
        await self.progress(out, "tiles_cells", 1, 1)
        await self.progress(out, "all", 2, 2)
        self.write(out, "assets.json", {"version": 1, "tool": "fake", "parts": {"tiles": {}, "reveal": {}}})
        await self.game.everyone({"v": V, "type": "event", "kind": "assets.done", "schema": self.game.SCHEMA, "out": out,
                                  "skipped": [], "parts": {"tiles": {"seconds": 1.0, "result": {}, "problems": []},
                                                           "reveal": {"seconds": 1.0, "result": {}, "problems": []}}})


# ---------------------------------------------------------------- the channel

class Client:
    def __init__(self, writer):
        self.w = writer

    async def send(self, msg, sort=False):
        try:
            self.w.write((json.dumps(msg, separators=(",", ":"), sort_keys=sort) + "\n").encode())
            await self.w.drain()
        except (ConnectionError, RuntimeError):
            pass


async def serve(game, path, no_module=False, title="mock", builder=None):
    async def on_client(reader, writer):
        c = Client(writer)
        game.everybody.add(c)
        if no_module:
            await c.send({"v": V, "type": "hello", "server": "mock-companion", "serverVersion": "0.1.0",
                          "title": {"id": title, "version": game.VERSION, "build": "mock"}, "schema": None, "module": None}, sort=True)  # sorted keys, as JiNX sends them
        else:
            await c.send({"v": V, "type": "hello", "server": "mock-companion", "serverVersion": "0.1.0",
                          "title": {"id": title, "version": game.VERSION, "build": "mock"},
                          "schema": game.SCHEMA, "module": {"name": game.MODULE, "version": "0.1.0", "gameVersion": game.VERSION}}, sort=True)
            await c.send(game.state_msg())
            game.clients.add(c)
        try:
            while True:
                line = await reader.readline()
                if not line:
                    break
                if len(line) > 1 << 20:
                    await c.send({"v": V, "type": "error", "code": "too_large", "message": "message too large"})
                    continue
                try:
                    msg = json.loads(line)
                except ValueError:
                    await c.send({"v": V, "type": "error", "code": "bad_json", "message": "not JSON"})
                    continue
                t = msg.get("type")
                if t == "ping":
                    await c.send({"v": V, "type": "pong", "t": msg.get("t")})
                elif t == "command":
                    asyncio.create_task(game.command(c, msg))
                elif t == "assets.build" and builder:
                    await builder.request(c, msg)
                elif t == "mock":
                    if isinstance((msg.get("set") or {}).get("towers"), list):
                        await game.set_towers(msg["set"].pop("towers"))
                    game.forced.update(msg.get("set") or {})
                    for k, v in list(game.forced.items()):
                        if v is None:
                            del game.forced[k]
                    print("mock:", game.forced, flush=True)
                elif t == "hello":
                    print("client:", msg.get("client"), msg.get("clientVersion"), flush=True)
        finally:
            game.clients.discard(c)
            game.everybody.discard(c)
            writer.close()

    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        os.unlink(path)
    server = await asyncio.start_unix_server(on_client, path=path)
    os.chmod(path, 0o600)
    print(f"mock companion on {path}", flush=True)
    asyncio.create_task(game.tick())
    async with server:
        await server.serve_forever()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    # As service.py finds it (also on a Mac, for the Barry Simulator).
    run = os.environ.get("XDG_RUNTIME_DIR") or os.path.join(tempfile.gettempdir(), f"run-{os.getuid()}")
    ap.add_argument("--socket", default=os.path.join(run, "JiNX", "companion.sock"))
    ap.add_argument("--fight-every", type=float, default=90, help="seconds between fights (0: never)")
    ap.add_argument("--fight-for", type=float, default=20)
    ap.add_argument("--no-module", action="store_true", help="a game with no companion module: a hello without a schema, no state")
    ap.add_argument("--flag-only", action="store_true", help="map points as {id, unlocked, travel, discovered} only")
    ap.add_argument("--towers", default="7,4,12", help="activated towers 1..15: their regions are revealed")
    ap.add_argument("--title", default="mock", help="the title id in the hello")
    ap.add_argument("--assets", action="store_true", help="answer assets.build as JiNX does, with made-up files")
    ap.add_argument("--assets-fail", action="store_true", help="the asset build fails after the region files")
    ap.add_argument("--assets-log", help="append every assets.build to this file")
    ap.add_argument("--assets-step", type=float, default=0.3, help="seconds between the made-up build's steps")
    data = os.environ.get("BARRY_APP_DATA")

    def in_data(name):  # the game's folder (dataDir/botw-1/), or where an older version left it
        if not data:
            return None
        new = os.path.join(data, "botw-1", name)
        return new if os.path.exists(new) or not os.path.exists(os.path.join(data, name)) else os.path.join(data, name)
    ap.add_argument("--points", default=in_data("points.json"),
                    help="points.json whose ids --flag-only uses")
    ap.add_argument("--recipes", default=in_data("recipes.json"),
                    help="recipes.json whose ingredients are put into the materials")
    ap.add_argument("--hearts", help="HEARTS:MAX in quarter hearts (31:52 = 7 3/4 of 13), for renders")
    a = ap.parse_args()
    hearts = tuple(int(v) for v in a.hearts.split(":")) if a.hearts else None
    towers = [int(v) for v in a.towers.split(",") if v.strip()]
    try:
        game = Game(a.fight_every, a.fight_for, a.flag_only, a.points, a.recipes, hearts, towers)
        builder = AssetBuilder(game, a.assets_fail, a.assets_log, a.assets_step) if a.assets or a.assets_fail else None
        asyncio.run(serve(game, a.socket, a.no_module, a.title, builder))
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
