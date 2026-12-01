#!/usr/bin/env python3
"""A stand-in for the emulator's companion channel, with a made-up race behind it, for the "mk8dx/1" schema
(docs/PROTOCOL-MK8DX.md): twelve racers on a made-up oval, ranks that swap, laps, items that cycle through none,
roulette and held (with counts), coins, and the phases intro, countdown, racing and finished. It sends the shape the
game module speaks and takes no commands (a `command` is answered with `ack` {"ok": false, "reason": "unsupported"}).
It builds on fake_botw.py's channel (socket, hello, ping, mock). Every key and name here is made up; there is no game
data in it.

  python3 tools/fake_mk8dx.py [--socket PATH] [--data DIR] [--course KEY] [--local SLOT] [--split] [--no-local]
                              [--screens 1,2] [--mirror] [--phase PHASE] [--time SECONDS] [--freeze] [--loop]
                              [--lap-secs S] [--laps N] [--no-intro] [--ghost] [--battle] [--crazy8] [--no-mii] [--seed N] [--title ID] [--no-module]
                              [--assets] [--assets-log FILE] [--write-assets DIR]

The oval is drawn on the course's map picture: with --data DIR (default $BARRY_APP_DATA/mk8dx-1 when it is there) the
stand-in reads that folder's courses.json, takes --course (default: the first course with a camera) and its camera.json, and
lays the oval inside the camera's `fit` box, then turns it into world coordinates with the inverse of `toMap` (the two
world axes the projection uses; the third is the racers' made-up height, which the app ignores). Driver and item keys
come from racers.json and items.json there too (the drivers with icons first). Without a data folder everything is
made up: a camera of 1 map pixel per 10 world units, drivers "racer_a".."racer_l", items "banana", "green_shell", ...
--write-assets DIR writes such a made-up folder (courses.json, camera.json, an oval map.png, racers.json, items.json,
cups.json; no icons) into DIR and stops: the stand-in for the builder, for tests and for renders with the built-in look.

--assets answers assets.build the way JiNX does (a request with a priority is refused: this game has none) with some
assets.progress and assets.done but no files; --assets-log FILE appends every request to FILE.

--local SLOT (default 3) is the racer driven on this console (screen 0); --split adds a second one (slot 7, screen 1);
--no-local: nobody (watching); --screens 1,2 gives the local racers those screens (so none is screen 0). --mirror sets
race.mirror (the positions stay as the game would send them: the app flips the picture itself, Profiles.js
mirrorFlipsMap).

--ghost makes slot 11 a Time Trial ghost (`ghost: true`, not local); --battle sends mode battle, cc 0 and laps 0 (no lap
counter, no finish); --crazy8 gives some racers the Crazy 8 (`sp8`, count 8 down to 1); slot 5 is a Mii (driver `mii`,
no icons in racers.json) unless --no-mii.

Time: the race clock T runs in seconds from the start (GO at 0; negative before). By default it starts at the intro and
goes on: intro for 4 s, countdown for 3 s, then racing (3 laps of --lap-secs, default 20) until every local racer has
finished, and then, with --loop, a new race after 6 s. --phase P starts in that phase (intro, countdown, racing,
finished) at a typical moment of it, --time T at that clock value instead, and --freeze stops the clock there, for
renders. --no-intro sends `countdown` for the fly-by too (a module that cannot tell them apart).

Mock-only messages (for tests and demos, not part of the protocol), besides fake_botw.py's:
  {"type": "mock", "set": {"phase": "racing", "time": 22.5, "freeze": true}}   as the options above, from now on
  {"type": "mock", "set": {"split": true, "mirror": true, "local": 5, "screens": [1, 2]}}
  {"type": "mock", "set": {"scene": "menu"}}                  race.scene menu (or "other"), no racers
  {"type": "mock", "set": {"restart": true}}                  a new race: the clock goes back to the intro
Standard library only.
"""
import argparse
import asyncio
import json
import math
import os
import random
import struct
import sys
import tempfile
import time
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_botw as base  # noqa: E402

SCHEMA = "mk8dx/1"
TARGET_VERSION = "4.0.1"
MODULE = "mk8dx-companion"
TITLE_ID = "0100152000022000"
RATE = 15.0                                   # racers per second while the countdown or the race runs
INTRO_SECS, COUNT_SECS, FINISHED_WAIT = 4.0, 3.0, 6.0
# A typical moment of each phase, for --phase with no --time.
PHASE_TIME = {"intro": -(COUNT_SECS + 2.5), "countdown": -1.5, "racing": 22.5}

DRIVERS = ["racer_a", "racer_b", "racer_c", "racer_d", "racer_e", "racer_f",
           "racer_g", "racer_h", "racer_i", "racer_j", "racer_k", "racer_l"]
ITEMS = [("banana", 1), ("green_shell", 1), ("red_shell", 1), ("mushroom", 1), ("star", 1), ("bob_omb", 1),
         ("triple_green_shell", 3), ("triple_banana", 3), ("triple_mushroom", 3), ("lightning", 1)]
# The made-up course the stand-in writes with --write-assets.
COURSE = "made_up_oval"


# ---------------------------------------------------------------- the made-up world

def pick_cols(rows):
    """Which two of the three world axes (x, y, z) the projection `rows` (two of [a, b, c, d]) reads: the pair whose 2x2
    part is the best conditioned. Returns (i, j, det)."""
    best = None
    for i, j in ((0, 2), (0, 1), (1, 2)):
        det = rows[0][i] * rows[1][j] - rows[0][j] * rows[1][i]
        if best is None or abs(det) > abs(best[2]):
            best = (i, j, det)
    return best


class Course:
    """The oval, in map pixels (u, v), and the way back to world coordinates by the inverse of camera.toMap."""

    def __init__(self, key, camera):
        self.key = key
        self.camera = camera
        rows = camera["toMap"]
        self.i, self.j, det = pick_cols(rows)
        if abs(det) < 1e-12:
            raise ValueError("the camera's toMap is not invertible")
        self.det = det
        u0, v0, u1, v1 = camera["fit"]
        self.cu, self.cv = (u0 + u1) / 2, (v0 + v1) / 2
        self.ru, self.rv = (u1 - u0) * 0.30, (v1 - v0) * 0.22        # a wide oval inside the fit box

    def world(self, u, v, y=0.0):
        """The world point that lands on map pixel (u, v), with `y` as the third axis's value where the projection ignores
        it (the height: which axis it is depends on the camera)."""
        rows, i, j = self.camera["toMap"], self.i, self.j
        k = ({0, 1, 2} - {i, j}).pop()
        ru = u - rows[0][3] - rows[0][k] * y
        rv = v - rows[1][3] - rows[1][k] * y
        a, b, c, d = rows[0][i], rows[0][j], rows[1][i], rows[1][j]
        det = a * d - b * c
        w = [0.0, 0.0, 0.0]
        w[i] = (ru * d - b * rv) / det
        w[j] = (a * rv - c * ru) / det
        w[k] = y
        return w

    def oval(self, f):
        """The map pixel at the fraction f of a lap (f = 0 is the start line, on the right of the oval, going up the
        screen: counterclockwise as drawn)."""
        a = 2 * math.pi * f
        return self.cu + self.ru * math.cos(a), self.cv - self.rv * math.sin(a)


def synthetic_camera(size=512):
    """A made-up camera: 1 map pixel per 10 world units, x to the right, z down."""
    return {"v": 1, "width": size, "height": size, "toMap": [[0.1, 0, 0, size / 2], [0, 0, 0.1, size / 2]],
            "fit": [0, 0, size, size]}


def load_data(folder, want_course=None):
    """(Course, [driver keys], [(item key, count)]) from a data folder, else the made-up ones for what it lacks."""
    drivers, items, course = list(DRIVERS), list(ITEMS), None

    def read(rel):
        try:
            with open(os.path.join(folder, rel), "rb") as fh:
                return json.load(fh)
        except (OSError, ValueError, TypeError):
            return {}
    cj = read("courses.json").get("courses") or {}
    keys = [k for k, v in sorted(cj.items(), key=lambda kv: (kv[1].get("order", 0), kv[0])) if isinstance(v, dict) and v.get("camera")]
    pick = want_course if want_course in keys else (keys[0] if keys else None)
    if want_course and want_course not in keys:
        print(f"no course {want_course!r} with a camera in {folder}", flush=True)
    if pick:
        try:
            course = Course(pick, read(cj[pick]["camera"]))
            print(f"course {pick} from {folder}", flush=True)
        except (KeyError, ValueError, TypeError) as e:
            print(f"course {pick}: {e}", flush=True)
    dj = read("racers.json").get("drivers") or {}
    ks = [k for k, v in dj.items() if isinstance(v, dict) and v.get("icons")] + [k for k, v in dj.items() if isinstance(v, dict) and not v.get("icons")]
    if len(ks) >= 12:
        drivers = ks[:12]
    ij = read("items.json").get("items") or {}
    if ij:
        names = list(ij)
        items = [(k, 3 if "triple" in k or k.endswith("3") else 1) for k in names]      # a triple has its own key
    return course or Course(COURSE, synthetic_camera()), drivers, items


class Race:
    """One race's cast: the grid, how fast each racer is, when each finishes (in laps, so the oval's length does not matter)."""

    def __init__(self, seed, laps, lap_secs):
        rng = random.Random(seed)
        self.laps, self.lap_secs = laps, lap_secs
        order = list(range(12))
        rng.shuffle(order)                                    # grid[slot]: 0 = pole
        self.grid = {slot: pos for pos, slot in enumerate(order)}
        self.speed = {s: (1 + rng.uniform(-0.03, 0.03)) / lap_secs for s in range(12)}   # laps per second
        self.amp = {s: rng.uniform(0.04, 0.09) for s in range(12)}
        self.freq = {s: rng.uniform(0.35, 0.9) for s in range(12)}
        self.phase = {s: rng.uniform(0, 2 * math.pi) for s in range(12)}
        self.item_at = {s: rng.uniform(0, 9) for s in range(12)}
        self.item_kind = {s: rng.randrange(1 << 16) for s in range(12)}
        self.coin_at = {s: rng.uniform(0, 7) for s in range(12)}
        self.finish = {s: self.finish_time(s) if laps > 0 else float("inf") for s in range(12)}

    def progress(self, s, t):
        """Laps driven by racer s at race time t: negative on the grid before the start (the grid is a row behind the line)."""
        behind = -(0.012 + 0.012 * self.grid[s])
        if t <= 0:
            return behind
        w, a = self.freq[s], self.amp[s]
        return behind + self.speed[s] * (t + a / w * (math.cos(self.phase[s]) - math.cos(w * t + self.phase[s])))

    def finish_time(self, s):
        lo, hi = 0.0, self.lap_secs * self.laps * 2
        for _ in range(60):
            mid = (lo + hi) / 2
            if self.progress(s, mid) >= self.laps:
                hi = mid
            else:
                lo = mid
        return hi


class Builder:
    """JiNX's assets.build for mk8dx/1, played without files: it logs the request, answers it, and sends a little progress
    and assets.done (the stand-in's folder is written with --write-assets). A request with a priority is refused, as
    JiNX refuses a priority this game does not have."""

    def __init__(self, game, log=None):
        self.game, self.logpath, self.task = game, log, None

    async def request(self, client, msg):
        if self.logpath:
            with open(self.logpath, "a") as fh:
                fh.write(json.dumps(msg) + "\n")
        rid = msg.get("id")
        if msg.get("schema") != SCHEMA or "priority" in msg:
            return await client.send({"v": base.V, "type": "result", "id": rid, "status": "error",
                                      "reason": "bad_schema" if msg.get("schema") != SCHEMA else "bad_priority",
                                      "message": "Only " + SCHEMA + " is built here, with no priority."})
        await client.send({"v": base.V, "type": "ack", "id": rid, "status": "ok", "state": "started", "schema": SCHEMA, "out": msg.get("out")})
        self.task = asyncio.create_task(self.run(msg.get("out")))

    async def run(self, out):
        for part, done in (("courses", 1), ("courses", 2), ("racers", 1), ("items", 1)):
            await asyncio.sleep(0.2)
            await self.game.everyone({"v": base.V, "type": "event", "kind": "assets.progress", "schema": SCHEMA, "part": part,
                                      "done": done, "total": 2, "stamp": 1})
        await self.game.everyone({"v": base.V, "type": "event", "kind": "assets.done", "schema": SCHEMA, "out": out,
                                  "skipped": [], "parts": {}})


class Game:
    SCHEMA = SCHEMA
    VERSION = TARGET_VERSION
    MODULE = MODULE

    def __init__(self, opts):
        self.course, self.drivers, self.items = load_data(opts["data"], opts["course"]) if opts["data"] else \
            (Course(COURSE, synthetic_camera()), list(DRIVERS), list(ITEMS))
        self.seed, self.laps, self.lap_secs = opts["seed"], 0 if opts["battle"] else opts["laps"], opts["lap_secs"]
        self.forced = {"phase": opts["phase"], "time": opts["time"], "freeze": opts["freeze"], "mirror": opts["mirror"],
                       "split": opts["split"], "local": opts["local"], "screens": opts["screens"], "no_local": opts["no_local"],
                       "no_intro": opts["no_intro"], "loop": opts["loop"], "ghost": opts["ghost"], "battle": opts["battle"],
                       "crazy8": opts["crazy8"], "no_mii": opts["no_mii"]}
        self.seq = 0
        self.clients = set()
        self.everybody = set()
        self.running = None
        self.t0 = time.monotonic()
        self.race = Race(self.seed, self.laps, self.lap_secs)
        self.was_frozen = bool(self.forced.get("freeze"))
        self.timing = (self.forced.get("phase"), self.forced.get("time"))
        self.restart()
        self.last_race = None
        self.last_fin = None

    # -- the clock
    def restart(self):
        """A new race: the clock goes back to the start (or to what --phase/--time says)."""
        f = self.forced
        t = f.get("time")
        if t is None:
            ph = f.get("phase")
            if ph == "finished":
                t = self.race.lap_secs * self.race.laps * 1.4
            elif ph in PHASE_TIME:
                t = PHASE_TIME[ph]
            else:
                t = -(INTRO_SECS + COUNT_SECS)
        self.start_t, self.base_t = time.monotonic(), float(t)
        self.finished_at = None

    def clock(self):
        if self.forced.get("freeze"):
            return self.base_t
        return self.base_t + (time.monotonic() - self.start_t)

    # -- the cast
    def locals(self):
        f = self.forced
        if f.get("no_local"):
            return []
        slots = [int(f.get("local", 3)) % 12]
        if f.get("split"):
            slots.append(7 if slots[0] != 7 else 3)
        screens = f.get("screens")
        if not (isinstance(screens, list) and len(screens) >= len(slots)):
            screens = list(range(len(slots)))
        return list(zip(slots, screens))

    def snapshot(self, t):
        """The racers at race time t, and the race's phase."""
        R = self.race
        loc = dict(self.locals())
        fin = {s: R.laps > 0 and R.progress(s, t) >= R.laps for s in range(12)}
        done = sorted((R.finish[s], s) for s in range(12) if fin[s])
        order = {}
        for n, (_, s) in enumerate(done):
            order[s] = n + 1
        rest = sorted((s for s in range(12) if not fin[s]), key=lambda s: -R.progress(s, t))
        for n, s in enumerate(rest):
            order[s] = len(done) + n + 1
        out = []
        for s in range(12):
            p = R.progress(s, t)
            lap = max(1, min(R.laps, int(math.floor(p)) + 1)) if R.laps > 0 else 1     # a battle has no laps
            u, v = self.course.oval(p)
            u2, v2 = self.course.oval(p + 0.002)
            h = 40.0 * math.sin(2 * math.pi * p * 3 + s)               # a made-up height the app must ignore
            w0, w1 = self.course.world(u, v, h), self.course.world(u2, v2, h)
            driver = self.drivers[s % len(self.drivers)]
            if s == 5 and not self.forced.get("no_mii"):
                driver = "mii"                    # a Mii: its key is `mii` and racers.json gives it no icons
            e = {"slot": s, "driver": driver, "variant": 0, "rank": order[s], "lap": lap,
                 "x": round(w0[0], 2), "y": round(w0[1], 2), "z": round(w0[2], 2),
                 "fwd": [round((w1[k] - w0[k]) * 17.0, 4) for k in range(3)],
                 "local": s in loc, "finished": fin[s], "coins": self.coins(s, t), "items": self.items_of(s, t)}
            if s in loc:
                e["screen"] = loc[s]
            if s == 11 and self.forced.get("ghost"):
                e["ghost"] = True                 # a Time Trial ghost: on the map, not in the standings
                e["local"] = False
                e.pop("screen", None)
            out.append(e)
        local_done = [fin[s] for s in loc] if loc else [fin[s] for s in range(12)]
        if R.laps == 0:
            local_done = [False]                  # a battle ends with the game's own timer, not a finish line
        if t < -COUNT_SECS:
            phase = "countdown" if self.forced.get("no_intro") else "intro"
        elif t < 0:
            phase = "countdown"
        elif all(local_done):
            phase = "finished"
        else:
            phase = "racing"
        # No position for the last racer while the intro's fly-by runs (a racer the game has not placed yet).
        if phase == "intro":
            for k in ("x", "y", "z", "fwd"):
                out[-1].pop(k, None)
        return phase, out

    def coins(self, s, t):
        return 0 if t < 0 else int(max(0, t - self.race.coin_at[s]) * 0.55 + s) % 11

    def items_of(self, s, t):
        """The racer's two slots: none -> roulette -> held, in turns (a triple counts down), the second slot only now and then."""
        if t < 0:
            return [{"state": "none"}, {"state": "none"}]
        R = self.race

        def slot(shift):
            k = (t + R.item_at[s] + shift) % 9.0
            n = int((t + R.item_at[s] + shift) // 9.0)
            if k < 2.0:
                return {"state": "none"}
            if k < 3.6:
                return {"state": "roulette"}
            kind, count = self.items[(R.item_kind[s] + n) % len(self.items)]
            if self.forced.get("crazy8") and s % 3 == 1:     # the Crazy 8: eight uses, one gone every 0.65 s
                return {"state": "held", "kind": "sp8", "count": max(1, 8 - int((k - 3.6) // 0.65))}
            if count > 1:
                count = max(1, count - int((k - 3.6) // 1.8))        # a triple uses one up every 1.8 s
            return {"state": "held", "kind": kind, "count": count}
        second = slot(4.5) if s % 4 == 0 else {"state": "none"}
        return [slot(0.0), second]

    # -- what goes out
    def race_section(self, phase, t):
        f = self.forced
        scene = f.get("scene")
        if scene in ("menu", "other"):
            return {"scene": scene}
        battle = self.laps == 0
        r = {"scene": "race", "phase": phase, "mode": "battle" if battle else "grand_prix", "course": self.course.key,
             "cc": 0 if battle else 150,
             "mirror": bool(f.get("mirror")), "laps": self.laps}
        if t >= 0:
            r["timeMs"] = int(t * 1000)
        return r

    def payload(self, sections):
        t = self.clock()
        phase, racers = self.snapshot(t)
        out = {}
        if "race" in sections:
            out["race"] = self.race_section(phase, t)
        if "racers" in sections:
            out["racers"] = [] if self.forced.get("scene") in ("menu", "other") else racers
        return out

    def state_msg(self, sections=None):
        self.seq += 1
        full = sections is None
        return {"v": base.V, "type": "state", "schema": SCHEMA, "seq": self.seq, "full": full,
                "payload": self.payload(sections or ["race", "racers"])}

    async def push(self, sections=None):
        for c in list(self.clients):
            await c.send(self.state_msg(sections))

    async def everyone(self, msg):
        """A message for every connection, also one that has had no module hello (JiNX's own events go to all)."""
        for c in list(self.everybody):
            await c.send(msg)

    async def command(self, client, msg):
        # The module only reads (docs/PROTOCOL-MK8DX.md).
        await client.send({"v": base.V, "type": "ack", "id": msg.get("id"), "ok": False, "reason": "unsupported"})

    async def tick(self):
        every = 1.0 / RATE
        while True:
            await asyncio.sleep(every)
            f = self.forced
            now = time.monotonic()
            frozen = bool(f.get("freeze"))
            if frozen != self.was_frozen:            # freezing or thawing keeps the clock where it is
                self.base_t = self.base_t if self.was_frozen else self.base_t + (now - self.start_t)
                self.start_t, self.was_frozen = now, frozen
            if f.pop("restart", None):
                self.race = Race(self.seed, self.laps, self.lap_secs)
                self.restart()
            elif (f.get("phase"), f.get("time")) != self.timing:     # a mock asked for another moment
                self.restart()
            self.timing = (f.get("phase"), f.get("time"))
            t = self.clock()
            phase, _ = self.snapshot(t)
            if phase == "finished" and self.finished_at is None:
                self.finished_at = time.monotonic()
            if f.get("loop") and self.finished_at is not None and time.monotonic() - self.finished_at > FINISHED_WAIT and not f.get("freeze"):
                self.race = Race(self.seed + 1, self.laps, self.lap_secs)
                self.seed += 1
                f.pop("phase", None), f.pop("time", None)
                self.timing = (None, None)
                self.restart()
                t = self.clock()
                phase, _ = self.snapshot(t)
            race = self.race_section(phase, t)
            # `race` goes out when it changes, apart from its clock, and once a second while racing for the clock's sake.
            key = json.dumps({k: v for k, v in race.items() if k != "timeMs"}, sort_keys=True)
            sections = []
            if key != self.last_race or (phase in ("racing",) and int(t) != self.last_fin and not f.get("freeze")):
                sections.append("race")
                self.last_race, self.last_fin = key, int(t)
            if phase in ("countdown", "racing") or "race" in sections or self.last_sig() != getattr(self, "sig", None):
                sections.append("racers")
            self.sig = self.last_sig()
            if sections:
                await self.push(sections)

    def last_sig(self):
        """Anything the racers depend on besides the clock, so a frozen scene still sends them when a mock changes it."""
        f = self.forced
        return json.dumps([f.get("split"), f.get("local"), f.get("screens"), f.get("no_local"), f.get("scene"), f.get("mirror")], sort_keys=True)


# ---------------------------------------------------------------- a made-up data folder (--write-assets)

def png(width, height, rgba):
    """An RGBA PNG; rgba(x, y) -> (r, g, b, a)."""
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        for x in range(width):
            raw += bytes(rgba(x, y))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b""))


def write_assets(folder):
    """A made-up mk8dx-1 folder: one course (an oval ring on a 512 px map, with the stand-in's camera), drivers, items and a
    cup, with no icons (the app draws its built-in look for them)."""
    cam = synthetic_camera(512)
    os.makedirs(os.path.join(folder, "courses", COURSE), exist_ok=True)
    course = Course(COURSE, cam)

    def ring(x, y):
        dx, dy = (x - course.cu) / course.ru, (y - course.cv) / course.rv
        d = math.hypot(dx, dy)
        if abs(d - 1) < 0.16:
            edge = abs(d - 1) > 0.12
            return (250, 250, 250, 255) if edge else (150, 150, 158, 255)
        return (0, 0, 0, 0)
    files = {
        "courses/%s/map.png" % COURSE: png(512, 512, ring),
        "courses/%s/camera.json" % COURSE: json.dumps(cam).encode(),
        "courses.json": json.dumps({"v": 1, "courses": {COURSE: {
            "name": "Made-up Oval", "cup": "made_up_cup", "cupName": "Made-up Cup", "order": 0,
            "map": "courses/%s/map.png" % COURSE, "camera": "courses/%s/camera.json" % COURSE}}}).encode(),
        "racers.json": json.dumps({"v": 1, "drivers": dict({k: {"name": "Racer " + k[-1].upper(), "icons": {}} for k in DRIVERS},
                                                           mii={"name": "Mii", "icons": {}})}).encode(),
        "items.json": json.dumps({"v": 1, "items": {k: {"name": k.replace("_", " ").title(), "icon": "items/%s.png" % k}
                                                    for k, _ in ITEMS}}).encode(),
        "cups.json": json.dumps({"v": 1, "cups": {"made_up_cup": {"name": "Made-up Cup", "icon": "cups/made_up_cup.png", "order": 0}}}).encode(),
    }
    for rel, data in files.items():
        with open(os.path.join(folder, rel), "wb") as fh:
            fh.write(data)
    print(f"wrote a made-up course to {folder}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    run = os.environ.get("XDG_RUNTIME_DIR") or os.path.join(tempfile.gettempdir(), f"run-{os.getuid()}")
    ap.add_argument("--socket", default=os.path.join(run, "JiNX", "companion.sock"))
    for ignored in ("--fight-every", "--fight-for", "--hearts", "--towers", "--points", "--recipes"):
        ap.add_argument(ignored, help="ignored (the render script passes the Zelda stand-ins' options)")
    ap.add_argument("--flag-only", action="store_true", help="ignored")
    data = os.environ.get("BARRY_APP_DATA")
    mine = os.path.join(data, "mk8dx-1") if data else ""
    ap.add_argument("--data", default=mine if mine and os.path.exists(os.path.join(mine, "courses.json")) else None,
                    help="the game folder (courses.json, camera.json, racers.json, items.json) the course and the keys come from")
    ap.add_argument("--course", help="the course's key in courses.json (default: the first with a camera)")
    ap.add_argument("--local", type=int, default=3, help="the slot driven on this console")
    ap.add_argument("--split", action="store_true", help="a second local racer (slot 7, screen 1)")
    ap.add_argument("--no-local", action="store_true", help="no local racer (only watching)")
    ap.add_argument("--screens", help="the local racers' screens, e.g. 1,2")
    ap.add_argument("--mirror", action="store_true")
    ap.add_argument("--phase", choices=["intro", "countdown", "racing", "finished"])
    ap.add_argument("--time", type=float, help="the race clock at the start, in seconds (negative before GO)")
    ap.add_argument("--freeze", action="store_true", help="the clock stands still")
    ap.add_argument("--loop", action="store_true", help="a new race after the finish")
    ap.add_argument("--lap-secs", type=float, default=20.0)
    ap.add_argument("--laps", type=int, default=3)
    ap.add_argument("--ghost", action="store_true", help="slot 11 is a Time Trial ghost (ghost: true)")
    ap.add_argument("--battle", action="store_true", help="a battle: mode battle, cc 0, laps 0 (no lap counter)")
    ap.add_argument("--crazy8", action="store_true", help="some racers hold the Crazy 8 (count up to 8)")
    ap.add_argument("--no-mii", action="store_true", help="slot 5 is not a Mii (by default it is: driver `mii`, no icons)")
    ap.add_argument("--no-intro", action="store_true", help="send `countdown` for the intro too")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--title", default="mock", help="the title id in the hello (Mario Kart 8 Deluxe's is " + TITLE_ID + ")")
    ap.add_argument("--no-module", action="store_true", help="a game with no companion module: a hello without a schema, no state")
    ap.add_argument("--write-assets", metavar="DIR", help="write a made-up game folder into DIR, then stop")
    ap.add_argument("--assets", action="store_true", help="answer assets.build as JiNX does (no files written)")
    ap.add_argument("--assets-log", help="append every assets.build to this file (implies --assets)")
    a = ap.parse_args()
    if a.write_assets:
        os.makedirs(a.write_assets, exist_ok=True)
        return write_assets(a.write_assets)
    opts = {"data": a.data, "course": a.course, "local": a.local, "split": a.split, "no_local": a.no_local,
            "screens": [int(v) for v in a.screens.split(",")] if a.screens else None, "mirror": a.mirror, "phase": a.phase,
            "time": a.time, "freeze": a.freeze, "loop": a.loop, "lap_secs": a.lap_secs, "laps": a.laps, "no_intro": a.no_intro,
            "seed": a.seed, "ghost": a.ghost, "battle": a.battle, "crazy8": a.crazy8, "no_mii": a.no_mii}
    try:
        game = Game(opts)
        builder = Builder(game, a.assets_log) if a.assets or a.assets_log else None
        asyncio.run(base.serve(game, a.socket, a.no_module, a.title, builder))
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
