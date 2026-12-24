"""World building: Minecraft-style block worlds as plain data. Standard library only, no bpy.

A preset (schema bs.world.v1, data\\worlds\\<id>.json) becomes a plan: block terrain, scattered props and the zones
that stay empty. bfs\\blender\\build_world.py turns the plan into a .blend. Everything here is seeded: the same preset
and seed give the same world.

Conventions (the stage's own): metres, Z up, 1 block = 1 m unless `block_m` says otherwise. The character stands at the
origin facing -Y, the camera stands on the -Y side and looks along +Y.

The empty part of a world ("clear zones"):
  * a disc around the origin where the character stands,
  * walk lanes (a segment with a half width) where the character walks,
  * one ground corridor per planned camera, from the character's plane out to the camera and a bit behind it.
No prop geometry enters a clear zone (each prop is tested as a circle around its farthest vertex), and every terrain
column that touches one has level 0, so its top is at z = 0.

Terrain never goes below z = 0: the stage always adds its own 40 x 40 m ground plane at z = 0, which would cover any
valley. For the same reason a stage shot lifts the world by STAGE_LIFT_M (see `make_stage_shot`).

Command line:
    python -m bfs.world list
    python -m bfs.world check
    python -m bfs.world plan  --preset <id|file> [--seed N]
    python -m bfs.world shot  --base <shot.json> --report <world report.json> --out <projects\\...json> [--shot-size WS]
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import random
import re
import sys
from pathlib import Path

from . import saveguard

SCHEMA = "bs.world.v1"
PLAN_SCHEMA = "bs.world-plan.v1"
REPORT_SCHEMA = "bs.world-report.v1"
CODE_ROOT = Path(__file__).resolve().parents[1]
PRESET_DIR = CODE_ROOT / "data" / "worlds"

STAGE_LIFT_M = 0.01          # the world sits this far above the stage's own ground plane, so the two do not z-fight
MAX_EXTENT_M = 192.0         # the stage camera clips at 200 m
MAX_COLUMNS = 60000
SNOW_LAYER = 0.22            # thickness of the snow lying on a covered block, in blocks
DEFAULT_MAX_TRIANGLES = 250000
SUN_MODES = ("off", "object", "instanced")
SLUG_RE = re.compile(r"^[a-z0-9-]+$")


class WorldError(ValueError):
    """A preset, a placement or a request that this module refuses. The message says why."""


# our own colours, sRGB 0..1. A preset's "palette" replaces entries by name.
DEFAULT_PALETTE = {
    "grass": {"colours": [[0.42, 0.65, 0.27], [0.40, 0.625, 0.255], [0.445, 0.675, 0.285]]},
    "dirt": {"colours": [[0.50, 0.36, 0.23], [0.45, 0.32, 0.20], [0.54, 0.39, 0.25]]},
    "stone": {"colours": [[0.56, 0.54, 0.51], [0.51, 0.49, 0.46], [0.61, 0.58, 0.55]]},
    "sand": {"colours": [[0.88, 0.78, 0.52], [0.865, 0.76, 0.50], [0.895, 0.80, 0.545]]},
    "sandstone": {"colours": [[0.78, 0.62, 0.40], [0.72, 0.56, 0.36]]},
    "snow": {"colours": [[0.91, 0.935, 0.97], [0.89, 0.92, 0.96], [0.93, 0.95, 0.98]]},
    "gravel": {"colours": [[0.55, 0.50, 0.45], [0.49, 0.45, 0.41]]},
    "log": {"colours": [[0.38, 0.26, 0.14], [0.33, 0.22, 0.12]]},
    "birch-log": {"colours": [[0.92, 0.87, 0.74], [0.86, 0.81, 0.69]]},
    "birch-mark": {"colours": [[0.30, 0.25, 0.19]]},
    "leaves": {"colours": [[0.23, 0.48, 0.17], [0.20, 0.42, 0.14], [0.28, 0.54, 0.20]]},
    "birch-leaves": {"colours": [[0.45, 0.62, 0.24], [0.52, 0.67, 0.28]]},
    "pine-leaves": {"colours": [[0.13, 0.33, 0.22], [0.11, 0.28, 0.19], [0.16, 0.38, 0.25]]},
    "rock": {"colours": [[0.58, 0.53, 0.46], [0.65, 0.60, 0.52], [0.51, 0.47, 0.41]]},
    "crate-wood": {"colours": [[0.72, 0.52, 0.27], [0.66, 0.47, 0.24]]},
    "crate-trim": {"colours": [[0.40, 0.27, 0.13]]},
    "tuft": {"colours": [[0.35, 0.60, 0.20], [0.46, 0.70, 0.26]]},
    "dry-grass": {"colours": [[0.74, 0.62, 0.30], [0.66, 0.54, 0.26]]},
    "dead-wood": {"colours": [[0.42, 0.31, 0.18], [0.35, 0.26, 0.15]]},
    "cactus": {"colours": [[0.22, 0.50, 0.24], [0.19, 0.44, 0.21]]},
    "stem": {"colours": [[0.25, 0.48, 0.15]]},
    "petal": {"colours": [[0.90, 0.20, 0.18], [0.96, 0.82, 0.22], [0.93, 0.93, 0.95], [0.55, 0.40, 0.85]]},
    "mushroom-cap": {"colours": [[0.78, 0.22, 0.16], [0.66, 0.44, 0.28]]},
    "mushroom-stem": {"colours": [[0.87, 0.82, 0.70]]},
    "flame": {"colours": [[1.00, 0.45, 0.06], [1.00, 0.70, 0.12]], "emission": 14.0},
    "ember": {"colours": [[0.90, 0.22, 0.04]], "emission": 6.0},
}


# ---------------------------------------------------------------------------------------------- small maths


def srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def linear_rgb(colour):
    return [round(srgb_to_linear(float(c)), 6) for c in colour]


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge1 == edge0:
        return 1.0 if x >= edge1 else 0.0
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def hash01(seed: int, x: int, y: int, salt: int = 0) -> float:
    """A repeatable pseudo-random number in [0, 1) for one lattice point (no Python hash(), so it never varies)."""
    h = (x * 374761393 + y * 668265263 + seed * 2246822519 + salt * 3266489917) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    h = ((h ^ (h >> 15)) * 2654435761) & 0xFFFFFFFF
    h ^= h >> 16
    return h / 4294967296.0


def value_noise(seed: int, x: float, y: float, salt: int = 0) -> float:
    ix, iy = math.floor(x), math.floor(y)
    fx, fy = x - ix, y - iy
    sx, sy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    a = hash01(seed, ix, iy, salt)
    b = hash01(seed, ix + 1, iy, salt)
    c = hash01(seed, ix, iy + 1, salt)
    d = hash01(seed, ix + 1, iy + 1, salt)
    return (a + (b - a) * sx) * (1 - sy) + (c + (d - c) * sx) * sy


def fbm(seed: int, x: float, y: float, octaves: int, salt: int = 0) -> float:
    total, amp, norm, freq = 0.0, 1.0, 0.0, 1.0
    for o in range(octaves):
        total += amp * value_noise(seed, x * freq, y * freq, salt + o * 101)
        norm += amp
        amp *= 0.5
        freq *= 2.0
    return total / norm


# ---------------------------------------------------------------------------------------------- zones (2D)
# A zone is {"kind": "disc", "c", "r"}, {"kind": "capsule", "a", "b", "r"} or {"kind": "polygon", "points"}.


def segment_distance(px, py, ax, ay, bx, by) -> float:
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length2))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def point_in_polygon(px, py, points) -> bool:
    inside = False
    n = len(points)
    for i in range(n):
        ax, ay = points[i]
        bx, by = points[(i + 1) % n]
        if (ay > py) != (by > py) and px < ax + (py - ay) * (bx - ax) / (by - ay):
            inside = not inside
    return inside


def zone_distance(zone, x: float, y: float) -> float:
    """Distance from a point to a zone; 0 inside it."""
    kind = zone["kind"]
    if kind == "disc":
        return max(0.0, math.hypot(x - zone["c"][0], y - zone["c"][1]) - zone["r"])
    if kind == "capsule":
        return max(0.0, segment_distance(x, y, *zone["a"], *zone["b"]) - zone["r"])
    if kind == "polygon":
        pts = zone["points"]
        if point_in_polygon(x, y, pts):
            return 0.0
        return min(segment_distance(x, y, *pts[i], *pts[(i + 1) % len(pts)]) for i in range(len(pts)))
    raise WorldError(f"unknown zone kind {kind}")


def clear_distance(zones, x: float, y: float) -> float:
    return min((zone_distance(z, x, y) for z in zones), default=math.inf)


def _segments_cross(a, b, c, d) -> bool:
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0


def zone_overlaps_polygon(zone, points) -> bool:
    """True when a zone and a polygon share ground."""
    poly = {"kind": "polygon", "points": points}
    edges = [(points[i], points[(i + 1) % len(points)]) for i in range(len(points))]
    if zone["kind"] == "disc":
        return zone_distance(poly, *zone["c"]) < zone["r"]
    if zone["kind"] == "capsule":
        a, b, r = zone["a"], zone["b"], zone["r"]
        if zone_distance(poly, *a) < r or zone_distance(poly, *b) < r:
            return True
        if any(_segments_cross(a, b, c, d) for c, d in edges):
            return True
        return any(segment_distance(*p, *a, *b) < r for p in points)
    other = zone["points"]
    other_edges = [(other[i], other[(i + 1) % len(other)]) for i in range(len(other))]
    if any(_segments_cross(a, b, c, d) for a, b in edges for c, d in other_edges):
        return True
    return any(point_in_polygon(*p, other) for p in points) or any(point_in_polygon(*p, points) for p in other)


def camera_corridor(camera: dict) -> dict:
    """The ground between the character and one camera, as a trapezoid. Azimuth is the stage's: 0 = the -Y side,
    positive toward +X. It starts at the character's plane (square to the view) and ends `behind_m` past the camera."""
    a = math.radians(float(camera.get("azimuth_deg", 0.0)))
    length = float(camera["distance_m"]) + float(camera.get("behind_m", 3.0))
    hs = float(camera.get("half_width_subject_m", 7.0))
    hc = float(camera.get("half_width_camera_m", 3.0))
    ux, uy = math.sin(a), -math.cos(a)      # toward the camera
    vx, vy = math.cos(a), math.sin(a)       # sideways
    points = [(-hs * vx, -hs * vy), (hs * vx, hs * vy),
              (length * ux + hc * vx, length * uy + hc * vy), (length * ux - hc * vx, length * uy - hc * vy)]
    return {"kind": "polygon", "name": f"camera-{camera.get('azimuth_deg', 0):g}", "points": points}


def clear_zones(preset: dict) -> list:
    spec = preset["clear"]
    zones = [{"kind": "disc", "name": "stand", "c": (0.0, 0.0), "r": float(spec["stand_radius_m"])}]
    for i, lane in enumerate(spec["walk"]):
        zones.append({"kind": "capsule", "name": f"walk-{i}", "a": tuple(lane["from"]), "b": tuple(lane["to"]),
                      "r": float(lane["half_width_m"])})
    zones.extend(camera_corridor(c) for c in spec["cameras"])
    return zones


def footprint_polygon(lo, hi, position, scale: float, rotation_z_deg: float, margin: float = 0.5) -> list:
    """Ground rectangle of a set piece: its own bounds (lo, hi), grown by `margin`, then scaled, turned and moved."""
    c, s = math.cos(math.radians(rotation_z_deg)), math.sin(math.radians(rotation_z_deg))
    x0, y0 = lo[0] * scale - margin, lo[1] * scale - margin
    x1, y1 = hi[0] * scale + margin, hi[1] * scale + margin
    return [(position[0] + c * x - s * y, position[1] + s * x + c * y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]


# ---------------------------------------------------------------------------------------------- presets

_DEFAULTS = {
    "description": "",
    "seed": 1,
    "block_m": 1.0,
    "extent_m": {"x": [-56, 56], "y": [-48, 72]},
    "max_triangles": DEFAULT_MAX_TRIANGLES,
    "terrain": {
        "hill_height_blocks": 3, "feature_size_m": 22.0, "octaves": 3, "threshold": 0.35,
        "flat_radius_m": 8.0, "blend_m": 10.0,
        "rim": {"height_blocks": 6, "width_m": 24.0},
        "surface": "grass", "side": "dirt", "fringe": True, "under": "dirt", "under_depth": 3, "deep": "stone",
        "patch": None,
    },
    "clear": {
        "stand_radius_m": 4.0,
        "walk": [{"from": [-10, 0], "to": [10, 0], "half_width_m": 2.0}],
        "cameras": [
            {"azimuth_deg": 0, "distance_m": 40},
            {"azimuth_deg": 35, "distance_m": 24, "half_width_subject_m": 6},
            {"azimuth_deg": -35, "distance_m": 24, "half_width_subject_m": 6},
        ],
    },
    "palette": {},
    "placements": [],
    "scatter": [],
    "setpieces": [],
    "sky": {"colour": [0.58, 0.76, 0.96]},
    "sun": {"mode": "off", "azimuth_deg": 30.0, "elevation_deg": 48.0, "strength": 14.0, "colour": [1.0, 0.95, 0.86],
            "angle_deg": 0.5},
    "stage": {"sky_brightness": 1.0, "exposure_offset_ev": 0.0, "view_transform": "Standard", "rig": None},
    "sources": [],
}
_SCATTER_KEYS = {"prop", "count", "min_spacing_m", "min_origin_distance_m", "max_origin_distance_m", "region", "max_level"}
_PLACEMENT_KEYS = {"prop", "position"}
_SETPIECE_KEYS = {"blend", "position", "scale", "rotation_z_deg", "allow_in_clear"}


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _vec(v, n) -> bool:
    return isinstance(v, (list, tuple)) and len(v) == n and all(_num(c) for c in v)


def resolve_preset(raw: dict) -> dict:
    """Validate a raw preset and fill the defaults. Raises WorldError with every problem found."""
    if not isinstance(raw, dict):
        raise WorldError("a preset is a JSON object")
    errors = []
    if raw.get("schema") != SCHEMA:
        errors.append(f"schema must be {SCHEMA}")
    if not (isinstance(raw.get("id"), str) and SLUG_RE.match(raw.get("id", ""))):
        errors.append("id must be a slug (a-z, 0-9, -)")
    unknown = sorted(set(raw) - set(_DEFAULTS) - {"schema", "id", "name"})
    if unknown:
        errors.append(f"unknown keys {unknown}")
    out = copy.deepcopy(_DEFAULTS)
    for key, value in raw.items():
        if key in ("terrain", "clear", "sky", "sun", "stage"):
            if not isinstance(value, dict):
                errors.append(f"{key} must be an object")
                continue
            bad = sorted(set(value) - set(_DEFAULTS[key]))
            if bad:
                errors.append(f"unknown keys in {key}: {bad}")
            out[key].update(copy.deepcopy(value))
        else:
            out[key] = copy.deepcopy(value)
    out.setdefault("name", out.get("id"))
    if errors:
        raise WorldError("; ".join(errors))

    if not (isinstance(out["seed"], int) and not isinstance(out["seed"], bool)):
        errors.append("seed must be a whole number")
    if not (_num(out["block_m"]) and 0.25 <= out["block_m"] <= 4.0):
        errors.append("block_m must be between 0.25 and 4")
    ext = out["extent_m"]
    if not (isinstance(ext, dict) and _vec(ext.get("x"), 2) and _vec(ext.get("y"), 2)):
        errors.append("extent_m needs x [min, max] and y [min, max]")
    else:
        for axis in "xy":
            lo, hi = ext[axis]
            if not (lo < 0 < hi):
                errors.append(f"extent_m.{axis} must contain 0")
            if hi - lo > MAX_EXTENT_M:
                errors.append(f"extent_m.{axis} is wider than {MAX_EXTENT_M:g} m")
        if not errors and _num(out["block_m"]):
            columns = (ext["x"][1] - ext["x"][0]) * (ext["y"][1] - ext["y"][0]) / out["block_m"] ** 2
            if columns > MAX_COLUMNS:
                errors.append(f"{columns:.0f} terrain columns is more than {MAX_COLUMNS}; use a bigger block_m or less extent")

    t = out["terrain"]
    for key in ("hill_height_blocks", "under_depth"):
        if not (isinstance(t[key], int) and 0 <= t[key] <= 32):
            errors.append(f"terrain.{key} must be a whole number from 0 to 32")
    for key in ("feature_size_m", "blend_m"):
        if not (_num(t[key]) and t[key] > 0):
            errors.append(f"terrain.{key} must be above 0")
    if not (isinstance(t["octaves"], int) and 1 <= t["octaves"] <= 6):
        errors.append("terrain.octaves must be 1 to 6")
    if not (_num(t["threshold"]) and 0 <= t["threshold"] < 1):
        errors.append("terrain.threshold must be from 0 to below 1")
    if not (_num(t["flat_radius_m"]) and t["flat_radius_m"] >= 0):
        errors.append("terrain.flat_radius_m must be 0 or more")
    rim = t["rim"]
    if rim is not None and not (isinstance(rim, dict) and isinstance(rim.get("height_blocks"), int)
                                and 0 <= rim["height_blocks"] <= 32 and _num(rim.get("width_m")) and rim["width_m"] > 0):
        errors.append("terrain.rim needs height_blocks (0 to 32) and width_m (above 0), or null")
    patch = t["patch"]
    if patch is not None and not (isinstance(patch, dict) and isinstance(patch.get("material"), str)
                                  and _num(patch.get("feature_size_m")) and patch["feature_size_m"] > 0
                                  and _num(patch.get("threshold"))):
        errors.append("terrain.patch needs material, feature_size_m and threshold, or null")

    palette = copy.deepcopy(DEFAULT_PALETTE)
    if not isinstance(out["palette"], dict):
        errors.append("palette must be an object")
    else:
        for name, spec in out["palette"].items():
            if isinstance(spec, list):
                spec = {"colours": spec}
            colours = spec.get("colours") if isinstance(spec, dict) else None
            if not (colours and all(_vec(c, 3) and all(0 <= v <= 1 for v in c) for c in colours)):
                errors.append(f"palette.{name} needs colours: a list of [r, g, b] from 0 to 1")
                continue
            palette[name] = copy.deepcopy(spec)
        out["palette"] = palette
    used = [t["surface"], t["side"], t["under"], t["deep"]] + ([patch["material"]] if isinstance(patch, dict) and "material" in patch else [])
    for name in used:
        if name not in palette:
            errors.append(f"terrain material '{name}' is not in the palette")

    c = out["clear"]
    if not (_num(c["stand_radius_m"]) and c["stand_radius_m"] >= 1.0):
        errors.append("clear.stand_radius_m must be at least 1")
    if not isinstance(c["walk"], list) or not all(
            isinstance(w, dict) and _vec(w.get("from"), 2) and _vec(w.get("to"), 2) and _num(w.get("half_width_m"))
            and w["half_width_m"] > 0 for w in c["walk"]):
        errors.append("clear.walk entries need from [x, y], to [x, y] and half_width_m above 0")
    if not isinstance(c["cameras"], list) or not all(
            isinstance(k, dict) and _num(k.get("distance_m")) and k["distance_m"] > 0
            and all(_num(v) for v in k.values()) for k in c["cameras"]):
        errors.append("clear.cameras entries need distance_m above 0 and numbers only")

    for i, item in enumerate(out["scatter"]):
        if not isinstance(item, dict) or set(item) - _SCATTER_KEYS:
            errors.append(f"scatter[{i}] has unknown keys or is not an object")
            continue
        if item.get("prop") not in PROPS:
            errors.append(f"scatter[{i}] unknown prop '{item.get('prop')}', have {sorted(PROPS)}")
        if not (isinstance(item.get("count"), int) and 0 <= item["count"] <= 5000):
            errors.append(f"scatter[{i}] count must be a whole number from 0 to 5000")
        if not (_num(item.get("min_spacing_m")) and item["min_spacing_m"] >= 0):
            errors.append(f"scatter[{i}] min_spacing_m must be 0 or more")
        region = item.get("region")
        if region is not None and not (isinstance(region, dict) and _vec(region.get("x"), 2) and _vec(region.get("y"), 2)):
            errors.append(f"scatter[{i}] region needs x [min, max] and y [min, max]")
    for i, item in enumerate(out["placements"]):
        if not isinstance(item, dict) or set(item) - _PLACEMENT_KEYS or item.get("prop") not in PROPS or not _vec(item.get("position"), 2):
            errors.append(f"placements[{i}] needs a known prop and position [x, y]")
    for i, item in enumerate(out["setpieces"]):
        if not isinstance(item, dict) or set(item) - _SETPIECE_KEYS or not item.get("blend"):
            errors.append(f"setpieces[{i}] needs blend, and only {sorted(_SETPIECE_KEYS)}")
            continue
        item.setdefault("position", [0.0, 0.0, 0.0])
        item.setdefault("scale", 1.0)
        item.setdefault("rotation_z_deg", 0.0)
        item.setdefault("allow_in_clear", False)
        if not (_vec(item["position"], 3) and _num(item["scale"]) and item["scale"] > 0 and _num(item["rotation_z_deg"])):
            errors.append(f"setpieces[{i}] needs position [x, y, z], scale above 0 and a numeric rotation_z_deg")

    if not (_vec(out["sky"]["colour"], 3) and all(0 <= v <= 1 for v in out["sky"]["colour"])):
        errors.append("sky.colour must be [r, g, b] from 0 to 1")
    s = out["sun"]
    if s["mode"] not in SUN_MODES:
        errors.append(f"sun.mode must be one of {list(SUN_MODES)}")
    if not (_num(s["strength"]) and s["strength"] >= 0 and _num(s["elevation_deg"]) and 0 < s["elevation_deg"] <= 90
            and _num(s["azimuth_deg"]) and _num(s["angle_deg"]) and _vec(s["colour"], 3)):
        errors.append("sun needs strength >= 0, elevation_deg above 0 up to 90, azimuth_deg, angle_deg and colour [r, g, b]")
    st = out["stage"]
    if not (_num(st["sky_brightness"]) and st["sky_brightness"] >= 0 and _num(st["exposure_offset_ev"])):
        errors.append("stage needs sky_brightness >= 0 and a numeric exposure_offset_ev")
    if errors:
        raise WorldError("; ".join(errors))
    return out


def preset_ids(preset_dir=None) -> list:
    return sorted(p.stem for p in Path(preset_dir or PRESET_DIR).glob("*.json"))


def load_preset(name_or_path, preset_dir=None) -> dict:
    """A preset id (data\\worlds\\<id>.json) or a path to a preset file. Returns the resolved preset."""
    path = Path(str(name_or_path))
    if path.suffix.lower() != ".json":
        path = Path(preset_dir or PRESET_DIR) / f"{name_or_path}.json"
    if not path.is_file():
        raise WorldError(f"no world preset at {path}; have {preset_ids(preset_dir)}")
    return resolve_preset(json.loads(path.read_text(encoding="utf-8")))


# ---------------------------------------------------------------------------------------------- terrain


def terrain_levels(preset: dict, zones: list) -> dict:
    """Block level (0, 1, 2 ...) of every column. Column (i, j) covers [i*b, (i+1)*b] x [j*b, (j+1)*b]; its top is at
    level * b. Columns that touch a zone are 0; hills fade in over `blend_m` outside the zones and the flat disc."""
    b, t, seed = float(preset["block_m"]), preset["terrain"], preset["seed"]
    (x0, x1), (y0, y1) = preset["extent_m"]["x"], preset["extent_m"]["y"]
    i0, i1 = math.floor(x0 / b), math.ceil(x1 / b)
    j0, j1 = math.floor(y0 / b), math.ceil(y1 / b)
    flat = list(zones) + [{"kind": "disc", "c": (0.0, 0.0), "r": float(t["flat_radius_m"])}]
    half_diag = b * math.sqrt(0.5)
    rim = t["rim"]
    levels = {}
    for i in range(i0, i1):
        for j in range(j0, j1):
            x, y = (i + 0.5) * b, (j + 0.5) * b
            gap = clear_distance(flat, x, y) - half_diag
            if gap <= 0:
                levels[(i, j)] = 0
                continue
            noise = fbm(seed, x / t["feature_size_m"], y / t["feature_size_m"], t["octaves"], salt=11)
            n = max(0.0, min(1.0, (noise - 0.25) / 0.5))
            height = max(0.0, n - t["threshold"]) / (1.0 - t["threshold"]) * t["hill_height_blocks"]
            if rim and rim["height_blocks"]:
                # the far and side edges rise, so the world's edge is not seen; the front (camera side) stays low
                edge = min(x - i0 * b, i1 * b - x, j1 * b - y)
                lift = smoothstep(rim["width_m"], rim["width_m"] * 0.25, edge)
                wobble = 0.55 + 0.9 * (fbm(seed, x / 13.0, y / 13.0, 2, salt=23) - 0.25)
                height = max(height, lift * rim["height_blocks"] * wobble)
            levels[(i, j)] = int(round(height * smoothstep(0.0, t["blend_m"], gap)))
    return {"levels": levels, "i0": i0, "i1": i1, "j0": j0, "j1": j1}


class Mesh:
    """Faces grouped by material key, with shared vertices inside each group."""

    def __init__(self):
        self.groups = {}

    def face(self, key: str, points):
        g = self.groups.get(key)
        if g is None:
            g = self.groups[key] = {"verts": [], "faces": [], "_index": {}}
        idx = []
        for p in points:
            q = (round(p[0], 5), round(p[1], 5), round(p[2], 5))
            n = g["_index"].get(q)
            if n is None:
                n = g["_index"][q] = len(g["verts"])
                g["verts"].append(q)
            idx.append(n)
        g["faces"].append(tuple(idx))

    def export(self) -> dict:
        return {k: {"verts": g["verts"], "faces": g["faces"]} for k, g in sorted(self.groups.items())}


def box_faces(x0, y0, z0, x1, y1, z1) -> dict:
    """The six faces of an axis box, each wound so its normal points out."""
    return {
        "-x": ((x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)),
        "+x": ((x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)),
        "-y": ((x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)),
        "+y": ((x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0)),
        "-z": ((x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0)),
        "+z": ((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)),
    }


def _variant(preset, name: str, i: int, j: int, k: int) -> str:
    """Pick a colour variant for one block face: soft patches with some per-block grain."""
    n = len(preset["palette"][name]["colours"])
    seed = preset["seed"]
    mix = 0.55 * value_noise(seed, i / 4.5, j / 4.5, salt=31 + k) + 0.45 * hash01(seed, i, j, salt=47 + 7 * k)
    stretched = max(0.0, min(0.999, (mix - 0.22) / 0.56))
    return f"{name}#{int(stretched * n)}"


def terrain_mesh(preset: dict, grid: dict) -> Mesh:
    """Only faces that can be seen: one top per column and side faces where the neighbour is lower."""
    b, t, seed = float(preset["block_m"]), preset["terrain"], preset["seed"]
    levels, patch = grid["levels"], t["patch"]
    mesh = Mesh()
    sides = (("-x", -1, 0), ("+x", 1, 0), ("-y", 0, -1), ("+y", 0, 1))
    for (i, j), h in levels.items():
        x0, y0, x1, y1 = i * b, j * b, (i + 1) * b, (j + 1) * b
        surface = t["surface"]
        if patch and fbm(seed, (i + 0.5) * b / patch["feature_size_m"], (j + 0.5) * b / patch["feature_size_m"], 2,
                         salt=61) > patch["threshold"]:
            surface = patch["material"]
        mesh.face(_variant(preset, surface, i, j, h), box_faces(x0, y0, -b, x1, y1, h * b)["+z"])
        for side, di, dj in sides:
            low = levels.get((i + di, j + dj), -1)      # outside the world: one base block down to -b
            for k in range(low + 1, h + 1):             # block k fills [(k-1)*b, k*b]
                z0, z1 = (k - 1) * b, k * b
                depth = h - k
                name = t["side"] if depth == 0 else (t["under"] if depth < t["under_depth"] else t["deep"])
                if depth == 0 and t["fringe"] and surface != name:
                    cut = z1 - 0.25 * b
                    mesh.face(_variant(preset, name, i, j, k), box_faces(x0, y0, z0, x1, y1, cut)[side])
                    mesh.face(_variant(preset, surface, i, j, k), box_faces(x0, y0, cut, x1, y1, z1)[side])
                else:
                    mesh.face(_variant(preset, name, i, j, k), box_faces(x0, y0, z0, x1, y1, z1)[side])
    return mesh


# ---------------------------------------------------------------------------------------------- props
# A prop builder returns local geometry around (0, 0) with its foot on z = 0: free faces [(material key, points)] and
# whole blocks {(i, j, k): (material, key, cover key)}. Blocks of all props are meshed together afterwards, so two trees
# whose crowns meet never make two faces in the same place.


class _Kit:
    def __init__(self, preset, rng):
        self.b = float(preset["block_m"])
        self.palette = preset["palette"]
        self.rng = rng
        self.faces = []
        self.cells = {}

    def key(self, name: str, variant=None) -> str:
        n = len(self.palette[name]["colours"])
        return f"{name}#{self.rng.randrange(n) if variant is None else variant % n}"

    def box(self, name, cx, cy, z0, sx, sy, sz, yaw=0.0, variant=None, top=None, bottom=False):
        """A box in block units, centred on (cx, cy), standing on z0, turned `yaw` radians about its own centre."""
        b = self.b
        key = self.key(name, variant)
        top_key = self.key(top) if top else key
        c, s = math.cos(yaw), math.sin(yaw)
        for side, pts in box_faces(-sx / 2, -sy / 2, z0, sx / 2, sy / 2, z0 + sz).items():
            if side == "-z" and not bottom:
                continue
            moved = [((cx + c * x - s * y) * b, (cy + s * x + c * y) * b, z * b) for x, y, z in pts]
            self.faces.append((top_key if side == "+z" else key, moved))

    def voxels(self, cells: dict, top_cover=None):
        """Whole blocks {(i, j, k): material}. `top_cover` {material: cover} lays a thin layer of the cover on the open
        tops of that material (snow on needles)."""
        for at, name in sorted(cells.items()):
            cover = top_cover.get(name) if top_cover else None
            self.cells[at] = (name, self.key(name), self.key(cover) if cover else None)

    def blade(self, name, x, y, height, width, lean_x, lean_y, angle):
        b = self.b
        wx, wy = math.cos(angle) * width / 2, math.sin(angle) * width / 2
        self.faces.append((self.key(name), [((x - wx) * b, (y - wy) * b, 0.0), ((x + wx) * b, (y + wy) * b, 0.0),
                                            ((x + lean_x) * b, (y + lean_y) * b, height * b)]))


def _canopy(cells, k, radius, name, rng, corner_chance):
    for i in range(-radius, radius + 1):
        for j in range(-radius, radius + 1):
            if abs(i) == radius and abs(j) == radius and radius > 0 and rng.random() > corner_chance:
                continue
            cells.setdefault((i, j, k), name)


def _broadleaf(kit, log, leaves, low, high):
    r = kit.rng
    h = r.randint(low, high)
    cells = {(0, 0, k): log for k in range(h)}
    _canopy(cells, h - 2, 2, leaves, r, 0.35)
    _canopy(cells, h - 1, 2, leaves, r, 0.25)
    _canopy(cells, h, 1, leaves, r, 0.4)
    _canopy(cells, h + 1, 1, leaves, r, 0.0)
    kit.voxels(cells)
    return h


def _tree_oak(kit):
    _broadleaf(kit, "log", "leaves", 4, 6)


def _tree_birch(kit):
    h = _broadleaf(kit, "birch-log", "birch-leaves", 5, 7)
    r, b = kit.rng, kit.b
    for k in range(h - 2):                         # dark bark marks, a hair in front of the bare trunk
        for _ in range(r.randint(1, 2)):
            out, along, wide = 0.515, r.uniform(-0.22, 0.22), r.uniform(0.2, 0.42)
            low = k + r.uniform(0.1, 0.8)
            side = r.choice(("-x", "+x", "-y", "+y"))
            if side[1] == "x":
                x = out if side[0] == "+" else -out
                face = box_faces(x, along - wide / 2, low, x, along + wide / 2, low + 0.1)[side]
            else:
                y = out if side[0] == "+" else -out
                face = box_faces(along - wide / 2, y, low, along + wide / 2, y, low + 0.1)[side]
            kit.faces.append((kit.key("birch-mark"), [(p[0] * b, p[1] * b, p[2] * b) for p in face]))


def _pine(kit, cover=None):
    r = kit.rng
    h = r.randint(6, 8)
    cells = {(0, 0, k): "log" for k in range(h - 1)}
    k, wide = 2, True
    while k < h:
        radius = (2 if wide else 1) if k < h - 2 else 1
        _canopy(cells, k, radius, "pine-leaves", r, 0.0 if radius == 1 else 0.2)
        k, wide = k + 1, not wide
    for top in (h, h + 1):
        cells[(0, 0, top)] = "pine-leaves"
    kit.voxels(cells, {"pine-leaves": cover} if cover else None)


def _tree_pine(kit):
    _pine(kit)


def _tree_pine_snow(kit):
    _pine(kit, "snow")


def _bush(kit):
    r = kit.rng
    cells = {(0, 0, 0): "leaves"}
    for step in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1)):
        if r.random() < 0.35:
            cells[step] = "leaves"
    kit.voxels(cells)


def _rock(kit, top=None):
    r = kit.rng
    size = r.uniform(0.6, 1.3)
    kit.box("rock", 0, 0, 0, size, size * r.uniform(0.7, 1.1), size * r.uniform(0.4, 0.75), r.uniform(0, math.pi), top=top)
    for _ in range(r.randint(1, 3)):
        s = size * r.uniform(0.35, 0.65)
        a = r.uniform(0, 2 * math.pi)
        kit.box("rock", math.cos(a) * size * 0.55, math.sin(a) * size * 0.55, 0, s, s * r.uniform(0.7, 1.2),
                s * r.uniform(0.45, 0.9), r.uniform(0, math.pi), top=top)


def _rock_snow(kit):
    _rock(kit, "snow")


def _one_crate(kit, cx, cy, z, size, yaw):
    kit.box("crate-wood", cx, cy, z, size, size, size, yaw)
    bar, half = size * 0.12, size / 2
    c, s = math.cos(yaw), math.sin(yaw)

    def at(x, y):
        return cx + c * x - s * y, cy + s * x + c * y

    edge = half - bar / 2 + 0.02
    for sx in (-1, 1):
        for sy in (-1, 1):
            x, y = at(sx * edge, sy * edge)
            kit.box("crate-trim", x, y, z, bar, bar, size + 0.02, yaw)
    for level in (z + 0.001, z + size - bar + 0.02):
        for sign in (-1, 1):
            x, y = at(0.0, sign * edge)
            kit.box("crate-trim", x, y, level, size - bar, bar, bar, yaw)
            x, y = at(sign * edge, 0.0)
            kit.box("crate-trim", x, y, level, bar, size - bar, bar, yaw)


def _crate(kit):
    r = kit.rng
    yaw = r.uniform(0, math.pi / 2)
    _one_crate(kit, 0, 0, 0, 0.9, yaw)
    if r.random() < 0.35:
        _one_crate(kit, r.uniform(-0.08, 0.08), r.uniform(-0.08, 0.08), 0.93, 0.7, yaw + r.uniform(-0.5, 0.5))


def _tuft(kit, name, low, high):
    r = kit.rng
    for _ in range(r.randint(5, 8)):
        kit.blade(name, r.uniform(-0.22, 0.22), r.uniform(-0.22, 0.22), r.uniform(low, high), 0.1,
                  r.uniform(-0.14, 0.14), r.uniform(-0.14, 0.14), r.uniform(0, math.pi))


def _grass_tuft(kit):
    _tuft(kit, "tuft", 0.22, 0.5)


def _dry_tuft(kit):
    _tuft(kit, "dry-grass", 0.2, 0.42)


def _flower(kit):
    r = kit.rng
    petal = r.randrange(len(kit.palette["petal"]["colours"]))
    for _ in range(r.randint(1, 3)):
        x, y, h = r.uniform(-0.2, 0.2), r.uniform(-0.2, 0.2), r.uniform(0.22, 0.38)
        kit.box("stem", x, y, 0, 0.04, 0.04, h)
        kit.box("petal", x, y, h, 0.13, 0.13, 0.1, r.uniform(0, 1.5), variant=petal)


def _cactus(kit):
    r = kit.rng
    h = r.uniform(1.6, 3.4)
    kit.box("cactus", 0, 0, 0, 0.6, 0.6, h, variant=0)
    for sign in r.sample((-1, 1), r.randint(0, 2)):
        at = r.uniform(h * 0.35, h * 0.65)
        up = r.uniform(0.5, 1.1)
        kit.box("cactus", sign * 0.5, 0, at, 0.4, 0.36, 0.36, variant=1, bottom=True)
        kit.box("cactus", sign * 0.88, 0, at, 0.38, 0.38, up, variant=0, bottom=True)


def _dead_bush(kit):
    r = kit.rng
    for n in range(r.randint(6, 9)):
        a = n * 2.4 + r.uniform(-0.3, 0.3)
        reach = r.uniform(0.15, 0.55)
        kit.blade("dead-wood", r.uniform(-0.05, 0.05), r.uniform(-0.05, 0.05), r.uniform(0.3, 0.8), 0.09,
                  math.cos(a) * reach, math.sin(a) * reach, a + math.pi / 2)


def _mushroom(kit):
    r = kit.rng
    for _ in range(r.randint(1, 3)):
        x, y, h = r.uniform(-0.22, 0.22), r.uniform(-0.22, 0.22), r.uniform(0.12, 0.28)
        kit.box("mushroom-stem", x, y, 0, 0.09, 0.09, h)
        kit.box("mushroom-cap", x, y, h, 0.28, 0.28, 0.13, bottom=True)


def _fallen_log(kit):
    r = kit.rng
    length, yaw = r.uniform(2.0, 3.2), r.uniform(0, math.pi)
    kit.box("log", 0, 0, 0, length, 0.55, 0.55, yaw, variant=0)


def _campfire(kit):
    r = kit.rng
    for n in range(9):
        a = n / 9 * 2 * math.pi
        kit.box("rock", math.cos(a) * 0.78, math.sin(a) * 0.78, 0, 0.34, 0.3, r.uniform(0.16, 0.26), a)
    for n in range(3):
        kit.box("log", 0, 0, 0.02 + 0.07 * n, 1.15, 0.2, 0.18, n * math.pi / 3, variant=n)
    kit.box("ember", 0, 0, 0, 0.55, 0.55, 0.22, 0.4)
    for x, y, w, h, v in ((0.0, 0.0, 0.34, 0.95, 0), (-0.18, 0.1, 0.22, 0.6, 1), (0.17, -0.08, 0.2, 0.52, 1),
                          (0.02, -0.17, 0.16, 0.4, 0)):
        z = 0.22
        for step in (1.0, 0.62, 0.3):       # three shrinking blocks make a blocky flame
            kit.box("flame", x, y, z, w * step, w * step, h * 0.34, r.uniform(0, 1.5), variant=v)
            z += h * 0.34


# name -> (builder, sits on the block grid)
PROPS = {
    "tree-oak": (_tree_oak, True),
    "tree-birch": (_tree_birch, True),
    "tree-pine": (_tree_pine, True),
    "tree-pine-snow": (_tree_pine_snow, True),
    "bush": (_bush, True),
    "rock": (_rock, False),
    "rock-snow": (_rock_snow, False),
    "crate": (_crate, False),
    "grass-tuft": (_grass_tuft, False),
    "dry-tuft": (_dry_tuft, False),
    "flower": (_flower, False),
    "cactus": (_cactus, True),
    "dead-bush": (_dead_bush, False),
    "mushroom": (_mushroom, False),
    "fallen-log": (_fallen_log, False),
    "campfire": (_campfire, False),
}


def build_prop(preset: dict, name: str, rng) -> dict:
    """Local geometry of one prop plus its two radii: `radius` reaches the farthest vertex (used for clear zones),
    `core` reaches the farthest vertex that touches the ground (used so props do not stand inside each other)."""
    kit = _Kit(preset, rng)
    PROPS[name][0](kit)
    b = kit.b
    pts = [p for _, face in kit.faces for p in face]
    for i, j, k in kit.cells:                     # the farthest corners of every block
        pts += [((i + dx) * b, (j + dy) * b, (k + dz) * b) for dx in (-0.5, 0.5) for dy in (-0.5, 0.5) for dz in (0, 1)]
    radius = max(math.hypot(p[0], p[1]) for p in pts)
    core = max((math.hypot(p[0], p[1]) for p in pts if p[2] <= 1e-6), default=radius)
    height = max(p[2] for p in pts) + (SNOW_LAYER * b if any(c[2] for c in kit.cells.values()) else 0.0)
    return {"faces": kit.faces, "cells": kit.cells, "radius": radius, "core": core, "height": height}


_NEIGHBOURS = (("-x", (-1, 0, 0)), ("+x", (1, 0, 0)), ("-y", (0, -1, 0)), ("+y", (0, 1, 0)), ("-z", (0, 0, -1)),
               ("+z", (0, 0, 1)))


def mesh_blocks(mesh: Mesh, b: float, grid: dict, cells: dict):
    """Mesh prop blocks in world block coordinates. Block (i, j, k) fills [k*b, (k+1)*b] above column (i, j). A block
    inside the ground is dropped, and a face that touches another block or the ground is not made. A block with a cover
    and nothing above it gets a thin layer of the cover on top, so it also shows from a low camera."""
    levels = grid["levels"]

    def ground(i, j, k):
        return k < levels.get((i, j), -1)

    def filled(i, j, k):
        return (i, j, k) in cells or ground(i, j, k)

    def capped(i, j, k):
        block = cells.get((i, j, k))
        return bool(block and block[2]) and not ground(i, j, k) and not filled(i, j, k + 1)

    for (i, j, k), (_, key, cover) in sorted(cells.items()):
        if ground(i, j, k):
            continue
        faces = box_faces(i * b, j * b, k * b, (i + 1) * b, (j + 1) * b, (k + 1) * b)
        cap = capped(i, j, k)
        for side, (di, dj, dk) in _NEIGHBOURS:
            if filled(i + di, j + dj, k + dk) or (side == "+z" and cap):
                continue
            mesh.face(key, faces[side])
        if cap:
            top = (k + 1) * b
            layer = box_faces(i * b, j * b, top, (i + 1) * b, (j + 1) * b, top + SNOW_LAYER * b)
            mesh.face(cover, layer["+z"])
            for side, (di, dj, dk) in _NEIGHBOURS[:4]:
                if not (filled(i + di, j + dj, k + 1) or capped(i + di, j + dj, k)):
                    mesh.face(cover, layer[side])


def _ground_level(grid, b, x, y, core) -> int:
    """The lowest column under a prop's foot (a prop on a step sinks into the higher block instead of floating)."""
    reach = core * 0.7
    found = [grid["levels"].get((math.floor((x + dx) / b), math.floor((y + dy) / b)))
             for dx in (-reach, 0.0, reach) for dy in (-reach, 0.0, reach)]
    found = [v for v in found if v is not None]
    return min(found) if found else 0


class _Occupancy:
    CELL = 4.0

    def __init__(self):
        self.cells = {}
        self.max_core = 0.0
        self.max_spacing = 0.0

    def fits(self, x, y, core, entry, spacing) -> bool:
        reach = max(spacing, core + self.max_core)
        span = int(reach // self.CELL) + 1
        ci, cj = math.floor(x / self.CELL), math.floor(y / self.CELL)
        for i in range(ci - span, ci + span + 1):
            for j in range(cj - span, cj + span + 1):
                for ox, oy, ocore, oentry in self.cells.get((i, j), ()):
                    need = core + ocore
                    if oentry == entry:
                        need = max(need, spacing)
                    if math.hypot(x - ox, y - oy) < need - 1e-9:
                        return False
        return True

    def add(self, x, y, core, entry):
        self.max_core = max(self.max_core, core)
        self.cells.setdefault((math.floor(x / self.CELL), math.floor(y / self.CELL)), []).append((x, y, core, entry))


def scatter(preset: dict, grid: dict, zones: list, footprints: list):
    """Fixed placements first, then every scatter entry in order. Returns (placements, prop mesh, counts, warnings).

    Rules for every prop: its whole circle (`radius`) stays outside the clear zones and the set piece footprints and
    inside the world. Same entry: centres at least `min_spacing_m` apart. Any two props: feet do not overlap.
    """
    b, seed = float(preset["block_m"]), preset["seed"]
    (x0, x1), (y0, y1) = preset["extent_m"]["x"], preset["extent_m"]["y"]
    blocked = list(zones) + [{"kind": "polygon", "points": f["points"]} for f in footprints]
    mesh, placed, counts, warnings = Mesh(), [], [], []
    taken = _Occupancy()
    cells = {}

    def level_for(name, prop, x, y):
        if PROPS[name][1]:                          # a block prop stands on its own column
            return grid["levels"].get((math.floor(x / b), math.floor(y / b)), 0)
        return _ground_level(grid, b, x, y, prop["core"])

    def put(name, prop, x, y, entry):
        level = level_for(name, prop, x, y)
        z = level * b
        for key, pts in prop["faces"]:
            mesh.face(key, [(p[0] + x, p[1] + y, p[2] + z) for p in pts])
        for (i, j, k), block in prop["cells"].items():
            wi, wj = math.floor(x / b) + i, math.floor(y / b) + j
            if k == 0 and (i, j) != (0, 0) and grid["levels"].get((wi, wj), 0) < level:
                continue                            # a side block over a step down would float
            at = (wi, wj, level + k)
            old = cells.get(at)
            if old is None or (block[0].endswith("log") and not old[0].endswith("log")):
                cells[at] = block                   # where two props meet, a trunk wins over leaves
        taken.add(x, y, prop["core"], entry)
        placed.append({"prop": name, "x": round(x, 4), "y": round(y, 4), "z": round(z, 4),
                       "radius": round(prop["radius"], 4), "core": round(prop["core"], 4),
                       "height": round(prop["height"], 4), "entry": entry})

    def inside_world(x, y, r):
        return x0 + r <= x <= x1 - r and y0 + r <= y <= y1 - r

    for n, item in enumerate(preset["placements"]):
        prop = build_prop(preset, item["prop"], random.Random(f"{seed}:fixed:{n}:{item['prop']}"))
        x, y = float(item["position"][0]), float(item["position"][1])
        if clear_distance(blocked, x, y) <= prop["radius"]:
            raise WorldError(f"placement {n} ({item['prop']} at {x:g}, {y:g}) reaches into a clear zone or a set piece")
        if not inside_world(x, y, prop["radius"]):
            raise WorldError(f"placement {n} ({item['prop']}) is outside the world")
        put(item["prop"], prop, x, y, f"fixed-{n}")

    for n, item in enumerate(preset["scatter"]):
        name, want, spacing = item["prop"], item["count"], float(item["min_spacing_m"])
        rng = random.Random(f"{seed}:scatter:{n}:{name}")
        region = item.get("region") or {"x": [x0, x1], "y": [y0, y1]}
        near, far = float(item.get("min_origin_distance_m", 0.0)), float(item.get("max_origin_distance_m", math.inf))
        top = item.get("max_level")
        got, tries, prop = 0, 0, None
        while got < want and tries < want * 40:
            tries += 1
            if prop is None:
                prop = build_prop(preset, name, rng)
            x, y = rng.uniform(*region["x"]), rng.uniform(*region["y"])
            if PROPS[name][1]:                     # grid props stand in the middle of a block
                x, y = (math.floor(x / b) + 0.5) * b, (math.floor(y / b) + 0.5) * b
            if not inside_world(x, y, prop["radius"]) or not (near <= math.hypot(x, y) <= far):
                continue
            if top is not None and level_for(name, prop, x, y) > top:
                continue
            if clear_distance(blocked, x, y) <= prop["radius"] or not taken.fits(x, y, prop["core"], f"scatter-{n}", spacing):
                continue
            put(name, prop, x, y, f"scatter-{n}")
            got, prop = got + 1, None
        counts.append({"prop": name, "requested": want, "placed": got})
        if got < want:
            warnings.append(f"scatter {n} ({name}): placed {got} of {want}; no room left under the spacing and clear zones")
    mesh_blocks(mesh, b, grid, cells)
    return placed, mesh, counts, warnings


# ---------------------------------------------------------------------------------------------- the plan


def mesh_triangles(groups: dict) -> int:
    return sum(len(f) - 2 for g in groups.values() for f in g["faces"])


def audit(plan: dict) -> dict:
    """Count what must be zero: prop vertices inside a clear zone, terrain raised inside one, and faces that lie
    exactly on each other (they flicker when rendered)."""
    zones = plan["zones"]
    props_inside = sum(1 for g in plan["props"].values() for v in g["verts"] if clear_distance(zones, v[0], v[1]) <= 0)
    raised = sum(1 for g in plan["terrain"].values() for v in g["verts"] if v[2] > 1e-6 and clear_distance(zones, v[0], v[1]) <= 0)
    seen, doubled = set(), 0
    for source in (plan["terrain"], plan["props"]):
        for g in source.values():
            for face in g["faces"]:
                shape = frozenset(g["verts"][i] for i in face)
                doubled += shape in seen
                seen.add(shape)
    return {"prop_vertices_in_clear_zones": props_inside, "raised_terrain_vertices_in_clear_zones": raised,
            "coincident_faces": doubled}


def plan_world(preset: dict, footprints=()) -> dict:
    """The whole world as data. `footprints` are set piece rectangles [{"name", "points", "allow_in_clear"}]: the
    ground under them is flat and nothing is scattered there. A set piece on a clear zone is refused unless it says so."""
    zones = clear_zones(preset)
    footprints = list(footprints)
    warnings = []
    for foot in footprints:
        hit = [z["name"] for z in zones if zone_overlaps_polygon(z, foot["points"])]
        if hit:
            message = f"set piece {foot['name']} stands in the clear zone(s) {hit}"
            if not foot.get("allow_in_clear"):
                raise WorldError(message + "; move it or set allow_in_clear")
            warnings.append(message)
    flat = zones + [{"kind": "polygon", "points": f["points"]} for f in footprints]
    grid = terrain_levels(preset, flat)
    terrain = terrain_mesh(preset, grid).export()
    placed, prop_mesh, counts, more = scatter(preset, grid, zones, footprints)
    props = prop_mesh.export()
    warnings += more
    triangles = {"terrain": mesh_triangles(terrain), "props": mesh_triangles(props)}
    triangles["total"] = triangles["terrain"] + triangles["props"]
    if triangles["total"] > preset["max_triangles"]:
        warnings.append(f"{triangles['total']} triangles is over the budget of {preset['max_triangles']}")
    plan = {
        "schema": PLAN_SCHEMA, "id": preset["id"], "seed": preset["seed"], "block_m": preset["block_m"],
        "extent_m": preset["extent_m"], "zones": zones, "footprints": footprints, "grid": grid,
        "terrain": terrain, "props": props, "placements": placed, "warnings": warnings,
        "counts": {
            "columns": len(grid["levels"]), "max_level": max(grid["levels"].values()),
            "scatter": counts, "fixed": len(preset["placements"]), "props_placed": len(placed),
            "material_groups": len(set(terrain) | set(props)), "triangles": triangles,
        },
    }
    plan["audit"] = audit(plan)
    return plan


def material_specs(preset: dict, keys) -> dict:
    """Blender-ready values for material keys like 'grass#1': linear colour, emission, roughness."""
    out = {}
    for key in sorted(keys):
        name, _, n = key.partition("#")
        spec = preset["palette"][name]
        out[key] = {"colour": linear_rgb(spec["colours"][int(n or 0)]), "emission": float(spec.get("emission", 0.0)),
                    "roughness": float(spec.get("roughness", 1.0))}
    return out


def sun_rotation_deg(sun: dict) -> list:
    """XYZ Euler (degrees) of a sun lamp shining from the given azimuth and elevation (the stage's azimuth: 0 = from
    the -Y side, positive toward +X). A lamp looks down its local -Z, so it is tipped up by 90 - elevation."""
    return [90.0 - float(sun["elevation_deg"]), 0.0, float(sun["azimuth_deg"])]


# ---------------------------------------------------------------------------------------------- stage


def stage_hints(preset: dict) -> dict:
    """What a stage shot needs to show this world. The stage's auto exposure darkens everything by about 3.3 stops, the
    sky included, so the world strength undoes that: the sky then renders at the preset's colour."""
    from stage import lights, presets

    table = presets.load_lighting()["data"]
    auto_ev = lights.auto_key_exposure_ev(float(table["reference_key_w"]), float(table["reference_distance_m"]))
    st = preset["stage"]
    exposure_ev = auto_ev + float(st["exposure_offset_ev"])
    ground = preset["palette"][preset["terrain"]["surface"]]["colours"][0]
    hints = {
        "world": {"colour": linear_rgb(preset["sky"]["colour"]),
                  "strength": round(float(st["sky_brightness"]) * 2.0 ** (-exposure_ev), 4)},
        "ground": {"colour": linear_rgb(ground)},
        "exposure_offset_ev": float(st["exposure_offset_ev"]),
        "exposure_ev_total": round(exposure_ev, 4),
        "view_transform": st["view_transform"],
        "lift_m": STAGE_LIFT_M,
    }
    if st.get("rig"):
        hints["rig"] = st["rig"]
    return hints


def make_stage_shot(base: dict, report: dict, shot_id=None, **overrides) -> dict:
    """A copy of a stage shot (bs.shot.v1) with the world as its only scenery: no backdrop wall, the world's sky,
    ground colour, exposure offset, view transform and rig. `overrides` set shot keys (shot_size, frames, angle ...)."""
    if report.get("schema") != REPORT_SCHEMA:
        raise WorldError(f"the world report must be {REPORT_SCHEMA}")
    hints = report["stage_hints"]
    shot = copy.deepcopy(base)
    shot.pop("backdrop", None)
    shot["scenery"] = [{"blend": report["blend"], "position": [0.0, 0.0, hints["lift_m"]], "scale": 1.0,
                        "rotation_z_deg": 0.0}]
    for key in ("world", "ground", "exposure_offset_ev", "view_transform", "rig"):
        if key in hints:
            shot[key] = copy.deepcopy(hints[key])
    if shot_id:
        shot["id"] = shot_id
    shot.update({k: v for k, v in overrides.items() if v is not None})
    return shot


def sightline_check(shot: dict, zones: list, body_half_width_m: float = 0.9) -> dict:
    """Is the ground between this shot's camera and the character inside the clear zones? Samples the triangle from
    each frame's camera position to the two sides of the character."""
    from stage import shot as shotmod

    plan = shotmod.resolve_shot(copy.deepcopy(shot))
    px, py = plan["subject"]["position"][0], plan["subject"]["position"][1]
    blocked, total, cameras = 0, 0, []
    rows = [plan["frames"][0], plan["frames"][-1]] if len(plan["frames"]) > 1 else plan["frames"]
    for row in rows:
        cx, cy = row["location"][0], row["location"][1]
        cameras.append([round(cx, 3), round(cy, 3), round(row["location"][2], 3)])
        dx, dy = px - cx, py - cy
        length = math.hypot(dx, dy) or 1.0
        sx, sy = -dy / length, dx / length
        for a in range(0, 51):
            f = a / 50.0                       # 0 at the camera, 1 at the character
            for s in range(-4, 5):
                off = s / 4.0 * body_half_width_m * f
                total += 1
                if clear_distance(zones, cx + dx * f + sx * off, cy + dy * f + sy * off) > 0:
                    blocked += 1
    return {"cameras": cameras, "samples": total, "outside_clear_zones": blocked, "clear": blocked == 0}


# ---------------------------------------------------------------------------------------------- files


def next_version_path(folder, stem: str) -> Path:
    """<folder>\\<stem>_v###.blend with the first number above every version already there (blend or report)."""
    folder = Path(folder)
    pattern = re.compile(rf"^{re.escape(stem)}_v(\d{{3}})(\.blend|_report\.json)$")
    taken = [int(m.group(1)) for m in (pattern.match(p.name) for p in folder.glob(f"{stem}_v*")) if m] if folder.is_dir() else []
    return folder / f"{stem}_v{max(taken, default=0) + 1:03d}.blend"


def resolve_asset_path(path, repo_root: Path) -> Path:
    """A set piece path: absolute, else under the repo root, else next to this code."""
    p = Path(path)
    if p.is_absolute():
        return p
    first = Path(repo_root) / p
    return first if first.is_file() else CODE_ROOT / p


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m bfs.world", description="Block world presets, plans and stage shots")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="the presets in data\\worlds")
    sub.add_parser("check", help="validate and plan every preset")
    p = sub.add_parser("plan", help="plan a world without Blender and print the counts")
    p.add_argument("--preset", required=True)
    p.add_argument("--seed", type=int)
    s = sub.add_parser("shot", help="write a stage shot that uses a built world as scenery")
    s.add_argument("--base", required=True, help="a bs.shot.v1 JSON to copy")
    s.add_argument("--report", required=True, help="the report JSON written by build_world.py")
    s.add_argument("--out", required=True, help="a new file under projects\\ or library\\")
    s.add_argument("--id")
    s.add_argument("--shot-size")
    s.add_argument("--angle")
    s.add_argument("--movement")
    s.add_argument("--rig")
    s.add_argument("--quality")
    s.add_argument("--lens", type=float)
    s.add_argument("--frames", type=int, default=1)
    s.add_argument("--exposure-offset", type=float)
    args = parser.parse_args(argv)

    try:
        if args.command == "list":
            for name in preset_ids():
                print(f"{name}: {load_preset(name)['description']}")
        elif args.command == "check":
            bad = 0
            for name in preset_ids():
                try:
                    plan = plan_world(load_preset(name))     # set pieces need Blender to be measured: not planned here
                    print(f"OK {name}: {plan['counts']['triangles']['total']} triangles, {plan['counts']['props_placed']} props, "
                          f"audit {plan['audit']}, {len(plan['warnings'])} warning(s)")
                    for w in plan["warnings"]:
                        print(f"   warning: {w}")
                except WorldError as exc:
                    bad += 1
                    print(f"FAIL {name}: {exc}")
            return 1 if bad else 0
        elif args.command == "plan":
            preset = load_preset(args.preset)
            if args.seed is not None:
                preset["seed"] = args.seed
            plan = plan_world(preset)
            print(json.dumps({"id": plan["id"], "seed": plan["seed"], "counts": plan["counts"], "audit": plan["audit"],
                              "warnings": plan["warnings"]}, indent=2))
        else:
            base = json.loads(Path(args.base).read_text(encoding="utf-8"))
            report = json.loads(Path(args.report).read_text(encoding="utf-8"))
            shot = make_stage_shot(base, report, shot_id=args.id, shot_size=args.shot_size, angle=args.angle,
                                   movement=args.movement, rig=args.rig, quality=args.quality, lens_mm=args.lens,
                                   frames=args.frames, exposure_offset_ev=args.exposure_offset)
            check = sightline_check(shot, report["zones"])
            target = saveguard.prepare_write(Path(args.out).resolve())
            target.write_text(json.dumps(shot, indent=2), encoding="utf-8")
            print(json.dumps({"written": str(target), "sightline": check}, indent=2))
            if not check["clear"]:
                print("WARNING: part of the ground between this camera and the character is outside the clear zones; "
                      "add a clear.cameras entry to the preset and build the world again", file=sys.stderr)
    except (WorldError, saveguard.SaveGuardError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
