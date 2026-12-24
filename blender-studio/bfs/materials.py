"""Reflection and surface presets for any material (Principled BSDF). Pure Python, tested without Blender.

A preset (data/materials/*.json, schema bs.material.v1) sets a few Principled inputs. The names of those inputs differ
between Blender versions, so each preset key lists the names to try, in order; the apply script writes the first one the
running Blender has and reports the rest as missing.
"""

import json
from pathlib import Path

SCHEMA = "bs.material.v1"
# preset key -> Principled BSDF input names to try, in order (Blender 4 and 5 names)
INPUT_NAMES = {
    "roughness": ["Roughness"],
    "metallic": ["Metallic"],
    "specular": ["Specular IOR Level", "Specular"],
    "coat": ["Coat Weight"],
    "transmission": ["Transmission Weight"],
    "ior": ["IOR"],
}
RANGES = {"roughness": (0.0, 1.0), "metallic": (0.0, 1.0), "specular": (0.0, 1.0), "coat": (0.0, 1.0),
          "transmission": (0.0, 1.0), "ior": (1.0, 3.0)}
REQUIRED = ("schema", "id", "roughness", "metallic")


class MaterialError(ValueError):
    pass


def validate(preset) -> dict:
    if not isinstance(preset, dict):
        raise MaterialError("a material preset must be a JSON object")
    for key in REQUIRED:
        if key not in preset:
            raise MaterialError(f"{preset.get('id', '?')}: missing {key}")
    if preset["schema"] != SCHEMA:
        raise MaterialError(f"{preset['id']}: schema must be {SCHEMA}")
    for key, (lo, hi) in RANGES.items():
        if key in preset and not lo <= float(preset[key]) <= hi:
            raise MaterialError(f"{preset['id']}: {key} must be {lo:g} to {hi:g}")
    return preset


def load_preset(path) -> dict:
    return validate(json.loads(Path(path).read_text(encoding="utf-8")))


def values(preset) -> dict:
    """The preset's own keys that are Principled inputs (not the notes), as {preset key: value}."""
    return {k: float(preset[k]) for k in INPUT_NAMES if k in preset}
