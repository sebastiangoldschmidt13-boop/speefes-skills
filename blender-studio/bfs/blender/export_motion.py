"""Write the world position of an armature's bones, frame by frame, to JSON (schema bs.motion.v1), headless.

python -m bfs blender run bfs\\blender\\export_motion.py -- --blend <shot.blend> --out <projects\\...\\name_motion.json>
        [--bones foot.L,foot.R,hand.L,hand.R,hips | all] [--armature <object name>]
        [--frame-start N] [--frame-end N]

The .blend is only read: it is opened, stepped through its frames and never saved. Positions are what the depsgraph
evaluates (constraints, drivers and parent objects count), in world space, metres, Blender axes (Z up).

--bones        comma list of bone names, or `all` for every bone. Without it, the standard Blender Studio names that
               the armature has are written and the ones it lacks are listed in `missing_bones`. A name asked for by
               hand that does not exist is an error, so a typo never gives a quietly empty track. Any rig works.
--armature     the armature object. Without it: the one marked bfs_character, else the first (the others are listed).
--frame-start  default: the scene's start frame.   --frame-end  default: the scene's end frame.
--out          goes through bfs.saveguard: under projects\\ only, never over a file.

The JSON:

    {"schema": "bs.motion.v1", "fps": 24.0, "frame_start": 1, "frame_end": 48, "frame_count": 48,
     "frames": [1, 2, ...], "armature": "...",
     "bones": {"foot.L": {"head": [[x, y, z], ... one per frame], "tail": [[x, y, z], ...]}}}

sfxlab\\foley.py reads it to find foot contacts and fast hand swings. This script knows nothing about sound.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bpy  # noqa: E402

from bfs import paths, saveguard  # noqa: E402

SCHEMA = "bs.motion.v1"
DECIMALS = 6
STANDARD_BONES = (
    "root", "hips", "spine", "chest", "neck", "head",
    "shoulder.L", "shoulder.R", "upper_arm.L", "upper_arm.R", "forearm.L", "forearm.R", "hand.L", "hand.R",
    "thigh.L", "thigh.R", "shin.L", "shin.R", "foot.L", "foot.R",
)


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "out": None, "bones": None, "armature": None, "frame_start": None, "frame_end": None}
    names = {"--blend": "blend", "--out": "out", "--bones": "bones", "--armature": "armature",
             "--frame-start": "frame_start", "--frame-end": "frame_end"}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a not in names:
            raise SystemExit(f"unknown argument {a}")
        i += 1
        if i >= len(argv):
            raise SystemExit(f"{a} needs a value")
        opts[names[a]] = argv[i]
        i += 1
    if not opts["blend"] or not opts["out"]:
        raise SystemExit("--blend and --out are required")
    for k in ("frame_start", "frame_end"):
        if opts[k] is not None:
            opts[k] = int(opts[k])
    return opts


def pick_armature(wanted):
    arms = [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]
    if not arms:
        raise SystemExit("no armature in the scene")
    if wanted:
        for o in arms:
            if o.name == wanted:
                return o, arms
        raise SystemExit(f"no armature object named {wanted!r}; the scene has: {', '.join(o.name for o in arms)}")
    return next((o for o in arms if o.get("bfs_character")), arms[0]), arms


def pick_bones(arm, wanted):
    """Return (bones to write, standard names the rig lacks)."""
    have = [b.name for b in arm.data.bones]
    if wanted is None:
        chosen = [n for n in STANDARD_BONES if n in have]
        if not chosen:
            raise SystemExit("this armature has none of the standard bone names; name its bones with --bones. "
                             f"It has: {', '.join(have)}")
        return chosen, [n for n in STANDARD_BONES if n not in have]
    if wanted.strip().lower() == "all":
        return have, []
    chosen = []
    for n in (p.strip() for p in wanted.split(",")):
        if n and n not in chosen:
            chosen.append(n)
    if not chosen:
        raise SystemExit("--bones names no bone")
    unknown = [n for n in chosen if n not in have]
    if unknown:
        raise SystemExit(f"bone(s) not in {arm.name}: {', '.join(unknown)}. It has: {', '.join(have)}")
    return chosen, []


def main():
    opts = parse_args()
    out = Path(opts["out"])
    if out.suffix.lower() != ".json":
        raise SystemExit("--out must be a .json file")
    target = saveguard.check_write_path(out)
    if paths.library_dir().resolve() in target.parents:
        raise SystemExit("refused: motion files are shot data and go under projects\\, not library\\")
    blend = Path(opts["blend"])
    if not blend.is_file():
        raise SystemExit(f"no such .blend: {blend}")

    bpy.ops.wm.open_mainfile(filepath=str(blend.resolve()))
    scene = bpy.context.scene
    fps = scene.render.fps / scene.render.fps_base
    first = scene.frame_start if opts["frame_start"] is None else opts["frame_start"]
    last = scene.frame_end if opts["frame_end"] is None else opts["frame_end"]
    if last < first:
        raise SystemExit(f"frame range {first}..{last} is empty")
    arm, arms = pick_armature(opts["armature"])
    bones, missing = pick_bones(arm, opts["bones"])

    frames = list(range(first, last + 1))
    tracks = {n: {"head": [], "tail": []} for n in bones}
    for f in frames:
        scene.frame_set(f)
        ev = arm.evaluated_get(bpy.context.evaluated_depsgraph_get())
        world = ev.matrix_world.copy()
        for n in bones:
            pb = ev.pose.bones[n]
            for end, point in (("head", pb.head), ("tail", pb.tail)):
                p = world @ point
                tracks[n][end].append([round(float(c), DECIMALS) for c in p])

    doc = {
        "schema": SCHEMA, "source_blend": str(blend.resolve()).replace("\\", "/"),
        "blender_version": bpy.app.version_string, "armature": arm.name,
        "other_armatures": [o.name for o in arms if o != arm],
        "fps": fps, "frame_start": first, "frame_end": last, "frame_count": len(frames),
        "scene_frame_range": [scene.frame_start, scene.frame_end],
        "units": "metres, world space, Blender axes (Z up)",
        "missing_bones": missing, "frames": frames, "bones": tracks,
    }
    saveguard.prepare_write(target).write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
    print("BFS_EXPORT_MOTION_OK", json.dumps({"saved": str(target), "armature": arm.name, "fps": fps,
                                              "frames": [first, last], "bones": len(bones), "missing": missing}))


main()
