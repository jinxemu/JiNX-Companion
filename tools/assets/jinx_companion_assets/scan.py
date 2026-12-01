"""jinx-companion-assets scan: lists a RomFS dump's files with the type found inside (after Yaz0 or
zstd), so a new game's data can be mapped. One TSV line per file:
path, stored size, kind, unpacked size, detail (the members of a pack with --deep)."""
import os
import sys

from .formats import FormatError, Sarc, is_yaz0, yaz0_decompress
from .romfs import find_root
from .zstd import ZsDic, is_zstd

MAGICS = [(b"SARC", "sarc"), (b"BNTX", "bntx"), (b"FRES", "bfres"), (b"FFNT", "bffnt"),
          (b"FLYT", "bflyt"), (b"FLAN", "bflan"), (b"FLIM", "bflim"), (b"MsgStdBn", "msbt"),
          (b"YB", "byml-le"), (b"BY", "byml-be"), (b"AAMP", "aamp"), (b"Yaz0", "yaz0"),
          (b"BFSAR", "bfsar"), (b"BARS", "bars"), (b"BFWAV", "bfwav"), (b"\x89PNG", "png"),
          (b"RIFF", "riff"), (b"{", "json"), (b"BNSH", "bnsh"), (b"BWAV", "bwav")]


def kind_of(d):
    for m, name in MAGICS:
        if d[:len(m)] == m:
            return name
    if d[:4] == b"\x28\xb5\x2f\xfd":
        return "zstd"
    if d and all(32 <= c < 127 or c in (9, 10, 13) for c in d[:64]):
        return "text"
    return "?"


def cmd_scan(a, profile):
    root = find_root(os.path.expanduser(a.romfs), profile)
    if not root:
        raise SystemExit("error: no %s RomFS at %s" % (profile.GAME.upper(), a.romfs))
    zs = None
    zp = os.path.join(root, "Pack", "ZsDic.pack.zs")
    if profile.ZS and os.path.isfile(zp):
        with open(zp, "rb") as fh:
            zs = ZsDic(fh.read())
    out = open(a.out, "w") if a.out else sys.stdout
    count = 0
    for dp, dns, fns in os.walk(root):
        dns.sort()
        for fn in sorted(fns):
            p = os.path.join(dp, fn)
            rel = os.path.relpath(p, root).replace(os.sep, "/")
            size = os.path.getsize(p)
            detail = ""
            try:
                with open(p, "rb") as fh:
                    d = fh.read()
                if is_zstd(d) and zs is not None:
                    d = zs.decompress(rel, d)
                elif is_yaz0(d):
                    d = yaz0_decompress(d)
                kind = kind_of(d)
                if kind == "sarc" and a.deep:
                    detail = ",".join(Sarc(d).names())
            except (FormatError, OSError, RuntimeError, ValueError) as ex:
                d, kind, detail = b"", "error", str(ex)
            out.write("%s\t%d\t%s\t%d\t%s\n" % (rel, size, kind, len(d), detail))
            count += 1
    if a.out:
        out.close()
        print("%d files -> %s" % (count, a.out))
    return 0
