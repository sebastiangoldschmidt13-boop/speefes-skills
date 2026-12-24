"""Arcade motion set: small cartoon clips for the Blender Studio apply script, written as bs.anim-clip.v1 JSON.

  python arcade_motion.py list                       the clip ids and what each one shows
  python arcade_motion.py write <out_dir>            write every clip as <id>.json into out_dir
  python arcade_motion.py check <clip.json> ...      validate clips with the Blender Studio clip maths (needs the
                                                     blender-studio repo; set BFS_REPO or use the default path)

Each clip is keyed by hand in CLIPS below, in the house units of the clip format: degrees for rot_*_deg about the
armature axes (positive rot_x = pitch down, positive rot_y = right arm out and up, positive rot_z = turn left), and
metres for loc_*_m. Frames are 0 based at 24 fps. A loop clip repeats, so its last frame equals its first.

The motion language, from general cartoon principles (NOT read from the reference video: at one frame per second it showed no squash or anticipation):
  anticipation (a small move the other way) -> the action -> overshoot -> settle to rest.
  Every clip ends at rest or on its loop start, so clips can be chained without a snap.
"""
from __future__ import annotations

import json
import os
import pathlib
import sys

sys.dont_write_bytecode = True

SCHEMA = "bs.anim-clip.v1"
FPS = 24
DEFAULT_REPO = pathlib.Path(os.environ.get("BFS_REPO", r"<blender-studio>"))


def _clip(cid: str, name: str, seconds: float, loop: bool, purpose: str, keys: list[tuple]) -> dict:
    frames = int(round(seconds * FPS))
    bones = sorted({k[1] for k in keys})
    return {
        "schema": SCHEMA,
        "id": cid,
        "name": name,
        "duration_s": seconds,
        "fps": FPS,
        "loop": loop,
        "frames": frames,
        "bones_used": bones,
        "minimal_movement": 1.0,
        "basis": "arcade motion set, keyed by hand from the arcade motion rules; judge by eye and by the proof frames",
        "purpose": purpose,
        "units": "degrees about armature axes (rot_*), metres (loc_*); character faces -Y, left side +X",
        "keyframe_format": "[frame, bone, channel, value]; frames are 0 based clip frames",
        "keyframes": [[f, b, c, float(v)] for f, b, c, v in keys],
    }


# Keys: (frame, bone, channel, value). Frames at 24 fps.
CLIPS: dict[str, dict] = {
    "arcade-squash-land": _clip(
        "arcade-squash-land", "Arcade squash on landing", 0.5, False,
        "Hips drop on impact, overshoot up, settle. The chest leans into the landing.",
        [
            (0, "hips", "loc_z_m", 0.0), (3, "hips", "loc_z_m", -0.07), (6, "hips", "loc_z_m", 0.02),
            (9, "hips", "loc_z_m", -0.005), (12, "hips", "loc_z_m", 0.0),
            (0, "chest", "rot_x_deg", 0.0), (3, "chest", "rot_x_deg", 9.0), (7, "chest", "rot_x_deg", -2.0),
            (12, "chest", "rot_x_deg", 0.0),
        ],
    ),
    "arcade-anticipate-shot": _clip(
        "arcade-anticipate-shot", "Arcade anticipation before a shot", 0.75, False,
        "Lean back and raise the right arm, snap forward on the shot, recoil, settle.",
        [
            (0, "chest", "rot_x_deg", 0.0), (6, "chest", "rot_x_deg", -8.0), (11, "chest", "rot_x_deg", 12.0),
            (14, "chest", "rot_x_deg", 4.0), (18, "chest", "rot_x_deg", 0.0),
            (0, "upper_arm.R", "rot_y_deg", 0.0), (6, "upper_arm.R", "rot_y_deg", 28.0),
            (11, "upper_arm.R", "rot_y_deg", 10.0), (18, "upper_arm.R", "rot_y_deg", 0.0),
            (0, "hips", "loc_z_m", 0.0), (6, "hips", "loc_z_m", -0.02), (11, "hips", "loc_z_m", 0.0),
            (18, "hips", "loc_z_m", 0.0),
        ],
    ),
    "arcade-hop-pop": _clip(
        "arcade-hop-pop", "Arcade hop with overshoot", 0.8, False,
        "A small hop: crouch, jump, overshoot a little, land, settle. For a reward or a happy beat.",
        [
            (0, "hips", "loc_z_m", 0.0), (4, "hips", "loc_z_m", -0.05), (10, "hips", "loc_z_m", 0.16),
            (14, "hips", "loc_z_m", 0.0), (17, "hips", "loc_z_m", -0.03), (19, "hips", "loc_z_m", 0.0),
            (0, "upper_arm.L", "rot_y_deg", 0.0), (10, "upper_arm.L", "rot_y_deg", -40.0),
            (19, "upper_arm.L", "rot_y_deg", 0.0),
            (0, "upper_arm.R", "rot_y_deg", 0.0), (10, "upper_arm.R", "rot_y_deg", 40.0),
            (19, "upper_arm.R", "rot_y_deg", 0.0),
        ],
    ),
    "arcade-idle-bob": _clip(
        "arcade-idle-bob", "Arcade idle bob (loops)", 1.5, True,
        "A slow bob with a head look left and right. Loops: the last frame equals the first.",
        [
            (0, "hips", "loc_z_m", 0.0), (18, "hips", "loc_z_m", 0.035), (36, "hips", "loc_z_m", 0.0),
            (0, "chest", "rot_x_deg", 0.0), (18, "chest", "rot_x_deg", -3.0), (36, "chest", "rot_x_deg", 0.0),
            (0, "head", "rot_z_deg", 0.0), (9, "head", "rot_z_deg", 11.0), (18, "head", "rot_z_deg", 0.0),
            (27, "head", "rot_z_deg", -11.0), (36, "head", "rot_z_deg", 0.0),
        ],
    ),
    "arcade-hit-recoil": _clip(
        "arcade-hit-recoil", "Arcade hit recoil", 0.5, False,
        "A sharp knock back, the head lags and rights itself. Use on a hit or a shove.",
        [
            (0, "chest", "rot_x_deg", 0.0), (2, "chest", "rot_x_deg", -11.0), (6, "chest", "rot_x_deg", 3.0),
            (9, "chest", "rot_x_deg", 0.0),
            (0, "head", "rot_x_deg", 0.0), (3, "head", "rot_x_deg", -9.0), (8, "head", "rot_x_deg", 2.0),
            (9, "head", "rot_x_deg", 0.0),
            (12, "chest", "rot_x_deg", 0.0), (12, "head", "rot_x_deg", 0.0),
        ],
    ),
    "arcade-celebrate-wiggle": _clip(
        "arcade-celebrate-wiggle", "Arcade celebrate wiggle", 1.2, False,
        "Both arms swing up and down out of step, the hips rock. For a win or a claim.",
        [
            (0, "upper_arm.L", "rot_y_deg", 0.0), (7, "upper_arm.L", "rot_y_deg", -35.0),
            (14, "upper_arm.L", "rot_y_deg", 5.0), (21, "upper_arm.L", "rot_y_deg", -35.0),
            (28, "upper_arm.L", "rot_y_deg", 0.0),
            (0, "upper_arm.R", "rot_y_deg", 0.0), (7, "upper_arm.R", "rot_y_deg", 5.0),
            (14, "upper_arm.R", "rot_y_deg", -35.0), (21, "upper_arm.R", "rot_y_deg", 5.0),
            (28, "upper_arm.R", "rot_y_deg", 0.0),
            (0, "hips", "rot_z_deg", 0.0), (7, "hips", "rot_z_deg", 8.0), (14, "hips", "rot_z_deg", -8.0),
            (21, "hips", "rot_z_deg", 8.0), (28, "hips", "rot_z_deg", 0.0),
        ],
    ),
}


def write(out_dir: pathlib.Path) -> list[pathlib.Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for cid, clip in CLIPS.items():
        path = out_dir / f"{cid}.json"
        text = json.dumps(clip, indent=1) + "\n"
        if path.exists() and path.read_text(encoding="utf-8") != text:
            raise SystemExit(f"refusing to overwrite a different {path}; move it aside first")
        path.write_text(text, encoding="utf-8")
        written.append(path)
    return written


def check_with_studio(paths: list[pathlib.Path], repo: pathlib.Path) -> int:
    sys.path.insert(0, str(repo))
    from bfs import clips as bc  # the Blender Studio clip maths, pure Python
    bad = 0
    for path in paths:
        clip = json.loads(path.read_text(encoding="utf-8"))
        try:
            bc.validate_clip(clip)
        except bc.ClipError as exc:
            print(f"FAIL  {path.name}: {exc}")
            bad += 1
            continue
        loop_err = bc.loop_error(clip) if clip.get("loop") else 0.0
        if clip.get("loop") and loop_err > bc.LOOP_TOLERANCE:
            print(f"FAIL  {path.name}: loop closes with error {loop_err}")
            bad += 1
            continue
        print(f"ok    {path.name}: {clip['frames']} frames, loop={clip['loop']}")
    return bad


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[1] == "list":
        for cid, clip in CLIPS.items():
            print(f"{cid:<26} {clip['duration_s']:>4} s  loop={str(clip['loop']):<5} {clip['purpose']}")
        return 0
    if len(argv) >= 3 and argv[1] == "write":
        for p in write(pathlib.Path(argv[2])):
            print(f"wrote {p}")
        return 0
    if len(argv) >= 3 and argv[1] == "check":
        return 1 if check_with_studio([pathlib.Path(a) for a in argv[2:]], DEFAULT_REPO) else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
