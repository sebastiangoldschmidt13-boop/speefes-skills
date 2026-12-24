"""Animation clip maths, pure Python so it is tested without Blender.

A clip is a JSON file (schema bs.anim-clip.v1) in data\\animations\\. It holds keyframes as small rows
[frame, bone, channel, value]. This module validates a clip, scales it, and turns it into per-bone key lists
that bfs\\blender\\apply_clip.py writes into an armature.

Conventions (the same as CONTRACT.md and bfs.curves: the character faces -Y, its left side is +X, +Z is up)
  channels   rot_x_deg rot_y_deg rot_z_deg   rotation about the ARMATURE axes, whatever the bone roll;
                                             applied as Rz @ Ry @ Rx (the same helper the walk cycle uses)
             loc_x_m loc_y_m loc_z_m         offset in armature axes, metres
  rot_x_deg  positive = pitch down (a nod); thigh swing forward is negative
  rot_y_deg  positive = lifts the character's RIGHT arm (bones ending in .R) outward and up; negative lifts the left
  rot_z_deg  positive = turns toward the character's left
  frame      0 based clip frames, 0..duration_s * fps inclusive. A loop clip repeats from its last frame back to
             its first, so its last frame holds the same values as its first.

Amplitude: every value in a clip is multiplied by clip["minimal_movement"] * the caller's `minimal` factor
(both 0..1, 1.0 = the keys as stored). Scaling is plain multiplication of every key, so the shape, the timing and
a loop's closure never change. 0 gives the rest pose.
"""

import json
import math
from pathlib import Path

SCHEMA = "bs.anim-clip.v1"
CHANNELS = ("rot_x_deg", "rot_y_deg", "rot_z_deg", "loc_x_m", "loc_y_m", "loc_z_m")
ROT_CHANNELS = CHANNELS[:3]
LOC_CHANNELS = CHANNELS[3:]
STANDARD_BONES = (
    "root", "hips", "spine", "chest", "neck", "head", "jaw",
    "shoulder.L", "upper_arm.L", "forearm.L", "hand.L",
    "shoulder.R", "upper_arm.R", "forearm.R", "hand.R",
    "thigh.L", "shin.L", "foot.L", "thigh.R", "shin.R", "foot.R",
)
REQUIRED_FIELDS = ("schema", "id", "name", "duration_s", "fps", "loop", "bones_used", "keyframes",
                   "minimal_movement", "basis")
LOOP_TOLERANCE = 0.01


class ClipError(ValueError):
    pass


def load_clip(path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    validate_clip(data)
    return data


def frame_count(clip) -> int:
    """The last frame number: duration_s * fps, rounded to a whole frame."""
    return int(round(float(clip["duration_s"]) * float(clip["fps"])))


def validate_clip(clip) -> dict:
    """Raise ClipError if the clip breaks the schema; return it otherwise."""
    if not isinstance(clip, dict):
        raise ClipError("a clip must be a JSON object")
    for key in REQUIRED_FIELDS:
        if key not in clip:
            raise ClipError(f"missing field '{key}'")
    if clip["schema"] != SCHEMA:
        raise ClipError(f"schema must be {SCHEMA!r}, got {clip['schema']!r}")
    if not isinstance(clip["id"], str) or not clip["id"] or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in clip["id"]):
        raise ClipError("id must be lower case letters, digits and dashes")
    if not isinstance(clip["name"], str) or not clip["name"]:
        raise ClipError("name must be a non-empty string")
    if not _num(clip["duration_s"]) or clip["duration_s"] <= 0:
        raise ClipError("duration_s must be a positive number")
    if clip["fps"] != 24:
        raise ClipError("fps must be 24")
    if not isinstance(clip["loop"], bool):
        raise ClipError("loop must be true or false")
    if not _num(clip["minimal_movement"]) or not 0.0 <= clip["minimal_movement"] <= 1.0:
        raise ClipError("minimal_movement must be a number from 0 to 1")
    if not isinstance(clip["basis"], str) or not clip["basis"].strip():
        raise ClipError("basis must say where the values come from")
    bones = clip["bones_used"]
    if not isinstance(bones, list) or not bones or len(set(bones)) != len(bones):
        raise ClipError("bones_used must be a non-empty list without repeats")
    for bone in bones:
        if bone not in STANDARD_BONES:
            raise ClipError(f"bones_used holds a non-standard bone name: {bone!r}")
    keys = clip["keyframes"]
    if not isinstance(keys, list) or not keys:
        raise ClipError("keyframes must be a non-empty list")
    last = frame_count(clip)
    seen = set()
    for row in keys:
        if not isinstance(row, list) or len(row) != 4:
            raise ClipError(f"a keyframe must be [frame, bone, channel, value], got {row!r}")
        frame, bone, channel, value = row
        if not isinstance(frame, int) or isinstance(frame, bool) or not 0 <= frame <= last:
            raise ClipError(f"frame must be a whole number 0..{last}, got {frame!r}")
        if bone not in bones:
            raise ClipError(f"keyframe bone {bone!r} is not in bones_used")
        if channel not in CHANNELS:
            raise ClipError(f"unknown channel {channel!r}")
        if not _num(value):
            raise ClipError(f"keyframe value must be a number, got {value!r}")
        if (frame, bone, channel) in seen:
            raise ClipError(f"two keys for frame {frame}, {bone}, {channel}")
        seen.add((frame, bone, channel))
    used = {row[1] for row in keys}
    if used != set(bones):
        raise ClipError(f"bones_used and the keyframes disagree: {sorted(used ^ set(bones))}")
    return clip


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def effective_scale(clip, minimal=1.0) -> float:
    if not _num(minimal) or not 0.0 <= minimal <= 1.0:
        raise ClipError("--minimal must be a number from 0 to 1")
    return float(clip["minimal_movement"]) * float(minimal)


def scaled_keyframes(clip, minimal=1.0) -> list:
    """The keyframe rows with every value multiplied by the same factor. Frames, bones and channels are kept."""
    k = effective_scale(clip, minimal)
    return [[f, b, c, v * k] for f, b, c, v in clip["keyframes"]]


def sample(points, frame):
    """Linear value of a sorted [(frame, value)] list at `frame`, held outside the range."""
    if frame <= points[0][0]:
        return points[0][1]
    for (f0, v0), (f1, v1) in zip(points, points[1:]):
        if f0 <= frame <= f1:
            return v0 if f1 == f0 else v0 + (v1 - v0) * (frame - f0) / (f1 - f0)
    return points[-1][1]


def bone_plan(clip, minimal=1.0) -> dict:
    """{bone: {"rot": [(frame, (rx, ry, rz) degrees)], "loc": [(frame, (x, y, z) metres)]}}.

    A bone's rotation is keyed as one quaternion, so every rotation channel is read at every frame that any of the
    bone's rotation channels has a key (linear between that channel's own keys). The same for location.
    Values are scaled by effective_scale. A bone without rotation keys has no "rot" entry (and likewise "loc")."""
    plan = {}
    rows = scaled_keyframes(clip, minimal)
    for bone in clip["bones_used"]:
        entry = {}
        for kind, channels in (("rot", ROT_CHANNELS), ("loc", LOC_CHANNELS)):
            per = {c: sorted((f, v) for f, b, ch, v in rows if b == bone and ch == c) for c in channels}
            frames = sorted({f for pts in per.values() for f, _ in pts})
            if not frames:
                continue
            entry[kind] = [(f, tuple(sample(per[c], f) if per[c] else 0.0 for c in channels)) for f in frames]
        plan[bone] = entry
    return plan


def per_frame_values(clip, minimal=1.0) -> dict:
    """{frame: {bone: {channel: value}}} for every whole frame 0..last, linear between keys. For tests and tables."""
    rows = scaled_keyframes(clip, minimal)
    out = {f: {} for f in range(frame_count(clip) + 1)}
    for bone in clip["bones_used"]:
        for channel in CHANNELS:
            pts = sorted((f, v) for f, b, c, v in rows if b == bone and c == channel)
            if not pts:
                continue
            for f in out:
                out[f].setdefault(bone, {})[channel] = sample(pts, f)
    return out


def loop_error(clip) -> float:
    """Largest |value at the last frame - value at the first frame| over every bone and channel keyed in the clip.
    0.0 for a clip that closes. Meaningful for loop clips."""
    values = per_frame_values(clip)
    first, last = values[0], values[frame_count(clip)]
    worst = 0.0
    for bone, chans in first.items():
        for channel, v in chans.items():
            worst = max(worst, abs(last[bone][channel] - v))
    return worst


def proof_frames(last_frame, count=12) -> list:
    """`count` different frame numbers from 0..last_frame that always include 0, the middle (last_frame // 2) and
    the last frame. The rest are evenly spaced (rounded); the even point nearest the middle gives way to it."""
    if last_frame + 1 <= count:
        return list(range(last_frame + 1))
    mid = last_frame // 2
    chosen = {round(i * last_frame / (count - 1)) for i in range(count)}
    if mid not in chosen:
        chosen.discard(min((f for f in chosen if f not in (0, last_frame)), key=lambda f: abs(f - mid)))
        chosen.add(mid)
    while len(chosen) < count:      # rounding can merge two points when the clip is short
        chosen.add(max((f for f in range(last_frame + 1) if f not in chosen),
                       key=lambda f: (min(abs(f - c) for c in chosen), -f)))
    return sorted(chosen)


# ---- the walk cycle ----------------------------------------------------------------------------------
# These constants are the ones in bfs\blender\charlib.make_walk (degrees, metres). tests/test_clips.py runs the real
# make_walk against a recording stand-in for Blender and checks every key against walk_keys() below, so a change in
# charlib that is not copied here fails the test.

WALK_FRAMES = 48
WALK_KEY_STEP = 4
WALK = {
    "thigh_swing_deg": 28.0, "shin_flex_deg": 38.0, "foot_follow": 0.6,
    "upper_arm_swing_deg": 22.0, "forearm_base_deg": 10.0, "forearm_extra_deg": 16.0,
    "hips_bob_m": 0.012, "hips_turn_deg": 4.0, "chest_turn_deg": 5.0, "head_turn_deg": 2.0,
}


def walk_values(frame, height_m=1.75, frames=WALK_FRAMES) -> dict:
    """The walk pose at clip frame `frame` (0 based; charlib's Blender frame is frame + 1) as
    {bone: {channel: value}}, taken from make_walk. `height_m` only sets the hips bob (amp = height / 1.75, 0.7..1.3);
    the blocky base is 1.8 m tall, so the stored clip uses amp for 1.8 m."""
    w = WALK
    amp = max(0.7, min(1.3, height_m / 1.75))
    phi = 2.0 * math.pi * frame / frames
    s, c = math.sin(phi), math.cos(phi)
    out = {}
    for side, sign in (("L", 1.0), ("R", -1.0)):
        sp, cp = sign * s, sign * c
        thigh = -w["thigh_swing_deg"] * sp
        flex = w["shin_flex_deg"] * max(0.0, cp)
        out["thigh." + side] = {"rot_x_deg": thigh}
        out["shin." + side] = {"rot_x_deg": flex}
        out["foot." + side] = {"rot_x_deg": -(thigh + flex) * w["foot_follow"]}
        out["upper_arm." + side] = {"rot_x_deg": w["upper_arm_swing_deg"] * sp}
        out["forearm." + side] = {"rot_x_deg": -(w["forearm_base_deg"] + w["forearm_extra_deg"] * max(0.0, -sp))}
    out["hips"] = {"loc_z_m": w["hips_bob_m"] * amp * math.cos(2 * phi), "rot_z_deg": w["hips_turn_deg"] * s}
    out["chest"] = {"rot_z_deg": -w["chest_turn_deg"] * s}
    out["head"] = {"rot_z_deg": w["head_turn_deg"] * s}
    return out


def walk_keys(height_m=1.75, frames=WALK_FRAMES, step=WALK_KEY_STEP) -> list:
    """Keyframe rows [frame, bone, channel, value] for the walk, at frames 0, step, ... frames (0 and frames equal)."""
    rows = []
    for f in list(range(0, frames, step)) + [frames]:
        for bone, chans in walk_values(f, height_m, frames).items():
            for channel, value in chans.items():
                rows.append([f, bone, channel, round(value, 6)])
    return rows
