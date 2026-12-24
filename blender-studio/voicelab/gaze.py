"""Seeded eye-gaze and blink curves for the face rig (bs.gaze.v1, bs.blink.v1) and the bs.face.v1 bundle.

Part of the Blender Studio voice lab. The rig side is bfs/face.py and bfs/blender/apply_face.py; the same schema
strings and the same sign conventions are used there (a test in bfs/tests/test_face.py feeds this module's output
through the bfs validators).

  gaze   {"schema":"bs.gaze.v1","fps":24,"frames":N,"yaw_deg":[..],"pitch_deg":[..],"seed":1,"targets":[..],...}
         yaw positive = the eyes look to the character's left, pitch positive = up. Degrees, one value per frame.
  blink  {"schema":"bs.blink.v1","fps":24,"frames":N,"lid_scale":[0..1 per frame],"blinks":[start frames],...}
         lid_scale 0 = eye open, 1 = lid fully closed.
  face   {"schema":"bs.face.v1","fps":24,"frames":N,"gaze":{..},"blink":{..},"mouth":{..} or null}

Gaze: starts at (0, 0). A new target is drawn every 0.6 to 2.2 s, inside +-4 degrees horizontally and +-2 degrees
vertically (the defaults; both can be set LOWER, which is how "minimal movement" is a setting). The eyes move to the
new target in a short eased jump (smoothstep over SACCADE_S, no overshoot), then hold. No movement while the mouth is
open: every `quiet range` (seconds) is held constant, at the value the gaze had when the range began (not snapped to
0). A jump that would touch a quiet range is moved to start right after it.

Blink: the lid closes linearly in 0.1 s, stays closed for the idle module's closed-frame count (2 frames at 24 fps),
then opens linearly in 0.15 s. A blink START frame comes from voicelab.idle (`idle_curves(...)["blinks"]`) or is given.
Note the convention: idle.py documents a blink frame as "where a blink starts", bfs.curves.blink_keys treats it as the
first closed frame with a ramp before it; the blink curve here follows idle.py (the ramp starts AT the frame).
A blink whose close, hold and open do not all fit in the clip is dropped (and listed in `dropped_blinks`).

Same seed, frames and fps give the same file, byte for byte (random.Random, no numpy).

CLI:  python -m voicelab.gaze --seconds 2 --fps 24 --seed 1 --out gaze.json [--blink-out blink.json]
          [--blink-seed 1] [--quiet-ranges "0.5-1.4,3-3.5"] [--mouth mouth.json [--mouth-offset-frames 0]
          [--quiet-from-mouth]] [--face-out face.json] [--yaw-max 4] [--pitch-max 2]
Files are never overwritten.
"""

import argparse
import json
import math
import os
import random
import sys

from . import idle

GAZE_SCHEMA = "bs.gaze.v1"
BLINK_SCHEMA = "bs.blink.v1"
FACE_SCHEMA = "bs.face.v1"
MOUTH_SCHEMA = "bfs.anim-curve.v1"

YAW_MAX_DEG = 4.0
PITCH_MAX_DEG = 2.0
YAW_SANITY_DEG = 10.0       # a setting above these is refused: this is a micro-movement module
PITCH_SANITY_DEG = 5.0
INTERVAL_MIN_S = 0.6
INTERVAL_MAX_S = 2.2
SACCADE_S = 0.125           # the eased jump between two targets (3 frames at 24 fps)
MIN_STEP_DEG = 1.0          # a new target is at least this far (combined) from the last one, so every jump is visible
BLINK_CLOSE_S = 0.10
BLINK_OPEN_S = 0.15
MOUTH_OPEN_THRESHOLD = 0.05
QUIET_MERGE_GAP_S = 0.4
QUIET_PAD_S = 0.1


def _smoothstep(u):
    u = 0.0 if u < 0.0 else 1.0 if u > 1.0 else u
    return u * u * (3.0 - 2.0 * u)


def _frames_for(seconds, frames, fps):
    if fps <= 0:
        raise ValueError("fps must be positive")
    if frames is not None:
        if int(frames) < 1:
            raise ValueError("frames must be positive")
        return int(frames)
    if seconds is None or seconds <= 0:
        raise ValueError("seconds must be positive")
    return max(1, int(round(seconds * fps)))


# ---- quiet ranges -----------------------------------------------------------------------------------------------

def parse_ranges(text):
    """'0.5-1.4,3-3.5' -> [(0.5, 1.4), (3.0, 3.5)] (seconds). Empty or None -> []."""
    out = []
    for part in (text or "").split(","):
        part = part.strip()
        if not part:
            continue
        a, sep, b = part.partition("-")
        if not sep:
            raise ValueError(f"quiet range {part!r} must look like 0.5-1.4")
        out.append((float(a), float(b)))
    return normalise_ranges(out)


def normalise_ranges(ranges):
    """Sorted, merged, non-empty (start_s, end_s) pairs. Raises on a negative start or an end before the start."""
    items = []
    for a, b in ranges or []:
        a, b = float(a), float(b)
        if a < 0 or b < a:
            raise ValueError(f"bad quiet range ({a}, {b})")
        if b > a:
            items.append((a, b))
    items.sort()
    merged = []
    for a, b in items:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def quiet_ranges_from_mouth(mouth, threshold=MOUTH_OPEN_THRESHOLD, merge_gap_s=QUIET_MERGE_GAP_S, pad_s=QUIET_PAD_S,
                            offset_frames=0):
    """Seconds ranges where the mouth is open for the line: jaw_open above `threshold`, gaps shorter than
    `merge_gap_s` merged (the mouth closes between words, the line does not), padded by `pad_s` on both sides."""
    fps = float(mouth["fps"])
    jaw = mouth["jaw_open"]
    ranges = []
    start = None
    for i, v in enumerate(jaw):
        if v > threshold and start is None:
            start = i
        elif v <= threshold and start is not None:
            ranges.append((start, i))
            start = None
    if start is not None:
        ranges.append((start, len(jaw)))
    secs = [((a + offset_frames) / fps, (b + offset_frames) / fps) for a, b in ranges]
    merged = []
    for a, b in secs:
        if merged and a - merged[-1][1] < merge_gap_s:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    return normalise_ranges([(max(0.0, a - pad_s), b + pad_s) for a, b in merged])


def _quiet_frames(ranges_s, fps, n):
    """Frame ranges [a, b) (frame indices) for quiet ranges in seconds, clipped to the clip."""
    out = []
    for a, b in ranges_s:
        fa, fb = int(round(a * fps)), int(round(b * fps))
        fa, fb = max(0, fa), min(n, fb)
        if fb > fa:
            out.append((fa, fb))
    return out


# ---- gaze -------------------------------------------------------------------------------------------------------

def gaze_curve(seconds=None, fps=24, seed=1, frames=None, yaw_max_deg=YAW_MAX_DEG, pitch_max_deg=PITCH_MAX_DEG,
               quiet_ranges=(), interval_s=(INTERVAL_MIN_S, INTERVAL_MAX_S), saccade_s=SACCADE_S,
               min_step_deg=MIN_STEP_DEG):
    """A bs.gaze.v1 curve. See the module docstring for the rules."""
    n = _frames_for(seconds, frames, fps)
    if not (0.0 < yaw_max_deg <= YAW_SANITY_DEG) or not (0.0 < pitch_max_deg <= PITCH_SANITY_DEG):
        raise ValueError(f"yaw_max_deg must be in (0, {YAW_SANITY_DEG}] and pitch_max_deg in (0, {PITCH_SANITY_DEG}]")
    lo, hi = interval_s
    if not (0.0 < lo <= hi):
        raise ValueError("interval_s must be 0 < min <= max")
    d = max(1, int(round(saccade_s * fps)))
    quiet_s = normalise_ranges(quiet_ranges)
    quiet = _quiet_frames(quiet_s, fps, n)

    def hits_quiet(start):
        """First quiet range that contains a frame where this jump would change the value, or None."""
        for qa, qb in quiet:
            if start + 1 <= qb - 1 and start + d >= qa:     # changes happen on frames start+1 .. start+d
                return (qa, qb)
        return None

    rng = random.Random(int(seed))
    # draw everything first, so the quiet ranges only SHIFT events and never change the random targets
    events = []
    t = 0.0
    current = (0.0, 0.0)
    while True:
        t += rng.uniform(lo, hi)
        if int(round(t * fps)) >= n:                # the jump would start after the clip ends
            break
        target = current
        for _ in range(20):
            cand = (round(rng.uniform(-yaw_max_deg, yaw_max_deg), 3), round(rng.uniform(-pitch_max_deg, pitch_max_deg), 3))
            target = cand
            if math.hypot(cand[0] - current[0], cand[1] - current[1]) >= min_step_deg:
                break
        events.append([int(round(t * fps)), target])
        current = target

    placed = []
    prev_end = 0
    for start, target in events:
        start = max(start, prev_end)
        while True:
            q = hits_quiet(start)
            if q is None:
                break
            start = q[1] - 1                     # the first changing frame is then q_end, outside the range
            start = max(start, prev_end)
        if start + 1 >= n:
            continue                              # pushed so late that no frame of the clip changes: not a target of this clip
        placed.append((start, target))
        prev_end = start + d

    yaw = [0.0] * n
    pitch = [0.0] * n
    prev = (0.0, 0.0)
    cursor = 0
    for start, target in placed:
        # frames up to and including `start` hold the previous target; the jump eases prev -> target over frames
        # start+1 .. start+d (so the value only CHANGES on those frames)
        for f in range(cursor, min(n, start + 1)):
            yaw[f], pitch[f] = prev
        for f in range(start + 1, min(n, start + d + 1)):
            u = _smoothstep((f - start) / d)
            yaw[f] = prev[0] + (target[0] - prev[0]) * u
            pitch[f] = prev[1] + (target[1] - prev[1]) * u
        cursor = min(n, start + d + 1)
        prev = target
    for f in range(cursor, n):
        yaw[f], pitch[f] = prev

    return {
        "schema": GAZE_SCHEMA,
        "fps": int(fps),
        "frames": n,
        "yaw_deg": [round(v, 4) for v in yaw],
        "pitch_deg": [round(v, 4) for v in pitch],
        "seed": int(seed),
        "limits": {"yaw_max_deg": yaw_max_deg, "pitch_max_deg": pitch_max_deg},
        "interval_s": [lo, hi],
        "saccade_frames": d,
        "targets": [{"frame": s, "yaw_deg": tg[0], "pitch_deg": tg[1]} for s, tg in placed],
        "quiet_ranges_s": [[a, b] for a, b in quiet_s],
        "conventions": "yaw positive = the character's left, pitch positive = up",
    }


# ---- blink ------------------------------------------------------------------------------------------------------

def blink_value(t_s, close_s=BLINK_CLOSE_S, hold_s=0.0, open_s=BLINK_OPEN_S):
    """lid_scale at `t_s` seconds after a blink starts: linear ramp up, hold at 1, linear ramp down, 0 outside."""
    if t_s <= 0.0:
        return 0.0
    if t_s < close_s:
        return t_s / close_s
    if t_s < close_s + hold_s:
        return 1.0
    end = close_s + hold_s + open_s
    if t_s < end:
        return 1.0 - (t_s - close_s - hold_s) / open_s
    return 0.0


def blink_curve(seconds=None, fps=24, seed=1, frames=None, blinks=None, close_s=BLINK_CLOSE_S, open_s=BLINK_OPEN_S,
                hold_frames=None):
    """A bs.blink.v1 curve: lid_scale per frame.

    `blinks` is a list of START frames. When None they come from voicelab.idle for the same seconds, fps and seed
    (the blink schedule that already exists), so the same seed gives the same blinks as the idle file."""
    n = _frames_for(seconds, frames, fps)
    if blinks is None:
        blinks = idle.idle_curves(n / float(fps), fps, seed)["blinks"]
    hold = (idle.blink_closed_frames(fps) if hold_frames is None else int(hold_frames)) / float(fps)
    total = close_s + hold + open_s
    kept, dropped = [], []
    for b in sorted(set(int(x) for x in blinks)):
        (kept if 0 <= b and b + int(math.ceil(total * fps)) <= n - 1 else dropped).append(b)
    lid = [0.0] * n
    for f in range(n):
        v = 0.0
        for b in kept:
            v = max(v, blink_value((f - b) / float(fps), close_s, hold, open_s))
        lid[f] = round(v, 4)
    return {
        "schema": BLINK_SCHEMA,
        "fps": int(fps),
        "frames": n,
        "lid_scale": lid,
        "blinks": kept,
        "dropped_blinks": dropped,
        "close_s": close_s,
        "hold_s": round(hold, 4),
        "open_s": open_s,
        "seed": int(seed),
        "conventions": "lid_scale 0 = open, 1 = closed; the ramp starts at the blink frame (idle.py convention)",
    }


# ---- bundle -----------------------------------------------------------------------------------------------------

def fit_mouth(mouth, frames, offset_frames=0):
    """A bfs.anim-curve.v1 mouth curve placed `offset_frames` into a clip of `frames` frames: padded with closed
    mouth before and after, cut at the end. The input is not changed."""
    if mouth.get("schema") != MOUTH_SCHEMA:
        raise ValueError(f"mouth schema must be {MOUTH_SCHEMA!r}")
    out = {"schema": MOUTH_SCHEMA, "fps": mouth["fps"], "frames": frames}
    for key in ("jaw_open", "round"):
        src = mouth.get(key, [0.0] * int(mouth["frames"]))
        col = [0.0] * frames
        for i, v in enumerate(src):
            j = i + offset_frames
            if 0 <= j < frames:
                col[j] = v
        out[key] = col
    out["duration_s"] = round(frames / float(mouth["fps"]), 4)
    out["source"] = mouth.get("source")
    out["backend"] = mouth.get("backend")
    out["offset_frames"] = offset_frames
    return out


def face_bundle(gaze, blink, mouth=None):
    """A bs.face.v1 bundle. All parts must share fps; frames is the longest part."""
    parts = [p for p in (gaze, blink, mouth) if p is not None]
    if not parts:
        raise ValueError("give at least one of gaze, blink, mouth")
    fps = parts[0]["fps"]
    if any(p["fps"] != fps for p in parts):
        raise ValueError("gaze, blink and mouth must share one fps")
    return {"schema": FACE_SCHEMA, "fps": fps, "frames": max(p["frames"] for p in parts),
            "gaze": gaze, "blink": blink, "mouth": mouth}


def write_json(curve, out_path):
    """Write a curve as JSON. Refuses to overwrite a file (a new version takes a new name)."""
    out_path = os.path.abspath(out_path)
    if os.path.exists(out_path):
        raise FileExistsError(f"{out_path} already exists; use a new file name")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(curve, fh, indent=1)
        fh.write("\n")
    return out_path


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m voicelab.gaze", description="seeded gaze and blink curves")
    p.add_argument("--seconds", type=float)
    p.add_argument("--frames", type=int)
    p.add_argument("--fps", type=int, default=24)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--blink-seed", type=int, help="seed for the blink schedule (default: --seed)")
    p.add_argument("--yaw-max", type=float, default=YAW_MAX_DEG)
    p.add_argument("--pitch-max", type=float, default=PITCH_MAX_DEG)
    p.add_argument("--quiet-ranges", default="", help="seconds, like 0.5-1.4,3-3.5: the gaze holds still there")
    p.add_argument("--mouth", help="a bfs.anim-curve.v1 mouth file (goes in the face bundle)")
    p.add_argument("--mouth-offset-frames", type=int, default=0)
    p.add_argument("--quiet-from-mouth", action="store_true", help="add the ranges where the mouth is open to the quiet ranges")
    p.add_argument("--out", help="gaze JSON")
    p.add_argument("--blink-out", help="blink JSON")
    p.add_argument("--face-out", help="bs.face.v1 bundle JSON (gaze + blink + mouth)")
    a = p.parse_args(argv)
    if not (a.out or a.blink_out or a.face_out):
        p.error("give at least one of --out, --blink-out, --face-out")
    n = _frames_for(a.seconds, a.frames, a.fps)
    mouth = None
    quiet = list(parse_ranges(a.quiet_ranges))
    if a.mouth:
        with open(a.mouth, encoding="utf-8") as fh:
            mouth = fit_mouth(json.load(fh), n, a.mouth_offset_frames)
        if a.quiet_from_mouth:
            quiet += quiet_ranges_from_mouth(mouth)
    gaze = gaze_curve(frames=n, fps=a.fps, seed=a.seed, yaw_max_deg=a.yaw_max, pitch_max_deg=a.pitch_max, quiet_ranges=quiet)
    blink = blink_curve(frames=n, fps=a.fps, seed=a.blink_seed if a.blink_seed is not None else a.seed)
    written = {}
    if a.out:
        written["gaze"] = write_json(gaze, a.out)
    if a.blink_out:
        written["blink"] = write_json(blink, a.blink_out)
    if a.face_out:
        written["face"] = write_json(face_bundle(gaze, blink, mouth), a.face_out)
    print(json.dumps({"written": written, "frames": n, "targets": gaze["targets"], "blinks": blink["blinks"],
                      "quiet_ranges_s": gaze["quiet_ranges_s"]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
