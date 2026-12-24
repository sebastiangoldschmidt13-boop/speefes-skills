"""Effects library, pure Python half (no bpy import, so it is testable outside Blender).

One JSON per effect lives in data\\efx\\ (schema bs.efx.v1). This module loads and validates them and turns the
numbers in them into the numbers Blender's particle settings take. bfs\\blender\\efx.py imports this module and
applies the result inside headless Blender.

The mapping is approximate and says so:
* count, lifetime, size and gravity map exactly (lifetime is in frames, gravity is a fraction of the scene's 9.81).
* Blender has no "speed between lo and hi" control. `normal_factor` is the mean speed along the emitter normal and
  `factor_random` adds a random vector scaled by it, so the realised speeds only roughly span [lo, hi]. The Blender
  script measures the realised speeds from the evaluated particles and reports them next to the asked range.
* size: Blender scales an instance by particle_size * (1 - size_random * r) for random r in 0..1, so the largest size
  is particle_size and the smallest is particle_size * (1 - size_random).
"""

from __future__ import annotations

import json
import math
from pathlib import Path

SCHEMA = "bs.efx.v1"
KINDS = ("vfx", "efx")
BUILDS = ("particles", "mesh")
EMITTER_SHAPES = ("disc", "sphere", "ring")
MESH_SHAPES = ("star", "radial-plane")
EARTH_G = 9.81

REQUIRED_KEYS = (
    "schema", "id", "kind", "description", "duration_s", "trigger", "build", "seed", "fps", "still", "emitter",
    "particles", "look", "mesh", "paired_sfx", "paired_sfx_seconds", "paired_sfx_seed", "paired_sfx_fit",
    "sources", "notes",
)
PARTICLE_KEYS = (
    "count", "emit_window_s", "lifetime_s", "lifetime_random", "velocity_mps", "size_m", "gravity_mps2", "drag",
    "stretch", "align_to_velocity",
)
LOOK_KEYS = ("colour", "emission_strength", "alpha", "soft_edge")
EMITTER_KEYS = ("shape", "radius_m", "height_m", "z_m")
MESH_KEYS = ("shape", "size_m", "points", "outer_m", "inner_m", "planes", "peak_t_s", "fall_tau_s")

REPO_ROOT = Path(__file__).resolve().parents[1]
EFX_DIR = REPO_ROOT / "data" / "efx"


def load_effect(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def list_effect_files(efx_dir=None) -> list[Path]:
    return sorted(Path(efx_dir or EFX_DIR).glob("*.json"))


def preset_names() -> list[str]:
    """The names of our own synth presets, read from sfxlab\\recipes.py."""
    import sys

    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from sfxlab import recipes

    return sorted(recipes.PRESETS)


def _is_pair(v) -> bool:
    return isinstance(v, (list, tuple)) and len(v) == 2 and all(isinstance(x, (int, float)) for x in v)


def validate(d: dict, presets=None) -> list[str]:
    """Return a list of problems; an empty list means the effect is valid."""
    errs: list[str] = []
    for k in REQUIRED_KEYS:
        if k not in d:
            errs.append(f"missing key: {k}")
    if errs:
        return errs
    if d["schema"] != SCHEMA:
        errs.append(f"schema must be {SCHEMA}")
    if d["kind"] not in KINDS:
        errs.append(f"kind must be one of {KINDS}")
    if d["build"] not in BUILDS:
        errs.append(f"build must be one of {BUILDS}")
    if not (isinstance(d["duration_s"], (int, float)) and d["duration_s"] > 0):
        errs.append("duration_s must be a positive number")
    if not (isinstance(d["fps"], int) and d["fps"] > 0):
        errs.append("fps must be a positive integer")
    for k in ("trigger", "description", "id"):
        if not (isinstance(d[k], str) and d[k].strip()):
            errs.append(f"{k} must be a non-empty string")
    if not (d["sources"] == "house choice" or (isinstance(d["sources"], list) and d["sources"])):
        errs.append('sources must be "house choice" or a non-empty list')
    still = d["still"]
    if not (isinstance(still, dict) and isinstance(still.get("t_s"), (int, float)) and isinstance(still.get("camera"), dict)):
        errs.append("still needs t_s and camera")
    elif not (0 <= still["t_s"] <= d["duration_s"] + 1e-9):
        errs.append("still.t_s must lie inside duration_s")
    p = d["particles"]
    if not isinstance(p, dict):
        errs.append("particles must be an object")
    else:
        for k in PARTICLE_KEYS:
            if k not in p:
                errs.append(f"particles missing key: {k}")
        if not errs:
            if not (_is_pair(p["velocity_mps"]) and _is_pair(p["size_m"])):
                errs.append("velocity_mps and size_m must be [lo, hi]")
            elif p["velocity_mps"][0] > p["velocity_mps"][1] or p["size_m"][0] > p["size_m"][1]:
                errs.append("velocity_mps and size_m must have lo <= hi")
            if not (isinstance(p["stretch"], (int, float)) and p["stretch"] >= 1.0):
                errs.append("particles.stretch must be a number >= 1 (streak length over width)")
            if not isinstance(p["align_to_velocity"], bool):
                errs.append("particles.align_to_velocity must be true or false")
    look = d["look"]
    if not (isinstance(look, dict) and all(k in look for k in LOOK_KEYS)):
        errs.append("look needs colour, emission_strength, alpha, soft_edge")
    elif not (isinstance(look["colour"], list) and len(look["colour"]) == 3 and all(0 <= c <= 1 for c in look["colour"])):
        errs.append("look.colour must be three values in 0..1")
    elif not 0 <= look["alpha"] <= 1:
        errs.append("look.alpha must be 0..1")
    if errs:
        return errs
    if d["build"] == "particles":
        e = d["emitter"]
        if not (isinstance(e, dict) and all(k in e for k in EMITTER_KEYS) and e["shape"] in EMITTER_SHAPES):
            errs.append(f"particle effects need an emitter with {EMITTER_KEYS} and shape in {EMITTER_SHAPES}")
        if p["count"] <= 0 or p["lifetime_s"] <= 0:
            errs.append("particle effects need count > 0 and lifetime_s > 0")
        if d["mesh"] is not None:
            errs.append("a particle effect must have mesh: null")
    else:
        m = d["mesh"]
        if not (isinstance(m, dict) and all(k in m for k in MESH_KEYS) and m["shape"] in MESH_SHAPES):
            errs.append(f"mesh effects need a mesh with {MESH_KEYS} and shape in {MESH_SHAPES}")
        if p["count"] != 0:
            errs.append("a mesh effect must have particles.count == 0")
        if d["emitter"] is not None:
            errs.append("a mesh effect must have emitter: null")
    pairing = d["paired_sfx"]
    names = list(presets) if presets is not None else preset_names()
    if pairing not in names:
        errs.append(f"paired_sfx '{pairing}' is not a preset in sfxlab\\recipes.py")
    if d["paired_sfx_seconds"] is not None and not (isinstance(d["paired_sfx_seconds"], (int, float)) and d["paired_sfx_seconds"] > 0):
        errs.append("paired_sfx_seconds must be null or positive")
    return errs


def frames(seconds: float, fps: int) -> int:
    """Seconds to a whole number of frames (at least 1 for any positive time)."""
    return max(1, int(round(seconds * fps))) if seconds > 0 else 0


def still_frame(d: dict) -> int:
    """Scene frame of the still: frame 1 is t = 0."""
    return 1 + int(round(d["still"]["t_s"] * d["fps"]))


def size_random_from_range(lo: float, hi: float) -> float:
    """size_random such that the smallest size is lo when the largest is hi (see module docstring)."""
    return 0.0 if hi <= 0 else max(0.0, min(1.0, 1.0 - lo / hi))


def map_particle_settings(d: dict) -> dict:
    """The numbers for bpy.types.ParticleSettings, as plain Python. Keys are the Blender property names."""
    p = d["particles"]
    fps = d["fps"]
    v_lo, v_hi = p["velocity_mps"]
    s_lo, s_hi = p["size_m"]
    start = 1
    end = start + frames(p["emit_window_s"], fps)
    return {
        "count": int(p["count"]),
        "frame_start": start,
        "frame_end": end,
        "lifetime": float(frames(p["lifetime_s"], fps)),
        "lifetime_random": float(p["lifetime_random"]),
        "normal_factor": (v_lo + v_hi) / 2.0,
        "factor_random": (v_hi - v_lo) / 2.0,
        "particle_size": float(s_hi),
        "size_random": size_random_from_range(s_lo, s_hi),
        "effector_gravity_weight": p["gravity_mps2"] / EARTH_G,
        "drag_factor": float(p["drag"]),
        "instance_stretch": float(p["stretch"]),
        "rotation_mode": "VEL" if p["align_to_velocity"] else "NONE",
        "seed": int(d["seed"]),
    }


def flash_envelope(t: float, peak_t: float, fall_tau: float) -> float:
    """Brightness 0..1 of a flash at time t seconds: linear rise to 1.0 at peak_t, then exponential fall with
    time constant fall_tau. Zero before t = 0."""
    if t < 0:
        return 0.0
    if t <= peak_t:
        return t / peak_t if peak_t > 0 else 1.0
    return math.exp(-(t - peak_t) / fall_tau) if fall_tau > 0 else 0.0


def star_outline(points: int, outer: float, inner: float) -> list[tuple[float, float]]:
    """2D outline of a star with `points` spikes: alternating outer and inner radius, first spike up (+y)."""
    pts = []
    for i in range(points * 2):
        r = outer if i % 2 == 0 else inner
        a = math.pi / 2 + i * math.pi / points
        pts.append((r * math.cos(a), r * math.sin(a)))
    return pts


def camera_for_still(d: dict) -> dict:
    """Camera location and look-at target for the still: in front of the origin on -Y, slightly above the target."""
    cam = d["still"]["camera"]
    dist = float(cam["distance_m"])
    tz = float(cam["target_z_m"])
    return {"location": (0.0, -dist, tz + 0.12 * dist), "target": (0.0, 0.0, tz), "lens_mm": 35.0, "sensor_mm": 36.0}
