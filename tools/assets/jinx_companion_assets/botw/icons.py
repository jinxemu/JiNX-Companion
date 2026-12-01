"""Item icons from UI/StockItem/<ItemName>.sbitemico (a BFRES with one BNTX
texture, 144 x 144 RGBA). <ItemName> is the item actor's internal name, the
same name botw/1 item keys carry, so icons/<ItemName>.png matches the key."""
import json
import os
import shutil

from .. import bntx
from ..formats import maybe_yaz0
from ..image import Image, resize, write_png

SIZE = 128


def _one(args):
    src, dst, size = args
    try:
        with open(src, "rb") as fh:
            tex = bntx.find_bntx(maybe_yaz0(fh.read()))[0]
        w, h, px = tex.rgba()
        img = resize(Image(w, h, px), size, size)
        write_png(dst, img, 9, alpha=True)
        return None
    except Exception as ex:  # one bad file must not stop the rest
        return "%s: %s" % (os.path.basename(src), ex)


def build(romfs, out_dir, size=SIZE, jobs=None, log=print):
    names = [n for n in romfs.listdir("UI/StockItem") if n.endswith(".sbitemico")]
    tmp = os.path.join(out_dir, "icons.tmp")
    final = os.path.join(out_dir, "icons")
    if os.path.exists(tmp):
        shutil.rmtree(tmp)
    os.makedirs(tmp)
    work = [(romfs.path("UI/StockItem/" + n), os.path.join(tmp, n[:-len(".sbitemico")] + ".png"), size) for n in names]
    errors = []
    done = 0
    for res in _map(_one, work, jobs):
        done += 1
        if res:
            errors.append(res)
        if done % 200 == 0 or done == len(work):
            log("icons: %d/%d" % (done, len(work)))
    items = sorted(n[:-4] for n in os.listdir(tmp) if n.endswith(".png"))
    with open(os.path.join(tmp, "index.json"), "w") as fh:
        json.dump({"version": 1, "size": size, "items": items}, fh, indent=0)
    if os.path.exists(final):
        shutil.rmtree(final)
    os.rename(tmp, final)
    return {"icons": len(items), "errors": errors[:20], "errorCount": len(errors)}


def _map(fn, work, jobs):
    """Runs fn over work on several processes when the platform allows it."""
    if jobs != 1 and len(work) > 8:
        try:
            import multiprocessing
            with multiprocessing.Pool(jobs or os.cpu_count() or 2) as pool:
                for r in pool.imap_unordered(fn, work, chunksize=8):
                    yield r
            return
        except (ImportError, OSError):
            pass
    for w in work:
        yield fn(w)


def check(out_dir):
    from ..image import png_info
    d = os.path.join(out_dir, "icons")
    try:
        with open(os.path.join(d, "index.json")) as fh:
            idx = json.load(fh)
    except (OSError, ValueError) as ex:
        return ["icons/index.json: %s" % ex]
    probs = []
    items = idx.get("items")
    if not isinstance(items, list) or not items:
        return ["icons/index.json: no items"]
    for n in items:
        p = os.path.join(d, n + ".png")
        try:
            with open(p, "rb") as fh:
                w, h, _ = png_info(fh.read(40))
            if (w, h) != (idx.get("size"), idx.get("size")):
                probs.append("icons/%s.png: %dx%d" % (n, w, h))
        except (OSError, ValueError) as ex:
            probs.append("icons/%s.png: %s" % (n, ex))
    return probs
