"""The cooking table, for the Recipes tab: Cooking/CookingTable.game__cooking__Table.bgyml names
every dish (ResultActorName) with its slots (MaterialList: each slot lists the actors and the
tags that may fill it), Cooking/RecipeCardTable gives the order of the in-game recipe book, and
RSDB/Tag.Product.*.rstbl.byml says which actors carry which tags (a bit table, one row per actor
and one bit per tag). RSDB/PouchActorInfo says what each ingredient restores and gives.
Same shape as the BotW file (docs/ASSETS.md)."""
import json
import os
import re

from . import items
from ..formats import Byml

# CookingTable tags -> our word for the group
TAGS = {"CookFruit": "fruit", "CookMeat": "meat", "CookFish": "fish", "CookPlant": "plant",
        "CookMushroom": "mushroom", "CookInsect": "critter", "CookEnemy": "monster part",
        "CookOre": "ore", "CookSpice": "spice", "CookOther": "other", "CookEMedicine": "elixir medicine",
        "CookForeign": "foreign", "CookGolem": "construct part", "CookLowPrice": "low price",
        "CookValue1": "value 1"}

# PouchActorInfo CureEffectType -> a totk/1 effect kind (docs/PROTOCOL-TOTK.md leaves the names open)
EFFECT_KINDS = {
    "AttackUp": "attack_up", "DefenseUp": "defense_up", "ResistCold": "cold_resist", "ResistHot": "heat_resist",
    "ResistElectric": "shock_resist", "ResistBurn": "fire_resist", "AllSpeed": "speed",
    "QuietnessUp": "stealth", "StaminaRecover": "stamina", "ExStaminaMaxUp": "extra_stamina",
    "LifeMaxUp": "extra_hearts", "LifeRepair": "life_repair", "LightEmission": "glow", "NotSlippy": "grip",
    "SwimSpeedUp": "swim_speed", "MiasmaGuard": "gloom_guard", "AttackUpHot": "attack_up_hot",
    "AttackUpCold": "attack_up_cold", "AttackUpThunderstorm": "attack_up_thunderstorm",
}

SAFE_NAME = re.compile(r"^[A-Za-z0-9_.\-]{1,128}$")
MAX_SLOTS = 5


def tag_table(romfs):
    """{actor name: set of tag names}, from the bit table: PathList holds three strings per row
    (folder, actor, extension) and the table 359 bits per row, row after row, lowest bit first."""
    t = Byml(romfs.read("RSDB/Tag.Product.143.rstbl.byml")).root
    tags, path, bits = t["TagList"], t["PathList"], t["BitTable"]
    n = len(tags)
    rows = len(path) // 3
    big = int.from_bytes(bits, "little")
    out = {}
    for r in range(rows):
        word = (big >> (r * n)) & ((1 << n) - 1)
        if word:
            out[path[3 * r + 1]] = {tags[i] for i in range(n) if word >> i & 1}
    return out


def build(romfs, out_dir, log=print):
    cook = Byml(romfs.read("Cooking/CookingTable.game__cooking__Table.bgyml")).root
    book = Byml(romfs.read("Cooking/RecipeCardTable/RecipeCardTable.game__cooking__RecipeCardTable.bgyml")).root
    names, _bases, rows, icons = items.display_names(romfs)
    carried = tag_table(romfs)
    holdable = set(rows) | icons
    groups = {}
    for actor, tg in carried.items():
        if actor in names and actor in holdable:
            for t in tg & set(TAGS):
                groups.setdefault(t, []).append(actor)
    for t in groups:
        groups[t].sort(key=lambda n: (names[n].lower(), n))
    dropped = {"slots": 0, "dishes": 0}

    def slot(entry):
        its, gs = set(), set()
        for tg in entry.get("TargetList") or []:
            if tg.get("Type") == "Actor" and tg.get("Name") in names:
                its.add(tg["Name"])
            elif tg.get("Type") == "Tag" and tg.get("Name") in groups:
                gs.add(tg["Name"])
        if not its and not gs:
            dropped["slots"] += 1
            return None
        s = {}
        if its:
            s["items"] = sorted(its, key=lambda n: (names[n].lower(), n))
        if gs:
            s["groups"] = sorted(gs)
        return s

    dishes = {}
    for sect in ("RecipeList", "SingleRecipeList"):
        for r in cook.get(sect) or []:
            dish = r.get("ResultActorName")
            if dish not in names:
                dropped["dishes"] += 1
                continue
            sl = [slot(m) for m in r.get("MaterialList") or []]
            if not sl or None in sl or len(sl) > MAX_SLOTS:
                continue
            v = {"slots": sl}
            hb = (r.get("Bonus") or {}).get("Heart")
            if hb:
                v["hb"] = int(hb)
            if sect == "SingleRecipeList":
                v["single"] = True
            d = dishes.setdefault(dish, [])
            if any(o["slots"] == sl and o.get("hb", 0) == v.get("hb", 0) for o in d):
                continue
            d.append(v)
    out_dishes = []
    for n in sorted(dishes, key=lambda n: (names[n].lower(), n)):
        vs = sorted(dishes[n], key=lambda v: (len(v["slots"]), bool(v.get("single"))))
        out_dishes.append({"id": n, "name": names[n], "variants": vs})
    used = set()
    for t in groups:
        used.update(groups[t])
    for d in out_dishes:
        for v in d["variants"]:
            for s in v["slots"]:
                used.update(s.get("items", []))
    ingredients = {}
    for n in sorted(used):
        row = rows.get(n, {})
        e = {}
        if row.get("HitPointRecover"):
            e["hp"] = int(row["HitPointRecover"])
        kind = EFFECT_KINDS.get(row.get("CureEffectType"))
        if kind and row.get("CureEffectLevel"):
            e["fx"] = kind
            e["pts"] = int(row["CureEffectLevel"])
        ingredients[n] = e
    system = cook.get("SystemData") or {}
    doc = {"version": 1, "source": "Cooking/CookingTable.game__cooking__Table.bgyml, RSDB/Tag + PouchActorInfo, "
                                    "names from Mals/USen ActorMsg/PouchContent.msbt",
           "heartsMul": system.get("LifeRecoverRate", 2.0),
           "groups": {t: {"label": TAGS[t], "items": groups[t]} for t in sorted(groups)},
           "ingredients": ingredients,
           "names": {n: names[n] for n in sorted(used | {d["id"] for d in out_dishes})},
           "dishes": out_dishes,
           "book": [n for n in (book.get("RecipeArray") or []) if n in {d["id"] for d in out_dishes}]}
    log("recipes: %d dishes, %d variants, %d groups, %d ingredients, %d in the recipe book (%d slots and %d dishes "
        "left out: nothing the inventory holds)" % (len(out_dishes), sum(len(d["variants"]) for d in out_dishes),
                                                     len(groups), len(ingredients), len(doc["book"]),
                                                     dropped["slots"], dropped["dishes"]))
    os.makedirs(out_dir, exist_ok=True)
    tmp = os.path.join(out_dir, "recipes.json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=0, ensure_ascii=False)
    os.replace(tmp, os.path.join(out_dir, "recipes.json"))
    return {"dishes": len(out_dishes), "variants": sum(len(d["variants"]) for d in out_dishes),
            "groups": {t: len(v) for t, v in groups.items()}, "ingredients": len(ingredients),
            "book": len(doc["book"])}


def check(out_dir):
    from ..botw import recipes as b
    return b.check(out_dir, set(EFFECT_KINDS.values()))


def size(out_dir):
    import os
    return os.path.getsize(os.path.join(out_dir, __name__.rsplit(".", 1)[-1] + ".json"))
