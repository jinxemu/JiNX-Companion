#!/usr/bin/env python3
"""JiNX Companion's service: the bridge between the emulator's companion channel
(a Unix socket, one JSON object per line) and the app's window (a WebSocket,
one JSON object per text frame). QML has a WebSocket client but no Unix
socket, so this is most of the job; messages pass through unchanged
(PROTOCOL.md), except that map points in state messages are merged with the
static points in the data folder's points.json (below).

Barry Launcher starts it before the app's window (barry_apps.start_service)
with BARRY_SERVICE_PORT and BARRY_SERVICE_TOKEN, and stops it after.

  GET /ws?token=T      WebSocket: the channel, one connection to the
                       emulator per window connection
  GET /status          {"socket": path, "reachable": bool}
  GET /tiles           the map tiles' meta.json from the app's data folder
  GET /assets          the game assets in the data folder (as on the WebSocket)
  GET /recipes         the checked recipes.json (as on the WebSocket), or 404

One data folder per game: the files below are read from dataDir/<schema with "/" as "-">/
(botw-1, totk-1, mk8dx-1), the game being the schema of the emulator's hello (the last one before
any; dataDir/active-game). A game's layers (totk/1: sky, surface, depths) each have their
own tiles and reveal in a folder of their name. Files an older version left in dataDir/ are
moved into botw-1/ once at start. The events carry the game and the layer.

Besides the channel's messages, the WebSocket carries messages of the
service's own: {"v": 1, "type": "event", "kind": "assets", "theme": {...} |
null, "icons": [...], "tiles": {...} | null, "hidden": {...} | null, "cells": {...} | null, "stamp": n,
"tilesStamp": n},
{"v": 1, "type": "event", "kind": "recipes", "recipes": {...} | null} and
{"v": 1, "type": "event", "kind": "reveal", "reveal": {...} | null}, each at
connect and whenever the asset builder writes the data folder
(docs/ASSETS.md, GameTheme.qml, RecipesView.qml, MapView.qml). The recipes are
recipes.json, checked: only well-formed names, groups, dishes and slots. The
reveal is regions.json and labels.json, checked: each tower's region outline
and cell table, and the area labels (the map's reveal, MapReveal.js); a layer with a
reveal.json of circles instead (the Depths) gets {"kind": "circles", "radius", "circles", "labels"};
"hidden" is the meta.json of tiles_hidden/, the unrevealed look, "cells" that of
tiles_cells/ (the pictures of partly revealed cells and each cell's tower mask).

The assets from the emulator: JiNX builds a game's assets itself, on the device, from the running
game (docs/ASSETS.md, "Making the assets"). At every connection to the channel whose hello names a game
JiNX can build for (botw/1, totk/1, mk8dx/1: by its schema, or by its title while no module has said one), the service
sends {"v": 1, "type": "assets.build", "id": "wf-assets-<n>", "schema", "out": the game's data folder,
"priority": {"cells": [...]}} (JiNX skips what is up to date), and again whenever the priority changes:
the cells the activated towers' regions touch (regions.json, else tiles_cells/meta.json's masks), nearest
the player first; with no tower or no region data yet, the player's cell and its 8 neighbors. A game with
layers (totk/1) gets "priority": {"layer": the player's, "layers": {layer: [...]}}: on the surface and in the
sky the activated regions' cells as above (each layer's own files), in the Depths the cells a lit Lightroot's
circle touches (reveal.json), the player's surroundings on the player's layer while nothing is unlocked there;
again when the player's layer changes or a Lightroot is lit too. JiNX's
answer to it and its assets.progress / assets.done / assets.failed events are not passed on; the window
gets {"v": 1, "type": "event", "kind": "assetsBuild", "game", "state": "building" | "done" | "failed" |
"idle", "percent": 0..100, "part", "reason", "message"} instead (at most about one a second while
building). Each progress event also makes the service look at the data folder at once, so files that
appear mid-build reach the window; the assets event's "tilesStamp" (assets-progress.json's stamp) moves
whenever new tiles may be there, and the window then tries again the tiles it could not load.

Map points: the game module sends only live flags per point ({id, unlocked,
travel, discovered}); names and places come from points.json, which the asset builder
writes from the player's game files. Every state message whose payload has a
map section is sent to the window with map.points = the static points from
points.json (in its order) with the game's flags by id; a static point the
game did not mention is not unlocked and not a travel target; a point the
game sent that points.json lacks is kept if it carries a position (x, z),
else dropped (logged once per id). Without a usable points.json, state
passes unchanged.

Item names: the module may send inventory items (and held entries) without
a display name; the service fills in the name from the data folder's
items.json by the item's internal name (the key after "item:", before the
first "|"). A name the game sends always wins. The same file gives an item's tile facts, which the
service adds when the game sends none: `power`, `stack` and `shots` (a bow's burst).

The window's hello: the game module sends a full state only at its start, after a
loading screen, after a command's result and when a client says hello; otherwise only
what changes (nothing while the player stands still). The window says hello as its
WebSocket opens, mostly before this service has reached the emulator, so the service
keeps it and says it again on every connection to the channel; without that a window
would wait for the game to change before it shows the inventory, status and map points.

Every request needs the token (X-Barry-Token header or ?token=), and a
request with an Origin header (a web page) is refused.

The channel's socket: $COMPANION_SOCKET, or $XDG_RUNTIME_DIR/JiNX/companion.sock, then the old
name's $XDG_RUNTIME_DIR/edinx/companion.sock. Standard library only.
"""
import asyncio
import base64
import hashlib
import hmac
import json
import math
import os
import re
import struct
import sys
import tempfile
import time
from urllib.parse import parse_qs, urlsplit

PORT = int(os.environ.get("BARRY_SERVICE_PORT") or 0)
TOKEN = os.environ.get("BARRY_SERVICE_TOKEN") or ""
DATA = os.environ.get("BARRY_APP_DATA") or ""
RUN = os.environ.get("XDG_RUNTIME_DIR") or os.path.join(tempfile.gettempdir(), f"run-{os.getuid()}")
# JiNX's socket first, then the old name's (Edinx) while devices still have the old emulator.
SOCKETS = ([os.environ["COMPANION_SOCKET"]] if os.environ.get("COMPANION_SOCKET")
           else [os.path.join(RUN, "JiNX", "companion.sock"), os.path.join(RUN, "edinx", "companion.sock")])


def socket_path():
    """The channel's socket as it is now: the first of SOCKETS that is there, else JiNX's."""
    return next((p for p in SOCKETS if os.path.exists(p)), SOCKETS[0])


MAX = 1 << 20  # one message, both ways (PROTOCOL.md)
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

# ------------------------------------------------------------- games

# One data folder per game: dataDir/<dir>/ (theme/, icons/, points.json, ...). The
# game is the schema the emulator's hello names; until one has, it is the one
# seen last (dataDir/active-game), else the first. A game's layers each have a folder
# under it holding their own tiles/, tiles_hidden/, tiles_cells/, regions.json and
# labels.json: "" is the game folder itself (a game with one layer), else its name.
# This mirrors app/Profiles.js.
GAMES = {
    "botw/1": {"dir": "botw-1", "layers": [("surface", "")]},
    "totk/1": {"dir": "totk-1", "layers": [("sky", "sky"), ("surface", "surface"), ("depths", "depths")]},
    # The race screen: no tile pyramid, no points, no inventory; one course map picture per course (mk8dx_assets).
    "mk8dx/1": {"dir": "mk8dx-1", "layers": [("course", "")]},
}
FIRST_GAME = "botw/1"
# What an older app version wrote straight into the data folder: BotW's, moved once into botw-1/.
LEGACY = ("theme", "icons", "tiles", "tiles_hidden", "tiles_cells", "points.json", "items.json", "recipes.json",
          "regions.json", "labels.json")
ACTIVE = {"schema": FIRST_GAME}


def gdir(schema=None):
    """The data folder of the game (the active one by default); "" without a data folder."""
    return os.path.join(DATA, GAMES[schema or ACTIVE["schema"]]["dir"]) if DATA else ""


def ldirs(schema=None):
    """[(layer id, its folder)] of the game."""
    g = gdir(schema)
    return [(lid, os.path.join(g, sub) if sub else g) for lid, sub in GAMES[schema or ACTIVE["schema"]]["layers"]]


def migrate_legacy():
    """Moves the BotW files an older version left in the data folder into botw-1/ (a move, never a copy;
    a file already there stays and the old one is left alone). Safe to run again: it does nothing once done."""
    if not DATA:
        return 0
    old = [n for n in LEGACY if os.path.lexists(os.path.join(DATA, n))]
    if not old:
        return 0
    dest, moved = gdir(FIRST_GAME), 0
    os.makedirs(dest, exist_ok=True)
    for n in old:
        to = os.path.join(dest, n)
        if os.path.lexists(to):
            continue
        try:
            os.rename(os.path.join(DATA, n), to)
            moved += 1
        except OSError as e:
            log(f"could not move {n} into {GAMES[FIRST_GAME]['dir']}/: {e}")
    if moved:
        log(f"moved {moved} BotW items into {GAMES[FIRST_GAME]['dir']}/")
    return moved


def load_active():
    """The game seen last, from dataDir/active-game."""
    try:
        with open(os.path.join(DATA, "active-game")) as fh:
            s = fh.read().strip()
        return s if s in GAMES else FIRST_GAME
    except OSError:
        return FIRST_GAME


# ------------------------------------------------------------- game assets

# The game's own look, map tiles and item icons, made on the device from the
# player's own game files (docs/ASSETS.md) into the app's data folder. They
# may be built after the app is installed, or rebuilt while it runs, so the
# service watches for them and tells the window (GameTheme.qml).

SAFE_COLOR = re.compile(r"^#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")


def read_json(path, limit=4 << 20):
    try:
        with open(path, "rb") as fh:
            v = json.loads(fh.read(limit))
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def inside(base, rel):
    """rel as a path under base, or None: relative, no "..", and the file exists."""
    if not isinstance(rel, str) or not rel or rel.startswith("/") or "\\" in rel:
        return None
    parts = rel.split("/")
    if any(p in ("", ".", "..") for p in parts):
        return None
    path = os.path.join(base, *parts)
    return rel if os.path.isfile(path) else None


def mtime(path):
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return 0


def theme_file(tdir, rel):
    """A theme.json file name as a path under theme/ (`inside`): the Zelda games name them from theme/ itself, mk8dx/1
    from the game folder ("theme/coin.png"), which is tried when the first reading finds no file."""
    got = inside(tdir, rel)
    if got is None and isinstance(rel, str) and rel.startswith("theme/"):
        got = inside(tdir, rel[len("theme/"):])
    return got


def game_theme(tdir):
    """theme/theme.json, checked: only colors, fonts and images that are well
    formed and whose files exist. None when there is no usable theme."""
    tj = read_json(os.path.join(tdir, "theme.json"))
    if tj.get("version", tj.get("v")) != 1:      # mk8dx/1's theme.json (docs/ASSETS-MK8DX.md) writes "v"
        return None
    colors = {k: v for k, v in (tj.get("colors") or {}).items()
              if isinstance(k, str) and isinstance(v, str) and SAFE_COLOR.match(v)}
    fonts = {}
    for k, v in (tj.get("fonts") or {}).items():
        f = theme_file(tdir, v.get("file") if isinstance(v, dict) else v)
        if isinstance(k, str) and f:
            fonts[k] = f
    images = {}
    for k, v in (tj.get("images") or {}).items():
        if isinstance(v, str):                   # mk8dx/1: a path from the game folder ("theme/coin.png")
            v = {"file": v}
        if not isinstance(k, str) or not isinstance(v, dict):
            continue
        f = theme_file(tdir, v.get("file"))
        if not f:
            continue
        img = {"file": f}
        sl = v.get("slice")
        if isinstance(sl, list) and len(sl) == 4 and all(isinstance(n, (int, float)) and 0 <= n < 4096 for n in sl):
            img["slice"] = [int(n) for n in sl]
        images[k] = img
    out = {"colors": colors, "fonts": fonts, "images": images}
    for k in ("tileLayout", "descLayout"):    # where the game puts the tile and description parts (numbers only)
        v = layout_numbers(tj.get(k))
        if v:
            out[k] = v
    return out


def layout_numbers(v, depth=0):
    """A layout object of theme.json cut down to numbers, lists of numbers, true and false, colors, short plain strings
    and nested objects."""
    if isinstance(v, dict) and depth < 4:
        out = {}
        for k, x in v.items():
            if not (isinstance(k, str) and re.match(r"^[A-Za-z]{1,16}$", k)):
                continue
            y = layout_numbers(x, depth + 1)
            if y is not None:
                out[k] = y
        return out
    if isinstance(v, list) and len(v) <= 4 and all(num(n) for n in v):
        return list(v)
    if num(v) or isinstance(v, bool):
        return v
    if isinstance(v, str) and (re.match(r"^[a-z]{1,12}$", v) or SAFE_COLOR.match(v)):
        return v
    return None


SAFE_KEY = re.compile(r"^[a-z0-9_]{1,64}$")   # a course, driver, item or cup key (docs/ASSETS-MK8DX.md)


def finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and abs(v) < COORD * 100


def camera_of(path):
    """A course's camera.json, checked: {width, height, toMap: 2 x 4 numbers, fit: 4 numbers, u1 > u0, v1 > v0}, else None."""
    c = read_json(path, 65536)
    tm, fit = c.get("toMap"), c.get("fit")
    if not (isinstance(tm, list) and len(tm) == 2 and all(isinstance(r, list) and len(r) == 4 and all(finite(n) for n in r) for r in tm)
            and isinstance(fit, list) and len(fit) == 4 and all(finite(n) for n in fit) and fit[2] > fit[0] and fit[3] > fit[1]
            and all(small_int(c.get(k)) and c[k] > 0 for k in ("width", "height"))):
        return None
    return {"width": c["width"], "height": c["height"], "toMap": [list(r) for r in tm], "fit": list(fit)}


def mk8dx_assets():
    """What the race screen needs from dataDir/mk8dx-1/ (docs/ASSETS-MK8DX.md), checked and in one piece so the window
    needs no file access: {"courses": {key: {name, cup, cupName, order, battle, map, camera}}, "drivers": {key: {name,
    icons: {variant: path}}}, "items": {key: {name, icon}}, "cups": {key: {name, icon, order}}}. A path is kept only when its
    file is there; a course without a usable map picture and camera has neither (the app then shows the standings alone)."""
    g = gdir("mk8dx/1")

    def text(v):
        return v[:80] if safe_text(v, 200) else ""

    def table(name, key):
        v = read_json(os.path.join(g, name)).get(key)
        return {k: e for k, e in v.items() if isinstance(k, str) and SAFE_KEY.match(k) and isinstance(e, dict)} if isinstance(v, dict) else {}
    courses, drivers, items, cups = {}, {}, {}, {}
    for k, e in table("courses.json", "courses").items():
        c = {"name": text(e.get("name")) or k, "cup": e.get("cup") if isinstance(e.get("cup"), str) and SAFE_KEY.match(e["cup"]) else "",
             "cupName": text(e.get("cupName")), "order": e["order"] if small_int(e.get("order")) else 0, "battle": e.get("battle") is True}
        mp, cam = inside(g, e.get("map")), inside(g, e.get("camera"))
        camera = camera_of(os.path.join(g, cam)) if cam else None
        if mp and camera:
            c["map"], c["camera"] = mp, camera
        courses[k] = c
    for k, e in table("racers.json", "drivers").items():
        icons = e.get("icons") if isinstance(e.get("icons"), dict) else {}
        drivers[k] = {"name": text(e.get("name")) or k,
                      "icons": {v: f for v, f in ((v, inside(g, rel)) for v, rel in icons.items() if isinstance(v, str) and v.isdigit()) if f}}
    for k, e in table("items.json", "items").items():
        items[k] = {"name": text(e.get("name")), "icon": inside(g, e.get("icon")) or ""}
    for k, e in table("cups.json", "cups").items():
        cups[k] = {"name": text(e.get("name")) or k, "icon": inside(g, e.get("icon")) or "", "order": e["order"] if small_int(e.get("order")) else 0}
    return {"courses": courses, "drivers": drivers, "items": items, "cups": cups}


PROGRESS = {}  # a game folder's assets-progress.json -> the last stamp read from it


def progress_stamp():
    """The stamp of the active game's assets-progress.json (JiNX's build: it rises whenever new files are
    there); the last good one while the file is being rewritten, 0 without one."""
    path = os.path.join(gdir(), "assets-progress.json")
    v = read_json(path, 16 << 20).get("stamp")
    if isinstance(v, int) and not isinstance(v, bool) and v >= 0:
        PROGRESS[path] = v
    elif not os.path.exists(path):
        PROGRESS.pop(path, None)
    return PROGRESS.get(path, 0)


def assets():
    """What the window needs to know about the data folder: the active game, its game
    theme (or None), the item icons there are, per layer the tiles' meta.json files (or None),
    a stamp that changes when any of them is rebuilt, and "tilesStamp", which moves while JiNX
    adds tiles (progress_stamp). "tiles", "hidden" and "cells" repeat the first layer's."""
    schema = ACTIVE["schema"]
    if not DATA:
        return {"game": schema, "theme": None, "icons": [], "tiles": None, "hidden": None, "cells": None,
                "layers": {lid: {"tiles": None, "hidden": None, "cells": None} for lid, _ in ldirs()}, "stamp": 0,
                "tilesStamp": 0}
    tdir, idir = os.path.join(gdir(), "theme"), os.path.join(gdir(), "icons")
    mk = schema == "mk8dx/1"
    try:
        have = {n[:-4] for n in os.listdir(idir) if n.endswith(".png")}
    except OSError:
        have = set()
    listed = read_json(os.path.join(idir, "index.json")).get("items")
    icons = sorted(n for n in listed if isinstance(n, str) and n in have) if isinstance(listed, list) else sorted(have)
    files = [os.path.join(tdir, "theme.json"), tdir, idir, os.path.join(idir, "index.json")]
    if mk:   # the race screen's files: a rebuild moves the stamp, which the window adds to every picture's URL
        files += [os.path.join(gdir(), n) for n in ("assets.json", "courses.json", "racers.json", "items.json", "cups.json",
                                                    "courses", "racers", "items", "cups")]
    layers = {}
    for lid, ld in ldirs():
        layers[lid] = {"tiles": read_json(os.path.join(ld, "tiles", "meta.json"), 65536) or None,
                       "hidden": read_json(os.path.join(ld, "tiles_hidden", "meta.json"), 65536) or None,
                       "cells": read_json(os.path.join(ld, "tiles_cells", "meta.json"), 262144) or None}
        files += [os.path.join(ld, d, "meta.json") for d in ("tiles", "tiles_hidden", "tiles_cells")]
    stamp = max(mtime(f) for f in files) // 1000000
    first = layers[ldirs()[0][0]]
    out = {"game": schema, "theme": game_theme(tdir), "icons": icons, "tiles": first["tiles"], "hidden": first["hidden"],
           "cells": first["cells"], "layers": layers, "stamp": stamp, "tilesStamp": progress_stamp()}
    if mk:
        out["mk8dx"] = mk8dx_assets()
    return out


class AssetWatch:
    """Calls back (kind, payload) when the assets or the recipes changed:
    inotify on Linux (the data folder, the active game's folder with its theme/, icons/ and each
    layer's tiles/, tiles_hidden/ and tiles_cells/, added as they appear), else a look every 3 s;
    also a look soon after kick() (JiNX's build said it wrote files). At most a look a second."""

    def __init__(self):
        self.listeners = set()
        self.last = None
        self.last_recipes = False  # a stamp of recipes.json; False before the first look
        self.last_reveal = {}      # the same for regions.json + labels.json, per layer
        self.libc = None
        self.fd = None
        self.ev = None             # set: something changed (made in run, inside the loop)

    def kick(self):
        if self.ev is not None:
            self.ev.set()

    async def run(self):
        loop = asyncio.get_running_loop()
        self.ev = asyncio.Event()
        ino = self._inotify()
        if ino:
            def readable():
                try:
                    os.read(self.fd, 65536)
                except OSError:
                    pass
                self.ev.set()
            loop.add_reader(self.fd, readable)
        while True:
            try:
                await asyncio.wait_for(self.ev.wait(), None if ino else 3)
            except asyncio.TimeoutError:
                pass
            if self.ev.is_set():
                await asyncio.sleep(1)  # settle: a build writes many files (and keeps the window's events to one a second)
            self.ev.clear()
            if ino:
                self._watch()
            await self.check()

    def _inotify(self):
        if not sys.platform.startswith("linux") or not DATA:
            return False
        try:
            import ctypes
            self.libc = ctypes.CDLL(None, use_errno=True)
            self.fd = self.libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
            if self.fd < 0:
                return False
            self._watch()
            return True
        except (OSError, AttributeError):
            return False

    def _watch(self):
        mask = 0x2 | 0x8 | 0x80 | 0x100 | 0x200 | 0x40  # MODIFY CLOSE_WRITE MOVED_TO CREATE DELETE MOVED_FROM
        dirs = [DATA, gdir(), os.path.join(gdir(), "theme"), os.path.join(gdir(), "icons")]
        if ACTIVE["schema"] == "mk8dx/1":
            dirs += [os.path.join(gdir(), d) for d in ("courses", "racers", "items", "cups")]
        for _, ld in ldirs():
            dirs += [ld] + [os.path.join(ld, d) for d in ("tiles", "tiles_hidden", "tiles_cells")]
        for d in dirs:
            if os.path.isdir(d):  # adding a watch twice keeps one
                self.libc.inotify_add_watch(self.fd, d.encode(), mask)

    async def check(self):
        a = assets()
        if a != self.last:
            self.last = a
            for cb in list(self.listeners):
                await cb("assets", a)
        RECIPES.get()
        if RECIPES.key != self.last_recipes:
            self.last_recipes = RECIPES.key
            for cb in list(self.listeners):
                await cb("recipes", RECIPES.doc)
        REVEAL.get()
        for lid, _ in ldirs():
            if REVEAL.keys.get(lid) != self.last_reveal.get(lid, False):
                self.last_reveal[lid] = REVEAL.keys.get(lid)
                for cb in list(self.listeners):
                    await cb("reveal", (lid, REVEAL.docs.get(lid)))

    async def switch(self, schema):
        """The emulator runs another game: its folder, its files. Everything is sent again."""
        if schema not in GAMES or schema == ACTIVE["schema"]:
            return
        ACTIVE["schema"] = schema
        log(f"game: {schema} ({GAMES[schema]['dir']}/)")
        if DATA:
            try:
                with open(os.path.join(DATA, "active-game"), "w") as fh:
                    fh.write(schema + "\n")
            except OSError:
                pass
        for o in (POINTS, ITEMS, RECIPES):
            o.key = None
        REVEAL.keys, REVEAL.docs = {}, {}
        POINTS.warned = set()
        self.last_recipes = False
        self.last_reveal = {}
        if self.fd is not None:
            self._watch()
        await self.check()


WATCH = AssetWatch()


# ------------------------------------------------------------- map points

POINT_TYPES = {"tower", "shrine", "stable", "village", "divine_beast", "travel_medallion", "landmark",
               "lightroot", "chasm", "sky_island", "cave", "well", "temple"}  # the last six: Tears of the Kingdom
SAFE_LAYER = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
SAFE_ID = re.compile(r"^[A-Za-z0-9_@:.#/+\-]{1,128}$")
COORD = 1e6  # far beyond any map; a sanity limit, not the map's size


def num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < COORD  # NaN fails too


def load_points(path):
    """points.json, checked: (points, bounds). Points keep only well-formed
    static fields (id, type, name, x, y, z, travel); a bad entry is left out,
    a repeated id keeps the first. (None, None) when there is no usable file."""
    pj = read_json(path)
    if pj.get("version") != 1 or not isinstance(pj.get("points"), list):
        return None, None
    out, seen = [], set()
    for p in pj["points"]:
        if not isinstance(p, dict):
            continue
        pid, typ, nm = p.get("id"), p.get("type"), p.get("name")
        if not isinstance(pid, str) or not SAFE_ID.match(pid) or pid in seen or typ not in POINT_TYPES:
            continue
        if nm is not None and (not isinstance(nm, str) or len(nm) > 200 or any(ord(c) < 32 for c in nm)):
            continue
        pos = {k: p.get(k) for k in ("x", "y", "z")}
        if any(v is not None and not num(v) for v in pos.values()):
            continue
        seen.add(pid)
        pt = dict({"id": pid, "type": typ, "name": nm, "travel": p.get("travel") is True}, **pos)
        if isinstance(p.get("layer"), str) and SAFE_LAYER.match(p["layer"]):  # a game with layers; else none
            pt["layer"] = p["layer"]
        out.append(pt)
    b = pj.get("bounds")
    bounds = [float(n) for n in b] if isinstance(b, list) and len(b) == 4 and all(num(n) for n in b) else None
    return (out or None), bounds


class StaticPoints:
    """dataDir/points.json, read again whenever the file changes."""

    def __init__(self):
        self.key = None
        self.points = self.bounds = None
        self.warned = set()  # ids already logged as dropped

    def get(self):
        path = os.path.join(gdir(), "points.json") if DATA else ""
        try:
            st = os.stat(path)
            key = (st.st_mtime_ns, st.st_size, st.st_ino)
        except OSError:
            key = None
        if key != self.key:
            self.key = key
            self.points, self.bounds = load_points(path) if key else (None, None)
            if key:
                log(f"points.json: {len(self.points or [])} points" if self.points else "points.json: not usable, ignored")
        return self.points

    def merge(self, live):
        """The window's map.points from the game's (possibly flag-only) points."""
        by_id = {}
        for g in live if isinstance(live, list) else []:
            gid = g.get("id") if isinstance(g, dict) else None
            if isinstance(gid, str) and gid not in by_id:
                by_id[gid] = g
            elif not isinstance(gid, str) and "<no id>" not in self.warned:
                self.warned.add("<no id>")
                log("map point without an id dropped")
        out = []
        for s in self.points:
            m = dict(s)
            g = by_id.pop(s["id"], None)
            if g is None:
                m["unlocked"] = m["travel"] = False
            else:
                m["unlocked"] = g.get("unlocked") is True
                if isinstance(g.get("discovered"), bool):  # absent: the module could not read it
                    m["discovered"] = g["discovered"]
                if isinstance(g.get("cleared"), bool):  # a shrine done (totk/1)
                    m["cleared"] = g["cleared"]
                if isinstance(g.get("travel"), bool):
                    m["travel"] = g["travel"]
                for k in ("x", "y", "z"):  # a place only the save knows (the travel medallion)
                    if m[k] is None and num(g.get(k)):
                        m[k] = g[k]
                if m["name"] is None and isinstance(g.get("name"), str):
                    m["name"] = g["name"]
                if "layer" not in m and isinstance(g.get("layer"), str) and SAFE_LAYER.match(g["layer"]):
                    m["layer"] = g["layer"]
            if m["name"] is None:
                m["name"] = ""
            if num(m["x"]) and num(m["z"]):  # nowhere to draw it otherwise
                out.append(m)
        for gid, g in by_id.items():
            if num(g.get("x")) and num(g.get("z")):
                out.append(g)
            elif gid not in self.warned:
                self.warned.add(gid)
                log(f"map point {gid[:80]!r} is not in points.json and has no position: dropped")
        return out

    def apply(self, mp):
        """Merges a state's map section in place."""
        mp["points"] = self.merge(mp.get("points"))
        if self.bounds and not (isinstance(mp.get("bounds"), list) and len(mp["bounds"]) == 4):
            mp["bounds"] = self.bounds


SAFE_ITEM = re.compile(r"^[A-Za-z0-9_.\-]{1,128}$")


def load_item_names(path):
    """items.json, checked: {internal name: display name}, or None."""
    doc = read_json(path)
    names = doc.get("names")
    if doc.get("version") != 1 or not isinstance(names, dict):
        return None
    out = {k: v for k, v in names.items()
           if isinstance(k, str) and SAFE_ITEM.match(k) and isinstance(v, str) and v
           and len(v) <= 200 and not any(ord(c) < 32 for c in v)}
    return out or None


ELIXIR = "Item_Cook_C_17"


def load_cook_names(path):
    """items.json's cooked-dish words, checked: ({effect kind: adjective}, {effect kind: {name, icon}}), where icon
    is the icon's name in icons/ (no folder, no .png). Empty when the file has none (an older one)."""
    doc = read_json(path)
    adj, eli = {}, {}
    for k, v in (doc.get("dishNames") if isinstance(doc.get("dishNames"), dict) else {}).items():
        if k in WORD_KINDS and safe_text(v, 60):
            adj[k] = v
    for k, e in (doc.get("elixirs") if isinstance(doc.get("elixirs"), dict) else {}).items():
        m = re.match(r"^icons/([A-Za-z0-9_.\-]+)\.png$", str(e.get("icon"))) if isinstance(e, dict) else None
        if k in WORD_KINDS and m and safe_text(e.get("name"), 80):
            eli[k] = {"name": e["name"], "icon": m.group(1)}
    return adj, eli


def desc_text(v):
    """A game text with its line breaks (and no other control characters), or None."""
    return v if isinstance(v, str) and 0 < len(v) <= 800 and not any(ord(c) < 32 and c != "\n" for c in v) else None


def load_descs(path):
    """items.json's item descriptions, checked: ({item name: text}, {kind: {level: text}} for the effect
    sentences of cooked dishes, the same for the elixirs). Empty when the file has none."""
    doc = read_json(path)
    desc = {k: t for k, v in (doc.get("desc") if isinstance(doc.get("desc"), dict) else {}).items()
            if isinstance(k, str) and SAFE_ITEM.match(k) and (t := desc_text(v))}
    def by_level(src):
        out = {}
        for k, lv in (src if isinstance(src, dict) else {}).items():
            if k in WORD_KINDS and isinstance(lv, dict):
                got = {int(n): t for n, v in lv.items() if str(n) in ("1", "2", "3") and (t := desc_text(v))}
                if got:
                    out[k] = got
        return out
    return desc, by_level(doc.get("effectDesc")), by_level(doc.get("elixirDesc"))


def load_tile_facts(path):
    """items.json's tile facts, checked: ({item name: base power}, {item name: shows a count}, {bow name: shots}).
    Empty when the file has none (an older one)."""
    doc = read_json(path)
    def table(key, ok):
        src = doc.get(key)
        return {k: v for k, v in (src if isinstance(src, dict) else {}).items()
                if isinstance(k, str) and SAFE_ITEM.match(k) and ok(v)}
    def whole(v, lo, hi):
        return isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi
    return (table("power", lambda v: whole(v, 0, 9999)), table("stack", lambda v: isinstance(v, bool)),
            table("shots", lambda v: v in (2, 3, 5)))


class ItemNames:
    """dataDir/items.json (item display names), read again whenever it changes."""

    def __init__(self):
        self.key = None
        self.names = None
        self.dish, self.elixirs = {}, {}   # a cooked dish's effect adjectives, the elixirs' names and icons
        self.desc, self.dish_fx, self.elixir_fx = {}, {}, {}   # item texts, a dish's effect sentences, the elixirs' texts
        self.power, self.stack, self.shots = {}, {}, {}   # what the tile shows: base power, count or not, a bow's burst

    def get(self):
        path = os.path.join(gdir(), "items.json") if DATA else ""
        try:
            st = os.stat(path)
            key = (st.st_mtime_ns, st.st_size, st.st_ino)
        except OSError:
            key = None
        if key != self.key:
            self.key = key
            self.names = load_item_names(path) if key else None
            self.dish, self.elixirs = load_cook_names(path) if key else ({}, {})
            self.desc, self.dish_fx, self.elixir_fx = load_descs(path) if key else ({}, {}, {})
            self.power, self.stack, self.shots = load_tile_facts(path) if key else ({}, {}, {})
            if key:
                log(f"items.json: {len(self.names)} names" if self.names else "items.json: not usable, ignored")
        return self.names

    def name(self, key):
        """The display name for an item key ("item:<internal name>|..." or the bare internal name)."""
        if not isinstance(key, str) or not self.names:
            return None
        base = key[5:] if key.startswith("item:") else key
        return self.names.get(base.split("|", 1)[0])

    def cooked(self, it, nm):
        """The shown name of a cooked dish (the game's own rule, items.json's dishNames and elixirs): a dish with an
        effect is its adjective and its own name ("Mighty" + "Mushroom Skewer"), an elixir is named for its effect
        and gets that effect's bottle (`icon`, the icon's name). A dish that only restores hearts keeps its name.
        Only for names filled in here: one the module sends stands."""
        fx = it.get("effect") if isinstance(it.get("effect"), dict) else None
        kind = fx.get("kind") if fx else None
        base = str(it.get("key", ""))[5:].split("|", 1)[0] if str(it.get("key", "")).startswith("item:") else ""
        if kind is None or not (self.dish or self.elixirs):
            return nm
        if base == ELIXIR:
            e = self.elixirs.get(kind)
            if e:
                it["icon"] = e["icon"]
                return e["name"]
            return nm
        if (it.get("category") == "food" or base.startswith("Item_Cook_")) and kind in self.dish:
            return self.dish[kind] + " " + nm
        return nm

    def describe(self, it):
        """The game's text of an item, `desc`, when items.json has it (and the module sent none): a cooked dish is its
        effect's sentence (for its level, else the highest level below) and then its own text, an elixir the elixir
        text for its effect, any other item its own text."""
        if not (self.desc or self.elixir_fx) or not isinstance(it, dict) or it.get("desc"):
            return
        key = str(it.get("key", ""))
        base = key[5:].split("|", 1)[0] if key.startswith("item:") else ""
        fx = it.get("effect") if isinstance(it.get("effect"), dict) else {}
        kind, lv = fx.get("kind"), fx.get("level")
        def pick(table):
            levels = table.get(kind) or {}
            n = lv if isinstance(lv, int) and not isinstance(lv, bool) and lv >= 1 else 1
            ok = [k for k in levels if k <= n]
            return levels[max(ok)] if ok else levels[min(levels)] if levels else ""
        if base == ELIXIR:
            text = pick(self.elixir_fx)
        else:
            text = (pick(self.dish_fx) if (it.get("category") == "food" or base.startswith("Item_Cook_")) else "") + self.desc.get(base, "")
        if text:
            it["desc"] = text

    def tile(self, it):
        """The tile facts of an item, from items.json, for what the module sent none of: `power` (the base power of a
        weapon, bow, shield or armor), `stack` (the game shows a count for this item, whatever the count) and `shots`
        (a bow's burst: 2, 3 or 5). A value the module sends is kept."""
        if not isinstance(it, dict):
            return
        key = str(it.get("key", ""))
        base = key[5:].split("|", 1)[0] if key.startswith("item:") else ""
        for field, table in (("power", self.power), ("stack", self.stack), ("shots", self.shots)):
            if field not in it and base in table:
                it[field] = table[base]

    def apply(self, inv):
        """Fills in missing names in a state's inventory section, in place. A fused part is sent by its
        internal name (totk/1): it becomes its display name, or the part is left out when there is none."""
        def fill(it, keyfield):
            if isinstance(it, dict) and not (isinstance(it.get("name"), str) and it["name"]):
                nm = self.name(it.get(keyfield))
                if nm:
                    it["name"] = self.cooked(it, nm)
        def fused(it):
            f = it.get("fused") if isinstance(it, dict) else None
            if f is None:
                return
            nm = self.name(f.get("name")) if isinstance(f, dict) else None
            if nm:
                f["name"] = nm
            else:
                del it["fused"]
        for cat in inv.get("categories") or []:
            for it in (cat.get("items") or []) if isinstance(cat, dict) else []:
                fill(it, "key")
                self.describe(it)
                self.tile(it)
                fused(it)
        for h in inv.get("held") or []:
            fill(h, "item")


EFFECT_KINDS = {"attack_up", "defense_up", "cold_resist", "heat_resist", "shock_resist", "fire_resist", "speed",
                "stealth", "stamina", "extra_stamina", "extra_hearts"}
# the effects items.json has words for: the above and the ones only totk/1 has (the recipes' ingredient table keeps the
# set above)
WORD_KINDS = EFFECT_KINDS | {"life_repair", "glow", "grip", "swim_speed", "gloom_guard", "attack_up_hot", "attack_up_cold",
                             "attack_up_thunderstorm"}


def safe_text(v, limit=200):
    return isinstance(v, str) and 0 < len(v) <= limit and not any(ord(c) < 32 for c in v)


def small_int(v):
    return isinstance(v, int) and not isinstance(v, bool) and abs(v) < 100000


def load_recipes(path):
    """recipes.json, checked, or None: names, groups (label + member items),
    ingredients (hp, fx, pts), and dishes with their variants of up to five
    slots. A bad entry is left out; a dish with no usable variant too."""
    doc = read_json(path)
    if doc.get("version") != 1 or not isinstance(doc.get("dishes"), list):
        return None
    ok_name = lambda n: isinstance(n, str) and SAFE_ITEM.match(n) is not None
    raw = doc.get("names") if isinstance(doc.get("names"), dict) else {}
    names = {k: v for k, v in raw.items() if ok_name(k) and safe_text(v)}
    groups = {}
    for k, g in (doc.get("groups") if isinstance(doc.get("groups"), dict) else {}).items():
        if ok_name(k) and isinstance(g, dict) and safe_text(g.get("label"), 40) and isinstance(g.get("items"), list):
            groups[k] = {"label": g["label"], "items": [n for n in g["items"][:200] if n in names]}
    ingredients = {}
    for k, v in (doc.get("ingredients") if isinstance(doc.get("ingredients"), dict) else {}).items():
        if ok_name(k) and isinstance(v, dict):
            e = {f: v[f] for f in ("hp", "pts") if small_int(v.get(f))}
            if v.get("fx") in EFFECT_KINDS:
                e["fx"] = v["fx"]
            ingredients[k] = e
    dishes = []
    for d in doc["dishes"][:400]:
        if not isinstance(d, dict) or d.get("id") not in names or not isinstance(d.get("variants"), list):
            continue
        variants = []
        for v in d["variants"][:12]:
            sl = []
            for s in (v.get("slots") if isinstance(v, dict) and isinstance(v.get("slots"), list) else [])[:5]:
                its = [n for n in (s.get("items") if isinstance(s, dict) and isinstance(s.get("items"), list) else [])[:200]
                       if n in names]
                gs = [g for g in (s.get("groups") if isinstance(s, dict) and isinstance(s.get("groups"), list) else [])[:8]
                      if g in groups]
                if its or gs:
                    sl.append(dict({"items": its} if its else {}, **({"groups": gs} if gs else {})))
            if sl and len(sl) == len(v["slots"]):
                var = {"slots": sl}
                if small_int(v.get("hb")) and v["hb"]:
                    var["hb"] = v["hb"]
                if v.get("single") is True:
                    var["single"] = True
                variants.append(var)
        if variants:
            dishes.append({"id": d["id"], "name": names[d["id"]], "variants": variants})
    if not dishes:
        return None
    mul = doc.get("heartsMul")
    return {"heartsMul": mul if isinstance(mul, (int, float)) and not isinstance(mul, bool) and 0 < mul < 100 else 2,
            "groups": groups, "ingredients": ingredients, "names": names, "dishes": dishes}


class Recipes:
    """dataDir/recipes.json (the cooking table), read again whenever it changes."""

    def __init__(self):
        self.key = None
        self.doc = None

    def get(self):
        path = os.path.join(gdir(), "recipes.json") if DATA else ""
        try:
            st = os.stat(path)
            key = (st.st_mtime_ns, st.st_size, st.st_ino)
        except OSError:
            key = None
        if key != self.key:
            self.key = key
            self.doc = load_recipes(path) if key else None
            if key:
                log(f"recipes.json: {len(self.doc['dishes'])} dishes" if self.doc else "recipes.json: not usable, ignored")
        return self.doc


def load_labels(lj):
    """The area names of a labels.json (already read), each {id, name, x, z, showLevel, type, region}; a bad one is left out."""
    labels = []
    for l in (lj.get("labels") if isinstance(lj.get("labels"), list) else [])[:2000]:
        if not isinstance(l, dict) or not safe_text(l.get("name")) or not num(l.get("x")) or not num(l.get("z")):
            continue
        reg, lvl = l.get("region"), l.get("showLevel")
        labels.append({"id": str(l.get("id"))[:64], "name": l["name"], "x": l["x"], "z": l["z"],
                       "showLevel": lvl if small_int(lvl) and 0 <= lvl < 16 else 0,
                       "type": l["type"] if small_int(l.get("type")) else 0,
                       "region": reg if small_int(reg) and 1 <= reg <= 15 else None})
    return labels


def load_reveal(path_regions, path_labels, path_circles=""):
    """regions.json + labels.json, checked, or None: {"regions": [{id, cells,
    polygons}], "labels": [{id, name, x, z, showLevel, type, region}]}. A bad
    entry is left out; no usable region means no reveal at all, except a layer with a reveal.json
    of circles (the Depths): {"kind": "circles", "radius": number | None, "circles": [{id, x, z}],
    "labels": [...]}, the world circles the game lights around the Lightroots."""
    rj, lj = read_json(path_regions, 2 << 20), read_json(path_labels, 2 << 20)
    if rj.get("version") != 1 or not isinstance(rj.get("regions"), list):
        cj = read_json(path_circles, 1 << 20) if path_circles else {}
        if cj.get("version") != 1 or cj.get("kind") != "circles" or not isinstance(cj.get("circles"), list):
            return None
        circles, seen = [], set()
        for c in cj["circles"][:2000]:
            if isinstance(c, dict) and isinstance(c.get("id"), str) and SAFE_ID.match(c["id"]) and c["id"] not in seen \
                    and num(c.get("x")) and num(c.get("z")):
                seen.add(c["id"])
                circles.append({"id": c["id"], "x": c["x"], "z": c["z"]})
        r = cj.get("radius")
        doc = {"kind": "circles", "radius": r if num(r) and 0 < r < 5000 else None, "circles": circles,
               "labels": load_labels(lj)}
        return doc if circles and len(json.dumps(doc, separators=(",", ":"))) < MAX * 0.9 else None
    regions = []
    for r in rj["regions"][:15]:
        if not isinstance(r, dict) or not isinstance(r.get("id"), str) or not re.match(r"^rg:\d\d$", r["id"]):
            continue
        cells = r.get("cells")
        polys = [p for p in (r.get("polygons") if isinstance(r.get("polygons"), list) else [])[:200]
                 if isinstance(p, list) and 6 <= len(p) <= 40000 and len(p) % 2 == 0 and all(num(v) for v in p)]
        if isinstance(cells, str) and re.match(r"^[012]{120}$", cells) and polys:
            regions.append({"id": r["id"], "cells": cells, "polygons": polys})
    if len(regions) != 15:
        return None
    doc = {"regions": regions, "labels": load_labels(lj)}
    return doc if len(json.dumps(doc, separators=(",", ":"))) < MAX * 0.9 else None


class Reveal:
    """Each layer's regions.json and labels.json (the map's reveal), read again whenever they change."""

    def __init__(self):
        self.keys = {}   # layer id -> stamp of its two files (None: none)
        self.docs = {}   # layer id -> the checked doc (None: none)

    @property
    def key(self):
        return tuple(sorted(self.keys.items()))

    @property
    def doc(self):  # the first layer's
        return self.docs.get(ldirs()[0][0])

    def get(self):
        for lid, ld in ldirs():
            paths = [os.path.join(ld, n) if DATA else "" for n in ("regions.json", "labels.json", "reveal.json")]
            stamps = []
            for pth in paths:
                try:
                    st = os.stat(pth)
                    stamps.append((st.st_mtime_ns, st.st_size, st.st_ino))
                except OSError:
                    stamps.append(None)
            # regions.json + labels.json (a map of regions), or reveal.json (the Depths' circles) with the labels if any
            key = tuple(x for x in stamps if x) if (stamps[0] and stamps[1]) or stamps[2] else None
            if lid not in self.keys or key != self.keys[lid]:
                self.keys[lid] = key
                self.docs[lid] = load_reveal(*paths) if key else None
                if key:
                    d = self.docs[lid]
                    log(f"regions.json ({lid}): {len(d['regions'])} regions, {len(d['labels'])} labels" if d and "regions" in d
                        else f"reveal.json ({lid}): {len(d['circles'])} circles, {len(d['labels'])} labels" if d
                        else f"regions.json ({lid}): not usable, ignored")
        return self.doc


RECIPES = Recipes()
REVEAL = Reveal()
POINTS = StaticPoints()
ITEMS = ItemNames()


# ------------------------------------------------------------- assets from the emulator

# JiNX builds a game's assets itself, from the running game, into the folder it is given (docs/ASSETS.md;
# its side: docs/ports/companion-service.md in JiNX). The games it can build for, each with the title id
# that names the game while no module has said its schema.
BUILDS = {"botw/1": "01007EF00011E000", "totk/1": "0100F2C0115B6000", "mk8dx/1": "0100152000022000"}
# The map's cells (MapReveal.js): 12 columns (Z, A..K) x 10 rows of 1000 units from the map's north-west corner,
# on every layer of either game.
COLUMNS, ROWS, CELL, ORIGIN = "ZABCDEFGHIJK", 10, 1000, (-6000, -5000)
CELL_NAME = re.compile(r"^([ZA-K])-(\d)$")
# The lit patch around a Lightroot while the Depths' reveal.json has no radius (MapReveal.DEFAULT_LIGHT_RADIUS).
LIGHT_RADIUS = 450
# A build's parts and their share of its time (about their size on disk, docs/ASSETS.md), for one percentage;
# totk/1 names each part with its layer. The outlines and names come with the reveal's pictures: seeing any of
# them means those are being made.
BUILD_WEIGHT = {
    "botw/1": {"tiles": 39, "tiles_hidden": 33, "tiles_cells": 28},
    "totk/1": {"surface/tiles": 484, "sky/tiles": 385, "depths/tiles": 423, "surface/tiles_hidden": 128,
               "sky/tiles_hidden": 195, "depths/tiles_hidden": 120, "surface/tiles_cells": 150, "sky/tiles_cells": 168},
    # The race screen's parts, by the top folder of an assets.progress `part` (a guess at the builder's names until its
    # first run: the share is about the work, the courses' pictures being most of it); no tiles and no reveal.
    "mk8dx/1": {"courses": 80, "racers": 8, "items": 4, "cups": 2, "theme": 6},
}
BUILD_ID = "wf-assets-"


def build_group(part):
    """The build part a progress event's part belongs to ("tiles" or "reveal"), whatever its layer, or None."""
    if isinstance(part, str) and part.split("/", 1)[0] in BUILD_WEIGHT["mk8dx/1"]:
        return "assets"
    leaf = part.rsplit("/", 1)[-1] if isinstance(part, str) else None
    return "tiles" if leaf == "tiles" else "reveal" if leaf in ("regions", "labels", "tiles_hidden", "tiles_cells") else None


def build_schema(hello):
    """The asset set JiNX can build for the game a hello names (its schema, else its title id), or None."""
    schema = hello.get("schema")
    if schema in BUILDS:
        return schema
    title = hello.get("title")
    tid = title.get("id") if schema is None and isinstance(title, dict) else None
    return next((k for k, v in BUILDS.items() if isinstance(tid, str) and tid.upper() == v), None)


def cell_at(x, z):
    """The (column, row) of the map cell at a world point, or None off the map."""
    if not (num(x) and num(z)):
        return None
    c, r = math.floor((x - ORIGIN[0]) / CELL), math.floor((z - ORIGIN[1]) / CELL)
    return (c, r) if 0 <= c < len(COLUMNS) and 0 <= r < ROWS else None


def region_cells(R, regions, masks):
    """The indexes (row * 12 + column) of the cells an activated tower's region touches: regions.json's cell
    table (1 or 2), without it tiles_cells/meta.json's masks & R. R: bit n-1 = tower n."""
    picked = set()
    if R and regions:
        for rg in regions:
            n = int(rg["id"][3:])
            if 1 <= n <= 15 and R >> (n - 1) & 1:
                picked |= {i for i, ch in enumerate(rg["cells"]) if ch in "12"}
    elif R and isinstance(masks, dict):
        for name, m in masks.items():
            got = CELL_NAME.match(name) if isinstance(name, str) else None
            if got and isinstance(m, int) and not isinstance(m, bool) and m & R:
                picked.add(int(got.group(2)) * len(COLUMNS) + COLUMNS.index(got.group(1)))
    return picked


def circle_cells(circles, lit, radius):
    """The indexes of the cells a lit Lightroot's circle touches (more than its edge): the circles of the Depths'
    reveal.json whose id is in lit, of radius `radius` (None: LIGHT_RADIUS)."""
    r, picked = radius or LIGHT_RADIUS, set()
    for c in circles or []:
        if c["id"] not in lit:
            continue
        for i in range(len(COLUMNS) * ROWS):
            x0, z0 = ORIGIN[0] + i % len(COLUMNS) * CELL, ORIGIN[1] + i // len(COLUMNS) * CELL
            dx, dz = max(x0 - c["x"], 0, c["x"] - x0 - CELL), max(z0 - c["z"], 0, c["z"] - z0 - CELL)
            if dx * dx + dz * dz < r * r:
                picked.add(i)
    return picked


def near_first(picked, here):
    """The cells' names, the player's own and the nearest first (by index without a place)."""
    def near(i):
        return (max(abs(i % len(COLUMNS) - here[0]), abs(i // len(COLUMNS) - here[1])), i) if here else (0, i)
    return [COLUMNS[i % len(COLUMNS)] + "-" + str(i // len(COLUMNS)) for i in sorted(picked, key=near)]


def around(here):
    """The player's cell and its 8 neighbors on the map (indexes); none without a place."""
    if not here:
        return set()
    c, r = here
    return {rr * len(COLUMNS) + cc for rr in range(r - 1, r + 2) for cc in range(c - 1, c + 2)
            if 0 <= cc < len(COLUMNS) and 0 <= rr < ROWS}


def priority_cells(R, regions, masks, here):
    """The map cells whose tiles JiNX makes first, most important first: every cell an activated tower's
    region touches (regions.json's cell table: 1 or 2; without it tiles_cells/meta.json's masks & R), the
    player's own and the nearest first; with no tower on or no region data yet, the player's cell and its
    8 neighbors. R: bit n-1 = tower n; regions: the checked reveal's regions or None; masks: {cell: mask} or
    None; here: the player's (column, row) or None."""
    return near_first(region_cells(R, regions, masks) or around(here), here)


def priority_layers(R, lit, here, layer, reveals, masks):
    """A game with layers (totk/1): per layer the cells whose tiles JiNX makes first, nearest the player first,
    only the layers that have some. Surface and sky: every cell an activated region touches (the regions count
    on every layer; each layer's own regions.json, else its masks); the Depths: every cell a lit Lightroot's
    circle touches (reveal.json). With nothing unlocked on the player's layer yet, the player's cell and its 8
    neighbors there. lit: the ids of the points that are unlocked or discovered; layer: the player's; reveals,
    masks: per layer id the checked reveal (or None) and tiles_cells/meta.json's masks (or None)."""
    out = {}
    for lid, doc in reveals.items():
        if isinstance(doc, dict) and doc.get("kind") == "circles":
            picked = circle_cells(doc["circles"], lit, doc.get("radius"))
        else:
            picked = region_cells(R, doc.get("regions") if isinstance(doc, dict) else None, masks.get(lid))
        if not picked and lid == layer:
            picked = around(here)
        if picked:
            out[lid] = near_first(picked, here)
    return out


class AssetBuild:
    """One connection to the channel's request for the game's assets: sent at its hello (when JiNX can build
    for that game), again whenever the priority changes (the player's place first known, the regions there, a
    tower activated; in a game with layers also the player's layer, the Depths' circles there, a Lightroot
    lit). JiNX's answer to it and its assets.* events are turned into the window's assetsBuild
    events (at most about one a second while building) and never passed on as they are."""

    count = 0  # the requests' ids, unique per service

    def __init__(self, write, to_window):
        self.write, self.to_window = write, to_window   # a message to the emulator; one to the window (async)
        self.schema = self.out = None
        self.reset()

    def reset(self):
        self.R, self.here, self.key, self.sent = 0, None, None, None
        self.lit, self.layer = frozenset(), None   # the points unlocked or discovered; the player's layer (layers only)
        self.parts, self.groups, self.percent = {}, set(), 0  # part -> done fraction; the groups seen; shown so far
        self.state, self.told = "idle", 0.0

    def start(self, hello):
        """A hello from the channel: a request for its game's assets, or none."""
        schema = build_schema(hello) if isinstance(hello, dict) else None
        if schema != self.schema:
            self.reset()
        self.schema = schema
        if not schema or not DATA:
            self.schema = None
            return
        self.out = os.path.abspath(gdir(schema))
        self.key = self.sent = None
        self.request(force=True)

    def layered(self):
        """Does the game have layers (totk/1)? Then the priority is per layer."""
        return bool(self.schema) and len(GAMES[self.schema]["layers"]) > 1

    def note_state(self, payload):
        """A state's map and player sections: the activated towers, the lit Lightroots, where the player is."""
        if self.schema == "mk8dx/1":
            return      # a race has nothing of that: no tiles to order
        mp, pl = payload.get("map"), payload.get("player")
        was = (self.R, self.lit, self.layer, self.here is not None)
        if isinstance(mp, dict) and isinstance(mp.get("regions"), list):
            R = 0
            for g in mp["regions"]:
                gid = g.get("id") if isinstance(g, dict) else None
                if isinstance(gid, str) and g.get("revealed") is True and re.match(r"^rg:\d\d$", gid) \
                        and 1 <= int(gid[3:]) <= 15:
                    R |= 1 << (int(gid[3:]) - 1)
            self.R = R
        if self.layered() and isinstance(mp, dict) and isinstance(mp.get("points"), list):
            self.lit = frozenset(g["id"] for g in mp["points"] if isinstance(g, dict) and isinstance(g.get("id"), str)
                                 and (g.get("unlocked") is True or g.get("discovered") is True))
        if isinstance(pl, dict) and pl.get("interior") is not True:  # inside a shrine the place is the shrine's own
            here = cell_at(pl.get("x"), pl.get("z"))
            if here:
                self.here = here
            if self.layered() and pl.get("layer") in [lid for lid, _ in ldirs(self.schema)]:
                self.layer = pl["layer"]
        # With layers this runs at every move (about 10 a second): only a change of what the priority depends on
        # looks at the files (those arriving ask again themselves: request() from the watch and the progress).
        if not self.layered() or (self.R, self.lit, self.layer, self.here is not None) != was:
            self.request()

    def request(self, force=False):
        """Sends the request when the priority's inputs changed and the cells with it (always with force)."""
        if not self.schema or self.schema != ACTIVE["schema"]:
            return
        if self.schema == "mk8dx/1":    # no tiles, so no priority: JiNX makes every course's files, once per connection
            if force:
                self.send(None)
                log(f"assets.build {self.schema} -> {self.out}")
            return
        if self.layered():
            return self.request_layers(force)
        REVEAL.get()
        rv = REVEAL.doc
        regions = rv.get("regions") if isinstance(rv, dict) else None
        lmeta = assets_layer_meta("tiles_cells")
        masks = lmeta.get("masks") if isinstance(lmeta, dict) else None
        key = (self.R, bool(regions), bool(masks), self.here is not None)
        if not force and key == self.key:
            return
        self.key = key
        cells = priority_cells(self.R, regions, masks, self.here)
        if not force and cells == self.sent:
            return
        self.sent = cells
        self.send({"cells": cells} if cells else None)
        log(f"assets.build {self.schema} -> {self.out}, {len(cells)} priority cells" + (f" ({cells[0]} first)" if cells else ""))

    def request_layers(self, force):
        """request() for a game with layers: {"layer": the player's, "layers": {layer: cells}} (priority_layers)."""
        REVEAL.get()
        reveals = {lid: REVEAL.docs.get(lid) for lid, _ in ldirs()}
        masks = {}
        for lid, ld in ldirs():
            lmeta = assets_layer_meta("tiles_cells", ld)
            masks[lid] = lmeta.get("masks") if isinstance(lmeta, dict) else None
        key = (self.R, self.lit, self.layer, self.here is not None,
               tuple((bool(reveals[lid]), bool(masks[lid])) for lid in reveals))
        if not force and key == self.key:
            return
        self.key = key
        # Without a layer from the game JiNX takes the surface; the player's surroundings go there too.
        layers = priority_layers(self.R, self.lit, self.here, self.layer or "surface", reveals, masks)
        prio = dict({"layer": self.layer} if self.layer else {}, **({"layers": layers} if layers else {}))
        if not force and prio == self.sent:
            return
        self.sent = prio
        self.send(prio or None)
        log(f"assets.build {self.schema} -> {self.out}, player on {self.layer or '?'}, priority cells "
            + (", ".join(f"{lid} {len(c)} ({c[0]} first)" for lid, c in layers.items()) or "none"))

    def send(self, priority):
        AssetBuild.count += 1
        msg = {"v": 1, "type": "assets.build", "id": BUILD_ID + str(AssetBuild.count), "schema": self.schema, "out": self.out}
        if priority:
            msg["priority"] = priority
        self.write(msg)

    async def handle(self, msg):
        """A message from the channel: True when it is JiNX's answer to a request or one of its assets.*
        events (then it is not passed on)."""
        t, kind = msg.get("type"), msg.get("kind")
        if t in ("ack", "result") and str(msg.get("id", "")).startswith(BUILD_ID):
            if t == "result" and msg.get("status") != "ok":
                await self.tell("failed", reason=msg.get("reason"), message=msg.get("message"))
            return True
        if t != "event" or not isinstance(kind, str) or not kind.startswith("assets."):
            return False
        if self.schema is None or msg.get("schema") not in (None, self.schema):
            return True
        if kind == "assets.progress":
            WATCH.kick()   # new files: the window hears of them within a second
            part, done, total = msg.get("part"), msg.get("done"), msg.get("total")
            if self.state != "building" and part != "all":   # a new build (or one going on after a stop)
                self.parts, self.groups, self.percent = {}, set(), 0
            if part in ("regions", "labels"):
                self.request()   # the region outlines (the Depths' circles) are there: the unlocked cells first
            if build_group(part):
                self.groups.add(build_group(part))
                if small_int(done) and small_int(total) and total > 0:
                    self.parts[part] = max(0.0, min(1.0, done / total))
            if part != "all":
                await self.tell("building", part=part if isinstance(part, str) else None)
        elif kind == "assets.done":
            WATCH.kick()
            await self.tell("done")
        elif kind == "assets.failed":
            if msg.get("reason") == "stopped":   # the game stopped: JiNX goes on where it was next time
                await self.tell("idle")
            else:
                await self.tell("failed", reason=msg.get("reason"), message=msg.get("message"))
        return True

    def overall(self):
        """The build's percentage over the parts being made (the game's BUILD_WEIGHT), never going back."""
        if self.state == "done":
            return 100
        w = {p: v for p, v in BUILD_WEIGHT.get(self.schema, {}).items() if build_group(p) in self.groups}
        if w:
            self.percent = max(self.percent, int(100 * sum(v * self.parts.get(p, 0.0) for p, v in w.items()) / sum(w.values())))
        return min(self.percent, 99)

    async def tell(self, state, part=None, reason=None, message=None):
        now = time.monotonic()
        if state == self.state == "building" and now - self.told < 1.0:
            return
        self.state, self.told = state, now
        ev = {"v": 1, "type": "event", "kind": "assetsBuild", "game": self.schema, "state": state, "percent": self.overall()}
        if part:
            ev["part"] = part
        if state == "failed":
            ev["reason"] = reason if isinstance(reason, str) and SAFE_LAYER.match(reason) else "build"
            ev["message"] = message[:300] if safe_text(message, 2000) else ""
            log(f"assets build failed: {ev['reason']}: {ev['message']}")
        await self.to_window(ev)


def assets_layer_meta(folder, ld=None):
    """The meta.json of a folder (tiles, tiles_hidden, tiles_cells) of a layer's folder ld (default: the active
    game's first layer), or None."""
    return (read_json(os.path.join(ld or ldirs()[0][1], folder, "meta.json"), 262144) or None) if DATA else None


def merge_line(line):
    """A line from the channel with points.json and items.json merged into a
    state's map and inventory sections (bytes in, bytes out; unchanged when
    there is nothing to merge)."""
    if ACTIVE["schema"] == "mk8dx/1":     # a race's state has no points, pins or items to merge
        return line
    want_map = b'"map"' in line and POINTS.get()
    want_inv = b'"inventory"' in line and (ITEMS.get() or b'"fused"' in line)
    if not (want_map or want_inv):
        return line
    try:
        msg = json.loads(line)
    except ValueError:
        return line
    if not isinstance(msg, dict) or msg.get("type") != "state" or not isinstance(msg.get("payload"), dict):
        return line
    p, done = msg["payload"], False
    if want_map and isinstance(p.get("map"), dict):
        POINTS.apply(p["map"])
        done = True
    if want_inv and isinstance(p.get("inventory"), dict):
        ITEMS.apply(p["inventory"])
        done = True
    return json.dumps(msg, separators=(",", ":")).encode() if done else line


def log(*a):
    print(*a, flush=True)


def channel_hello(line):
    """The hello a line from the channel is, or None."""
    try:
        msg = json.loads(line)
    except ValueError:
        return None
    return msg if isinstance(msg, dict) and msg.get("type") == "hello" else None


async def http_reply(w, status, body=b"", ctype="application/json"):
    reason = {200: "OK", 400: "Bad Request", 403: "Forbidden", 404: "Not Found"}.get(status, "")
    w.write(f"HTTP/1.1 {status} {reason}\r\nContent-Type: {ctype}\r\nContent-Length: {len(body)}\r\n"
            f"Cache-Control: no-store\r\nConnection: close\r\n\r\n".encode() + body)
    await w.drain()
    w.close()


# ------------------------------------------------------------- WebSocket

async def ws_read(r):
    """One whole message (text), or None at close."""
    parts, total = [], 0
    while True:
        h = await r.readexactly(2)
        fin, op = h[0] & 0x80, h[0] & 0x0F
        masked, n = h[1] & 0x80, h[1] & 0x7F
        if n == 126:
            n = struct.unpack(">H", await r.readexactly(2))[0]
        elif n == 127:
            n = struct.unpack(">Q", await r.readexactly(8))[0]
        if not masked:  # clients must mask (RFC 6455 5.1)
            return None
        mask = await r.readexactly(4)
        total += n
        if total > MAX:
            return None
        data = bytearray(await r.readexactly(n))
        for i in range(n):
            data[i] ^= mask[i & 3]
        if op == 0x8:  # close
            return None
        if op == 0x9:  # ping: the caller answers it
            return ("ping", bytes(data))
        if op == 0xA:  # pong
            continue
        parts.append(bytes(data))
        if fin:
            return ("text", b"".join(parts))


def ws_frame(payload: bytes, op=0x1):
    n = len(payload)
    if n < 126:
        head = struct.pack(">BB", 0x80 | op, n)
    elif n < 1 << 16:
        head = struct.pack(">BBH", 0x80 | op, 126, n)
    else:
        head = struct.pack(">BBQ", 0x80 | op, 127, n)
    return head + payload


async def ws_session(r, w):
    """Relay between this window and the channel until the window goes."""
    lock = asyncio.Lock()

    async def to_window(obj_or_line):
        line = obj_or_line if isinstance(obj_or_line, bytes) else json.dumps(obj_or_line).encode()
        async with lock:
            w.write(ws_frame(line))
            await w.drain()

    chan = {"w": None, "hello": None}  # hello: the window's, said again on every connection to the channel

    def to_channel(msg):
        if chan["w"] is not None:
            chan["w"].write(json.dumps(msg, separators=(",", ":")).encode() + b"\n")
    build = AssetBuild(to_channel, to_window)

    async def channel():
        """Keep a connection to the emulator; tell the window when it comes and goes."""
        said = None
        while True:
            cw = None
            for path in SOCKETS:   # JiNX's first, then the old name's
                try:
                    cr, cw = await asyncio.open_unix_connection(path, limit=MAX + 1)
                    break
                except OSError:
                    pass
            if cw is None:
                if said is not False:
                    await to_window({"v": 1, "type": "event", "kind": "channel", "connected": False})
                    said = False
                await asyncio.sleep(2)
                continue
            chan["w"] = cw
            if chan["hello"] is not None:  # the module answers with a full state (written before any await: said once)
                cw.write(json.dumps(chan["hello"], separators=(",", ":")).encode() + b"\n")
            said = True
            await to_window({"v": 1, "type": "event", "kind": "channel", "connected": True})
            try:
                while True:
                    line = await cr.readline()
                    if not line or not line.endswith(b"\n"):  # closed (a last half line is not a message)
                        break
                    line = line.strip()
                    if line:
                        # JiNX writes the hello's keys sorted, so "type" comes late: look at the whole (short) line.
                        hello = channel_hello(line) if len(line) <= 4096 and b'"hello"' in line else None
                        if hello is not None:
                            await to_window(line)
                            schema = hello.get("schema") or build_schema(hello)  # no module: the game by its title
                            if schema:
                                await WATCH.switch(schema)  # its files follow
                            build.start(hello)
                            continue
                        if b'"assets.' in line or BUILD_ID.encode() in line:   # JiNX's assets build: the service's own
                            try:
                                msg = json.loads(line)
                            except ValueError:
                                msg = None
                            if isinstance(msg, dict) and await build.handle(msg):
                                continue
                        # The towers and the player's place (full states, map changes); with layers also the player's moves,
                        # which may change the layer.
                        if build.schema and (b'"map"' in line or build.layered() and b'"player"' in line):
                            try:
                                msg = json.loads(line)
                            except ValueError:
                                msg = None
                            if isinstance(msg, dict) and msg.get("type") == "state" and isinstance(msg.get("payload"), dict):
                                build.note_state(msg["payload"])
                        await to_window(merge_line(line))
            except (OSError, ValueError, asyncio.LimitOverrunError):
                pass
            chan["w"] = None
            cw.close()
            build.start(None)
            await to_window({"v": 1, "type": "event", "kind": "channel", "connected": False})
            said = False
            await asyncio.sleep(1)

    async def on_watch(kind, payload):
        if kind == "reveal":
            build.request()   # the region outlines appeared: the towers' cells first
        if kind == "assets":
            await to_window(dict({"v": 1, "type": "event", "kind": "assets"}, **payload))
        elif kind == "reveal":
            await to_window({"v": 1, "type": "event", "kind": "reveal", "layer": payload[0], "reveal": payload[1]})
        else:
            await to_window({"v": 1, "type": "event", "kind": "recipes", "recipes": payload})

    await on_watch("assets", assets())
    await on_watch("recipes", RECIPES.get())
    REVEAL.get()
    for lid, _ in ldirs():
        await on_watch("reveal", (lid, REVEAL.docs.get(lid)))
    WATCH.listeners.add(on_watch)
    task = asyncio.create_task(channel())
    try:
        while True:
            got = await ws_read(r)
            if got is None:
                break
            kind, data = got
            if kind == "ping":
                async with lock:
                    w.write(ws_frame(data, 0xA))
                    await w.drain()
                continue
            try:
                msg = json.loads(data)
            except ValueError:
                await to_window({"v": 1, "type": "error", "code": "bad_json", "message": "not JSON"})
                continue
            if msg.get("type") == "hello":
                chan["hello"] = msg  # kept for the next connection to the channel; sent now if there is one
            if msg.get("type") == "ping" and chan["w"] is None:
                await to_window({"v": 1, "type": "pong", "t": msg.get("t")})  # answer while no emulator
                continue
            if chan["w"] is None:
                if msg.get("type") == "command":
                    await to_window({"v": 1, "type": "result", "id": msg.get("id"), "status": "error",
                                     "reason": "no_game", "message": "No game is connected."})
                continue
            chan["w"].write(json.dumps(msg, separators=(",", ":")).encode() + b"\n")
            await chan["w"].drain()
    except (asyncio.IncompleteReadError, ConnectionError):
        pass
    finally:
        WATCH.listeners.discard(on_watch)
        task.cancel()
        if chan["w"]:
            chan["w"].close()
        try:
            w.write(ws_frame(b"", 0x8))
            w.close()
        except Exception:
            pass


# ------------------------------------------------------------- HTTP

async def on_http(r, w):
    try:
        head = await asyncio.wait_for(r.readuntil(b"\r\n\r\n"), 10)
    except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        w.close()
        return
    lines = head.decode("latin-1").split("\r\n")
    try:
        method, target, _ = lines[0].split(" ", 2)
    except ValueError:
        return await http_reply(w, 400)
    hdr = {}
    for ln in lines[1:]:
        if ":" in ln:
            k, v = ln.split(":", 1)
            hdr[k.strip().lower()] = v.strip()
    url = urlsplit(target)
    q = parse_qs(url.query)
    token = hdr.get("x-barry-token") or (q.get("token") or [""])[0]
    if "origin" in hdr or not TOKEN or not hmac.compare_digest(token, TOKEN):
        return await http_reply(w, 403, b'{"error":"forbidden"}')
    if method != "GET":
        return await http_reply(w, 404)
    if url.path == "/ws":
        key = hdr.get("sec-websocket-key")
        if hdr.get("upgrade", "").lower() != "websocket" or not key:
            return await http_reply(w, 400)
        accept = base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest()).decode()
        w.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                 f"Sec-WebSocket-Accept: {accept}\r\n\r\n").encode())
        await w.drain()
        log("window connected")
        await ws_session(r, w)
        log("window gone")
        return
    if url.path == "/status":
        return await http_reply(w, 200, json.dumps({"socket": (sock := socket_path()), "reachable": os.path.exists(sock)}).encode())
    if url.path == "/assets":
        return await http_reply(w, 200, json.dumps(assets()).encode())
    if url.path == "/recipes":
        doc = RECIPES.get()
        if doc is None:
            return await http_reply(w, 404, b'{"error":"no recipes"}')
        return await http_reply(w, 200, json.dumps(doc).encode())
    if url.path == "/tiles":
        try:
            with open(os.path.join(ldirs()[0][1], "tiles", "meta.json"), "rb") as fh:
                body = fh.read(65536)
            json.loads(body)
        except (OSError, ValueError):
            return await http_reply(w, 404, b'{"error":"no tiles"}')
        return await http_reply(w, 200, body)
    return await http_reply(w, 404)


async def main():
    if not PORT or not TOKEN:
        sys.exit("BARRY_SERVICE_PORT and BARRY_SERVICE_TOKEN are needed (Barry Launcher sets them)")
    server = await asyncio.start_server(on_http, "127.0.0.1", PORT)
    log(f"JiNX Companion service on 127.0.0.1:{PORT}, channel {' or '.join(SOCKETS)}")
    if DATA:
        migrate_legacy()
        ACTIVE["schema"] = load_active()
    WATCH.last = assets()
    RECIPES.get()
    WATCH.last_recipes = RECIPES.key
    REVEAL.get()
    WATCH.last_reveal = dict(REVEAL.keys)
    asyncio.create_task(WATCH.run())
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
