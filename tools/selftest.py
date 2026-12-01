#!/usr/bin/env python3
"""End-to-end check without a game: starts the mock companion and the app's
service, connects to the service as the app does (WebSocket + token), and
runs commands through the whole chain.

  python3 tools/selftest.py

The Recipes tab's logic (app/Cooking.js, no Qt in it) runs under node
(tools/cooking_harness.js), on the stand-in's real state; without node those
checks are skipped. Standard library only.
"""
import asyncio
import base64
import contextlib
import importlib.util
import io
import json
import math
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class WS:
    def __init__(self, port, token, origin=None):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=10)
        key = base64.b64encode(os.urandom(16)).decode()
        extra = f"Origin: {origin}\r\n" if origin else ""
        self.s.sendall((f"GET /ws?token={token} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n"
                        f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n{extra}\r\n").encode())
        self.buf = b""
        while b"\r\n\r\n" not in self.buf:
            d = self.s.recv(4096)
            if not d:
                break
            self.buf += d
        head, _, self.buf = self.buf.partition(b"\r\n\r\n")
        self.status = int(head.split(b" ")[1]) if head else 0

    def _need(self, n):
        while len(self.buf) < n:
            d = self.s.recv(65536)
            if not d:
                raise EOFError
            self.buf += d
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def recv(self):
        h = self._need(2)
        n = h[1] & 0x7F
        if n == 126:
            n = struct.unpack(">H", self._need(2))[0]
        elif n == 127:
            n = struct.unpack(">Q", self._need(8))[0]
        return json.loads(self._need(n))

    def send(self, obj):
        p = json.dumps(obj).encode()
        mask = os.urandom(4)
        n = len(p)
        head = struct.pack(">BB", 0x81, 0x80 | n) if n < 126 else struct.pack(">BBH", 0x81, 0x80 | 126, n)
        self.s.sendall(head + mask + bytes(b ^ mask[i & 3] for i, b in enumerate(p)))

    def until(self, pred, timeout=10):
        end = time.time() + timeout
        while time.time() < end:
            m = self.recv()
            if pred(m):
                return m
        raise TimeoutError


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# A made-up points.json (docs/ASSETS.md shape; no game data): two good points,
# a place-less medallion, and entries the service must leave out.
SYN_POINTS = {"version": 1, "bounds": [-100, -100, 100, 100], "points": [
    {"id": "SynTower01", "type": "tower", "name": "Synthetic Tower", "x": 10.5, "y": 1, "z": -20, "travel": True},
    {"id": "SynShrine02", "type": "shrine", "name": "Synthetic Shrine", "x": -30, "y": 2, "z": 40, "travel": True},
    {"id": "SynMedallion", "type": "travel_medallion", "name": None, "x": None, "y": None, "z": None, "travel": True},
    {"id": "bad id", "type": "tower", "name": "Spaces", "x": 0, "y": 0, "z": 0, "travel": True},
    {"id": "SynBogus", "type": "castle", "name": "Bad type", "x": 0, "y": 0, "z": 0, "travel": True},
    {"id": "SynBadX", "type": "tower", "name": "Bad x", "x": "1", "y": 0, "z": 0, "travel": True},
    {"id": "SynTower01", "type": "tower", "name": "Repeat", "x": 0, "y": 0, "z": 0, "travel": True},
]}


def gd(data, game="botw-1"):
    """A game's folder in a data folder (service.py: dataDir/<game>/), made if it is not there."""
    path = os.path.join(data, game)
    os.makedirs(path, exist_ok=True)
    return path


def write_points(data, obj, bump=0):
    path = os.path.join(gd(data), "points.json")
    with open(path, "w") as fh:
        fh.write(obj if isinstance(obj, str) else json.dumps(obj))
    t = time.time() + bump
    os.utime(path, (t, t))


def merge_unit(check):
    """service.py's merge, called directly."""
    data = tempfile.mkdtemp(prefix="jinx-companion-pts-")
    os.environ["BARRY_APP_DATA"] = data
    spec = importlib.util.spec_from_file_location("jinx_companion_service", os.path.join(ROOT, "app", "service.py"))
    svc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(svc)
    P = svc.StaticPoints()
    svc.POINTS = P

    def state(points, extra=None):
        m = {"bounds": [-6000, -5000, 6000, 5000], "points": points, "pins": []}
        return json.dumps({"v": 1, "type": "state", "seq": 1, "full": True, "payload": dict({"map": m}, **(extra or {}))}).encode()

    def run(line):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            got = svc.merge_line(line)
        return got, out.getvalue()

    live = [{"id": "SynTower01", "unlocked": True, "travel": True},
            {"id": "pt:extra", "type": "landmark", "name": "Extra", "x": 1, "y": 0, "z": 2, "unlocked": True, "travel": False},
            {"id": "pt:flagonly", "unlocked": True, "travel": True},
            {"id": "SynMedallion", "unlocked": True, "travel": True, "x": 5, "y": 6, "z": 7}]
    line = state(live)
    check("merge: no points.json -> state unchanged", run(line)[0] == line)
    write_points(data, SYN_POINTS)
    got, logged = run(line)
    pts = {p["id"]: p for p in json.loads(got)["payload"]["map"]["points"]}
    t = pts.get("SynTower01", {})
    check("merge: static name + place, live flags", t.get("name") == "Synthetic Tower" and t.get("x") == 10.5
          and t.get("z") == -20 and t.get("unlocked") is True and t.get("travel") is True)
    sh = pts.get("SynShrine02", {})
    check("merge: point the game didn't send -> not unlocked, no travel",
          sh.get("name") == "Synthetic Shrine" and sh.get("unlocked") is False and sh.get("travel") is False)
    check("merge: unknown point with a place kept", pts.get("pt:extra", {}).get("name") == "Extra")
    check("merge: unknown flag-only point dropped", "pt:flagonly" not in pts)
    check("merge: place from the game when points.json has none", pts.get("SynMedallion", {}).get("x") == 5
          and pts["SynMedallion"].get("name") == "")
    check("merge: bad points.json entries left out, first of a repeated id kept",
          set(pts) == {"SynTower01", "SynShrine02", "SynMedallion", "pt:extra"})
    check("merge: static order first", list(pts)[:3] == ["SynTower01", "SynShrine02", "SynMedallion"])
    _, logged2 = run(line)
    check("merge: dropped point logged once", logged.count("pt:flagonly") == 1 and "pt:flagonly" not in logged2)
    got, _ = run(state([{"id": "SynTower01", "unlocked": True, "travel": True}]))
    pts = {p["id"]: p for p in json.loads(got)["payload"]["map"]["points"]}
    check("merge: place-less static point not sent back (nowhere to draw)", "SynMedallion" not in pts)
    nomap = json.dumps({"v": 1, "type": "state", "seq": 2, "full": False, "payload": {"player": {"x": 1, "z": 2}}}).encode()
    check("merge: state without a map section unchanged", run(nomap)[0] == nomap)
    ev = json.dumps({"v": 1, "type": "event", "kind": "map", "points": []}).encode()
    check("merge: other messages unchanged", run(ev)[0] == ev)
    renamed = json.loads(json.dumps(SYN_POINTS))
    renamed["points"][0]["name"] = "Renamed Tower"
    write_points(data, renamed, bump=5)
    got, _ = run(line)
    check("merge: points.json reloaded when it changes",
          json.loads(got)["payload"]["map"]["points"][0]["name"] == "Renamed Tower")
    # Item display names from items.json.
    inv = {"inventory": {"categories": [{"id": "weapons", "items": [
        {"key": "item:Syn_Sword_001|m:atk+10|n:1", "count": 1},
        {"key": "item:Syn_Sword_001|n:2", "name": "Game's Own Name", "count": 1},
        {"key": "Syn_Fruit_A", "name": "", "count": 3},
        {"key": "item:Syn_Unknown|n:1", "count": 1}]}],
        "held": [{"item": "item:Syn_Fruit_A|n:1", "count": 2}]}}
    iline = json.dumps({"v": 1, "type": "state", "seq": 3, "full": False, "payload": inv}).encode()
    check("names: no items.json -> state unchanged", run(iline)[0] == iline)
    with open(os.path.join(gd(data), "items.json"), "w") as fh:
        json.dump({"version": 1, "names": {"Syn_Sword_001": "Synthetic Sword", "Syn_Fruit_A": "Synthetic Fruit",
                                           "bad name!": "x", "Syn_Ctrl": "a\nb"}}, fh)
    got = json.loads(run(iline)[0])["payload"]["inventory"]
    its = got["categories"][0]["items"]
    check("names: filled in by internal name", its[0].get("name") == "Synthetic Sword" and its[2]["name"] == "Synthetic Fruit")
    check("names: the game's name wins", its[1]["name"] == "Game's Own Name")
    check("names: unknown item left without a name", "name" not in its[3])
    check("names: held items too", got["held"][0].get("name") == "Synthetic Fruit")
    both = json.loads(run(state([{"id": "SynTower01", "unlocked": True}], inv))[0])["payload"]
    check("names + points in one state", both["inventory"]["categories"][0]["items"][0].get("name") == "Synthetic Sword"
          and both["map"]["points"][0]["name"] == "Renamed Tower")
    check("names: bad items.json entries left out", svc.load_item_names(os.path.join(gd(data), "items.json"))
          == {"Syn_Sword_001": "Synthetic Sword", "Syn_Fruit_A": "Synthetic Fruit"})
    # A fused part comes by its internal name (totk/1): shown by its display name, else left out.
    fz = {"inventory": {"categories": [{"id": "weapons", "items": [
        {"key": "item:Syn_Sword_001|n:1", "count": 1, "fused": {"name": "Syn_Fruit_A"}},
        {"key": "item:Syn_Sword_001|n:2", "count": 1, "fused": {"name": "Syn_Missing"}},
        {"key": "item:Syn_Sword_001|n:3", "count": 1}]}], "held": []}}
    fline = json.dumps({"v": 1, "type": "state", "seq": 4, "full": False, "payload": fz}).encode()
    its = json.loads(run(fline)[0])["payload"]["inventory"]["categories"][0]["items"]
    check("fused: the internal name becomes the display name", its[0]["fused"] == {"name": "Synthetic Fruit"})
    check("fused: a part with no display name is hidden", "fused" not in its[1] and "fused" not in its[2])
    live_c = [{"id": "SynTower01", "unlocked": True, "travel": True, "discovered": True, "cleared": True}]
    check("merge: cleared is carried like discovered",
          json.loads(run(state(live_c))[0])["payload"]["map"]["points"][0].get("cleared") is True)
    os.remove(os.path.join(gd(data), "items.json"))
    its = json.loads(run(fline)[0])["payload"]["inventory"]["categories"][0]["items"]
    check("fused: with no items.json the part is hidden (an internal name is not shown)", all("fused" not in i for i in its)
          and run(iline)[0] == iline)
    # Cooked dishes: the effect's adjective + the dish's name; an elixir named and drawn for its effect.
    cook = {"inventory": {"categories": [{"id": "food", "items": [
        {"key": "item:Syn_Cook_A|n:1", "category": "food", "count": 1, "effect": {"kind": "attack_up", "hearts": 8}},
        {"key": "item:Syn_Cook_A|n:2", "category": "food", "count": 1, "effect": {"kind": "hearts", "hearts": 8}},
        {"key": "item:Syn_Cook_A|n:3", "category": "food", "count": 1},
        {"key": "item:Syn_Cook_A|n:4", "category": "food", "name": "Module Name", "count": 1, "effect": {"kind": "attack_up"}},
        {"key": "item:Item_Cook_C_17|n:1", "category": "food", "count": 1, "effect": {"kind": "speed"}},
        {"key": "item:Item_Cook_C_17|n:2", "category": "food", "count": 1, "effect": {"kind": "stealth"}},
        {"key": "item:Item_Cook_C_17|n:3", "category": "food", "count": 1}]},
        {"id": "materials", "items": [
        {"key": "item:Syn_Pepper|n:1", "category": "materials", "count": 1, "effect": {"kind": "cold_resist", "hearts": 0}}]}],
        "held": []}}
    cline = json.dumps({"v": 1, "type": "state", "seq": 5, "full": False, "payload": cook}).encode()
    with open(os.path.join(gd(data), "items.json"), "w") as fh:
        json.dump({"version": 1, "names": {"Syn_Cook_A": "Mushroom Skewer", "Item_Cook_C_17": "Elixir", "Syn_Pepper": "Spicy Pepper"},
                   "dishNames": {"attack_up": "Mighty", "speed": "Hasty", "cold_resist": "Spicy", "bogus": "No"},
                   "elixirs": {"speed": {"name": "Hasty Elixir", "icon": "icons/Item_Cook_C_17_AllSpeed.png"},
                               "bad": {"name": "x", "icon": "icons/x.png"}, "stealth": {"name": "Sneaky Elixir", "icon": "../x.png"}}}, fh)
    ci = json.loads(run(cline)[0])["payload"]["inventory"]["categories"]
    f = ci[0]["items"]
    check("cooked: a dish with an effect is the adjective and its name", f[0]["name"] == "Mighty Mushroom Skewer")
    check("cooked: hearts only, no effect, or the module's own name: unchanged", f[1]["name"] == "Mushroom Skewer"
          and f[2]["name"] == "Mushroom Skewer" and f[3]["name"] == "Module Name")
    check("cooked: an elixir is named for its effect and has that bottle", f[4]["name"] == "Hasty Elixir"
          and f[4]["icon"] == "Item_Cook_C_17_AllSpeed")
    check("cooked: an elixir with no entry for its effect, or no effect, keeps its plain name and icon",
          f[5]["name"] == "Elixir" and "icon" not in f[5] and f[6]["name"] == "Elixir" and "icon" not in f[6])
    check("cooked: a raw material is never renamed", ci[1]["items"][0]["name"] == "Spicy Pepper")
    # The game's texts: a dish is its effect's sentence then its own, an elixir its own for the effect.
    with open(os.path.join(gd(data), "items.json"), "w") as fh:
        json.dump({"version": 1, "names": {"Syn_Cook_A": "Skewer", "Item_Cook_C_17": "Elixir"},
                   "desc": {"Syn_Cook_A": "A tasty skewer.", "Syn_Fruit": "A fruit.\x01"},
                   "effectDesc": {"attack_up": {"1": "Grants low attack.\n", "2": "Grants mid attack.\n"}},
                   "elixirDesc": {"speed": {"1": "Hasty one.", "3": "Hasty three."}}}, fh)
    cook2 = {"inventory": {"categories": [{"id": "food", "items": [
        {"key": "item:Syn_Cook_A|n:1", "category": "food", "count": 1, "effect": {"kind": "attack_up", "level": 3}},
        {"key": "item:Syn_Cook_A|n:2", "category": "food", "count": 1, "effect": {"kind": "attack_up", "level": 1}},
        {"key": "item:Syn_Cook_A|n:3", "category": "food", "count": 1, "effect": {"kind": "hearts", "hearts": 4}},
        {"key": "item:Item_Cook_C_17|n:1", "category": "food", "count": 1, "effect": {"kind": "speed", "level": 2}},
        {"key": "item:Item_Cook_C_17|n:2", "category": "food", "count": 1, "effect": {"kind": "speed", "level": 3}},
        {"key": "item:Syn_Cook_A|n:4", "category": "food", "desc": "Module text", "count": 1}]},
        {"id": "materials", "items": [{"key": "item:Syn_Fruit|n:1", "category": "materials", "count": 1}]}], "held": []}}
    dl = json.dumps({"v": 1, "type": "state", "seq": 6, "full": False, "payload": cook2}).encode()
    dd = json.loads(run(dl)[0])["payload"]["inventory"]["categories"]
    f = [i.get("desc") for i in dd[0]["items"]]
    check("desc: a dish is its effect's sentence for the level (else the highest below) and then its own text",
          f[0] == "Grants mid attack.\nA tasty skewer." and f[1] == "Grants low attack.\nA tasty skewer.")
    check("desc: a hearts-only dish has its own text only, an elixir the text for its effect and level",
          f[2] == "A tasty skewer." and f[3] == "Hasty one." and f[4] == "Hasty three.")
    check("desc: the module's text stands, a text with control characters is left out",
          f[5] == "Module text" and "desc" not in dd[1]["items"][0])
    check("tile: a layout keeps numbers, true/false, colors and short words, and drops long text and odd keys",
          svc.layout_numbers({"pill": {"size": [40, 28]}, "color": "#fffcc6", "italic": False, "align": "center",
                              "note": "A long sentence, with spaces.", "bad key!": 1})
          == {"pill": {"size": [40, 28]}, "color": "#fffcc6", "italic": False, "align": "center"})
    # The tile facts: base power, whether the tile shows a count, a bow's burst; what the module sends stands.
    with open(os.path.join(gd(data), "items.json"), "w") as fh:
        json.dump({"version": 1, "names": {"Syn_Sword": "Sword", "Syn_Apple": "Apple", "Syn_Bow": "Bow", "Syn_Dish": "Dish"},
                   "power": {"Syn_Sword": 7, "Syn_Bow": 12, "Bad": True, "Big": 99999},
                   "stack": {"Syn_Apple": True, "Syn_Dish": False, "Syn_Sword": False, "Bad": 1},
                   "shots": {"Syn_Bow": 3, "Other": 4}}, fh)
    tile = {"inventory": {"categories": [
        {"id": "weapons", "items": [{"key": "item:Syn_Sword|n:1", "category": "weapons", "count": 1},
                                    {"key": "item:Syn_Sword|n:2", "category": "weapons", "count": 1, "power": 40}]},
        {"id": "bows", "items": [{"key": "item:Syn_Bow|n:1", "category": "bows", "count": 1}]},
        {"id": "food", "items": [{"key": "item:Syn_Apple|n:1", "category": "food", "count": 1},
                                 {"key": "item:Syn_Dish|n:1", "category": "food", "count": 1},
                                 {"key": "item:Syn_Apple|n:2", "category": "food", "count": 2, "stack": False},
                                 {"key": "item:Unknown|n:1", "category": "food", "count": 1}]}], "held": []}}
    tl = json.dumps({"v": 1, "type": "state", "seq": 7, "full": False, "payload": tile}).encode()
    tc = json.loads(run(tl)[0])["payload"]["inventory"]["categories"]
    check("tile: the base power comes from items.json, the module's own power stands",
          tc[0]["items"][0].get("power") == 7 and tc[0]["items"][1].get("power") == 40 and tc[1]["items"][0].get("power") == 12)
    check("tile: stack is true for a stackable item and false for the others, a value the module sends stands, an unknown item has none",
          tc[2]["items"][0].get("stack") is True and tc[2]["items"][1].get("stack") is False and tc[2]["items"][2].get("stack") is False
          and "stack" not in tc[2]["items"][3] and tc[0]["items"][0].get("stack") is False)
    check("tile: a bow's burst; bad entries (a bool or huge power, a 4-shot burst, a number as stack) are left out",
          tc[1]["items"][0].get("shots") == 3 and svc.load_tile_facts(os.path.join(gd(data), "items.json"))
          == ({"Syn_Sword": 7, "Syn_Bow": 12}, {"Syn_Apple": True, "Syn_Dish": False, "Syn_Sword": False}, {"Syn_Bow": 3}))
    os.remove(os.path.join(gd(data), "items.json"))
    write_points(data, '{"version": 1, "points": [', bump=10)
    check("merge: broken points.json -> state unchanged", run(line)[0] == line)
    write_points(data, {"version": 2, "points": SYN_POINTS["points"]}, bump=15)
    check("merge: unknown points.json version -> state unchanged", run(line)[0] == line)


def merge_e2e(check):
    """The stand-in in flag-only mode through the service: names and places
    come from points.json."""
    data = tempfile.mkdtemp(prefix="jinx-companion-e2e-")
    write_points(data, SYN_POINTS)
    sock = os.path.join(data, "companion.sock")
    port, token = free_port(), "test-token"
    env = dict(os.environ, BARRY_SERVICE_PORT=str(port), BARRY_SERVICE_TOKEN=token,
               BARRY_APP_DATA=data, COMPANION_SOCKET=sock)
    mock = subprocess.Popen([sys.executable, os.path.join(ROOT, "tools", "fake_botw.py"), "--socket", sock,
                             "--fight-every", "0", "--flag-only"], env=env, stdout=subprocess.DEVNULL)
    svc = subprocess.Popen([sys.executable, os.path.join(ROOT, "app", "service.py")], env=env,
                           stdout=subprocess.DEVNULL)
    try:
        time.sleep(0.8)
        ws = WS(port, token)
        st = ws.until(lambda m: m["type"] == "state" and m["full"])
        pts = {p["id"]: p for p in st["payload"]["map"]["points"]}
        check("flag-only stand-in: points named and placed from points.json",
              set(pts) == {"SynTower01", "SynShrine02"} and pts["SynTower01"]["name"] == "Synthetic Tower"
              and pts["SynShrine02"]["x"] == -30 and all(isinstance(p["unlocked"], bool) for p in pts.values()))
        open_ = next((p for p in pts.values() if p["unlocked"] and p["travel"]), None)
        if open_:
            ws.send({"v": 1, "type": "command", "id": "t1", "basedOn": st["seq"], "action": "travel",
                     "args": {"point": open_["id"]}})
            r = ws.until(lambda m: m["type"] == "result" and m["id"] == "t1")
            check("flag-only stand-in: travel to a merged point", r["status"] == "done")
    finally:
        mock.terminate()
        svc.terminate()


# ---------------------------------------------------------------- recipes

# A made-up recipes.json (docs/ASSETS.md shape) over the stand-in's own items
# (their key "mock:apple#1" names the item "apple"), plus entries the service
# must leave out.
SYN_RECIPES = {
    "version": 1, "heartsMul": 2.0,
    "names": {"apple": "Apple", "pepper": "Spicy Pepper", "mushroom": "Field Mushroom", "egg": "Bird Egg",
              "salt": "Rock Salt", "wood": "Wood Bundle", "ghost": "Ghost Herb", "ghost-b": "Ghost Moss", "rock-hard": "Rock-Hard Food",
              "key-glider": "Glider", "d-mash": "Apple Mash", "d-plate": "Egg Salt Plate", "d-soup": "Ghost Soup",
              "d-feast": "Mushroom Egg", "d-rock": "Rock Surprise", "d-eggs": "Five Eggs", "d-mixed": "Mixed Hand",
              "d-glider": "Glider Stew", "d-bad": "Broken Dish"},
    "groups": {"CookFruit": {"label": "fruit", "items": ["apple", "pepper"]},
               "CookMush": {"label": "mushroom", "items": ["mushroom"]}},
    "ingredients": {"apple": {"hp": 2}, "pepper": {"hp": 2, "fx": "cold_resist", "pts": 1}, "mushroom": {"hp": 4},
                    "egg": {"hp": 4}, "salt": {}, "ghost": {"hp": 2, "fx": "stealth", "pts": 2}, "ghost-b": {"hp": 2}},
    "dishes": [
        {"id": "d-mash", "name": "Apple Mash", "variants": [{"slots": [{"groups": ["CookFruit"]}] * 2}]},
        {"id": "d-plate", "name": "Egg Salt Plate", "variants": [
            {"slots": [{"items": ["egg"]}, {"items": ["salt"]}, {"items": ["ghost"]}], "hb": 4}]},
        {"id": "d-soup", "name": "Ghost Soup", "variants": [{"slots": [{"items": ["ghost", "ghost-b"]}]}]},
        {"id": "d-feast", "name": "Mushroom Egg", "variants": [
            {"slots": [{"groups": ["CookMush"]}, {"items": ["egg"]}]}]},
        {"id": "d-rock", "name": "Rock Surprise", "variants": [{"slots": [{"items": ["rock-hard"]}]}]},
        {"id": "d-eggs", "name": "Five Eggs", "variants": [{"slots": [{"items": ["egg"]}] * 5}]},
        {"id": "d-mixed", "name": "Mixed Hand", "variants": [
            {"slots": [{"items": ["egg"]}, {"items": ["salt"]}, {"items": ["salt"]}, {"items": ["salt"]}]}]},
        {"id": "d-glider", "name": "Glider Stew", "variants": [{"slots": [{"items": ["key-glider"]}, {"items": ["apple"]}]}]},
        # left out by the service: a bad id, a slot nothing can fill, six slots
        {"id": "bad id!", "name": "Spaces", "variants": [{"slots": [{"items": ["apple"]}]}]},
        {"id": "d-bad", "name": "Broken Dish", "variants": [{"slots": [{"items": ["nothing-here"]}]},
                                                           {"slots": [{"items": ["apple"]}] * 6}]},
    ],
}


def write_json(path, obj, bump=0):
    with open(path, "w") as fh:
        json.dump(obj, fh)
    t = time.time() + bump
    os.utime(path, (t, t))


def node_call(fn, *args, lib="Cooking.js"):
    """One function of app/Cooking.js (or another QML library, `lib`) under node."""
    out = subprocess.run(["node", os.path.join(ROOT, "tools", "cooking_harness.js")],
                         input=json.dumps({"fn": fn, "args": list(args), "lib": lib}), capture_output=True, text=True, timeout=20)
    if out.returncode:
        raise RuntimeError(out.stderr.strip())
    return json.loads(out.stdout)


def confirm_check():
    spec = importlib.util.spec_from_file_location("fake_botw_confirm", os.path.join(ROOT, "tools", "fake_botw.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    inv = mod.make_inventory()
    mod.refresh_actions(inv)
    its = {it["name"]: it for c in inv["categories"] for it in c["items"] if it.get("name")}
    return (its["Fairy"].get("confirm") is True and its["Meat Skewer"].get("confirm") is True
            and "confirm" not in its["Mighty Elixir"] and "eat" in its["Mighty Elixir"]["actions"]
            and "eat" in its["Fairy"]["actions"])


def food_unit(check):
    """app/Food.js: the words for every kind of effect, in the module's new shape and the old one."""
    t = lambda e: node_call("effectText", e, lib="Food.js")
    fx = lambda kind, hearts=0, level=1, duration=0, **m: dict(kind=kind, hearts=hearts, level=level, duration=duration,
                                                              typeId=0, value=hearts, **m)
    for q, want in [(1, "¼ heart"), (2, "½ heart"), (4, "1 heart"), (6, "1½ hearts"), (12, "3 hearts")]:
        check("hearts text: %d quarters" % q, node_call("quarterHearts", q, lib="Food.js") == want)
    cases = [
        ("raw material", fx("hearts", 3), "Restores ¾ heart"),
        ("hearts", fx("hearts", 14), "Restores 3½ hearts"),
        ("hearts: none is no text", fx("hearts", 0), ""),
        ("Hearty: full recovery, not the heal as extra", fx("extra_hearts", 0, 1, 0, extraHearts=3), "Full recovery + 3 extra hearts"),
        ("Hearty: one", fx("extra_hearts", 12, 1, 0, extraHearts=1), "Full recovery + 1 extra heart"),
        ("Energizing 0.8: wheels, not hearts", fx("stamina", 0, 800, 0, wheels=0.8), "Restores 0.8 stamina wheels"),
        ("Energizing 0.2", fx("stamina", 0, 200, 0, wheels=0.2), "Restores 0.2 stamina wheels"),
        ("Energizing 1", fx("stamina", 0, 1000, 0, wheels=1.0), "Restores 1 stamina wheel"),
        ("Energizing with hearts", fx("stamina", 4, 400, 0, wheels=0.4), "Restores 1 heart\nRestores 0.4 stamina wheels"),
        ("Enduring", fx("extra_stamina", 0, 5, 180, extraWheels=1.0), "Full stamina recovery + 1 extra wheel\nLasts 3:00"),
        ("Enduring max", fx("extra_stamina", 0, 10, 180, extraWheels=2.0), "Full stamina recovery + 2 extra wheels\nLasts 3:00"),
        ("Mighty", fx("attack_up", 6, 3, 330), "Restores 1½ hearts\nAttack up, high-level\nLasts 5:30"),
        ("Tough", fx("defense_up", 10, 2, 450), "Restores 2½ hearts\nDefense up, mid-level\nLasts 7:30"),
        ("Chilly (heat resist)", fx("heat_resist", 4, 2, 600), "Restores 1 heart\nHeat resistance, mid-level\nLasts 10:00"),
        ("Spicy (cold resist)", fx("cold_resist", 0, 1, 150), "Cold resistance, low-level\nLasts 2:30"),
        ("Fireproof", fx("fire_resist", 4, 1, 300), "Restores 1 heart\nFlame guard, low-level\nLasts 5:00"),
        ("Electro", fx("shock_resist", 0, 2, 150), "Shock resistance, mid-level\nLasts 2:30"),
        ("Sneaky", fx("stealth", 0, 3, 150), "Stealth up, high-level\nLasts 2:30"),
        ("Hasty", fx("speed", 0, 2, 140), "Speed up, mid-level\nLasts 2:20"),
        ("old shape: hearts uses value", {"kind": "hearts", "value": 12, "duration": 0}, "Restores 3 hearts"),
        ("old shape: stamina never prints value as wheels", {"kind": "stamina", "value": 1.0, "duration": 0}, ""),
        ("old shape: extra hearts never prints the heal", {"kind": "extra_hearts", "value": 4, "duration": 0}, "Full recovery + extra hearts"),
        ("old shape: buff, no level", {"kind": "attack_up", "value": 1, "duration": 90}, "Attack up\nLasts 1:30"),
    ]
    for name, e, want in cases:
        got = t(e)
        check("food effect, %s" % name, got == want or print("   got %r" % got))
    check("no effect, no text", t(None) == "")
    # The pause menu's look: words, hearts row, effect icons, reflowed text (Food.js).
    fv = lambda fn, *a: node_call(fn, *a, lib="Food.js")
    key = lambda k, **m: dict(key="item:" + k, category="food", **m)
    check("labels: the module's word wins, an elixir is drunk, else the app's",
          fv("verb", key("Syn|n:1", labels={"eat": "Use", "unequip": "Remove"}), "eat") == "Use"
          and fv("verb", key("Syn|n:1", labels={"unequip": "Remove"}), "unequip") == "Remove"
          and fv("verb", key("Item_Cook_C_17|n:1"), "eat") == "Drink" and fv("verb", key("Item_Cook_C_17|n:1", labels={"eat": "Eat"}), "eat") == "Eat"
          and fv("verb", key("Syn|n:1", drink=True), "eat") == "Drink" and fv("verb", key("Syn|n:1"), "eat") == "Eat"
          and fv("verb", key("Syn|n:1"), "hold") == "Hold")
    check("labels: the confirm text is the module's, else by what is full",
          fv("confirmText", {"confirmText": "You cannot recover any more hearts."}) == "You cannot recover any more hearts."
          and fv("confirmText", {"effect": {"kind": "stamina"}}) == "Your stamina is already full."
          and fv("confirmText", {"effect": {"kind": "hearts"}}) == "Your hearts are already full.")
    check("row: hearts as full, part and none; extra hearts yellow",
          fv("heartRow", key("A|n:1", effect={"kind": "hearts", "hearts": 14})) == {"full": 3, "quarter": 2, "extra": 0, "none": False}
          and fv("heartRow", key("A|n:1", effect={"kind": "speed", "hearts": 0}))["none"] is True
          and fv("heartRow", key("A|n:1", effect={"kind": "extra_hearts", "hearts": 0, "extraHearts": 3})) == {"full": 0, "quarter": 0, "extra": 3, "none": False})
    check("row: effect icons once per level for the levelled effects, once for the rest, none for hearts",
          [fv("effectIcons", {"kind": k, "level": n}) for k, n in (("shock_resist", 3), ("attack_up", 1), ("attack_up", 9), ("stamina", 800), ("hearts", 1))] == [3, 1, 3, 1, 0]
          and fv("effectIcons", None) == 0)
    check("row: only food and edible materials get it", fv("hasRow", key("A|n:1", effect={"kind": "speed"})) is True
          and fv("hasRow", {"category": "armor", "effect": {"kind": "cold_resist"}}) is False and fv("hasRow", key("A|n:1")) is False)
    check("text: a break after a sentence stays, one inside a sentence is a space",
          fv("reflow", "Grants a fireproof effect, which prevents your\nbody from catching fire.\nBe sure to pack this\nwhen out.") ==
          "Grants a fireproof effect, which prevents your body from catching fire.\nBe sure to pack this when out.")
    check("food: the stand-in marks some items confirm and offers eat on dishes and fairies",
          confirm_check())
    inv_qml = open(os.path.join(ROOT, "app", "InventoryView.qml")).read()
    check("food: Eat on a confirm item asks first, the command goes only on Eat anyway",
          'item.confirm === true' in inv_qml and 'text: Food.verb(inv.item, "eat")' in inv_qml and 'inv.actionAsked("eat", inv.item, 1)' in inv_qml
          and inv_qml.count("inv.actionAsked(") == 1 and "inv.ask(act.modelData)" in inv_qml)


def recipes_unit(check):
    """service.py's recipes.json check, called directly."""
    data = tempfile.mkdtemp(prefix="jinx-companion-rec-")
    os.environ["BARRY_APP_DATA"] = data
    spec = importlib.util.spec_from_file_location("jinx_companion_service_rec", os.path.join(ROOT, "app", "service.py"))
    svc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(svc)
    path = os.path.join(gd(data), "recipes.json")
    check("recipes: no file -> None", svc.load_recipes(path) is None)
    write_json(path, SYN_RECIPES)
    with contextlib.redirect_stdout(io.StringIO()):
        doc = svc.load_recipes(path)
    ids = [d["id"] for d in doc["dishes"]]
    check("recipes: well-formed dishes kept, bad id / empty slot / six slots left out",
          ids == ["d-mash", "d-plate", "d-soup", "d-feast", "d-rock", "d-eggs", "d-mixed", "d-glider"])
    check("recipes: groups, ingredients and heartsMul kept", doc["groups"]["CookFruit"]["items"] == ["apple", "pepper"]
          and doc["ingredients"]["pepper"] == {"hp": 2, "fx": "cold_resist", "pts": 1} and doc["heartsMul"] == 2.0)
    bad = json.loads(json.dumps(SYN_RECIPES))
    bad["ingredients"]["apple"] = {"hp": "2", "fx": "nonsense", "pts": True}
    write_json(path, bad)
    check("recipes: a bad ingredient value is dropped", svc.load_recipes(path)["ingredients"]["apple"] == {})
    write_json(path, {"version": 2, "dishes": SYN_RECIPES["dishes"]})
    check("recipes: unknown version -> None", svc.load_recipes(path) is None)
    fspec = importlib.util.spec_from_file_location("jinx_companion_fake", os.path.join(ROOT, "tools", "fake_botw.py"))
    fake = importlib.util.module_from_spec(fspec)
    fspec.loader.exec_module(fake)
    write_json(path, SYN_RECIPES)
    extra = fake.ingredients_from(path) or []
    check("stand-in --recipes: ingredients become materials keyed like the module's, with the file's names",
          bool(extra) and all(i["category"] == "materials" and i["key"].startswith("item:") and i["key"].endswith("|n:1")
                              and i["name"] == SYN_RECIPES["names"][i["key"][5:-4]] and i["count"] > 0 for i in extra)
          and fake.ingredients_from(os.path.join(data, "none.json")) is None)
    with open(path, "w") as fh:
        fh.write('{"version": 1, "dishes": [')
    check("recipes: broken file -> None", svc.load_recipes(path) is None)


def recipes_e2e(check):
    """The Recipes tab's logic on the stand-in's real inventory, through the service: the three
    groups, need / have, a group slot, a live change, and Hold ingredients (success and refusal)."""
    data = tempfile.mkdtemp(prefix="jinx-companion-rec-e2e-")
    write_json(os.path.join(gd(data), "recipes.json"), SYN_RECIPES)
    sock = os.path.join(data, "companion.sock")
    port, token = free_port(), "test-token"
    env = dict(os.environ, BARRY_SERVICE_PORT=str(port), BARRY_SERVICE_TOKEN=token,
               BARRY_APP_DATA=data, COMPANION_SOCKET=sock)
    mock = subprocess.Popen([sys.executable, os.path.join(ROOT, "tools", "fake_botw.py"), "--socket", sock,
                             "--fight-every", "0", "--recipes", os.devnull], env=env, stdout=subprocess.DEVNULL)
    svc = subprocess.Popen([sys.executable, os.path.join(ROOT, "app", "service.py")], env=env,
                           stdout=subprocess.DEVNULL)
    try:
        time.sleep(0.8)
        ws = WS(port, token)
        ev = ws.until(lambda m: m["type"] == "event" and m.get("kind") == "recipes")
        recipes = ev["recipes"]
        check("recipes event at connect, checked", recipes is not None and len(recipes["dishes"]) == 8)
        st = ws.until(lambda m: m["type"] == "state" and m["full"])
        seq = st["seq"]
        inv = st["payload"]["inventory"]

        def levels(inv, q=""):
            return {d["name"]: d for d in node_call("list", recipes, inv, q)}
        lv = levels(inv)
        check("three groups: all / some / none", lv["Apple Mash"]["level"] == 2 and lv["Egg Salt Plate"]["level"] == 1
              and lv["Ghost Soup"]["level"] == 0)
        order = [d["level"] for d in node_call("list", recipes, inv, "")]
        check("list order: all, then some, then none", order == sorted(order, reverse=True))
        names = [d["name"] for d in node_call("list", recipes, inv, "")]
        check("within a group: by name", [n for n in names if lv[n]["level"] == 2] ==
              sorted(n for n in names if lv[n]["level"] == 2))
        check("search by name", sorted(d["name"] for d in node_call("list", recipes, inv, "egg"))
              == ["Egg Salt Plate", "Five Eggs", "Mushroom Egg"])
        have = node_call("carried", inv)
        mash = next(d for d in recipes["dishes"] if d["id"] == "d-mash")
        view = node_call("variantView", mash["variants"][0], recipes, have, {})
        row = view["rows"][0]
        check("need / have: two fruits needed, 29 carried (23 + 6)", row["need"] == 2 and row["total"] == 29
              and row["matched"] == 2)
        check("group slot lists the carried items that fit, largest stack first",
              [(i["item"], i["count"]) for i in row["items"]] == [("apple", 23), ("pepper", 6)]
              and row["label"] == "Any fruit")
        plate = next(d for d in recipes["dishes"] if d["id"] == "d-plate")
        pview = node_call("variantView", plate["variants"][0], recipes, have, {})
        check("a missing ingredient: 2 of 3 slots, the missing row empty",
              pview["matched"] == 2 and pview["need"] == 3 and [r["level"] for r in pview["rows"]] == [2, 2, 0])
        fx = node_call("effects", plate["variants"][0], pview, recipes)
        check("effects: a missing ingredient that only one item can be is known (hearts 2 x 6 + 4, stealth)",
              fx["complete"] is True and fx["hearts"] == 16 and fx["kind"] == "stealth")
        soup = next(d for d in recipes["dishes"] if d["id"] == "d-soup")
        fx = node_call("effects", soup["variants"][0], node_call("variantView", soup["variants"][0], recipes, have, {}), recipes)
        check("effects: a missing ingredient with two choices is unknown, nothing claimed",
              fx["complete"] is False and fx["hearts"] is None and fx["kind"] == "")
        fx = node_call("effects", mash["variants"][0], view, recipes)
        check("hearts = heartsMul x ingredient hearts (2 apples: 2 x 4)", fx["complete"] is True and fx["hearts"] == 8 and fx["kind"] == "")
        pick = node_call("variantView", mash["variants"][0], recipes, have, {row["key"]: "pepper"})
        fx = node_call("effects", mash["variants"][0], pick, recipes)
        check("picking another item for a group slot changes the effect (2 peppers: cold resistance)",
              pick["rows"][0]["picked"] == "pepper" and fx["kind"] == "cold_resist" and fx["hearts"] == 8)

        # Hold ingredients: Apple Mash (2 apples).
        glider = next(d for d in recipes["dishes"] if d["id"] == "d-glider")
        gview = node_call("variantView", glider["variants"][0], recipes, have, {})
        gplan = node_call("holdPlan", gview, have, recipes)
        check("hold button hidden when an ingredient's item lacks the hold action (key item)",
              gview["level"] == 2 and node_call("canHold", gplan, have) is False)
        plan = node_call("holdPlan", view, have, recipes)
        check("hold plan: the two apples", plan == [{"name": "apple", "count": 2, "label": "Apple"}]
              and node_call("canHold", plan, have) is True)

        def run_hold(plan, have):
            run = node_call("holdStart", plan)
            results = []
            while True:
                cmd = node_call("holdNext", run, have)
                if cmd is None:
                    break
                nonlocal seq
                ws.send({"v": 1, "type": "command", "id": "h%d" % len(results), "basedOn": seq,
                         "action": cmd["action"], "args": cmd["args"]})
                r = ws.until(lambda m: m["type"] == "result" and m["id"] == "h%d" % len(results))
                results.append(r)
                run = node_call("holdResult", run, cmd, r)
                s = ws.until(lambda m: m["type"] == "state" and m["full"])
                seq = s["seq"]
                inv_now = s["payload"]["inventory"]
                have = node_call("carried", inv_now)
                if node_call("holdFinished", run):
                    break
            return run, results, have, inv_now if results else None
        run, results, have, inv2 = run_hold(plan, have)
        check("hold ingredients: success, one command per ingredient", [r["status"] for r in results] == ["done"]
              and run["done"] == 2 and not run["stopped"])
        lv = levels(inv2)
        check("live update: held ingredients still count, the dish stays cookable", lv["Apple Mash"]["level"] == 2
              and have["held"].get("apple") == 2)
        mview = node_call("variantView", mash["variants"][0], recipes, have, {})
        check("nothing left to hold once the hands have them", node_call("holdPlan", mview, have, recipes) == [])

        # Refusal: Five Eggs needs 5 in the hands (3 are free). The game says no.
        eggs = next(d for d in recipes["dishes"] if d["id"] == "d-eggs")
        eview = node_call("variantView", eggs["variants"][0], recipes, have, {})
        check("five eggs: every slot filled, hold offered", eview["level"] == 2
              and node_call("canHold", node_call("holdPlan", eview, have, recipes), have))
        run, results, have, _ = run_hold(node_call("holdPlan", eview, have, recipes), have)
        check("hold ingredients: stops at the game's refusal and keeps its reason",
              [r["status"] for r in results] == ["refused"] and run["stopped"] and run["reason"] == "hands_full"
              and run["message"] == "Your hands are full." and run["done"] == 0)
        # Two steps: the first is held, the second is refused (hands full), and nothing after it is sent.
        mixed = next(d for d in recipes["dishes"] if d["id"] == "d-mixed")
        xview = node_call("variantView", mixed["variants"][0], recipes, have, {})
        xplan = node_call("holdPlan", xview, have, recipes)
        check("mixed plan: egg then three salt", [(p["name"], p["count"]) for p in xplan] == [("egg", 1), ("salt", 3)])
        run, results, have, _ = run_hold(xplan, have)
        check("hold ingredients: first ingredient held, second refused, run stops", [r["status"] for r in results] == ["done", "refused"]
              and run["done"] == 1 and run["stopped"] and len(run["todo"]) == 1)

        # A live change: eating the one Rock-Hard Food takes that dish from all to none.
        ws.send({"v": 1, "type": "command", "id": "e1", "basedOn": seq, "action": "eat", "args": {"item": "mock:rock-hard#1"}})
        ws.until(lambda m: m["type"] == "result" and m["id"] == "e1")
        s = ws.until(lambda m: m["type"] == "state" and m["full"])
        before = lv["Rock Surprise"]["level"]
        after = levels(s["payload"]["inventory"])["Rock Surprise"]["level"]
        check("live update: eating the one Rock-Hard Food takes its dish from all to none", before == 2 and after == 0)

        # recipes.json written again: the window hears about it.
        newer = json.loads(json.dumps(SYN_RECIPES))
        newer["dishes"] = newer["dishes"][:2]
        write_json(os.path.join(gd(data), "recipes.json"), newer, bump=5)
        ev = ws.until(lambda m: m["type"] == "event" and m.get("kind") == "recipes", 10)
        check("recipes event again when recipes.json is rebuilt", ev["recipes"] is not None and len(ev["recipes"]["dishes"]) == 2)
        os.unlink(os.path.join(gd(data), "recipes.json"))
        ev = ws.until(lambda m: m["type"] == "event" and m.get("kind") == "recipes", 10)
        check("recipes event with null when recipes.json goes away", ev["recipes"] is None)
    finally:
        mock.terminate()
        svc.terminate()


def status_e2e(check):
    """app/Status.js: the connection dot's rule (with a short timer standing in for 15 s) and the bottom bar."""
    st = lambda fn, *a: node_call(fn, *a, lib="Status.js")
    lv = lambda up, ch: st("level", up, ch)
    check("dot: levels red / yellow / green", [lv(False, False), lv(False, True), lv(True, True)] == ["bad", "waiting", "good"])
    s = st("start")
    check("dot: shown at app start, red", s == {"level": "bad", "shown": True, "hold": False})
    s = st("observe", s, "waiting")
    check("dot: yellow stays shown", s["shown"] and not s["hold"])
    s = st("observe", s, "good")
    check("dot: yellow -> green shows green and starts the hold", s == {"level": "good", "shown": True, "hold": True})
    check("dot: the same level again changes nothing", st("observe", s, "good") == s)
    hold = 0.15                         # the real hold is 15 s (Companion.dotHoldMs)
    started = time.time()
    time.sleep(hold)
    s = st("expire", s)
    check("dot: green is hidden once the hold has run out", not s["shown"] and time.time() - started >= hold)
    check("dot: a late timer on a dropped link does not hide it", st("expire", st("observe", s, "waiting"))["shown"])
    s = st("observe", s, "bad")
    check("dot: a drop after hidden shows it again at once", s["shown"] and not s["hold"] and s["level"] == "bad")
    s = st("observe", st("observe", s, "good"), "waiting")
    check("dot: a drop during the green hold shows yellow, no hold left", s == {"level": "waiting", "shown": True, "hold": False})
    s = st("observe", st("observe", s, "good"), "bad")
    s = st("expire", s)
    check("dot: expire never hides red", s["shown"] and s["level"] == "bad")
    check("dot: Companion wires the 15 s hold", "dotHoldMs: 15000" in open(os.path.join(ROOT, "app", "Companion.qml")).read())
    sb = open(os.path.join(ROOT, "app", "StatusBar.qml")).read()
    mq = open(os.path.join(ROOT, "app", "main.qml")).read()
    check("bar: hearts left, the settings gear right; no stamina bar, no combat chip",
          "HeartRow" in sb and 'kind: "gear"' in sb and "stamina" not in sb.lower() and "combat" not in sb.lower()
          and "barShown" not in open(os.path.join(ROOT, "app", "Status.js")).read())
    check("bar: always shown (the gear is on every tab, also with no game)", "visible: Status.barShown" not in mq
          and "anchors.bottom: statusBar.top" in mq)
    check("settings: the app's panel, a Map section with Show everything, saved as mapAll",
          'text: "Settings"' in mq and 'text: "Map"' in mq and "Show everything" in mq and "prefs.mapAll = on" in mq
          and "onSettingsAsked" in mq and "Settings" in mq and "helpOpen" not in open(os.path.join(ROOT, "app", "MapView.qml")).read())
    hq = lambda h, m: st("heartQuarters", h, m)
    check("hearts: 7 3/4 of 13 = 7 full, 3 quarters, 5 empty", hq(31, 52) == [4] * 7 + [3] + [0] * 5)
    check("hearts: 0 of 3 = three empty containers", hq(0, 12) == [0, 0, 0])
    check("hearts: 13 of 13 all full", hq(52, 52) == [4] * 13)
    check("hearts: 30 containers full, two rows of 15", hq(120, 120) == [4] * 30 and st("heartRows", 30) == [15, 15])
    check("hearts: more than 30 is cut to 30", len(hq(200, 200)) == 30 and st("heartCount", 200) == 30)
    check("hearts: a quarter at a time", [sum(hq(n, 8)) for n in range(9)] == list(range(9)) and hq(1, 8) == [1, 0] and hq(5, 8) == [4, 1])
    check("hearts: more than the containers hold, or negative, is clamped", hq(99, 12) == [4, 4, 4] and hq(-3, 12) == [0, 0, 0])
    check("hearts: a part quarter is dropped", hq(2.9, 8) == [2, 0])
    check("hearts: rows 1 / 15 / 16 / 0", [st("heartRows", n) for n in (1, 15, 16, 0)] == [[1], [15], [15, 1], []])
    xq = lambda e, m: st("extraQuarters", e, m)
    check("extra hearts: quarters after the normal ones, 10 quarters = 4 + 4 + 2", xq(10, 52) == [4, 4, 2] and xq(0, 52) == [] and xq(None, 52) == [])
    check("extra hearts: negative or part quarters are dropped, and the 30 containers are never passed",
          xq(-4, 52) == [] and xq(2.9, 52) == [2] and len(xq(200, 52)) == 17 and xq(8, 120) == [] and len(xq(200, 100)) == 5)
    check("extra hearts: none leaves the normal row as it was", st("heartRows", len(hq(31, 52)) + len(xq(0, 52))) == [13])
    check("extra hearts: label", st("heartsLabel", 52, 52, 10) == "13 of 13 hearts, and 2 and 1/2 extra" and st("heartsLabel", 52, 52, 0) == "13 of 13 hearts"
          and st("heartsLabel", 52, 52) == "13 of 13 hearts")
    check("extra hearts: the bar passes the game's extraHearts to the row", "extraHearts" in sb and "extra:" in sb
          and "heartExtraQuarter" in open(os.path.join(ROOT, "app", "HeartRow.qml")).read())
    check("hearts: label", st("heartsLabel", 31, 52) == "7 and 3/4 of 13 hearts" and st("heartsLabel", 52, 52) == "13 of 13 hearts"
          and st("heartsLabel", 0, 12) == "0 of 3 hearts")


def parity_unit(check):
    """The TotK parity parts of app/Status.js (gloom), app/Food.js (greyed, stars) and the QML that uses them."""
    st = lambda fn, *a: node_call(fn, *a, lib="Status.js")
    fd = lambda fn, *a: node_call(fn, *a, lib="Food.js")
    bq = lambda b, m: st("brokenQuarters", b, m)
    check("gloom: broken quarters fill from the last container back", bq(0, 12) == [0, 0, 0] and bq(1, 12) == [0, 0, 1]
          and bq(6, 12) == [0, 2, 4] and bq(12, 12) == [4, 4, 4])
    check("gloom: more than the containers hold, negative or part quarters are clamped",
          bq(99, 12) == [4, 4, 4] and bq(-3, 12) == [0, 0, 0] and bq(1.9, 12) == [0, 0, 1] and bq(None, 12) == [0, 0, 0] and bq(5, 0) == [])
    check("gloom: the filled hearts stop short of the broken ones",
          st("heartQuarters", 52, 52, 8) == [4] * 11 + [0, 0] and st("heartQuarters", 31, 52, 8) == [4] * 7 + [3] + [0] * 5
          and st("heartQuarters", 52, 52, 0) == [4] * 13 and st("heartQuarters", 52, 52) == [4] * 13)
    check("gloom: label", st("heartsLabel", 44, 52, 0, 8) == "11 of 13 hearts, 2 broken" and st("heartsLabel", 44, 52, 0, 0) == "11 of 13 hearts"
          and st("heartsLabel", 40, 52, 4, 3) == "10 of 13 hearts, and 1 extra, 3/4 broken")
    hr = open(os.path.join(ROOT, "app", "HeartRow.qml")).read()
    check("gloom: the row draws heartBroken / heartBrokenQuarter1..4 with a violet fallback, and the bar passes heartsBroken",
          "heartBroken" in hr and "heartBrokenQuarter" in hr and "Status.brokenQuarters" in hr and "Qt.rgba(0.56" in hr
          and "heartsBroken" in open(os.path.join(ROOT, "app", "StatusBar.qml")).read())
    check("greyed: true greys every action and the tile, a list only its actions",
          fd("isGreyed", {"greyed": True}, "eat") and fd("isGreyed", {"greyed": True}, "") and fd("isGreyed", {"greyed": ["eat"]}, "eat")
          and not fd("isGreyed", {"greyed": ["eat"]}, "drop") and not fd("isGreyed", {"greyed": ["eat"]}, "")
          and not fd("isGreyed", {}, "eat") and not fd("isGreyed", None, "eat") and not fd("isGreyed", {"greyed": False}, "eat"))
    check("stars: one per armor upgrade level, at most four, none for other things",
          [fd("stars", {"category": "armor", "level": n}) for n in (0, 1, 3, 4, 9)] == [0, 1, 3, 4, 4]
          and fd("stars", {"category": "weapons", "level": 2}) == 0 and fd("stars", {"category": "armor"}) == 0 and fd("stars", None) == 0)
    inv = open(os.path.join(ROOT, "app", "InventoryView.qml")).read()
    check("inventory: descStar stars in the details, greyed dims the tile and turns the button off, hidden tabs and the menu page",
          "descStar" in inv and "Food.stars" in inv and "Food.isGreyed" in inv and "Profiles.shownCategories" in inv and "onMenuPageChanged" in inv)
    gt = open(os.path.join(ROOT, "app", "GameTheme.qml")).read()
    dr = open(os.path.join(ROOT, "app", "DescRow.qml")).read()
    check("desc row: a descLayout without `timer` (or with parts missing) does not break it",
          "Object.assign(" in gt and "row.lay.timer &&" in dr and "row.lay.timer.textOffset *" not in dr.replace("row.lay.timer.textOffset !== undefined ? row.lay.timer.textOffset : 7", ""))


def depths_unit(check):
    """The Depths' circles (reveal.json), the cave and well point types, and the circle layer's pure parts."""
    import tempfile
    spec = importlib.util.spec_from_file_location("service_depths", os.path.join(ROOT, "app", "service.py"))
    sv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sv)
    with tempfile.TemporaryDirectory() as d:
        w = lambda n, o: json.dump(o, open(os.path.join(d, n), "w"))
        w("labels.json", {"version": 1, "labels": [{"id": "L", "name": "Deep Place", "x": 10, "z": 20, "showLevel": 15, "type": 0, "region": None}]})
        w("reveal.json", {"version": 1, "kind": "circles", "radius": None,
                          "circles": [{"id": "CheckPoint000", "x": 100, "z": 200}, {"id": "CheckPoint001", "x": 5000, "z": -3000},
                                      {"id": "bad id!", "x": 1, "z": 1}, {"id": "CheckPoint000", "x": 9, "z": 9}, {"id": "Q", "x": "no", "z": 1}]})
        doc = sv.load_reveal(os.path.join(d, "regions.json"), os.path.join(d, "labels.json"), os.path.join(d, "reveal.json"))
        check("depths: reveal.json gives circles (bad and repeated ones left out), radius null, labels kept",
              doc is not None and doc["kind"] == "circles" and doc["radius"] is None
              and [c["id"] for c in doc["circles"]] == ["CheckPoint000", "CheckPoint001"] and len(doc["labels"]) == 1)
        w("reveal.json", {"version": 1, "kind": "circles", "radius": 300, "circles": [{"id": "A", "x": 0, "z": 0}]})
        check("depths: a given radius is kept", sv.load_reveal("", os.path.join(d, "labels.json"), os.path.join(d, "reveal.json"))["radius"] == 300)
        w("pts.json", {"version": 1, "points": [{"id": "Cave1", "type": "cave", "name": "A Cave", "x": 1, "z": 2, "layer": "surface"},
                                                {"id": "Well1", "type": "well", "name": "A Well", "x": 3, "z": 4, "layer": "surface"},
                                                {"id": "Odd", "type": "nonsense", "x": 3, "z": 4}]})
        pts, _ = sv.load_points(os.path.join(d, "pts.json"))
        check("depths: cave and well are point types, an unknown type is still left out", [p["id"] for p in pts] == ["Cave1", "Well1"])
    call = lambda fn, *a: node_call(fn, *a, lib="MapReveal.js")
    circles = [{"id": "A", "x": 0, "z": 0}, {"id": "B", "x": 3000, "z": 0}, {"id": "C", "x": 0, "z": 3000}, {"id": "D", "x": 9, "z": 9}]
    pts = [{"id": "A", "unlocked": True}, {"id": "B", "unlocked": False, "discovered": False}, {"id": "C", "discovered": True}]
    check("depths: a circle is lit by its Lightroot, unlocked or discovered; no point, no light",
          [c["id"] for c in call("litCircles", circles, pts)] == ["A", "C"])
    check("depths: labels show inside a lit circle only (everything with show everything)",
          [l["name"] for l in call("visibleLabelsLit", [{"name": "in", "x": 100, "z": 0, "showLevel": 15},
                                                        {"name": "out", "x": 2000, "z": 0, "showLevel": 15}], [circles[0]], 450, 3, False)] == ["in"]
          and len(call("visibleLabelsLit", [{"name": "out", "x": 2000, "z": 0, "showLevel": 15}], [], 450, 3, True)) == 1)
    check("depths: strips: more for a bigger circle on screen, 8 to 64",
          call("stripCount", 450, 0.05) == 8 and call("stripCount", 450, 0.3) == 27 and call("stripCount", 450, 4) == 64)
    lay = call("circleLayers", {"level": 3, "settled": -1, "bounds": [-6000, -5000, 6000, 5000], "side": 12000,
                                "u": [-6000, -5000, 6000, 7000], "lit": [circles[0]], "radius": 450, "n": 10,
                                "plain": {"base": "file:///x/", "maxZoom": 7}})
    st = lay[0]["strips"]
    check("depths: a circle is strips that widen to the middle and are narrower at both ends (a round shape)",
          len(lay) == 1 and len(st) == 10 and st[0]["w"] < st[4]["w"] and abs(st[0]["w"] - st[9]["w"]) < 1e-6
          and abs(st[4]["w"] - st[5]["w"]) < 1e-6 and all(s["tiles"] and s["w"] <= 900 for s in st))
    check("depths: a circle outside the tiles in view is not built",
          call("circleLayers", {"level": 3, "settled": -1, "bounds": [-6000, -5000, 6000, 5000], "side": 12000,
                                "u": [2000, -500, 4000, 500], "lit": [circles[0]], "radius": 450, "n": 10,
                                "plain": {"base": "file:///x/", "maxZoom": 7}}) == [])
    ht = call("hiddenTiles", {"level": 7, "settled": -1, "bounds": [-6000, -5000, 6000, 5000], "side": 12000, "x0": 0, "z0": 0, "x1": 50, "z1": 50,
                              "hidden": {"base": "file:///h/", "maxZoom": 6}})
    check("depths: the hidden look stops at its deepest level", all(t["level"] <= 6 for t in ht) and any(t["wanted"] for t in ht))
    mv = open(os.path.join(ROOT, "app", "MapView.qml")).read()
    check("depths: no layer, mask or shader effect in the circle layer",
          "MultiEffect" not in mv and "layer.enabled" not in mv and "OpacityMask" not in mv and "ShaderEffect" not in mv)


def map_edge_unit(check):
    """app/MapEdge.js: where the off-screen player marker sits (a 1000 x 600 view, 1 px per unit, centered on the origin)."""
    ed = lambda px, pz, zoom=1, inset=None: node_call("edgeMarker", 1000, 600, 0, 0, zoom, px, pz,
                                                    inset or {"l": 50, "t": 50, "r": 50, "b": 50}, lib="MapEdge.js")
    check("marker: hidden with the player on the view", ed(0, 0) is None and ed(400, -250) is None and ed(500, 300) is None)
    check("marker: shown just past the edge", ed(501, 0) is not None and ed(0, -301) is not None)
    check("marker: the zoom counts (on the view when zoomed out, off it when in)", ed(900, 0, 0.5) is None and ed(300, 0, 2) is not None)
    near = lambda m, x, y, a: m is not None and abs(m["x"] - x) < 1e-6 and abs(m["y"] - y) < 1e-6 and abs(m["angle"] - a) < 1e-6
    check("marker: east, on the right edge", near(ed(2000, 0), 950, 300, 90))
    check("marker: west, on the left edge", near(ed(-2000, 0), 50, 300, -90))
    check("marker: north, on the top edge, angle 0", near(ed(0, -2000), 500, 50, 0))
    check("marker: south, on the bottom edge, angle 180", near(ed(0, 2000), 500, 550, 180))
    check("marker: north-east on the 45 degree line, top edge first", near(ed(2000, -2000), 750, 50, 45))
    check("marker: south-east", near(ed(2000, 2000), 750, 550, 135))
    check("marker: south-west", near(ed(-2000, 2000), 250, 550, -135))
    check("marker: north-west", near(ed(-2000, -2000), 250, 50, -45))
    m = ed(1500, 300)
    check("marker: stays on the line to the player", abs(m["y"] - 300 - (m["x"] - 500) * 300 / 1500) < 1e-6)
    m = ed(0, 2000, 1, {"l": 50, "t": 50, "r": 50, "b": 200})
    check("marker: keeps clear of a bottom inset (the card)", near(m, 500, 400, 180))
    check("marker: view off center still gives the direction from the view's center",
          node_call("edgeMarker", 1000, 600, 100, 100, 1, 100, 2000, {"l": 0, "t": 0, "r": 0, "b": 0}, lib="MapEdge.js")["angle"] == 180)
    row = {"l": 700, "t": 480, "r": 980, "b": 580}             # a box at the bottom right (the place chip's kind)
    clr = lambda x, y, box=row: node_call("clearOf", {"x": x, "y": y, "angle": 0}, box, 40, 1000, 600, {"l": 50, "t": 50, "r": 50, "b": 50}, lib="MapEdge.js")
    check("marker: clear of the row stays where it is", clr(300, 550) == {"x": 300, "y": 550, "angle": 0})
    check("marker: over the row's end it slides left", clr(690, 550)["x"] == 660 and clr(690, 550)["y"] == 550)
    check("marker: on the right edge beside the row it slides up", clr(950, 560)["y"] == 440 and clr(950, 560)["x"] == 950)
    mv = open(os.path.join(ROOT, "app", "MapView.qml")).read()
    check("zoom: the top is 4.5 px per unit (full detail is 3, then scaled up) and the start is 1.0", "maxZoom: 4.5" in mv and "startZoom: 1.0" in mv)
    zi = lambda saved: node_call("initial", saved, 1.0, 0.09, 4.5, lib="MapZoom.js")
    check("zoom restore: a saved value is used", zi(1.7) == 1.7 and zi(0.5) == 0.5)
    check("zoom restore: no saved value (0, null, text, NaN) opens at the start", zi(0) == 1.0 and zi(None) == 1.0 and zi("2") == 1.0 and zi(-1) == 1.0)
    check("zoom restore: an out-of-range value is clamped", zi(99) == 4.5 and zi(0.001) == 0.09)
    check("zoom: no zoom or locate buttons on the map (pinch, wheel and the page keys zoom)",
          "zoomStack" not in mv and 'g: "plus"' not in mv and '"target"' not in mv and "zoomBy(" in mv
          and "zoomBy(1.5)" in open(os.path.join(ROOT, "app", "main.qml")).read())
    check("marker: clears only the place chip and the card", "zoomStack" not in mv and "helpButton" not in mv and "Edge.clearOf(p, { l: where.x" in mv)


def syn_reveal(data, base=None):
    """A made-up regions.json / labels.json / tiles_hidden/meta.json in a data folder: 15 regions,
    region n a 100-unit square at x = n * 200 (cells table: all untouched except the first cell)."""
    base = base or gd(data)
    regs = []
    for n in range(1, 16):
        x = n * 200
        regs.append({"id": "rg:%02d" % n, "cells": "2" + "0" * 119,
                     "polygons": [[x, 0, x + 100, 0, x + 100, 100, x, 100]]})
    with open(os.path.join(base or gd(data), "regions.json"), "w") as fh:
        json.dump({"version": 1, "regions": regs}, fh)
    labs = [{"id": "L1#0", "name": "Syn Hill", "x": 250, "z": 50, "showLevel": 4, "type": 5, "region": 1},
            {"id": "L2#1", "name": "Syn Lake", "x": 450, "z": 50, "showLevel": 8, "type": 0, "region": 2},
            {"id": "L3#2", "name": "Syn Realm", "x": 0, "z": 0, "showLevel": 1, "type": 6, "region": None},
            {"id": "bad", "name": "x\ny", "x": 1, "z": 1, "showLevel": 1, "type": 0, "region": 1}]
    with open(os.path.join(base or gd(data), "labels.json"), "w") as fh:
        json.dump({"version": 1, "labels": labs}, fh)
    os.makedirs(os.path.join(base or gd(data), "tiles_hidden"), exist_ok=True)
    with open(os.path.join(base or gd(data), "tiles_hidden", "meta.json"), "w") as fh:
        json.dump({"tileSize": 256, "maxZoom": 6, "bounds": [-6000, -5000, 6000, 5000]}, fh)
    os.makedirs(os.path.join(base or gd(data), "tiles_cells"), exist_ok=True)
    with open(os.path.join(base or gd(data), "tiles_cells", "meta.json"), "w") as fh:
        json.dump({"tileSize": 375, "maxZoom": 2, "masks": {"Z-0": 3}, "variants": ["Z-0_1", "Z-0_2"]}, fh)


def map_reveal_unit(check):
    """app/MapReveal.js: what the map shows (default and "show everything"), region clipping, labels, tiles."""
    call = lambda fn, *a: node_call(fn, *a, lib="MapReveal.js")
    pts = [{"id": "a", "discovered": True}, {"id": "b", "discovered": False}, {"id": "c"}, {"id": "d", "unlocked": False, "discovered": True}]
    shown = [p["id"] for p in pts if call("pointShown", p, False)]
    check("reveal: by default only discovered points show", shown == ["a", "c", "d"])
    check("reveal: a point with no discovered (older module) shows", call("pointShown", {"id": "x"}, False) is True)
    check("reveal: a point sent only as discovered (unlocked false) still shows", call("pointShown", pts[3], False) is True)
    check("reveal: show everything draws all of them", all(call("pointShown", p, True) for p in pts))
    check("reveal: show everything dims exactly the undiscovered", [p["id"] for p in pts if call("pointDim", p, True)] == ["b"]
          and not any(call("pointDim", p, False) for p in pts))
    check("reveal: the QML draws through the library and the option is saved",
          "Reveal.pointShown(p, showAll)" in open(os.path.join(ROOT, "app", "MapView.qml")).read()
          and "mapAll" in open(os.path.join(ROOT, "app", "main.qml")).read())
    regs = [{"id": "rg:01", "revealed": True}, {"id": "rg:02", "revealed": False}, {"id": "rg:03", "revealed": "yes"}, {"revealed": True}]
    rev = call("revealedSet", regs)
    check("reveal: only a region that is true counts", rev == {"rg:01": True})
    labels = [{"id": "h", "showLevel": 4, "region": 1}, {"id": "l", "showLevel": 8, "region": 2}, {"id": "r", "showLevel": 1, "region": None},
              {"id": "n", "showLevel": 2, "region": 1}]
    ids = lambda lab: [l["id"] for l in lab]
    check("reveal: labels show only in a revealed region, at their zoom steps",
          ids(call("visibleLabels", labels, {"rg:01": True}, 2, False)) == ["h"]
          and ids(call("visibleLabels", labels, {"rg:01": True}, 3, False)) == ["h"]
          and ids(call("visibleLabels", labels, {"rg:01": True}, 1, False)) == ["n"]
          and ids(call("visibleLabels", labels, {"rg:02": True}, 3, False)) == ["h", "l"][1:]
          and ids(call("visibleLabels", labels, {"rg:01": True, "rg:02": True}, 3, False)) == ["h", "l"])
    check("reveal: no revealed region, no labels (a label in no region needs one)",
          call("visibleLabels", labels, {}, 3, False) == [] and ids(call("visibleLabels", labels, {"rg:02": True}, 0, False)) == ["r"])
    check("reveal: show everything ignores the region but not the zoom step",
          ids(call("visibleLabels", labels, {}, 3, True)) == ["h", "l"] and ids(call("visibleLabels", labels, {}, 0, True)) == ["r"])
    check("reveal: a ShowLevel of 4 also shows at the closest step", call("stepAllows", 4, 3) is True and call("stepAllows", 8, 2) is False)
    check("reveal: zoom steps from the whole map to the closest", [call("zoomStep", z, 0.1) for z in (0.09, 0.2, 0.5, 1.2)] == [0, 1, 2, 3]
          and call("zoomStep", 1, 0) == 0)
    check("reveal: the game's tower mask from the revealed regions",
          call("revealMask", [{"id": "rg:01", "revealed": True}, {"id": "rg:07", "revealed": True}, {"id": "rg:03", "revealed": False},
                              {"id": "rg:15", "revealed": "yes"}, {"id": "rg:16", "revealed": True}]) == 1 | 64
          and call("revealMask", []) == 0)
    check("reveal: a cell's name and the game's rule for its look (plain, hidden, the subset)",
          call("cellName", 0, 0) == "Z-0" and call("cellName", 11, 9) == "K-9"
          and [call("lookOf", 3, R) for R in (0, 1, 2, 3, 7, 4)] == [0, 1, 2, -1, -1, 0]
          and call("lookOf", 0, 5) == -1 and call("lookOf", 8, 8) == -1)
    # layerTiles: per cell the picture the mask picks; no masks = the whole map plain.
    masks = {"Z-0": 3}
    plainP, hiddenP, cellsP = {"base": "P/", "maxZoom": 7}, {"base": "H/", "maxZoom": 6}, {"base": "C/", "maxZoom": 2, "minZoom": -2, "tileSize": 375}
    lt = lambda R, m, var=("Z-0_1", "Z-0_2"), level=4: call("layerTiles", {
        "level": level, "settled": -1, "zoom": 0.34, "bounds": [-6000, -5000, 6000, 5000], "side": 12000, "x0": -5990, "z0": -4990,
        "x1": -4500, "z1": -4500, "R": R, "masks": m, "variants": list(var), "plain": plainP, "hidden": hiddenP, "cells": cellsP})
    by = lambda tl, base: [t for t in tl if t["base"] == base]
    check("layers: with no masks (show everything, no reveal data) only plain tiles, none cut",
          lt(0, None) and all(t["base"] == "P/" and t["clip"] is None for t in lt(0, None)))
    check("layers: a cell whose towers are all on is plain, a map with every cell plain is not cut",
          all(t["base"] == "P/" and t["clip"] is None for t in lt(3, masks)))
    nine = lt(0, masks)
    hid = by(nine, "H/")
    check("layers: a cell with no tower on is the hidden look; a tile over it and a plain cell is cut to each",
          hid and any(t["clip"] == {"x": -6000, "y": -5000, "w": 1000, "h": 1000} for t in hid)
          and any(t["clip"] == {"x": -5000, "y": -5000, "w": 1000, "h": 1000} for t in by(nine, "P/")) and not by(nine, "C/"))
    sub = by(lt(1, masks), "C/")
    check("layers: a partly revealed cell draws its own picture for the subset, from its own pyramid (no mask)",
          sub and all(t["path"].startswith("Z-0_1/") and t["clip"] is None for t in sub) and not by(lt(1, masks), "H/")
          and any(t["path"] == "Z-0_1/0/0/0.png" for t in sub) and any(t["wanted"] for t in sub))
    check("layers: a picture that was not built draws nothing for its cell", not by(lt(1, masks, ()), "C/"))
    check("layers: the cell pyramid's level follows the zoom, at most its deepest",
          max(t["level"] for t in sub) == 0 and max(t["level"] for t in by(call("layerTiles", {
              "level": 7, "settled": -1, "zoom": 4.5, "bounds": [-6000, -5000, 6000, 5000], "side": 12000, "x0": -5990, "z0": -4990,
              "x1": -5800, "z1": -4800, "R": 1, "masks": masks, "variants": ["Z-0_1"], "plain": plainP, "hidden": hiddenP, "cells": cellsP}), "C/")) == 2)
    far = by(call("layerTiles", {"level": 3, "settled": -1, "zoom": 0.08, "bounds": [-6000, -5000, 6000, 5000], "side": 12000,
                                 "x0": -6000, "z0": -5000, "x1": -5000, "z1": -4000, "R": 1, "masks": masks, "variants": ["Z-0_1"],
                                 "plain": plainP, "hidden": hiddenP, "cells": cellsP}), "C/")
    check("layers: a whole-map view takes a cell's coarse picture, one tile for the whole cell",
          far and min(t["level"] for t in far) == -2 and all(t["size"] == 1000 for t in far if t["level"] <= 0)
          and any(t["path"] == "Z-0_1/-2/0/0.png" and t["wanted"] for t in far))
    check("layers: coarse first inside one pyramid", [t["level"] for t in by(lt(0, masks, (), 6), "H/")] == sorted(t["level"] for t in by(lt(0, masks, (), 6), "H/")))
    # Tiles: the stack always has a backdrop two levels up and keeps the settled level while the new one loads.
    bounds = [-6000, -5000, 6000, 5000]
    st = lambda lv, settled: call("tileStack", lv, settled, bounds, 12000, -100, -100, 100, 100, None)
    levels = lambda stack: sorted({t["level"] for t in stack})
    check("tiles: a backdrop two levels up is always there", levels(st(5, 5)) == [0, 3, 5] and levels(st(1, 1)) == [0, 1] and levels(st(0, 0)) == [0])
    check("tiles: the coarsest level is always under the rest (a fast zoom outruns every other level)",
          all(levels(st(lv, lv))[0] == 0 for lv in range(0, 8)))
    check("tiles: the settled level stays under a new one until it has loaded", levels(st(6, 5)) == [0, 4, 5, 6] and levels(st(6, 6)) == [0, 4, 6])
    check("tiles: a coarser settled level stays, one much finer is dropped (too many tiles)", levels(st(7, 4)) == [0, 4, 5, 7]
          and levels(st(3, 6)) == [0, 1, 3] and levels(st(3, 4)) == [0, 1, 3, 4])
    order = [t["level"] for t in st(6, 5)]
    check("tiles: coarse first, so fine tiles draw over them", order == sorted(order))
    keep = call("tileStack", 3, 3, bounds, 12000, -6000, -5000, 6000, 5000, None)
    check("tiles: a level has 2^n by 2^n tiles at most", len([t for t in keep if t["level"] == 3]) == 8 * 7 or len([t for t in keep if t["level"] == 3]) == 64)
    check("tiles: a tile's path", call("tilesAt", 2, bounds, 12000, -6000, -5000, -5990, -4990)[0]["path"] == "2/0/0.png")
    check("tiles: the level a zoom wants (a pixel per pixel, at most the deepest)",
          call("levelFor", 1.0, 12000, 256, 7) == 6 and call("levelFor", 4.5, 12000, 256, 7) == 7 and call("levelFor", 0.001, 12000, 256, 7) == 0)
    mv = open(os.path.join(ROOT, "app", "MapView.qml")).read()
    check("tiles: the QML draws the stack through the library (backdrop and settled level)",
          "Reveal.layerTiles(" in mv and "function settle()" in mv)
    check("reveal: no layer, mask or shader effect anywhere in the map",
          not any(w in (mv + open(os.path.join(ROOT, "app", "TileLayer.qml")).read()) for w in ("layer.enabled", "MultiEffect", "ShaderEffect", "QtQuick.Effects")))
    check("chip: the area name chip is hidden while its name is empty", 'whereText.text !== ""' in mv)


def reveal_e2e(check):
    """The stand-in with a partial reveal through the service: discovered and the regions arrive, with the
    shapes and labels from regions.json / labels.json as a separate reveal event."""
    data = tempfile.mkdtemp(prefix="jinx-companion-rv-")
    write_points(data, SYN_POINTS)
    syn_reveal(data)
    sock = os.path.join(data, "companion.sock")
    port, token = free_port(), "test-token"
    env = dict(os.environ, BARRY_SERVICE_PORT=str(port), BARRY_SERVICE_TOKEN=token,
               BARRY_APP_DATA=data, COMPANION_SOCKET=sock)
    mock = subprocess.Popen([sys.executable, os.path.join(ROOT, "tools", "fake_botw.py"), "--socket", sock,
                             "--fight-every", "0", "--flag-only", "--towers", "2,5"], env=env, stdout=subprocess.DEVNULL)
    svc = subprocess.Popen([sys.executable, os.path.join(ROOT, "app", "service.py")], env=env, stdout=subprocess.DEVNULL)
    try:
        time.sleep(0.8)
        ws = WS(port, token)
        assets = ws.until(lambda m: m["type"] == "event" and m.get("kind") == "assets")
        check("reveal: the assets event names the hidden tiles and the cells' own pictures", (assets.get("hidden") or {}).get("maxZoom") == 6
              and (assets.get("cells") or {}).get("variants") == ["Z-0_1", "Z-0_2"])
        ev = ws.until(lambda m: m["type"] == "event" and m.get("kind") == "reveal")
        rv = ev["reveal"]
        check("reveal: regions and labels arrive from the data folder", rv and len(rv["regions"]) == 15
              and [l["name"] for l in rv["labels"]] == ["Syn Hill", "Syn Lake", "Syn Realm"])
        st = ws.until(lambda m: m["type"] == "state" and m["full"])
        rg = st["payload"]["map"]["regions"]
        check("reveal: the module's regions are flags only, rg:01..rg:15", [r["id"] for r in rg] == ["rg:%02d" % n for n in range(1, 16)]
              and all(set(r) == {"id", "revealed"} for r in rg))
        check("reveal: exactly the activated towers are revealed", [r["id"] for r in rg if r["revealed"]] == ["rg:02", "rg:05"])
        pts = st["payload"]["map"]["points"]
        check("reveal: points carry discovered through the merge", pts and all(isinstance(p.get("discovered"), bool) for p in pts))
        with open(os.path.join(gd(data), "labels.json"), "w") as fh:
            json.dump({"version": 1, "labels": [{"id": "N#0", "name": "New Name", "x": 0, "z": 0, "showLevel": 1, "type": 6, "region": 1}]}, fh)
        ev = ws.until(lambda m: m["type"] == "event" and m.get("kind") == "reveal", timeout=15)
        check("reveal: a rebuilt labels.json is sent again", [l["name"] for l in ev["reveal"]["labels"]] == ["New Name"])
    finally:
        mock.terminate()
        svc.terminate()

# ---------------------------------------------------------------- assets from the emulator

def assets_build_unit(check):
    """service.py: which games JiNX builds for, the priority cells, the build's percentage, the tiles' stamp."""
    data = tempfile.mkdtemp(prefix="jinx-companion-abu-")
    svc = load_service(data)
    bs = svc.build_schema
    check("build: botw/1 and totk/1 by their schema, or by their title while no module said one; other games and titles not",
          bs({"schema": "botw/1"}) == "botw/1" and bs({"schema": None, "title": {"id": "01007ef00011e000"}}) == "botw/1"
          and bs({"schema": "totk/1", "title": {"id": "01007EF00011E000"}}) == "totk/1"
          and bs({"schema": None, "title": {"id": "0100F2C0115B6000"}}) == "totk/1"
          and bs({"schema": "other/1", "title": {"id": "01007EF00011E000"}}) is None
          and bs({"schema": None, "title": {"id": "mock"}}) is None and bs({"schema": None, "title": None}) is None)
    check("build: the player's cell from x, z (the 12 x 10 grid of 1000 units), none off the map",
          svc.cell_at(-1033, 1792) == (4, 6) and svc.cell_at(-6000, -5000) == (0, 0) and svc.cell_at(5999, 4999) == (11, 9)
          and svc.cell_at(6000, 0) is None and svc.cell_at(None, 0) is None)
    pc = svc.priority_cells
    check("priority: no tower and no region data: the player's cell first, then its 8 neighbors",
          pc(0, None, None, (4, 6)) == ["D-6", "C-5", "D-5", "E-5", "C-6", "E-6", "C-7", "D-7", "E-7"])
    check("priority: at the map's corner only the neighbors on the map; no place known: nothing",
          sorted(pc(0, None, None, (0, 0))) == ["A-0", "A-1", "Z-0", "Z-1"] and pc(5, None, None, None) == [])
    cells = lambda *idx: "".join("1" if i in idx[:1] else "2" if i in idx[1:] else "0" for i in range(120))
    regions = [{"id": "rg:%02d" % n, "cells": cells(n, 100 + n) if n in (1, 3) else "0" * 120, "polygons": []} for n in range(1, 16)]
    check("priority: with regions.json, every cell an activated tower's region covers or touches (1 or 2), nearest the player first",
          pc(1 | 4, regions, None, (1, 0)) == ["A-0", "C-0", "E-8", "G-8"] and pc(4, regions, None, None) == ["C-0", "G-8"])
    check("priority: towers on but none of their cells known (regions.json, no cells): the player's neighborhood",
          len(pc(2, regions, None, (4, 6))) == 9)
    check("priority: without regions.json, tiles_cells/meta.json's masks & R; a bad cell name is left out",
          pc(2, None, {"H-4": 3, "G-4": 1, "B-9": 2, "X-1": 2, "Z-0": True}, None) == ["H-4", "B-9"])
    sent = []
    b = svc.AssetBuild(sent.append, None)
    b.schema = "botw/1"
    for part, done, total in (("regions", 1, 1), ("tiles", 50, 100)):
        b.groups.add(svc.build_group(part))
        b.parts[part] = done / total
    first = b.overall()
    b.groups.add("reveal")
    check("percent: over the parts being made, weighted, never going back, 99 at most before done",
          first == 19 and b.overall() == 19 and (b.parts.update(tiles=1.0, tiles_hidden=1.0, tiles_cells=1.0) or b.overall()) == 99)
    b2 = svc.AssetBuild(sent.append, None)
    b2.schema = "botw/1"
    b2.groups.add("tiles"); b2.parts["tiles"] = 0.42
    check("percent: a build of the tiles alone (the reveal up to date) counts the tiles only", b2.overall() == 42)
    told = []
    async def win(ev):
        told.append(ev)
    b3 = svc.AssetBuild(sent.append, win)
    b3.schema = "botw/1"
    took = [asyncio.run(b3.handle(m)) for m in (
        {"v": 1, "type": "ack", "id": "wf-assets-7", "status": "ok", "state": "started"},
        {"v": 1, "type": "result", "id": "wf-assets-8", "status": "error", "reason": "wrong_game", "message": "Not this game."},
        {"v": 1, "type": "result", "id": "c-3", "status": "done"},
        {"v": 1, "type": "event", "kind": "assets.failed", "schema": "botw/1", "reason": "stopped", "message": "stopped"})]
    check("build: JiNX's answer is the service's own (an error becomes the window's failed line), a command's result passes,"
          " a build stopped with the game is no failure",
          took == [True, True, False, True] and [(e["state"], e.get("reason"), e.get("message")) for e in told]
          == [("failed", "wrong_game", "Not this game."), ("idle", None, None)])
    gdir = gd(data)
    write_json(os.path.join(gdir, "assets-progress.json"), {"version": 1, "stamp": 31, "parts": {}})
    one = svc.assets()["tilesStamp"]
    with open(os.path.join(gdir, "assets-progress.json"), "w") as fh:
        fh.write('{"version": 1, "sta')                   # half written
    two = svc.assets()["tilesStamp"]
    os.unlink(os.path.join(gdir, "assets-progress.json"))
    check("tilesStamp: assets-progress.json's stamp, the last good one while it is rewritten, 0 without it",
          one == 31 and two == 31 and svc.assets()["tilesStamp"] == 0)
    if shutil.which("node"):
        bt = lambda b: node_call("buildText", b, lib="Status.js")
        check("build line: quiet while building, clear when it failed, nothing otherwise",
              bt({"state": "building", "percent": 42}) == "Building map from your game… 42%"
              and bt({"state": "failed", "message": "No map pictures."}) == "The map could not be built: No map pictures."
              and bt({"state": "failed"}) == "The map could not be built" and bt({"state": "done", "percent": 100}) == ""
              and bt(None) == "")
    tl = open(os.path.join(ROOT, "app", "TileLayer.qml")).read()
    mv = open(os.path.join(ROOT, "app", "MapView.qml")).read()
    check("tiles: only a tile that failed tries again, with ?v=<stamp> on it alone; the probe too",
          "img.status !== Image.Error" in tl and '"?v=" + tile.v' in tl and "stamp: view.tileStamp" in mv
          and "if (probe.status === Image.Error) probe.v = tileStamp" in mv)


def assets_build_e2e(check):
    """The stand-in playing JiNX's asset builder through the service: the request with the priority, the window's
    progress and refreshes, a new tower, and a failure."""
    data = tempfile.mkdtemp(prefix="jinx-companion-ab-")
    sock = os.path.join(data, "companion.sock")
    blog = os.path.join(data, "builds.jsonl")
    port, token = free_port(), "test-token"
    env = dict(os.environ, BARRY_SERVICE_PORT=str(port), BARRY_SERVICE_TOKEN=token,
               BARRY_APP_DATA=data, COMPANION_SOCKET=sock)
    mock = subprocess.Popen([sys.executable, os.path.join(ROOT, "tools", "fake_botw.py"), "--socket", sock,
                             "--fight-every", "0", "--assets", "--assets-log", blog], env=env, stdout=subprocess.DEVNULL)
    svc = subprocess.Popen([sys.executable, os.path.join(ROOT, "app", "service.py")], env=env, stdout=subprocess.DEVNULL)
    builds = lambda: [json.loads(l) for l in open(blog)] if os.path.exists(blog) else []
    try:
        time.sleep(0.8)
        ws = WS(port, token)
        ws.send({"v": 1, "type": "hello", "client": "selftest", "clientVersion": "0", "schemas": ["botw/1"]})
        got, end = [], time.time() + 30
        while time.time() < end:
            m = ws.recv()
            if m["type"] != "state":
                got.append(m)
            if m.get("kind") == "assetsBuild" and m["state"] in ("done", "failed"):
                end = min(end, time.time() + 2.5)   # and the last look at the folder after it
        b = builds()
        out = os.path.join(data, "botw-1")
        check("build: asked at the connection, for botw/1, into the game's data folder, with ids of its own",
              len(b) >= 3 and all(x["schema"] == "botw/1" and x["out"] == out and x["id"].startswith("wf-assets-") for x in b)
              and len({x["id"] for x in b}) == len(b))
        check("build: before the regions exist, the player's cell (D-6) and its 8 neighbors",
              (b[1].get("priority") or {}).get("cells") == ["D-6", "C-5", "D-5", "E-5", "C-6", "E-6", "C-7", "D-7", "E-7"])
        with open(os.path.join(out, "regions.json")) as fh:
            regs = json.load(fh)["regions"]
        want = lambda towers: {"ZABCDEFGHIJK"[i % 12] + "-" + str(i // 12) for rg in regs if int(rg["id"][3:]) in towers
                               for i, ch in enumerate(rg["cells"]) if ch in "12"}
        cells = (b[2].get("priority") or {}).get("cells") or []
        check("build: once regions.json is there, again with the activated towers' cells (4, 7, 12), the player's first",
              set(cells) == want({4, 7, 12}) and cells[0] == "D-6" and len(cells) == len(set(cells)))
        bad = [m for m in got if m["type"] in ("ack", "result") or str(m.get("kind", "")).startswith("assets.")]
        check("build: JiNX's answers and assets.* events are not passed to the window", not bad)
        prog = [m for m in got if m.get("kind") == "assetsBuild"]
        pcts = [m["percent"] for m in prog if m["state"] == "building"]
        check("build: the window hears how far it is (building, rising percent) and that it is done",
              len(pcts) >= 2 and pcts == sorted(pcts) and pcts[-1] > pcts[0] and prog[-1]["state"] == "done"
              and prog[-1]["percent"] == 100 and all(m["game"] == "botw/1" for m in prog))
        ass = [m for m in got if m.get("kind") == "assets"]
        stamps = [m["tilesStamp"] for m in ass if m.get("tiles")]
        check("build: the meta.json files reach the window mid-session, then the tiles' stamp moves to the build's last",
              not ass[0]["tiles"] and len(set(stamps)) >= 2 and stamps == sorted(stamps) and stamps[-1] >= 12
              and ass[-1]["cells"] and ass[-1]["hidden"])
        rv = [m for m in got if m.get("kind") == "reveal" and m.get("reveal")]
        check("build: regions.json and labels.json appearing mid-session reach the window", rv and len(rv[0]["reveal"]["regions"]) == 15)
        n = len(builds())
        ws.send({"v": 1, "type": "mock", "set": {"towers": [4, 7, 12, 3]}})
        end = time.time() + 6
        while time.time() < end and len(builds()) == n:
            time.sleep(0.2)
        new = builds()[n:]
        check("build: a new tower activated: asked again with its cells too",
              len(new) == 1 and set(new[0]["priority"]["cells"]) == want({3, 4, 7, 12}))
    finally:
        mock.terminate()
        svc.terminate()
    # No module, the game known by its title, a build that fails.
    data = tempfile.mkdtemp(prefix="jinx-companion-abf-")
    sock = os.path.join(data, "companion.sock")
    blog = os.path.join(data, "builds.jsonl")
    env = dict(env, BARRY_APP_DATA=data, COMPANION_SOCKET=sock)
    mock = subprocess.Popen([sys.executable, os.path.join(ROOT, "tools", "fake_botw.py"), "--socket", sock, "--no-module",
                             "--title", "01007EF00011E000", "--assets-fail", "--assets-log", blog], env=env, stdout=subprocess.DEVNULL)
    svc = subprocess.Popen([sys.executable, os.path.join(ROOT, "app", "service.py")], env=env, stdout=subprocess.DEVNULL)
    try:
        time.sleep(0.8)
        ws = WS(port, token)
        f = ws.until(lambda m: m.get("kind") == "assetsBuild" and m["state"] == "failed", timeout=15)
        b = builds()
        check("build: with no module, the game known by its title: asked all the same (no player, no priority)",
              len(b) >= 1 and b[0]["schema"] == "botw/1" and "priority" not in b[0])
        check("build: a failure reaches the window as one clear message",
              f["message"] == "The map pictures could not be read." and f["reason"] == "build")
    finally:
        mock.terminate()
        svc.terminate()


def totk_assets_unit(check):
    """service.py for totk/1: the priority per layer (the regions on the surface and in the sky, the lit
    Lightroots' circles in the Depths, the player's surroundings on the player's layer), when it is sent again,
    and the build's percentage over the layers' parts."""
    data = tempfile.mkdtemp(prefix="jinx-companion-tku-")
    svc = load_service(data)
    cc = lambda circles, lit, r: sorted(svc.near_first(svc.circle_cells(circles, lit, r), None))
    lr = [{"id": "LR1", "x": -700, "z": 1200}, {"id": "LR2", "x": 2600, "z": 900}]
    check("depths: a lit circle's cells, more than its edge; 450 units without a radius; an unlit one none",
          cc(lr, {"LR1"}, None) == ["D-5", "D-6", "E-5", "E-6"] and cc(lr, {"LR1"}, 200) == ["E-6"]
          and cc(lr, set(), None) == [] and cc(lr, {"LR2", "X"}, None) == ["H-5", "H-6", "I-5", "I-6"])
    cells = lambda *idx: "".join("1" if i in idx[:1] else "2" if i in idx[1:] else "0" for i in range(120))
    regions = [{"id": "rg:%02d" % n, "cells": cells(n, 100 + n) if n in (1, 3) else "0" * 120, "polygons": []} for n in range(1, 16)]
    rv = {"sky": {"regions": regions}, "surface": {"regions": regions},
          "depths": {"kind": "circles", "radius": None, "circles": lr, "labels": []}}
    nomask = {"sky": None, "surface": None, "depths": None}
    pl = svc.priority_layers
    check("layers: the activated regions on the surface and in the sky alike, the lit circles in the Depths, nearest first",
          pl(1 | 4, {"LR1"}, (1, 0), "depths", rv, nomask)
          == {"sky": ["A-0", "C-0", "E-8", "G-8"], "surface": ["A-0", "C-0", "E-8", "G-8"], "depths": ["D-5", "E-5", "D-6", "E-6"]})
    check("layers: nothing unlocked yet: the player's cell and its 8 neighbors on the player's layer only",
          pl(0, frozenset(), (4, 6), "sky", rv, nomask) == {"sky": ["D-6", "C-5", "D-5", "E-5", "C-6", "E-6", "C-7", "D-7", "E-7"]})
    got = pl(4, frozenset(), (4, 6), "depths", rv, nomask)
    check("layers: no Lightroot lit while the player is in the Depths: the surroundings there, the regions above",
          len(got["depths"]) == 9 and got["depths"][0] == "D-6" and got["surface"] == got["sky"] == ["G-8", "C-0"])
    check("layers: a layer without regions.json takes its tiles_cells masks; no reveal files at all: nothing there",
          pl(2, frozenset(), None, "surface", {"sky": None, "surface": {"regions": regions}, "depths": None},
             {"sky": {"H-4": 3, "B-9": 1}, "surface": None, "depths": None}) == {"sky": ["H-4"]})
    # The request itself: what goes to JiNX, and when again.
    tk = os.path.join(data, "totk-1")
    for lid in ("sky", "surface", "depths"):
        os.makedirs(os.path.join(tk, lid))
    for lid in ("sky", "surface"):
        write_json(os.path.join(tk, lid, "regions.json"), {"version": 1, "regions": [
            {"id": r["id"], "cells": r["cells"], "polygons": [[0, 0, 1, 0, 1, 1]]} for r in regions]})
        write_json(os.path.join(tk, lid, "labels.json"), {"version": 1, "labels": []})
    write_json(os.path.join(tk, "depths", "reveal.json"), {"version": 1, "kind": "circles", "radius": None, "circles": lr})
    svc.ACTIVE["schema"] = "totk/1"
    sent = []
    b = svc.AssetBuild(sent.append, None)
    b.start({"type": "hello", "schema": "totk/1"})
    state = lambda layer, x=-1033, towers=(3,), lit=("LR1",): {
        "player": {"x": x, "z": 1792, "layer": layer},
        "map": {"regions": [{"id": "rg:%02d" % n, "revealed": n in towers} for n in range(1, 16)],
                "points": [{"id": "LR1", "unlocked": "LR1" in lit}, {"id": "LR2", "discovered": "LR2" in lit},
                           {"id": "Shrine_X", "unlocked": True}]}}
    b.note_state(state("surface"))
    n1 = len(sent)
    b.note_state({"player": {"x": -1020, "z": 1790, "layer": "surface"}})
    b.note_state(state("surface"))
    n2 = len(sent)
    b.note_state({"player": {"x": -1020, "z": 1790, "layer": "sky"}})
    b.note_state(state("sky", lit=("LR1", "LR2")))
    b.note_state({"player": {"x": -1020, "z": 1790, "layer": "nowhere"}})
    check("request: totk/1 into the game's folder; at the hello before any state no priority",
          sent[0]["schema"] == "totk/1" and sent[0]["out"] == os.path.abspath(tk) and "priority" not in sent[0])
    p1 = sent[1].get("priority") or {}
    check("request: the player's layer, the region cells on the surface and in the sky, the lit circle's in the Depths",
          n1 == 2 and p1.get("layer") == "surface" and p1["layers"]["surface"] == p1["layers"]["sky"] == ["G-8", "C-0"]
          and p1["layers"]["depths"] == ["D-6", "D-5", "E-5", "E-6"])
    check("request: not again while only the player moves (or the same state comes again)", n2 == 2)
    check("request: again when the layer changes, again when a Lightroot is lit, not for an unknown layer",
          len(sent) == 4 and sent[2]["priority"]["layer"] == "sky" and sent[2]["priority"]["layers"] == p1["layers"]
          and set(sent[3]["priority"]["layers"]["depths"]) == {"D-5", "D-6", "E-5", "E-6", "H-5", "H-6", "I-5", "I-6"})
    bw = svc.AssetBuild(sent.append, None)
    bw.schema = "botw/1"
    check("request: BotW's has no layers", not bw.layered() and b.layered())
    b.groups.add(svc.build_group("surface/tiles"))
    b.parts["surface/tiles"] = 1.0
    first = b.overall()
    b.groups.add(svc.build_group("depths/tiles_hidden"))
    check("percent: totk/1's parts per layer, weighted (the surface's tiles alone: 37%), never going back",
          first == 37 and b.overall() == 37 and svc.build_group("sky/tiles_cells") == "reveal" and svc.build_group("points") is None)
    mv = open(os.path.join(ROOT, "app", "MapView.qml")).read()
    check("tiles: a Depths circle's tile that failed tries again too, with ?v=<stamp> on it alone",
          "lit.status !== Image.Error" in mv and "view.circleTried[lit.file] = view.tileStamp" in mv
          and 'source: file + (v ? "?v=" + v : "")' in mv)


def totk_assets_e2e(check):
    """fake_totk.py playing JiNX's asset builder for totk/1 through the service: the per-layer priority, its
    refresh when the files arrive, the layer changes, a Lightroot is lit and a tower activated, the window's
    progress, and a failure with no module."""
    data = tempfile.mkdtemp(prefix="jinx-companion-tka-")
    sock = os.path.join(data, "companion.sock")
    blog = os.path.join(data, "builds.jsonl")
    port, token = free_port(), "test-token"
    env = dict(os.environ, BARRY_SERVICE_PORT=str(port), BARRY_SERVICE_TOKEN=token,
               BARRY_APP_DATA=data, COMPANION_SOCKET=sock)
    mock = subprocess.Popen([sys.executable, os.path.join(ROOT, "tools", "fake_totk.py"), "--socket", sock,
                             "--assets", "--assets-log", blog, "--assets-step", "0.2"], env=env, stdout=subprocess.DEVNULL)
    svc = subprocess.Popen([sys.executable, os.path.join(ROOT, "app", "service.py")], env=env, stdout=subprocess.DEVNULL)
    builds = lambda: [json.loads(l) for l in open(blog)] if os.path.exists(blog) else []
    out = os.path.join(data, "totk-1")

    def wait_new(n, timeout=6):
        end = time.time() + timeout
        while time.time() < end and len(builds()) == n:
            time.sleep(0.2)
        time.sleep(0.5)
        return builds()[n:]
    try:
        time.sleep(0.8)
        ws = WS(port, token)
        ws.send({"v": 1, "type": "hello", "client": "selftest", "clientVersion": "0", "schemas": ["totk/1"]})
        got, end = [], time.time() + 40
        while time.time() < end:
            m = ws.recv()
            if m["type"] != "state":
                got.append(m)
            if m.get("kind") == "assetsBuild" and m["state"] in ("done", "failed"):
                end = min(end, time.time() + 3.5)
        b = builds()
        check("totk build: asked at the connection, for totk/1, into totk-1 (not a layer's folder)",
              len(b) >= 3 and all(x["schema"] == "totk/1" and x["out"] == out for x in b))
        check("totk build: before the regions exist, the player's cell (D-6) and its 8 neighbors on the surface",
              (b[1].get("priority") or {}) == {"layer": "surface", "layers": {
                  "surface": ["D-6", "C-5", "D-5", "E-5", "C-6", "E-6", "C-7", "D-7", "E-7"]}})
        with open(os.path.join(out, "surface", "regions.json")) as fh:
            regs = json.load(fh)["regions"]
        with open(os.path.join(out, "depths", "reveal.json")) as fh:
            circles = json.load(fh)["circles"]
        want = lambda towers: {"ZABCDEFGHIJK"[i % 12] + "-" + str(i // 12) for rg in regs if int(rg["id"][3:]) in towers
                               for i, ch in enumerate(rg["cells"]) if ch in "12"}
        def lit(ids):
            out = set()
            for c in circles:
                if c["id"] in ids:
                    for i in range(120):
                        x0, z0 = -6000 + i % 12 * 1000, -5000 + i // 12 * 1000
                        dx, dz = max(x0 - c["x"], 0, c["x"] - x0 - 1000), max(z0 - c["z"], 0, c["z"] - z0 - 1000)
                        if dx * dx + dz * dz < 450 * 450:
                            out.add("ZABCDEFGHIJK"[i % 12] + "-" + str(i // 12))
            return out
        pr = b[-1]["priority"]
        check("totk build: with the files, the activated regions' cells on the surface and in the sky (the player's first)",
              pr["layer"] == "surface" and set(pr["layers"]["surface"]) == want({3, 6, 9, 13}) == set(pr["layers"]["sky"])
              and pr["layers"]["surface"][0] == "D-6")
        check("totk build: and in the Depths the cells of the lit Lightroots' circles",
              set(pr["layers"]["depths"]) == lit({"Lightroot_Slate", "Lightroot_Thorn", "Lightroot_Umber"}) and len(circles) == 3)
        bad = [m for m in got if m["type"] in ("ack", "result") or str(m.get("kind", "")).startswith("assets.")]
        prog = [m for m in got if m.get("kind") == "assetsBuild"]
        pcts = [m["percent"] for m in prog if m["state"] == "building"]
        check("totk build: JiNX's messages stay in the service; the window hears one rising percent, then done",
              not bad and len(pcts) >= 3 and pcts == sorted(pcts) and pcts[-1] > pcts[0] and prog[-1]["state"] == "done"
              and prog[-1]["percent"] == 100 and all(m["game"] == "totk/1" for m in prog)
              and any("/" in (m.get("part") or "") for m in prog))
        ass = [m for m in got if m.get("kind") == "assets" and m.get("game") == "totk/1"]
        stamps = [m["tilesStamp"] for m in ass]
        check("totk build: every layer's meta.json reaches the window, and the tiles' stamp moves",
              ass and all(ass[-1]["layers"][l]["tiles"] and ass[-1]["layers"][l]["hidden"] for l in ("sky", "surface", "depths"))
              and ass[-1]["layers"]["sky"]["cells"] and len(set(stamps)) >= 2 and stamps == sorted(stamps))
        rv = {m["layer"]: m["reveal"] for m in got if m.get("kind") == "reveal" and m.get("reveal")}
        check("totk build: each layer's reveal reaches the window (regions above, circles in the Depths)",
              len(rv.get("surface", {}).get("regions", [])) == 15 and len(rv.get("sky", {}).get("regions", [])) == 15
              and rv.get("depths", {}).get("kind") == "circles")
        n = len(builds())
        ws.send({"v": 1, "type": "mock", "set": {"layer": "depths"}})
        new = wait_new(n)
        check("totk build: the player goes to the Depths: asked again with that layer first, the cells the same",
              len(new) == 1 and new[0]["priority"]["layer"] == "depths" and new[0]["priority"]["layers"] == pr["layers"])
        n = len(builds())
        ws.send({"v": 1, "type": "mock", "set": {"lightroots": ["Lightroot_Slate"]}})
        new = wait_new(n)
        check("totk build: the lit Lightroots change: asked again with their circles' cells",
              len(new) == 1 and set(new[0]["priority"]["layers"]["depths"]) == lit({"Lightroot_Slate"}))
        n = len(builds())
        ws.send({"v": 1, "type": "mock", "set": {"towers": [3, 6, 9, 13, 1]}})
        new = wait_new(n)
        check("totk build: a tower activated: asked again with its region on the surface and in the sky",
              len(new) == 1 and set(new[0]["priority"]["layers"]["sky"]) == want({1, 3, 6, 9, 13})
              == set(new[0]["priority"]["layers"]["surface"]))
    finally:
        mock.terminate()
        svc.terminate()
    data = tempfile.mkdtemp(prefix="jinx-companion-tkf-")
    sock = os.path.join(data, "companion.sock")
    blog = os.path.join(data, "builds.jsonl")
    env = dict(env, BARRY_APP_DATA=data, COMPANION_SOCKET=sock)
    mock = subprocess.Popen([sys.executable, os.path.join(ROOT, "tools", "fake_totk.py"), "--socket", sock, "--no-module",
                             "--title", "0100F2C0115B6000", "--assets-fail", "--assets-log", blog], env=env, stdout=subprocess.DEVNULL)
    svc = subprocess.Popen([sys.executable, os.path.join(ROOT, "app", "service.py")], env=env, stdout=subprocess.DEVNULL)
    try:
        time.sleep(0.8)
        ws = WS(port, token)
        f = ws.until(lambda m: m.get("kind") == "assetsBuild" and m["state"] == "failed", timeout=15)
        b = builds()
        check("totk build: with no module, the game known by its title: asked all the same, into totk-1",
              len(b) >= 1 and b[0]["schema"] == "totk/1" and b[0]["out"] == os.path.join(data, "totk-1") and "priority" not in b[0])
        check("totk build: a failure reaches the window as one clear message",
              f["message"] == "The map pictures could not be read." and f["game"] == "totk/1")
    finally:
        mock.terminate()
        svc.terminate()


# ---------------------------------------------------------------- games and layers

def load_service(data):
    os.environ["BARRY_APP_DATA"] = data
    spec = importlib.util.spec_from_file_location("jinx_companion_service_g", os.path.join(ROOT, "app", "service.py"))
    svc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(svc)
    return svc


def games_unit(check):
    """service.py: a game's data folder, and BotW's files moved into botw-1/ once."""
    data = tempfile.mkdtemp(prefix="jinx-companion-mig-")
    for n in ("theme", "icons", "tiles", "tiles_hidden", "tiles_cells"):
        os.makedirs(os.path.join(data, n))
        with open(os.path.join(data, n, "meta.json"), "w") as fh:
            fh.write("{}")
    for n in ("points.json", "items.json", "recipes.json", "regions.json", "labels.json"):
        with open(os.path.join(data, n), "w") as fh:
            fh.write(n)
    with open(os.path.join(data, "settings.ini"), "w") as fh:
        fh.write("[General]\n")
    svc = load_service(data)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        moved = svc.migrate_legacy()
    left = sorted(os.listdir(data))
    check("games: BotW's files are moved into botw-1/ (a move, nothing left behind)", moved == 10 and left == ["botw-1", "settings.ini"]
          and sorted(os.listdir(os.path.join(data, "botw-1"))) == sorted(svc.LEGACY))
    check("games: the app's own settings stay where they are", "settings.ini" in left)
    with contextlib.redirect_stdout(io.StringIO()):
        again = svc.migrate_legacy()
    check("games: running the migration again does nothing", again == 0 and sorted(os.listdir(data)) == left)
    with open(os.path.join(data, "points.json"), "w") as fh:     # a stray old file next to a migrated one
        fh.write("new")
    with contextlib.redirect_stdout(io.StringIO()):
        svc.migrate_legacy()
    with open(os.path.join(data, "botw-1", "points.json")) as fh:
        kept = fh.read()
    check("games: a file already in botw-1/ is never overwritten", kept == "points.json" and os.path.exists(os.path.join(data, "points.json")))
    check("games: each game has its own folder and layers",
          svc.gdir("botw/1") == os.path.join(data, "botw-1") and svc.gdir("totk/1") == os.path.join(data, "totk-1")
          and [l for l, _ in svc.ldirs("botw/1")] == ["surface"] and svc.ldirs("botw/1")[0][1] == svc.gdir("botw/1")
          and [l for l, _ in svc.ldirs("totk/1")] == ["sky", "surface", "depths"]
          and svc.ldirs("totk/1")[0][1] == os.path.join(data, "totk-1", "sky"))
    check("games: a fresh data folder starts on BotW", svc.load_active() == "botw/1")
    pj = {"version": 1, "points": [{"id": "A1", "type": "lightroot", "name": "L", "x": 1, "y": 0, "z": 2, "travel": True, "layer": "depths"},
                                   {"id": "A2", "type": "sky_island", "name": "S", "x": 1, "y": 0, "z": 2, "travel": True, "layer": "Sky Island"},
                                   {"id": "A3", "type": "shrine", "name": "H", "x": 1, "y": 0, "z": 2, "travel": True}]}
    path = os.path.join(data, "p.json")
    write_json(path, pj)
    pts, _ = svc.load_points(path)
    check("games: a point keeps a well-formed layer, a bad one is dropped", [p.get("layer") for p in pts] == ["depths", None, None])


def profiles_unit(check):
    """app/Profiles.js and the zoom memory in app/MapZoom.js, under node."""
    P = lambda fn, *a: node_call(fn, *a, lib="Profiles.js")
    svc_builds = load_service(tempfile.mkdtemp(prefix="jinx-companion-b-")).BUILDS
    bw, tk = P("profile", "botw/1"), P("profile", "totk/1")
    check("profiles: botw/1, totk/1 and mk8dx/1, nothing else", P("schemas") == ["botw/1", "totk/1", "mk8dx/1"] and P("profile", "nope/1") is None
          and P("profileOrDefault", "nope/1")["schema"] == "botw/1")
    check("profiles: each profile names its pack (zelda) and its title id (the service's BUILDS)",
          bw["pack"] == "zelda" and tk["pack"] == "zelda" and bw["titleId"] == svc_builds["botw/1"] and tk["titleId"] == svc_builds["totk/1"]
          and P("packSource", bw) == "games/zelda/ZeldaPack.qml" and P("packSource", tk) == "games/zelda/ZeldaPack.qml")
    # What the app shows per running game (Companion.profile = Profiles.resolve): a profile by schema, else by title id before
    # the module speaks, else the neutral state (no pack) for a game no profile knows; no game running = today's behavior.
    hi = lambda schema, tid: {"type": "hello", "schema": schema, "title": None if tid is None else {"id": tid, "version": "1.9"}}
    R = lambda hello, last=None: P("resolve", hello, last)
    neutral = R(hi(None, "0123456789ABCDEF"))
    check("profiles: an unknown running title shows the neutral state (no pack, no tabs, never BotW's look)",
          neutral["pack"] == "" and neutral["schema"] == "" and neutral["views"] == [] and P("packSource", neutral) == ""
          and P("versionMatches", neutral, "9.9"))
    mk = P("profile", "mk8dx/1")
    check("profiles: mk8dx/1 is the race pack: title id (the service's BUILDS), target 4.0, dir mk8dx-1, no tabs and no Zelda parts",
          mk["pack"] == "mk8dx" and mk["titleId"] == svc_builds["mk8dx/1"] == "0100152000022000" and mk["target"] == "4.0"
          and mk["dir"] == "mk8dx-1" and mk["views"] == [] and mk["categories"] == {} and mk["pointKinds"] == {} and mk["status"] == []
          and mk["pinEdit"] is False and mk["mirrorFlipsMap"] is True and len(mk["layers"]) == 1
          and P("packSource", mk) == "games/mk8dx/RacePack.qml" and P("packSource", P("profile", "botw/1")) == "games/zelda/ZeldaPack.qml")
    check("profiles: the MK8DX title id picks its profile before its module has said hello (any case); with its module too",
          R(hi(None, "0100152000022000"))["schema"] == "mk8dx/1" and R(hi(None, "0100152000022000".lower()))["schema"] == "mk8dx/1"
          and R(hi("mk8dx/1", "mock"))["schema"] == "mk8dx/1" and R(None, "mk8dx/1")["schema"] == "mk8dx/1"
          and R(hi("totk/1", "0100152000022000"))["schema"] == "totk/1")
    check("profiles: the version gate for mk8dx/1 is 4.0 (the game's 4.0.1 passes, 4.1 and 40.0 do not)",
          P("versionMatches", mk, "4.0.1") and P("versionMatches", mk, "4.0") and not P("versionMatches", mk, "4.1.0")
          and not P("versionMatches", mk, "40.0.1") and not P("versionMatches", mk, "3.0.1") and P("versionMatches", mk, None))
    check("profiles: the neutral profile stays packless (mirrorFlipsMap false)", neutral["mirrorFlipsMap"] is False)
    check("profiles: a running game's title id picks its profile before its module has said hello (any case)",
          R(hi(None, "01007EF00011E000"))["schema"] == "botw/1" and R(hi(None, "0100f2c0115b6000"))["schema"] == "totk/1"
          and R(hi("totk/1", "mock"))["schema"] == "totk/1")
    check("profiles: with no game running the service's last game stays, else the default",
          R(None)["schema"] == "botw/1" and R(hi(None, None))["schema"] == "botw/1" and R(None, "totk/1")["schema"] == "totk/1"
          and R(None, "nope/1")["schema"] == "botw/1")
    mq = open(os.path.join(ROOT, "app", "main.qml")).read()
    zp = open(os.path.join(ROOT, "app", "games", "zelda", "ZeldaPack.qml")).read()
    check("profiles: main.qml loads the pack by the profile's (Loader), the Zelda views live in ZeldaPack, the neutral cover says so",
          "Profiles.packSource(link.profile)" in mq and "MapView {" not in mq and "InventoryView {" not in mq
          and all(x in zp for x in ("MapView {", "InventoryView {", "RecipesView {")) and "This game has no companion\"" in mq)
    check("profiles: target versions 1.9 and 1.4", bw["target"] == "1.9" and tk["target"] == "1.4")
    check("profiles: the Zelda profiles' tabs, layers and pack are untouched by the third game",
          [v["id"] for v in bw["views"]] == ["map", "inventory", "recipes"] and "mirrorFlipsMap" not in bw)
    vm = lambda prof, v: P("versionMatches", prof, v)
    check("profiles: the version gate is major.minor", vm(bw, "1.9") and vm(bw, "1.9.0") and vm(tk, "1.4.3") and not vm(bw, "1.90")
          and not vm(tk, "1.40.1") and not vm(tk, "1.3.9") and vm(bw, None) and vm(bw, ""))
    check("profiles: BotW is one layer (no switcher), TotK has Sky / Surface / Depths",
          [l["id"] for l in bw["layers"]] == ["surface"] and [l["name"] for l in tk["layers"]] == ["Sky", "Surface", "Depths"])
    check("profiles: BotW's tabs and categories are the app's own", [v["id"] for v in bw["views"]] == ["map", "inventory", "recipes"]
          and list(bw["categories"]) == ["weapons", "bows", "arrows", "shields", "armor", "materials", "food", "key"])
    check("profiles: TotK adds a Zonai devices category", "devices" in tk["categories"] and tk["categories"]["devices"] == "Zonai")
    check("profiles: BotW's category row has the game's eight slots, TotK's nine", P("categorySlots", 8) == 8 and P("categorySlots", 9) == 9)
    # BotW's map points as they were before the profiles: towers always, shrines from 1.6x, the rest from 3.2x.
    shown = lambda t, z: P("kindShown", bw, t, z, 0.1)
    check("profiles: BotW point kinds show as before",
          all(shown(t, 0.1) for t in ("tower", "divine_beast", "travel_medallion")) and not shown("shrine", 0.15) and shown("shrine", 0.17)
          and not shown("stable", 0.31) and shown("stable", 0.33) and not shown("whatever", 0.31) and shown("whatever", 0.33))
    sizes = {t: P("kindOf", bw, t)["size"] for t in ("tower", "divine_beast", "shrine", "stable", "village", "landmark", "travel_medallion", "x")}
    check("profiles: BotW point sizes as before", sizes == {"tower": 62, "divine_beast": 62, "shrine": 52, "stable": 44, "village": 44,
                                                          "landmark": 44, "travel_medallion": 44, "x": 44})
    check("profiles: a kind the profile lacks shows with its own name", P("kindOf", bw, "castle")["name"] == "castle")
    check("profiles: TotK names its own kinds", P("kindOf", tk, "tower")["name"] == "Skyview Tower" and P("kindOf", tk, "lightroot")["name"] == "Lightroot")
    pts = [{"id": "a", "layer": "sky"}, {"id": "b"}, {"id": "c", "layer": "depths"}, {"id": "d", "layer": "mars"}]
    ids = lambda prof, layer: [p["id"] for p in P("pointsOn", prof, pts, layer)]
    check("profiles: points per layer (none = the first layer, an unknown layer = the first)",
          ids(tk, "sky") == ["a", "b", "d"] and ids(tk, "surface") == [] and ids(tk, "depths") == ["c"])
    check("profiles: with one layer every point is shown", ids(bw, "surface") == ["a", "b", "c", "d"])
    check("profiles: the layer of the player", P("layerId", tk, {"layer": "depths"}) == "depths" and P("layerId", tk, {}) == "sky"
          and P("layerId", bw, {"x": 1}) == "surface")
    # totk/1: pins that can't be changed, regions with no layer, no bounds in the state
    check("profiles: both games let the app place and remove pins, and the help says so",
          bw["pinEdit"] is True and tk["pinEdit"] is True and "pin" in tk["mapHelp"].lower() and "pin" in bw["mapHelp"].lower())
    check("profiles: TotK's pin icons are the six colors, then the ten stamps",
          tk["pinIcons"] == ["red", "blue", "yellow", "green", "purple", "lightblue", "stamp_sword", "stamp_pot", "stamp_human",
                             "stamp_rhombus", "stamp_heart", "stamp_star", "stamp_treasurebox", "stamp_skull", "stamp_leaf", "stamp_ore"])
    check("profiles: TotK's temples are like BotW's Divine Beasts (always shown, same size)",
          P("kindOf", tk, "temple")["name"] == "Temple" and P("kindShown", tk, "temple", 0.1, 0.1) and P("kindOf", tk, "temple")["size"] == 62)
    check("profiles: pin_place carries the layer when there are several",
          P("placeArgs", tk, "depths", 1.4, 2.6, "stamp_ore") == {"x": 1, "z": 3, "icon": "stamp_ore", "layer": "depths"}
          and P("placeArgs", bw, "surface", 1, 2, "red") == {"x": 1, "z": 2, "icon": "red"})
    check("profiles: a stamp without game art is drawn with a line icon of its picture",
          P("pinGlyph", "stamp_treasurebox") == "chest" and P("pinGlyph", "stamp_star") == "star" and P("pinGlyph", "stamp_0") == "stamp_0"
          and P("pinGlyph", "red") == "red")
    cats = [{"id": "weapons"}, {"id": "bows", "visible": False}, {"id": "food", "visible": True}]
    sc = lambda c, m: [x["id"] for x in P("shownCategories", c, m)]
    check("tabs: `visible: false` hides a tab; no field = shown", sc(cats, None) == ["weapons", "food"])
    check("tabs: with the menu open only the tabs it lists", sc(cats, {"page": "food", "visibleTabs": ["food"]}) == ["food"]
          and sc(cats, {"page": "food"}) == ["weapons", "food"] and sc(cats, {"visibleTabs": ["weapons", "bows"]}) == ["weapons"])
    check("tabs: never none", sc([{"id": "a", "visible": False}], None) == ["a"] and P("shownCategories", None, None) == [])
    pts2 = [{"id": "Shrine_Dune", "x": -600, "z": 1300, "layer": "surface", "name": "Dune Shrine"}, {"id": "X"}]
    pl = {"x": 12, "z": -40, "layer": "depths", "facing": 90, "interior": True, "place": "Shrine_Dune"}
    spot = P("playerSpot", tk, pl, {"points": pts2})
    check("interior: the player stands at the shrine's point on its layer, facing kept",
          spot["x"] == -600 and spot["z"] == 1300 and spot["layer"] == "surface" and spot["facing"] == 90 and spot["region"] == "Dune Shrine"
          and spot["area"] == "overworld")
    nospot = P("playerSpot", tk, dict(pl, place="Nope"), {"points": pts2})
    check("interior: a shrine the map does not know -> no place on the map (the game's coordinates are never drawn)",
          nospot["area"] == "interior" and P("playerSpot", tk, pl, None)["area"] == "interior")
    out = {"x": 1, "z": 2, "layer": "sky", "interior": False}
    check("interior: outside the player is as the game sent it", P("playerSpot", tk, out, {"points": pts2}) == out
          and P("playerSpot", tk, None, None) is None and P("playerSpot", bw, {"x": 1, "z": 2}, None) == {"x": 1, "z": 2})
    pins = [{"id": "a", "layer": "sky"}, {"id": "b"}, {"id": "c", "layer": "depths"}]
    check("profiles: pins per layer, all of them with one layer",
          [q["id"] for q in P("pinsOn", tk, pins, "sky")] == ["a", "b"] and [q["id"] for q in P("pinsOn", tk, pins, "depths")] == ["c"]
          and [q["id"] for q in P("pinsOn", bw, pins, "surface")] == ["a", "b", "c"] and P("pinsOn", tk, None, "sky") == [])
    rgs = [{"id": "rg:01", "revealed": True}, {"id": "rg:02", "revealed": False, "layer": "depths"}]
    check("profiles: a region with no layer counts on every layer, one that names a layer on its own",
          [r["id"] for r in P("regionsOn", tk, rgs, "sky")] == ["rg:01"] and [r["id"] for r in P("regionsOn", tk, rgs, "depths")] == ["rg:01", "rg:02"]
          and [r["id"] for r in P("regionsOn", bw, rgs, "surface")] == ["rg:01", "rg:02"] and P("regionsOn", tk, None, "sky") == [])
    check("profiles: the map's bounds are the state's, else the profile's, else BotW's",
          P("boundsOf", tk, {"bounds": [1, 2, 3, 4]}) == [1, 2, 3, 4] and P("boundsOf", tk, {"points": []}) == tk["bounds"]
          and P("boundsOf", bw, {}) == [-6000, -5000, 6000, 5000] and P("boundsOf", bw, None) == [-6000, -5000, 6000, 5000])
    # zoom memory
    Z = lambda fn, *a: node_call(fn, *a, lib="MapZoom.js")
    t = Z("store", "{}", "totk/1/sky", 0.4)
    t = Z("store", t, "totk/1/depths", 2.5)
    check("zoom per layer: each game and layer keeps its own", Z("lookup", t, "totk/1/sky", 0) == 0.4 and Z("lookup", t, "totk/1/depths", 0) == 2.5
          and Z("lookup", t, "totk/1/surface", 0) == 0 and Z("lookup", t, "botw/1/surface", 0) == 0)
    check("zoom per layer: the key", Z("key", "totk/1", "sky") == "totk/1/sky")
    check("zoom per layer: what an older version saved stands for BotW's map until saved again",
          Z("lookup", "{}", "botw/1/surface", 1.7) == 1.7 and Z("lookup", "{}", "totk/1/surface", 1.7) == 0
          and Z("lookup", Z("store", "{}", "botw/1/surface", 0.9), "botw/1/surface", 1.7) == 0.9)
    check("zoom per layer: a broken table starts over", Z("lookup", "not json", "totk/1/sky", 0) == 0
          and Z("lookup", Z("store", "[1]", "totk/1/sky", 0.5), "totk/1/sky", 0) == 0.5)
    # the QML
    mv = open(os.path.join(ROOT, "app", "MapView.qml")).read()
    cq = open(os.path.join(ROOT, "app", "Companion.qml")).read()
    mq = open(os.path.join(ROOT, "app", "main.qml")).read()
    check("layers: the switcher is shown only for a profile with more than one layer", "visible: view.profile.layers.length > 1" in mv
          and "onTapped: view.showLayer(" in mv)
    mc = open(os.path.join(ROOT, "app", "MapCard.qml")).read()
    check("pins: a game that lets the app change none has no hold-to-place and no Remove button",
          "if (!view.profile.pinEdit) return" in mv and "card.kind === \"pin\" && card.pinEdit" in mc and "pinEdit && focusIndex === 0" in mc)
    check("pins: the map draws the pins of the layer shown, a missing area counts as on the map",
          "Profiles.pinsOn(" in mv and "model: view.pins" in mv and "player.area === undefined" in mv and "playerOnMap" in mv)
    check("layers: the map goes with the player to another layer", "onPlayerLayerChanged" in mv and "playerHere" in mv)
    check("layers: the map's rules hold (pinch zoom only, no zoom, locate or close buttons, off-screen marker)",
          "PanZoomArea {" in mv and 'g: "plus"' not in mv and '"target"' not in mv and 'kind: "close"' not in mv and "Edge.edgeMarker(" in mv)
    check("layers: one layer's zoom is remembered under the game and layer", "Zoom.key(link.schema, layerId)" in mv and "zoomRemembered" in mv
          and "Zoom.store(" in mq)
    check("layers: the reveal and the tiles come from the layer shown", "link.reveals[layerId]" in mv and "layerAssets" in mv)
    # touch is Barry Launcher's (Barry.Input, GESTURES.md): no touch math in the app
    qmls = {f: open(os.path.join(ROOT, "app", f)).read() for f in os.listdir(os.path.join(ROOT, "app")) if f.endswith(".qml")}
    check("touch: the map is Barry.Input's PanZoomArea (taps and holds come from it), no handlers or math of its own",
          "import Barry.Input" in mv and "PanZoomArea {" in mv and "onTapped: (x, y) =>" in mv and "onLongPressed: (x, y) =>" in mv
          and "pz.mapToContent(x, y)" in mv and "pinchSettle" not in mv and "activeScale" not in mv)
    check("touch: no app QML has its own pan, pinch, wheel or drag handling",
          not any(w in t for t in qmls.values() for w in ("PinchHandler", "DragHandler", "WheelHandler", "PointHandler", "MultiPointTouchArea", "flickDeceleration")))
    views = {f: t for f, t in qmls.items() if re.search(r"^\s*(Flickable|ListView|GridView) \{", t, re.M)}
    check("touch: every list and grid scrolls by Barry.Input's TouchScroll",
          views and all("import Barry.Input" in t and len(re.findall(r"^\s*TouchScroll \{", t, re.M)) == len(re.findall(r"^\s*(?:Flickable|ListView|GridView) \{", t, re.M))
                        for t in views.values()))
    code = lambda t: re.sub(r"//.*", "", t)          # the comments may name a game
    check("games: no game is hard-coded in the connection or the views", "botw" not in code(cq).lower() and "1.9" not in code(cq)
          and "botw" not in code(mv).lower() and "botw" not in code(mq).lower() and "Zoom.LEGACY_KEY" not in mv)


def totk_shape_unit(check):
    """tools/fake_totk.py's state against the shape the module speaks (docs/PROTOCOL-TOTK.md)."""
    spec = importlib.util.spec_from_file_location("fake_totk_unit", os.path.join(ROOT, "tools", "fake_totk.py"))
    ft = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ft)
    g = ft.Game()
    p = g.payload(["player", "status", "map", "inventory"])
    check("totk shape: the player has a layer and no area or region",
          set(p["player"]) == {"x", "y", "z", "facing", "layer", "interior"} and p["player"]["layer"] == "surface"
          and p["player"]["interior"] is False)
    check("totk shape: status is hearts, stamina and rupees; inCombat is always false",
          set(p["status"]) == {"hearts", "heartsMax", "heartsBroken", "extraHearts", "stamina", "staminaMax", "extraStamina",
                               "rupees", "inCombat"} and p["status"]["inCombat"] is False)
    m = p["map"]
    check("totk shape: the map has no bounds", set(m) == {"points", "pins", "pinsMax", "regions", "lightBuds"})
    check("totk shape: points are flag-only, keyed by place name",
          all(set(q) == {"id", "unlocked", "discovered", "cleared", "travel"} and not q["id"].startswith("pt:")
              and re.match(r"^[A-Za-z0-9_@:.#/+\-]{1,128}$", q["id"]) for q in m["points"]))
    check("totk shape: pins and stamps together, ids carry the place, pinsMax is the length",
          all(set(q) == {"id", "kind", "icon", "layer", "x", "z"} and isinstance(q["kind"], int)
              and q["id"] == f"{q['id'].split(':')[0]}:{q['id'].split(':')[1]}:{q['x']}:{q['z']}" for q in m["pins"] if not q.get("fixed"))
          and {q["id"].split(":")[0] for q in m["pins"] if not q.get("fixed")} == {"pin", "stamp"}
          and all(q["icon"] in ft.PIN_COLORS + ft.STAMPS for q in m["pins"] if not q.get("fixed")) and m["pinsMax"] == 6)
    fixed = {q["icon"] for q in m["pins"] if q.get("fixed")}
    check("totk shape: the death marker and the quest markers are fixed pins (no Remove)",
          fixed == {"death", "guide", "challenge"} and all(q["fixed"] is True for q in m["pins"] if q["icon"] in fixed))
    kinds = {q["type"] for q in g.map["points"]}
    check("totk shape: temples, caves and wells are points with discovered and cleared",
          {"temple", "cave", "well"} <= kinds and any(q["type"] == "cave" and q["cleared"] for q in g.map["points"])
          and any(q["type"] == "temple" and not q["unlocked"] for q in g.map["points"]))
    check("totk shape: heartsBroken is quarter hearts within the containers", 0 < p["status"]["heartsBroken"] <= p["status"]["heartsMax"])
    cats0 = p["inventory"]["categories"]
    check("totk shape: every category has `visible`, a hidden one is sent as false",
          all(c["visible"] is True for c in cats0)
          and not [c for c in (lambda gg: (gg.forced.update(hide=["bows"]), gg.payload(["inventory"])["inventory"]["categories"])[1])(ft.Game()) if c["id"] == "bows"][0]["visible"])
    gm = ft.Game()
    gm.forced.update(menu="food", hide=["bows", "shields"])
    mn = gm.payload(["menu"])["menu"]
    check("totk shape: `menu` is null with the pause menu closed, else {page, visibleTabs}",
          g.payload(["menu"])["menu"] is None and mn["page"] == "food" and "bows" not in mn["visibleTabs"] and "food" in mn["visibleTabs"]
          and set(mn) == {"page", "visibleTabs"} and "menu" in gm.state_msg()["payload"])
    gi = ft.Game()
    gi.player.update(interior=True, place="Shrine_Dune")
    check("totk shape: inside a shrine the player carries interior and place", gi.payload(["player"])["player"]["interior"] is True
          and gi.payload(["player"])["player"]["place"] == "Shrine_Dune")
    its0 = [it for c in cats0 for it in c["items"]]
    check("totk shape: items carry `labels` for their actions and a `greyed` state (true or the greyed actions)",
          all(set(it["labels"]) == set(it["actions"]) for it in its0) and any(it.get("greyed") is True for it in its0)
          and any(isinstance(it.get("greyed"), list) for it in its0))
    check("totk shape: regions are {id, revealed}, light buds are kept",
          len(m["regions"]) == 15 and all(set(r) == {"id", "revealed"} and re.match(r"^rg:\d\d$", r["id"]) for r in m["regions"])
          and len(m["lightBuds"]) > 0)
    items = [it for c in p["inventory"]["categories"] for it in c["items"]]
    check("totk shape: items carry no name, held entries are {item, count}", all("name" not in it for it in items)
          and all(it["key"].startswith("item:") for it in items))
    g.inv["held"].append({"item": items[0]["key"], "name": "x", "count": 2})
    check("totk shape: a held entry has no name", g.payload(["inventory"])["inventory"]["held"] == [{"item": items[0]["key"], "count": 2}])
    by = {c["id"]: c["items"] for c in p["inventory"]["categories"]}
    w = by["weapons"][0]
    check("totk shape: durability is {value, extra} with no max, a modifier has a typeHash, a fused part its internal name",
          set(w["durability"]) == {"value", "extra"} and w["fused"] == {"name": "Mock_Wing_Moth"}
          and all(set(it["modifier"]) == {"kind", "value", "typeHash"} for it in items if "modifier" in it)
          and any("modifier" in it for it in items))
    fx = [it for it in by["food"] if "effect" in it]
    check("totk shape: a food effect is {kind, value, duration, level, typeHash, typeName} beside recover (quarter hearts)",
          fx and all(set(it["effect"]) == {"kind", "value", "duration", "level", "typeHash", "typeName"} for it in fx)
          and all(isinstance(it["recover"], int) for it in by["food"]))
    check("totk shape: armor has a level and a dye", all("level" in it and "dye" in it for it in by["armor"]))
    check("totk shape: Zonai devices have no actions at all", by["devices"] and all(it["actions"] == [] for it in by["devices"]))
    check("totk shape: the hold limit is the same five (hold is offered on stackable materials)",
          all("hold" in it["actions"] for it in by["materials"]))
    g.full_points = True
    full = g.payload(["map"])["map"]["points"][0]
    check("totk shape: --full-points adds name, type, layer and position", {"name", "type", "layer", "x", "z"} <= set(full))
    check("totk shape: the hello names the module", ft.Game.MODULE == "totk-companion" and ft.Game.VERSION == "1.4.3")


def totk_e2e(check):
    """The totk/1 stand-in through the service: the game changes the data folder, three layers
    of tiles and reveal, points on each layer (merged by place name from points.json), items named
    from items.json, and travel across layers, the refusals and the errors the module gives."""
    data = tempfile.mkdtemp(prefix="jinx-companion-totk-")
    tk = gd(data, "totk-1")
    for lid in ("sky", "surface", "depths"):
        os.makedirs(os.path.join(tk, lid, "tiles"))
        write_json(os.path.join(tk, lid, "tiles", "meta.json"), {"tileSize": 256, "maxZoom": {"sky": 3, "surface": 5, "depths": 4}[lid]})
    syn_reveal(data, os.path.join(tk, "depths"))
    # The asset tool's part: points.json (ids are the game's place names) and items.json.
    subprocess.run([sys.executable, os.path.join(ROOT, "tools", "fake_totk.py"), "--write-assets", tk], check=True, stdout=subprocess.DEVNULL)
    sock = os.path.join(data, "companion.sock")
    port, token = free_port(), "test-token"
    env = dict(os.environ, BARRY_SERVICE_PORT=str(port), BARRY_SERVICE_TOKEN=token, BARRY_APP_DATA=data, COMPANION_SOCKET=sock)
    mock = subprocess.Popen([sys.executable, os.path.join(ROOT, "tools", "fake_totk.py"), "--socket", sock, "--fight-every", "0"],
                            env=env, stdout=subprocess.DEVNULL)
    svc = subprocess.Popen([sys.executable, os.path.join(ROOT, "app", "service.py")], env=env, stdout=subprocess.DEVNULL)
    mock2 = svc2 = None
    try:
        time.sleep(0.8)
        ws = WS(port, token)
        ws.send({"v": 1, "type": "hello", "client": "selftest", "clientVersion": "0", "schemas": ["botw/1", "totk/1"]})
        hello = ws.until(lambda m: m["type"] == "hello")
        check("totk: hello names totk/1, the module and 1.4.3", hello["schema"] == "totk/1" and hello["title"]["version"] == "1.4.3"
              and hello["module"] == {"name": "totk-companion", "version": "0.1.0", "gameVersion": "1.4.3"})
        a = ws.until(lambda m: m["type"] == "event" and m.get("kind") == "assets" and m.get("game") == "totk/1")
        check("totk: the assets event is the game's, one entry per layer",
              list(a["layers"]) == ["sky", "surface", "depths"] and a["layers"]["sky"]["tiles"]["maxZoom"] == 3
              and a["layers"]["depths"]["tiles"]["maxZoom"] == 4 and a["tiles"] == a["layers"]["sky"]["tiles"]
              and a["layers"]["depths"]["hidden"]["maxZoom"] == 6)
        none = ws.until(lambda m: m["type"] == "event" and m.get("kind") == "reveal" and m.get("layer") == "sky", 5)
        check("totk: a layer with no reveal files gets null", none["reveal"] is None)
        rv = ws.until(lambda m: m["type"] == "event" and m.get("kind") == "reveal" and m.get("layer") == "depths")
        check("totk: a layer's reveal comes with its layer", rv["reveal"] and len(rv["reveal"]["regions"]) == 15)
        st = ws.until(lambda m: m["type"] == "state" and m["full"])
        p = st["payload"]
        layers = {}
        for q in p["map"]["points"]:
            layers.setdefault(q["layer"], []).append(q["type"])
        check("totk: points on three layers, merged by place name", set(layers) == {"sky", "surface", "depths"} and "sky_island" in layers["sky"]
              and "lightroot" in layers["depths"] and "tower" in layers["surface"]
              and all(q["name"] and not q["id"].startswith("pt:") for q in p["map"]["points"]))
        check("totk: the service gives the bounds points.json has, the player has a layer",
              p["map"]["bounds"] == [-5000, -4000, 5000, 4000] and p["player"]["layer"] == "surface" and "area" not in p["player"])
        check("totk: the service keeps the cleared flag, the regions, the light buds and the pins",
              any(q.get("cleared") for q in p["map"]["points"]) and len(p["map"]["regions"]) == 15 and p["map"]["lightBuds"]
              and p["map"]["pinsMax"] == 6 and len(p["map"]["pins"]) > 0 and "menu" in st["payload"] and st["payload"]["menu"] is None)
        check("totk: the service passes temples, caves and wells (temple is a point type)",
              {"temple", "cave", "well"} <= {q["type"] for q in p["map"]["points"]})
        cats = p["inventory"]["categories"]
        w0 = cats[0]["items"][0]
        check("totk: item names come from items.json by key, a fused part by its display name",
              w0["name"] == "Iron Sword" and w0["fused"] == {"name": "Moth Wing"} and cats[7]["items"][0]["name"] == "Fan")
        check("totk: a Zonai devices category, no actions for the devices", [c["id"] for c in cats][-2:] == ["devices", "key"]
              and all(it["actions"] == [] for it in cats[7]["items"]))
        with open(os.path.join(data, "active-game")) as fh:
            check("totk: the service remembers the game", fh.read().strip() == "totk/1")
        seq = st["seq"]
        sky = next(q for q in p["map"]["points"] if q["layer"] == "sky" and q["unlocked"] and q["travel"])
        ws.send({"v": 1, "type": "command", "id": "t1", "basedOn": seq, "action": "travel", "args": {"point": sky["id"]}})
        r = ws.until(lambda m: m["type"] == "result" and m["id"] == "t1")
        s2 = ws.until(lambda m: m["type"] == "state" and m["full"])
        check("totk: travel by place name to a Sky point puts the player on Sky", r["status"] == "done" and s2["payload"]["player"]["layer"] == "sky")
        ws.send({"v": 1, "type": "mock", "set": {"layer": "depths"}})
        s3 = ws.until(lambda m: m["type"] == "state" and "player" in m["payload"] and m["payload"]["player"].get("layer") == "depths")
        check("totk: the player moves to another layer", s3 is not None)
        seq = s3["seq"]

        def cmd(cid, action, args, basedOn=True):
            msg = {"v": 1, "type": "command", "id": cid, "action": action, "args": args}
            if basedOn:
                msg["basedOn"] = seq
            ws.send(msg)
            return ws.until(lambda m: m["type"] == "result" and m["id"] == cid)

        r = cmd("t2", "hold", {"item": "item:Mock_Zonai_Fan|n:1", "count": 2})
        check("totk: a Zonai device can't be held", r["status"] == "refused")
        r = cmd("t3", "drop", {"item": "item:Mock_Zonai_Fan|n:1"})
        check("totk: a Zonai device can't be dropped", r["status"] == "refused")
        npins = len(p["map"]["pins"])
        r = cmd("t4", "pin_place", {"x": 1, "z": 2, "layer": "depths", "icon": "stamp_ore"})
        sp = ws.until(lambda m: m["type"] == "state" and m["full"])
        placed = [q for q in sp["payload"]["map"]["pins"] if q["id"] == "stamp:ore:1:2"]
        check("totk: pin_place puts a stamp on the layer the app named",
              r["status"] == "done" and len(placed) == 1 and placed[0]["layer"] == "depths" and placed[0]["icon"] == "stamp_ore"
              and len(sp["payload"]["map"]["pins"]) == npins + 1)
        seq = sp["seq"]
        r = cmd("t4b", "pin_place", {"x": 5, "z": 6, "layer": "surface", "icon": "purple"})
        sp = ws.until(lambda m: m["type"] == "state" and m["full"])
        check("totk: pin_place puts a colored pin", r["status"] == "done" and any(q["icon"] == "purple" and q["id"].startswith("pin:") for q in sp["payload"]["map"]["pins"]))
        seq = sp["seq"]
        r = cmd("t4c", "pin_place", {"x": 7, "z": 8, "layer": "surface", "icon": "pin"})
        check("totk: an icon the game has not is an error", r["status"] == "error")
        for n in range(3, 8):                              # the sixth colored pin is the last
            r = cmd("t4d%d" % n, "pin_place", {"x": n * 10, "z": 9, "layer": "surface", "icon": "red"})
            if r["status"] != "done":
                break
            seq = ws.until(lambda m: m["type"] == "state" and m["full"])["seq"]
        check("totk: past six colored pins -> pin_limit", r["status"] == "refused" and r.get("reason") == "pin_limit")
        seq = ws.until(lambda m: m["type"] == "state" and m["full"])["seq"]
        r = cmd("t5", "pin_remove", {"pin": "stamp:ore:1:2"})
        sp = ws.until(lambda m: m["type"] == "state" and m["full"])
        check("totk: pin_remove takes the pin away", r["status"] == "done" and not any(q["id"] == "stamp:ore:1:2" for q in sp["payload"]["map"]["pins"]))
        seq = sp["seq"]
        r = cmd("t5b", "pin_remove", {"pin": "death"})
        check("totk: the death marker can't be removed", r["status"] == "refused")
        seq = ws.until(lambda m: m["type"] == "state" and m["full"])["seq"]
        # The new fields move with the mock: inside a shrine, the pause menu open, a tab the game does not show yet.
        ws.send({"v": 1, "type": "mock", "set": {"interior": "Shrine_Dune", "menu": "food", "hide": ["bows"]}})
        si = ws.until(lambda m: m["type"] == "state" and m["payload"].get("menu") is not None)
        sj = si if "inventory" in si["payload"] else ws.until(lambda m: "inventory" in m["payload"])
        pl = ws.until(lambda m: m["type"] == "state" and m["payload"].get("player", {}).get("interior") is True)["payload"]["player"]
        check("totk: the player inside a shrine says which one", pl["place"] == "Shrine_Dune")
        check("totk: the menu section names the page and the tabs", si["payload"]["menu"]["page"] == "food"
              and "bows" not in si["payload"]["menu"]["visibleTabs"])
        check("totk: a category the game does not show yet is `visible: false`",
              [c["visible"] for c in sj["payload"]["inventory"]["categories"] if c["id"] == "bows"] == [False])
        ws.send({"v": 1, "type": "mock", "set": {"interior": None, "menu": None, "hide": None}})
        time.sleep(0.4)
        seq = ws.until(lambda m: m["type"] == "state" and m["payload"].get("menu", 1) is None)["seq"]
        r = cmd("t6", "eat", {"item": "item:Mock_Apple|n:1"}, basedOn=False)
        check("totk: a command without basedOn is an error", r["status"] == "error")
        r = cmd("t7", "eat", {"item": "item:Mock_Pie_Fruit|n:1"})
        s4 = ws.until(lambda m: m["type"] == "state" and m["full"])
        check("totk: eating the pie adds extra hearts", r["status"] == "done" and s4["payload"]["status"]["extraHearts"] == 12
              and s4["payload"]["status"]["hearts"] == 35)
        seq = s4["seq"]
        # Actions not enabled yet: every action answers refused, in the same words.
        ws.send({"v": 1, "type": "mock", "set": {"notEnabled": True}})
        time.sleep(0.3)
        for cid, action, args in (("t8", "eat", {"item": "item:Mock_Apple|n:1"}), ("t9", "equip", {"item": "item:Mock_Blade_Twin|n:1"}),
                                  ("t10", "travel", {"point": sky["id"]})):
            r = cmd(cid, action, args)
            check(f"totk: {action} while not enabled -> refused, 'This action is not enabled yet.'",
                  r["status"] == "refused" and r["message"] == "This action is not enabled yet.")
            seq = ws.until(lambda m: m["type"] == "state" and m["full"])["seq"]
        ws.send({"v": 1, "type": "mock", "set": {"notEnabled": None}})
        time.sleep(0.3)
        r = cmd("t11", "equip", {"item": "item:Mock_Blade_Twin|n:1"})
        check("totk: with the flag off the action works again", r["status"] == "done")
        # A new window finds the service already on totk/1.
        ws2 = WS(port, token)
        first = ws2.until(lambda m: m["type"] == "event" and m.get("kind") == "assets")
        check("totk: a window that connects later gets the game's assets at once", first.get("game") == "totk/1")
        # The other game comes up: its folder and its files, and the reveal of its one layer.
        mock.terminate()
        mock.wait()
        mock2 = subprocess.Popen([sys.executable, os.path.join(ROOT, "tools", "fake_botw.py"), "--socket", sock, "--fight-every", "0"],
                                 env=env, stdout=subprocess.DEVNULL)
        back = ws.until(lambda m: m["type"] == "event" and m.get("kind") == "assets" and m.get("game") == "botw/1", 15)
        check("totk: the other game's assets follow its hello, one layer", list(back["layers"]) == ["surface"])
        # A restart picks the last game up before any hello.
        svc.terminate()
        svc.wait()
        mock2.terminate()
        mock2.wait()
        port2 = free_port()
        env2 = dict(env, BARRY_SERVICE_PORT=str(port2))
        svc2 = subprocess.Popen([sys.executable, os.path.join(ROOT, "app", "service.py")], env=env2, stdout=subprocess.DEVNULL)
        time.sleep(0.8)
        ws3 = WS(port2, token)
        first = ws3.until(lambda m: m["type"] == "event" and m.get("kind") == "assets")
        check("totk: after a restart the service starts on the last game", first.get("game") == "botw/1")
    finally:
        mock.terminate()
        svc.terminate()
        for pr in (mock2, svc2):
            if pr:
                pr.terminate()


def syn_capture(path):
    """A capture of the channel in the real one's shape (JiNX's hello with its keys sorted, then the
    module's one full totk/1 state), with invented items; written to `path`."""
    hello = {"v": 1, "type": "hello", "server": "JiNX-companion", "serverVersion": "1.0.0", "schema": "totk/1",
             "title": {"id": "0000000000000000", "version": "1.4.3", "build": "SYN"},
             "module": {"name": "totk-companion", "version": "0.1.0", "gameVersion": "1.4.3"}}
    cats = [{"id": c, "items": [{"key": f"item:Syn_{c}_{i}|n:1", "category": c, "count": 1, "actions": []} for i in range(n)]}
            for c, n in (("weapons", 2), ("bows", 0), ("arrows", 0), ("shields", 0), ("armor", 1), ("materials", 3),
                         ("food", 0), ("devices", 0), ("key", 1))]
    state = {"v": 1, "type": "state", "schema": "totk/1", "seq": 395, "full": True,
             "payload": {"player": {"x": 1, "y": 2, "z": 3, "facing": 0, "layer": "sky"},
                         "status": {"hearts": 6, "heartsMax": 12}, "map": {"points": [], "pins": []},
                         "inventory": {"categories": cats}}}
    with open(path, "w") as fh:
        fh.write(json.dumps(hello, sort_keys=True) + "\n" + json.dumps(state) + "\n")


def replay_e2e(check):
    """A captured channel (fake_totk.py --replay) through the service: JiNX says only its hello at
    connect, and the module sends its full state on a client's hello and otherwise nothing while the
    player stands still, so the window's hello (said as its WebSocket opens, before the service has
    reached the emulator) must reach the module, on this and on every later connection.
    $JINX_COMPANION_CAPTURE replays a real capture (it stays out of the repo: game data); else a made-up one."""
    data = tempfile.mkdtemp(prefix="jinx-companion-replay-")
    cap = os.environ.get("JINX_COMPANION_CAPTURE") or os.path.join(data, "capture.jsonl")
    if not os.environ.get("JINX_COMPANION_CAPTURE"):
        syn_capture(cap)
    with open(cap) as fh:
        want = next(json.loads(ln) for ln in fh if '"state"' in ln and json.loads(ln).get("type") == "state")
    counts = [(c["id"], len(c["items"])) for c in want["payload"]["inventory"]["categories"]]
    sock = os.path.join(data, "companion.sock")
    port, token = free_port(), "test-token"
    env = dict(os.environ, BARRY_SERVICE_PORT=str(port), BARRY_SERVICE_TOKEN=token, BARRY_APP_DATA=data, COMPANION_SOCKET=sock)
    replay = [sys.executable, os.path.join(ROOT, "tools", "fake_totk.py"), "--socket", sock, "--replay", cap]
    mock = subprocess.Popen(replay, env=env, stdout=subprocess.DEVNULL)
    svc = subprocess.Popen([sys.executable, os.path.join(ROOT, "app", "service.py")], env=env, stdout=subprocess.DEVNULL)
    try:
        time.sleep(0.8)
        ws = WS(port, token)
        ws.send({"v": 1, "type": "hello", "client": "wayfarer", "clientVersion": "0.1.0", "schemas": ["botw/1", "totk/1"]})
        try:
            st = ws.until(lambda m: m["type"] == "state", 4)
        except (TimeoutError, OSError):
            st = None
        got = [(c["id"], len(c["items"])) for c in st["payload"]["inventory"]["categories"]] if st else None
        check("replay: the window's hello said before the channel is up still brings the full state (%s)"
              % ("real capture" if os.environ.get("JINX_COMPANION_CAPTURE") else "made-up capture"),
              st is not None and st["full"] is True and got == counts)
        mock.terminate()
        mock.wait()
        ws.until(lambda m: m["type"] == "event" and m.get("kind") == "channel" and m["connected"] is False)
        mock = subprocess.Popen(replay, env=env, stdout=subprocess.DEVNULL)
        try:
            st = ws.until(lambda m: m["type"] == "state", 8)
        except (TimeoutError, OSError):
            st = None
        check("replay: the emulator back, the full state comes again with no new hello from the window",
              st is not None and [(c["id"], len(c["items"])) for c in st["payload"]["inventory"]["categories"]] == counts)
    finally:
        mock.terminate()
        svc.terminate()


# ---------------------------------------------------------------- mk8dx/1

def load_fake_mk8dx():
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    spec = importlib.util.spec_from_file_location("fake_mk8dx_t", os.path.join(ROOT, "tools", "fake_mk8dx.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def mk8dx_opts(**kw):
    o = {"data": None, "course": None, "local": 3, "split": False, "no_local": False, "screens": None, "mirror": False,
         "phase": None, "time": None, "freeze": True, "loop": False, "lap_secs": 20.0, "laps": 3, "no_intro": False, "seed": 7,
         "ghost": False, "battle": False, "crazy8": False, "no_mii": False}
    o.update(kw)
    return o


def mk8dx_unit(check):
    """tools/fake_mk8dx.py's state against docs/PROTOCOL-MK8DX.md, and the service's tables for the game."""
    fm = load_fake_mk8dx()
    # The way back from the map: the inverse of toMap for any two of the three world axes.
    for rows in ([[0.1, 0, 0, 256], [0, 0, 0.1, 256]], [[0.02, 0.001, 0.0, 300], [0.003, 0.0, 0.02, 200]],
                 [[0.0, 0.05, 0.01, 10], [0.0, -0.01, 0.05, 90]], [[0.05, 0.01, 0.0, 0], [-0.01, 0.05, 0.0, 0]]):
        cam = {"v": 1, "width": 512, "height": 512, "toMap": rows, "fit": [0, 0, 512, 512]}
        c = fm.Course("c", cam)
        ok = True
        for u, v, y in ((100, 200, 0), (400, 90, 35), (256, 256, -20)):
            w = c.world(u, v, y)
            ok = ok and abs(rows[0][0] * w[0] + rows[0][1] * w[1] + rows[0][2] * w[2] + rows[0][3] - u) < 1e-6 \
                and abs(rows[1][0] * w[0] + rows[1][1] * w[1] + rows[1][2] * w[2] + rows[1][3] - v) < 1e-6
        check("mk8dx fake: world points project back onto the map pixel they came from (camera %s)" % rows[0], ok)
    g = fm.Game(mk8dx_opts(phase="racing"))
    t = 22.5
    phase, racers = g.snapshot(t)
    race = g.race_section(phase, t)
    keys = {"slot", "driver", "variant", "rank", "lap", "x", "y", "z", "fwd", "local", "screen", "finished", "coins", "items"}
    check("mk8dx fake: the race section is the doc's (scene race, phase, mode, course, cc, mirror, laps, timeMs)",
          race == {"scene": "race", "phase": "racing", "mode": "grand_prix", "course": "made_up_oval", "cc": 150, "mirror": False,
                   "laps": 3, "timeMs": 22500})
    check("mk8dx fake: twelve racers in slot order, ranks 1-12 once each, the fields of the doc (screen only for a local one)",
          [r["slot"] for r in racers] == list(range(12)) and sorted(r["rank"] for r in racers) == list(range(1, 13))
          and all(set(r) - {"screen"} == keys - {"screen"} for r in racers)
          and [r["slot"] for r in racers if r["local"]] == [3] and [r.get("screen") for r in racers if r["local"]] == [0]
          and all("screen" not in r for r in racers if not r["local"]))
    check("mk8dx fake: one driver key each, all different; fwd is a 3-vector of any length, not all of unit length",
          len({r["driver"] for r in racers}) == 12 and all(len(r["fwd"]) == 3 and any(r["fwd"]) for r in racers)
          and any(abs(sum(c * c for c in r["fwd"]) ** 0.5 - 1) > 0.5 for r in racers))
    # Swaps: some racer changes rank several times over the first lap and a half.
    ranks = lambda tt: {r["slot"]: r["rank"] for r in g.snapshot(tt)[1]}
    seq = [ranks(x / 2) for x in range(0, 60)]
    swaps = sum(1 for a, b in zip(seq, seq[1:]) for s_ in range(12) if a[s_] != b[s_])
    check("mk8dx fake: ranks swap during a race (many changes in 30 s)", swaps >= 12)
    check("mk8dx fake: ranks are the order of the laps driven (the leader has driven the most)",
          all(max(g.race.progress(s_, tt) for s_ in range(12)) == g.race.progress(next(r["slot"] for r in g.snapshot(tt)[1] if r["rank"] == 1), tt)
              for tt in (3, 17, 40)))
    p0 = g.snapshot(0.5)[1]
    check("mk8dx fake: lap 1 at the start, every lap is 1..laps", all(r["lap"] == 1 for r in p0)
          and all(1 <= r["lap"] <= 3 for tt in (10, 30, 50, 70, 90) for r in g.snapshot(tt)[1]))
    end = g.snapshot(95)
    check("mk8dx fake: after the last lap every racer has finished (lap stays at laps) and the phase is finished",
          end[0] == "finished" and all(r["finished"] and r["lap"] == 3 for r in end[1]))
    mid = g.snapshot(40)
    check("mk8dx fake: ahead of the finish the phase is racing; someone has two laps by 40 s", mid[0] == "racing" and any(r["lap"] >= 2 for r in mid[1]))
    seen, states = set(), []
    for tt in [x * 0.25 for x in range(0, 200)]:
        for r in g.snapshot(tt)[1]:
            for it in r["items"]:
                seen.add(it["state"])
                if it["state"] == "held":
                    states.append((it["kind"], it["count"]))
    names = {k for k, _ in fm.ITEMS}
    check("mk8dx fake: items cycle through none, roulette and held, held with a key and a count 1-3, two slots each",
          seen == {"none", "roulette", "held"} and all(k in names and 1 <= c <= 3 for k, c in states) and any(c == 3 for _, c in states)
          and any(c == 1 for k, c in states if k.startswith("triple")) and all(len(r["items"]) == 2 for r in mid[1])
          and all(all("kind" not in it for it in r["items"] if it["state"] != "held") for r in mid[1]))
    check("mk8dx fake: coins 0-10, none before the start",
          all(0 <= r["coins"] <= 10 for tt in (5, 20, 45) for r in g.snapshot(tt)[1]) and all(r["coins"] == 0 for r in g.snapshot(-1)[1])
          and any(r["coins"] > 0 for r in mid[1]))
    intro, cd = g.snapshot(-6), g.snapshot(-1.5)
    check("mk8dx fake: intro, countdown, racing; no timeMs before the start; the intro leaves one racer's position out, the app keeps it listed",
          intro[0] == "intro" and cd[0] == "countdown" and "timeMs" not in g.race_section("intro", -6) and "x" not in intro[1][-1]
          and "fwd" not in intro[1][-1] and len(intro[1]) == 12 and all("x" in r for r in intro[1][:-1]))
    ni = fm.Game(mk8dx_opts(no_intro=True))
    gh = fm.Game(mk8dx_opts(ghost=True)).snapshot(20)[1]
    check("mk8dx fake: --ghost makes slot 11 a ghost (not local, no screen), the others are not", gh[11].get("ghost") is True and not gh[11]["local"]
          and sum(1 for r in gh if r.get("ghost")) == 1 and sorted(r["rank"] for r in gh) == list(range(1, 13)))
    bt = fm.Game(mk8dx_opts(battle=True))
    bp, bs = bt.snapshot(30)
    brace = bt.race_section(bp, 30)
    check("mk8dx fake: --battle sends mode battle, cc 0, laps 0, lap 1 for everyone and never finishes",
          brace["mode"] == "battle" and brace["cc"] == 0 and brace["laps"] == 0 and bp == "racing" and all(r["lap"] == 1 and not r["finished"] for r in bt.snapshot(500)[1]))
    c8 = fm.Game(mk8dx_opts(crazy8=True))
    seen8 = {it["count"] for tt in [x * 0.25 for x in range(0, 200)] for r in c8.snapshot(tt)[1] for it in r["items"] if it.get("kind") == "sp8"}
    check("mk8dx fake: --crazy8 gives a held item `sp8` (the game's key) with counts up to 8, down to 1", 8 in seen8 and 1 in seen8 and max(seen8) == 8 and min(seen8) == 1)
    check("mk8dx fake: slot 5 is a Mii (driver key mii) unless --no-mii", racers[5]["driver"] == "mii"
          and fm.Game(mk8dx_opts(no_mii=True)).snapshot(22.5)[1][5]["driver"] != "mii")
    check("mk8dx fake: --no-intro sends countdown for the intro too", ni.snapshot(-6)[0] == "countdown")
    sp = fm.Game(mk8dx_opts(split=True))
    loc = [(r["slot"], r["screen"]) for r in sp.snapshot(10)[1] if r["local"]]
    check("mk8dx fake: split screen has two local racers on screens 0 and 1", loc == [(3, 0), (7, 1)])
    s2 = fm.Game(mk8dx_opts(split=True, screens=[1, 2]))
    check("mk8dx fake: --screens puts the local racers on other screens (none on 0)",
          sorted(r["screen"] for r in s2.snapshot(10)[1] if r["local"]) == [1, 2])
    nl = fm.Game(mk8dx_opts(no_local=True))
    check("mk8dx fake: --no-local: nobody is local", not any(r["local"] or "screen" in r for r in nl.snapshot(10)[1]))
    lo = sorted(sp.race.finish[s_] for s_ in (3, 7))
    check("mk8dx fake: finished only when every local racer has", lo[0] < lo[1] and sp.snapshot(lo[0] + 0.01)[0] == "racing"
          and sp.snapshot(lo[1] + 0.01)[0] == "finished")
    check("mk8dx fake: mirror is only in the race section", fm.Game(mk8dx_opts(mirror=True)).race_section("racing", 5)["mirror"] is True)
    mg = fm.Game(mk8dx_opts())
    mg.forced["scene"] = "menu"
    check("mk8dx fake: scene menu sends the scene alone and no racers", mg.race_section("racing", 5) == {"scene": "menu"}
          and mg.payload(["race", "racers"]) == {"race": {"scene": "menu"}, "racers": []})
    # Positions land inside the course's fit box for a camera that ignores y.
    cam = {"v": 1, "width": 1024, "height": 1024, "toMap": [[0.05, 0.0, 0.002, 400], [0.001, 0.0, -0.05, 600]], "fit": [100, 150, 900, 950]}
    cg = fm.Game(mk8dx_opts())
    cg.course = fm.Course("real", cam)
    inside_box = True
    for r in cg.snapshot(15)[1]:
        u = cam["toMap"][0][0] * r["x"] + cam["toMap"][0][1] * r["y"] + cam["toMap"][0][2] * r["z"] + cam["toMap"][0][3]
        v = cam["toMap"][1][0] * r["x"] + cam["toMap"][1][1] * r["y"] + cam["toMap"][1][2] * r["z"] + cam["toMap"][1][3]
        inside_box = inside_box and 100 <= u <= 900 and 150 <= v <= 950
    check("mk8dx fake: racers stay inside the camera's fit box (a camera that ignores y, here)", inside_box)
    d = tempfile.mkdtemp(prefix="jinx-companion-mk-")
    subprocess.run([sys.executable, os.path.join(ROOT, "tools", "fake_mk8dx.py"), "--write-assets", os.path.join(d, "mk8dx-1")],
                   check=True, stdout=subprocess.DEVNULL)
    got = sorted(os.listdir(os.path.join(d, "mk8dx-1")))
    check("mk8dx fake: --write-assets writes the doc's layout (courses.json, camera, map picture, racers, items, cups)",
          got == ["courses", "courses.json", "cups.json", "items.json", "racers.json"]
          and os.path.getsize(os.path.join(d, "mk8dx-1", "courses", "made_up_oval", "map.png")) > 200)
    fg = fm.Game(mk8dx_opts(data=os.path.join(d, "mk8dx-1")))
    check("mk8dx fake: the course and the keys come from a data folder when there is one", fg.course.key == "made_up_oval"
          and fg.drivers == fm.DRIVERS[:12] and len(fg.items) == len(fm.ITEMS))
    # The service's tables.
    data = tempfile.mkdtemp(prefix="jinx-companion-mks-")
    svc = load_service(data)
    check("mk8dx service: the game's folder, one layer, a build for its schema or its title",
          svc.GAMES["mk8dx/1"]["dir"] == "mk8dx-1" and svc.gdir("mk8dx/1") == os.path.join(data, "mk8dx-1")
          and [l for l, _ in svc.ldirs("mk8dx/1")] == ["course"] and svc.BUILDS["mk8dx/1"] == "0100152000022000"
          and svc.build_schema({"schema": "mk8dx/1"}) == "mk8dx/1"
          and svc.build_schema({"schema": None, "title": {"id": "0100152000022000"}}) == "mk8dx/1"
          and svc.build_schema({"schema": None, "title": {"id": "0100152000022001"}}) is None)
    check("mk8dx service: its build parts count as one group, by the top folder of the part",
          svc.build_group("courses") == "assets" and svc.build_group("courses/made_up_oval") == "assets"
          and svc.build_group("theme") == "assets" and svc.build_group("tiles") == "tiles" and svc.build_group("regions") == "reveal"
          and svc.build_group("nonsense") is None)
    b = svc.AssetBuild(lambda m: None, None)
    b.schema = "mk8dx/1"
    b.groups.add("assets")
    b.parts.update(courses=0.5)
    check("mk8dx service: the percent of a build is over its parts' weights", b.overall() == 40 and b.overall() == 40)
    sent = []
    b2 = svc.AssetBuild(sent.append, None)
    svc.ACTIVE["schema"] = "mk8dx/1"
    b2.start({"schema": "mk8dx/1"})
    b2.note_state({"racers": [], "map": {"points": [{"id": "x"}]}})
    b2.request()
    check("mk8dx service: asked for mk8dx/1 once per connection, with no priority, and no state changes it",
          len(sent) == 1 and sent[0]["schema"] == "mk8dx/1" and "priority" not in sent[0] and sent[0]["out"] == os.path.join(data, "mk8dx-1"))
    line = json.dumps({"v": 1, "type": "state", "schema": "mk8dx/1", "seq": 2, "full": True, "payload": {
        "race": {"course": "map"}, "racers": [{"slot": 0, "items": [{"state": "held", "kind": "inventory", "count": 1}]}]}}).encode()
    write_json(os.path.join(gd(data, "botw-1"), "points.json"), SYN_POINTS)
    check("mk8dx service: a race's state is never touched by the points and items merges of the Zelda games (even a key named map)",
          svc.merge_line(line) == line)
    # mk8dx_assets: what the service reads from the game folder, checked.
    g = gd(data, "mk8dx-1")
    for rel in ("courses/a/map.png", "courses/b/map.png", "racers/mario_0.png", "theme/coin.png", "theme/fonts/race.ttf", "items/x.png"):
        os.makedirs(os.path.dirname(os.path.join(g, rel)), exist_ok=True)
        with open(os.path.join(g, rel), "wb") as fh:
            fh.write(b"x")
    good = {"v": 1, "width": 512, "height": 512, "toMap": [[1, 0, 0, 5], [0, 0, 1, 6]], "fit": [0, 0, 512, 512]}
    write_json(os.path.join(g, "courses", "a", "camera.json"), good)
    write_json(os.path.join(g, "courses", "b", "camera.json"), dict(good, toMap=[[1, 0, 0, 5], [0, 0, "x", 6]]))
    write_json(os.path.join(g, "courses.json"), {"v": 1, "courses": {
        "a": {"name": "Alpha", "cup": "c1", "cupName": "Cup One", "order": 1, "map": "courses/a/map.png", "camera": "courses/a/camera.json"},
        "b": {"name": "Bravo", "cup": "c1", "cupName": "Cup One", "order": 2, "map": "courses/b/map.png", "camera": "courses/b/camera.json"},
        "c": {"name": "Charlie", "cup": "", "cupName": "", "order": 3, "battle": True},
        "Bad Key": {"name": "x"}, "../up": {"name": "y"},
        "d": {"name": "Delta", "map": "../../etc/passwd", "camera": "courses/a/camera.json"}}})
    write_json(os.path.join(g, "racers.json"), {"v": 1, "drivers": {
        "mario": {"name": "Mario", "icons": {"0": "racers/mario_0.png", "1": "racers/missing.png", "x": "racers/mario_0.png"}},
        "mii": {"name": "Mii", "icons": {}}}})
    write_json(os.path.join(g, "items.json"), {"v": 1, "items": {"x": {"name": "Ex", "icon": "items/x.png"}, "y": {"icon": "items/none.png"}}})
    write_json(os.path.join(g, "cups.json"), {"v": 1, "cups": {"c1": {"name": "Cup One", "icon": "cups/c1.png", "order": 0}}})
    write_json(os.path.join(g, "theme", "theme.json"), {"v": 1, "colors": {"player1": "#ffd200", "player2": "red"},
                                                          "images": {"coin": "theme/coin.png", "ghost": "theme/ghost.png"},
                                                          "fonts": {"race": "theme/fonts/race.ttf"}, "problems": []})
    a = svc.assets()
    mk = a["mk8dx"]
    check("mk8dx service: the assets event carries the game's files, checked (courses with a map and camera, drivers, items, cups)",
          a["game"] == "mk8dx/1" and sorted(mk["courses"]) == ["a", "b", "c", "d"] and mk["courses"]["a"]["map"] == "courses/a/map.png"
          and mk["courses"]["a"]["camera"] == {"width": 512, "height": 512, "toMap": [[1, 0, 0, 5], [0, 0, 1, 6]], "fit": [0, 0, 512, 512]}
          and mk["courses"]["a"]["cupName"] == "Cup One" and mk["courses"]["a"]["order"] == 1)
    check("mk8dx service: a course with a bad camera, or a path out of the folder, has no map; a battle arena says so",
          "map" not in mk["courses"]["b"] and "camera" not in mk["courses"]["b"] and "map" not in mk["courses"]["d"]
          and mk["courses"]["c"]["battle"] is True and mk["courses"]["a"]["battle"] is False and "Bad Key" not in mk["courses"])
    check("mk8dx service: a driver keeps the icons that are there (variant numbers only), a Mii has none; an item an icon only if its file is there",
          mk["drivers"]["mario"]["icons"] == {"0": "racers/mario_0.png"} and mk["drivers"]["mii"]["icons"] == {}
          and mk["items"]["x"] == {"name": "Ex", "icon": "items/x.png"} and mk["items"]["y"]["icon"] == ""
          and mk["cups"]["c1"] == {"name": "Cup One", "icon": "", "order": 0})
    th = a["theme"]
    check("mk8dx service: theme.json's \"v\" and its paths from the game folder are read; bad colors and missing files are left out",
          th["colors"] == {"player1": "#ffd200"} and th["images"] == {"coin": {"file": "coin.png"}} and th["fonts"] == {"race": "fonts/race.ttf"})
    s0 = a["stamp"]
    t1 = time.time() + 50
    os.utime(os.path.join(g, "courses.json"), (t1, t1))
    check("mk8dx service: the stamp moves when courses.json is rewritten", svc.assets()["stamp"] > s0)
    svc.ACTIVE["schema"] = "botw/1"
    check("mk8dx service: the other games' assets events have no mk8dx part", "mk8dx" not in svc.assets())


def mk8dx_e2e(check):
    """The mk8dx/1 stand-in through the service: the hello, the assets event with the game's files, the state passed through
    unchanged, the asset build asked for (no priority), and the module's refusal of every command."""
    data = tempfile.mkdtemp(prefix="jinx-companion-mke-")
    mkd = os.path.join(data, "mk8dx-1")
    os.makedirs(mkd)
    subprocess.run([sys.executable, os.path.join(ROOT, "tools", "fake_mk8dx.py"), "--write-assets", mkd], check=True, stdout=subprocess.DEVNULL)
    sock = os.path.join(data, "companion.sock")
    blog = os.path.join(data, "builds.jsonl")
    port, token = free_port(), "test-token"
    env = dict(os.environ, BARRY_SERVICE_PORT=str(port), BARRY_SERVICE_TOKEN=token, BARRY_APP_DATA=data, COMPANION_SOCKET=sock)
    mock = subprocess.Popen([sys.executable, os.path.join(ROOT, "tools", "fake_mk8dx.py"), "--socket", sock, "--phase", "racing", "--split",
                             "--assets-log", blog], env=env, stdout=subprocess.DEVNULL)
    svc = subprocess.Popen([sys.executable, os.path.join(ROOT, "app", "service.py")], env=env, stdout=subprocess.DEVNULL)
    try:
        time.sleep(0.8)
        ws = WS(port, token)
        ws.send({"v": 1, "type": "hello", "client": "selftest", "clientVersion": "0", "schemas": ["botw/1", "totk/1", "mk8dx/1"]})
        hello = ws.until(lambda m: m["type"] == "hello")
        check("mk8dx: hello names mk8dx/1, the module and 4.0.1", hello["schema"] == "mk8dx/1" and hello["title"]["version"] == "4.0.1"
              and hello["module"] == {"name": "mk8dx-companion", "version": "0.1.0", "gameVersion": "4.0.1"})
        got, end = [], time.time() + 15
        while time.time() < end:
            m = ws.recv()
            got.append(m)
            if m.get("kind") == "assetsBuild" and m["state"] == "done":
                break
        a = next((m for m in got if m.get("kind") == "assets" and m.get("game") == "mk8dx/1"), {"mk8dx": {"courses": {}}, "tiles": 1})
        check("mk8dx: the assets event is the game's, with its courses (and no tiles)", "made_up_oval" in a["mk8dx"]["courses"]
              and a["mk8dx"]["courses"]["made_up_oval"]["camera"]["fit"] == [0, 0, 512, 512] and a["tiles"] is None)
        st = next((m for m in got if m["type"] == "state" and m["full"]), None) or ws.until(lambda m: m["type"] == "state" and m["full"])
        p = st["payload"]
        check("mk8dx: the full state has race and racers only, passed through as the module sent it",
              set(p) == {"race", "racers"} and p["race"]["course"] == "made_up_oval" and p["race"]["phase"] == "racing" and len(p["racers"]) == 12
              and sum(1 for r in p["racers"] if r["local"]) == 2 and all("name" not in r for r in p["racers"]))
        with open(os.path.join(data, "active-game")) as fh:
            check("mk8dx: the service remembers the game", fh.read().strip() == "mk8dx/1")
        later = ws.until(lambda m: m["type"] == "state" and not m["full"] and "racers" in m["payload"])
        check("mk8dx: racers arrive on their own while the race runs (a state of racers alone)", set(later["payload"]) == {"racers"})
        ws.send({"v": 1, "type": "command", "id": "c1", "basedOn": st["seq"], "action": "travel", "args": {}})
        ack = ws.until(lambda m: m["type"] == "ack" and m["id"] == "c1")
        check("mk8dx: a command is answered with ack ok false, unsupported", ack["ok"] is False and ack["reason"] == "unsupported")
        end = time.time() + 8
        while time.time() < end and not os.path.exists(blog):
            time.sleep(0.2)
        b = [json.loads(l) for l in open(blog)] if os.path.exists(blog) else []
        check("mk8dx: the service asks for the game's assets at the connection, into the game's folder, with no priority",
              len(b) >= 1 and all(x["schema"] == "mk8dx/1" and x["out"] == mkd and "priority" not in x for x in b))
        prog = [m for m in got if m.get("kind") == "assetsBuild"]
        pcts = [m["percent"] for m in prog if m["state"] == "building"]
        check("mk8dx: its build shows as building with a rising percent, then done at 100, and JiNX's own events do not pass",
              prog and prog[-1]["state"] == "done" and prog[-1]["percent"] == 100 and all(m["game"] == "mk8dx/1" for m in prog)
              and pcts == sorted(pcts) and len(pcts) >= 1 and pcts[0] > 0 and not any(str(m.get("kind", "")).startswith("assets.") or m["type"] in ("ack", "result") for m in got))
        ws.send({"v": 1, "type": "mock", "set": {"scene": "menu"}})
        menu = ws.until(lambda m: m["type"] == "state" and m["payload"].get("race") == {"scene": "menu"})
        check("mk8dx: a mock changes the scene: race is only the scene", menu["payload"].get("racers", []) == [])
    finally:
        mock.terminate()
        svc.terminate()


def race_map_unit(check):
    """app/games/mk8dx/RaceMap.js under node: the projection, the heading, the followed racer, the two views, the mirror, the
    smoothing, the standings and what shows when (docs/PROTOCOL-MK8DX.md, "The bottom screen")."""
    RM = lambda fn, *a: node_call(fn, *a, lib="games/mk8dx/RaceMap.js")
    near = lambda a, b, e=1e-6: abs(a - b) < e
    cam = {"width": 1024, "height": 1024, "toMap": [[1, 0, 0, 100], [0, 0, 1, 200]], "fit": [100, 200, 900, 1000]}   # u = x + 100, v = z + 200
    R = lambda slot, **k: dict({"slot": slot, "rank": slot + 1, "local": False}, **k)
    # --- the followed racer
    fl = lambda racers: (RM("followed", racers) or {}).get("slot")
    check("racemap: followed = the local racer on screen 0, else the first local racer, else rank 1",
          fl([R(0), R(1, local=True, screen=1), R(2, local=True, screen=0)]) == 2
          and fl([R(0), R(5, local=True, screen=2), R(3, local=True, screen=1)]) == 3
          and fl([R(4, rank=2), R(2, rank=1), R(1, rank=3)]) == 2 and fl([R(3, rank=None), R(1, rank=None)]) == 3
          and RM("followed", []) is None and RM("followed", None) is None)
    check("racemap: a Time Trial ghost is never the followed racer, and has no plate (it is still drawn on the map)",
          fl([R(0, rank=1, ghost=True, x=1, y=0, z=1), R(1, rank=2)]) == 1 and RM("order", [R(0, rank=1, ghost=True), R(1, rank=2), R(2, rank=3)]) == [1, 2]
          and RM("plateStep", None, [R(0, rank=1, ghost=True), R(1, rank=2)], 0)["rows"] == {"1": 0}
          and RM("drawOrder", [R(0, ghost=True, x=1, y=0, z=1), R(1, x=2, y=0, z=2)], 1) == [0, 1])
    check("racemap: followed does not need a position (a racer the game has not placed is still the one followed)",
          fl([R(0, rank=1), R(6, local=True, screen=0)]) == 6)
    check("racemap: a battle has no lap counter and no cc on the banner; a Crazy 8's count of 8 shows on the plate",
          RM("counters", {"laps": 0}, R(0, lap=1, coins=2))["lap"] == "" and RM("banner", {"course": "x", "cc": 0}, None)["cc"] == ""
          and RM("plateItem", R(0, items=[{"state": "held", "kind": "crazy8", "count": 8}]))["count"] == 8)
    # --- mirror and new races
    mk = {"mirrorFlipsMap": True}
    check("racemap: the app flips the map when mirror mode is on and the profile says the game flips the map",
          RM("flipped", mk, {"mirror": True}) is True and RM("flipped", mk, {"mirror": False}) is False
          and RM("flipped", {"mirrorFlipsMap": False}, {"mirror": True}) is False and RM("flipped", None, {"mirror": True}) is False
          and RM("flipped", mk, None) is False)
    nr = lambda a, b: RM("newRace", a, b)
    rc = lambda phase, course="c1", scene="race": {"scene": scene, "phase": phase, "course": course}
    check("racemap: a new race = the first state, a race after another scene, another course, or a phase that goes back",
          nr(None, rc("racing")) is True and nr(rc("racing", scene="menu"), rc("intro")) is True and nr(rc("racing"), rc("racing", "c2")) is True
          and nr(rc("finished"), rc("countdown")) is True and nr(rc("racing"), rc("intro")) is True and nr(rc("racing"), rc("loading")) is True)
    check("racemap: the view stays through one race (the phases go forward) and outside a race scene",
          nr(rc("intro"), rc("countdown")) is False and nr(rc("countdown"), rc("racing")) is False and nr(rc("racing"), rc("finished")) is False
          and nr(rc("racing"), rc("racing")) is False and nr(rc("racing"), {"scene": "menu"}) is False and nr(None, {"scene": "other"}) is False)
    check("racemap: a tap toggles the two views", RM("toggleView", "zoom") == "overview" and RM("toggleView", "overview") == "zoom")
    # --- projection and heading
    check("racemap: a world position lands on the picture by camera.toMap, height ignored when toMap ignores it",
          RM("project", cam, False, {"x": 50, "y": 999, "z": 20}) == {"u": 150, "v": 220})
    check("racemap: the mirror turns the picture around its middle line (u becomes width - u)",
          RM("project", cam, True, {"x": 50, "y": 0, "z": 20}) == {"u": 1024 - 150, "v": 220})
    hd = lambda fwd, flip=False, c=cam: RM("heading", c, flip, {"x": 10, "y": 0, "z": 10, "fwd": fwd})
    check("racemap: the screen heading is the projection of position + fwd: +x is right (90), -z up (0), +z down (180), -x left (-90)",
          near(hd([1, 0, 0]), 90) and near(hd([0, 0, -1]), 0) and near(hd([0, 0, 1]), 180) and near(hd([-1, 0, 0]), -90)
          and near(hd([1, 0, -1]), 45) and near(hd([-1, 0, -1]), -45))
    check("racemap: fwd may be any length, the world's height does not turn the heading", near(hd([1000, 0, 0]), 90) and near(hd([0.001, 0, 0]), 90)
          and near(hd([1, 400, 0]), 90) and near(hd([0, 50, -3]), 0))
    check("racemap: with the mirror the heading turns with the picture (+x = -90, +x-z = -45)",
          near(hd([1, 0, 0], True), -90) and near(hd([0, 0, -1], True), 0) and near(hd([1, 0, -1], True), -45) and near(hd([0, 0, 1], True), 180))
    cam2 = dict(cam, toMap=[[0, 0.5, 0.1, 10], [0.2, 0, -0.5, 20]])     # a camera that reads y too and scales
    check("racemap: any affine camera (here one with a y term): the heading is the projected direction",
          near(hd([0, 1, 0], c=cam2), math.degrees(math.atan2(0.5, 0))) and near(hd([0, 0, 1], c=cam2), math.degrees(math.atan2(0.1, 0.5))))
    check("racemap: no heading without fwd, with a zero fwd, or with no position; a position with no fwd still places the racer",
          RM("heading", cam, False, {"x": 1, "y": 0, "z": 1}) is None and RM("heading", cam, False, {"x": 1, "y": 0, "z": 1, "fwd": [0, 0, 0]}) is None
          and RM("heading", cam, False, {"fwd": [1, 0, 0]}) is None and RM("heading", cam, False, {"x": 1, "y": 0, "z": 1, "fwd": [0, 0, "a"]}) is None
          and RM("heading", cam2, False, {"x": 0, "y": 0, "z": 0, "fwd": [0, 0, 0.0]}) is None)
    rs = [R(0, x=0, y=5, z=0, fwd=[1, 0, 0]), R(1), R(2, x=40, y=-9, z=40), R(3, x=70, y=0, z=0, fwd=[0, 0, -1])]
    tg = RM("target", cam, False, rs, 3)
    check("racemap: the target has every racer with a position (not the others), its heading or null, and the followed racer's heading",
          sorted(tg["racers"]) == ["0", "2", "3"] and tg["racers"]["0"] == {"u": 100, "v": 200, "deg": 90}
          and tg["racers"]["2"]["deg"] is None and tg["racers"]["3"]["deg"] == 0 and tg["deg"] == 0 and RM("target", cam, False, rs, 2)["deg"] is None
          and RM("target", cam, False, rs, 1)["deg"] is None and RM("target", cam, False, None, 1) == {"racers": {}, "deg": None})
    check("racemap: the racers' height is ignored (the same x and z at another y: the same point)",
          RM("target", cam, False, [R(0, x=5, y=0, z=5, fwd=[0, 0, -1])], 0)["racers"]["0"]
          == RM("target", cam, False, [R(0, x=5, y=-800, z=5, fwd=[0, 0, -1])], 0)["racers"]["0"])
    check("racemap: draw order = racers with a position in slot order, the followed racer last",
          RM("drawOrder", [R(5, x=1, y=0, z=1), R(2, x=1, y=0, z=1), R(7), R(0, x=1, y=0, z=1), R(9, x=1, y=0, z=1)], 2) == [0, 5, 9, 2]
          and RM("drawOrder", [R(1), R(0)], 0) == [] and RM("drawOrder", None, 0) == [])
    check("racemap: camera.json is checked before use",
          RM("validCamera", cam) is True and RM("validCamera", None) is False and RM("validCamera", dict(cam, toMap=[[1, 0, 0]])) is False
          and RM("validCamera", dict(cam, fit=[5, 5, 5, 9])) is False and RM("validCamera", dict(cam, width=0)) is False
          and RM("validCamera", dict(cam, toMap=[[1, 0, 0, "x"], [0, 0, 1, 0]])) is False)
    # --- the zoom view
    size = {"w": 1080, "h": 900}
    sc = RM("zoomScale", cam, size)
    ovs = RM("overviewView", cam, False, size)["scale"]
    check("racemap: the zoom's fixed close scale is 2.5 times the overview's (the only map is a 512 px outline, so Mario Kart 7's 240/1024 share would blur it)",
          near(RM("zoomFactor"), 2.5) and near(sc, 2.5 * ovs) and near(sc, 2.5 * 900 / 800)
          and near(RM("zoomScale", dict(cam, fit=[0, 0, 512, 512]), {"w": 320, "h": 240}), 2.5 * 240 / 512)
          and near(RM("zoomScale", dict(cam, fit=[0, 0, 512, 512]), {"w": 240, "h": 320}), 2.5 * 240 / 512))
    check("racemap: the zoom scale depends on the screen and the course's box only (not on the racer or the heading)",
          near(RM("zoomView", cam, size, 10, 20, 33)["scale"], sc) and near(RM("zoomView", cam, size, 500, 600, -170)["scale"], sc))
    ok = True
    for deg in (0, 30, 90, 135, 180, -45, -120):
        for flip in (False, True):
            ru = 1.0 if not flip else 1.0
            for pos in ((400, 500), (123.5, 876.25)):
                v = RM("zoomView", cam, size, pos[0], pos[1], deg)
                mid = RM("toScreen", v, size, {"u": pos[0], "v": pos[1]})
                d = math.radians(deg)
                ahead = RM("toScreen", v, size, {"u": pos[0] + 50 * math.sin(d), "v": pos[1] - 50 * math.cos(d)})
                right = RM("toScreen", v, size, {"u": pos[0] + 50 * math.cos(d), "v": pos[1] + 50 * math.sin(d)})
                ok = ok and near(mid["x"], 540) and near(mid["y"], 450) and near(ahead["x"], 540, 1e-6) and ahead["y"] < 450 and near(450 - ahead["y"], 50 * sc, 1e-6) \
                    and near(right["y"], 450, 1e-6) and right["x"] > 540
    check("racemap: the zoom view puts the followed racer at the middle of the screen with its forward direction straight up (any heading)", ok)
    check("racemap: the zoom view turns the picture by minus the heading (clockwise degrees)",
          RM("zoomView", cam, size, 1, 2, 90)["rotation"] == -90 and RM("zoomView", cam, size, 1, 2, -30)["rotation"] == 30
          and RM("zoomView", cam, size, 1, 2, None)["rotation"] == 0)
    check("racemap: a screen heading is the picture heading plus the view's turn (0 straight ahead in the zoom view)",
          near(RM("screenHeading", RM("zoomView", cam, size, 1, 2, 70), 70), 0) and near(RM("screenHeading", RM("overviewView", cam, False, size), 70), 70)
          and near(RM("screenHeading", {"rotation": -170}, 175), 5))
    # --- the overview
    ov = RM("overviewView", cam, False, size)
    corners = [RM("toScreen", ov, size, {"u": u, "v": v}) for u in (100, 900) for v in (200, 1000)]
    check("racemap: the overview fits the whole box (camera.fit) to the screen, centered, not turned",
          ov["rotation"] == 0 and near(ov["cx"], 500) and near(ov["cy"], 600) and near(ov["scale"], 900 / 800)
          and near(min(c["x"] for c in corners), 540 - 450) and near(max(c["x"] for c in corners), 540 + 450)
          and near(min(c["y"] for c in corners), 0) and near(max(c["y"] for c in corners), 900))
    wide = RM("overviewView", dict(cam, fit=[100, 300, 900, 500]), False, size)
    check("racemap: a box wider than the screen fits by its width", near(wide["scale"], 1080 / 800))
    cam3 = dict(cam, fit=[0, 100, 300, 400])
    ov2, ov3 = RM("overviewView", cam3, False, size), RM("overviewView", cam3, True, size)
    check("racemap: the mirror turns the fit box with the picture (the view's center is mirrored about the picture's middle)",
          near(ov2["cx"], 150) and near(ov3["cx"], 1024 - 150) and near(ov3["cy"], ov2["cy"]) and near(ov3["scale"], ov2["scale"]))
    pa = RM("project", cam, True, {"x": 100, "y": 0, "z": 100})
    check("racemap: a mirrored point stays on the same side of the mirrored overview (a point left of the middle is right of it mirrored)",
          RM("toScreen", RM("overviewView", cam, False, size), size, RM("project", cam, False, {"x": 100, "y": 0, "z": 100}))["x"] < 540
          and RM("toScreen", RM("overviewView", cam, True, size), size, pa)["x"] > 540)
    # --- the overview beside the standings strip
    wcam = dict(cam, fit=[0, 0, 800, 800])
    full = RM("overviewRect", wcam, False, size, 0, None)
    beside = RM("overviewRect", wcam, False, size, 300, None)
    check("racemap: with the strip hidden the overview uses the whole screen; with it shown, the screen right of the strip",
          full == {"x": 0, "y": 0, "w": 1080, "h": 900} and beside == {"x": 300, "y": 0, "w": 780, "h": 900}
          and RM("overviewRect", wcam, False, size, None, None) == full and RM("overviewRect", wcam, False, size, 5000, None)["x"] == 648)
    ob = RM("overviewView", wcam, False, size, beside)
    cb = [RM("toScreen", ob, size, {"u": u, "v": v}) for u in (0, 800) for v in (0, 800)]
    check("racemap: the strip's overview fits the free area: scale by its width, every corner right of the strip, centered in it",
          near(ob["scale"], 780 / 800) and near(ob["sx"], 690) and near(ob["sy"], 450) and near(min(c["x"] for c in cb), 300)
          and near(max(c["x"] for c in cb), 1080) and near(RM("toScreen", ob, size, {"u": 400, "v": 400})["x"], 690)
          and RM("overviewView", wcam, False, size)["sx"] == 540)
    tall = RM("overviewRect", dict(cam, fit=[0, 0, 400, 800]), False, size, 300, None)
    check("racemap: a course narrower than the free area is centered in it (the box's own proportions kept)",
          tall == {"x": 300, "y": 0, "w": 780, "h": 900})
    corner = {"w": 300, "h": 250}
    c1 = RM("overviewRect", wcam, False, size, 300, corner)
    check("racemap: counters in the corner that the course would touch cut a band off the right or the top, whichever leaves it larger",
          c1 == {"x": 300, "y": 250, "w": 780, "h": 650} and near(RM("overviewView", wcam, False, size, c1)["scale"], 650 / 800))
    c2 = RM("overviewRect", dict(wcam, fit=[0, 0, 800, 400]), False, size, 300, {"w": 150, "h": 700})
    check("racemap: a wide course with tall counters is cut off the right instead",
          c2 == {"x": 300, "y": 0, "w": 630, "h": 900})
    check("racemap: no cut when the course does not reach the counters",
          RM("overviewRect", dict(wcam, fit=[0, 0, 800, 400]), False, size, 300, {"w": 100, "h": 100})["h"] == 900
          and RM("overviewRect", wcam, False, size, 300, {"w": 0, "h": 0}) == beside)
    check("racemap: the zoom view stays centered on the whole screen (the strip does not move it)",
          RM("zoomView", cam, size, 5, 6, 10)["sx"] == 540 and RM("zoomView", cam, size, 5, 6, 10)["sy"] == 450)
    av = RM("approachView", {"cx": 0, "scale": 1, "sx": 540, "rotation": 0}, {"cx": 10, "scale": 0.5, "sx": 690, "rotation": 0}, 0.12, 0.12)
    check("racemap: the overview slides toward its new fit (every number, exponentially), and starts on the target",
          near(av["sx"], 540 + 150 * (1 - math.exp(-1))) and 0.5 < av["scale"] < 1 and av["cx"] > 0
          and RM("approachView", None, {"cx": 3}, 0.1, 0.1) == {"cx": 3} and RM("approachView", {"cx": 0}, {"cx": 3}, 0, 0.1)["cx"] == 0)
    check("racemap: face icons are a share of the shorter side, the overview's a little smaller",
          near(RM("iconSize", "zoom", size), 0.12 * 900) and near(RM("iconSize", "overview", size), 0.085 * 900))
    check("racemap: the fit box as drawn", RM("fitBox", cam, False)["w"] == 800 and RM("fitBox", cam, True)["u0"] == 1024 - 900
          and RM("fitBox", cam, True)["u1"] == 1024 - 100 and RM("fitBox", cam, True)["h"] == 800)
    # --- smoothing
    check("racemap: wrapDeg keeps an angle in (-180, 180]", RM("wrapDeg", 190) == -170 and RM("wrapDeg", -190) == 170 and RM("wrapDeg", 180) == 180
          and RM("wrapDeg", -180) == 180 and RM("wrapDeg", 720) == 0 and RM("wrapDeg", 359) == -1 and RM("wrapDeg", -540) == 180)
    a1 = RM("approach", 0, 10, 0.04, 0.08)
    check("racemap: a value goes toward its target (exponentially, never past it, the target at once with no time constant or a huge step)",
          near(a1, 10 * (1 - math.exp(-0.5))) and 0 < a1 < 10 and RM("approach", 0, 10, 0, 0.08) == 0 and RM("approach", 0, 10, 1, 0) == 10
          and near(RM("approach", 0, 10, 100, 0.08), 10) and RM("approach", 5, 5, 0.1, 0.08) == 5 and RM("approach", 10, 0, 0.04, 0.08) < 10)
    check("racemap: two half-steps equal one whole step (frame rate does not change the motion)",
          near(RM("approach", RM("approach", 0, 10, 0.02, 0.08), 10, 0.02, 0.08), RM("approach", 0, 10, 0.04, 0.08)))
    aa = RM("approachAngle", 350, 10, 0.04, 0.12)
    ab = RM("approachAngle", 170, -170, 0.04, 0.12)
    ac = RM("approachAngle", -10, 10, 0.04, 0.12)
    check("racemap: an angle turns the shortest way (350 to 10 goes through 0; 170 to -170 through 180; -10 to 10 stays small)",
          0 < RM("wrapDeg", aa - 350) < 20 and (ab > 170 or ab < -170) and RM("wrapDeg", ab - 170) > 0 and -10 < ac < 10)
    ok = True
    cur = 350.0
    for i in range(80):
        nxt = RM("approachAngle", cur, 10, 0.016, 0.12)
        ok = ok and abs(RM("wrapDeg", 10 - nxt)) <= abs(RM("wrapDeg", 10 - cur)) + 1e-9
        cur = nxt
    check("racemap: a turn over many frames from 350 to 10 never goes the long way and ends at the target", ok and near(RM("wrapDeg", cur - 10), 0, 0.01))
    snap = RM("snapDistance", cam)
    check("racemap: a move longer than a fifth of the course's box jumps rather than slides", near(snap, 0.2 * 800))
    goal = {"racers": {"0": {"u": 100, "v": 100}, "1": {"u": 500, "v": 500}}, "deg": 90}
    st0 = RM("smooth", None, goal, 0.016, snap)
    check("racemap: with no earlier state everything starts on its goal", st0 == {"racers": {"0": {"u": 100, "v": 100}, "1": {"u": 500, "v": 500}}, "deg": 90})
    goal2 = {"racers": {"0": {"u": 110, "v": 100}, "2": {"u": 5, "v": 6}}, "deg": -90}
    st1 = RM("smooth", st0, goal2, 0.04, snap)
    check("racemap: a racer between two updates is between the two places; a new racer appears on its goal; one with no goal is gone",
          100 < st1["racers"]["0"]["u"] < 110 and st1["racers"]["0"]["v"] == 100 and st1["racers"]["2"] == {"u": 5, "v": 6} and "1" not in st1["racers"])
    check("racemap: the view's angle turns the shortest way round (90 toward -90 is a half turn either way; 170 toward -170 crosses 180)",
          RM("smooth", {"racers": {}, "deg": 170}, {"racers": {}, "deg": -170}, 0.05, snap)["deg"] > 170
          and (lambda d: d > 170 or d < -170)(RM("smooth", {"racers": {}, "deg": 170}, {"racers": {}, "deg": -170}, 0.05, snap)["deg"]))
    far = RM("smooth", st0, {"racers": {"0": {"u": 700, "v": 700}}, "deg": None}, 0.016, snap)
    check("racemap: a racer that jumps far (a respawn) is put on its goal; the angle stays when the goal has none",
          far["racers"]["0"] == {"u": 700, "v": 700} and far["deg"] == 90 and RM("smooth", None, {"racers": {}, "deg": None}, 0.1, snap)["deg"] is None)
    ok, cur = True, {"racers": {"0": {"u": 0, "v": 0}}, "deg": 0}
    for i in range(300):
        cur = RM("smooth", cur, {"racers": {"0": {"u": 100, "v": -50}}, "deg": 135}, 0.016, snap)
        ok = ok and cur["racers"]["0"]["u"] <= 100 + 1e-9 and cur["racers"]["0"]["v"] >= -50 - 1e-9
    check("racemap: smoothing settles on the goal without overshoot", ok and near(cur["racers"]["0"]["u"], 100, 1e-3) and near(cur["racers"]["0"]["v"], -50, 1e-3)
          and near(cur["deg"], 135, 1e-3))
    # --- the standings
    rk = [R(4, rank=3), R(2, rank=1), R(7, rank=2), R(0, rank=4)]
    check("racemap: the standings are in rank order (a tie by slot); a racer without a position is still listed",
          RM("order", rk) == [2, 7, 4, 0] and RM("order", [R(3, rank=1), R(1, rank=1)]) == [1, 3] and RM("order", None) == []
          and RM("order", [R(0, rank=2, x=1, y=0, z=1), R(1, rank=1)]) == [1, 0])
    held = {"state": "held", "kind": "banana", "count": 2}
    check("racemap: a plate shows the first held item, else the roulette while one spins, else nothing",
          RM("plateItem", R(0, items=[{"state": "none"}, held])) == {"state": "held", "kind": "banana", "count": 2}
          and RM("plateItem", R(0, items=[{"state": "roulette"}, held])) == {"state": "held", "kind": "banana", "count": 2}
          and RM("plateItem", R(0, items=[{"state": "roulette"}, {"state": "none"}])) == {"state": "roulette"}
          and RM("plateItem", R(0, items=[{"state": "none"}, {"state": "none"}])) is None and RM("plateItem", R(0)) is None and RM("plateItem", None) is None
          and RM("plateItem", R(0, items=[{"state": "held", "kind": "star"}]))["count"] == 1)
    p0 = RM("plateStep", None, rk, 1000)
    check("racemap: the first standings slide nothing", p0["rows"] == {"2": 0, "7": 1, "4": 2, "0": 3} and p0["dir"] == {} and p0["until"] == {})
    sw = [R(4, rank=3), R(2, rank=2), R(7, rank=1), R(0, rank=4)]
    p1 = RM("plateStep", p0, sw, 2000)
    slide = RM("constants")["slideMs"]
    check("racemap: two racers swap: both plates slide (the one that moved up is marked up, the other down) for the slide time",
          p1["rows"] == {"7": 0, "2": 1, "4": 2, "0": 3} and p1["dir"] == {"7": -1, "2": 1} and p1["until"] == {"7": 2000 + slide, "2": 2000 + slide})
    check("racemap: the plate that passes over is on top while sliding, the other beneath it, both under nothing once done",
          RM("plateZ", p1, 7, 2100) == 3 and RM("plateZ", p1, 2, 2100) == 2 and RM("plateZ", p1, 4, 2100) == 1
          and RM("plateZ", p1, 7, 2000 + slide) == 1 and RM("plateZ", p1, 2, 5000) == 1 and RM("plateZ", None, 7, 0) == 1)
    p2 = RM("plateStep", p1, sw, 2100)
    p3 = RM("plateStep", p2, sw, 2000 + slide + 1)
    check("racemap: an unchanged update keeps the slide mark until its time is up", p2["dir"] == {"7": -1, "2": 1} and p2["until"] == p1["until"] and p3["dir"] == {})
    p4 = RM("plateStep", p1, [R(4, rank=1), R(2, rank=2), R(7, rank=3), R(0, rank=4)], 2200)
    check("racemap: a plate that moves again while sliding takes the new direction and time", p4["dir"]["4"] == -1 and p4["dir"]["7"] == 1
          and p4["until"]["4"] == 2200 + slide and p4["rows"]["4"] == 0)
    # --- what shows when
    ph = lambda p, s="race": {"scene": s, "phase": p}
    shown = lambda fn: [RM(fn, ph(p)) for p in ("loading", "intro", "countdown", "racing", "finished")]
    check("racemap: the standings are hidden until the race is on (racing, and after the finish)",
          shown("standingsShown") == [False, False, False, True, True] and RM("standingsShown", ph("racing", "menu")) is False and RM("standingsShown", None) is False)
    check("racemap: the lap and coin counters show from the countdown on", shown("countersShown") == [False, False, True, True, True]
          and RM("countersShown", ph("racing", "other")) is False)
    check("racemap: the course banner shows during the intro only", shown("bannerShown") == [False, True, False, False, False]
          and RM("bannerShown", ph("intro", "menu")) is False)
    check("racemap: the counters are the followed racer's lap out of the race's laps, and its coins",
          RM("counters", {"laps": 3}, R(1, lap=2, coins=7)) == {"lap": "LAP 2/3", "coins": "7"}
          and RM("counters", {"laps": 0}, R(1, lap=1, coins=0)) == {"lap": "", "coins": "0"} and RM("counters", {"laps": 3}, None) == {"lap": "", "coins": ""}
          and RM("counters", None, R(1, lap=1, coins=3))["lap"] == "")
    mkd = {"courses": {"c1": {"name": "Alpha Circuit", "cup": "k1", "cupName": "Alpha Cup", "map": "courses/c1/map.png", "camera": cam},
                       "c2": {"name": "Beta", "cup": "k9", "cupName": "", "order": 2}, "c3": {"name": "Gamma", "cup": "", "cupName": "", "map": "m.png", "camera": {"x": 1}}},
           "cups": {"k1": {"name": "Alpha", "icon": "cups/k1.png", "order": 0}, "k9": {"name": "Nine", "icon": "", "order": 1}},
           "drivers": {"d1": {"name": "D", "icons": {"0": "racers/d1_0.png", "2": "racers/d1_2.png"}}, "d2": {"name": "E", "icons": {}}},
           "items": {"banana": {"name": "B", "icon": "items/banana.png"}, "star": {"name": "S", "icon": ""}}}
    check("racemap: the banner has the course's name, the cup's name and icon, and the cc",
          RM("banner", {"course": "c1", "cc": 150}, mkd) == {"course": "Alpha Circuit", "cup": "Alpha Cup", "cupIcon": "cups/k1.png", "cc": "150cc"}
          and RM("banner", {"course": "c2", "cc": 0}, mkd) == {"course": "Beta", "cup": "Nine", "cupIcon": "", "cc": ""})
    check("racemap: a course or cup the game files do not name gets what its key says, never invented art",
          RM("banner", {"course": "made_up_oval", "cc": 200}, None) == {"course": "Made Up Oval", "cup": "", "cupIcon": "", "cc": "200cc"}
          and RM("banner", {"course": "zz"}, mkd)["cupIcon"] == "" and RM("prettyKey", "mount_wario") == "Mount Wario")
    check("racemap: a course has a map only with its picture and a usable camera (else the standings alone)",
          RM("courseMap", {"course": "c1"}, mkd)["map"] == "courses/c1/map.png" and RM("courseMap", {"course": "c2"}, mkd) is None
          and RM("courseMap", {"course": "c3"}, mkd) is None and RM("courseMap", {"course": "c1"}, None) is None and RM("courseMap", None, mkd) is None)
    check("racemap: a face icon is the variant's, else variant 0's, else none (the app draws a round marker); an item icon by key",
          RM("faceIcon", mkd, {"driver": "d1", "variant": 2}) == "racers/d1_2.png" and RM("faceIcon", mkd, {"driver": "d1", "variant": 5}) == "racers/d1_0.png"
          and RM("faceIcon", mkd, {"driver": "d2", "variant": 0}) == "" and RM("faceIcon", mkd, {"driver": "zz", "variant": 0}) == "" and RM("faceIcon", None, None) == ""
          and RM("itemIcon", mkd, "banana") == "items/banana.png" and RM("itemIcon", mkd, "star") == "" and RM("itemIcon", mkd, "zz") == "" and RM("itemIcon", None, "x") == "")
    check("racemap: the constants (zoom factor, time constants, snap share, slide time)",
          RM("constants") == {"zoomFactor": 2.5, "posTau": 0.08, "angleTau": 0.12, "snapShare": 0.2, "slideMs": 420, "viewTau": 0.12})
    pk = {f: open(os.path.join(ROOT, "app", "games", "mk8dx", f)).read() for f in os.listdir(os.path.join(ROOT, "app", "games", "mk8dx")) if f.endswith(".qml")}
    rp = pk["RacePack.qml"]
    check("racepack: a tap on the map (Barry.Input's PanZoomArea) toggles the view, a new race resets it to zoom, the logic is RaceMap.js",
          "import Barry.Input" in rp and "PanZoomArea {" in rp and "onTapped: pack.toggle()" in rp and "Race.toggleView(viewKind)" in rp
          and "Race.newRace(lastRace, race)" in rp and 'property string viewKind: "zoom"' in rp)
    check("racepack: no controller or key input, no buttons, no pinch, pan or drag handlers of its own",
          not any(w in t for t in pk.values() for w in ("Keys.", "PinchHandler", "DragHandler", "WheelHandler", "PointHandler", "MultiPointTouchArea",
                                                        "PinchArea", "Flickable", "ActionButton", "kind: \"close\"", "focus: true")))
    check("racepack: every picture comes from the data folder (fileUrl) with a built-in fallback; the standings are hidden until racing",
          "pack.fileUrl(" in rp and "Race.standingsShown(race)" in rp and "RacerFace {" in rp and "Race.faceIcon(" in rp)
    check("racepack: the player color and the fonts come from theme.json, the cone is on the overview only",
          'theme.colors["player" + n]' in rp and "fonts.race" in rp and 'pack.viewKind === "overview"' in rp)
    cq2 = open(os.path.join(ROOT, "app", "Companion.qml")).read()
    check("racepack: the connection keeps the race and racers sections whole and forgets them with the game",
          "if (p.race !== undefined) race = p.race" in cq2 and "if (p.racers !== undefined) racers" in cq2 and "race = null; racers = []" in cq2)
    # the file itself: no Qt, no game names
    src = open(os.path.join(ROOT, "app", "games", "mk8dx", "RaceMap.js")).read()
    check("racemap: the library starts with .pragma library and has no Qt in it",
          src.startswith(".pragma library") and "Qt." not in src and "import " not in src)


def main():
    tmp = tempfile.mkdtemp(prefix="jinx-companion-")
    sock = os.path.join(tmp, "companion.sock")
    port, token = free_port(), "test-token"
    env = dict(os.environ, BARRY_SERVICE_PORT=str(port), BARRY_SERVICE_TOKEN=token,
               BARRY_APP_DATA=tmp, COMPANION_SOCKET=sock)
    mock = subprocess.Popen([sys.executable, os.path.join(ROOT, "tools", "fake_botw.py"), "--socket", sock,
                             "--fight-every", "0"], stdout=subprocess.DEVNULL)
    svc = subprocess.Popen([sys.executable, os.path.join(ROOT, "app", "service.py")], env=env,
                           stdout=subprocess.DEVNULL)
    ok = True

    def check(name, cond):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + name)
        ok = ok and cond

    try:
        time.sleep(0.8)
        check("web page (Origin) refused", WS(port, token, origin="https://example.com").status == 403)
        check("wrong token refused", WS(port, "nope").status == 403)
        ws = WS(port, token)
        check("upgrade", ws.status == 101)
        ws.send({"v": 1, "type": "hello", "client": "selftest", "clientVersion": "0", "schemas": ["botw/1"]})
        hello = ws.until(lambda m: m["type"] == "hello")
        check("hello names schema + version", hello["schema"] == "botw/1" and hello["title"]["version"] == "1.9")
        st = ws.until(lambda m: m["type"] == "state" and m["full"])
        p = st["payload"]
        check("full state sections", set(p) == {"player", "status", "map", "inventory"})
        rgs = p["map"]["regions"]
        check("stand-in: a partial reveal (rg:04, rg:07, rg:12 on) and points with discovered",
              [r["id"] for r in rgs if r["revealed"]] == ["rg:04", "rg:07", "rg:12"] and len(rgs) == 15
              and any(x["discovered"] for x in p["map"]["points"]) and not all(x["discovered"] for x in p["map"]["points"]))
        seq = st["seq"]
        locked = next(x for x in p["map"]["points"] if x["travel"] and not x["unlocked"])
        open_ = next(x for x in p["map"]["points"] if x["travel"] and x["unlocked"] and x["type"] == "shrine")
        cmds = [("c1", "travel", {"point": locked["id"]}, "refused", "not_unlocked"),
                ("c2", "eat", {"item": "mock:skewer-meat#1"}, "done", None),
                ("c3", "hold", {"item": "mock:apple#1", "count": 5}, "done", None),
                ("c4", "hold", {"item": "mock:apple#1", "count": 1}, "refused", "hands_full"),
                ("c5", "equip", {"item": "mock:blade-twin#1"}, "done", None),
                ("c6", "drop", {"item": "mock:club-oak#1"}, "done", None),
                ("c7", "drop", {"item": "mock:club-oak#1"}, "stale", None),
                ("c8", "eat", {"item": "mock:wood#1"}, "refused", "not_edible"),
                ("c9", "pin_place", {"x": 10, "z": 20, "icon": "star"}, "done", None),
                ("c10", "travel", {"point": open_["id"]}, "done", None)]
        for cid, action, args, want, reason in cmds:
            ws.send({"v": 1, "type": "command", "id": cid, "basedOn": seq, "action": action, "args": args})
            r = ws.until(lambda m: m["type"] == "result" and m["id"] == cid)
            good = r["status"] == want and (reason is None or r.get("reason") == reason)
            check(f"{action} -> {want}{' ' + reason if reason else ''} (got {r['status']} {r.get('reason', '')})", good)
            if r["status"] in ("done", "refused"):
                s = ws.until(lambda m: m["type"] == "state" and m["full"])
                seq = s["seq"]
        s = ws.until(lambda m: m["type"] == "state" and m["full"] is False and "player" in m["payload"])
        pl = s["payload"]["player"]
        check("player moved to the shrine", abs(pl["x"] - open_["x"]) < 600 and abs(pl["z"] - open_["z"]) < 600)
        # Busy: a second command while travel runs.
        ws.send({"v": 1, "type": "command", "id": "b1", "basedOn": seq, "action": "travel", "args": {"point": open_["id"]}})
        ws.send({"v": 1, "type": "command", "id": "b2", "basedOn": seq, "action": "eat", "args": {"item": "mock:apple#1"}})
        r = ws.until(lambda m: m["type"] == "result" and m["id"] == "b2")
        check("second command while one runs -> busy", r["status"] == "busy")
        ws.until(lambda m: m["type"] == "result" and m["id"] == "b1")
        # Combat refusal.
        ws.send({"v": 1, "type": "mock", "set": {"inCombat": True}})
        time.sleep(0.3)
        ws.send({"v": 1, "type": "command", "id": "f1", "basedOn": seq, "action": "travel", "args": {"point": open_["id"]}})
        r = ws.until(lambda m: m["type"] == "result" and m["id"] == "f1")
        check("travel in combat -> refused in_combat", r["status"] == "refused" and r.get("reason") == "in_combat")
        # The emulator going away and coming back.
        mock.terminate()
        mock.wait()
        e = ws.until(lambda m: m["type"] == "event" and m.get("kind") == "channel")
        check("channel lost reported", e["connected"] is False)
        mock = subprocess.Popen([sys.executable, os.path.join(ROOT, "tools", "fake_botw.py"), "--socket", sock],
                                stdout=subprocess.DEVNULL)
        e = ws.until(lambda m: m["type"] == "event" and m.get("kind") == "channel", 8)
        check("channel back", e["connected"] is True)
        check("hello again after reconnect", ws.until(lambda m: m["type"] == "hello")["type"] == "hello")
    finally:
        mock.terminate()
        svc.terminate()
    merge_unit(check)
    merge_e2e(check)
    recipes_unit(check)
    games_unit(check)
    assets_build_unit(check)
    assets_build_e2e(check)
    totk_assets_unit(check)
    totk_assets_e2e(check)
    totk_shape_unit(check)
    totk_e2e(check)
    replay_e2e(check)
    mk8dx_unit(check)
    mk8dx_e2e(check)
    if shutil.which("node"):
        profiles_unit(check)
        race_map_unit(check)
        food_unit(check)
        parity_unit(check)
        depths_unit(check)
        recipes_e2e(check)
        status_e2e(check)
        map_edge_unit(check)
        map_reveal_unit(check)
        reveal_e2e(check)
    else:
        print("SKIP the Recipes logic checks: node is not installed")
    print("ALL PASS" if ok else "SOME FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
