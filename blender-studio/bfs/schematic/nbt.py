"""A small NBT reader and writer. Standard library only (struct, gzip).

Reading returns plain Python values. The integer types keep their NBT type as int subclasses
(Byte, Short, Int, Long), so a value read here can be written back with the same tag type.

    compound -> dict        list -> list        string -> str
    byte array -> ByteArray (bytes)             int array -> IntArray (list of int)
    long array -> LongArray (list of signed int)
    float -> Float          double -> float

The writer is the inverse of the reader. It exists so tests can build a synthetic file and read it back.
All NBT numbers are big endian. Strings are UTF-8 (NBT uses modified UTF-8; the difference only matters for
NUL and characters outside the basic plane, and is replaced, not guessed).
"""

import gzip
import io
import struct

TAG_END, TAG_BYTE, TAG_SHORT, TAG_INT, TAG_LONG, TAG_FLOAT, TAG_DOUBLE = 0, 1, 2, 3, 4, 5, 6
TAG_BYTE_ARRAY, TAG_STRING, TAG_LIST, TAG_COMPOUND, TAG_INT_ARRAY, TAG_LONG_ARRAY = 7, 8, 9, 10, 11, 12


class NBTError(Exception):
    """The bytes are not valid NBT (or not a kind this reader handles)."""


class Byte(int):
    pass


class Short(int):
    pass


class Int(int):
    pass


class Long(int):
    pass


class Float(float):
    pass


class ByteArray(bytes):
    pass


class IntArray(list):
    pass


class LongArray(list):
    pass


class TypedList(list):
    """A list that remembers its element tag type (needed only for empty lists and for writing)."""

    def __init__(self, items=(), tag=None):
        super().__init__(items)
        self.tag = tag


# ----------------------------------------------------------------------------- reading

class _Reader:
    def __init__(self, data: bytes):
        self.d = data
        self.p = 0

    def take(self, n: int) -> bytes:
        if n < 0 or self.p + n > len(self.d):
            raise NBTError(f"truncated NBT at byte {self.p} (wanted {n} more)")
        b = self.d[self.p:self.p + n]
        self.p += n
        return b

    def unpack(self, fmt: str):
        return struct.unpack(fmt, self.take(struct.calcsize(fmt)))[0]

    def string(self) -> str:
        n = self.unpack(">H")
        return self.take(n).decode("utf-8", errors="replace")

    def payload(self, tag: int):
        if tag == TAG_BYTE:
            return Byte(self.unpack(">b"))
        if tag == TAG_SHORT:
            return Short(self.unpack(">h"))
        if tag == TAG_INT:
            return Int(self.unpack(">i"))
        if tag == TAG_LONG:
            return Long(self.unpack(">q"))
        if tag == TAG_FLOAT:
            return Float(self.unpack(">f"))
        if tag == TAG_DOUBLE:
            return self.unpack(">d")
        if tag == TAG_BYTE_ARRAY:
            return ByteArray(self.take(self.unpack(">i")))
        if tag == TAG_STRING:
            return self.string()
        if tag == TAG_LIST:
            et = self.unpack(">B")
            n = self.unpack(">i")
            if n < 0:
                raise NBTError("negative list length")
            if n and et == TAG_END:
                raise NBTError("non-empty list of End tags")
            return TypedList([self.payload(et) for _ in range(n)], et)
        if tag == TAG_COMPOUND:
            out = {}
            while True:
                t = self.unpack(">B")
                if t == TAG_END:
                    return out
                key = self.string()          # the name comes first in the stream; read it before the payload
                out[key] = self.payload(t)
        if tag == TAG_INT_ARRAY:
            n = self.unpack(">i")
            if n < 0:
                raise NBTError("negative int array length")
            return IntArray(struct.unpack(f">{n}i", self.take(4 * n)))
        if tag == TAG_LONG_ARRAY:
            n = self.unpack(">i")
            if n < 0:
                raise NBTError("negative long array length")
            return LongArray(struct.unpack(f">{n}q", self.take(8 * n)))
        raise NBTError(f"unknown tag type {tag} at byte {self.p}")


def loads(data: bytes):
    """Parse raw (uncompressed) NBT. Returns (root_name, root_compound)."""
    r = _Reader(data)
    tag = r.unpack(">B")
    if tag != TAG_COMPOUND:
        raise NBTError(f"root tag is {tag}, expected a compound (10)")
    name = r.string()
    return name, r.payload(TAG_COMPOUND)


def load_file(path):
    """Read a gzip (or plain) NBT file. Returns (root_name, root_compound)."""
    with open(path, "rb") as fh:
        raw = fh.read()
    if raw[:2] == b"\x1f\x8b":
        try:
            raw = gzip.decompress(raw)
        except (OSError, EOFError) as exc:
            raise NBTError(f"gzip failed: {exc}") from exc
    return loads(raw)


# ----------------------------------------------------------------------------- writing

def _tag_of(value) -> int:
    if isinstance(value, Byte):
        return TAG_BYTE
    if isinstance(value, Short):
        return TAG_SHORT
    if isinstance(value, Long):
        return TAG_LONG
    if isinstance(value, bool):
        return TAG_BYTE
    if isinstance(value, int):          # Int, or a plain int (written as Int)
        return TAG_INT
    if isinstance(value, Float):
        return TAG_FLOAT
    if isinstance(value, float):
        return TAG_DOUBLE
    if isinstance(value, ByteArray) or isinstance(value, (bytes, bytearray)):
        return TAG_BYTE_ARRAY
    if isinstance(value, str):
        return TAG_STRING
    if isinstance(value, IntArray):
        return TAG_INT_ARRAY
    if isinstance(value, LongArray):
        return TAG_LONG_ARRAY
    if isinstance(value, list):
        return TAG_LIST
    if isinstance(value, dict):
        return TAG_COMPOUND
    raise NBTError(f"cannot write a {type(value).__name__}")


def _wstr(out, s: str):
    b = s.encode("utf-8")
    out.write(struct.pack(">H", len(b)))
    out.write(b)


def _wpayload(out, tag: int, v):
    if tag == TAG_BYTE:
        out.write(struct.pack(">b", int(v)))
    elif tag == TAG_SHORT:
        out.write(struct.pack(">h", int(v)))
    elif tag == TAG_INT:
        out.write(struct.pack(">i", int(v)))
    elif tag == TAG_LONG:
        n = int(v)
        if n >= 1 << 63:
            n -= 1 << 64                 # allow unsigned values for convenience
        out.write(struct.pack(">q", n))
    elif tag == TAG_FLOAT:
        out.write(struct.pack(">f", float(v)))
    elif tag == TAG_DOUBLE:
        out.write(struct.pack(">d", float(v)))
    elif tag == TAG_BYTE_ARRAY:
        out.write(struct.pack(">i", len(v)))
        out.write(bytes(v))
    elif tag == TAG_STRING:
        _wstr(out, v)
    elif tag == TAG_LIST:
        et = v.tag if isinstance(v, TypedList) and v.tag is not None else (_tag_of(v[0]) if len(v) else TAG_END)
        out.write(struct.pack(">Bi", et, len(v)))
        for item in v:
            _wpayload(out, et, item)
    elif tag == TAG_COMPOUND:
        for k, item in v.items():
            t = _tag_of(item)
            out.write(struct.pack(">B", t))
            _wstr(out, k)
            _wpayload(out, t, item)
        out.write(b"\x00")
    elif tag == TAG_INT_ARRAY:
        out.write(struct.pack(">i", len(v)))
        out.write(struct.pack(f">{len(v)}i", *v))
    elif tag == TAG_LONG_ARRAY:
        vals = [n - (1 << 64) if n >= 1 << 63 else n for n in v]
        out.write(struct.pack(">i", len(vals)))
        out.write(struct.pack(f">{len(vals)}q", *vals))
    else:
        raise NBTError(f"cannot write tag {tag}")


def dumps(root_name: str, root: dict) -> bytes:
    """Serialise a compound to raw NBT."""
    out = io.BytesIO()
    out.write(struct.pack(">B", TAG_COMPOUND))
    _wstr(out, root_name)
    _wpayload(out, TAG_COMPOUND, root)
    return out.getvalue()


def dump_file(path, root_name: str, root: dict, gz: bool = True):
    """Write NBT to a new file (refuses to overwrite)."""
    data = dumps(root_name, root)
    if gz:
        data = gzip.compress(data)
    with open(path, "xb") as fh:
        fh.write(data)
