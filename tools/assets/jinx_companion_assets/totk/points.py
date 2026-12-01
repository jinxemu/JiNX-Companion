"""points.json for totk/1: the markers of Banc/MainField and Banc/MinusField LocationArea, keyed by
the game's Location place name (what the game module sends), with the layer the marker is on."""
import json
import os

from . import places

# Names the game has no text for are left out of the point (the app then shows its own).
BOUNDS = [-6000, -5000, 6000, 5000]


def build(romfs, out_dir, log=print):
    markers, names = places.load(romfs)
    points, seen = [], set()
    for m in markers:
        spec = places.POINT_CATEGORIES.get(m["category"])
        if spec is None:
            continue
        pid = m["id"]
        if pid in seen or not places.SAFE_ID.match(pid):
            continue
        seen.add(pid)
        typ, icon = spec
        points.append({"id": pid, "type": typ, "icon": icon, "name": names.get(pid), "layer": m["layer"],
                       "x": m["x"], "y": m["y"], "z": m["z"], "travel": typ in places.TRAVEL_TYPES})
    order = {t: i for i, t in enumerate(("tower", "shrine", "lightroot", "chasm", "sky_island", "stable", "village", "landmark", "cave", "well"))}
    points.sort(key=lambda p: (places.LAYERS.index(p["layer"]), order.get(p["type"], 99), p["id"]))
    doc = {"version": 1, "source": "Banc/MainField + MinusField LocationArea; LocationMsg/Location.msbt (USen)",
           "bounds": BOUNDS, "points": points}
    os.makedirs(out_dir, exist_ok=True)
    tmp = os.path.join(out_dir, "points.json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=0, ensure_ascii=False)
    os.replace(tmp, os.path.join(out_dir, "points.json"))
    by = {}
    for p in points:
        by[(p["layer"], p["type"])] = by.get((p["layer"], p["type"]), 0) + 1
    log("points: %d (%s)" % (len(points), ", ".join("%s/%s %d" % (k[0], k[1], v) for k, v in sorted(by.items()))))
    return {"points": len(points), "byLayerType": {"%s/%s" % k: v for k, v in sorted(by.items())},
            "unnamed": sum(1 for p in points if not p["name"])}


def check(out_dir):
    try:
        with open(os.path.join(out_dir, "points.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as ex:
        return ["points.json: %s" % ex]
    pts = doc.get("points") if isinstance(doc, dict) else None
    if doc.get("version") != 1 or not isinstance(pts, list) or not pts:
        return ["points.json: no points"]
    probs, ids = [], set()
    for p in pts:
        pid = p.get("id")
        if not isinstance(pid, str) or not places.SAFE_ID.match(pid):
            probs.append("points.json: bad id %r" % (pid,))
        elif pid in ids:
            probs.append("points.json: duplicate id %s" % pid)
        ids.add(pid)
        if p.get("layer") not in places.LAYERS:
            probs.append("points.json: %s has layer %r" % (pid, p.get("layer")))
        for k in ("x", "y", "z"):
            if not isinstance(p.get(k), (int, float)):
                probs.append("points.json: %s has no %s" % (pid, k))
    counts = {}
    for p in pts:
        counts[p.get("type")] = counts.get(p.get("type"), 0) + 1
    for typ, want in (("shrine", 152), ("tower", 15), ("lightroot", 120)):
        if counts.get(typ) != want:
            probs.append("points.json: %d %s points, the game has %d" % (counts.get(typ, 0), typ, want))
    return probs[:50]


def size(out_dir):
    import os
    return os.path.getsize(os.path.join(out_dir, __name__.rsplit(".", 1)[-1] + ".json"))
