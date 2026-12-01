"""Zstandard decompression with dictionaries, for the games' ".zs" files.

Python's standard library has no zstd before 3.14, so this uses, in this order:
  1. the "zstandard" module, if installed;
  2. Python 3.14's compression.zstd;
  3. the system libzstd (libzstd.so.1 on SteamOS and most Linux, libzstd.dylib on macOS)
     through ctypes. libzstd is BSD-3-Clause licensed (dual with GPLv2); nothing is bundled.

Nothing is compressed here except in the tests (compress() below), which need the same library.
"""
import ctypes
import ctypes.util
import os

from .formats import FormatError

MAGIC = b"\x28\xb5\x2f\xfd"
_DICT_MAGIC = b"\x37\xa4\x30\xec"  # a trained dictionary; anything else is raw content
_UNKNOWN = 0xFFFFFFFFFFFFFFFF
_ERROR = 0xFFFFFFFFFFFFFFFE


class ZstdUnavailable(RuntimeError):
    pass


def is_zstd(data):
    return data[:4] == MAGIC


_lib = None
_lib_tried = False


def _load():
    global _lib, _lib_tried
    if _lib_tried:
        return _lib
    _lib_tried = True
    names = []
    found = ctypes.util.find_library("zstd")
    if found:
        names.append(found)
    names += ["libzstd.so.1", "libzstd.so", "libzstd.1.dylib", "libzstd.dylib",
              "/opt/homebrew/lib/libzstd.dylib", "/usr/local/lib/libzstd.dylib",
              "/usr/lib/libzstd.so.1", "/usr/lib64/libzstd.so.1", "/usr/lib/aarch64-linux-gnu/libzstd.so.1",
              "/usr/lib/x86_64-linux-gnu/libzstd.so.1"]
    env = os.environ.get("JINX_COMPANION_LIBZSTD")
    if env:
        names.insert(0, env)
    for n in names:
        try:
            lib = ctypes.CDLL(n)
        except OSError:
            continue
        try:
            _setup(lib)
        except AttributeError:
            continue
        _lib = lib
        return lib
    return None


class _InBuf(ctypes.Structure):
    _fields_ = [("src", ctypes.c_void_p), ("size", ctypes.c_size_t), ("pos", ctypes.c_size_t)]


class _OutBuf(ctypes.Structure):
    _fields_ = [("dst", ctypes.c_void_p), ("size", ctypes.c_size_t), ("pos", ctypes.c_size_t)]


def _setup(lib):
    sz, vp, ull = ctypes.c_size_t, ctypes.c_void_p, ctypes.c_ulonglong
    lib.ZSTD_isError.argtypes = [sz]
    lib.ZSTD_isError.restype = ctypes.c_uint
    lib.ZSTD_getErrorName.argtypes = [sz]
    lib.ZSTD_getErrorName.restype = ctypes.c_char_p
    lib.ZSTD_getFrameContentSize.argtypes = [vp, sz]
    lib.ZSTD_getFrameContentSize.restype = ull
    lib.ZSTD_createDCtx.restype = vp
    lib.ZSTD_freeDCtx.argtypes = [vp]
    lib.ZSTD_createDDict.argtypes = [vp, sz]
    lib.ZSTD_createDDict.restype = vp
    lib.ZSTD_freeDDict.argtypes = [vp]
    lib.ZSTD_decompress_usingDDict.argtypes = [vp, vp, sz, vp, sz, vp]
    lib.ZSTD_decompress_usingDDict.restype = sz
    lib.ZSTD_decompressDCtx.argtypes = [vp, vp, sz, vp, sz]
    lib.ZSTD_decompressDCtx.restype = sz
    lib.ZSTD_DCtx_refDDict.argtypes = [vp, vp]
    lib.ZSTD_DCtx_refDDict.restype = sz
    lib.ZSTD_DCtx_reset.argtypes = [vp, ctypes.c_int]
    lib.ZSTD_DCtx_reset.restype = sz
    lib.ZSTD_decompressStream.argtypes = [vp, ctypes.POINTER(_OutBuf), ctypes.POINTER(_InBuf)]
    lib.ZSTD_decompressStream.restype = sz
    # compression, for the tests only
    lib.ZSTD_compress.argtypes = [vp, sz, vp, sz, ctypes.c_int]
    lib.ZSTD_compress.restype = sz
    lib.ZSTD_compressBound.argtypes = [sz]
    lib.ZSTD_compressBound.restype = sz
    lib.ZSTD_createCCtx.restype = vp
    lib.ZSTD_freeCCtx.argtypes = [vp]
    lib.ZSTD_compress_usingDict.argtypes = [vp, vp, sz, vp, sz, vp, sz, ctypes.c_int]
    lib.ZSTD_compress_usingDict.restype = sz


def available():
    """Which decoder will be used: 'zstandard', 'compression.zstd', 'libzstd' or None.
    JINX_COMPANION_ZSTD=<name> forces one (to test all three)."""
    want = os.environ.get("JINX_COMPANION_ZSTD")
    if want in (None, "", "zstandard"):
        try:
            import zstandard  # noqa: F401
            return "zstandard"
        except ImportError:
            pass
    if want in (None, "", "compression.zstd"):
        try:
            from compression import zstd  # noqa: F401
            return "compression.zstd"
        except ImportError:
            pass
    if want in (None, "", "libzstd"):
        return "libzstd" if _load() else None
    return None


def _check(lib, r):
    if lib.ZSTD_isError(r):
        raise FormatError("zstd: " + lib.ZSTD_getErrorName(r).decode())
    return r


def _buf(b):
    return ctypes.cast(ctypes.c_char_p(b), ctypes.c_void_p)


class Decoder:
    """Decompresses zstd frames, optionally with a dictionary (raw bytes of a .zsdic)."""

    def __init__(self, dictionary=None):
        self.dict = bytes(dictionary) if dictionary else None
        self.kind = available()
        if self.kind is None:
            raise ZstdUnavailable("no zstd decoder: install the 'zstandard' module "
                                  "or the system libzstd (libzstd.so.1)")
        self._impl = None
        if self.kind == "zstandard":
            import zstandard
            self._zd = zstandard.ZstdCompressionDict(self.dict, dict_type=(
                zstandard.DICT_TYPE_FULLDICT if self.dict[:4] == _DICT_MAGIC else zstandard.DICT_TYPE_RAWCONTENT)) if self.dict else None
            self._impl = zstandard.ZstdDecompressor(dict_data=self._zd)
        elif self.kind == "compression.zstd":
            from compression import zstd
            self._zd = zstd.ZstdDict(self.dict, is_raw=self.dict[:4] != _DICT_MAGIC) if self.dict else None
        else:
            self._lib = _load()
            self._dctx = self._lib.ZSTD_createDCtx()
            self._ddict = None
            if self.dict:
                self._dict_buf = ctypes.create_string_buffer(self.dict, len(self.dict))
                self._ddict = self._lib.ZSTD_createDDict(ctypes.addressof(self._dict_buf), len(self.dict))
                if not self._ddict:
                    raise FormatError("zstd: bad dictionary")

    def __del__(self):
        lib = getattr(self, "_lib", None)
        if lib is not None:
            try:
                if getattr(self, "_ddict", None):
                    lib.ZSTD_freeDDict(self._ddict)
                if getattr(self, "_dctx", None):
                    lib.ZSTD_freeDCtx(self._dctx)
            except Exception:
                pass

    def decompress(self, data):
        data = bytes(data)
        if not is_zstd(data):
            raise FormatError("not a zstd frame")
        if self.kind == "zstandard":
            out, rest = [], data
            try:
                while rest:
                    o = self._impl.decompressobj()
                    out.append(o.decompress(rest))
                    if not o.eof:
                        raise FormatError("zstd: truncated data")
                    rest = o.unused_data
            except FormatError:
                raise
            except Exception as ex:
                raise FormatError("zstd: %s" % ex)
            return b"".join(out)
        if self.kind == "compression.zstd":
            from compression import zstd
            try:
                return zstd.decompress(data, zstd_dict=self._zd)
            except Exception as ex:
                raise FormatError("zstd: %s" % ex)
        lib = self._lib
        src = _buf(data)
        size = lib.ZSTD_getFrameContentSize(src, len(data))
        if size != _UNKNOWN and size != _ERROR and size < (1 << 31):
            dst = ctypes.create_string_buffer(max(1, size))
            if self._ddict:
                n = lib.ZSTD_decompress_usingDDict(self._dctx, ctypes.addressof(dst), size, src, len(data), self._ddict)
            else:
                n = lib.ZSTD_decompressDCtx(self._dctx, ctypes.addressof(dst), size, src, len(data))
            if not lib.ZSTD_isError(n) and n == size:
                return dst.raw[:n]
            # more than one frame, or a wrong size field: the stream path handles both
        return self._stream(data)

    def _stream(self, data):
        lib = self._lib
        _check(lib, lib.ZSTD_DCtx_reset(self._dctx, 1))  # session only, keeps nothing of the last frame
        if self._ddict:
            _check(lib, lib.ZSTD_DCtx_refDDict(self._dctx, self._ddict))
        keep = ctypes.create_string_buffer(data, len(data))
        inb = _InBuf(ctypes.addressof(keep), len(data), 0)
        chunk = 1 << 20
        out = bytearray()
        dst = ctypes.create_string_buffer(chunk)
        while True:
            ob = _OutBuf(ctypes.addressof(dst), chunk, 0)
            r = _check(lib, lib.ZSTD_decompressStream(self._dctx, ctypes.byref(ob), ctypes.byref(inb)))
            out += dst.raw[:ob.pos]
            if inb.pos >= inb.size and ob.pos < chunk:
                if r != 0:
                    raise FormatError("zstd: truncated data")
                break
        return bytes(out)


def decompress(data, dictionary=None):
    return Decoder(dictionary).decompress(data)


def compress(data, level=3, dictionary=None):
    """For the tests (needs libzstd): one frame, with the content size in its header."""
    lib = _load()
    if lib is None:
        raise ZstdUnavailable("libzstd not found")
    data = bytes(data)
    cap = lib.ZSTD_compressBound(len(data))
    dst = ctypes.create_string_buffer(cap)
    if dictionary:
        cctx = lib.ZSTD_createCCtx()
        try:
            db = ctypes.create_string_buffer(bytes(dictionary), len(dictionary))
            n = lib.ZSTD_compress_usingDict(cctx, ctypes.addressof(dst), cap, _buf(data), len(data),
                                            ctypes.addressof(db), len(dictionary), level)
        finally:
            lib.ZSTD_freeCCtx(cctx)
    else:
        n = lib.ZSTD_compress(ctypes.addressof(dst), cap, _buf(data), len(data), level)
    _check(lib, n)
    return dst.raw[:n]


# --- the games' dictionary pack ----------------------------------------------------------------

DICT_NAMES = ("zs.zsdic", "pack.zsdic", "bcett.byml.zsdic")


class ZsDic:
    """The three dictionaries of Pack/ZsDic.pack.zs (a SARC, itself plain zstd): picks the one
    that a file's name asks for, as the game's loader does:
    *.bcett.byml.zs -> bcett.byml.zsdic, *.pack.zs -> pack.zsdic, anything else -> zs.zsdic."""

    def __init__(self, dic_pack_bytes):
        from .formats import Sarc
        data = bytes(dic_pack_bytes)
        if is_zstd(data):
            data = Decoder().decompress(data)
        sarc = Sarc(data)
        self._raw = {}
        for n in sarc.names():
            self._raw[os.path.basename(n)] = sarc.get(n)
        missing = [n for n in DICT_NAMES if n not in self._raw]
        if missing:
            raise FormatError("ZsDic.pack without " + ", ".join(missing))
        self._dec = {}

    @staticmethod
    def dict_for(name):
        base = os.path.basename(name)
        if base.endswith(".bcett.byml.zs"):
            return "bcett.byml.zsdic"
        if base.endswith(".pack.zs"):
            return "pack.zsdic"
        return "zs.zsdic"

    def decoder(self, name):
        key = self.dict_for(name)
        d = self._dec.get(key)
        if d is None:
            d = self._dec[key] = Decoder(self._raw[key])
        return d

    def decompress(self, name, data):
        return self.decoder(name).decompress(data)
