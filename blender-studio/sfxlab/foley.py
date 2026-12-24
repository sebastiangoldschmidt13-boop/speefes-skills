"""Motion foley: sounds placed from what a character's bones do. numpy only, no Blender.

    python -m sfxlab foley detect <motion.json> --out <events.json> [--surface stone] [--loop] [...]
    python -m sfxlab foley mix    <events.json> --out <shot.wav> [--ambience wind-loop --ambience-db -30]
    python -m sfxlab foley verify <shot.wav or .mp4> --events <events.json>
    python -m sfxlab foley mux    --frames <folder> --wav <shot.wav> --out <new.mp4> --fps 24

`python -m sfxlab.foley ...` is the same thing. The motion file (bs.motion.v1) comes from bfs\\blender\\export_motion.py.

HOW A STEP IS FOUND
  The height of each foot (by default the ankle, the bone's head) is walked frame by frame with hysteresis: a step is
  a low point that was reached after coming down at least `lift` from a high point, and that is left by rising at
  least `lift` again. Smaller dips are ignored, so one footfall never fires twice. `lift` is half of that foot's
  height range in the shot unless set. The contact frame is the frame the foot reaches that low point ("minimum"), or
  the start of the unbroken run within `touch_m` of it ("touchdown", a little earlier).
  With --loop the shot is treated as a circle: a step on the first or last frame is found and its tail wraps round.
HOW A SWING IS FOUND
  The speed of each hand relative to the body bone. A swing is the fastest frame of each stretch above
  `swing_threshold_mps`; the speed has to fall under `swing_release` of the threshold before another can count.
WHAT THIS DOES NOT KNOW
  It cannot see the ground or the picture: stairs, slides, crawls and odd rigs need settings or hand-added events
  (--add FRAME:PRESET). Every number here is a house choice. It measures timing; it does not judge sound.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

from . import common, synth

SR = common.OUT_RATE
MOTION_SCHEMA = "bs.motion.v1"
EVENTS_SCHEMA = "bs.foley-events.v1"
PROFILE_SCHEMA = "bs.foley-profile.v1"
MIX_SCHEMA = "bs.foley-mix.v1"
PROFILE_DIR = Path(__file__).resolve().parent.parent / "data" / "foley"
SURFACES = ("grass", "stone", "wood", "sand", "gravel", "snow", "metal", "wool", "water")

DEFAULTS = {
    # steps
    "surface": "stone", "step_preset": None, "feet": ["foot.L", "foot.R"], "foot_point": "head",
    "contact": "minimum", "lift_m": None, "lift_fraction": 0.5, "min_lift_m": 0.02, "settle_m": 0.001,
    "touch_m": 0.01, "ground_tolerance_m": 0.08, "min_step_gap_s": 0.2, "step_gain": 1.0, "step_gain_min": 0.5,
    "step_speed_ref_mps": 1.5,
    # swings
    "hands": ["hand.L", "hand.R"], "body": "hips", "swing_threshold_mps": 3.0, "swing_release": 0.6,
    "swing_preset": "auto", "swing_heavy_factor": 1.8, "min_swing_gap_s": 0.25, "swing_merge_frames": 2,
    "swing_gain": 1.0,
    # placing and repeating
    "pan_azimuth_deg": 0.0, "pan_center_m": 0.0, "pan_half_width_m": 3.0, "variants": 6, "level_jitter_db": 1.0,
    "seed": 1,
}

STOPPED_M = 0.002          # a foot that moves less than this on the last frame has landed
DUPLICATE_FRAME_M = 0.005  # first and last frame closer than this: a loop that holds its first frame twice
HEAD_CUT_FADE_S = 0.003
TAIL_CUT_FADE_S = 0.008
AMBIENCE_FADE_S = 0.020
# onset measurement
ONSET_HOP_S = 0.001
ONSET_WINDOW_S = 0.002
ONSET_LOOKBACK_S = 0.030
ONSET_RISE_DB = 9.0
ONSET_FLOOR_DBFS = -40.0
ONSET_REFRACTORY_S = 0.15


# ---------------------------------------------------------------- input

def _read_json(path, what: str) -> dict:
    p = Path(path)
    if not p.is_file():
        raise common.SfxError(f"{what} not found: {p}")
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        raise common.SfxError(f"{what} {p} is not valid JSON: {e}") from e
    if not isinstance(doc, dict):
        raise common.SfxError(f"{what} {p} must be a JSON object")
    return doc


def load_motion(path) -> dict:
    """A checked bs.motion.v1 document with each track turned into an array of shape (frames, 3)."""
    doc = _read_json(path, "motion file")
    if doc.get("schema") != MOTION_SCHEMA:
        raise common.SfxError(f"motion schema must be {MOTION_SCHEMA}, got {doc.get('schema')!r}")
    fps, frames, bones = doc.get("fps"), doc.get("frames"), doc.get("bones")
    if not isinstance(fps, (int, float)) or fps <= 0:
        raise common.SfxError("motion fps must be above 0")
    if not isinstance(frames, list) or len(frames) < 2:
        raise common.SfxError("motion needs at least 2 frames")
    if any(b - a != 1 for a, b in zip(frames, frames[1:])):
        raise common.SfxError("motion frames must be consecutive whole numbers")
    if not isinstance(bones, dict) or not bones:
        raise common.SfxError("motion has no bones")
    tracks = {}
    for name, t in bones.items():
        arrays = {}
        for end in ("head", "tail"):
            try:
                a = np.asarray(t[end], dtype=np.float64)
            except (KeyError, TypeError, ValueError) as e:
                raise common.SfxError(f"bone {name}: no usable {end} track") from e
            if a.shape != (len(frames), 3) or not np.isfinite(a).all():
                raise common.SfxError(f"bone {name}: {end} must be {len(frames)} finite [x, y, z] rows")
            arrays[end] = a
        tracks[name] = arrays
    return {"fps": float(fps), "frames": [int(f) for f in frames], "bones": tracks}


def load_settings(profile=None, overrides: dict | None = None) -> dict:
    """DEFAULTS, then a profile (a name in data\\foley or a path), then the overrides that are not None."""
    s = json.loads(json.dumps(DEFAULTS))
    if profile:
        p = Path(profile)
        if not p.is_file():
            p = PROFILE_DIR / f"{profile}.json"
        if not p.is_file():
            have = ", ".join(sorted(q.stem for q in PROFILE_DIR.glob("*.json"))) or "none"
            raise common.SfxError(f"no foley profile {profile!r}; profiles in data\\foley: {have}")
        doc = _read_json(p, "profile")
        if doc.get("schema") != PROFILE_SCHEMA:
            raise common.SfxError(f"profile schema must be {PROFILE_SCHEMA}")
        _merge(s, doc.get("settings") or {}, f"profile {p.name}")
    _merge(s, {k: v for k, v in (overrides or {}).items() if v is not None}, "settings")
    check_settings(s)
    return s


def _merge(s: dict, new: dict, where: str) -> None:
    unknown = sorted(set(new) - set(DEFAULTS))
    if unknown:
        raise common.SfxError(f"{where}: unknown setting(s) {', '.join(unknown)}")
    s.update(new)


def check_settings(s: dict) -> None:
    def number(key, low, high, optional=False):
        v = s[key]
        if optional and v is None:
            return
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not low <= v <= high:
            raise common.SfxError(f"setting {key} must be a number from {low} to {high}, got {v!r}")

    if s["step_preset"] is None and s["surface"] not in SURFACES:
        raise common.SfxError(f"unknown surface {s['surface']!r}; choose from {', '.join(SURFACES)}")
    for key in ("step_preset", "swing_preset"):
        name = s[key]
        if name in (None, "auto"):
            continue
        if name not in synth.PRESETS or synth.PRESETS[name].get("loop"):
            raise common.SfxError(f"setting {key}: {name!r} is not a one-shot synth preset")
    if s["foot_point"] not in ("head", "tail", "lowest"):
        raise common.SfxError("foot_point must be head, tail or lowest")
    if s["contact"] not in ("minimum", "touchdown"):
        raise common.SfxError("contact must be minimum or touchdown")
    for key in ("feet", "hands"):
        if not isinstance(s[key], list) or not all(isinstance(n, str) and n for n in s[key]):
            raise common.SfxError(f"setting {key} must be a list of bone names")
    number("lift_m", 0.0001, 100, optional=True)
    number("ground_tolerance_m", 0.0, 1000, optional=True)
    for key, low, high in (("lift_fraction", 0.05, 1.0), ("min_lift_m", 0.0001, 100), ("settle_m", 0.0, 1.0),
                           ("touch_m", 0.0, 1.0), ("min_step_gap_s", 0.0, 10), ("step_gain", 0.0, 4),
                           ("step_gain_min", 0.0, 1), ("step_speed_ref_mps", 0.01, 100),
                           ("swing_threshold_mps", 0.01, 1000), ("swing_release", 0.05, 1.0),
                           ("swing_heavy_factor", 1.0, 100), ("min_swing_gap_s", 0.0, 10),
                           ("swing_merge_frames", 0, 100), ("swing_gain", 0.0, 4), ("pan_azimuth_deg", -360, 360),
                           ("pan_center_m", -1e6, 1e6), ("pan_half_width_m", 0.01, 1e6), ("variants", 0, 99),
                           ("level_jitter_db", 0.0, 12), ("seed", 0, 2 ** 31)):
        number(key, low, high)


# ---------------------------------------------------------------- steps

def hysteresis_lows(h: np.ndarray, lift: float) -> list[tuple[int, int]]:
    """(index of the high point, index of the low point) for every real dip in `h`.

    A dip counts when the signal fell at least `lift` from a high point and then rose at least `lift`. A last dip that
    never rises again counts only if the signal had stopped falling (the foot landed before the shot ended).
    """
    out: list[tuple[int, int]] = []
    falling, hi, lo = False, 0, 0
    for i in range(1, len(h)):
        if not falling:
            if h[i] > h[hi]:
                hi = i
            elif h[hi] - h[i] >= lift:
                falling, lo = True, i
        elif h[i] < h[lo]:
            lo = i
        elif h[i] - h[lo] >= lift:
            out.append((hi, lo))
            falling, hi = False, i
    if falling and (lo < len(h) - 1 or h[-2] - h[-1] <= STOPPED_M):
        out.append((hi, lo))
    return out


def find_contacts(h: np.ndarray, fps: float, lift: float, tol: float, loop: bool = False,
                  min_gap_frames: float = 0.0, band: float = 0.0) -> list[dict]:
    """Footfalls of one foot from its height per frame: [{"index", "low_m", "speed_mps"}], in time order.

    Around each low point, the unbroken run of frames before it that stay within `band` of it is the foot on the
    ground. The contact is the first frame of that run within `tol` of the low point. An earlier dip separated from
    the run by a higher frame is never picked, however low it is.
    """
    n = len(h)
    series = np.concatenate([h, h, h]) if loop else h
    found: dict[int, dict] = {}
    for hi, lo in hysteresis_lows(series, lift):
        start = lo
        while start - 1 > hi and series[start - 1] <= series[lo] + max(band, tol):
            start -= 1
        at = next(t for t in range(start, lo + 1) if series[t] <= series[lo] + tol)
        if loop:
            if not n <= at < 2 * n:
                continue
        speed = float(np.max(series[hi:lo] - series[hi + 1:lo + 1])) * fps
        index = at % n if loop else at
        found[index] = {"index": index, "low_m": float(series[lo]), "speed_mps": max(0.0, speed)}
    return _spaced([found[i] for i in sorted(found)], n, loop, min_gap_frames, key=None)


def _spaced(items: list[dict], n: int, loop: bool, gap: float, key: str | None) -> list[dict]:
    """Drop items closer than `gap` frames to a kept one. With `key`, the larger value wins; else the earlier one."""
    def distance(a, b):
        d = abs(a["index"] - b["index"])
        return min(d, n - d) if loop else d

    order = sorted(items, key=(lambda e: (-e[key], e["index"])) if key else (lambda e: e["index"]))
    kept: list[dict] = []
    for e in order:
        if all(distance(e, k) >= gap for k in kept):
            kept.append(e)
    return sorted(kept, key=lambda e: e["index"])


def foot_height(track: dict, point: str) -> np.ndarray:
    if point == "lowest":
        return np.minimum(track["head"][:, 2], track["tail"][:, 2])
    return track[point][:, 2]


# ---------------------------------------------------------------- swings

def speed_series(p: np.ndarray, fps: float, loop: bool = False) -> np.ndarray:
    """Speed per frame (m/s) of positions shaped (frames, 3), from the frame before to the frame after."""
    if loop:
        return np.linalg.norm(np.roll(p, -1, axis=0) - np.roll(p, 1, axis=0), axis=1) * fps / 2.0
    return np.linalg.norm(np.gradient(p, axis=0), axis=1) * fps


def hysteresis_peaks(v: np.ndarray, threshold: float, release: float) -> list[int]:
    """The index of the largest value in each stretch that rises to `threshold` and ends under release * threshold."""
    out: list[int] = []
    best = None
    for i, s in enumerate(v):
        if best is None:
            if s >= threshold:
                best = i
            continue
        if s > v[best]:
            best = i
        if s < release * threshold:
            out.append(best)
            best = None
    if best is not None:
        out.append(best)
    return out


def find_swings(p: np.ndarray, fps: float, threshold: float, release: float, loop: bool = False,
                min_gap_frames: float = 0.0) -> list[dict]:
    """Swing peaks of one hand from its positions: [{"index", "speed_mps"}]."""
    v = speed_series(p, fps, loop)
    n = len(v)
    if loop:
        peaks = [i - n for i in hysteresis_peaks(np.concatenate([v, v, v]), threshold, release) if n <= i < 2 * n]
    else:
        peaks = hysteresis_peaks(v, threshold, release)
    items = [{"index": int(i), "speed_mps": float(v[i])} for i in sorted(set(peaks))]
    return _spaced(items, n, loop, min_gap_frames, key="speed_mps")


# ---------------------------------------------------------------- events

def _pan(point: np.ndarray, s: dict) -> float:
    az = math.radians(s["pan_azimuth_deg"])
    across = point[0] * math.cos(az) + point[1] * math.sin(az)
    return float(np.clip((across - s["pan_center_m"]) / s["pan_half_width_m"], -1.0, 1.0))


def parse_added(text: str) -> dict:
    """FRAME:PRESET[:GAIN[:PAN]], for the sounds the bones cannot tell (a jump, a landing, a splash)."""
    parts = text.split(":")
    if not 2 <= len(parts) <= 4:
        raise common.SfxError(f"--add needs FRAME:PRESET[:GAIN[:PAN]], got {text!r}")
    try:
        frame = float(parts[0])
        gain = float(parts[2]) if len(parts) > 2 else 1.0
        pan = float(parts[3]) if len(parts) > 3 else 0.0
    except ValueError as e:
        raise common.SfxError(f"--add {text!r}: frame, gain and pan must be numbers") from e
    preset = parts[1]
    if preset not in synth.PRESETS or synth.PRESETS[preset].get("loop"):
        raise common.SfxError(f"--add {text!r}: {preset!r} is not a one-shot synth preset (loops go in --ambience)")
    if not 0.0 <= gain <= 4.0 or not -1.0 <= pan <= 1.0:
        raise common.SfxError(f"--add {text!r}: gain is 0 to 4, pan is -1 to 1")
    return {"frame": frame, "preset": preset, "gain": gain, "pan": pan}


def detect(motion: dict, settings: dict, frame_start: int | None = None, frame_end: int | None = None,
           loop: bool = False, added: list[dict] | None = None) -> dict:
    """The event list (bs.foley-events.v1) for one shot. `motion` comes from load_motion, `settings` from load_settings."""
    s, fps, frames = settings, motion["fps"], motion["frames"]
    first = frames[0] if frame_start is None else int(frame_start)
    last = frames[-1] if frame_end is None else int(frame_end)
    if first < frames[0] or last > frames[-1] or last - first < 1:
        raise common.SfxError(f"shot frames {first}..{last} must lie inside the motion's {frames[0]}..{frames[-1]}")
    a, b = first - frames[0], last - frames[0] + 1
    bones = {n: {e: t[e][a:b] for e in t} for n, t in motion["bones"].items()}
    n = b - a
    warnings: list[str] = []
    if loop and n > 2 and all(np.allclose(t[e][0], t[e][-1], rtol=0.0, atol=DUPLICATE_FRAME_M)
                              for t in bones.values() for e in t):
        warnings.append(f"loop: frame {last} repeats frame {first}; a loop usually ends one frame earlier "
                        f"(--frame-end {last - 1})")

    events: list[dict] = []
    detection: dict = {}

    feet = [name for name in s["feet"] if name in bones]
    for name in s["feet"]:
        if name not in bones:
            warnings.append(f"foot bone {name} is not in the motion file: no steps for it")
    heights = {name: foot_height(bones[name], s["foot_point"]) for name in feet}
    ground = min((float(h.min()) for h in heights.values()), default=0.0)
    step_preset = s["step_preset"] or f"step-{s['surface']}"
    tol = s["settle_m"] if s["contact"] == "minimum" else s["touch_m"]
    for name in feet:
        h = heights[name]
        spread = float(np.percentile(h, 98) - np.percentile(h, 2))
        lift = s["lift_m"] if s["lift_m"] is not None else max(s["min_lift_m"], s["lift_fraction"] * spread)
        found = find_contacts(h, fps, lift, tol, loop, s["min_step_gap_s"] * fps, band=s["touch_m"])
        if s["ground_tolerance_m"] is not None:
            high = [c for c in found if c["low_m"] > ground + s["ground_tolerance_m"]]
            for c in high:
                warnings.append(f"{name}: dip at frame {first + c['index']} stays {c['low_m'] - ground:.3f} m above "
                                "the lowest foot height; not counted as a step")
            found = [c for c in found if c not in high]
        detection[name] = {"lift_m": round(float(lift), 4), "height_min_m": round(float(h.min()), 4),
                           "height_max_m": round(float(h.max()), 4),
                           "contact_frames": [first + c["index"] for c in found]}
        for c in found:
            weight = min(1.0, c["speed_mps"] / s["step_speed_ref_mps"])
            events.append({"type": "contact", "bone": name, "frame": first + c["index"], "preset": step_preset,
                           "gain": s["step_gain"] * (s["step_gain_min"] + (1.0 - s["step_gain_min"]) * weight),
                           "pan": _pan(bones[name]["head"][c["index"]], s), "speed_mps": round(c["speed_mps"], 3)})

    swings: list[dict] = []
    body = bones.get(s["body"]) if s["body"] else None
    hands = [name for name in s["hands"] if name in bones]
    for name in s["hands"]:
        if name not in bones:
            warnings.append(f"hand bone {name} is not in the motion file: no swings for it")
    if hands and body is None:
        warnings.append(f"body bone {s['body']!r} is not in the motion file: hand speed is measured in world space, "
                        "so a travelling character adds its own speed")
    for name in hands:
        p = bones[name]["tail"] - (body["head"] if body is not None else 0.0)
        found = find_swings(p, fps, s["swing_threshold_mps"], s["swing_release"], loop, s["min_swing_gap_s"] * fps)
        v = speed_series(p, fps, loop)
        detection[name] = {"top_speed_mps": round(float(v.max()), 3), "threshold_mps": s["swing_threshold_mps"],
                           "swing_frames": [first + c["index"] for c in found]}
        swings += [dict(c, bone=name) for c in found]
    for c in _spaced(swings, n, loop, s["swing_merge_frames"] + 1, key="speed_mps"):  # both hands at once: one sound
        over = (c["speed_mps"] - s["swing_threshold_mps"]) / (2.0 * s["swing_threshold_mps"])
        preset = s["swing_preset"]
        if preset == "auto":
            heavy = c["speed_mps"] >= s["swing_heavy_factor"] * s["swing_threshold_mps"]
            preset = "swoosh-heavy" if heavy else "swoosh-light"
        events.append({"type": "swing", "bone": c["bone"], "frame": first + c["index"], "preset": preset,
                       "gain": s["swing_gain"] * (0.45 + 0.55 * float(np.clip(over, 0.0, 1.0))),
                       "pan": _pan(bones[c["bone"]]["tail"][c["index"]], s), "speed_mps": round(c["speed_mps"], 3)})

    events.sort(key=lambda e: (e["frame"], e["bone"]))
    previous: dict[str, int] = {}
    for i, e in enumerate(events):
        rng = np.random.default_rng([int(s["seed"]), i, 4242])
        count = int(s["variants"])
        choices = [v for v in range(1, count + 1) if v != previous.get(e["preset"]) or count == 1]
        e["variant"] = int(rng.choice(choices)) if choices else 0
        previous[e["preset"]] = e["variant"]
        e["gain"] = round(float(e["gain"] * 10 ** (rng.uniform(-1, 1) * s["level_jitter_db"] / 20.0)), 4)
        e["pan"] = round(e["pan"], 4)

    for item in added or []:
        if not first <= item["frame"] <= last:
            raise common.SfxError(f"added event frame {item['frame']} is outside the shot {first}..{last}")
        events.append(dict(item, type="manual", bone=None, variant=0, speed_mps=None))
    events.sort(key=lambda e: e["frame"])
    for i, e in enumerate(events, 1):
        e["id"] = i
        e["time_s"] = round((e["frame"] - first) / fps, 5)
    return {
        "schema": EVENTS_SCHEMA, "fps": fps, "frame_start": first, "frame_end": last, "frame_count": n,
        "duration_s": round(n / fps, 5), "loop": bool(loop), "seed": int(s["seed"]), "settings": s,
        "detection": detection, "warnings": warnings, "events": events,
    }


def load_events(path) -> dict:
    doc = _read_json(path, "event file")
    if doc.get("schema") != EVENTS_SCHEMA:
        raise common.SfxError(f"event file schema must be {EVENTS_SCHEMA}")
    for key in ("fps", "frame_start", "frame_count", "events"):
        if key not in doc:
            raise common.SfxError(f"event file lacks {key}")
    if not doc["fps"] > 0 or not doc["frame_count"] >= 1:
        raise common.SfxError("event file needs fps above 0 and at least one frame")
    for e in doc["events"]:
        if e.get("preset") not in synth.PRESETS or synth.PRESETS[e["preset"]].get("loop"):
            raise common.SfxError(f"event {e.get('id')}: {e.get('preset')!r} is not a one-shot synth preset")
        if not isinstance(e.get("frame"), (int, float)):
            raise common.SfxError(f"event {e.get('id')}: frame must be a number")
    return doc


# ---------------------------------------------------------------- mix

def shot_samples(doc: dict) -> int:
    return int(round(doc["frame_count"] / doc["fps"] * SR))


def _fade(x: np.ndarray, seconds: float, at_end: bool) -> np.ndarray:
    m = min(len(x), max(1, int(seconds * SR)))
    x = x.copy()
    if at_end:
        x[-m:] *= np.linspace(1.0, 0.0, m)
    else:
        x[:m] *= np.linspace(0.0, 1.0, m)
    return x


def place(buffer: np.ndarray, x: np.ndarray, start: int, pan: float, loop: bool) -> None:
    """Add mono `x` to the stereo buffer at sample `start` with equal-power panning. Never changes the length."""
    n = len(buffer)
    theta = (float(np.clip(pan, -1.0, 1.0)) + 1.0) * math.pi / 4.0
    gains = np.array([math.cos(theta), math.sin(theta)])
    if loop:
        if len(x) > n:
            x = _fade(x[:n], TAIL_CUT_FADE_S, True)
        np.add.at(buffer, (start + np.arange(len(x))) % n, x[:, None] * gains)
        return
    if start < 0:
        x, start = x[-start:], 0
        if len(x):
            x = _fade(x, HEAD_CUT_FADE_S, False)
    if start >= n or not len(x):
        return
    if start + len(x) > n:
        x = _fade(x[: n - start], TAIL_CUT_FADE_S, True)
    buffer[start:start + len(x)] += x[:, None] * gains


def mix(doc: dict, ambience: str | None = None, ambience_db: float = -30.0) -> tuple[np.ndarray, dict]:
    """Stereo float audio exactly as long as the shot, and a report. Scaled down, never clipped, if it gets too loud."""
    n = shot_samples(doc)
    loop = bool(doc.get("loop"))
    seed = int(doc.get("seed", 1))
    buffer = np.zeros((n, 2))
    cache: dict = {}
    placed = []
    for e in doc["events"]:
        key = (e["preset"], int(e.get("variant", 0)))
        if key not in cache:
            cache[key] = synth.render(key[0], None, seed, key[1])
        x = cache[key]
        anchor = synth.anchor_sample(key[0], x)
        at = int(round((e["frame"] - doc["frame_start"]) / doc["fps"] * SR))
        place(buffer, x * float(e.get("gain", 1.0)), at - anchor, e.get("pan", 0.0), loop)
        placed.append({"id": e.get("id"), "preset": key[0], "variant": key[1], "event_sample": at,
                       "start_sample": at - anchor, "length_samples": len(x),
                       "cut_at_end": bool(not loop and at - anchor + len(x) > n),
                       "wraps": bool(loop and at - anchor + len(x) > n)})
    bed = None
    if ambience:
        if ambience not in synth.PRESETS or not synth.PRESETS[ambience].get("loop"):
            loops = ", ".join(p for p in synth.list_presets() if synth.PRESETS[p].get("loop"))
            raise common.SfxError(f"--ambience needs a loop preset ({loops}), got {ambience!r}")
        sides = []
        for k in (0, 1):  # two seeds, so left and right differ
            side = synth.render(ambience, n / SR, seed + k)[:n]
            rms = float(np.sqrt(np.mean(side ** 2)))
            side = side * (10 ** (ambience_db / 20.0) / rms) if rms > 1e-12 else side
            if not loop:
                side = _fade(_fade(side, AMBIENCE_FADE_S, False), AMBIENCE_FADE_S, True)
            sides.append(side)
        buffer += np.stack(sides, axis=1)
        bed = {"preset": ambience, "rms_dbfs": ambience_db}
    peak = float(np.max(np.abs(buffer)))
    trim_db = 0.0
    if peak > synth.PEAK_CEILING:
        buffer *= synth.PEAK_CEILING / peak
        trim_db = 20 * math.log10(synth.PEAK_CEILING / peak)
    rms = float(np.sqrt(np.mean(buffer ** 2)))
    peak = float(np.max(np.abs(buffer)))
    report = {
        "schema": MIX_SCHEMA, "sample_rate": SR, "channels": 2, "samples": n, "duration_s": round(n / SR, 5),
        "fps": doc["fps"], "frame_count": doc["frame_count"], "loop": loop, "events": len(placed),
        "peak_dbfs": None if peak <= 0 else round(20 * math.log10(peak), 2),
        "rms_dbfs": None if rms <= 0 else round(20 * math.log10(rms), 2),
        "gain_trim_db": round(trim_db, 3), "ambience": bed, "placed": placed,
        "note": "Metrics only. Nobody has listened to this; the owner's ear decides.",
    }
    return buffer, report


# ---------------------------------------------------------------- measuring the result

def detect_onsets(audio: np.ndarray, sr: int = SR, loop: bool = False) -> list[float]:
    """Times (s) where the level jumps up, found from the audio alone: it knows nothing about events or frames.

    An onset is a 2 ms window that is above -40 dBFS and at least 9 dB over everything in the 30 ms before it; the
    time given is the first sample from there that reaches a quarter of the next 10 ms' peak. Nothing new counts for
    150 ms (longer than the gap between a step's heel and toe).
    Made for hits and steps. Slow swells (swings, wind) have no sharp onset, and a busy bed can hide one.
    """
    mono = np.abs(audio) if audio.ndim == 1 else np.max(np.abs(audio), axis=1)
    hop, win = int(ONSET_HOP_S * sr), int(ONSET_WINDOW_S * sr)
    lead = int((ONSET_REFRACTORY_S + ONSET_LOOKBACK_S) * sr)
    before = np.resize(mono[::-1], lead)[::-1] if loop else np.zeros(lead)  # a loop is preceded by its own end
    y = np.concatenate([before, mono, np.zeros(win)])
    power = np.concatenate([[0.0], np.cumsum(y ** 2)])
    starts = np.arange(0, len(y) - win, hop)
    level = np.sqrt(np.maximum(power[starts + win] - power[starts], 0.0) / win)
    back = int(round(ONSET_LOOKBACK_S / ONSET_HOP_S))
    skip = int(round(ONSET_WINDOW_S / ONSET_HOP_S))  # windows that overlap the current one are not "before" it
    floor, rise = 10 ** (ONSET_FLOOR_DBFS / 20.0), 10 ** (ONSET_RISE_DB / 20.0)
    found: list[int] = []
    for i in range(back + skip, len(level)):
        if level[i] < floor or level[i] < rise * (np.max(level[i - back - skip:i - skip + 1]) + 1e-9):
            continue
        s = int(starts[i])
        near = y[s:s + int(0.010 * sr)]
        at = s + int(np.argmax(near >= 0.25 * np.max(near)))
        if found and at - found[-1] < int(ONSET_REFRACTORY_S * sr):
            continue
        found.append(at)
    return [round((s - lead) / sr, 5) for s in found if lead <= s < lead + len(mono)]


def _read_audio(path) -> tuple[np.ndarray, int]:
    p = Path(path)
    if not p.is_file():
        raise common.SfxError(f"{p} not found")
    if p.suffix.lower() == ".wav":
        try:
            return common.read_wav(p)
        except (wave.Error, EOFError) as e:
            raise common.SfxError(f"cannot read {p}: {e}") from e
    with tempfile.TemporaryDirectory() as td:  # an MP4: decode its sound track
        tmp = Path(td) / "d.wav"
        r = common.run_ffmpeg(["-i", str(p), "-vn", "-ar", str(SR), "-c:a", "pcm_s16le", str(tmp)])
        if r.returncode != 0 or not tmp.exists():
            raise common.SfxError(f"cannot decode the sound of {p}: " + r.stderr.decode("utf-8", "replace")[-300:])
        return common.read_wav(tmp)


def verify(path, doc: dict, tolerance_frames: float = 1.0) -> dict:
    """Compare the onsets measured in the sound file with the frames of the step and hit events."""
    audio, sr = _read_audio(path)
    if sr != SR:
        raise common.SfxError(f"{path} is {sr} Hz; foley files are {SR} Hz")
    loop = bool(doc.get("loop"))
    length = shot_samples(doc) / SR
    onsets = detect_onsets(audio, sr, loop)
    hits = [e for e in doc["events"] if synth.PRESETS[e["preset"]].get("anchor") != "peak"]
    used: dict[float, float] = {}  # onset -> the expected time of the event that took it
    rows = []

    def wrap(d):
        return (d + length / 2) % length - length / 2 if loop else d

    for e in sorted(hits, key=lambda e: e["frame"]):
        expected = (e["frame"] - doc["frame_start"]) / doc["fps"]
        # one onset serves one event, unless two events are due together (both feet landing at once)
        free = [t for t in onsets
                if t not in used or abs(wrap(used[t] - expected)) * doc["fps"] <= tolerance_frames]
        best = min(free, key=lambda t: abs(wrap(t - expected)), default=None)
        if best is not None and abs(wrap(best - expected)) * doc["fps"] > 3.0:
            best = None
        if best is not None:
            used.setdefault(best, expected)
        rows.append({"id": e.get("id"), "frame": e["frame"], "preset": e["preset"], "expected_s": round(expected, 5),
                     "onset_s": best, "error_ms": None if best is None else round(wrap(best - expected) * 1000.0, 2),
                     "error_frames": None if best is None else round(wrap(best - expected) * doc["fps"], 3)})
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    rms = float(np.sqrt(np.mean(audio ** 2))) if audio.size else 0.0
    within = [r for r in rows if r["error_frames"] is not None and abs(r["error_frames"]) <= tolerance_frames]
    return {
        "file": str(path), "samples": int(len(audio)), "expected_samples": shot_samples(doc),
        "channels": int(audio.shape[1]), "sample_rate": sr,
        "peak_dbfs": None if peak <= 0 else round(20 * math.log10(peak), 2),
        "rms_dbfs": None if rms <= 0 else round(20 * math.log10(rms), 2),
        "clipped_samples": int(np.sum(np.abs(audio) >= 0.9995)),
        "tolerance_frames": tolerance_frames, "hits_checked": len(rows), "hits_within_tolerance": len(within),
        "all_within_tolerance": len(rows) > 0 and len(within) == len(rows),
        "onsets_measured_s": onsets, "onsets_with_no_event_s": [t for t in onsets if t not in used], "rows": rows,
        "swings_not_checked": len(doc["events"]) - len(rows),
    }


# ---------------------------------------------------------------- picture and sound together

def mux(frames_dir, wav, out, fps: float, crf: int = 18) -> dict:
    """frame_NNNN.png plus a WAV into a new H.264 + AAC MP4. Refuses to overwrite and to join unequal lengths."""
    out = common.ensure_new(out)
    frames_dir, wav = Path(frames_dir), Path(wav)
    if fps <= 0:
        raise common.SfxError("--fps must be above 0")
    if out.suffix.lower() != ".mp4":
        raise common.SfxError("--out must be an .mp4 file")
    numbers = sorted(int(m.group(1)) for p in frames_dir.glob("frame_*.png")
                     if (m := re.fullmatch(r"frame_(\d{4})\.png", p.name)))
    if not numbers:
        raise common.SfxError(f"no frame_NNNN.png files in {frames_dir}")
    if numbers[-1] - numbers[0] + 1 != len(numbers):
        raise common.SfxError(f"the frames in {frames_dir} have gaps")
    seconds = common.media_duration(wav)
    if abs(seconds * fps - len(numbers)) > 0.5:
        raise common.SfxError(f"the sound is {seconds:.3f} s ({seconds * fps:.1f} frames at {fps:g} fps) but there are "
                              f"{len(numbers)} picture frames")
    out.parent.mkdir(parents=True, exist_ok=True)
    partial = out.with_name(f"{out.stem}.partial-{os.getpid()}.mp4")
    common.ensure_new(partial)
    try:
        r = common.run_ffmpeg(["-framerate", f"{fps:g}", "-start_number", str(numbers[0]),
                               "-i", str(frames_dir / "frame_%04d.png"), "-i", str(wav),
                               "-map", "0:v:0", "-map", "1:a:0", "-frames:v", str(len(numbers)),
                               "-c:v", "libx264", "-preset", "medium", "-crf", str(int(crf)), "-pix_fmt", "yuv420p",
                               "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(partial)], timeout=600)
        if r.returncode != 0 or not partial.exists():
            raise common.SfxError("ffmpeg failed: " + r.stderr.decode("utf-8", "replace")[-400:])
        common.ensure_new(out)
        partial.rename(out)
    finally:
        if partial.exists():
            partial.unlink()  # only ever our own half-written file
    return {"output": str(out), "frames": len(numbers), "first_frame": numbers[0], "fps": fps,
            "audio_source": str(wav), "video_codec": "libx264", "audio_codec": "aac 192k", "bytes": out.stat().st_size}


# ---------------------------------------------------------------- command line

def _print(obj) -> None:
    sys.stdout.write(json.dumps(obj, indent=2, ensure_ascii=True) + "\n")


def _names(text):
    return None if text is None else [v.strip() for v in text.split(",") if v.strip()]


def cmd_detect(a) -> int:
    overrides = {
        "surface": a.surface, "step_preset": a.step_preset, "foot_point": a.foot_point, "contact": a.contact,
        "lift_m": a.lift, "ground_tolerance_m": a.ground_tolerance, "swing_threshold_mps": a.swing_threshold,
        "swing_preset": a.swing_preset, "pan_azimuth_deg": a.pan_azimuth, "pan_center_m": a.pan_center,
        "pan_half_width_m": a.pan_width, "variants": a.variants, "seed": a.seed, "feet": _names(a.feet),
        "hands": _names(a.hands), "body": a.body,
    }
    try:
        out = common.ensure_new(a.out)
        settings = load_settings(a.profile, overrides)
        doc = detect(load_motion(a.motion), settings, a.frame_start, a.frame_end, a.loop,
                     [parse_added(t) for t in a.add or []])
        doc = dict(doc, motion=str(a.motion), profile=a.profile)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    except common.SfxError as e:
        print(f"foley detect failed: {e}", file=sys.stderr)
        return 1
    _print({"output": str(out), "frames": [doc["frame_start"], doc["frame_end"]], "fps": doc["fps"], "loop": doc["loop"],
            "events": [{k: e[k] for k in ("frame", "type", "bone", "preset", "variant", "gain", "pan")}
                       for e in doc["events"]],
            "detection": doc["detection"], "warnings": doc["warnings"]})
    return 0


def cmd_mix(a) -> int:
    try:
        out = common.ensure_new(a.out)
        side = common.ensure_new(out.with_suffix(".json"))
        doc = load_events(a.events)
        audio, report = mix(doc, a.ambience, a.ambience_db)
        common.write_wav(out, audio, SR)
        report = dict(report, output=str(out), events_file=str(a.events))
        side.write_text(json.dumps(report, indent=2), encoding="utf-8")
    except common.SfxError as e:
        print(f"foley mix failed: {e}", file=sys.stderr)
        return 1
    _print(dict({k: v for k, v in report.items() if k != "placed"}, sidecar=str(side)))
    return 0


def cmd_verify(a) -> int:
    try:
        report = verify(a.audio, load_events(a.events), a.tolerance_frames)
        if a.out:
            out = common.ensure_new(a.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    except common.SfxError as e:
        print(f"foley verify failed: {e}", file=sys.stderr)
        return 1
    _print(report)
    return 0 if report["all_within_tolerance"] else 1


def cmd_mux(a) -> int:
    try:
        _print(mux(a.frames, a.wav, a.out, a.fps, a.crf))
    except common.SfxError as e:
        print(f"foley mux failed: {e}", file=sys.stderr)
        return 1
    return 0


def add_commands(parser: argparse.ArgumentParser) -> None:
    sub = parser.add_subparsers(dest="foley_cmd", required=True)

    s = sub.add_parser("detect", help="motion JSON to an event list")
    s.add_argument("motion", help="bs.motion.v1 JSON from bfs\\blender\\export_motion.py")
    s.add_argument("--out", required=True, help="new events JSON")
    s.add_argument("--profile", help="a name in data\\foley (walk, run, sword) or a profile path")
    s.add_argument("--surface", choices=SURFACES, help="footstep surface (default stone)")
    s.add_argument("--step-preset", help="use this synth preset for steps instead of step-<surface>")
    s.add_argument("--frame-start", type=int)
    s.add_argument("--frame-end", type=int)
    s.add_argument("--loop", action="store_true", help="the shot repeats: wrap detection and sound tails")
    s.add_argument("--foot-point", choices=("head", "tail", "lowest"), help="which part of a foot bone (default head)")
    s.add_argument("--contact", choices=("minimum", "touchdown"), help="which frame of a footfall (default minimum)")
    s.add_argument("--lift", type=float, help="metres a foot must come down and go up to count (default: automatic)")
    s.add_argument("--ground-tolerance", type=float, help="how far above the lowest foot height a step may be, metres")
    s.add_argument("--feet", help="comma list of foot bones (empty string: no steps)")
    s.add_argument("--hands", help="comma list of hand bones (empty string: no swings)")
    s.add_argument("--body", help="bone the hand speed is measured against (default hips)")
    s.add_argument("--swing-threshold", type=float, help="hand speed in m/s that makes a swoosh (default 3.0)")
    s.add_argument("--swing-preset", help="auto (light or heavy by speed) or a preset such as swoosh-sword")
    s.add_argument("--pan-azimuth", type=float, help="turn the left-right axis from world x, degrees (a camera's azimuth)")
    s.add_argument("--pan-center", type=float, help="position that sounds centred, metres along that axis")
    s.add_argument("--pan-width", type=float, help="distance from the centre that is fully left or right, metres")
    s.add_argument("--variants", type=int, help="how many variants to cycle through (0: the plain recipe)")
    s.add_argument("--seed", type=int)
    s.add_argument("--add", action="append", metavar="FRAME:PRESET[:GAIN[:PAN]]", help="a sound placed by hand")
    s.set_defaults(fn=cmd_detect)

    s = sub.add_parser("mix", help="event list to a stereo 48 kHz WAV exactly as long as the shot")
    s.add_argument("events")
    s.add_argument("--out", required=True, help="new WAV (a .json report is written beside it)")
    s.add_argument("--ambience", help="a loop preset under everything: wind-loop or water-loop")
    s.add_argument("--ambience-db", type=float, default=-30.0, help="its RMS level in dBFS (default -30)")
    s.set_defaults(fn=cmd_mix)

    s = sub.add_parser("verify", help="measure onsets in a WAV or MP4 against the event frames; exit 1 if any is off")
    s.add_argument("audio")
    s.add_argument("--events", required=True)
    s.add_argument("--tolerance-frames", type=float, default=1.0)
    s.add_argument("--out", help="also write the report to this new file")
    s.set_defaults(fn=cmd_verify)

    s = sub.add_parser("mux", help="frame_NNNN.png folder plus WAV into a new MP4")
    s.add_argument("--frames", required=True, help="folder with frame_NNNN.png")
    s.add_argument("--wav", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--fps", type=float, required=True)
    s.add_argument("--crf", type=int, default=18)
    s.set_defaults(fn=cmd_mux)


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    parser = argparse.ArgumentParser(prog="python -m sfxlab.foley", description="Motion foley.")
    add_commands(parser)
    a = parser.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
