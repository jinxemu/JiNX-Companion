#!/usr/bin/env python3
"""A stand-in for the emulator's companion channel, with a made-up game
behind it, for the "totk/1" schema (docs/PROTOCOL-TOTK.md): a map of three
layers (Sky, Surface, Depths) and an inventory with a Zonai devices tab. It
sends the shape the game module speaks, down to what the module leaves out
(no item names, no map bounds, no area or region, flag-only points keyed by
the game's place names), and answers commands the
way fake_botw.py, which it builds on, does. Every name, place and item here is
invented; there is no game data in it.

  python3 tools/fake_totk.py [--socket PATH] [--hearts H:MAX] [--points FILE] [--full-points]
                             [--not-enabled] [--write-assets DIR] [--replay FILE] [--title ID] [--no-module]
                             [--assets | --assets-fail] [--assets-log FILE] [--assets-step S]

The points are sent flag-only ({id, unlocked, discovered, cleared, travel}), as the
module sends them; the app's service merges them with the game folder's points.json
and items.json, which the asset tool writes. --points FILE (default:
$BARRY_APP_DATA/totk-1/points.json when it is there) takes the ids from that file;
without one the invented world's place names are sent. --full-points adds name, type,
layer and position to each point (the invented ones), for a demo with no points.json.
--write-assets DIR writes a points.json and an items.json for the invented world into
DIR (the game folder) and stops: the stand-in for the asset tool.

--not-enabled: every action answers refused, "This action is not enabled yet." (as the
module does while its actions are not enabled yet).

pin_place / pin_remove work as the module's do: six colored pins and ten stamps (a stamp is kept per layer: the app sends
`layer`), pin_limit past six pins, no Remove for the markers the game keeps (death, quest markers: `fixed`). The state
carries the new fields: status.heartsBroken (gloom, quarters), player.interior + player.place, a `menu` section,
per-category `visible`, per-item `labels`, `greyed` and `confirm`, temples, caves and wells.

--assets plays JiNX's asset builder for totk/1 (as fake_botw.py --assets does for botw/1; JiNX's side is
docs/ports/companion-service.md there): it answers assets.build (the priority's `layer` and `layers` checked
as JiNX does: bad_priority for a layer or cell the game does not have), writes made-up files in the totk-1
layout over a few seconds (each layer's meta.json files; regions.json, tiles_cells/meta.json and labels.json
for the surface and the sky; the Depths' reveal.json with a circle per Lightroot), then tiny tiles, the
priority's layer first, with assets.progress events whose part names the layer ("surface/tiles") and
assets.done. --assets-fail stops with assets.failed after the region files; --assets-log FILE appends every
assets.build it gets; --title ID is the title id in the hello (Tears of the Kingdom's is 0100F2C0115B6000).

--replay FILE: no made-up game; FILE's lines (a capture of the real channel: the hello,
then the states) are served verbatim, the way JiNX and the module send them: the hello
lines as a client connects (JiNX's own), the rest each time that client says hello (the
module sends a full state only at its start, after a loading screen, after a result and
on a client's hello; nothing while the player stands still). Commands go unanswered.

Mock-only messages (for tests and demos, not part of the protocol), besides
fake_botw.py's:
  {"type": "mock", "set": {"layer": "sky"}}          the player is on another layer from now on
  {"type": "mock", "set": {"notEnabled": true}}      as --not-enabled
  {"type": "mock", "set": {"interior": "Shrine_Dune"}}   the player is inside that shrine: the stand-in sends player.interior
                                                     and player.place and, as the game does, the shrine's own coordinates
  {"type": "mock", "set": {"menu": "food"}}          the pause menu is open on that page: "menu" {page, visibleTabs} goes out
  {"type": "mock", "set": {"hide": ["bows"]}}        categories the game does not show yet (`visible: false`)
  {"type": "mock", "set": {"towers": [3, 6]}}        the activated regions from now on (rg:NN revealed)
  {"type": "mock", "set": {"lightroots": ["Lightroot_Slate"]}}   the lit Lightroots from now on (unlocked and discovered)

Travel to a point puts the player on that point's layer. A command without
basedOn gets an error, as from the module. Standard library only.
"""
import argparse
import asyncio
import json
import math
import os
import random
import re
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_botw as base  # noqa: E402

SCHEMA = "totk/1"
TARGET_VERSION = "1.4.3"
BOUNDS = [-5000, -4000, 5000, 4000]      # one set of coordinates for every layer; the module sends none
LAYERS = ["sky", "surface", "depths"]
NOT_ENABLED = "This action is not enabled yet."
PIN_COLORS = ["red", "blue", "yellow", "green", "purple", "lightblue"]
STAMPS = ["stamp_sword", "stamp_pot", "stamp_human", "stamp_rhombus", "stamp_heart", "stamp_star", "stamp_treasurebox",
          "stamp_skull", "stamp_leaf", "stamp_ore"]
PINS_MAX = 6                                  # the game keeps six colored pins; stamps have their own, larger room
STAMPS_MAX = 100


def make_world():
    pts = []

    def add(layer, kind, pid, nm, x, z, unlocked=True, travel=True, cleared=False):
        n = len(pts) + 1
        pts.append({"id": pid, "type": kind, "name": nm, "layer": layer, "x": x, "y": 0, "z": z,
                    "unlocked": unlocked, "travel": travel, "discovered": unlocked or n % 3 == 0, "cleared": cleared})
    # The ids are the game's Location place names: single words, not "pt:..." and not the display names.
    add("surface", "tower", "Tower_Ash", "Ash Skyview Tower", -1200, 900)
    add("surface", "tower", "Tower_Birch", "Birch Skyview Tower", 1800, -1500)
    add("surface", "tower", "Tower_Cinder", "Cinder Skyview Tower", 3200, 1900, unlocked=False)
    add("surface", "shrine", "Shrine_Dune", "Dune Shrine", -600, 1300, cleared=True)
    add("surface", "shrine", "Shrine_Ember", "Ember Shrine", 400, -300)
    add("surface", "shrine", "Shrine_Frost", "Frost Shrine", 2400, 700, unlocked=False)
    add("surface", "stable", "Stable_Gale", "Gale Stable", -2500, -800)
    add("surface", "village", "Town_Hollow", "Hollow Settlement", 900, 2200)
    add("surface", "chasm", "Chasm_Iron", "Iron Chasm", -300, 200, travel=False)
    # Temples (like BotW's Divine Beasts: a state and a travel target once opened), caves and wells (discovered, cleared).
    add("surface", "temple", "Temple_Wind", "Wind Temple", -2200, -1700, unlocked=True, cleared=True)
    add("surface", "temple", "Temple_Fire", "Fire Temple", 2900, 400, unlocked=False)
    add("surface", "cave", "Cave_Umber", "Umber Cave", 1200, 1700, travel=False, cleared=True)
    add("surface", "cave", "Cave_Vault", "Vault Cave", -1800, 300, travel=False)
    add("surface", "well", "Well_Old", "Old Well", 100, 1900, travel=False, cleared=True)
    add("sky", "sky_island", "Island_Juniper", "Juniper Island", -1000, 1000)
    add("sky", "sky_island", "Island_Kestrel", "Kestrel Island", 1500, -1200)
    add("sky", "sky_island", "Island_Lantern", "Lantern Island", 3000, 1500, unlocked=False)
    add("sky", "shrine", "Shrine_Moss", "Moss Island Shrine", 100, 300)
    add("depths", "lightroot", "Lightroot_Slate", "Slate Lightroot", -700, 1200)
    add("depths", "lightroot", "Lightroot_Thorn", "Thorn Lightroot", 700, -400)
    add("depths", "lightroot", "Lightroot_Umber", "Umber Lightroot", 2600, 900, unlocked=False)
    add("depths", "chasm", "Chasm_Vale", "Vale Chasm Floor", -300, 200, travel=False)
    # Pins and stamps together. Ids carry the place: "stamp:<name>:x:z", "pin:<hex>:x:z"; kind is the game's raw type hash.
    pins = [{"id": "stamp:treasurebox:-900:1300", "kind": 2864853874, "icon": "stamp_treasurebox", "layer": "surface", "x": -900, "z": 1300},
            {"id": "stamp:star:1500:-400", "kind": 1076031241, "icon": "stamp_star", "layer": "surface", "x": 1500, "z": -400},
            {"id": "pin:1f3c:300:2300", "kind": 3735928559, "icon": "red", "layer": "surface", "x": 300, "z": 2300},
            {"id": "stamp:skull:-700:900", "kind": 2594138427, "icon": "stamp_skull", "layer": "depths", "x": -700, "z": 900},
            {"id": "pin:a07e:1200:-800", "kind": 3735928559, "icon": "lightblue", "layer": "sky", "x": 1200, "z": -800},
            # What the game keeps on its map itself (the app offers no Remove): where the player fell, and the quest markers.
            {"id": "death", "icon": "death", "layer": "surface", "x": -1500, "z": 2100, "fixed": True},
            {"id": "guide:1", "icon": "guide", "layer": "surface", "x": 800, "z": 600, "fixed": True},
            {"id": "challenge:1", "icon": "challenge", "layer": "surface", "x": -400, "z": -1200, "fixed": True}]
    regions = [{"id": f"rg:{n:02d}", "revealed": n in (3, 6, 9, 13)} for n in range(1, 16)]
    # Depths light sources: the app keeps the data and draws nothing yet. The fields are the stand-in's guess.
    buds = [{"id": f"lb:{n}", "x": -1500 + n * 450, "z": 200 + (n * 313) % 900, "lit": n % 2 == 0} for n in range(8)]
    return {"points": pts, "pins": pins, "regions": regions, "lightBuds": buds}


def points_from(path):
    """The points of a points.json (docs/ASSETS.md) with made-up flags, or None."""
    try:
        with open(path, "rb") as fh:
            src = json.loads(fh.read(8 << 20))["points"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    r = random.Random(13)
    out = []
    for p in src if isinstance(src, list) else []:
        if isinstance(p, dict) and isinstance(p.get("id"), str):
            unlocked = r.random() < (0.12 if p.get("type") == "lightroot" else 0.5 if p.get("travel") else 0.9)   # a few Lightroots lit
            out.append({"id": p["id"], "type": p.get("type"), "name": p.get("name"), "layer": p.get("layer", "surface"),
                        "x": p.get("x"), "y": p.get("y"), "z": p.get("z"), "travel": p.get("travel") is True,
                        "unlocked": unlocked, "discovered": unlocked or (r.random() < 0.3 and p.get("type") != "lightroot"),
                        "cleared": p.get("type") == "shrine" and unlocked and r.random() < 0.5})
    return out or None


# ---------------------------------------------------------------- the inventory

# Internal names of the invented items, and their display names (what items.json holds).
NAMES = {
    "Mock_Sword_Iron": "Iron Sword", "Mock_Spear_Ash": "Ash Spear", "Mock_Club_Oak": "Oak Club",
    "Mock_Blade_Twin": "Twin Blade", "Mock_Axe_Wood": "Woodcutter Axe", "Mock_Great_Slate": "Slate Greatsword",
    "Mock_Bow_Wood": "Wood Bow", "Mock_Bow_Long": "Longbow", "Mock_Bow_Twin": "Twin-Shot Bow",
    "Mock_Arrow": "Arrow", "Mock_Arrow_Fire": "Fire Arrow", "Mock_Arrow_Ice": "Ice Arrow",
    "Mock_Shield_Pot": "Pot Lid", "Mock_Shield_Iron": "Iron Shield", "Mock_Shield_Kite": "Kite Shield",
    "Mock_Cap_Trav": "Traveler Cap", "Mock_Tunic_Trav": "Traveler Tunic", "Mock_Pants_Trav": "Traveler Trousers",
    "Mock_Hood_Snow": "Snow Hood", "Mock_Vest_Desert": "Desert Vest", "Mock_Mask_Shade": "Shade Mask",
    "Mock_Apple": "Apple", "Mock_Mushroom": "Field Mushroom", "Mock_Pepper": "Spicy Pepper", "Mock_Herb_Swift": "Swift Herb",
    "Mock_Wood": "Wood Bundle", "Mock_Flint": "Flint", "Mock_Amber": "Amber", "Mock_Wing_Moth": "Moth Wing",
    "Mock_Horn_Small": "Small Horn", "Mock_Salt": "Rock Salt", "Mock_Egg": "Bird Egg",
    "Mock_Skewer_Meat": "Meat Skewer", "Mock_Stew_Veg": "Vegetable Stew", "Mock_Omelet": "Herb Omelet",
    "Mock_Soup_Warm": "Warming Soup", "Mock_Pie_Fruit": "Fruit Pie", "Mock_Tonic_Run": "Runner Tonic",
    "Mock_Zonai_Fan": "Fan", "Mock_Zonai_Wheel": "Wheel", "Mock_Zonai_Rocket": "Rocket",
    "Mock_Zonai_Battery": "Battery", "Mock_Zonai_Hover": "Hover Stone", "Mock_Zonai_Light": "Light",
    "Mock_Key_Glider": "Glider", "Mock_Key_Tablet": "Field Tablet", "Mock_Key_Camera": "Picture Box",
}


def key(internal, n=1):
    return f"item:{internal}|n:{n}"


def item(internal, cat, count=1, n=1, **kw):
    # "name" is the stand-in's own; the module sends none (payload() leaves it out).
    return base.item(key(internal, n), NAMES[internal], cat, count, **kw)


def make_inventory():
    # Durability is {value, extra}: the module knows no maximum. A modifier is {kind, value, typeHash}.
    W = lambda i, p, d, extra=0, mod=None, fused=None, n=1: item(
        i, "weapons", n=n, power=p, durability={"value": d, "extra": extra},
        **({"modifier": dict(mod, typeHash=3406005043)} if mod else {}), **({"fused": {"name": fused}} if fused else {}))
    weapons = [W("Mock_Sword_Iron", 14, 18, fused="Mock_Wing_Moth"), W("Mock_Sword_Iron", 14, 30, n=2),
               W("Mock_Spear_Ash", 9, 7, 6, fused="Mock_Horn_Small"), W("Mock_Club_Oak", 6, 3),
               W("Mock_Blade_Twin", 22, 26, mod={"kind": "attack_up", "value": 10}),
               W("Mock_Axe_Wood", 5, 19), W("Mock_Great_Slate", 30, 11, 12, fused="Mock_Amber")]
    weapons[0]["equipped"] = True
    B = lambda i, p, d, **kw: item(i, "bows", power=p, durability={"value": d, "extra": 0}, **kw)
    bows = [B("Mock_Bow_Wood", 4, 12, equipped=True), B("Mock_Bow_Long", 10, 28, fused={"name": "Mock_Wing_Moth"}),
            B("Mock_Bow_Twin", 8, 4, modifier={"kind": "three_shot", "value": 0, "typeHash": 1530946730})]
    arrows = [item("Mock_Arrow", "arrows", 46, equipped=True), item("Mock_Arrow_Fire", "arrows", 12),
              item("Mock_Arrow_Ice", "arrows", 7)]
    S = lambda i, p, d, **kw: item(i, "shields", power=p, durability={"value": d, "extra": 0}, **kw)
    shields = [S("Mock_Shield_Pot", 2, 5, equipped=True), S("Mock_Shield_Iron", 12, 22, fused={"name": "Mock_Horn_Small"}),
               S("Mock_Shield_Kite", 18, 30, modifier={"kind": "guard_up", "value": 2, "typeHash": 2232420891})]
    # Armor: upgrade level and dye.
    A = lambda i, slot, d, level, dye=0, eq=False: item(i, "armor", power=d, slot=slot, level=level, dye=dye, equipped=eq)
    armor = [A("Mock_Cap_Trav", "head", 2, 1, 0, True), A("Mock_Tunic_Trav", "body", 3, 2, 4, True),
             A("Mock_Pants_Trav", "legs", 2, 0, 0, True), A("Mock_Hood_Snow", "head", 3, 4, 7),
             A("Mock_Vest_Desert", "body", 2, 3), A("Mock_Mask_Shade", "head", 1, 0, 2)]
    # An effect is {kind, value, duration, level, typeHash, typeName}; food also has `recover` (quarter hearts).
    fx = lambda kind, value, duration, level, type_name, h: {"kind": kind, "value": value, "duration": duration, "level": level,
                                                            "typeHash": h, "typeName": type_name}
    M = lambda i, c, **kw: item(i, "materials", c, **kw)
    materials = [M("Mock_Apple", 23, recover=2), M("Mock_Mushroom", 11, recover=4),
                 M("Mock_Pepper", 6, effect=fx("cold_resist", 1, 150, 1, "ResistCold", 1957352127)),
                 M("Mock_Herb_Swift", 4, effect=fx("speed", 1, 60, 1, "MovingSpeed", 884312059)),
                 M("Mock_Wood", 18), M("Mock_Flint", 9), M("Mock_Amber", 14), M("Mock_Wing_Moth", 3),
                 M("Mock_Horn_Small", 5), M("Mock_Salt", 8), M("Mock_Egg", 6, recover=4)]
    F = lambda i, c, **kw: item(i, "food", c, **kw)
    food = [F("Mock_Skewer_Meat", 4, recover=12), F("Mock_Stew_Veg", 2, recover=16),
            F("Mock_Omelet", 3, recover=8, effect=fx("attack_up", 2, 300, 2, "AttackUp", 3149861321)),
            F("Mock_Soup_Warm", 2, recover=4, effect=fx("cold_resist", 2, 600, 2, "ResistCold", 1957352127)),
            F("Mock_Pie_Fruit", 1, recover=4, effect=fx("extra_hearts", 4, 0, 1, "LifeMaxUp", 2790210615)),
            F("Mock_Tonic_Run", 3, recover=0, effect=fx("extra_stamina", 1.0, 180, 1, "StaminaUp", 4045171283))]
    D = lambda i, c: item(i, "devices", c)           # Zonai devices: no actions at all
    devices = [D("Mock_Zonai_Fan", 12), D("Mock_Zonai_Wheel", 8), D("Mock_Zonai_Rocket", 5),
               D("Mock_Zonai_Battery", 3), D("Mock_Zonai_Hover", 4), D("Mock_Zonai_Light", 20)]
    materials[9]["greyed"] = True                       # Rock Salt: the game greys it (nothing to do with it now)
    materials[10]["greyed"] = ["eat"]                   # Bird Egg: only the eat action greyed
    keys = [item("Mock_Key_Glider", "key"), item("Mock_Key_Tablet", "key"), item("Mock_Key_Camera", "key")]
    cats = [("weapons", 20, weapons), ("bows", 14, bows), ("arrows", 0, arrows), ("shields", 20, shields), ("armor", 0, armor),
            ("materials", 0, materials), ("food", 0, food), ("devices", 0, devices), ("key", 0, keys)]
    return {"categories": [{"id": c, "slotsMax": m, "visible": True, "items": its} for c, m, its in cats], "held": []}


def refresh_actions(inv):
    base.refresh_actions_botw(inv)
    for cat in inv["categories"]:
        for it in cat["items"]:
            if it["category"] == "materials" and "recover" in it and "eat" not in it["actions"]:
                it["actions"].insert(0, "eat")      # eaten raw for its hearts
                it["labels"]["eat"] = "Eat"


base.refresh_actions_botw = base.refresh_actions
base.refresh_actions = refresh_actions         # fake_botw's methods call it by name


def write_assets(folder):
    """A points.json and an items.json for the invented world: what the asset tool writes."""
    os.makedirs(folder, exist_ok=True)
    world = make_world()
    pts = [{k: p[k] for k in ("id", "type", "name", "layer", "x", "y", "z", "travel")} for p in world["points"]]
    with open(os.path.join(folder, "points.json"), "w") as fh:
        json.dump({"version": 1, "bounds": BOUNDS, "points": pts}, fh, indent=1)
    with open(os.path.join(folder, "items.json"), "w") as fh:
        json.dump({"version": 1, "names": NAMES}, fh, indent=1)
    print(f"wrote points.json ({len(pts)}) and items.json ({len(NAMES)}) in {folder}", flush=True)


# ---------------------------------------------------------------- the asset builder (JiNX's part)

COLUMNS = base.COLUMNS


def syn_regions():
    """regions.json for the made-up regions (the surface's and the sky's alike): region n a block of 3 x 4 cells
    (5 across, 3 down, the last row of blocks 2 high), 1 inside, 2 at its edge (where it meets the next one)."""
    out = []
    for n in range(1, 16):
        c0, r0 = (n - 1) % 5 * 2 + 1, (n - 1) // 5 * 3
        cs, rs = range(c0 - 1, c0 + 3), range(r0, min(10, r0 + 4))
        cells = "".join(("2" if c in (cs[0], cs[-1]) or r in (rs[0], rs[-1]) else "1") if c in cs and r in rs else "0"
                        for r in range(10) for c in range(12))
        x0, z0 = -6000 + cs[0] * 1000, -5000 + rs[0] * 1000
        x1, z1 = x0 + len(cs) * 1000, z0 + len(rs) * 1000
        out.append({"id": f"rg:{n:02d}", "tower": n, "cells": cells, "polygons": [[x0, z0, x1, z0, x1, z1, x0, z1]]})
    return {"version": 1, "regions": out}


class AssetBuilder(base.AssetBuilder):
    """JiNX's assets.build for totk/1, played with made-up files in the totk-1 layout."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.layer = "surface"   # the priority's layer: its tiles first

    async def request(self, client, msg):
        self.log(msg)
        rid = msg.get("id")
        def refuse(reason, text):
            return client.send({"v": base.V, "type": "result", "id": rid, "status": "error", "reason": reason, "message": text})
        if msg.get("schema") != SCHEMA:
            return await refuse("bad_schema", "Only " + SCHEMA + " is built here.")
        out = msg.get("out")
        if not isinstance(out, str) or not os.path.isabs(out):
            return await refuse("bad_out", "The folder must be an absolute path.")
        prio = msg.get("priority", {})
        cells = lambda v: isinstance(v, list) and all(isinstance(c, str) and re.match(r"^[ZA-K]-\d$", c) for c in v)
        layers = prio.get("layers", {}) if isinstance(prio, dict) else None
        if not isinstance(prio, dict) or not cells(prio.get("cells", [])) or prio.get("layer", "surface") not in LAYERS \
                or not isinstance(layers, dict) or not all(k in LAYERS and cells(v) for k, v in layers.items()):
            return await refuse("bad_priority", "Not a map layer or cell of " + SCHEMA + ".")
        self.layer, self.priority = prio.get("layer", "surface"), layers
        again = self.task is not None and not self.task.done() and out == self.out
        await client.send({"v": base.V, "type": "ack", "id": rid, "status": "ok", "state": "reprioritized" if again else "started",
                           "schema": SCHEMA, "out": out})
        if not again:
            if self.task and not self.task.done():
                self.task.cancel()
            self.out = out
            self.task = asyncio.create_task(self.build(out))

    async def build(self, out):
        await asyncio.sleep(self.step * 3)   # reading the game's files
        meta = {"version": 1, "tileSize": 256, "minZoom": 0, "maxZoom": 2, "bounds": base.BOUNDS,
                "square": [-6000, -5000, 6000, 7000], "format": "png"}
        regions = syn_regions()
        masks = {}
        for rg in regions["regions"]:
            for i, ch in enumerate(rg["cells"]):
                if ch in "12":
                    cn = COLUMNS[i % 12] + "-" + str(i // 12)
                    masks[cn] = masks.get(cn, 0) | 1 << (rg["tower"] - 1)
        for lid in LAYERS:
            self.write(out, lid + "/tiles/meta.json", meta)
            self.write(out, lid + "/tiles_hidden/meta.json", dict(meta, maxZoom=1))
        labels = {"version": 1, "labels": [{"id": "L%d" % n, "name": "Region %d" % (n + 1), "x": -4500 + 2000 * (n % 5),
                                            "z": -3500 + 3000 * (n // 5), "showLevel": 15, "type": 6, "region": n + 1}
                                           for n in range(15)]}
        for lid in ("surface", "sky"):
            self.write(out, lid + "/tiles_cells/meta.json", {"tileSize": 375, "minZoom": -2, "maxZoom": 0, "cell": 1000,
                                                             "masks": masks, "variants": []})
            self.write(out, lid + "/regions.json", regions)
            self.write(out, lid + "/labels.json", labels)
        await self.progress(out, "regions", 1, 1)
        lights = [p for p in self.game.map["points"] if p.get("type") == "lightroot"]
        self.write(out, "depths/reveal.json", {"version": 1, "kind": "circles", "radius": None, "bounds": base.BOUNDS,
                                               "circles": [{"id": p["id"], "x": p["x"], "z": p["z"]} for p in lights]})
        self.write(out, "depths/labels.json", {"version": 1, "labels": []})
        await self.progress(out, "labels", 1, 1)
        if self.fail:
            await asyncio.sleep(self.step)
            await self.game.everyone({"v": base.V, "type": "event", "kind": "assets.failed", "schema": SCHEMA,
                                      "reason": "build", "message": "The map pictures could not be read."})
            return
        # The plain tiles, the player's layer first (JiNX: all its levels, then the others' priority cells), then the
        # unrevealed look, then the cells' pictures of the surface and the sky.
        order = [self.layer] + [l for l in LAYERS if l != self.layer]
        tiles = ["0/0/0.png", "1/0/0.png", "1/1/0.png"]
        for lid in order:
            for i, t in enumerate(tiles):
                await asyncio.sleep(self.step)
                self.write(out, lid + "/tiles/" + t, base.tiny_png((40 + 30 * i, 120, 60)))
                await self.progress(out, lid + "/tiles", i + 1, len(tiles))
        for lid in order:
            await asyncio.sleep(self.step)
            self.write(out, lid + "/tiles_hidden/0/0/0.png", base.tiny_png((10, 20, 60)))
            await self.progress(out, lid + "/tiles_hidden", 1, 1)
        for lid in [l for l in order if l != "depths"]:
            await asyncio.sleep(self.step)
            await self.progress(out, lid + "/tiles_cells", 1, 1)
        await self.progress(out, "all", 2, 2)
        self.write(out, "assets.json", {"version": 1, "tool": "fake", "parts": {"tiles": {}, "reveal": {}}})
        await self.game.everyone({"v": base.V, "type": "event", "kind": "assets.done", "schema": SCHEMA, "out": out,
                                  "skipped": [], "parts": {"tiles": {"seconds": 1.0, "result": {}, "problems": []},
                                                           "reveal": {"seconds": 1.0, "result": {}, "problems": []}}})


class Game(base.Game):
    SCHEMA = SCHEMA
    VERSION = TARGET_VERSION
    MODULE = "totk-companion"

    def __init__(self, hearts=None, points=None, full_points=False, not_enabled=False):
        super().__init__(0, 0, hearts=hearts)           # inCombat is always false: no fights
        self.map = make_world()
        if points:
            pts = points_from(points)
            if pts:
                self.map["points"] = pts
                print(f"points from {points} ({len(pts)})", flush=True)
        self.full_points = full_points
        self.inv = make_inventory()
        refresh_actions(self.inv)
        self.player = {"x": -1033.0, "y": 241.0, "z": 1792.0, "facing": 135.0, "layer": "surface", "area": "overworld",
                       "interior": False}
        self.status = {"hearts": 31, "heartsMax": 52, "heartsBroken": 0, "extraHearts": 8,
                       "stamina": 1.0, "staminaMax": 1.5, "extraStamina": 0.0, "rupees": 1230,
                       "inCombat": False, "canWarp": True, "busy": False}
        self.status["heartsBroken"] = 8                  # quarter hearts the gloom has taken: two containers
        if hearts:
            self.status["hearts"], self.status["heartsMax"] = hearts
        if not_enabled:
            self.forced["notEnabled"] = True
        self.home = (self.player["x"], self.player["z"])

    def update_region(self):
        pass                            # the module sends no region; the layer is the player's place

    # What goes out is the module's shape; the rest of the object is the stand-in's own bookkeeping.
    def payload(self, sections):
        out = {}
        for s in sections:
            if s == "player":
                out[s] = {k: self.player[k] for k in ("x", "y", "z", "facing", "layer", "interior")}
                if self.player["interior"]:              # in a shrine: its own coordinates, and which shrine
                    out[s]["place"] = self.player["place"]
            elif s == "menu":
                out[s] = self.menu_section()
            elif s == "status":
                out[s] = {k: self.status[k] for k in ("hearts", "heartsMax", "heartsBroken", "extraHearts", "stamina",
                                                      "staminaMax", "extraStamina", "rupees", "inCombat")}
            elif s == "map":
                keep = ("id", "unlocked", "discovered", "cleared", "travel")
                if self.full_points:
                    keep += ("name", "type", "layer", "x", "y", "z")
                out[s] = {"points": [{k: p[k] for k in keep} for p in self.map["points"]],
                          "pins": [dict(p) for p in self.map["pins"]], "pinsMax": PINS_MAX,
                          "regions": [dict(r) for r in self.map["regions"]],
                          "lightBuds": [dict(b) for b in self.map["lightBuds"]]}
            elif s == "inventory":
                hide = self.forced.get("hide") or []
                cats = [{"id": c["id"], "slotsMax": c["slotsMax"], "visible": c["id"] not in hide,
                         "items": [{k: v for k, v in it.items() if k != "name"} for it in c["items"]]}
                        for c in self.inv["categories"]]
                out[s] = json.loads(json.dumps({"categories": cats,
                                                "held": [{"item": h["item"], "count": h["count"]} for h in self.inv["held"]]}))
        return out

    def state_msg(self, sections=None):
        msg = super().state_msg(sections)
        if sections is None:                              # a full state has the menu section too (null: no menu open)
            msg["payload"].update(self.payload(["menu"]))
        return msg

    def menu_section(self):
        """null while no pause menu is open; else the page it shows and the tabs it lists."""
        page = self.forced.get("menu")
        if not page:
            return None
        hide = self.forced.get("hide") or []
        return {"page": page, "visibleTabs": [c["id"] for c in self.inv["categories"] if c["id"] not in hide]}

    async def tick(self):
        # fake_botw's slow walk, plus the layer a test asked for.
        while True:
            await asyncio.sleep(0.1)
            if self.running and self.running.get("loading"):
                continue
            t = time.monotonic() - self.t0
            hx, hz = self.home
            a = t * 0.05
            nx, nz = hx + 260 * math.cos(a) - 260, hz + 180 * math.sin(2 * a)
            dx, dz = nx - self.player["x"], nz - self.player["z"]
            if abs(dx) + abs(dz) > 0.01:
                self.player["facing"] = round((math.degrees(math.atan2(dx, -dz)) + 360) % 360, 1)
            self.player["x"], self.player["z"] = round(nx, 1), round(nz, 1)
            want = self.forced.get("layer")
            if want in LAYERS:
                self.player["layer"] = want
            self.status["busy"] = self.forced.get("busy", False)
            inside = self.forced.get("interior")
            if inside:                                   # the shrine's own coordinates: far from where the shrine is on the map
                self.player.update({"interior": True, "place": inside, "x": round(nx % 200 - 100, 1), "z": round(nz % 200 - 100, 1)})
            else:
                self.player["interior"] = False
                self.player.pop("place", None)
            changed = ["player"]
            lights = self.forced.pop("lightroots", None)
            if isinstance(lights, list):                 # the lit Lightroots from now on
                for p in self.map["points"]:
                    if p.get("type") == "lightroot":
                        p["unlocked"] = p["discovered"] = p["id"] in lights
                changed.append("map")
            sig = (self.forced.get("menu"), tuple(self.forced.get("hide") or []))
            if sig != getattr(self, "last_sig", sig):
                changed += ["menu", "inventory"]
            self.last_sig = sig
            if self.status["stamina"] < self.status["staminaMax"]:
                self.status["stamina"] = round(min(self.status["staminaMax"], self.status["stamina"] + 0.01), 3)
                changed.append("status")
            await self.push(changed)

    async def command(self, client, msg):
        if "basedOn" not in msg:                       # the module wants it on every command
            return await client.send({"v": base.V, "type": "result", "id": msg.get("id"), "status": "error",
                                      "reason": "unknown", "message": "A command needs basedOn."})
        return await super().command(client, msg)

    async def run(self, action, args, based, result):
        if self.forced.get("notEnabled"):
            return await result("refused", None, NOT_ENABLED)
        if action == "pin_place":
            x, z, icon = args.get("x"), args.get("z"), args.get("icon")
            layer = args.get("layer") if args.get("layer") in LAYERS else self.player["layer"]
            if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (x, z)) or icon not in PIN_COLORS + STAMPS:
                return await result("error", "unknown", "A pin needs x, z and one of the game's icons.", False)
            pins = self.map["pins"]
            stamp = icon in STAMPS
            mine = [p for p in pins if not p.get("fixed") and p["icon"].startswith("stamp_") == stamp]
            if len(mine) >= (STAMPS_MAX if stamp else PINS_MAX):
                return await result("refused", "pin_limit", "You can't place any more %s." % ("stamps" if stamp else "pins"))
            await asyncio.sleep(0.4)
            name = icon[len("stamp_"):] if stamp else "%04x" % random.Random(len(pins) + int(x)).randrange(1 << 16)
            pins.append({"id": "%s:%s:%d:%d" % ("stamp" if stamp else "pin", name, round(x), round(z)), "kind": 0,
                         "icon": icon, "layer": layer, "x": round(x), "z": round(z)})
            return await result("done")
        if action == "pin_remove":
            pins = self.map["pins"]
            pin = next((p for p in pins if p["id"] == args.get("pin")), None)
            if not pin:
                return await result("stale" if based < self.seq else "error", "unknown", "That pin is gone.")
            if pin.get("fixed"):
                return await result("refused", "unknown", "The game keeps that marker itself.")
            await asyncio.sleep(0.4)
            pins.remove(pin)
            return await result("done")
        if action == "travel":
            p = self.find_point(args.get("point"))

            async def arrived(status, *a, **k):          # the layer changes before the state goes out
                if status == "done" and p:
                    self.player["layer"] = p["layer"]
                    self.forced.pop("layer", None)
                return await result(status, *a, **k)
            return await super().run(action, args, based, arrived)
        if action == "eat":
            cat, it = self.find_item(args.get("item"))
            if it and "eat" in it.get("actions", []):
                await asyncio.sleep(0.4)
                st = self.status
                st["hearts"] = min(st["heartsMax"], st["hearts"] + it.get("recover", 0))
                fx = it.get("effect") or {}
                if fx.get("kind") == "extra_hearts":
                    st["extraHearts"] += fx["value"]
                elif fx.get("kind") == "extra_stamina":
                    st["extraStamina"] = round(st["extraStamina"] + fx["value"], 2)
                self.take(cat, it, 1)
                return await result("done")
        return await super().run(action, args, based, result)


async def replay(path, sock):
    """Serve a captured channel: its hello lines at connect, the rest on each client hello."""
    with open(path, "rb") as fh:
        lines = [ln.strip() for ln in fh if ln.strip()]
    hellos = [ln for ln in lines if json.loads(ln).get("type") == "hello"]
    rest = [ln for ln in lines if ln not in hellos]

    async def on_client(reader, writer):
        try:
            for ln in hellos:
                writer.write(ln + b"\n")
            await writer.drain()
            while line := await reader.readline():
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if isinstance(msg, dict) and msg.get("type") == "hello":
                    print("client:", msg.get("client"), msg.get("clientVersion"), flush=True)
                    for ln in rest:
                        writer.write(ln + b"\n")
                    await writer.drain()
        except ConnectionError:
            pass
        finally:
            writer.close()

    os.makedirs(os.path.dirname(sock), exist_ok=True)
    if os.path.exists(sock):
        os.unlink(sock)
    server = await asyncio.start_unix_server(on_client, path=sock)
    os.chmod(sock, 0o600)
    print(f"replaying {path} on {sock}", flush=True)
    async with server:
        await server.serve_forever()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    run = os.environ.get("XDG_RUNTIME_DIR") or os.path.join(tempfile.gettempdir(), f"run-{os.getuid()}")
    ap.add_argument("--socket", default=os.path.join(run, "JiNX", "companion.sock"))
    ap.add_argument("--fight-every", type=float, default=0, help="ignored: inCombat is always false in totk/1")
    ap.add_argument("--fight-for", type=float, default=0, help="ignored")
    ap.add_argument("--hearts", help="HEARTS:MAX in quarter hearts (31:52 = 7 3/4 of 13), for renders")
    data = os.environ.get("BARRY_APP_DATA")
    mine = os.path.join(data, "totk-1", "points.json") if data else ""
    ap.add_argument("--points", default=mine if os.path.exists(mine) else None, help="points.json whose ids the points use")
    ap.add_argument("--full-points", action="store_true", help="name, type, layer and position on each point (a demo with no points.json)")
    ap.add_argument("--not-enabled", action="store_true", help='every action answers refused, "This action is not enabled yet."')
    ap.add_argument("--write-assets", metavar="DIR", help="write points.json and items.json for the invented world into DIR, then stop")
    ap.add_argument("--replay", metavar="FILE", help="serve FILE's lines (a captured channel) verbatim instead of the made-up game")
    ap.add_argument("--title", default="mock", help="the title id in the hello")
    ap.add_argument("--no-module", action="store_true", help="a game with no companion module: a hello without a schema, no state")
    ap.add_argument("--assets", action="store_true", help="answer assets.build as JiNX does, with made-up files")
    ap.add_argument("--assets-fail", action="store_true", help="the asset build fails after the region files")
    ap.add_argument("--assets-log", help="append every assets.build to this file")
    ap.add_argument("--assets-step", type=float, default=0.3, help="seconds between the made-up build's steps")
    a = ap.parse_args()
    if a.replay:
        try:
            asyncio.run(replay(a.replay, a.socket))
        except KeyboardInterrupt:
            sys.exit(0)
        return
    if a.write_assets:
        return write_assets(a.write_assets)
    hearts = tuple(int(v) for v in a.hearts.split(":")) if a.hearts else None
    try:
        game = Game(hearts, a.points, a.full_points, a.not_enabled)
        builder = AssetBuilder(game, a.assets_fail, a.assets_log, a.assets_step) if a.assets or a.assets_fail else None
        asyncio.run(base.serve(game, a.socket, a.no_module, a.title, builder))
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
