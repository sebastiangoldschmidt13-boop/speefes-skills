"""Bone names of other rigs: find the bone map that fits a rig and turn a clip plan into that rig's names. Pure Python.

A bone map (data/proportions/bone-maps, schema bs.bonemap.v1) says which of the rig's bones stands for each of our
standard bones. `merge` names rig bones that must take more than one standard bone (a rig with one torso part takes
both the spine and the chest turns): the rotations and offsets of the listed bones are added frame by frame, which is
close for the small turns the clips use.
"""

from pathlib import Path

from . import proportions

FOLDER = Path(__file__).resolve().parents[1] / "data" / "proportions" / "bone-maps"


def available(folder=None) -> dict:
    """{map id: map data} for every bone map on disk."""
    return {p.stem: proportions.load_bone_map(p) for p in sorted(Path(folder or FOLDER).glob("*.json"))}


def detect(bones, folder=None):
    """(map id, map) for a rig that names its bones its own way; ("standard", None) when it has ours; (None, None)
    when nothing fits. A map with `detect` bones fits a rig that has all of them (checked first: a Rigify rig also has
    a bone called head). Otherwise a rig fits a map when it has the map's head and hips bones."""
    bones = set(bones)
    maps = available(folder)
    for ident, data in maps.items():
        if data.get("detect") and set(data["detect"]) <= bones:
            return ident, data
    if {"head", "hips"} <= bones:
        return "standard", None
    for ident, data in maps.items():
        table = data["map"]
        if table.get("head") != "head" and table.get("head") in bones and table.get("hips") in bones:
            return ident, data
    return None, None


def own(data, name):
    """The rig's name for one of our standard bones (unchanged when the map has none)."""
    return data["map"].get(name, name) if data else name


def sources(data) -> dict:
    """{rig bone: [standard bones whose keys it takes]}."""
    out = {}
    for standard, rig in data["map"].items():
        out.setdefault(rig, []).append(standard)
    for rig, extra in data.get("merge", {}).items():
        for standard in extra:
            if standard not in out.setdefault(rig, []):
                out[rig].append(standard)
    return out


def _at(keys, frame):
    """Linear value of sorted (frame, triple) keys at a frame; held at the ends."""
    if frame <= keys[0][0]:
        return keys[0][1]
    for (f0, v0), (f1, v1) in zip(keys, keys[1:]):
        if f0 <= frame <= f1:
            t = 0.0 if f1 == f0 else (frame - f0) / (f1 - f0)
            return tuple(a + (b - a) * t for a, b in zip(v0, v1))
    return keys[-1][1]


def add_keys(tracks):
    """One (frame, triple) track that is the sum of several, keyed wherever any of them is."""
    tracks = [sorted(t) for t in tracks if t]
    if not tracks:
        return []
    frames = sorted({f for t in tracks for f, _ in t})
    return [(f, tuple(sum(v) for v in zip(*(_at(t, f) for t in tracks)))) for f in frames]


def translate(plan, data) -> dict:
    """A clip plan ({bone: {"rot": [...], "loc": [...]}}) in the rig's own names. Bones the map does not know keep
    their name (face bones such as brow.L are the same on every rig). Keys already under the rig's name are added
    too, so translating twice changes nothing."""
    if not data:
        return plan
    out, used = {}, set()
    for rig, standards in sources(data).items():
        names = [s for s in standards if s in plan] + ([rig] if rig in plan and rig not in standards else [])
        entry = {}
        for kind in ("rot", "loc"):
            tracks = [plan[s][kind] for s in names if plan[s].get(kind)]
            if tracks:
                entry[kind] = add_keys(tracks)
        used.update(names)
        if entry:
            out[rig] = entry
    for name, entry in plan.items():
        if name not in used and name not in out:
            out[name] = entry
    return out
