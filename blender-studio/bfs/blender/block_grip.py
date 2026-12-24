"""Let a block-handed character hold a weapon, with nothing added to its look: no fingers, no joints, no new mesh.

blender -b --factory-startup --python block_grip.py -- --blend <character.blend> --out <library\\characters\\CHR-..._vNNN.blend>
        [--report <projects\\...json>]

The take builder and animate.py hold a sword through a hand when the rig says where it passes (armature properties
bfs_grip_point_R / bfs_grip_axis_R, in the hand bone's own space). This writes those two for each block hand: the point
is the middle of the hand block, the direction the same tested lean as a closed fist (forward, a little outward and
toward the end of the arm). A new file is saved; the source is only read.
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
from mathutils import Vector  # noqa: E402

from bfs import grip, saveguard  # noqa: E402


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "out": None, "report": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not opts["blend"] or not opts["out"]:
        raise SystemExit("missing --blend or --out")
    return opts


def hand_points(arm, side):
    """The rest-pose world points of everything weighted to this hand bone."""
    name = f"hand.{side}"
    found = []
    for ob in bpy.data.objects:
        if ob.type != "MESH" or name not in ob.vertex_groups:
            continue
        index = ob.vertex_groups[name].index
        for v in ob.data.vertices:
            if any(g.group == index and g.weight > 0.5 for g in v.groups):
                found.append(ob.matrix_world @ v.co)
    return found


def main():
    opts = parse_args()
    out = Path(opts["out"])
    saveguard.check_write_path(out)
    bpy.ops.wm.open_mainfile(filepath=opts["blend"])
    arm = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    if arm is None:
        raise SystemExit("no armature in the file")
    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    report = {"source": opts["blend"], "hands": {}}
    meshes_before = sorted((o.name, len(o.data.vertices)) for o in bpy.data.objects if o.type == "MESH")
    for side in ("L", "R"):
        bone = arm.data.bones.get(f"hand.{side}")
        lower = arm.data.bones.get(f"forearm.{side}")
        if bone is None or lower is None or (bone.head_local - lower.tail_local).length > 0.002:
            raise SystemExit(f"hand.{side} and forearm.{side} must meet at the wrist")
        points = hand_points(arm, side)
        if len(points) < 8:
            raise SystemExit(f"no hand block weighted to hand.{side}")
        low = Vector(min(p[i] for p in points) for i in range(3))
        high = Vector(max(p[i] for p in points) for i in range(3))
        middle = (low + high) / 2
        direction = Vector(grip.held_direction(side))
        to_bone = (arm.matrix_world @ bone.matrix_local).inverted()
        point = to_bone @ middle
        axis = (to_bone.to_3x3() @ direction).normalized()
        arm[f"bfs_grip_point_{side}"] = [float(v) for v in point]
        arm[f"bfs_grip_axis_{side}"] = [float(v) for v in axis]
        report["hands"][side] = {"middle_world": [round(v, 4) for v in middle], "size": [round(v, 4) for v in high - low],
                                 "grip_point": [round(v, 4) for v in point], "grip_axis": [round(v, 4) for v in axis]}
    arm.data.pose_position = "POSE"
    if sorted((o.name, len(o.data.vertices)) for o in bpy.data.objects if o.type == "MESH") != meshes_before:
        raise SystemExit("the meshes changed; nothing saved")
    for image in bpy.data.images:
        if image.source == "FILE" and not image.packed_file:
            image.pack()
    report["saved"] = str(saveguard.safe_save_as(out))
    if opts["report"]:
        saveguard.prepare_write(opts["report"]).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_BLOCK_GRIP_OK", json.dumps(report["hands"]))


if __name__ == "__main__":
    main()
