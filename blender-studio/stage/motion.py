"""Camera motion styles: bounded drift and handheld noise on top of a shot's movement. Pure Python, no bpy.

Styles come from data\\presets\\motion-styles.json (bs.motion-styles.v1). Hard limits enforced here, whatever the
file says (orchestrator brief 2026-11-29):

* steady: the drift rate is at most 1 cm per second.
* handheld-subtle: the camera never leaves a sphere of 1 cm around its place, and its aim never turns more than
  0.3 degrees.

Offsets are in the camera's own axes (x right, y up, z back toward the viewer), in metres; rotations are small
angles about those axes in degrees. Time is (frame - first_frame) / fps.

Noise construction: each of six channels (x, y, z, pitch, yaw, roll) is a sum of `noise_terms` sines whose
frequencies are drawn from `noise_hz` and phases from the seed, with weights that add to 1, so |channel| <= 1 by
construction. The channels are scaled by bound / sqrt(3), so the Euclidean norm of the three position channels is at
most `noise_cm` and that of the three angle channels at most `noise_deg`. A given (seed, style) always gives the
same numbers (Python's random.Random is stable for an integer seed).
"""

from __future__ import annotations

import math
import random

MAX_DRIFT_CM_PER_S = 1.0
MAX_NOISE_CM = 1.0
MAX_NOISE_DEG = 0.3
DEFAULT_FPS = 24.0

# Inline copy, used only when data\presets\motion-styles.json is missing (marked unverified by presets.py).
DEFAULT_STYLES = {
    "locked": {"allow_movement": False, "drift_cm_per_s": 0.0, "noise_cm": 0.0, "noise_deg": 0.0},
    "smooth": {"allow_movement": True, "ease": "in-out", "drift_cm_per_s": 0.0, "noise_cm": 0.0, "noise_deg": 0.0},
    "steady": {"allow_movement": True, "drift_cm_per_s": 0.5, "drift_max_cm_per_s": 1.0,
               "drift_direction_camera": [1.0, 0.0, 0.0], "noise_cm": 0.0, "noise_deg": 0.0},
    "handheld-subtle": {"allow_movement": True, "drift_cm_per_s": 0.0, "noise_cm": 1.0, "noise_deg": 0.3,
                        "noise_hz": [0.4, 2.5], "noise_terms": 3},
}


def validate_style(name: str, spec: dict) -> None:
    """Raise ValueError if the style breaks a hard limit."""
    drift = float(spec.get("drift_cm_per_s", 0.0))
    if drift < 0 or drift > MAX_DRIFT_CM_PER_S:
        raise ValueError(f"motion style '{name}': drift {drift} cm/s is outside 0..{MAX_DRIFT_CM_PER_S}")
    if float(spec.get("drift_max_cm_per_s", MAX_DRIFT_CM_PER_S)) > MAX_DRIFT_CM_PER_S:
        raise ValueError(f"motion style '{name}': drift_max_cm_per_s is above {MAX_DRIFT_CM_PER_S}")
    if not 0 <= float(spec.get("noise_cm", 0.0)) <= MAX_NOISE_CM:
        raise ValueError(f"motion style '{name}': noise_cm is outside 0..{MAX_NOISE_CM}")
    if not 0 <= float(spec.get("noise_deg", 0.0)) <= MAX_NOISE_DEG:
        raise ValueError(f"motion style '{name}': noise_deg is outside 0..{MAX_NOISE_DEG}")
    if "noise_hz" in spec:
        lo, hi = spec["noise_hz"]
        if not 0 < lo <= hi:
            raise ValueError(f"motion style '{name}': noise_hz must be 0 < low <= high")


def style_from_preset(style_id: str, styles: dict) -> dict:
    table = styles.get("styles", {})
    if style_id not in table:
        raise KeyError(f"unknown motion_style '{style_id}', have {sorted(table)}")
    spec = table[style_id]
    validate_style(style_id, spec)
    return spec


def _channels(spec: dict, seed: int):
    """Six channels, each a list of (frequency_hz, phase) pairs, from the seed."""
    rng = random.Random(seed)
    lo, hi = spec.get("noise_hz", [0.4, 2.5])
    terms = int(spec.get("noise_terms", 3))
    return [[(rng.uniform(lo, hi), rng.uniform(0.0, 2.0 * math.pi)) for _ in range(terms)] for _ in range(6)]


def _channel_value(terms, t: float) -> float:
    return sum(math.sin(2.0 * math.pi * f * t + phi) for f, phi in terms) / len(terms)


def offsets(spec: dict, frames: int, fps: float = DEFAULT_FPS, seed: int = 1, first_frame: int = 1) -> list:
    """Per-frame {"frame", "t", "offset_m": (x, y, z) camera axes, "rot_deg": (pitch, yaw, roll)} for a style."""
    if frames < 1:
        raise ValueError("frames must be at least 1")
    if fps <= 0:
        raise ValueError("fps must be positive")
    drift_m_s = float(spec.get("drift_cm_per_s", 0.0)) / 100.0
    direction = spec.get("drift_direction_camera", [1.0, 0.0, 0.0])
    norm = math.sqrt(sum(c * c for c in direction)) or 1.0
    unit = [c / norm for c in direction]
    pos_amp = float(spec.get("noise_cm", 0.0)) / 100.0 / math.sqrt(3.0)
    rot_amp = float(spec.get("noise_deg", 0.0)) / math.sqrt(3.0)
    channels = _channels(spec, seed) if (pos_amp or rot_amp) else None
    rows = []
    for i in range(frames):
        t = i / fps
        off = [drift_m_s * t * u for u in unit]
        rot = [0.0, 0.0, 0.0]
        if channels:
            vals = [_channel_value(ch, t) for ch in channels]
            off = [o + pos_amp * v for o, v in zip(off, vals[:3])]
            rot = [rot_amp * v for v in vals[3:]]
        rows.append({"frame": first_frame + i, "t": t, "offset_m": tuple(off), "rot_deg": tuple(rot)})
    return rows


def small_rotation_matrix(rot_deg):
    """Rotation whose axis-angle vector is (pitch, yaw, roll) degrees about the camera's x, y, z axes (Rodrigues).

    The rotation angle is exactly the Euclidean norm of the vector, so the 0.3 degree bound on the norm is a bound
    on the real turn of the camera, not just a first-order estimate.
    """
    v = [math.radians(c) for c in rot_deg]
    theta = math.sqrt(sum(c * c for c in v))
    if theta < 1e-15:
        return ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    x, y, z = (c / theta for c in v)
    c, s, t = math.cos(theta), math.sin(theta), 1.0 - math.cos(theta)
    return (
        (t * x * x + c, t * x * y - s * z, t * x * z + s * y),
        (t * x * y + s * z, t * y * y + c, t * y * z - s * x),
        (t * x * z - s * y, t * y * z + s * x, t * z * z + c),
    )
