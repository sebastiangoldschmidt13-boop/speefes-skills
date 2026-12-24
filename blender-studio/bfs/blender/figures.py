"""Put a posed library character into a set as real geometry: rivals, crowds, anyone who is not the take's one actor.

In a set-builder script run headless (`python -m bfs blender run`):

    import sys; sys.path.insert(0, r"<repo>\\bfs\\blender"); import figures
    figures.place("rival", "rival", at=(2.0, 0.0, 0.0), turn=90, pose={...}, scale=1.0)

The character is posed with the take builder's own limb maths, then kept as plain meshes named SET_fig_<name>_...
(a set holds no second rig), so the scene check sees them and the take can use the set. Pose values are in the
figure's own space before `turn` and `scale`: it stands on z = 0 facing -Y. All are optional (rest pose if left out):

    hips_drop  metres the hips come down            bends   {"spine"|"chest"|"neck"|"head": [rx, ry, rz] degrees}
    hands      {"L"|"R": [x, y, z] or "rest"}        elbows  {"L"|"R": direction the elbow points}   (hang if unsaid)
    feet       {"L"|"R": [x, y, z]}                 knees   {"L"|"R": direction the knee points}
    foot_pitch {"L"|"R": degrees, toes down}

`turn` is degrees about the upright axis (0 faces -Y, 90 faces +X). `who` is an avatar name from data\\avatars.json
(python -m bfs.avatar list) or a path under the repo to a character file.
"""

import math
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
import groom_mesh  # noqa: E402
import take_build as tb  # noqa: E402
from bfs import avatar as avatars  # noqa: E402

BODY = ("spine", "chest", "neck", "head")
RELAXED = {"L": [0.425, 0.015, 0.665], "R": [-0.425, 0.015, 0.665]}   # the rig rests with its arms out: let them hang


class FigureError(ValueError):
    pass


def file_of(who) -> Path:
    path = REPO / who
    if path.suffix == ".blend":
        if not path.is_file():
            raise FigureError(f"no character file {who}")
        return path
    return Path(avatars.path_of(who))


def pose_rig(arm, pose):
    """The pose dict on one armature, bone by bone, as bfs.body fits it."""
    pb = arm.pose.bones
    for bone in pb:
        bone.rotation_mode = "QUATERNION"
        bone.rotation_quaternion = (1, 0, 0, 0)
        bone.location = (0, 0, 0)
    bpy.context.view_layer.update()
    if pose.get("hips_drop"):
        apply_clip.cl.set_world_offset(pb["hips"], Vector((0.0, 0.0, -float(pose["hips_drop"]))))
    for name in BODY:
        if name in pose.get("bends", {}) and name in pb:
            rx, ry, rz = pose["bends"][name]
            rest = pb[name].bone.matrix_local.to_3x3()
            turn = (Matrix.Rotation(math.radians(rz), 3, "Z") @ Matrix.Rotation(math.radians(ry), 3, "Y")
                    @ Matrix.Rotation(math.radians(rx), 3, "X"))
            pb[name].rotation_quaternion = (rest.inverted() @ turn @ rest).to_quaternion()
    bpy.context.view_layer.update()
    hips = float(pose.get("hips_drop", 0.0))
    for side, sign in tb.ARMS:
        hand = pose.get("hands", {}).get(side, [RELAXED[side][0], RELAXED[side][1], RELAXED[side][2] - hips])
        if hand != "rest":
            elbow = pose.get("elbows", {}).get(side, [0.85 * sign, 0.45, -0.3])
            tb.limb(arm, f"upper_arm.{side}", f"forearm.{side}", f"hand.{side}", Vector(hand),
                    Vector(elbow), extra_end=pb[f"hand.{side}"].bone.length * 0.5)
        if side in pose.get("feet", {}):
            knee = pose.get("knees", {}).get(side, [0.25 * sign, -1.0, 0.0])
            tb.limb(arm, f"thigh.{side}", f"shin.{side}", None, Vector(pose["feet"][side]), Vector(knee))
            foot = pb[f"foot.{side}"]
            lean = Matrix.Rotation(math.radians(pose.get("foot_pitch", {}).get(side, 0.0)), 3, "X")
            tb.place_bone(foot, lean @ foot.bone.matrix_local.to_3x3())
    bpy.context.view_layer.update()


def hold_in(arm, carry, side, prop, aim=None) -> list:
    """The prop (made holdable by bfs.hold ready, or any prop with bfs_grip) in this figure's hand, its grip in the
    palm, pointing along `aim` (world) or the hand's own grip axis."""
    hand = arm.pose.bones[f"hand.{side}"]
    frame = arm.matrix_world @ hand.matrix
    point, axis = arm.get(f"bfs_grip_point_{side}"), arm.get(f"bfs_grip_axis_{side}")
    palm = frame @ Vector(point) if point is not None else arm.matrix_world @ ((hand.head + hand.tail) / 2)
    along = frame.to_3x3() @ Vector(axis if axis is not None else (0.0, 0.0, 1.0))
    palm, along = carry @ palm, Vector(aim) if aim else carry.to_3x3() @ along
    with bpy.data.libraries.load(str(REPO / prop), link=False) as (src, dst):
        dst.objects = list(src.objects)
    out = []
    for ob in (o for o in dst.objects if o is not None and o.type == "MESH"):
        bpy.context.scene.collection.objects.link(ob)
        grip = Vector(ob.get("bfs_grip", (0.0, 0.0, 0.0)))
        lay = along.normalized().to_track_quat("Z", "Y").to_matrix().to_4x4()
        ob.matrix_world = Matrix.Translation(palm) @ lay @ Matrix.Translation(-grip)
        out.append(ob)
    if not out:
        raise FigureError(f"no mesh in the prop {prop}")
    return out


def place(who, name, at=(0.0, 0.0, 0.0), turn=0.0, pose=None, scale=1.0, holding=None) -> list:
    """The posed character as new meshes in the current scene. Returns the objects. `holding`: {"R": prop path, or
    (prop path, aim direction)}."""
    if any(o.name.startswith(f"SET_fig_{name}_") for o in bpy.data.objects):
        raise FigureError(f"a figure called {name} is already in the scene")
    with bpy.data.libraries.load(str(file_of(who)), link=False) as (src, dst):
        dst.objects = list(src.objects)
    parts = [o for o in dst.objects if o is not None and o.type in ("ARMATURE", "MESH", "CURVES")]
    for ob in parts:
        bpy.context.scene.collection.objects.link(ob)
    arm = next(o for o in parts if o.type == "ARMATURE")
    arm.animation_data_clear()
    arm.data.pose_position = "POSE"
    pose_rig(arm, pose or {})
    carry = (Matrix.Translation(Vector(at)) @ Matrix.Rotation(math.radians(turn), 4, "Z") @ Matrix.Scale(scale, 4))
    head = arm.pose.bones["head"]
    moved = arm.matrix_world @ head.matrix @ head.bone.matrix_local.inverted()
    face_at = carry @ moved @ Vector((0.0, -0.26, head.bone.head_local.z + 0.2))
    normal = (carry.to_3x3() @ moved.to_3x3() @ Vector((0.0, -1.0, 0.0))).normalized()
    deps = bpy.context.evaluated_depsgraph_get()
    out = []
    for ob in parts:
        if ob.type == "CURVES" and "bfs_groom" in ob:          # real hair: draped for this pose
            shaped = ob.evaluated_get(deps)
            data = ob.data.copy()
            groom_mesh.settle_copy(data, ob["bfs_groom"], moved)
            copy = bpy.data.objects.new(f"SET_fig_{name}_{ob.name}", data)
            copy.matrix_world = carry @ shaped.matrix_world.copy()
            bpy.context.scene.collection.objects.link(copy)
            copy["bfs_set_avatar"] = str(who)
            out.append(copy)
            continue
        if ob.type != "MESH" or ob.hide_render or ob.get("bfs_hidden_at_rest"):   # shut lids wait inside the face
            continue
        shaped = ob.evaluated_get(deps)
        data = bpy.data.meshes.new_from_object(shaped, preserve_all_data_layers=True, depsgraph=deps)
        if "bfs_groom" in ob:                      # strand hair hangs as gravity and this head pose demand
            groom_mesh.settle_copy(data, ob["bfs_groom"], moved)
        copy = bpy.data.objects.new(f"SET_fig_{name}_{ob.name}", data)
        copy.matrix_world = carry @ shaped.matrix_world.copy()
        bpy.context.scene.collection.objects.link(copy)
        copy["bfs_set_avatar"] = str(who)
        copy["bfs_face"] = [*normal, *face_at]
        out.append(copy)
    for side, thing in (holding or {}).items():
        prop, aim = (thing, None) if isinstance(thing, str) else thing
        for n, ob in enumerate(hold_in(arm, carry, side, prop, aim)):
            ob.name = f"SET_fig_{name}_held{side}{n}"
            out.append(ob)
    for ob in parts:
        bpy.data.objects.remove(ob)
    bpy.context.view_layer.update()
    return out
