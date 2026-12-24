"""Animate by saying what happens: walk somewhere, turn, strike a pose, hold a prop. Pure Python, tested.

An animation plan (bs.animation.v1):
  {"schema": "bs.animation.v1", "seconds": 8, "base": "idle-breathe",
   "start": {"at": [0, 0], "facing_deg": 0},
   "steps": [{"at_s": 0.0, "walk_to": [0.0, -2.0], "speed": 0.9},
             {"at_s": 2.6, "turn_to_deg": 90, "over_s": 0.5},
             {"at_s": 3.2, "pose": "wave", "hold_s": 1.5},
             {"at_s": 5.0, "hold": "sword", "hand": "R", "for_s": 3.0}]}

Places are metres on the floor [x, y]; facing 0 looks at the camera (-y), 90 looks to the character's left (+x).
It compiles to one ordinary clip (bs.anim-clip.v1): the walk is played at the pace the legs can cover (so the feet
slide little), the root carries the character, poses blend in and out over the idle. Moods go on top with
`apply_mood.py --base <that clip>`: such a clip is marked `locked`, so a mood never changes its pace.
"""

import json
import math
from pathlib import Path

from . import clips

SCHEMA = "bs.animation.v1"
POSE_SCHEMA = "bs.pose.v1"
FPS = 24
DATA = Path(__file__).resolve().parents[1] / "data"
EASE_S = 0.3
A_POSE_DEG = 45.0
ARM_HANG_DEG = 8.0                 # where the arms rest while idling and walking, degrees out from straight down
WALK_SPEED = (0.2, 3.0)
ARM_BONES = ("upper_arm.L", "forearm.L", "hand.L", "upper_arm.R", "forearm.R", "hand.R")


class AnimationError(ValueError):
    pass


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def validate_pose(pose) -> dict:
    if not isinstance(pose, dict) or pose.get("schema") != POSE_SCHEMA:
        raise AnimationError(f"schema must be {POSE_SCHEMA}")
    pid = pose.get("id", "?")
    for key in ("id", "title", "bones", "basis"):
        if key not in pose:
            raise AnimationError(f"pose {pid}: missing {key}")
    for bone, turn in pose["bones"].items():
        if bone not in clips.STANDARD_BONES:
            raise AnimationError(f"pose {pid}: {bone!r} is not one of our bones")
        if not (isinstance(turn, list) and len(turn) == 3 and all(_num(v) and -180 <= v <= 180 for v in turn)):
            raise AnimationError(f"pose {pid}: {bone} takes [x, y, z] degrees, -180 to 180")
    drop = pose.get("hips_drop_legs", 0.0)
    if not (_num(drop) and 0.0 <= drop <= 0.95):
        raise AnimationError(f"pose {pid}: hips_drop_legs is 0 to 0.95 of the leg length")
    for m in pose.get("motion", []):
        if m.get("bone") not in clips.STANDARD_BONES or m.get("axis") not in ("x", "y", "z"):
            raise AnimationError(f"pose {pid}: motion needs a bone and an axis")
        if not (_num(m.get("deg")) and 0 <= m["deg"] <= 90 and _num(m.get("hz")) and 0.1 <= m["hz"] <= 6):
            raise AnimationError(f"pose {pid}: motion deg is 0 to 90 and hz 0.1 to 6")
    return pose


def load_poses(folder=None) -> dict:
    out = {}
    for path in sorted(Path(folder or DATA / "poses").glob("*.json")):
        pose = validate_pose(json.loads(path.read_text(encoding="utf-8")))
        if pose["id"] != path.stem:
            raise AnimationError(f"{path.name}: id {pose['id']} must be the file name")
        out[pose["id"]] = pose
    return out


def validate(plan, poses) -> dict:
    if not isinstance(plan, dict) or plan.get("schema") != SCHEMA:
        raise AnimationError(f"schema must be {SCHEMA}")
    seconds = plan.get("seconds")
    if not (_num(seconds) and 0.25 <= seconds <= 600):
        raise AnimationError("seconds is 0.25 to 600")
    hang = plan.get("arm_hang_deg", ARM_HANG_DEG)
    if not (_num(hang) and 0.0 <= hang <= A_POSE_DEG):
        raise AnimationError(f"arm_hang_deg is 0 to {A_POSE_DEG:g}")
    last_walk_end = 0.0
    for n, step in enumerate(sorted(plan.get("steps", []), key=lambda s: s.get("at_s", -1))):
        at = step.get("at_s")
        if not (_num(at) and 0 <= at <= seconds):
            raise AnimationError(f"step {n}: at_s is 0 to {seconds}")
        kinds = [k for k in ("walk_to", "turn_to_deg", "pose", "hold") if k in step]
        if len(kinds) != 1:
            raise AnimationError(f"step {n}: exactly one of walk_to, turn_to_deg, pose, hold")
        if "walk_to" in step:
            to = step["walk_to"]
            if not (isinstance(to, list) and len(to) == 2 and all(_num(v) and abs(v) <= 1000 for v in to)):
                raise AnimationError(f"step {n}: walk_to is [x, y] in metres")
            speed = step.get("speed", 0.9)
            if not (_num(speed) and WALK_SPEED[0] <= speed <= WALK_SPEED[1]):
                raise AnimationError(f"step {n}: speed is {WALK_SPEED[0]} to {WALK_SPEED[1]} m/s")
            if at < last_walk_end - 1e-6:
                raise AnimationError(f"step {n}: it starts while the walk before it is still going "
                                     f"(until {last_walk_end:.2f} s)")
            last_walk_end = at                                     # the end is known once the start place is
        elif "turn_to_deg" in step:
            if not (_num(step["turn_to_deg"]) and -360 <= step["turn_to_deg"] <= 360):
                raise AnimationError(f"step {n}: turn_to_deg is -360 to 360")
            if not (_num(step.get("over_s", 0.5)) and 0.04 <= step.get("over_s", 0.5) <= 30):
                raise AnimationError(f"step {n}: over_s is 0.04 to 30")
        elif "pose" in step:
            if step["pose"] not in poses:
                raise AnimationError(f"step {n}: no pose {step['pose']!r}; have {', '.join(sorted(poses))}")
            if not (_num(step.get("hold_s", 1.0)) and 0.04 <= step.get("hold_s", 1.0) <= 600):
                raise AnimationError(f"step {n}: hold_s is 0.04 to 600")
        else:
            if not isinstance(step["hold"], str) or step.get("hand", "R") not in ("L", "R"):
                raise AnimationError(f"step {n}: hold takes a prop name and hand L or R")
            if not (_num(step.get("for_s", seconds)) and step.get("for_s", seconds) > 0):
                raise AnimationError(f"step {n}: for_s is above 0")
    return plan


def stride_m(leg_m) -> float:
    """Ground covered in one walk cycle (two steps) by legs of this length swinging as the walk clip does."""
    return 4.0 * leg_m * math.sin(math.radians(clips.WALK["thigh_swing_deg"]))


def ease(x) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


def window(t, start, end, ramp=EASE_S) -> float:
    """0 outside, 1 inside, eased over `ramp` seconds after the start and before the end. Something that begins with
    the shot is already there on its first frame."""
    if not start <= t <= end:
        return 0.0
    return (ease((t - start) / ramp) if start > 0.0 else 1.0) * ease((end - t) / ramp)


def _angle_between(a, b) -> float:
    return (b - a + 180.0) % 360.0 - 180.0


def timeline(plan, leg_m) -> dict:
    """Per frame: place, facing, how much the walk shows (0..1) and where in the walk cycle the legs are (0..1)."""
    start = plan.get("start", {})
    place = list(map(float, start.get("at", [0.0, 0.0])))
    facing = float(start.get("facing_deg", 0.0))
    moves, turns, walks = [], [], []
    steps = sorted(plan.get("steps", []), key=lambda s: s["at_s"])
    here = list(place)
    busy_until = 0.0
    for step in steps:
        if "walk_to" in step:
            if step["at_s"] < busy_until - 1e-6:
                raise AnimationError(f"a walk starts at {step['at_s']} s while the one before is still going "
                                     f"(until {busy_until:.2f} s)")
            to = step["walk_to"]
            dx, dy = to[0] - here[0], to[1] - here[1]
            far = math.hypot(dx, dy)
            if far < 1e-4:
                continue
            last = step["at_s"] + far / step.get("speed", 0.9)
            moves.append((step["at_s"], last, list(here), list(to)))
            turns.append((step["at_s"], 0.35, math.degrees(math.atan2(dx, -dy))))
            walks.append({"from_s": step["at_s"], "to_s": round(last, 3), "metres": round(far, 3),
                          "cycles": round(far / stride_m(leg_m), 3)})
            here, busy_until = list(to), last
        elif "turn_to_deg" in step:
            turns.append((step["at_s"], step.get("over_s", 0.5), float(step["turn_to_deg"])))
    turns.sort()
    frames = int(round(plan["seconds"] * FPS)) + 1
    out = {"place": [], "facing": [], "walk": [], "phase": [], "walks": walks}
    travelled, at = 0.0, list(place)
    for f in range(frames):
        t = f / FPS
        share, new = 0.0, list(place)
        for begin, end, a, b in moves:
            if t >= end:
                new = list(b)
            elif t >= begin:
                k = (t - begin) / (end - begin)
                new = [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k]
            share = max(share, window(t, begin, end, min(EASE_S, (end - begin) / 2.0)))
        travelled += math.hypot(new[0] - at[0], new[1] - at[1])
        at = new
        angle = facing
        for begin, over, target in turns:
            if t >= begin:
                angle = angle + _angle_between(angle, target) * ease((t - begin) / over)
        out["place"].append([round(at[0], 5), round(at[1], 5)])
        out["facing"].append(round(angle, 4))
        out["walk"].append(round(share, 4))
        out["phase"].append(round((travelled / stride_m(leg_m)) % 1.0, 5))
    if busy_until > plan["seconds"] + 1e-6:
        out["cut_off_s"] = round(busy_until - plan["seconds"], 3)
    return out


def _clip(name):
    return clips.load_clip(DATA / "animations" / f"{name}.json")


def compile_plan(plan, leg_m, poses=None, clip_id="animation") -> dict:
    """{"clip": bs.anim-clip.v1, "props": [...], "report": ...}. `leg_m` is the rig's hip-to-ankle length."""
    poses = poses if poses is not None else load_poses()
    validate(plan, poses)
    if not (_num(leg_m) and 0.05 <= leg_m <= 20):
        raise AnimationError("leg length is 0.05 to 20 m")
    idle = _clip(plan.get("base", "idle-breathe"))
    walk = _clip("walk-cycle")
    idle_rows, walk_rows = clips.per_frame_values(idle), clips.per_frame_values(walk)
    idle_last, walk_last = clips.frame_count(idle), clips.frame_count(walk)
    line = timeline(plan, leg_m)
    frames = len(line["place"])
    posed = [s for s in plan.get("steps", []) if "pose" in s]
    keys = {(b, c) for rows in (idle_rows, walk_rows) for row in rows.values() for b, ch in row.items() for c in ch}
    for step in posed:
        pose = poses[step["pose"]]
        keys |= {(b, f"rot_{a}_deg") for b in pose["bones"] for a in "xyz"}
        keys |= {(m["bone"], f"rot_{m['axis']}_deg") for m in pose.get("motion", [])}
        if pose.get("hips_drop_legs"):
            keys.add(("hips", "loc_z_m"))
    keys |= {("root", "loc_x_m"), ("root", "loc_y_m"), ("root", "rot_z_deg")}
    lower = A_POSE_DEG - plan.get("arm_hang_deg", ARM_HANG_DEG)
    resting = {"upper_arm.L": lower, "upper_arm.R": -lower}         # +y lowers the left arm, -y the right
    keys |= {(b, "rot_y_deg") for b in resting}

    def sample(rows, last, f, bone, channel):
        return rows.get(f % last if last else 0, {}).get(bone, {}).get(channel, 0.0)

    out = []
    leg_scale = leg_m / 0.85                      # the walk clip's hip bob is written for legs of about 0.85 m
    for f in range(frames):
        t, share = f / FPS, line["walk"][f]
        walk_at = line["phase"][f] * walk_last
        low, part = int(walk_at), walk_at - int(walk_at)
        weights = [(poses[s["pose"]], window(t, s["at_s"], s["at_s"] + s.get("hold_s", 1.0) + EASE_S), s)
                   for s in posed]
        for bone, channel in sorted(keys):
            if bone == "root":
                value = {"loc_x_m": line["place"][f][0], "loc_y_m": line["place"][f][1],
                         "rot_z_deg": line["facing"][f]}.get(channel, 0.0)
                out.append([f, bone, channel, round(value, 5)])
                continue
            walking = (sample(walk_rows, walk_last, low, bone, channel) * (1 - part)
                       + sample(walk_rows, walk_last, low + 1, bone, channel) * part)
            if channel.startswith("loc_"):
                walking *= leg_scale
            value = sample(idle_rows, idle_last, f, bone, channel) * (1 - share) + walking * share
            if channel == "rot_y_deg" and bone in resting:
                value += resting[bone]                    # poses below are still measured from the A-pose
            for pose, w, step in weights:
                if w <= 0.0:
                    continue
                if bone in pose["bones"] and channel.startswith("rot_"):
                    target = pose["bones"][bone]["xyz".index(channel[4])]
                    value += w * (target - value)
                if bone == "hips" and channel == "loc_z_m" and pose.get("hips_drop_legs"):
                    value -= w * pose["hips_drop_legs"] * leg_m
                for m in pose.get("motion", []):
                    if m["bone"] == bone and channel == f"rot_{m['axis']}_deg":
                        value += w * m["deg"] * math.sin(2 * math.pi * m["hz"] * (t - step["at_s"]))
            out.append([f, bone, channel, round(value, 5)])
    clip = {"schema": clips.SCHEMA, "id": clip_id, "name": clip_id.replace("-", " "),
            "duration_s": (frames - 1) / FPS, "fps": FPS, "loop": False, "locked": True,
            "arm_hang_deg": plan.get("arm_hang_deg", ARM_HANG_DEG),
            "bones_used": sorted({r[1] for r in out}), "keyframes": out, "minimal_movement": 1.0,
            "basis": f"compiled by bfs.animate for legs of {leg_m:.3f} m; walk and idle clips and house poses"}
    clips.validate_clip(clip)
    props = [{"prop": s["hold"], "hand": s.get("hand", "R"), "from_s": s["at_s"],
              "to_s": round(min(plan["seconds"], s["at_s"] + s.get("for_s", plan["seconds"])), 3)}
             for s in plan.get("steps", []) if "hold" in s]
    report = {"frames": frames, "leg_m": round(leg_m, 4), "stride_m": round(stride_m(leg_m), 4),
              "walks": line["walks"], "poses": [s["pose"] for s in posed], "ends_at": line["place"][-1],
              "ends_facing_deg": line["facing"][-1], "cut_off_s": line.get("cut_off_s", 0.0)}
    return {"clip": clip, "props": props, "report": report}
