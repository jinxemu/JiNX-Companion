"""The game's cooking table, for the Recipes tab: Cooking/CookData.sbyml (in
Pack/Bootup.pack) says which ingredients make which dish, and Actor/
ActorInfo.product.sbyml says which ingredients belong to which group (its
tags) and what each ingredient restores and gives (cureItem* fields).

CookData names everything by CRC32 hash. A dish and an ingredient are hashes
of actor names (the actors in ActorInfo), a group is the hash of a tag name.
The tag names are not in any file: the builder knows the eight it needs
(TAGS) and keeps a group only when the hash of its name matches one of
them and an inventory item carries it.

Each dish has one or more variants (a recipe is a list of slots; a slot is
filled by one ingredient, any of a few named ingredients, or any member of
a group). Names come from the same messages as items.json; a dish or an
ingredient without a display name is left out, as is anything the
inventory cannot hold (no icon in UI/StockItem).
"""
import json
import os
import re
import zlib

from . import items
from ..formats import Byml

TAGS = {"CookFruit": "fruit", "CookMeat": "meat", "CookFish": "fish", "CookPlant": "plant",
        "CookMushroom": "mushroom", "CookInsect": "critter", "CookEnemy": "monster part", "CookOre": "ore"}

# ActorInfo cureItemEffectType -> the botw/1 effect kind (PROTOCOL.md).
EFFECT_KINDS = {
    "AttackUp": "attack_up", "DefenseUp": "defense_up", "ResistCold": "cold_resist", "ResistHot": "heat_resist",
    "ResistElectric": "shock_resist", "Fireproof": "fire_resist", "MovingSpeed": "speed", "Quietness": "stealth",
    "GutsRecover": "stamina", "ExGutsMaxUp": "extra_stamina", "LifeMaxUp": "extra_hearts",
}

SAFE_NAME = re.compile(r"^[A-Za-z0-9_.\-]{1,128}$")
MAX_SLOTS = 5  # a pot holds five


def crc(name):
    return zlib.crc32(name.encode()) & 0xFFFFFFFF


def _as_list(v):
    return v if isinstance(v, list) else [v]


def build(romfs, out_dir, log=print):
    cook = Byml(romfs.read("Cooking/CookData.sbyml")).root
    actors = Byml(romfs.read("Actor/ActorInfo.product.sbyml")).root["Actors"]
    names, _nfiles, _nstock = items.display_names(romfs)
    by_hash = {crc(a["name"]): a for a in actors if isinstance(a.get("name"), str)}
    tag_by_hash = {crc(t): t for t in TAGS}

    # Groups: tag -> the named inventory items that carry it.
    groups = {}
    for a in actors:
        if a.get("name") not in names:
            continue
        for h in (a.get("tags") or {}).values():
            t = tag_by_hash.get(h)
            if t:
                groups.setdefault(t, []).append(a["name"])
    for t in groups:
        groups[t].sort(key=lambda n: (names[n].lower(), n))

    dropped = {"slots": 0, "dishes": 0}

    def slot(actor_hashes, tag_hashes):
        its = sorted({by_hash[h]["name"] for h in actor_hashes if h in by_hash and by_hash[h]["name"] in names},
                     key=lambda n: (names[n].lower(), n))
        gs = [t for t in (tag_by_hash.get(h) for h in tag_hashes) if t in groups]
        if not its and not gs:
            dropped["slots"] += 1
            return None
        s = {}
        if its:
            s["items"] = its
        if gs:
            s["groups"] = sorted(set(gs))
        return s

    def slots_of(r, single):
        if single:  # one ingredient, cooked alone: every name listed is a way to fill that one slot
            return [slot([h for g in r.get("Actors") or [] for h in _as_list(g)],
                         [h for g in r.get("Tags") or [] for h in _as_list(g)])]
        out = []
        for g in r.get("Actors") or []:
            out.append(slot(_as_list(g), []))
        for g in r.get("Tags") or []:
            out.append(slot([], _as_list(g)))
        return out

    dishes = {}
    for sect in ("Recipes", "SingleRecipes"):
        for r in cook.get(sect) or []:
            dish = by_hash.get(r.get("Recipe"))
            if not dish or dish["name"] not in names:
                dropped["dishes"] += 1
                continue
            sl = slots_of(r, sect == "SingleRecipes")
            if not sl or None in sl or len(sl) > MAX_SLOTS:
                continue
            v = {"slots": sl}
            if r.get("HB"):
                v["hb"] = int(r["HB"])
            if sect == "SingleRecipes":
                v["single"] = True
            d = dishes.setdefault(dish["name"], [])
            # A single-ingredient recipe that a normal one already spells out adds nothing.
            if any(o["slots"] == sl and o.get("hb", 0) == v.get("hb", 0) for o in d):
                continue
            d.append(v)
    out_dishes = []
    for n in sorted(dishes, key=lambda n: (names[n].lower(), n)):
        vs = sorted(dishes[n], key=lambda v: (len(v["slots"]), bool(v.get("single"))))
        out_dishes.append({"id": n, "name": names[n], "variants": vs})

    # What each ingredient (an item in a slot or in a group) restores and gives.
    used = set()
    for t in groups:
        used.update(groups[t])
    for d in out_dishes:
        for v in d["variants"]:
            for s in v["slots"]:
                used.update(s.get("items", []))
    ingredients = {}
    for n in sorted(used):
        a = next(x for x in actors if x.get("name") == n)  # few: only the ingredients
        e = {}
        if a.get("cureItemHitPointRecover"):
            e["hp"] = int(a["cureItemHitPointRecover"])
        kind = EFFECT_KINDS.get(a.get("cureItemEffectType"))
        if kind and a.get("cureItemEffectLevel"):
            e["fx"] = kind
            e["pts"] = int(a["cureItemEffectLevel"])
        ingredients[n] = e
    doc = {"version": 1, "source": "Cooking/CookData.sbyml (Pack/Bootup.pack), Actor/ActorInfo.product.sbyml, "
                                    "names from Message/Msg_USen.product.ssarc",
           "heartsMul": cook.get("System", {}).get("LRMR", 2.0),
           "groups": {t: {"label": TAGS[t], "items": groups[t]} for t in sorted(groups)},
           "ingredients": ingredients,
           "names": {n: names[n] for n in sorted(used | {d["id"] for d in out_dishes})},
           "dishes": out_dishes}
    log("recipes: %d dishes, %d variants, %d groups, %d ingredients (%d slots and %d dishes left out: nothing "
        "the inventory holds)" % (len(out_dishes), sum(len(d["variants"]) for d in out_dishes), len(groups),
                                  len(ingredients), dropped["slots"], dropped["dishes"]))
    os.makedirs(out_dir, exist_ok=True)
    tmp = os.path.join(out_dir, "recipes.json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=0, ensure_ascii=False)
    os.replace(tmp, os.path.join(out_dir, "recipes.json"))
    return {"dishes": len(out_dishes), "variants": sum(len(d["variants"]) for d in out_dishes),
            "groups": {t: len(v) for t, v in groups.items()}, "ingredients": len(ingredients)}


def check(out_dir, kinds=None):
    kinds = kinds or set(EFFECT_KINDS.values())
    try:
        with open(os.path.join(out_dir, "recipes.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as ex:
        return ["recipes.json: %s" % ex]
    if not isinstance(doc, dict) or doc.get("version") != 1:
        return ["recipes.json: not version 1"]
    probs = []
    names = doc.get("names") if isinstance(doc.get("names"), dict) else {}
    groups = doc.get("groups") if isinstance(doc.get("groups"), dict) else {}
    ingr = doc.get("ingredients") if isinstance(doc.get("ingredients"), dict) else {}
    dishes = doc.get("dishes")
    if not isinstance(dishes, list) or not dishes:
        return ["recipes.json: no dishes"]

    def ok_name(n):
        return isinstance(n, str) and SAFE_NAME.match(n) is not None

    for k, g in groups.items():
        if not isinstance(g, dict) or not ok_name(k) or not isinstance(g.get("label"), str) \
                or not isinstance(g.get("items"), list) or not g["items"]:
            probs.append("recipes.json: bad group %r" % str(k)[:60])
        else:
            probs.extend("recipes.json: group %s item %r has no name" % (k, n) for n in g["items"] if n not in names)
    for n, v in ingr.items():
        if not ok_name(n) or not isinstance(v, dict) or not all(isinstance(v.get(f, 0), int) for f in ("hp", "pts")) \
                or ("fx" in v and v["fx"] not in kinds):
            probs.append("recipes.json: bad ingredient %r" % str(n)[:60])
    ids = set()
    for d in dishes:
        did = d.get("id") if isinstance(d, dict) else None
        if not ok_name(did) or did in ids or did not in names:
            probs.append("recipes.json: bad or repeated dish %r" % str(did)[:60])
            continue
        ids.add(did)
        vs = d.get("variants")
        if not isinstance(vs, list) or not vs:
            probs.append("recipes.json: %s has no variants" % did)
            continue
        for v in vs:
            sl = v.get("slots") if isinstance(v, dict) else None
            if not isinstance(sl, list) or not 1 <= len(sl) <= MAX_SLOTS:
                probs.append("recipes.json: %s has a variant with %r slots" % (did, len(sl) if isinstance(sl, list) else sl))
                continue
            for s in sl:
                its, gs = (s.get("items") or []), (s.get("groups") or [])
                if not (its or gs) or any(g not in groups for g in gs) or any(i not in names for i in its):
                    probs.append("recipes.json: %s has a slot with nothing to fill it" % did)
    return probs[:50]
