"""Check a built take's weapon hold on the scene itself, and picture the hand, headless. Reads only.

blender -b --factory-startup --python grip_check.py -- --blend <built take scene> --build <its build report>
        --out <renders\\_checks\\new folder> [--frames 150,200,283] [--views 6]

Measured on every frame the sword is held: how far the sword slides and turns in the fist (it must not), how close the
blade comes to the body, and what the arm solver reported. Close-ups show the hand from the shot's own side at the
frames that were hardest. Rules: bfs\\grip.py.
"""

import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

from bfs import grip  # noqa: E402

BODY = ("head", "chest", "spine", "hips", "thigh.L", "thigh.R", "shin.L", "shin.R", "foot.L", "foot.R",
        "upper_arm.L", "forearm.L", "hand.L", "upper_arm.R")
SAMPLES = 20                  # points along the blade


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "build": None, "out": None, "frames": None, "views": "6"}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not opts["blend"] or not opts["build"] or not opts["out"]:
        raise SystemExit("--blend, --build and --out are required")
    return opts


def body_boxes(arm) -> dict:
    """{bone: (low, high)} of what the character's meshes hang on that bone, in the bone's own rest space."""
    out = {}
    for ob in bpy.data.objects:
        if ob.type != "MESH" or ob.find_armature() != arm or ob.name.startswith("BFS_"):
            continue
        names = {g.index: g.name for g in ob.vertex_groups}
        for v in ob.data.vertices:
            if not v.groups:
                continue
            bone = names.get(max(v.groups, key=lambda g: g.weight).group)
            if bone not in BODY or bone not in arm.data.bones:
                continue
            local = (arm.matrix_world @ arm.data.bones[bone].matrix_local).inverted() @ (ob.matrix_world @ v.co)
            low, high = out.setdefault(bone, (list(local), list(local)))
            for i in range(3):
                low[i], high[i] = min(low[i], local[i]), max(high[i], local[i])
    return out


def distance(point, box) -> float:
    """Metres from a point to a box; below 0 inside it."""
    low, high = box
    outside = Vector(max(low[i] - point[i], 0.0, point[i] - high[i]) for i in range(3))
    if outside.length > 0:
        return outside.length
    return -min(min(point[i] - low[i], high[i] - point[i]) for i in range(3))


def close_up(scene, camera, centre, toward, path):
    direction = (toward - centre).normalized()
    camera.location = centre + direction * 1.15
    camera.rotation_euler = (centre - camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = camera
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def main():
    opts = parse_args()
    out = Path(opts["out"])
    out = out if out.is_absolute() else REPO / out
    if (REPO / "renders").resolve() not in out.resolve().parents or out.exists():
        raise SystemExit("--out is a new folder under renders\\")
    build = json.loads(Path(opts["build"]).read_text(encoding="utf-8"))
    held = build.get("grip")
    if not held:
        raise SystemExit("the build report has no grip: this rig has no fist (bfs_grip_point_R) or never grabs")
    bpy.ops.wm.open_mainfile(filepath=str(Path(opts["blend"]).resolve()))
    scene = bpy.context.scene
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    sword = next(o for o in bpy.data.objects if o.type == "MESH" and "bfs_grip" in o)
    side = held["hand"]
    base = float(sword["bfs_blade_base"][2]) if "bfs_blade_base" in sword else float(sword["bfs_grip"][2]) + 0.18
    tip = float(sword["bfs_tip"][2])
    boxes = body_boxes(arm)
    solver = {row["frame"]: row for row in held["frames"]}
    first, last = held["held_frames"]
    rows, pops_seen, reference, previous_aim = [], [], None, {}
    for frame in range(first, last + 1):
        scene.frame_set(frame)
        hand = arm.matrix_world @ arm.pose.bones[f"hand.{side}"].matrix
        inside = hand.inverted() @ sword.matrix_world
        reference = reference or inside.copy()
        drift_m = (inside.translation - reference.translation).length
        drift_deg = math.degrees(inside.to_quaternion().rotation_difference(reference.to_quaternion()).angle)
        drift_deg = min(drift_deg, 360.0 - drift_deg)
        clear, near = 9.0, None
        for bone, box in boxes.items():
            into = (arm.matrix_world @ arm.pose.bones[bone].matrix).inverted()
            for i in range(SAMPLES + 1):
                point = into @ (sword.matrix_world @ Vector((0.0, 0.0, base + (tip - base) * i / SAMPLES)))
                d = distance(point, box)
                if d < clear:
                    clear, near = d, bone
        got = solver.get(frame, {})
        rows.append({"frame": frame, "miss_m": got.get("miss_m"), "bend": got.get("bend"), "turn": got.get("turn"),
                     "drift_m": round(drift_m, 5), "drift_deg": round(drift_deg, 3), "clear_m": round(clear, 4),
                     "near": near})
        previous_aim[frame] = (sword.matrix_world.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
    for bone, frame, degrees in build.get("joint_jumps", []):
        if not bone.endswith(f".{side}") or frame not in previous_aim or frame - 1 not in previous_aim:
            continue
        blade = math.degrees(previous_aim[frame].angle(previous_aim[frame - 1]))
        pops_seen.append([bone, frame, degrees, round(blade, 1)])
    report = {"schema": "bfs.grip-check.v1", "blend": str(opts["blend"]), "hand": side, "held": rows,
              "aim_off": held["aim_off"], "pops": pops_seen}
    report["verdict"] = grip.judge(report)

    # close-ups at the hardest frames, seen from where the shot's camera is
    if opts["frames"]:
        frames = [int(v) for v in opts["frames"].split(",")]
    else:
        count = max(1, int(opts["views"]))
        spread = [first + round((last - first) * i / max(1, count - 3)) for i in range(max(1, count - 2))]
        hardest = [max(rows, key=lambda r: r["bend"] or 0)["frame"],
                   max(held["aim_off"] or [{"frame": first, "deg": 0}], key=lambda a: a["deg"])["frame"]]
        frames = sorted(set(spread + hardest))
    shot_camera = scene.camera
    camera = bpy.data.objects.new("grip_cam", bpy.data.cameras.new("grip_cam"))
    camera.data.lens = 60
    camera.data.dof.use_dof = False
    scene.collection.objects.link(camera)
    lamp = bpy.data.objects.new("grip_lamp", bpy.data.lights.new("grip_lamp", "AREA"))
    lamp.data.energy, lamp.data.size = 14.0, 0.6
    scene.collection.objects.link(lamp)
    engines = [i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    scene.render.engine = next(e for e in engines if "EEVEE" in e)
    scene.render.resolution_x, scene.render.resolution_y = 640, 640
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 90
    scene.render.use_motion_blur = False
    out.mkdir(parents=True)
    pictures = []
    for frame in frames:
        scene.camera = shot_camera
        scene.frame_set(frame)
        eye = shot_camera.matrix_world.translation.copy()
        hand = arm.matrix_world @ arm.pose.bones[f"hand.{side}"].matrix
        centre = hand @ Vector(held["arm"]["hand_grip"])
        for label, toward in (("shot", eye), ("side", centre + (eye - centre).cross(Vector((0, 0, 1))))):
            if toward.z < 0.3:
                toward = Vector((toward.x, toward.y, 0.3))
            lamp.location = centre + (toward - centre).normalized() * 0.9 + Vector((0.0, 0.0, 0.5))
            lamp.rotation_euler = (centre - lamp.location).to_track_quat("-Z", "Y").to_euler()
            path = out / f"grip_{frame:04d}_{label}.jpg"
            close_up(scene, camera, centre, toward, path)
            pictures.append(path.name)
    report["pictures"] = pictures
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_GRIP_CHECK", json.dumps(report["verdict"]))


if __name__ == "__main__":
    main()
