"""One acted performance filmed by smooth camera shots with planned transitions, effects tied to the sword and floor.

    python -m bfs.take check    --take <take.json>                      camera smoothness and file checks
    python -m bfs.take build    --take <take.json>                      the Blender scene (with the in-scene checks)
    python -m bfs.take render   --take <take.json> --preset preview|final [--frames 1,60,90]
    python -m bfs.take assemble --take <take.json> --preset preview|final [--audio <wav>] [--label x]

A take (bs.take.v1) says everything in one place: "assets" (character, set, sword), the "camera" (a list of "shots",
each with its own keys: pos, look, lens, fstop, and how it comes "in": cut, whip, flash, match or push), "body" channels, "hands" and "feet" targets, the "sword" path (grip place and blade direction), a "mood"
plan, "lights", "world", "vfx" and "grade". Times are seconds. This file is the maths and the commands (pure Python,
tested); bfs\\blender\\take_build.py makes the scene and bfs\\blender\\take_render.py renders it.

Why: shots that were each animated on their own started and stopped, held a pose and cut between unrelated poses,
which read as jerks and random cuts. Here the performance never stops; a cut only changes where it is seen from, and
the camera is already moving when a shot starts and still moving when it ends.
"""

import argparse
import bisect
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import blender_run, deliver, grade as grading, paths, saveguard

SCHEMA = "bs.take.v1"
FREE_FLOOR_GB = 3.0
PRESETS = {"preview": {"scale": 0.4444, "engine": "eevee", "samples": 8, "quality": 80},
           "check": {"scale": 1.0, "engine": "cycles", "samples": 96, "quality": 95},
           "final": {"scale": 1.0, "engine": "cycles", "samples": 96, "quality": 95}}
# camera limits per second: faster than these reads as a jerk or a cut
LIMITS = {"speed": 9.0, "accel": 22.0, "turn": 150.0, "turn_accel": 520.0}
SHARPEN = "unsharp=5:5:0.45:5:5:0.0"
LOUDNESS_LUFS = -14.0            # what players expect; a quieter film sounds broken next to others


TRANSITIONS = ("cut", "action", "match", "push", "whip", "flash")


class TakeError(ValueError):
    pass


# ---- small vector maths ---------------------------------------------------------------------------

def add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def mul(a, s):
    return tuple(x * s for x in a)


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def length(a):
    return math.sqrt(dot(a, a))


def unit(a):
    n = length(a)
    if n < 1e-9:
        raise TakeError(f"a direction of no length: {a}")
    return mul(a, 1.0 / n)


# ---- smooth curves --------------------------------------------------------------------------------

def _slopes_monotone(ts, vs):
    """Fritsch-Carlson slopes: smooth through the keys, never overshooting, flat where two keys are equal."""
    n = len(ts)
    d = [(vs[i + 1] - vs[i]) / (ts[i + 1] - ts[i]) for i in range(n - 1)]
    m = [0.0] * n
    for i in range(1, n - 1):
        if d[i - 1] * d[i] > 0:
            w1, w2 = 2 * (ts[i + 1] - ts[i]) + (ts[i] - ts[i - 1]), (ts[i + 1] - ts[i]) + 2 * (ts[i] - ts[i - 1])
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    return m                                            # both ends at rest


def _slopes_natural(ts, vs, moving_ends=False):
    """Slopes of the natural cubic spline (continuous acceleration). The ends are at rest, or, with `moving_ends`, left
    free so the value is already changing at the first key and still changing at the last."""
    n = len(ts)
    h = [ts[i + 1] - ts[i] for i in range(n - 1)]
    a, b, c, r = [0.0] * n, [1.0] * n, [0.0] * n, [0.0] * n
    if moving_ends:
        b[0], c[0], r[0] = 2.0, 1.0, 3 * (vs[1] - vs[0]) / h[0]
        a[-1], b[-1], r[-1] = 1.0, 2.0, 3 * (vs[-1] - vs[-2]) / h[-1]
    for i in range(1, n - 1):
        a[i], b[i], c[i] = h[i], 2 * (h[i - 1] + h[i]), h[i - 1]
        r[i] = 3 * (h[i] * (vs[i] - vs[i - 1]) / h[i - 1] + h[i - 1] * (vs[i + 1] - vs[i]) / h[i])
    for i in range(1, n):
        w = a[i] / b[i - 1]
        b[i] -= w * c[i - 1]
        r[i] -= w * r[i - 1]
    m = [0.0] * n
    m[-1] = r[-1] / b[-1]
    for i in range(n - 2, -1, -1):
        m[i] = (r[i] - c[i] * m[i + 1]) / b[i]
    return m


class Curve:
    """A value over time through keys [(t, number or list)]. kind "monotone" (acting), "natural" (at rest at both
    ends) or "flow" (moving at both ends: a camera shot)."""

    def __init__(self, keys, kind="monotone"):
        if not keys:
            raise TakeError("a curve needs at least one key")
        self.ts = [float(t) for t, _ in keys]
        if any(b <= a for a, b in zip(self.ts, self.ts[1:])):
            raise TakeError(f"key times must rise: {self.ts}")
        values = [v if isinstance(v, (list, tuple)) else [v] for _, v in keys]
        self.scalar = not isinstance(keys[0][1], (list, tuple))
        self.parts = [[float(v[i]) for v in values] for i in range(len(values[0]))]
        slopes = {"natural": _slopes_natural, "monotone": _slopes_monotone,
                  "flow": lambda a, b: _slopes_natural(a, b, True)}[kind]
        self.slopes = [slopes(self.ts, p) if len(self.ts) > 1 else [0.0] for p in self.parts]

    def __call__(self, t):
        ts = self.ts
        if t <= ts[0] or len(ts) == 1:
            out = [p[0] for p in self.parts]
        elif t >= ts[-1]:
            out = [p[-1] for p in self.parts]
        else:
            i = bisect.bisect_right(ts, t) - 1
            h = ts[i + 1] - ts[i]
            s = (t - ts[i]) / h
            s2, s3 = s * s, s * s * s
            out = [(2 * s3 - 3 * s2 + 1) * p[i] + (s3 - 2 * s2 + s) * h * m[i] + (-2 * s3 + 3 * s2) * p[i + 1]
                   + (s3 - s2) * h * m[i + 1] for p, m in zip(self.parts, self.slopes)]
        return out[0] if self.scalar else tuple(out)


def curve_of(keys, field, default=None, kind="monotone"):
    """A Curve of `field` from [{"t": .., field: ..}]; keys without the field are left out."""
    found = [(k["t"], k[field]) for k in keys if field in k]
    if not found:
        if default is None:
            raise TakeError(f"no key gives {field!r}")
        found = [(0.0, default)]
    return Curve(found, kind)


def smooth(values, sigma, extend=False):
    """A Gaussian low-pass over samples; sigma in samples. Past the ends the values are held, or, with `extend`, carried
    on at the same speed (so a moving shot does not slow down at its edges)."""
    if sigma <= 0 or len(values) < 3:
        return list(values)
    reach = int(3 * sigma) + 1
    weights = [math.exp(-0.5 * (k / sigma) ** 2) for k in range(-reach, reach + 1)]
    total = sum(weights)
    n = len(values)

    def at(j):
        if 0 <= j < n:
            return values[j]
        edge, inner = (0, 1) if j < 0 else (n - 1, n - 2)
        return values[edge] + (values[edge] - values[inner]) * abs(j - edge) if extend else values[edge]
    return [sum(w * at(i + k) for k, w in zip(range(-reach, reach + 1), weights)) / total for i in range(n)]


# ---- the take ---------------------------------------------------------------------------------------

def load(path) -> dict:
    return validate(json.loads(Path(path).read_text(encoding="utf-8")))


def validate(take) -> dict:
    if not isinstance(take, dict) or take.get("schema") != SCHEMA:
        raise TakeError(f"schema must be {SCHEMA}")
    for key in ("code", "version", "fps", "seconds", "resolution", "assets", "camera", "sword", "hands", "feet"):
        if key not in take:
            raise TakeError(f"the take has no {key!r}")
    if not 12 <= take["fps"] <= 120:
        raise TakeError("fps is 12 to 120")
    if not 0.3 <= take["seconds"] <= 600:
        raise TakeError("seconds is 0.3 to 600")
    first = take.get("film_first", 1)                       # the film frame this take starts at, when it is a part
    if not isinstance(first, int) or first < 1:
        raise TakeError("film_first is a film frame number from 1")
    for key in ("character", "set", "sword"):
        if key not in take["assets"]:
            raise TakeError(f"assets has no {key!r}")
    camera = take["camera"]
    listed = camera.get("shots") or [{"from_s": 0.0, "keys": camera.get("keys", [])}]
    starts = [s.get("from_s") for s in listed]
    if starts[0] != 0.0 or any(not isinstance(v, (int, float)) for v in starts) \
            or any(b - a < 0.3 for a, b in zip(starts, starts[1:] + [take["seconds"]])):
        raise TakeError(f"shots start at 0, follow one another and last 0.3 s or more: {starts}")
    for shot in listed:
        keys = shot.get("keys", [])
        if len(keys) < 2:
            raise TakeError("every camera shot needs at least two keys")
        way = shot.get("in", {}).get("type", "cut")
        if way not in TRANSITIONS:
            raise TakeError(f"a shot comes in with {', '.join(TRANSITIONS)}, not {way!r}")
        for k in keys:
            if not all(f in k for f in ("t", "pos", "look")):
                raise TakeError(f"a camera key needs t, pos and look: {k}")
            if length(sub(k["look"], k["pos"])) < 0.2:
                raise TakeError(f"the camera is on its own target at t={k['t']}")
    for part in ("sword", "hands", "feet"):
        if not take[part]:
            raise TakeError(f"{part} is empty")
    others = take.get("partners", [])
    if not isinstance(others, list):
        raise TakeError("partners is a list of other characters who act in the take")
    for n, partner in enumerate(others, 1):
        missing = [k for k in ("character", "face_map", "hands", "feet") if not isinstance(partner, dict) or not partner.get(k)]
        if missing:
            raise TakeError(f"partner {n} needs {', '.join(missing)}")
        for part in ("hands", "feet"):
            for side in ("L", "R"):
                if not partner[part].get(side):
                    raise TakeError(f"partner {n}: {part} {side} is empty")
        if any(k.get("grab", 0.0) for keys in partner["hands"].values() for k in keys):
            raise TakeError(f"partner {n}: only the first character may grab the sword")
    shutter = take.get("shutter", 0.4)
    if not isinstance(shutter, (int, float)) or not 0.0 <= shutter <= 1.0:
        raise TakeError("shutter (motion blur) is 0 to 1")
    return take


def partner_spec(take, partner) -> dict:
    """The take as seen by one partner: the same clock, that partner's own body, limbs, face and mood."""
    own = {key: value for key, value in take.items() if key not in ("body", "mood", "expressions", "blinks", "partners")}
    own.update(body=partner.get("body", {}), hands=partner["hands"], feet=partner["feet"],
               expressions=partner.get("expressions", []), mood=partner.get("mood"), blinks=partner.get("blinks", []))
    return own


def frame_count(take) -> int:
    return int(round(take["seconds"] * take["fps"]))


def time_of(take, frame) -> float:
    return (frame - 1) / take["fps"]


def shots(take) -> list:
    """[{first, last, keys, in}] with frame numbers; a camera with plain "keys" is one shot."""
    camera, fps, count = take["camera"], take["fps"], frame_count(take)
    listed = camera.get("shots") or [{"from_s": 0.0, "keys": camera["keys"]}]
    firsts = [1 + int(round(s["from_s"] * fps)) for s in listed]
    return [{"first": first, "last": (firsts[i + 1] - 1) if i + 1 < len(firsts) else count, "keys": s["keys"],
             "in": s.get("in", {"type": "cut"})} for i, (first, s) in enumerate(zip(firsts, listed))]


def cuts(take) -> list:
    """The first frame of every shot after the first."""
    return [s["first"] for s in shots(take)[1:]]


def _turned(view, degrees):
    """The look point swung about the upright axis through the camera."""
    a = math.radians(degrees)
    x, y, z = sub(view["look"], view["pos"])
    return add(view["pos"], (x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a), z))


def camera_path(take) -> list:
    """[{pos, look, lens, fstop, roll, shot, whip, flash}] for every frame. Each shot is its own smooth curve, already
    moving at both ends; "whip" turns out of one shot and into the next in the same direction, "flash" brightens
    around the cut (in stops of exposure)."""
    fps = take["fps"]
    sigma = float(take["camera"].get("smooth_s", 0.1)) * fps
    listed = shots(take)
    out = []
    for index, shot in enumerate(listed):
        keys = shot["keys"]
        times = [time_of(take, f) for f in range(shot["first"], shot["last"] + 1)]
        columns = {}
        for name, default in (("pos", None), ("look", None), ("lens", 35.0), ("fstop", 4.0), ("roll", 0.0)):
            curve = curve_of(keys, name, default, kind="flow" if len(keys) > 1 else "monotone")
            raw = [curve(t) for t in times]
            if default is None:
                columns[name] = list(zip(*(smooth([r[i] for r in raw], sigma, True) for i in range(3))))
            else:
                columns[name] = smooth(raw, sigma, True)
        for i in range(len(times)):
            view = {name: columns[name][i] for name in columns}
            view.update(shot=index, whip=0.0, flash=0.0)
            out.append(view)
    for index, shot in enumerate(listed[1:], 1):
        way, cut = shot["in"], shot["first"]
        if way["type"] == "whip":
            half, swing = max(2, int(round(way.get("over_s", 0.2) * fps))), float(way.get("yaw_deg", 40.0))
            for k in range(half):
                share = ((k + 1) / half) ** 3
                before, after = cut - half + k, cut + half - 1 - k       # frames counted from 1
                for frame, angle in ((before, swing * share), (after, -swing * share)):
                    if 1 <= frame <= len(out):
                        view = out[frame - 1]
                        view["look"], view["whip"] = _turned(view, angle), angle
        elif way["type"] == "flash":
            half, power = max(1, int(round(way.get("over_s", 0.12) * fps))), float(way.get("stops", 2.6))
            for frame in range(cut - half, cut + half + 1):
                if 1 <= frame <= len(out):
                    reach = 1.0 - abs(frame - cut + 0.5) / (half + 0.5)
                    out[frame - 1]["flash"] = max(out[frame - 1]["flash"], power * max(0.0, reach) ** 1.5)
    return out


def smoothness(path, fps) -> dict:
    """Worst camera speed (m/s), acceleration, view turning speed (deg/s) and turning acceleration inside the shots,
    with frames. The jump at a cut and the turn of a planned whip are not counted."""
    series = {"speed": [], "accel": [], "turn": [], "turn_accel": []}
    start = 0
    while start < len(path):
        end = start
        while end + 1 < len(path) and path[end + 1].get("shot") == path[start].get("shot"):
            end += 1
        part = path[start:end + 1]
        pos = [p["pos"] for p in part]
        view = [unit(sub(p["look"], p["pos"])) for p in part]
        calm = [not p.get("whip") for p in part]
        velocity = [mul(sub(b, a), fps) for a, b in zip(pos, pos[1:])]
        series["speed"] += [(length(v), start + i + 1) for i, v in enumerate(velocity)]
        series["accel"] += [(length(sub(b, a)) * fps, start + i + 2)
                            for i, (a, b) in enumerate(zip(velocity, velocity[1:]))]
        turn = [(math.degrees(math.acos(max(-1.0, min(1.0, dot(a, b))))) * fps, calm[i] and calm[i + 1])
                for i, (a, b) in enumerate(zip(view, view[1:]))]
        series["turn"] += [(v if ok else 0.0, start + i + 1) for i, (v, ok) in enumerate(turn)]
        series["turn_accel"] += [(abs(b[0] - a[0]) * fps if a[1] and b[1] else 0.0, start + i + 2)
                                 for i, (a, b) in enumerate(zip(turn, turn[1:]))]
        start = end + 1
    out = {}
    for name, rows in series.items():
        worst, frame = max(rows) if rows else (0.0, 0)
        out[name] = {"worst": round(worst, 3), "frame": frame, "limit": LIMITS[name], "ok": worst <= LIMITS[name]}
    return out


def resample_track(track, fps, count) -> dict:
    """A per-frame track (such as bfs.mood's face track) at another frame rate, `count` frames long."""
    have, source = track["frames"], track["fps"]
    rows = lambda v: isinstance(v, list) and len(v) == have
    out = {key: value for key, value in track.items() if not rows(value)}
    for key, values in track.items():
        if rows(values):
            made = []
            for f in range(count):
                x = min(have - 1, f / fps * source)
                i = int(x)
                j, w = min(have - 1, i + 1), x - i
                made.append(values[i] * (1 - w) + values[j] * w)
            out[key] = made
    out["frames"], out["fps"] = count, fps
    return out


# ---- the sword and the effects' anchors --------------------------------------------------------------

def sword_path(take) -> list:
    """[{grip, aim, roll}] per frame: where the fist is and which way the blade points."""
    keys = take["sword"]
    grip, aim, roll = curve_of(keys, "grip"), curve_of(keys, "aim"), curve_of(keys, "roll", 0.0)
    out = []
    for f in range(1, frame_count(take) + 1):
        t = time_of(take, f)
        out.append({"grip": grip(t), "aim": unit(aim(t)), "roll": roll(t)})
    return out


def blade_point(state, along, sword) -> tuple:
    """A point on the sword: `along` is a local height (metres from the pommel); `sword` has grip_z."""
    return add(state["grip"], mul(state["aim"], along - sword["grip_z"]))


def anchor(spec, frame, sword_states, sword, empties=None) -> tuple:
    """A place by name for one frame: sword:tip | sword:mid | sword:base | sword:0.4 (share of the blade) |
    sword:floor (where the blade meets the floor, at that frame or in the next few) | point:x,y,z | floor:x,y |
    set:<name>."""
    if isinstance(spec, (list, tuple)):
        return tuple(float(v) for v in spec)
    kind, _, rest = str(spec).partition(":")
    if spec == "sword:floor":
        for f in range(frame, min(len(sword_states), frame + 8) + 1):
            low = blade_point(sword_states[f - 1], sword["base_z"], sword)
            tip = blade_point(sword_states[f - 1], sword["tip_z"], sword)
            if tip[2] <= 0.02 < low[2]:
                k = (low[2] - 0.02) / (low[2] - tip[2])
                return (low[0] + (tip[0] - low[0]) * k, low[1] + (tip[1] - low[1]) * k, 0.02)
        raise TakeError(f"the blade does not reach the floor at frame {frame} or just after: no sword:floor there")
    if kind == "sword":
        share = {"tip": 1.0, "mid": 0.5, "base": 0.0}.get(rest)
        if share is None:
            try:
                share = float(rest)
            except ValueError:
                raise TakeError(f"sword anchor is tip, mid, base or a share, got {rest!r}")
        along = sword["base_z"] + (sword["tip_z"] - sword["base_z"]) * share
        return blade_point(sword_states[frame - 1], along, sword)
    if kind in ("point", "floor"):
        values = [float(v) for v in rest.split(",")]
        if len(values) != (3 if kind == "point" else 2):
            raise TakeError(f"{kind} anchor has the wrong number of values: {spec}")
        return tuple(values) if kind == "point" else (values[0], values[1], 0.02)
    if kind == "set":
        if not empties or rest not in empties:
            raise TakeError(f"the set has no anchor {rest!r}")
        return tuple(empties[rest])
    raise TakeError(f"unknown anchor {spec!r}")


# ---- arms and legs ------------------------------------------------------------------------------------

def two_bone(root, target, upper, lower, pole) -> tuple:
    """(middle joint, end) of a two-bone limb from `root` reaching for `target`, bending toward `pole`."""
    to = sub(target, root)
    far = length(to)
    reach = min(max(far, abs(upper - lower) + 1e-4), upper + lower - 1e-5)
    axis = unit(to) if far > 1e-6 else (0.0, 0.0, -1.0)
    along = (upper * upper - lower * lower + reach * reach) / (2 * reach)
    out = math.sqrt(max(0.0, upper * upper - along * along))
    side = sub(pole, mul(axis, dot(pole, axis)))
    if length(side) < 1e-6:                              # the pole runs along the limb: bend any way across it
        side = cross(axis, (1.0, 0.0, 0.0))
        if length(side) < 1e-6:
            side = cross(axis, (0.0, 1.0, 0.0))
    middle = add(root, add(mul(axis, along), mul(unit(side), out)))
    return middle, add(root, mul(axis, reach))


# ---- the camera's view, for checks ----------------------------------------------------------------------

def project(cam, point, aspect=16 / 9, sensor=36.0):
    """(x, y, depth) of a world point: x and y from 0 to 1 across the picture (y up), depth along the view."""
    forward = unit(sub(cam["look"], cam["pos"]))
    right = cross(forward, (0.0, 0.0, 1.0))
    right = unit(right) if length(right) > 1e-6 else (1.0, 0.0, 0.0)
    up = cross(right, forward)
    rel = sub(point, cam["pos"])
    depth = dot(rel, forward)
    if depth <= 0.05:
        return None
    scale = cam["lens"] / sensor
    return (0.5 + dot(rel, right) / depth * scale, 0.5 + dot(rel, up) / depth * scale * aspect, depth)


def crosses_face(cam, points, face_points, margin=0.0) -> bool:
    """True when any of `points` is drawn over the face (inside its screen box and nearer to the camera)."""
    face = [project(cam, p) for p in face_points]
    face = [p for p in face if p]
    if not face:
        return False
    x0, x1 = min(p[0] for p in face) - margin, max(p[0] for p in face) + margin
    y0, y1 = min(p[1] for p in face) - margin, max(p[1] for p in face) + margin
    near = max(p[2] for p in face)
    for point in points:
        p = project(cam, point)
        if p and x0 <= p[0] <= x1 and y0 <= p[1] <= y1 and p[2] < near:
            return True
    return False


# ---- files and commands ---------------------------------------------------------------------------------

def names(take) -> dict:
    code, v = take["code"], int(take["version"])
    stem = f"{code}_SC02_SH010"
    root = paths.repo_root()
    folder = root / "projects" / code / "take"
    return {"scene": folder / f"{stem}_scene_v{v:03d}.blend", "report": folder / f"{stem}_report_v{v:03d}.json",
            "frames": lambda preset: root / "renders" / f"{stem}_{preset}_v{v:03d}",
            "video": lambda preset, label="": root / "renders" / f"{code}_take_v{v:03d}_{preset}{label}.mp4"}


def free_gb(path) -> float:
    return shutil.disk_usage(Path(path).anchor or str(path)).free / 1e9


def need_space(path, frames, preset, floor=FREE_FLOOR_GB):
    """Refuse a render that would take the disk under the floor (about 0.5 MB a full frame as JPEG)."""
    scale = PRESETS[preset]["scale"]
    need = frames * 0.6e-3 * scale * scale + 0.15
    have = free_gb(path)
    if have - need < floor:
        raise TakeError(f"not enough disk: {have:.2f} GB free, this needs about {need:.2f} GB and "
                        f"{floor:.1f} GB must stay free")
    return need


def missing_frames(folder, count, only=None) -> list:
    wanted = only or range(1, count + 1)
    return [f for f in wanted if not (Path(folder) / f"frame_{f:04d}.jpg").is_file()]


def gain_to_target(measured, target=LOUDNESS_LUFS):
    """The gain in dB from a measured loudness to the target; None for silence."""
    if measured is None or measured < -60.0:
        return None
    return round(max(-24.0, min(24.0, target - measured)), 2)


def sound_loudness(audio, seconds):
    """The integrated loudness (LUFS) of the part of the sound the film uses, or None."""
    text = subprocess.run([deliver.FFMPEG, "-hide_banner", "-nostats", "-t", f"{seconds:.3f}", "-i", str(audio), "-vn",
                           "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True, timeout=600).stderr
    found = re.search(r"I:\s+(-?[\d.]+) LUFS", text[text.rfind("Summary:"):])
    return float(found.group(1)) if found else None


def encode_command(ffmpeg, frames, fps, audio, out, grade="crisp", count=None, gain_db=None) -> list:
    """Frames to mp4 in one pass: the grade, a light sharpen and the sound, so no graded copy of the frames exists."""
    grades = grading.load()["grades"]
    if grade not in grades:
        raise TakeError(f"no grade {grade!r}; have {', '.join(sorted(grades))}")
    chain = grading.chain(grades[grade], fps=fps)
    graph = (f"{chain};[out]{SHARPEN},scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,"
             "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709[final]")
    command = [str(ffmpeg), "-n", "-v", "error", "-framerate", str(fps), "-start_number", "1", "-i",
               str(Path(frames) / "frame_%04d.jpg")]
    if audio:
        command += ["-i", str(audio)]
    command += ["-filter_complex", graph, "-map", "[final]"]
    if audio:
        command += ["-map", "1:a", "-c:a", "aac", "-b:a", "320k", "-shortest"]
        if gain_db is not None:                       # brought to the target; the limiter keeps the peaks under -1.5 dB
            command += ["-af", f"volume={gain_db}dB,alimiter=limit=0.84:level=false"]
    command += ["-c:v", "libx264", "-preset", "slow", "-crf", "15", "-r", str(fps), "-movflags", "+faststart"]
    if count:
        command += ["-frames:v", str(count)]
    return command + [str(out)]


def assemble(take, preset, audio=None, label="", log=print) -> dict:
    files = names(take)
    frames, count = files["frames"](preset), frame_count(take)
    missing = missing_frames(frames, count)
    if missing:
        raise TakeError(f"{len(missing)} frames are not rendered yet (first {missing[0]})")
    audio = audio or take.get("audio")
    if audio:
        audio = Path(audio) if Path(audio).is_absolute() else paths.repo_root() / audio
        if not audio.is_file():
            raise TakeError(f"no audio {audio}")
    out = files["video"](preset, label)
    if out.exists():
        raise TakeError(f"{out} exists: give --label or raise the take's version")
    gain = gain_to_target(sound_loudness(audio, count / take["fps"])) if audio else None
    done = subprocess.run(encode_command(deliver.FFMPEG, frames, take["fps"], audio, out, take.get("grade", "crisp"),
                                         count, gain), capture_output=True, text=True, timeout=1800)
    if done.returncode:
        raise TakeError(f"ffmpeg failed: {done.stderr[-900:]}")
    log(f"wrote {out}")
    return {"out": str(out), "frames": count, "audio": str(audio) if audio else None, "gain_db": gain}


def run_blender(script, args, timeout):
    result = blender_run.run(paths.repo_root() / script, [str(a) for a in args], timeout=timeout)
    if not result.ok:
        raise TakeError(blender_run.log_tail(result.log_path))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.take", description="one continuous cinematic take")
    sub_parsers = ap.add_subparsers(dest="command", required=True)
    for name in ("check", "build", "render", "assemble"):
        p = sub_parsers.add_parser(name)
        p.add_argument("--take", required=True)
        if name in ("render", "assemble"):
            p.add_argument("--preset", required=True, choices=tuple(PRESETS))
        if name == "render":
            p.add_argument("--frames", help="only these frames, such as 1,60,90")
        if name == "assemble":
            p.add_argument("--audio")
            p.add_argument("--label", default="", help="added to the file name, for another sound track or finish")
            p.add_argument("--grade", help="another finish than the take's own (the frames are not rendered again)")
    args = ap.parse_args(argv)
    try:
        take = load(args.take)
        files = names(take)
        if args.command == "check":
            report = smoothness(camera_path(take), take["fps"])
            print(json.dumps(report, indent=2))
            return 0 if all(v["ok"] for v in report.values()) else 1
        if args.command == "build":
            for target in (files["scene"], files["report"]):
                if target.exists():
                    raise TakeError(f"{target} exists: raise the take's version")
            saveguard.prepare_write(files["scene"])
            run_blender("bfs/blender/take_build.py", ["--take", Path(args.take).resolve(), "--out", files["scene"],
                                                      "--report", files["report"]], 1800)
            print(files["report"].read_text(encoding="utf-8"))
        elif args.command == "render":
            if not files["scene"].is_file():
                raise TakeError("build the scene first")
            only = [int(v) for v in args.frames.split(",")] if args.frames else None
            preset = "check" if only and args.preset == "final" else args.preset
            folder = files["frames"](preset)
            todo = missing_frames(folder, frame_count(take), only)
            if todo:
                need_space(folder.parent, len(todo), args.preset)
                run_blender("bfs/blender/take_render.py",
                            ["--scene", files["scene"], "--out", folder, "--preset", args.preset, "--frames",
                             ",".join(str(f) for f in todo)], 6 * 3600)
            print(json.dumps({"frames": str(folder), "rendered": len(todo),
                              "missing": len(missing_frames(folder, frame_count(take), only))}))
        else:
            if args.grade:
                take = dict(take, grade=args.grade)
            print(json.dumps(assemble(take, args.preset, args.audio, args.label), indent=2))
        return 0
    except (TakeError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
