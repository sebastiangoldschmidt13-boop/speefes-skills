"""Bone chains for any rig: fingers, toes, tails, tentacles, ropes. Pure Python maths, tested without Blender.

A chain spec (data/chains/*.json, schema bs.chain.v1) hangs chains off a parent bone. Everything is measured in the
parent bone's own length L, so one spec fits any size:

    {"schema": "bs.chain.v1", "id": "...", "parents": ["hand.L", "hand.R"], "chains": [
        {"name": "index", "start_along": 1.0,      # 0 = the parent's head, 1 = its tip
         "across": -0.3,                            # offset along the across axis, in L
         "side": 0.0,                               # offset along the side axis, in L
         "splay_deg": 0,                            # turn away from the parent's direction, toward the across axis
         "segments": [0.35, 0.25, 0.2],             # segment lengths in L
         "width": 0.28}]}                           # box width in L (for optional geometry)

The across axis is world +Y made square to the parent (the hand's depth on our rigs); the side axis is square to both.
On the right side (a parent ending in .R) the side axis is mirrored, so the two sides match.
Bones are named <name>.<nn>.<L|R> (or <name>.<nn> for a parent without a side).
"""

import json
import math
from pathlib import Path

SCHEMA = "bs.chain.v1"
ACROSS_WORLD = (0.0, 1.0, 0.0)
MAX_SEGMENTS = 20


class ChainError(ValueError):
    pass


def _add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _mul(a, k):
    return tuple(x * k for x in a)


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(a):
    n = math.sqrt(_dot(a, a))
    if n < 1e-12:
        raise ChainError("a zero-length direction")
    return _mul(a, 1.0 / n)


def validate(spec) -> dict:
    if not isinstance(spec, dict) or spec.get("schema") != SCHEMA:
        raise ChainError(f"schema must be {SCHEMA}")
    if not spec.get("parents") or not spec.get("chains"):
        raise ChainError(f"{spec.get('id', '?')}: needs parents and chains")
    names = set()
    for c in spec["chains"]:
        name = c.get("name", "")
        if not name or "." in name or name in names:
            raise ChainError(f"{spec['id']}: chain names must be unique and have no dot: {name!r}")
        names.add(name)
        segs = c.get("segments")
        if not isinstance(segs, list) or not 1 <= len(segs) <= MAX_SEGMENTS or not all(0 < s <= 3 for s in segs):
            raise ChainError(f"{spec['id']}: {name}: segments must be 1 to {MAX_SEGMENTS} lengths in 0 to 3 L")
        if not -0.5 <= c.get("start_along", 1.0) <= 1.5:
            raise ChainError(f"{spec['id']}: {name}: start_along must be -0.5 to 1.5")
        if not 0 < c.get("width", 0.25) <= 2:
            raise ChainError(f"{spec['id']}: {name}: width must be above 0 and at most 2")
    return spec


def load_spec(path) -> dict:
    return validate(json.loads(Path(path).read_text(encoding="utf-8")))


def axes(head, tail, side_sign=1.0):
    """(along, across, side) unit vectors for a parent bone from head to tail."""
    along = _unit(_sub(tail, head))
    ref = ACROSS_WORLD
    if abs(_dot(along, ref)) > 0.9:
        ref = (1.0, 0.0, 0.0)
    across = _unit(_sub(ref, _mul(along, _dot(ref, along))))
    side = _mul(_unit(_cross(along, across)), side_sign)
    return along, across, side


def side_of(parent) -> str:
    return parent[-1] if parent.endswith((".L", ".R")) else ""


def bone_name(chain, index, parent) -> str:
    suffix = side_of(parent)
    return f"{chain}.{index:02d}.{suffix}" if suffix else f"{chain}.{index:02d}"


def plan(spec, parent, head, tail) -> list:
    """Bones to add under `parent`: [{"name", "parent", "head", "tail", "width_m"}], parents before children."""
    validate(spec)
    length = math.sqrt(_dot(_sub(tail, head), _sub(tail, head)))
    if length <= 0:
        raise ChainError(f"parent {parent} has no length")
    sign = -1.0 if side_of(parent) == "R" else 1.0
    along, across, side = axes(head, tail, sign)
    out = []
    for c in spec["chains"]:
        start = _add(head, _mul(along, c.get("start_along", 1.0) * length))
        start = _add(start, _mul(across, c.get("across", 0.0) * length))
        start = _add(start, _mul(side, c.get("side", 0.0) * length))
        splay = math.radians(c.get("splay_deg", 0.0))
        direction = _unit(_add(_mul(along, math.cos(splay)), _mul(across, math.sin(splay))))
        point, up = start, parent
        for i, seg in enumerate(c["segments"], start=1):
            end = _add(point, _mul(direction, seg * length))
            name = bone_name(c["name"], i, parent)
            out.append({"name": name, "parent": up, "head": [round(v, 6) for v in point],
                        "tail": [round(v, 6) for v in end], "width_m": round(c.get("width", 0.25) * length, 6)})
            point, up = end, name
    return out
