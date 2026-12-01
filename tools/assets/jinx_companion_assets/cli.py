"""jinx-companion-assets: builds JiNX Companion's runtime assets from the owner's own
RomFS dump of the game (BotW or TotK), on the device. See docs/ASSETS.md."""
import argparse
import json
import os
import sys
import time

from . import VERSION
from .romfs import RomFS, MissingFile, default_dump_dirs, find_root

GAMES = ("botw", "totk")


def profile_of(game):
    import importlib
    return importlib.import_module("jinx_companion_assets." + game)


def log(msg):
    print(msg, flush=True)


def _module(profile, part):
    return profile.part_module(part)


def code_hash():
    """Changes when the builder's code changes, so a new tool rebuilds."""
    import hashlib
    h = hashlib.sha256()
    d = os.path.dirname(os.path.abspath(__file__))
    for root, dirs, files in os.walk(d):
        dirs[:] = sorted(x for x in dirs if x != "__pycache__")
        for n in sorted(files):
            if n.endswith(".py"):
                with open(os.path.join(root, n), "rb") as fh:
                    h.update(fh.read())
    return h.hexdigest()[:12]


def read_manifest(out):
    try:
        with open(os.path.join(out, "assets.json")) as fh:
            m = json.load(fh)
        return m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        return {}


def write_manifest(out, m):
    tmp = os.path.join(out, "assets.json.tmp")
    with open(tmp, "w") as fh:
        json.dump(m, fh, indent=1)
    os.replace(tmp, os.path.join(out, "assets.json"))


def du(path):
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return ("%.0f %s" if unit in ("B", "KB") else "%.1f %s") % (n, unit)
        n /= 1024.0


def resolve_romfs(arg, profile):
    cands = [arg] if arg else default_dump_dirs(profile)
    for c in cands:
        r = find_root(os.path.expanduser(c), profile)
        if r:
            return r
    if arg:
        raise SystemExit("error: no %s RomFS at %s (expected %s inside)" % (profile.GAME.upper(), arg, profile.ROOT_MARKER))
    raise SystemExit("error: no --romfs given and no dump found at:\n  " + "\n  ".join(cands) +
                     "\nDump it in JiNX: right-click the game > Dump RomFS > Dump RomFS (Full).")


def cmd_build(a):
    profile = profile_of(a.game)
    PARTS, INPUTS = profile.PARTS, profile.INPUTS
    root = resolve_romfs(a.romfs, profile)
    try:
        romfs = RomFS(root, profile)
    except MissingFile as ex:
        raise SystemExit("error: %s" % ex)
    out = os.path.abspath(os.path.expanduser(a.out))
    os.makedirs(out, exist_ok=True)
    parts = a.only.split(",") if a.only else PARTS
    bad = [p for p in parts if p not in PARTS]
    if bad:
        raise SystemExit("error: unknown part(s) %s (choose from %s)" % (", ".join(bad), ",".join(PARTS)))
    man = read_manifest(out)
    man.update({"version": 1, "tool": VERSION, "romfs": root})
    if a.game != "botw":
        man["game"] = a.game
    man.setdefault("parts", {})
    log("jinx-companion-assets %s: %s -> %s" % (VERSION, root, out))
    failed = []
    for part in parts:
        opts = {"maxZoom": a.max_zoom} if part == "tiles" else {"maxZoom": a.hidden_zoom, "cellsZoom": a.cells_zoom} if part == "reveal" else {}
        jobs = {"jobs": a.jobs} if a.game == "totk" else {}
        fp = "%s+%s|%s|%s" % (VERSION, code_hash(), romfs.fingerprint(INPUTS[part]), json.dumps(opts, sort_keys=True))
        old = man["parts"].get(part, {})
        mod = _module(profile, part)
        if not a.force and old.get("fingerprint") == fp and not mod.check(out):
            log("%s: up to date (use --force to rebuild)" % part)
            continue
        log("%s: building" % part)
        t0 = time.time()
        try:
            if part == "tiles":
                res = mod.build(romfs, out, max_zoom=a.max_zoom, log=log, **jobs)
            elif part == "reveal":
                res = mod.build(romfs, out, log=log, max_zoom=a.hidden_zoom, cells_zoom=a.cells_zoom, **jobs)
            elif part == "icons":
                res = mod.build(romfs, out, jobs=a.jobs, log=log)
            else:
                res = mod.build(romfs, out, log=log)
        except MissingFile as ex:
            failed.append(part)
            log("%s: FAILED, missing %s" % (part, ex))
            continue
        except Exception as ex:  # report and go on with the other parts
            failed.append(part)
            log("%s: FAILED: %s: %s" % (part, type(ex).__name__, ex))
            continue
        probs = mod.check(out)
        if hasattr(mod, "size"):
            size = mod.size(out)
        elif part in ("points", "items", "recipes"):
            size = os.path.getsize(os.path.join(out, part + ".json"))
        elif part == "reveal":
            size = du(os.path.join(out, "tiles_hidden")) + du(os.path.join(out, "tiles_cells")) + sum(os.path.getsize(os.path.join(out, f))
                                                              for f in ("regions.json", "labels.json"))
        else:
            size = du(os.path.join(out, part))
        man["parts"][part] = {"fingerprint": fp, "builtAt": int(time.time()), "seconds": round(time.time() - t0, 1),
                              "bytes": size, "result": res, "problems": probs}
        write_manifest(out, man)
        log("%s: done in %.0fs, %s%s" % (part, time.time() - t0, human(size),
                                         "" if not probs else ", %d problem(s): %s" % (len(probs), "; ".join(probs[:5]))))
        if probs:
            failed.append(part)
    log("total in %s: %s" % (out, human(du(out))))
    return 1 if failed else 0


def cmd_check(a):
    profile = profile_of(a.game)
    out = os.path.abspath(os.path.expanduser(a.out))
    parts = a.only.split(",") if a.only else profile.PARTS
    bad = 0
    for part in parts:
        probs = _module(profile, part).check(out)
        if probs:
            bad += 1
            log("%s: %d problem(s)" % (part, len(probs)))
            for p in probs[:20]:
                log("  " + p)
        else:
            log("%s: ok" % part)
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="jinx-companion-assets", description=__doc__)
    sub = ap.add_subparsers(dest="cmd")
    b = sub.add_parser("build", help="build the assets (skips parts that are up to date)")
    b.add_argument("--game", choices=GAMES, default="botw", help="botw (default) or totk")
    b.add_argument("--romfs", help="the RomFS dump folder (default: JiNX's dump folder for BotW)")
    b.add_argument("--out", required=True, help="the app's data folder")
    b.add_argument("--only", help="comma list of parts (botw: tiles,icons,points,items,theme,recipes,reveal)")
    b.add_argument("--max-zoom", type=int, default=7, choices=range(3, 8), metavar="3..7",
                   help="deepest tile level (default 7, about 2.7 px per world unit)")
    b.add_argument("--hidden-zoom", type=int, default=6, choices=range(3, 8), metavar="3..7",
                   help="deepest level of the unrevealed-look tiles (default 6)")
    b.add_argument("--cells-zoom", type=int, default=1, choices=range(0, 4), metavar="0..3",
                   help="deepest level of a cell's own tiles for the partly revealed cells (default 1: 0.75 px per unit, about 210 MB; 2: 1.5, about 650 MB; 3: 3, about 1.4 GB)")
    b.add_argument("--jobs", type=int, default=None, help="processes for icons (default: all cores)")
    b.add_argument("--force", action="store_true", help="rebuild even when up to date")
    b.add_argument("--check", action="store_true", help="only check what is there (same as the check command)")
    c = sub.add_parser("check", help="check the built assets")
    c.add_argument("--game", choices=GAMES, default="botw")
    sc = sub.add_parser("scan", help="list a RomFS dump's files by type (to map a new game)")
    sc.add_argument("--game", choices=GAMES, default="totk")
    sc.add_argument("--romfs", required=True)
    sc.add_argument("--out", help="write the listing here (TSV); default: standard output")
    sc.add_argument("--deep", action="store_true", help="also list the members of packs (SARC)")
    c.add_argument("--out", required=True)
    c.add_argument("--only")
    a = ap.parse_args(argv)
    if a.cmd == "build" and a.check:
        return cmd_check(a)
    if a.cmd == "build":
        return cmd_build(a)
    if a.cmd == "check":
        return cmd_check(a)
    if a.cmd == "scan":
        from .scan import cmd_scan
        return cmd_scan(a, profile_of(a.game))
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
