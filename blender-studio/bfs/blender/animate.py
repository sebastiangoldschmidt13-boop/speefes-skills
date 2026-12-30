"""Put an animation plan (bs.animation.v1) on a character, headless: walking, turning, poses and held props.

blender -b --factory-startup --python animate.py -- --blend <character or main:<target>> --plan <animation.json>
        --out <projects\\...\\CODE_SCnn_SHnnn_anim_vNNN.blend> [--clip-out <clip.json>] [--report <json>]

The legs are measured on the rig, so the walk covers the ground at its own pace. --clip-out also writes the compiled
clip, which apply_mood.py takes as --base to put feelings, a face and speech on top of the same movement.
Props are the library's hand props (bfs\\blender\\build_prop.py); each appears in the hand for its time.
"""

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

import apply_clip  # noqa: E402
from bfs import animate, bonemap, clips, models, paths, saveguard  # noqa: E402
from bfs import grip as hand_grip  # noqa: E402


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "plan": None, "out": None, "clip-out": None, "report": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not opts["blend"] or not opts["plan"] or not opts["out"]:
        raise SystemExit("--blend, --plan and --out are required")
    return opts


def leg_length(arm, data):
    """Hip joint to ankle joint, straight leg, from the rest pose."""
    names = [bonemap.own(data, n) for n in ("thigh.L", "shin.L", "foot.L")]
    missing = [n for n in names if n not in arm.data.bones]
    if missing:
        raise SystemExit(f"the rig has no leg bones {', '.join(missing)}")
    hip, knee, ankle = (arm.data.bones[n].head_local for n in names)
    return (knee - hip).length + (ankle - knee).length


def prop_file(name):
    """The newest library file of the prop with this slug (OBJ-007_sword_v001.blend)."""
    folder = paths.library_dir() / "props"
    found = sorted(folder.glob(f"OBJ-???_{name}_v???.blend"), key=lambda p: p.stem.rsplit("_v", 1)[1])
    if not found:
        have = sorted({p.name.split("_")[1] for p in folder.glob("OBJ-???_*_v???.blend")})
        raise SystemExit(f"no prop {name!r} in library\\props; have {', '.join(have)}")
    return found[-1]


def hold(arm, data, event, fps):
    """Append a prop and fix it to the hand bone, shown only for its time."""
    path = prop_file(event["prop"])
    with bpy.data.libraries.load(str(path), link=False) as (src, dst):
        dst.objects = list(src.objects)
    objs = [o for o in dst.objects if o is not None and o.type == "MESH"]
    if not objs or "bfs_grip" not in objs[0]:
        raise SystemExit(f"{path.name} is not a hand prop (no grip point)")
    prop = objs[0]
    bpy.context.scene.collection.objects.link(prop)
    side = event["hand"]
    bone = arm.data.bones[bonemap.own(data, f"hand.{side}")]
    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    fist = f"bfs_grip_axis_{side}" in arm and f"bfs_grip_point_{side}" in arm   # a hand modelled closed on a grip
    palm = arm.matrix_world @ ((bone.head_local + bone.tail_local) / 2.0)
    along = (bone.tail_local - bone.head_local).normalized()
    across = Vector((-1.0 if side == "L" else 1.0, 0.0, 0.0))        # from the palm toward the body
    aim = Vector(prop.get("bfs_hold_dir", (0.0, -1.0, 0.25))).normalized()   # where the prop's own +Z points
    turn = Vector((0.0, 0.0, 1.0)).rotation_difference(aim).to_matrix().to_4x4()
    grip = Vector(prop["bfs_grip"])
    target = palm + across * float(prop.get("bfs_hold_off", 0.02)) + along * 0.01
    if fist:                                   # the prop goes through the fist, whatever way it is held elsewhere
        rest = arm.matrix_world @ bone.matrix_local
        target = rest @ Vector(arm[f"bfs_grip_point_{side}"])
        held = Matrix(hand_grip.sword_in_hand(tuple(arm[f"bfs_grip_axis_{side}"])))
        turn = (rest.to_3x3().normalized() @ held).to_4x4()
    world = Matrix.Translation(target) @ turn @ Matrix.Translation(-grip)
    prop.parent = arm
    prop.parent_type = "BONE"
    prop.parent_bone = bone.name
    bpy.context.view_layer.update()
    prop.matrix_world = world
    arm.data.pose_position = "POSE"
    first, last = 1 + int(round(event["from_s"] * fps)), 1 + int(round(event["to_s"] * fps))
    for frame, shown in ((1, first <= 1), (first, True), (last + 1, False)):
        prop.hide_render = prop.hide_viewport = not shown
        prop.keyframe_insert("hide_render", frame=frame)
        prop.keyframe_insert("hide_viewport", frame=frame)
    return {"prop": prop.name, "file": path.name, "hand": side, "frames": [first, last]}


def main():
    opts = parse_args()
    plan = json.loads(Path(opts["plan"]).read_text(encoding="utf-8"))
    out = Path(opts["out"])
    if out.suffix.lower() != ".blend":
        raise SystemExit("--out must be a .blend")
    if paths.library_dir().resolve() in out.resolve().parents:
        raise SystemExit("refused: an animation goes on a project copy, never into library\\")
    saveguard.check_write_path(out)
    for key in ("clip-out", "report"):
        if opts[key]:
            saveguard.check_write_path(opts[key])
    bpy.ops.wm.open_mainfile(filepath=models.resolve(str(opts["blend"]), "acting"))
    arm, _ = apply_clip.find_rig()
    ident, data = bonemap.detect(b.name for b in arm.data.bones)
    if ident is None and "head" not in arm.data.bones:
        raise SystemExit("this rig does not use our bone names and no bone map fits")
    leg = leg_length(arm, data)
    clip_id = re.sub(r"[^a-z0-9-]+", "-", out.stem.lower()).strip("-")
    built = animate.compile_plan(plan, leg, clip_id=clip_id)
    done, action = apply_clip.apply_plan(arm, clips.bone_plan(built["clip"]), 1, False)
    if action is not None:
        action.name = f"{arm.get('bfs_character', 'rig')}_{clip_id}"
    scene = bpy.context.scene
    scene.render.fps = animate.FPS
    scene.frame_start, scene.frame_end = 1, clips.frame_count(built["clip"]) + 1
    held = [hold(arm, data, event, animate.FPS) for event in built["props"]]
    report = {"schema": "bfs.animate.v1", "blend": str(opts["blend"]), "bone_names": ident, **built["report"],
              "held": held, "skipped_bones": done["skipped"]}
    report["saved"] = str(saveguard.safe_save_as(out))
    if opts["clip-out"]:
        saveguard.prepare_write(opts["clip-out"]).write_text(json.dumps(built["clip"]), encoding="utf-8")
    if opts["report"]:
        saveguard.prepare_write(opts["report"]).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_ANIMATE_OK", json.dumps({"saved": report["saved"], "walks": report["walks"], "held": len(held)}))


if __name__ == "__main__":
    main()
