"""Wind and waves as seeded, bounded series. Pure Python, tested without Blender.

Wind (data/wind, bs.wind.v1): a steady strength with smooth gusts. The same seed gives the same gusts.
    strength_series  force-field strength per frame (for cloth and hair), never below 0
    sway_series      a bone angle per frame in degrees, between 0 and sway_deg, for the jiggle spring to follow
Waves on bones (data/waves, bs.wave.v1): a travelling wave along a chain; each bone further along lags behind.
Water (data/water, bs.water.v1): settings for the ocean surface that bfs/blender/build_water.py makes.
"""

import json
import math
import random
from pathlib import Path

WIND_SCHEMA = "bs.wind.v1"
WAVE_SCHEMA = "bs.wave.v1"
WATER_SCHEMA = "bs.water.v1"
RANGES = {
    WIND_SCHEMA: {"strength": (0.0, 2000.0), "gust": (0.0, 1.0), "period_s": (0.2, 60.0), "noise": (0.0, 10.0),
                  "sway_deg": (0.0, 60.0)},
    WAVE_SCHEMA: {"amp_deg": (0.0, 60.0), "freq_hz": (0.05, 6.0), "wavelength_bones": (1.0, 100.0),
                  "growth": (0.0, 3.0)},
    WATER_SCHEMA: {"size_m": (1.0, 1000.0), "resolution": (2, 14), "wave_scale": (0.0, 20.0),
                   "choppiness": (0.0, 4.0), "wind_velocity": (0.1, 100.0), "time_rate": (0.0, 5.0)},
}


class WindError(ValueError):
    pass


def validate(preset, schema) -> dict:
    if not isinstance(preset, dict) or preset.get("schema") != schema:
        raise WindError(f"schema must be {schema}")
    for key, (lo, hi) in RANGES[schema].items():
        v = preset.get(key)
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not lo <= v <= hi:
            raise WindError(f"{preset.get('id', '?')}: {key} must be {lo:g} to {hi:g}")
    if schema == WIND_SCHEMA:
        d = preset.get("direction")
        if not (isinstance(d, list) and len(d) == 3) or math.sqrt(sum(c * c for c in d)) < 1e-6:
            raise WindError(f"{preset['id']}: direction must be a non-zero [x, y, z]")
    if schema == WAVE_SCHEMA and preset.get("axis") not in ("x", "y", "z"):
        raise WindError(f"{preset['id']}: axis must be x, y or z")
    return preset


def load(path, schema) -> dict:
    return validate(json.loads(Path(path).read_text(encoding="utf-8")), schema)


def _gust_shape(seed, period_s):
    """A smooth function of time in -1..1: three sines with seeded phases and slightly unrelated periods."""
    rng = random.Random(seed)
    parts = [(1.0, 1.0), (0.5, 2.3), (0.25, 4.7)]
    phases = [rng.uniform(0, 2 * math.pi) for _ in parts]
    total = sum(w for w, _ in parts)
    return lambda t: sum(w * math.sin(2 * math.pi * f * t / period_s + p) for (w, f), p in zip(parts, phases)) / total


def strength_series(preset, frames, fps, seed=1) -> list:
    validate(preset, WIND_SCHEMA)
    g = _gust_shape(seed, preset["period_s"])
    return [max(0.0, preset["strength"] * (1.0 + preset["gust"] * g(n / fps))) for n in range(frames)]


def sway_series(preset, frames, fps, seed=1) -> list:
    """Degrees, 0 to sway_deg: calm air gives a small push, a gust pushes further."""
    validate(preset, WIND_SCHEMA)
    g = _gust_shape(seed, preset["period_s"])
    top = 1.0 + preset["gust"]
    return [preset["sway_deg"] * max(0.0, 1.0 + preset["gust"] * g(n / fps)) / top for n in range(frames)]


def wave_angle(preset, index, count, t) -> float:
    """Degrees for bone `index` (0 is nearest the root) of `count` bones at time t seconds."""
    share = ((index + 1) / count) ** preset["growth"]
    phase = 2 * math.pi * (preset["freq_hz"] * t - index / preset["wavelength_bones"])
    return preset["amp_deg"] * share * math.sin(phase)


def wave_series(preset, count, frames, fps) -> list:
    """One list of degrees per bone, frames long."""
    validate(preset, WAVE_SCHEMA)
    if count < 1:
        raise WindError("a wave needs at least one bone")
    return [[wave_angle(preset, i, count, n / fps) for n in range(frames)] for i in range(count)]
