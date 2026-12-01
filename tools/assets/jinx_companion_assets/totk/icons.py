"""Item icons from UI/Tex/Icon/<ItemName>.bntx.zs (one 256 x 256 ASTC 4x4 texture each).
<ItemName> is the actor's internal name, the same name totk/1 item keys carry, so
icons/<ItemName>.png matches the key. Dyed armor has its own picture (<ItemName>_<Color>)."""
import json
import os
import shutil

from .. import bntx
from ..botw.icons import _map
from ..image import Image, resize, write_png
from ..romfs import RomFS
from .. import totk as _profile

SIZE = 128
_ROOT = {}


def _one(args):
    root, name, dst, size = args
    try:
        r = _ROOT.get(root)
        if r is None:
            r = _ROOT[root] = RomFS(root, _profile)
        tex = bntx.find_bntx(r.read("UI/Tex/Icon/" + name + ".bntx"))[0]
        w, h, px = tex.rgba()
        write_png(dst, resize(Image(w, h, px), size, size), 9, alpha=True)
        return None
    except Exception as ex:  # one bad file must not stop the rest
        return "%s: %s" % (name, ex)


def build(romfs, out_dir, size=SIZE, jobs=None, log=print):
    names = sorted(n[:-len(".bntx.zs")] for n in romfs.listdir("UI/Tex/Icon") if n.endswith(".bntx.zs"))
    tmp = os.path.join(out_dir, "icons.tmp")
    final = os.path.join(out_dir, "icons")
    if os.path.exists(tmp):
        shutil.rmtree(tmp)
    os.makedirs(tmp)
    work = [(romfs.root, n, os.path.join(tmp, n + ".png"), size) for n in names]
    errors, done = [], 0
    for res in _map(_one, work, jobs):
        done += 1
        if res:
            errors.append(res)
        if done % 500 == 0 or done == len(work):
            log("icons: %d/%d" % (done, len(work)))
    items = sorted(n[:-4] for n in os.listdir(tmp) if n.endswith(".png"))
    with open(os.path.join(tmp, "index.json"), "w") as fh:
        json.dump({"version": 1, "size": size, "items": items}, fh, indent=0)
    if os.path.exists(final):
        shutil.rmtree(final)
    os.rename(tmp, final)
    return {"icons": len(items), "errors": errors[:20], "errorCount": len(errors)}


def check(out_dir):
    from ..botw.icons import check as c
    return c(out_dir)


def size(out_dir):
    from ..cli import du
    return du(os.path.join(out_dir, "icons"))
