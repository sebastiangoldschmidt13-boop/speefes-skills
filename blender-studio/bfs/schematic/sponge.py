"""A pure-Python reader for Sponge schematics (`.schem`, versions 1, 2 and 3). Standard library only.

    v1/v2:  root {Version, DataVersion?, Width, Height, Length, Offset?, PaletteMax, Palette{"name[props]": id}, BlockData byte[]}
            (the root compound may be named "Schematic" or "")
    v3:     root {Schematic: {Version:3, DataVersion, Width, Height, Length, Offset, Blocks{Palette{...}, Data byte[]}}}

BlockData / Data is a stream of unsigned variable-length integers (7 bits per byte, low group first, high bit = more),
one per cell, in the order index = x + z*Width + y*Width*Length (x fastest, then z, then y).

The reader checks that the stream decodes to exactly Width*Height*Length entries and that every id is in the palette.
Anything else raises SpongeError. Sponge files carry no total-block count, so unlike a litematic there is no stored
number to compare the result against; that is stated in the catalogue.
"""

from array import array

from . import nbt
from .litematic import Litematic, Region


class SpongeError(Exception):
    """The file cannot be read. The message is the reason recorded in the catalogue."""


def decode_varints(data: bytes, count: int) -> array:
    """Decode exactly `count` unsigned varints from `data`; the stream must be consumed entirely."""
    out = array("I")
    value, shift = 0, 0
    for b in data:
        value |= (b & 0x7F) << shift
        if b & 0x80:
            shift += 7
            if shift > 35:
                raise SpongeError("varint longer than 5 bytes")
        else:
            out.append(value)
            value, shift = 0, 0
    if shift:
        raise SpongeError("block data ends in the middle of a varint")
    if len(out) != count:
        raise SpongeError(f"block data holds {len(out)} entries, the size needs {count}")
    return out


def encode_varints(values) -> bytes:
    """The inverse of decode_varints (used by tests to build synthetic files)."""
    out = bytearray()
    for v in values:
        if v < 0:
            raise ValueError("negative id")
        while True:
            b = v & 0x7F
            v >>= 7
            if v:
                out.append(b | 0x80)
            else:
                out.append(b)
                break
    return bytes(out)


def split_state(text: str):
    """'minecraft:repeater[delay=2,facing=south]' -> ('minecraft:repeater', {'delay': '2', 'facing': 'south'})."""
    if "[" in text and text.endswith("]"):
        name, rest = text.split("[", 1)
        props = {}
        for part in rest[:-1].split(","):
            if "=" in part:
                k, v = part.split("=", 1)
                props[k] = v
        return name, props
    return text, {}


def _inner(root: dict):
    """Return (schematic_dict, version) for a v3 wrapper or a flat v1/v2 root."""
    if isinstance(root.get("Schematic"), dict) and "Blocks" in root["Schematic"]:
        return root["Schematic"], 3
    if "Palette" in root and "BlockData" in root:
        return root, int(root.get("Version", 2))
    raise SpongeError(f"not a Sponge schematic (root keys: {sorted(root)[:8]})")


def parse_sponge(root: dict, path: str = "") -> Litematic:
    s, version = _inner(root)
    if version not in (1, 2, 3):
        raise SpongeError(f"Sponge schematic Version {version} is not 1, 2 or 3")
    try:
        w, h, l = int(s["Width"]), int(s["Height"]), int(s["Length"])
    except KeyError as exc:
        raise SpongeError(f"missing {exc.args[0]}") from exc
    # Width/Height/Length are unsigned shorts in the spec; a signed read of a value over 32767 would be negative.
    w, h, l = (v & 0xFFFF for v in (w, h, l))
    if w * h * l == 0:
        raise SpongeError("size 0")
    if version == 3:
        blocks = s["Blocks"]
        pal_tag, data = blocks.get("Palette"), blocks.get("Data")
    else:
        pal_tag, data = s.get("Palette"), s.get("BlockData")
    if not isinstance(pal_tag, dict) or data is None:
        raise SpongeError("no Palette or no block data")
    n = max(int(v) for v in pal_tag.values()) + 1 if pal_tag else 0
    palette = [None] * n
    for text, pid in pal_tag.items():
        name, props = split_state(str(text))
        if palette[int(pid)] is not None:
            raise SpongeError(f"palette id {int(pid)} is used twice")
        palette[int(pid)] = {"name": name, "properties": props}
    if any(p is None for p in palette):
        raise SpongeError("palette ids are not contiguous")
    states = decode_varints(bytes(data), w * h * l)
    top = max(states)
    if top >= len(palette):
        raise SpongeError(f"palette index {top} is outside the palette of {len(palette)}")
    meta = dict(s.get("Metadata", {})) if isinstance(s.get("Metadata", {}), dict) else {}
    offset = tuple(int(v) for v in s.get("Offset", (0, 0, 0))) if "Offset" in s else (0, 0, 0)
    region = Region(name="Schematic", position=offset, raw_size=(w, h, l), size=(w, h, l), palette=palette,
                    bits=0, packing="varint", states=states)
    return Litematic(path=str(path), version=version, data_version=int(s.get("DataVersion", 0)), metadata=meta, regions=[region])


def read_sponge(path) -> Litematic:
    try:
        _, root = nbt.load_file(path)
    except nbt.NBTError as exc:
        raise SpongeError(f"not readable as gzip NBT: {exc}") from exc
    except OSError as exc:
        raise SpongeError(f"file error: {exc}") from exc
    return parse_sponge(root, str(path))


def build_sponge_root(size, palette: dict, cells, version: int = 2) -> dict:
    """A synthetic Sponge root (for tests). `palette` maps 'name[props]' -> id; `cells` is the id per cell (x fastest)."""
    w, h, l = size
    pal = {k: nbt.Int(v) for k, v in palette.items()}
    data = nbt.ByteArray(encode_varints(cells))
    if version == 3:
        return {"Schematic": {"Version": nbt.Int(3), "DataVersion": nbt.Int(3955), "Width": nbt.Short(w), "Height": nbt.Short(h),
                              "Length": nbt.Short(l), "Offset": nbt.IntArray([0, 0, 0]), "Blocks": {"Palette": pal, "Data": data}}}
    return {"Version": nbt.Int(version), "DataVersion": nbt.Int(3955), "Width": nbt.Short(w), "Height": nbt.Short(h),
            "Length": nbt.Short(l), "PaletteMax": nbt.Int(len(pal)), "Palette": pal, "BlockData": data}
