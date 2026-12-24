"""Generate the animation clip files in data\\animations\\ (one JSON per clip, schema bs.anim-clip.v1).

    python -m bfs.clipgen [--out data\\animations] [--list]

Never overwrites: a file that already exists with different content stops the run (change the clip and its id or
version it by hand). A file that already holds exactly the same content is left as it is.

All values except the walk are a house choice, to be judged by eye. The walk values are the ones in
bfs\\blender\\charlib.make_walk (see bfs.clips.WALK).

Shape of the authored clips: a key is (fraction of the clip length, value); the generator turns the fraction into a
whole frame (fraction * last frame, rounded). Bones not named in a clip keep the rest pose (the A-pose).
"""

import json
import math
import sys
from pathlib import Path

from . import clips

HOUSE = "house choice, to be judged by eye"
WALK_BASIS = "values copied from bfs/blender/charlib.make_walk (the existing walk of the three base characters); bob scaled for a 1.8 m body"
FPS = 24


def _rows(clip_len, spec):
    """spec: {(bone, channel): [(fraction, value), ...]} -> sorted keyframe rows."""
    rows = []
    for (bone, channel), pts in spec.items():
        frames = {}
        for frac, value in pts:
            frames[int(round(frac * clip_len))] = round(float(value), 6)   # a later key on the same frame wins
        for f, v in frames.items():
            rows.append([f, bone, channel, v])
    rows.sort(key=lambda r: (r[1], r[2], r[0]))
    return rows


def _sine_loop(clip_len, step, fn):
    """Keys every `step` frames over a loop; fn(phase 0..1) -> value. The last key (phase 1) equals the first."""
    frames = list(range(0, clip_len, step)) + [clip_len]
    return [(f / clip_len, fn(f / clip_len)) for f in frames]


def _make(cid, name, duration_s, loop, spec, purpose, basis=HOUSE, notes=""):
    last = int(round(duration_s * FPS))
    rows = _rows(last, spec)
    bones = sorted({r[1] for r in rows}, key=clips.STANDARD_BONES.index)
    clip = {
        "schema": clips.SCHEMA, "id": cid, "name": name, "duration_s": duration_s, "fps": FPS, "loop": loop,
        "frames": last, "bones_used": bones, "minimal_movement": 1.0, "basis": basis, "purpose": purpose,
        "units": "degrees about armature axes (rot_*), metres (loc_*); character faces -Y, left side +X",
        "keyframe_format": "[frame, bone, channel, value]; frames are 0 based clip frames",
        "keyframes": rows,
    }
    if notes:
        clip["notes"] = notes
    clips.validate_clip(clip)
    return clip


def build_all() -> list:
    out = []

    # idle-breathe: 4 s loop, chest leans back a little as it fills (the same sign bfs.curves uses for breath),
    # both shoulders rise a little with it.
    n = 96
    breath = lambda p: 0.5 - 0.5 * math.cos(2 * math.pi * p)
    spec = {
        ("chest", "rot_x_deg"): _sine_loop(n, 12, lambda p: -1.2 * breath(p)),
        ("shoulder.R", "rot_y_deg"): _sine_loop(n, 12, lambda p: 0.8 * breath(p)),
        ("shoulder.L", "rot_y_deg"): _sine_loop(n, 12, lambda p: -0.8 * breath(p)),
    }
    out.append(_make("idle-breathe", "Idle breathe", 4.0, True, spec,
                     "Chest and shoulders only. Lay it under anything for a body that is not dead still."))

    # idle-weight-shift: 6 s loop, the hips roll and slide a few millimetres to one side and back to the other.
    n = 144
    sway = lambda p: math.sin(2 * math.pi * p)
    spec = {
        ("hips", "rot_y_deg"): _sine_loop(n, 12, lambda p: 0.8 * sway(p)),
        ("hips", "loc_x_m"): _sine_loop(n, 12, lambda p: 0.005 * sway(p)),
    }
    out.append(_make("idle-weight-shift", "Idle weight shift", 6.0, True, spec,
                     "Hips only, very small: 0.8 degrees of roll and 5 mm of slide each way."))

    # nod-yes: 0.8 s once, two dips of the chin (positive rot_x = chin down), back to rest. The second dip falls on the
    # middle of the clip (a first draft put the middle on the trough between the dips, which made a mid-frame check say nothing).
    spec = {("head", "rot_x_deg"): [(0.0, 0), (0.2, 11), (0.35, -1), (0.5, 8), (0.7, -0.5), (1.0, 0)]}
    out.append(_make("nod-yes", "Nod yes", 0.8, False, spec,
                     "Head only. Two nods, ends at rest."))

    # wave-hand: 1.6 s once, the right arm lifts outward and up, the forearm swings three times, the arm comes down.
    # rot_y positive lifts the character's right arm; the forearm is a child of the upper arm, so its sweep is
    # about the same armature Y axis.
    spec = {
        ("upper_arm.R", "rot_y_deg"): [(0.0, 0), (0.2, 80), (0.8, 80), (1.0, 0)],
        ("forearm.R", "rot_y_deg"): [(0.0, 0), (0.2, 25), (0.3, 43), (0.4, 7), (0.5, 43), (0.6, 7), (0.7, 43),
                                     (0.8, 25), (1.0, 0)],
    }
    out.append(_make("wave-hand", "Wave hand", 1.6, False, spec,
                     "Right arm only (the character's right, bones ending .R). Raise, three sweeps, lower."))

    # shrug: 1.0 s once, shoulders rise, forearms come forward (negative rot_x), hold, release.
    spec = {
        ("shoulder.R", "rot_y_deg"): [(0.0, 0), (0.35, 14), (0.6, 14), (1.0, 0)],
        ("shoulder.L", "rot_y_deg"): [(0.0, 0), (0.35, -14), (0.6, -14), (1.0, 0)],
        ("forearm.R", "rot_x_deg"): [(0.0, 0), (0.35, -35), (0.6, -35), (1.0, 0)],
        ("forearm.L", "rot_x_deg"): [(0.0, 0), (0.35, -35), (0.6, -35), (1.0, 0)],
    }
    out.append(_make("shrug", "Shrug", 1.0, False, spec,
                     "Both arms: shoulders up 14 degrees, forearms 35 degrees forward, hold, release."))

    # walk-cycle: 48 frames, loop, keys every 4 frames, the values of charlib.make_walk.
    rows = clips.walk_keys(height_m=1.8)
    bones = sorted({r[1] for r in rows}, key=clips.STANDARD_BONES.index)
    walk = {
        "schema": clips.SCHEMA, "id": "walk-cycle", "name": "Walk cycle", "duration_s": 2.0, "fps": FPS, "loop": True,
        "frames": 48, "bones_used": bones, "minimal_movement": 1.0, "basis": WALK_BASIS,
        "purpose": "The walk the three base characters already carry, as a clip, so it can be applied to a character copy and scaled.",
        "units": "degrees about armature axes (rot_*), metres (loc_*); character faces -Y, left side +X",
        "keyframe_format": "[frame, bone, channel, value]; frames are 0 based clip frames (Blender frame = frame + 1)",
        "keyframes": rows,
    }
    clips.validate_clip(walk)
    out.append(walk)

    # turn-head-left: 1.2 s once, a glance: the head turns left (positive rot_z), holds, comes back.
    spec = {("head", "rot_z_deg"): [(0.0, 0), (0.45, 40), (0.6, 40), (1.0, 0)]}
    out.append(_make("turn-head-left", "Turn head left", 1.2, False, spec,
                     "Head yaw only. A glance to the character's left and back to rest."))
    return out


def write_all(out_dir) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    result = {}
    for clip in build_all():
        path = out_dir / (clip["id"] + ".json")
        text = json.dumps(clip, indent=1) + "\n"
        if path.exists():
            if path.read_text(encoding="utf-8") != text:
                raise SystemExit(f"refused: {path} already exists with different content (never overwritten)")
            result[clip["id"]] = "unchanged"
            continue
        path.write_text(text, encoding="utf-8")
        result[clip["id"]] = "written"
    return result


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    out = Path(__file__).resolve().parents[1] / "data" / "animations"
    if "--out" in argv:
        out = Path(argv[argv.index("--out") + 1])
    if "--list" in argv:
        for clip in build_all():
            print(clip["id"], clip["duration_s"], "s", "loop" if clip["loop"] else "once", len(clip["keyframes"]), "keys")
        return 0
    for cid, state in write_all(out).items():
        print(f"{state:9} {cid}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
