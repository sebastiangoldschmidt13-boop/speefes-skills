"""Map the data/physics presets (bs.physics.v1, the cloth and hair blocks) to Blender 5.2 setting names. Pure Python.

The bake tool (bfs/blender/bake_physics.py) reads the plan this module makes and writes it onto Blender's ClothSettings
(object cloth modifier, or a hair particle system's own cloth block), its collision settings, or the particle settings.
Only the names below are written. Anything else in a preset is reported as a note, never silently dropped.

A cloth preset and a hair preset share the same keys. hair_length_m is a hair-only value: for cloth it is noted and not
applied.
"""

import json
from pathlib import Path

SCHEMA = "bs.physics.v1"
# preset key -> (target, Blender attribute). target is "cloth" (ClothSettings), "collision" (CollisionSettings) or
# "particle" (ParticleSettings). The attribute names were checked against Blender 5.2.2 headless (see the bake test).
MAP = {
    "quality_steps": ("cloth", "quality"),
    "mass_kg_per_vertex": ("cloth", "mass"),
    "mass": ("cloth", "mass"),
    "tension_stiffness": ("cloth", "tension_stiffness"),
    "compression_stiffness": ("cloth", "compression_stiffness"),
    "shear_stiffness": ("cloth", "shear_stiffness"),
    "bending_stiffness": ("cloth", "bending_stiffness"),
    "tension_damping": ("cloth", "tension_damping"),
    "compression_damping": ("cloth", "compression_damping"),
    "shear_damping": ("cloth", "shear_damping"),
    "bending_damping": ("cloth", "bending_damping"),
    "air_damping": ("cloth", "air_damping"),
    "pin_stiffness": ("cloth", "pin_stiffness"),
    "internal_friction": ("cloth", "internal_friction"),
    "collider_friction": ("collision", "friction"),
    "self_friction": ("collision", "self_friction"),
    "collision_distance_m": ("collision", "distance_min"),
    "hair_length_m": ("particle", "hair_length"),
}
HAIR_ONLY = ("hair_length_m",)
KINDS = ("cloth", "hair")


class BakeError(ValueError):
    pass


def load_preset(path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA:
        raise BakeError(f"{path}: schema must be {SCHEMA}")
    block = data.get("cloth")
    if not isinstance(block, dict) or not block:
        raise BakeError(f"{data.get('id', path)}: no cloth block (rigid presets are not baked by this tool)")
    return data


def plan(preset, kind) -> dict:
    """{"cloth": {attr: value}, "collision": {attr: value}, "particle": {attr: value}, "notes": [str]} for a preset.

    kind is "cloth" (an object's cloth modifier) or "hair" (a hair particle system's own cloth block)."""
    if kind not in KINDS:
        raise BakeError(f"kind must be one of {', '.join(KINDS)}")
    out = {"cloth": {}, "collision": {}, "particle": {}, "notes": []}
    for key, value in preset["cloth"].items():
        if key not in MAP:
            out["notes"].append(f"{key}: no Blender setting for it; not applied")
            continue
        target, attr = MAP[key]
        if key in HAIR_ONLY and kind == "cloth":
            out["notes"].append(f"{key}: a hair value; not applied to cloth")
            continue
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            out["notes"].append(f"{key}: not a number; not applied")
            continue
        number = int(value) if attr == "quality" else float(value)
        out[target][attr] = number
    if preset.get("gravity_mps2") is not None:
        out["notes"].append("gravity comes from the scene (Blender's gravity), not from the preset")
    return out
