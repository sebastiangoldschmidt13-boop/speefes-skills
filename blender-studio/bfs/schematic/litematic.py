"""A pure-Python reader for Litematica `.litematic` files (gzip, then NBT). Standard library only.

File layout (Litematica):
    root {Version, MinecraftDataVersion, Metadata{...TotalBlocks, TotalVolume, RegionCount, EnclosingSize...},
          Regions{ <name>: {Position{x,y,z}, Size{x,y,z}, BlockStatePalette[{Name, Properties?}], BlockStates long[]...} } }

Bit packing rule (Litematica's LitematicaBitArray), and the one this reader uses first:
    bits per entry = max(2, ceil(log2(palette size)))
    entries are packed back to back as one little-endian bit stream across the long array, so an entry MAY SPAN two longs
    (this is NOT the Minecraft 1.16+ chunk rule, where an entry never crosses a long).
    entry i occupies stream bits [i*bits, (i+1)*bits); stream bit 0 is the least significant bit of long 0.
    index of the block at (x, y, z) in a region of size (sx, sy, sz) = x + z*sx + y*sx*sz   (x fastest, then z, then y).
    Region sizes may be negative in the file (Litematica stores the corner it was drawn from); the reader uses the
    absolute value and block coordinates are always local, 0 <= x < |sx| and so on.

The long-array length is checked first: it must equal ceil(volume*bits/64) for the spanning rule. If instead it equals the
non-spanning count the region is read that way and `Region.packing` says "nonspanning". If it matches neither, the file is
refused (LitematicError) and nothing is guessed. The length alone does NOT always tell the rules apart: the two counts are
equal when bits divides 64 and for some small regions, and then the reader takes the spanning rule (Litematica's own). In
that case the real evidence is that every palette index read is checked against the palette size, and (in the catalogue)
that the block count equals the file's stored Metadata.TotalBlocks.

Air is minecraft:air, minecraft:cave_air and minecraft:void_air.
"""

import math
from array import array
from collections import Counter
from dataclasses import dataclass, field

from . import nbt

AIR_NAMES = frozenset({"minecraft:air", "minecraft:cave_air", "minecraft:void_air"})
SUPPORTED_VERSIONS = (5, 6, 7)       # Litematica schematic versions whose BlockStates layout is the one described above


class LitematicError(Exception):
    """The file cannot be read. The message is the reason recorded in the catalogue."""


def bits_for_palette(palette_size: int) -> int:
    """max(2, ceil(log2(palette size)))."""
    if palette_size < 1:
        raise LitematicError("empty block palette")
    return max(2, (palette_size - 1).bit_length())


def spanning_length(count: int, bits: int) -> int:
    return (count * bits + 63) // 64


def nonspanning_length(count: int, bits: int) -> int:
    per_long = 64 // bits
    return (count + per_long - 1) // per_long


def unpack_bits(longs, bits: int, count: int, spanning: bool = True) -> array:
    """Decode `count` entries of `bits` bits from a long array into array('I')."""
    mask = (1 << bits) - 1
    out = array("I")
    m64 = (1 << 64) - 1
    if spanning:
        acc, nacc = 0, 0
        for v in longs:
            acc |= (v & m64) << nacc
            nacc += 64
            while nacc >= bits and len(out) < count:
                out.append(acc & mask)
                acc >>= bits
                nacc -= bits
            if len(out) >= count:
                break
    else:
        per_long = 64 // bits
        for v in longs:
            v &= m64
            for _ in range(per_long):
                if len(out) >= count:
                    break
                out.append(v & mask)
                v >>= bits
            if len(out) >= count:
                break
    if len(out) != count:
        raise LitematicError(f"decoded {len(out)} entries, expected {count}")
    return out


def pack_bits(values, bits: int, spanning: bool = True) -> list:
    """The inverse of unpack_bits. Returns a list of signed 64-bit ints (NBT longs)."""
    longs = []
    m64 = (1 << 64) - 1
    mask = (1 << bits) - 1

    def signed(n):
        n &= m64
        return n - (1 << 64) if n >= 1 << 63 else n

    if spanning:
        acc, nacc = 0, 0
        for v in values:
            if v < 0 or v > mask:
                raise ValueError(f"value {v} does not fit in {bits} bits")
            acc |= v << nacc
            nacc += bits
            while nacc >= 64:
                longs.append(signed(acc))
                acc >>= 64
                nacc -= 64
        if nacc:
            longs.append(signed(acc))
    else:
        per_long = 64 // bits
        chunk = []
        for v in values:
            if v < 0 or v > mask:
                raise ValueError(f"value {v} does not fit in {bits} bits")
            chunk.append(v)
            if len(chunk) == per_long:
                longs.append(signed(sum(c << (i * bits) for i, c in enumerate(chunk))))
                chunk = []
        if chunk:
            longs.append(signed(sum(c << (i * bits) for i, c in enumerate(chunk))))
    return longs


@dataclass
class Region:
    name: str
    position: tuple
    raw_size: tuple                  # as stored (may be negative)
    size: tuple                      # absolute
    palette: list                    # [{"name": str, "properties": dict}]
    bits: int
    packing: str                     # "spanning" (Litematica) or "nonspanning"
    states: array = field(repr=False, default=None)   # palette index per cell, x fastest then z then y

    @property
    def volume(self) -> int:
        return self.size[0] * self.size[1] * self.size[2]

    def air_indices(self) -> set:
        return {i for i, p in enumerate(self.palette) if p["name"] in AIR_NAMES}

    def counts_by_palette(self) -> Counter:
        return Counter(self.states)

    def non_air_count(self) -> int:
        air = self.air_indices()
        return sum(n for i, n in self.counts_by_palette().items() if i not in air)

    def name_counts(self) -> Counter:
        """Non-air block counts by block name (properties ignored)."""
        air = self.air_indices()
        c = Counter()
        for i, n in self.counts_by_palette().items():
            if i not in air:
                c[self.palette[i]["name"]] += n
        return c

    def iter_blocks(self):
        """Yield (x, y, z, block_name) for every non-air cell, in storage order. Local coordinates."""
        air = self.air_indices()
        sx, sy, sz = self.size
        layer = sx * sz
        states = self.states
        palette = self.palette
        for idx in range(len(states)):
            p = states[idx]
            if p in air:
                continue
            y, rem = divmod(idx, layer)
            z, x = divmod(rem, sx)
            yield x, y, z, palette[p]["name"]

    def block_at(self, x: int, y: int, z: int) -> dict:
        sx, sy, sz = self.size
        return self.palette[self.states[x + z * sx + y * sx * sz]]


@dataclass
class Litematic:
    path: str
    version: int
    data_version: int
    metadata: dict
    regions: list

    def non_air_total(self) -> int:
        return sum(r.non_air_count() for r in self.regions)

    def name_counts(self) -> Counter:
        c = Counter()
        for r in self.regions:
            c.update(r.name_counts())
        return c


def _xyz(tag, what: str) -> tuple:
    try:
        return int(tag["x"]), int(tag["y"]), int(tag["z"])
    except (KeyError, TypeError, ValueError) as exc:
        raise LitematicError(f"region {what} is not an x/y/z compound") from exc


def parse_region(name: str, tag: dict) -> Region:
    for key in ("Size", "BlockStatePalette", "BlockStates"):
        if key not in tag:
            raise LitematicError(f"region '{name}' has no {key}")
    pos = _xyz(tag.get("Position", {"x": 0, "y": 0, "z": 0}), "Position")
    raw = _xyz(tag["Size"], "Size")
    size = tuple(abs(v) for v in raw)
    volume = size[0] * size[1] * size[2]
    if volume == 0:
        raise LitematicError(f"region '{name}' has size 0")
    palette = []
    for ent in tag["BlockStatePalette"]:
        if "Name" not in ent:
            raise LitematicError(f"region '{name}' has a palette entry with no Name")
        palette.append({"name": str(ent["Name"]), "properties": {str(k): str(v) for k, v in ent.get("Properties", {}).items()}})
    bits = bits_for_palette(len(palette))
    longs = tag["BlockStates"]
    if not isinstance(longs, nbt.LongArray):
        raise LitematicError(f"region '{name}' BlockStates is not a long array")
    n = len(longs)
    if n == spanning_length(volume, bits):
        packing, spanning = "spanning", True
    elif n == nonspanning_length(volume, bits):
        packing, spanning = "nonspanning", False
    else:
        raise LitematicError(
            f"region '{name}': BlockStates has {n} longs; volume {volume} at {bits} bits needs {spanning_length(volume, bits)} "
            f"(spanning) or {nonspanning_length(volume, bits)} (non-spanning)")
    states = unpack_bits(longs, bits, volume, spanning)
    top = max(states) if len(states) else 0
    if top >= len(palette):
        raise LitematicError(f"region '{name}': palette index {top} is outside the palette of {len(palette)}")
    return Region(name=name, position=pos, raw_size=raw, size=size, palette=palette, bits=bits, packing=packing, states=states)


def read_litematic(path) -> Litematic:
    """Read a .litematic file. Raises LitematicError (with the reason) when it cannot be read."""
    try:
        _, root = nbt.load_file(path)
    except nbt.NBTError as exc:
        raise LitematicError(f"not readable as gzip NBT: {exc}") from exc
    except OSError as exc:
        raise LitematicError(f"file error: {exc}") from exc
    if "Regions" not in root or "Version" not in root:
        raise LitematicError(f"not a litematic file (root keys: {sorted(root)[:8]})")
    version = int(root["Version"])
    if version not in SUPPORTED_VERSIONS:
        raise LitematicError(f"litematic Version {version} is not one this reader has been checked against {SUPPORTED_VERSIONS}")
    regions = [parse_region(str(n), t) for n, t in root["Regions"].items()]
    return Litematic(path=str(path), version=version, data_version=int(root.get("MinecraftDataVersion", 0)),
                     metadata=dict(root.get("Metadata", {})), regions=regions)


# ----------------------------------------------------------------------------- writer (for tests)

def build_litematic_root(regions: list, name: str = "synthetic", version: int = 6) -> dict:
    """Build the NBT root for a synthetic litematic. `regions` is a list of dicts:
        {"name": str, "size": (sx, sy, sz), "palette": [{"Name": str, "Properties": {..}?}, ...],
         "cells": [palette index per cell, x fastest then z then y], "position": (x, y, z)?}
    Uses the Litematica spanning rule."""
    out_regions = {}
    total = 0
    for r in regions:
        sx, sy, sz = r["size"]
        palette = r["palette"]
        bits = bits_for_palette(len(palette))
        cells = list(r["cells"])
        if len(cells) != abs(sx) * abs(sy) * abs(sz):
            raise ValueError("cells length does not match size")
        air = {i for i, p in enumerate(palette) if p["Name"] in AIR_NAMES}
        total += sum(1 for c in cells if c not in air)
        px, py, pz = r.get("position", (0, 0, 0))
        out_regions[r["name"]] = {
            "Position": {"x": nbt.Int(px), "y": nbt.Int(py), "z": nbt.Int(pz)},
            "Size": {"x": nbt.Int(sx), "y": nbt.Int(sy), "z": nbt.Int(sz)},
            "BlockStatePalette": nbt.TypedList(
                [({"Name": p["Name"], **({"Properties": dict(p["Properties"])} if p.get("Properties") else {})}) for p in palette],
                nbt.TAG_COMPOUND),
            "BlockStates": nbt.LongArray(pack_bits(cells, bits, True)),
            "TileEntities": nbt.TypedList([], nbt.TAG_COMPOUND),
            "Entities": nbt.TypedList([], nbt.TAG_COMPOUND),
        }
    return {
        "MinecraftDataVersion": nbt.Int(3955),
        "Version": nbt.Int(version),
        "Metadata": {"Name": name, "RegionCount": nbt.Int(len(regions)), "TotalBlocks": nbt.Int(total)},
        "Regions": out_regions,
    }


def write_litematic(path, regions: list, name: str = "synthetic", version: int = 6):
    """Write a synthetic .litematic (gzip NBT). Refuses to overwrite."""
    nbt.dump_file(path, "", build_litematic_root(regions, name, version), gz=True)
