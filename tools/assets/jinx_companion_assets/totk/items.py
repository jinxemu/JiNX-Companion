"""Item facts from the player's English (US) messages and the pouch table, in the shape of BotW's items.json
(the app reads both the same way):

- names: ActorMsg/PouchContent.msbt in Mals/USen.Product.*.sarc.zs labels each pouch actor "<ItemName>_Name" (and
  a fused weapon's "<ItemName>_BaseName", e.g. "Sword"). Kept for the actors the pouch can hold
  (RSDB/PouchActorInfo) and for those with an icon (UI/Tex/Icon), so the names cover what a totk/1 inventory sends.
- desc: the same file's "<ItemName>_Caption" (the game's description; plain text, the game's line breaks; its
  control tags carry no pictures: PouchContent and CookEffect hold none, so there are no inline icons to keep).
- dishNames / elixirs / effectDesc / elixirDesc: StaticMsg/CookEffect.msbt. A cooked dish is named by its
  effect's adjective ("<Effect>_Name", "Mighty ") and its own name; the elixir (Item_Cook_C_17) the same way from its
  name, with the bottle picture UI/Tex/Icon/Item_Cook_C_17_<Effect>. The effect sentences are "<Effect>_Desc",
  "_Desc_02", "_Desc_03" (low, mid, high; an effect with two levels has low and high only) and for elixirs
  "<Effect>_MedicineDesc" with the same suffixes.
- power: RSDB/PouchActorInfo EquipmentPerformance of the weapons, bows, shields and armor: the number the
  tile shows (a weapon's BaseAttack, a bow's, a shield's GuardPower, an armor's BaseDefense; each armor upgrade
  level is its own actor with its own value, so the level is in it). It is the base value: the part fused to a
  weapon is added by the app from the modifier the module sends.
- stack: PouchStockable (the tile writes a count for every stackable item, also "x1"). A cooked dish or elixir
  is left out (the table says it is not stockable, but the game stacks identical meals: the app then shows
  a count above 1, as before).
- shots: a bow's BowShotNum when it is 2, 3 or 5 (the small burst icon)."""
import json
import os
import re

from .. import msbt
from ..formats import Byml

SAFE_NAME = re.compile(r"^[A-Za-z0-9_.\-]{1,128}$")

POWER_CATEGORY = ("Weapon", "Bow", "Shield", "Armor")
SHOT_ICONS = (2, 3, 5)
ELIXIR = "Item_Cook_C_17"


def game_effects():
    """{the module's effect kind: the game's effect name} (CureEffectType, which is also the label prefix of
    CookEffect.msbt except for LifeRepair)."""
    from .recipes import EFFECT_KINDS
    out = {kind: game for game, kind in EFFECT_KINDS.items()}
    out["life_repair"] = "HeartRepair"    # CureEffectType LifeRepair, but the messages say HeartRepair
    return out


def pouch_rows(romfs):
    return {r["__RowId"]: r for r in Byml(romfs.read("RSDB/PouchActorInfo.Product.143.rstbl.byml")).root
            if isinstance(r.get("__RowId"), str)}


def icon_names(romfs):
    return {n[:-len(".bntx.zs")] for n in romfs.listdir("UI/Tex/Icon") if n.endswith(".bntx.zs")}


def display_names(romfs):
    """({actor: name}, {actor: base name}, rows, icons)."""
    rows = pouch_rows(romfs)
    icons = icon_names(romfs)
    keep = set(rows) | icons
    labels = msbt.parse(romfs.pack("Mals/USen.Product.142.sarc").get("ActorMsg/PouchContent.msbt"))
    names, bases = {}, {}
    for label, text in labels.items():
        text = text.strip()
        if not text:
            continue
        if label.endswith("_BaseName"):
            a = label[:-len("_BaseName")]
            if a in keep:
                bases[a] = text
        elif label.endswith("_Name"):
            a = label[:-len("_Name")]
            if a in keep:
                names[a] = text
    return names, bases, rows, icons


def cook_texts(romfs):
    """(adjectives, elixirs, effect sentences, elixir sentences) from StaticMsg/CookEffect.msbt, keyed by the
    module's effect kind (see the module doc)."""
    pack = romfs.pack("Mals/USen.Product.142.sarc")
    if "StaticMsg/CookEffect.msbt" not in pack:
        return {}, {}, {}, {}
    eff = msbt.parse(pack.get("StaticMsg/CookEffect.msbt"))
    base = names_of(romfs, {ELIXIR}).get(ELIXIR, "Elixir")
    icons = icon_names(romfs)
    adjectives, elixirs, effect, elixir = {}, {}, {}, {}
    for kind, game in game_effects().items():
        adj = eff.get(game + "_Name", "").strip()
        if adj:
            adjectives[kind] = adj
            icon = "%s_%s" % (ELIXIR, game)
            if icon in icons:
                elixirs[kind] = {"name": "%s %s" % (adj, base), "icon": "icons/%s.png" % icon}
        for table, suffix in ((effect, "_Desc"), (elixir, "_MedicineDesc")):
            levels = {}
            for lv, sfx in (("1", ""), ("2", "_02"), ("3", "_03")):
                t = eff.get(game + suffix + sfx)
                if t and t.strip():
                    levels[lv] = t
            if levels:
                table[kind] = levels
    return adjectives, elixirs, effect, elixir


def names_of(romfs, wanted):
    labels = msbt.parse(romfs.pack("Mals/USen.Product.142.sarc").get("ActorMsg/PouchContent.msbt"))
    return {a: labels[a + "_Name"].strip() for a in wanted if labels.get(a + "_Name", "").strip()}


def descriptions(romfs, keep):
    """{actor: description}: the "<ItemName>_Caption" labels of the actors in `keep`."""
    labels = msbt.parse(romfs.pack("Mals/USen.Product.142.sarc").get("ActorMsg/PouchContent.msbt"))
    out = {}
    for label, text in labels.items():
        if label.endswith("_Caption") and text.strip() and label[:-len("_Caption")] in keep:
            out[label[:-len("_Caption")]] = text
    return out


def tile_facts(rows):
    """({actor: power}, {actor: stackable}, {actor: shots}) from the PouchActorInfo rows (see the module doc)."""
    power, stack, shots = {}, {}, {}
    for a, r in rows.items():
        cat = r.get("PouchCategory")
        v = r.get("EquipmentPerformance")
        if cat in POWER_CATEGORY and isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 9999:
            power[a] = v
        if a.startswith("Item_Cook_"):
            continue
        if cat in POWER_CATEGORY or "PouchStockable" in r:
            stack[a] = bool(r.get("PouchStockable"))
        n = r.get("BowShotNum")
        if cat == "Bow" and n in SHOT_ICONS:
            shots[a] = n
    return power, stack, shots


def build(romfs, out_dir, log=print):
    names, bases, rows, icons = display_names(romfs)
    log("items: %d named of %d pouch actors and %d icons (%d base names)" % (len(names), len(rows), len(icons), len(bases)))
    doc = {"version": 1, "source": "Mals/USen.Product.*.sarc.zs ActorMsg/PouchContent.msbt <ItemName>_Name (USen)",
           "names": dict(sorted(names.items())), "baseNames": dict(sorted(bases.items()))}
    adjectives, elixirs, effect, elixir_desc = cook_texts(romfs)
    doc.update({"dishNames": adjectives, "elixirs": elixirs})
    desc = descriptions(romfs, set(rows) | icons)
    doc.update({"desc": dict(sorted(desc.items())), "effectDesc": effect, "elixirDesc": elixir_desc})
    power, stack, shots = tile_facts(rows)
    doc.update({"power": dict(sorted(power.items())), "stack": dict(sorted(stack.items())), "shots": dict(sorted(shots.items()))})
    doc["source"] += "; <ItemName>_Caption, StaticMsg/CookEffect.msbt; RSDB/PouchActorInfo (EquipmentPerformance = power, PouchStockable = stack, BowShotNum = shots)"
    log("items: %d descriptions, %d powers, %d of %d stackable, %d bows with a burst, %d dish words, %d elixirs" % (
        len(desc), len(power), sum(stack.values()), len(stack), len(shots), len(adjectives), len(elixirs)))
    os.makedirs(out_dir, exist_ok=True)
    tmp = os.path.join(out_dir, "items.json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=0, ensure_ascii=False)
    os.replace(tmp, os.path.join(out_dir, "items.json"))
    return {"named": len(names), "pouchActors": len(rows), "icons": len(icons), "baseNames": len(bases),
            "descriptions": len(desc), "powers": len(power), "stackable": sum(stack.values()),
            "pouchWithoutName": sum(1 for r in rows if r not in names)}


def check(out_dir):
    try:
        with open(os.path.join(out_dir, "items.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as ex:
        return ["items.json: %s" % ex]
    names = doc.get("names") if isinstance(doc, dict) else None
    if doc.get("version") != 1 or not isinstance(names, dict) or not names:
        return ["items.json: no names"]
    probs = []
    for k, v in list(names.items()) + list((doc.get("baseNames") or {}).items()):
        if not SAFE_NAME.match(k) or not isinstance(v, str) or not v or len(v) > 200 \
                or any(ord(c) < 32 for c in v):
            probs.append("items.json: bad entry %r" % k[:80])
    for k, v in (doc.get("power") or {}).items():
        if not SAFE_NAME.match(k) or not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 9999:
            probs.append("items.json: bad power %r" % k[:80])
    for k, v in (doc.get("stack") or {}).items():
        if not SAFE_NAME.match(k) or not isinstance(v, bool):
            probs.append("items.json: bad stack %r" % k[:80])
    for k, v in (doc.get("shots") or {}).items():
        if not SAFE_NAME.match(k) or v not in SHOT_ICONS:
            probs.append("items.json: bad shots %r" % k[:80])
    for k, v in (doc.get("desc") or {}).items():
        if not SAFE_NAME.match(k) or not isinstance(v, str) or not v.strip() or len(v) > 800 \
                or any(ord(c) < 32 and c != "\n" for c in v):
            probs.append("items.json: bad desc %r" % k[:80])
    for kind, e in (doc.get("elixirs") or {}).items():
        if not isinstance(e, dict) or not isinstance(e.get("name"), str) or not re.match(r"^icons/[A-Za-z0-9_.\-]+\.png$", str(e.get("icon"))):
            probs.append("items.json: elixir %s has no name or icon" % kind)
    return probs


def size(out_dir):
    import os
    return os.path.getsize(os.path.join(out_dir, __name__.rsplit(".", 1)[-1] + ".json"))
