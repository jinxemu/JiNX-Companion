"""Item display names from the player's English (US) message files: the
ActorType/*.msbt files in Message/Msg_USen.product.ssarc label each actor's
name "<ItemName>_Name". Kept for the actors that have an inventory icon
(UI/StockItem/<ItemName>[.NN].sbitemico, .NN = a dye color), so the names
cover the items a botw/1 inventory can hold."""
import json
import os
import re

from .. import msbt
from ..formats import Byml, Sarc

SAFE_NAME = re.compile(r"^[A-Za-z0-9_.\-]{1,128}$")

# What the pause menu's item tile shows besides the picture (Actor/ActorInfo.product.sbyml, per actor):
#  - the count "xN": when the actor has the tag CanStack (the tag hash 0x9b44906f, crc32 of "CanStack"), whatever N is
#    (the tile's code asks exactly that tag before it writes the count into T_ItemNum_00);
#  - the power number: the field the tile code reads by the item's kind, shown with "%d" in T_Num_00 of Pa_Param_00:
#    weapons and bows attackPower, shields weaponCommonGuardPower, armor armorDefenceAddLevel (arrows, materials,
#    food and key items show none);
#  - a bow's burst (the small x2 / x3 / x5 icon): bowLeadShotNum when bowIsLeadShot, else bowRapidFireNum when
#    bowIsRapidFire; the tile draws the icon for 2, 3 and 5 shots.
CAN_STACK = 0x9b44906f
POWER_FIELD = {"WeaponShield": "weaponCommonGuardPower"}     # the other Weapon* profiles: attackPower
ARMOR_FIELD = "armorDefenceAddLevel"
SHOT_ICONS = (2, 3, 5)

# The module's effect kinds -> the game's effect names (StaticMsg/CookEffect.msbt labels, and the
# suffix of the elixir's icon UI/StockItem/Item_Cook_C_17_<Effect>). "hearts" (a dish that only
# restores hearts) has no adjective.
EFFECTS = {
    "extra_hearts": "LifeMaxUp", "heat_resist": "ResistHot", "cold_resist": "ResistCold",
    "shock_resist": "ResistElectric", "fire_resist": "Fireproof", "attack_up": "AttackUp",
    "defense_up": "DefenseUp", "stealth": "Quietness", "speed": "AllSpeed",
    "stamina": "GutsRecover", "extra_stamina": "ExGutsMaxUp",
}
ELIXIR = "Item_Cook_C_17"


def cook_names(romfs):
    """({effect kind: adjective}, {effect kind: {name, icon}}): a cooked dish's shown name is the effect's
    adjective and the dish's own name ("Mighty" + "Mushroom Skewer"); the elixir Item_Cook_C_17 is named the same
    way from its base name ("Hasty" + "Elixir") and has a picture per effect."""
    msgs = Sarc(romfs.read("Message/Msg_USen.product.ssarc"))
    if "StaticMsg/CookEffect.msbt" not in msgs:
        return {}, {}
    eff = msbt.parse(msgs.get("StaticMsg/CookEffect.msbt"))
    results = msbt.parse(msgs.get("ActorType/CookResult.msbt")) if "ActorType/CookResult.msbt" in msgs else {}
    base = results.get(ELIXIR + "_BaseName", "Elixir").strip()
    stock = {n[:-len(".sbitemico")] for n in romfs.listdir("UI/StockItem") if n.endswith(".sbitemico")}
    adjectives, elixirs = {}, {}
    for kind, game in EFFECTS.items():
        adj = eff.get(game + "_Name", "").strip()
        if not adj:
            continue
        adjectives[kind] = adj
        icon = "%s_%s" % (ELIXIR, game)
        if icon in stock:
            elixirs[kind] = {"name": "%s %s" % (adj, base), "icon": "icons/%s.png" % icon}
    return adjectives, elixirs


def display_names(romfs):
    """{internal name: display name} for the actors with an inventory icon, and
    the number of message files read and of stock items."""
    stock = {re.sub(r"\.\d+$", "", n[:-len(".sbitemico")])
             for n in romfs.listdir("UI/StockItem") if n.endswith(".sbitemico")}
    msgs = Sarc(romfs.read("Message/Msg_USen.product.ssarc"))
    names = {}
    files = sorted(n for n in msgs.names() if n.startswith("ActorType/") and n.endswith(".msbt"))
    for f in files:
        for label, text in msbt.parse(msgs.get(f)).items():
            actor = label[:-len("_Name")] if label.endswith("_Name") else None
            if actor in stock and actor not in names and text.strip():
                names[actor] = text.strip()
    return names, len(files), len(stock)


def descriptions(romfs):
    """({actor: description}, {kind: {level: sentence}}, {kind: {level: elixir text}}): the `<ItemName>_Desc` labels of
    the actors with an inventory icon, and the effect sentences of StaticMsg/CookEffect.msbt, which the game puts
    before a cooked dish's own text (`<Effect>_Desc`, `_Desc_02`, `_Desc_03` = level 1, 2, 3) and the elixirs'
    own texts (`<Effect>_MedicineDesc`, the same levels). The wording is the game's, line breaks included."""
    stock = {re.sub(r"\.\d+$", "", n[:-len(".sbitemico")])
             for n in romfs.listdir("UI/StockItem") if n.endswith(".sbitemico")}
    msgs = Sarc(romfs.read("Message/Msg_USen.product.ssarc"))
    desc = {}
    for f in sorted(n for n in msgs.names() if n.startswith("ActorType/") and n.endswith(".msbt")):
        for label, text in msbt.parse(msgs.get(f)).items():
            actor = label[:-len("_Desc")] if label.endswith("_Desc") else None
            if actor in stock and actor not in desc and text.strip():
                desc[actor] = text
    effect, elixir = {}, {}
    if "StaticMsg/CookEffect.msbt" in msgs:
        eff = msbt.parse(msgs.get("StaticMsg/CookEffect.msbt"))
        for kind, game in EFFECTS.items():
            for table, suffix in ((effect, "_Desc"), (elixir, "_MedicineDesc")):
                levels = {}
                for lv, sfx in (("1", ""), ("2", "_02"), ("3", "_03")):
                    t = eff.get(game + suffix + sfx)
                    if t and t.strip():
                        levels[lv] = t
                if levels:
                    table[kind] = levels
    return desc, effect, elixir


def tile_facts(romfs):
    """({actor: power}, {actor: stackable}, {actor: shots}) for the actors with an inventory icon: the base power
    the tile shows (see above; an item the tile shows no power for is left out), whether the tile shows a count,
    and a bow's shots per draw (2, 3 or 5 only)."""
    stock = {re.sub(r"\.\d+$", "", n[:-len(".sbitemico")])
             for n in romfs.listdir("UI/StockItem") if n.endswith(".sbitemico")}
    power, stack, shots = {}, {}, {}
    if not romfs.exists("Actor/ActorInfo.product.sbyml"):
        return power, stack, shots
    for a in Byml(romfs.read("Actor/ActorInfo.product.sbyml")).root["Actors"]:
        name = a.get("name")
        if name not in stock:
            continue
        stack[name] = CAN_STACK in (a.get("tags") or {}).values()
        profile = str(a.get("profile", ""))
        field = ARMOR_FIELD if profile.startswith("Armor") else \
            POWER_FIELD.get(profile, "attackPower") if profile.startswith("Weapon") else None
        if field and isinstance(a.get(field), int) and not isinstance(a.get(field), bool):
            power[name] = a[field]
        if profile == "WeaponBow":
            n = a.get("bowLeadShotNum") if a.get("bowIsLeadShot") else a.get("bowRapidFireNum") if a.get("bowIsRapidFire") else 1
            if n in SHOT_ICONS:
                shots[name] = n
    return power, stack, shots


def build(romfs, out_dir, log=print):
    names, nfiles, nstock = display_names(romfs)
    log("items: %d message files, %d of %d stock items named" % (nfiles, len(names), nstock))
    adjectives, elixirs = cook_names(romfs)
    doc = {"version": 1, "source": "Message/Msg_USen.product.ssarc ActorType/*.msbt <ItemName>_Name (USen)",
           "names": dict(sorted(names.items())), "dishNames": adjectives, "elixirs": elixirs}
    desc, effect, elixir_desc = descriptions(romfs)
    doc.update({"desc": dict(sorted(desc.items())), "effectDesc": effect, "elixirDesc": elixir_desc})
    power, stack, shots = tile_facts(romfs)
    doc.update({"power": dict(sorted(power.items())), "stack": dict(sorted(stack.items())), "shots": dict(sorted(shots.items()))})
    doc["source"] += "; Actor/ActorInfo.product.sbyml (power, stack = tag CanStack, shots)"
    log("items: %d powers, %d of %d stackable, %d bows with a burst" % (len(power), sum(stack.values()), len(stack), len(shots)))
    os.makedirs(out_dir, exist_ok=True)
    tmp = os.path.join(out_dir, "items.json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=0, ensure_ascii=False)
    os.replace(tmp, os.path.join(out_dir, "items.json"))
    return {"named": len(names), "stockItems": nstock, "unnamed": nstock - len(names), "powers": len(power),
            "stackable": sum(stack.values())}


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
    for k, v in names.items():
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
    icons = os.path.isdir(os.path.join(out_dir, "icons"))
    for kind, e in (doc.get("elixirs") or {}).items():
        if not isinstance(e, dict) or not isinstance(e.get("name"), str) or not re.match(r"^icons/[A-Za-z0-9_.\-]+\.png$", str(e.get("icon"))) \
                or (icons and not os.path.isfile(os.path.join(out_dir, *e["icon"].split("/")))):
            probs.append("items.json: elixir %s has no name or icon" % kind)
    return probs
