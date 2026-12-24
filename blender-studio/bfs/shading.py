"""Looks for any model: toon, flat pixel art, soft skin, rim light, glow and outline. Pure Python, tested without Blender.

A preset (data\\shaders\\*.json, schema bs.shader.v1) names one `kind`. bfs\\blender\\apply_shader.py turns it into
shader nodes (or, for the outline, a Solidify modifier) on any file. This module only validates presets, composes
them and does the small sums.

Kinds
  base look (at most one per run):  toon (2 or 3 bands), flat (unlit pixel art), soft-skin (subsurface)
  added on top (one of each):       rim (view-angle light), glow (emission)
  own option:                       outline (inverted hull)

Light units: a shader cannot know how bright a scene is, so every look that reads or emits light is written relative
to a "light reference", the scene-linear value that the render shows as white: 2 ** -exposure. The default is the
stage renderer's auto-key exposure (a white card square to the key reads 10.0, exposure -3.32 stops).
"""

import json
import math
from pathlib import Path

from . import paths

SCHEMA = "bs.shader.v1"
BASE_KINDS = ("toon", "flat", "soft-skin")
LAYER_KINDS = ("rim", "glow")          # the order they are added in
OUTLINE_KIND = "outline"
KINDS = BASE_KINDS + LAYER_KINDS + (OUTLINE_KIND,)
INTERPOLATIONS = ("Closest", "Linear", "Cubic")

STAGE_KEY_WHITE_CARD = 10.0            # stage\lights.py key_white_card_linear for the preset rig (1000 W at 3 m)
DEFAULT_EXPOSURE_EV = -math.log2(STAGE_KEY_WHITE_CARD)

COMMON_REQUIRED = ("schema", "id", "kind", "basis")
COMMON_OPTIONAL = ("purpose", "notes")
# kind -> (required keys, optional keys)
KEYS = {
    "toon": (("bands",), ()),
    "flat": (("level", "interpolation"), ()),
    "soft-skin": (("subsurface_weight", "subsurface_radius", "subsurface_scale_m"), ("roughness", "specular")),
    "rim": (("colour", "strength", "power"), ()),
    "glow": (("colour", "strength"), ()),
    "outline": (("colour", "thickness_frac"), ()),
}
RANGES = {
    "level": (0.0, 4.0), "subsurface_weight": (0.0, 1.0), "subsurface_scale_m": (0.0, 1.0), "roughness": (0.0, 1.0),
    "specular": (0.0, 1.0), "strength": (0.0, 20.0), "power": (0.1, 20.0), "thickness_frac": (0.0001, 0.1),
}


class ShaderError(ValueError):
    pass


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _in_range(preset_id, key, value, lo, hi):
    if not _number(value) or not lo <= value <= hi:
        raise ShaderError(f"{preset_id}: {key} must be a number {lo:g} to {hi:g}")


def _triple(preset_id, key, value, lo, hi):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ShaderError(f"{preset_id}: {key} must be three numbers")
    for v in value:
        _in_range(preset_id, key, v, lo, hi)


def _check_bands(preset_id, bands):
    if not isinstance(bands, list) or len(bands) not in (2, 3):
        raise ShaderError(f"{preset_id}: bands must list 2 or 3 bands")
    last = None
    for i, band in enumerate(bands):
        if not isinstance(band, dict) or set(band) != {"from", "level"}:
            raise ShaderError(f"{preset_id}: band {i} needs exactly 'from' and 'level'")
        _in_range(preset_id, f"band {i} from", band["from"], 0.0, 1.0)
        _in_range(preset_id, f"band {i} level", band["level"], 0.0, 2.0)
        if i == 0 and band["from"] != 0:
            raise ShaderError(f"{preset_id}: the first band starts at 0")
        if last is not None and not band["from"] > last["from"]:
            raise ShaderError(f"{preset_id}: each band must start above the one before it")
        if last is not None and not band["level"] > last["level"]:
            raise ShaderError(f"{preset_id}: each band must be brighter than the one before it")
        last = band


def validate(preset) -> dict:
    if not isinstance(preset, dict):
        raise ShaderError("a shader preset must be a JSON object")
    pid = preset.get("id", "?")
    for key in COMMON_REQUIRED:
        if key not in preset:
            raise ShaderError(f"{pid}: missing {key}")
    if preset["schema"] != SCHEMA:
        raise ShaderError(f"{pid}: schema must be {SCHEMA}")
    if not paths_safe_id(pid):
        raise ShaderError(f"{pid}: id must be lower-case letters, digits and dashes")
    kind = preset["kind"]
    if kind not in KINDS:
        raise ShaderError(f"{pid}: kind must be one of {', '.join(KINDS)}")
    if not isinstance(preset["basis"], str) or not preset["basis"].strip():
        raise ShaderError(f"{pid}: basis is required (house choice or the source)")
    required, optional = KEYS[kind]
    for key in required:
        if key not in preset:
            raise ShaderError(f"{pid}: a {kind} preset needs {key}")
    allowed = set(COMMON_REQUIRED) | set(COMMON_OPTIONAL) | set(required) | set(optional)
    unknown = sorted(set(preset) - allowed)
    if unknown:
        raise ShaderError(f"{pid}: unknown keys for kind {kind}: {', '.join(unknown)}")
    for key, (lo, hi) in RANGES.items():
        if key in preset:
            _in_range(pid, key, preset[key], lo, hi)
    if kind == "toon":
        _check_bands(pid, preset["bands"])
    if kind == "flat" and preset["interpolation"] not in INTERPOLATIONS:
        raise ShaderError(f"{pid}: interpolation must be one of {', '.join(INTERPOLATIONS)}")
    if kind == "soft-skin":
        _triple(pid, "subsurface_radius", preset["subsurface_radius"], 0.0, 10.0)
    if kind in ("rim", "outline"):
        _triple(pid, "colour", preset["colour"], 0.0, 1.0)
    if kind == "glow" and preset["colour"] is not None:      # null = the material's own base colour
        _triple(pid, "colour", preset["colour"], 0.0, 1.0)
    return preset


def paths_safe_id(value) -> bool:
    """A preset id is also a file name, so nothing that could leave the folder."""
    return (isinstance(value, str) and bool(value) and value[0] != "-"
            and all(c in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in value))


def shaders_dir() -> Path:
    """The shipped presets live beside the code, so a temp BFS_REPO_ROOT (tests) still finds them."""
    return paths.CODE_ROOT / "data" / "shaders"


def preset_ids(folder=None) -> list:
    return sorted(p.stem for p in Path(folder or shaders_dir()).glob("*.json"))


def load_preset(path) -> dict:
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ShaderError(f"{path.name}: not valid JSON ({exc})")
    preset = validate(data)
    if preset["id"] != path.stem:
        raise ShaderError(f"{path.name}: id {preset['id']!r} does not match the file name")
    return preset


def get(preset_id, folder=None) -> dict:
    if not paths_safe_id(preset_id):
        raise ShaderError(f"not a preset id: {preset_id!r}")
    path = Path(folder or shaders_dir()) / f"{preset_id}.json"
    if not path.is_file():
        raise ShaderError(f"no shader preset {preset_id}; have {', '.join(preset_ids(folder)) or 'none'}")
    return load_preset(path)


def parse_ids(text) -> list:
    """'toon-3band,rim-light' -> two ids. 'none' -> [] (take the look off)."""
    parts = [p.strip() for p in str(text).split(",")]
    if parts == ["none"]:
        return []
    if any(not p for p in parts) or "none" in parts:
        raise ShaderError(f"give preset ids separated by commas, or the word none: {text!r}")
    if len(set(parts)) != len(parts):
        raise ShaderError(f"a preset is named twice: {text!r}")
    return parts


def plan_look(presets) -> dict:
    """Sort chosen presets into {'base': preset or None, 'layers': [presets]}. Refuses what cannot be combined."""
    base, layers = [], {}
    for p in presets:
        kind = validate(p)["kind"]
        if kind == OUTLINE_KIND:
            raise ShaderError(f"{p['id']} is an outline: give it to --outline, not --look")
        if kind in BASE_KINDS:
            base.append(p)
        elif kind in layers:
            raise ShaderError(f"only one {kind} preset at a time: {layers[kind]['id']} and {p['id']}")
        else:
            layers[kind] = p
    if len(base) > 1:
        raise ShaderError(f"only one base look at a time: {', '.join(p['id'] for p in base)}")
    return {"base": base[0] if base else None, "layers": [layers[k] for k in LAYER_KINDS if k in layers]}


def plan_outline(preset) -> dict:
    if validate(preset)["kind"] != OUTLINE_KIND:
        raise ShaderError(f"{preset['id']} is a {preset['kind']} look: give it to --look, not --outline")
    return preset


def light_reference(exposure_ev=DEFAULT_EXPOSURE_EV) -> float:
    """The scene-linear value the render shows as 1.0 at this exposure (stops)."""
    _in_range("--exposure-ev", "value", exposure_ev, -20.0, 20.0)
    return 2.0 ** (-exposure_ev)


def ramp_stops(preset) -> list:
    """[(position, brightness)] for a constant colour ramp."""
    return [(float(b["from"]), float(b["level"])) for b in preset["bands"]]


def outline_thickness(preset, model_size_m, override_m=None) -> float:
    """Line width in world metres: an explicit number, else the preset's fraction of the model's largest dimension."""
    if override_m is not None:
        _in_range("--thickness", "value", override_m, 1e-6, 1000.0)
        return float(override_m)
    if not _number(model_size_m) or model_size_m <= 0:
        raise ShaderError("the chosen objects have no size, so give --thickness in metres")
    return float(preset["thickness_frac"]) * float(model_size_m)
