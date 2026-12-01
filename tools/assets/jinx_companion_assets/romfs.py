"""Access to the player's RomFS dump: plain files and files inside the game's
packs (SARC archives), with a fingerprint of what was read. The game profile (jinx_companion_assets.botw
or .totk) says which files must be there, which pack holds which member, and whether files are
zstd compressed (".zs")."""
import hashlib
import os

from .formats import Sarc, maybe_yaz0

class MissingFile(Exception):
    pass


def default_dump_dirs(profile=None):
    """Where JiNX puts "Dump RomFS" output: its own data folder first, then the old names' (Edinx, Eden)."""
    profile = profile or _botw()
    home = os.path.expanduser("~")
    data = os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share")
    out = []
    for name in ("JiNX", "edinx", "eden"):
        for tid in (profile.TITLE_ID, profile.TITLE_ID.lower()):
            out.append(os.path.join(data, name, "dump", tid, "romfs"))
    return out


def _botw():
    from . import botw
    return botw


def find_root(path, profile=None):
    """The RomFS root for a given folder: the folder itself, or a "romfs" inside it."""
    profile = profile or _botw()
    marker = profile.ROOT_MARKER.split("/")
    for cand in (path, os.path.join(path, "romfs")):
        if os.path.isfile(os.path.join(cand, *marker)) or (
                profile.ZS and os.path.isfile(os.path.join(cand, *marker[:-1], marker[-1] + ".zs"))):
            return cand
    return None


class RomFS:
    def __init__(self, root, profile=None):
        self.profile = profile or _botw()
        self.root = root
        self._packs = {}
        self._zsdic = None
        missing = [p for p in self.profile.REQUIRED if not self.exists(p)]
        if missing:
            raise MissingFile("not a complete %s RomFS dump, missing: %s" % (self.profile.GAME.upper(), ", ".join(missing)))

    def path(self, rel):
        return os.path.join(self.root, *rel.split("/"))

    def exists(self, rel):
        return os.path.exists(self.path(rel)) or (self.profile.ZS and os.path.exists(self.path(rel) + ".zs"))

    def zsdic(self):
        if self._zsdic is None:
            from .zstd import ZsDic
            with open(self.path("Pack/ZsDic.pack.zs"), "rb") as fh:
                self._zsdic = ZsDic(fh.read())
        return self._zsdic

    def _file(self, rel, decompress=True):
        """A plain file of the dump (with ".zs" appended when the game compresses with zstd),
        decompressed; None when it is not there."""
        p = self.path(rel)
        if os.path.isfile(p):
            with open(p, "rb") as fh:
                d = fh.read()
            return maybe_yaz0(d) if decompress else d
        if self.profile.ZS and os.path.isfile(p + ".zs"):
            with open(p + ".zs", "rb") as fh:
                d = fh.read()
            if decompress:
                d = self.zsdic().decompress(rel + ".zs", d)
            return d
        return None

    def read(self, rel, decompress=True):
        """A plain file, or a file inside one of the packs in the profile's PACKED."""
        d = self._file(rel, decompress)
        if d is not None:
            return d
        pack = self.profile.PACKED.get(rel)
        if pack is None:
            raise MissingFile(rel)
        s = self.pack(pack)
        if rel not in s:
            raise MissingFile(rel + " in " + pack)
        d = s.get(rel)
        return maybe_yaz0(d) if decompress else d

    def pack(self, rel):
        s = self._packs.get(rel)
        if s is None:
            d = self._file(rel)
            if d is None:
                raise MissingFile(rel)
            s = Sarc(d)
            self._packs[rel] = s
        return s

    def listdir(self, rel):
        return sorted(os.listdir(self.path(rel)))

    def fingerprint(self, rels):
        """A short hash over the names, sizes and mtimes of these files/folders."""
        h = hashlib.sha256()
        for rel in sorted(rels):
            p = self.path(rel)
            try:
                if os.path.isdir(p):
                    for n in sorted(os.listdir(p)):
                        st = os.stat(os.path.join(p, n))
                        h.update(("%s/%s %d %d\n" % (rel, n, st.st_size, int(st.st_mtime))).encode())
                else:
                    st = os.stat(p)
                    h.update(("%s %d %d\n" % (rel, st.st_size, int(st.st_mtime))).encode())
            except OSError:
                h.update(("%s missing\n" % rel).encode())
        return h.hexdigest()[:16]
