"""Secondary motion (jiggle) as a damped spring that follows a driver's motion. Pure Python, tested without Blender.

A spring follows a target series x_target[n] (degrees, one value per frame):

    x'' = w^2 * (gain * target - x) - 2 * zeta * w * x'      w = 2 * pi * freq_hz

Integrated with semi-implicit Euler in substeps, so the presets stay stable at 24 fps. Zeta below 1 gives overshoot
and a wobble; zeta of 1 is critically damped (no overshoot); the output is clamped to +-limit_deg.

Presets are JSON files in data/jiggle (schema bs.jiggle.v1). They are house choices, to be judged by eye. A preset never
says what a part is made of: a hair tuft, a cape, a tail and a belly all use the same maths with different numbers.
"""

import json
import math
from pathlib import Path

SCHEMA = "bs.jiggle.v1"
SUBSTEPS = 8
MAX_LIMIT_DEG = 90.0
REQUIRED = ("schema", "id", "freq_hz", "zeta", "gain", "limit_deg")


class JiggleError(ValueError):
    pass


def validate(preset) -> dict:
    """Raise JiggleError if the preset breaks the schema; return it otherwise."""
    if not isinstance(preset, dict):
        raise JiggleError("a jiggle preset must be a JSON object")
    for key in REQUIRED:
        if key not in preset:
            raise JiggleError(f"{preset.get('id', '?')}: missing {key}")
    if preset["schema"] != SCHEMA:
        raise JiggleError(f"{preset['id']}: schema must be {SCHEMA}")
    freq, zeta = float(preset["freq_hz"]), float(preset["zeta"])
    gain, limit = float(preset["gain"]), float(preset["limit_deg"])
    if not 0.2 <= freq <= 6.0:
        raise JiggleError(f"{preset['id']}: freq_hz must be 0.2 to 6.0 (higher and the substeps are not enough)")
    if not 0.0 <= zeta <= 1.5:
        raise JiggleError(f"{preset['id']}: zeta must be 0 to 1.5")
    if not 0.0 <= gain <= 2.0:
        raise JiggleError(f"{preset['id']}: gain must be 0 to 2")
    if not 0.0 < limit <= MAX_LIMIT_DEG:
        raise JiggleError(f"{preset['id']}: limit_deg must be above 0 and at most {MAX_LIMIT_DEG:g}")
    return preset


def load_preset(path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return validate(data)


def follow(target, fps, freq_hz, zeta, gain=1.0, limit_deg=MAX_LIMIT_DEG):
    """The spring's response to the target series, one value per frame, same length as the target.

    The spring starts at rest on the first target value (gain * target[0]), so a rest pose does not jump at frame 0."""
    if not target:
        return []
    w = 2.0 * math.pi * float(freq_hz)
    dt = 1.0 / float(fps) / SUBSTEPS
    if w * dt >= 1.0:
        raise JiggleError("freq_hz is too high for this fps and SUBSTEPS (the spring would not be stable)")
    limit = float(limit_deg)
    x = float(gain) * float(target[0])
    v = 0.0
    out = [max(-limit, min(limit, x))]
    for n in range(1, len(target)):
        goal = float(gain) * float(target[n])
        for _ in range(SUBSTEPS):
            acc = w * w * (goal - x) - 2.0 * float(zeta) * w * v
            v += acc * dt
            x += v * dt
        out.append(max(-limit, min(limit, x)))
    return out


def peak(series):
    """(largest absolute value, index of it). (0.0, 0) for an empty or all-zero series."""
    if not series:
        return 0.0, 0
    idx = max(range(len(series)), key=lambda i: abs(series[i]))
    return abs(series[idx]), idx


def overshoot_ratio(target, response) -> float:
    """How far the response goes past the target's own final value, as a share of the target's step. 0 for no overshoot."""
    if not target or not response:
        return 0.0
    step = float(target[-1]) - float(target[0])
    if abs(step) < 1e-9:
        return 0.0
    if step > 0:
        past = max(response) - float(target[-1])
    else:
        past = float(target[-1]) - min(response)
    return max(0.0, past) / abs(step)
