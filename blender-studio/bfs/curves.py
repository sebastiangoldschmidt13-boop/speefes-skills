"""JSON curve maths, pure Python so it can be unit tested without Blender.

Reads the two schemas in CONTRACT.md and turns them into lists of (frame, value) keys.

mouth: {"schema":"bfs.anim-curve.v1","fps":24,"frames":N,"duration_s":x,"jaw_open":[0..1 per frame],
        "round":[0..1 per frame],"source":"file.wav","backend":"sapi"}
idle:  {"schema":"bfs.idle.v1","fps":24,"frames":N,"breath":[...],"head_yaw_deg":[...],
        "head_pitch_deg":[...],"blinks":[frame numbers],"seed":1}

Sign conventions used when the keys are applied to a character that faces -Y:
  head yaw   positive = the head turns to the character's left
  head pitch positive = the head looks up
  jaw        positive = the mouth opens (jaw_open 1.0 is `jaw_max_deg` degrees)
Blink frame numbers in the idle file are curve frames (0 based, like the arrays).
"""

import json
from pathlib import Path

MOUTH_SCHEMA = "bfs.anim-curve.v1"
IDLE_SCHEMA = "bfs.idle.v1"


class CurveError(ValueError):
    pass


def load_json(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _need_list(data, key, frames):
    values = data.get(key)
    if not isinstance(values, list):
        raise CurveError(f"'{key}' must be a list")
    if len(values) != frames:
        raise CurveError(f"'{key}' has {len(values)} values but frames is {frames}")
    for v in values:
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            raise CurveError(f"'{key}' holds a non-number: {v!r}")
    return [float(v) for v in values]


def _common(data, schema):
    if not isinstance(data, dict):
        raise CurveError("a curve file must hold a JSON object")
    if data.get("schema") != schema:
        raise CurveError(f"schema must be {schema!r}, got {data.get('schema')!r}")
    fps = data.get("fps")
    frames = data.get("frames")
    if not isinstance(fps, (int, float)) or fps <= 0:
        raise CurveError("fps must be a positive number")
    if not isinstance(frames, int) or isinstance(frames, bool) or frames < 1:
        raise CurveError("frames must be a positive whole number")
    return float(fps), frames


def validate_mouth(data) -> dict:
    fps, frames = _common(data, MOUTH_SCHEMA)
    jaw = _need_list(data, "jaw_open", frames)
    rnd = _need_list(data, "round", frames) if "round" in data else [0.0] * frames
    return {"fps": fps, "frames": frames, "jaw_open": jaw, "round": rnd}


def validate_idle(data) -> dict:
    fps, frames = _common(data, IDLE_SCHEMA)
    out = {"fps": fps, "frames": frames}
    out["breath"] = _need_list(data, "breath", frames) if "breath" in data else [0.0] * frames
    out["head_yaw_deg"] = _need_list(data, "head_yaw_deg", frames) if "head_yaw_deg" in data else [0.0] * frames
    out["head_pitch_deg"] = _need_list(data, "head_pitch_deg", frames) if "head_pitch_deg" in data else [0.0] * frames
    blinks = data.get("blinks", [])
    if not isinstance(blinks, list) or any((not isinstance(b, int)) or isinstance(b, bool) or b < 0 for b in blinks):
        raise CurveError("'blinks' must be a list of whole frame numbers, 0 or more")
    out["blinks"] = sorted(set(b for b in blinks if b < frames))
    return out


def clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


# ---- value maps -------------------------------------------------------------------------------

DEFAULT_MAX_JAW_DEG = 8.0
"""Hard ceiling for any jaw angle that reaches a rig (apply_curves --max-jaw-deg default).

Why 8: on the blocky head (jaw block 0.45 m wide and deep, 0.225 m high) the front edge of the jaw drops
depth/2 * sin(angle) = 0.228 m * sin(8 deg) = 0.032 m at 8 degrees but 0.082 m at 21 degrees, which pulled the
whole lower head block away from the skull in the pilot (PILOT_SC01_SH010 frame 8)."""


def effective_jaw_max(jaw_max_deg=22.0, max_jaw_deg=None) -> float:
    """The angle that jaw_open = 1.0 maps to: `jaw_max_deg`, but never above the ceiling `max_jaw_deg`.

    Lowering the scale (not just clipping) keeps the shape of the mouth curve: 0.5 stays half of 1.0."""
    if max_jaw_deg is None:
        return float(jaw_max_deg)
    if max_jaw_deg < 0:
        raise CurveError("max_jaw_deg must be 0 or more")
    return float(min(jaw_max_deg, max_jaw_deg))


def cap_jaw(angles, max_jaw_deg) -> list:
    """Clamp every jaw angle to 0..max_jaw_deg. A last line of defence: no value can pass the ceiling."""
    if max_jaw_deg < 0:
        raise CurveError("max_jaw_deg must be 0 or more")
    return [clamp(a, 0.0, float(max_jaw_deg)) for a in angles]


def jaw_angles(mouth, jaw_max_deg=22.0, max_jaw_deg=None) -> list:
    """Jaw rotation in degrees per curve frame: jaw_open (clamped 0..1) times the effective scale.

    The scale is `jaw_max_deg`, lowered to `max_jaw_deg` when that ceiling is given (None = no ceiling,
    the old behaviour). The result is also clamped to the ceiling, so no input can pass it."""
    m = validate_mouth(mouth) if "schema" in mouth else mouth
    scale = effective_jaw_max(jaw_max_deg, max_jaw_deg)
    angles = [clamp(v, 0.0, 1.0) * scale for v in m["jaw_open"]]
    return angles if max_jaw_deg is None else cap_jaw(angles, max_jaw_deg)


# ---- mouth strip (blocky base) ----------------------------------------------------------------
#
# The blocky base keeps its head in ONE piece. Its mouth is a dark strip on the front face of the head. The strip
# opens by growing downward, its top edge fixed to the face: that is the `mouth_open` shape key on the head mesh
# (value 0 = closed line, value 1 = fully open), which is the same as scaling the strip's height about its top edge.
# No block of the head moves, so there is no seam.

MOUTH_CLOSED_H_M = 0.008
MOUTH_OPEN_H_M = 0.04
"""Strip height in metres at mouth_open 0 (closed) and at mouth_open 1 (the peak).

HOUSE CHOICE, to be judged by eye. They are not measured from any reference and not taken from a source.
Why these numbers: the blocky head is 0.45 m wide, and at the pilot's MCU framing (35 mm lens, head about 342 px
wide at 1280 x 720) 0.04 m is about 30 px, a clearly open mouth that still leaves about 0.10 m of face between
the open strip and the chin (the strip's top edge is 0.144 m above it). 0.008 m (about 6 px) is a thin dark line, so a closed mouth is still drawn; a strip
of height 0 would make the mouth vanish and would leave degenerate faces. The owner asked for about 0.04 m at the
peak; the closed height is this build's own choice."""


def mouth_strip_height_m(value, closed_m=MOUTH_CLOSED_H_M, open_m=MOUTH_OPEN_H_M) -> float:
    """Height in metres of the mouth strip for a mouth value (jaw_open, 0..1). Linear, clamped to the range.

    value <= 0 gives `closed_m`, value >= 1 gives `open_m`; nothing outside 0..1 can make the strip taller than
    `open_m` or shorter than `closed_m`. NaN is refused."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        raise CurveError(f"mouth value must be a number, got {value!r}")
    if closed_m < 0 or open_m < closed_m:
        raise CurveError("need 0 <= closed_m <= open_m")
    return float(closed_m + clamp(float(value), 0.0, 1.0) * (open_m - closed_m))


def mouth_open_value(height_m, closed_m=MOUTH_CLOSED_H_M, open_m=MOUTH_OPEN_H_M) -> float:
    """Inverse of mouth_strip_height_m: the 0..1 shape key value for a strip height, clamped to the range."""
    if open_m <= closed_m:
        raise CurveError("open_m must be larger than closed_m")
    return float(clamp((float(height_m) - closed_m) / (open_m - closed_m), 0.0, 1.0))


def mouth_strip_heights(mouth, closed_m=MOUTH_CLOSED_H_M, open_m=MOUTH_OPEN_H_M) -> list:
    """Strip height in metres per curve frame for a mouth curve (jaw_open per frame)."""
    m = validate_mouth(mouth) if "schema" in mouth else mouth
    return [mouth_strip_height_m(v, closed_m, open_m) for v in m["jaw_open"]]


def head_angles(idle, yaw_scale=1.0, pitch_scale=1.0):
    """(yaw degrees list, pitch degrees list), left positive for yaw, up positive for pitch."""
    i = idle if "schema" not in idle else validate_idle(idle)
    return [v * yaw_scale for v in i["head_yaw_deg"]], [v * pitch_scale for v in i["head_pitch_deg"]]


def breath_angles(idle, breath_deg=1.0) -> list:
    i = idle if "schema" not in idle else validate_idle(idle)
    return [v * breath_deg for v in i["breath"]]


def blink_keys(blinks, frames, close=2, hold=1, open_=3) -> list:
    """Keys (curve_frame, value 0..1) for a blink shape key.

    One blink at frame f: value 0 at f - close, 1 at f, 1 at f + hold, 0 at f + hold + open_.
    Keys are clipped to 0..frames-1 (keys that fall outside are moved to the edge), merged when
    two blinks overlap (the larger value wins), and sorted."""
    keys = {}
    for f in blinks:
        pts = [(f - close, 0.0), (f, 1.0), (f + hold, 1.0), (f + hold + open_, 0.0)]
        for frame, value in pts:
            frame = int(clamp(frame, 0, frames - 1))
            keys[frame] = max(keys.get(frame, 0.0), value)
    return sorted(keys.items())


# ---- timing -----------------------------------------------------------------------------------

def to_scene_frame(curve_frame, curve_fps, scene_fps, start_frame=1) -> int:
    """Curve frame 0 lands on start_frame. Other fps are resampled by ratio, rounded to a whole frame."""
    return start_frame + int(round(curve_frame * scene_fps / curve_fps))


def keep_indices(values, eps=0.05) -> list:
    """Indices worth keying so that straight lines between them stay within `eps` of every value.

    Always keeps the first and last index. Iterative Ramer-Douglas-Peucker on (index, value)."""
    n = len(values)
    if n <= 2:
        return list(range(n))
    keep = {0, n - 1}
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        va, vb = values[a], values[b]
        worst, worst_i = -1.0, None
        for i in range(a + 1, b):
            t = (i - a) / (b - a)
            err = abs(values[i] - (va + (vb - va) * t))
            if err > worst:
                worst, worst_i = err, i
        if worst > eps:
            keep.add(worst_i)
            stack.append((a, worst_i))
            stack.append((worst_i, b))
    return sorted(keep)


def keys_from_values(values, curve_fps, scene_fps, start_frame=1, eps=0.05) -> list:
    """[(scene_frame, value)] for a per-frame list, thinned with keep_indices.
    When two curve frames land on one scene frame the later one wins."""
    out = {}
    for i in keep_indices(values, eps):
        out[to_scene_frame(i, curve_fps, scene_fps, start_frame)] = values[i]
    return sorted(out.items())


def plan(mouth=None, idle=None, scene_fps=24.0, start_frame=1, jaw_max_deg=22.0, breath_deg=1.0, eps_deg=0.4,
         max_jaw_deg=None):
    """Everything apply_curves keys, as plain data. Either input may be None.

    `max_jaw_deg` is the jaw ceiling in degrees (apply_curves passes DEFAULT_MAX_JAW_DEG); None means no ceiling.

    Returns {'jaw': [(frame, deg)], 'head_yaw': [...], 'head_pitch': [...], 'breath': [...],
             'blink': [(frame, 0..1)], 'end_frame': int}"""
    result = {"jaw": [], "head_yaw": [], "head_pitch": [], "breath": [], "blink": [], "end_frame": start_frame}
    if mouth is not None:
        m = validate_mouth(mouth)
        # the thinning tolerance shrinks with the scale, so a lower ceiling keeps the same relative accuracy
        jaw_eps = eps_deg * (effective_jaw_max(jaw_max_deg, max_jaw_deg) / jaw_max_deg) if jaw_max_deg > 0 else eps_deg
        result["jaw"] = keys_from_values(jaw_angles(m, jaw_max_deg, max_jaw_deg), m["fps"], scene_fps, start_frame,
                                         max(jaw_eps, 1e-6))
    if idle is not None:
        i = validate_idle(idle)
        yaw, pitch = head_angles(i)
        result["head_yaw"] = keys_from_values(yaw, i["fps"], scene_fps, start_frame, eps_deg)
        result["head_pitch"] = keys_from_values(pitch, i["fps"], scene_fps, start_frame, eps_deg)
        result["breath"] = keys_from_values(breath_angles(i, breath_deg), i["fps"], scene_fps, start_frame, eps_deg * 0.5)
        bk = blink_keys(i["blinks"], i["frames"])
        result["blink"] = sorted({to_scene_frame(f, i["fps"], scene_fps, start_frame): v for f, v in bk}.items())
    ends = [k[-1][0] for k in (result["jaw"], result["head_yaw"], result["head_pitch"], result["breath"], result["blink"]) if k]
    result["end_frame"] = max(ends) if ends else start_frame
    return result
