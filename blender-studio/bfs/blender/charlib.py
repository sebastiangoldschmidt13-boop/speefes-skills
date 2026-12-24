"""Blender-side helpers for the base characters. Runs only inside Blender (headless).

1 Blender unit = 1 m. Characters face -Y, their left side is +X, +Z is up.
Meshes are built with bmesh as rigid parts, each part 100 percent on one bone, then skinned
through an Armature modifier. Everything saves through bfs.saveguard.
"""

import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

CODE_ROOT = Path(__file__).resolve().parents[2]
if str(CODE_ROOT) not in sys.path:
    sys.path.insert(0, str(CODE_ROOT))

from bfs import saveguard  # noqa: E402

BONE_ORDER = [
    "root", "hips", "spine", "chest", "neck", "head", "jaw",
    "shoulder.L", "upper_arm.L", "forearm.L", "hand.L",
    "shoulder.R", "upper_arm.R", "forearm.R", "hand.R",
    "thigh.L", "shin.L", "foot.L",
    "thigh.R", "shin.R", "foot.R",
]

PARENT = {
    "root": None, "hips": "root", "spine": "hips", "chest": "spine", "neck": "chest", "head": "neck",
    "jaw": "head",
    "shoulder.L": "chest", "upper_arm.L": "shoulder.L", "forearm.L": "upper_arm.L", "hand.L": "forearm.L",
    "shoulder.R": "chest", "upper_arm.R": "shoulder.R", "forearm.R": "upper_arm.R", "hand.R": "forearm.R",
    "thigh.L": "hips", "shin.L": "thigh.L", "foot.L": "shin.L",
    "thigh.R": "hips", "shin.R": "thigh.R", "foot.R": "shin.R",
}

A_POSE_DEG = 45.0  # arms hang 45 degrees away from vertical


def V(x, y, z, k=1.0):
    return Vector((x * k, y * k, z * k))


def mirror(v):
    return Vector((-v.x, v.y, v.z))


# ---- mesh builder -----------------------------------------------------------------------------

def basis_for(p0, p1):
    """Rotation matrix whose Z axis runs p0 -> p1 and whose Y axis is as close to world Y as possible."""
    z = (p1 - p0).normalized()
    ref = Vector((0, 1, 0))
    if abs(z.dot(ref)) > 0.9:
        ref = Vector((0, 0, 1))
    y = (ref - z * z.dot(ref)).normalized()
    x = y.cross(z)
    return Matrix((x, y, z)).transposed()


class Builder:
    def __init__(self, bone_names):
        self.bm = bmesh.new()
        self.dvert = self.bm.verts.layers.deform.verify()
        self.groups = {name: i for i, name in enumerate(bone_names)}
        self.materials = []      # (name, rgba)
        self.eyes = []           # list of vertex lists, one per eye
        self.mouth_strips = []   # (vertex list, drop in metres) per mouth strip: the mouth_open key lowers its bottom edge
        self.part_count = 0

    def material(self, name, rgba):
        for i, (n, _) in enumerate(self.materials):
            if n == name:
                return i
        self.materials.append((name, rgba))
        return len(self.materials) - 1

    def _finish(self, verts, bone, mat):
        for v in verts:
            v[self.dvert][self.groups[bone]] = 1.0
        faces = {f for v in verts for f in v.link_faces}
        for f in faces:
            f.material_index = mat
            f.smooth = False
        self.part_count += 1
        return verts

    def box(self, bone, p0, p1, w, d, mat):
        """Box from p0 to p1 along its length, w wide (side), d deep (front to back)."""
        p0, p1 = Vector(p0), Vector(p1)
        length = (p1 - p0).length
        m = Matrix.Translation((p0 + p1) / 2) @ basis_for(p0, p1).to_4x4() @ Matrix.Diagonal((w, d, length, 1.0))
        res = bmesh.ops.create_cube(self.bm, size=1.0, matrix=m)
        return self._finish(res["verts"], bone, mat)

    def ellipsoid(self, bone, center, radii, mat, u=14, v=9):
        m = Matrix.Translation(Vector(center)) @ Matrix.Diagonal((radii[0], radii[1], radii[2], 1.0))
        res = bmesh.ops.create_uvsphere(self.bm, u_segments=u, v_segments=v, radius=1.0, matrix=m)
        return self._finish(res["verts"], bone, mat)

    def ball(self, bone, center, radius, mat):
        return self.ellipsoid(bone, center, (radius, radius, radius), mat, 12, 8)

    def segment(self, bone, p0, p1, r0, r1, mat, sx=1.0, sy=1.0, segments=14):
        """Tapered cylinder from p0 (radius r0) to p1 (radius r1); sx stretches across, sy front to back."""
        p0, p1 = Vector(p0), Vector(p1)
        length = (p1 - p0).length
        m = Matrix.Translation((p0 + p1) / 2) @ basis_for(p0, p1).to_4x4() @ Matrix.Diagonal((sx, sy, length, 1.0))
        res = bmesh.ops.create_cone(self.bm, cap_ends=True, cap_tris=False, segments=segments,
                                    radius1=r0, radius2=r1, depth=1.0, matrix=m)
        return self._finish(res["verts"], bone, mat)

    def mark_eye(self, verts):
        self.eyes.append(list(verts))

    def mark_mouth_strip(self, verts, drop_m):
        """Register a strip box (8 vertices). The `mouth_open` shape key moves its bottom 4 vertices down by drop_m
        at value 1.0; the top edge and every other vertex of the mesh stay where they are."""
        self.mouth_strips.append((list(verts), float(drop_m)))

    def min_z(self):
        return min(v.co.z for v in self.bm.verts)

    def shift(self, dz):
        bmesh.ops.translate(self.bm, verts=list(self.bm.verts), vec=(0, 0, dz))


# ---- armature ---------------------------------------------------------------------------------

def make_armature(name, bones, dz=0.0, collection=None, order=None, parent=None):
    """bones: {name: (head, tail)} in metres. Returns the armature object.

    `order` (bone names, parents first) and `parent` ({bone: parent or None}) default to BONE_ORDER and PARENT; the
    face rig passes the same lists with its four extra bones appended."""
    order = BONE_ORDER if order is None else order
    parent = PARENT if parent is None else parent
    arm = bpy.data.armatures.new(name + "_Armature")
    obj = bpy.data.objects.new(name + "_rig", arm)
    (collection or bpy.context.scene.collection).objects.link(obj)
    view_layer = bpy.context.view_layer
    view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        for bn in order:
            head, tail = bones[bn]
            eb = arm.edit_bones.new(bn)
            eb.head = Vector(head) + Vector((0, 0, dz))
            tail = Vector(tail) + Vector((0, 0, dz))
            if (tail - eb.head).length < 1e-4:
                tail = eb.head + Vector((0, 0, 0.01))
            eb.tail = tail
        for bn in order:
            if parent[bn]:
                arm.edit_bones[bn].parent = arm.edit_bones[parent[bn]]
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
    arm.display_type = "OCTAHEDRAL"
    obj.show_in_front = True
    return obj


def make_mesh_object(name, builder, arm_obj, collection=None, order=None):
    """Turn the builder into a mesh object skinned to arm_obj. Returns (object, triangle count).
    `order` is the list of vertex group (bone) names; it must be the list the Builder was made with."""
    order = BONE_ORDER if order is None else order
    bm = builder.bm
    bm.verts.ensure_lookup_table()
    bm.verts.index_update()
    eye_idx = [[v.index for v in grp] for grp in builder.eyes]
    mouth_idx = [([v.index for v in grp], drop) for grp, drop in builder.mouth_strips]
    mesh = bpy.data.meshes.new(name + "_mesh")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name + "_mesh", mesh)
    (collection or bpy.context.scene.collection).objects.link(obj)
    for bn in order:
        obj.vertex_groups.new(name=bn)
    for i, (mname, rgba) in enumerate(builder.materials):
        mat = bpy.data.materials.new(f"{name}_{mname}")
        mat.diffuse_color = rgba
        mat.use_nodes = True
        bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = 0.7
        mesh.materials.append(mat)
    mesh.update()
    # blink shape key: each eye flattens in Z about its centre
    if eye_idx or mouth_idx:
        obj.shape_key_add(name="Basis", from_mix=False)
    if eye_idx:
        blink = obj.shape_key_add(name="blink", from_mix=False)
        blink.value = 0.0
        blink.slider_min = 0.0
        blink.slider_max = 1.0
        for idxs in eye_idx:
            cz = sum(mesh.vertices[i].co.z for i in idxs) / len(idxs)
            for i in idxs:
                co = mesh.vertices[i].co
                blink.data[i].co = Vector((co.x, co.y, cz + (co.z - cz) * 0.08))
    # mouth_open: the strip's bottom edge drops by `drop` at 1.0, its top edge and the rest of the mesh do not move
    if mouth_idx:
        mkey = obj.shape_key_add(name="mouth_open", from_mix=False)
        mkey.value = 0.0
        mkey.slider_min = 0.0
        mkey.slider_max = 1.0
        strip_all = []
        for idxs, drop in mouth_idx:
            zs = [mesh.vertices[i].co.z for i in idxs]
            mid = (min(zs) + max(zs)) / 2.0
            for i in idxs:
                co = mesh.vertices[i].co
                if co.z < mid:
                    mkey.data[i].co = Vector((co.x, co.y, co.z - drop))
            strip_all.extend(idxs)
        obj["bfs_mouth_strip_verts"] = sorted(strip_all)
    obj.parent = arm_obj
    mod = obj.modifiers.new("Armature", "ARMATURE")
    mod.object = arm_obj
    mesh.calc_loop_triangles()
    return obj, len(mesh.loop_triangles)


def bone_heads(arm_obj):
    return {b.name: (tuple(b.head_local), tuple(b.tail_local)) for b in arm_obj.data.bones}


# ---- pose and animation -----------------------------------------------------------------------

AXIS_X = Vector((1, 0, 0))
AXIS_Y = Vector((0, 1, 0))
AXIS_Z = Vector((0, 0, 1))


def rest3(pbone):
    return pbone.bone.matrix_local.to_3x3()


def set_world_rotation(pbone, axis, angle_rad):
    """Rotate a pose bone by angle_rad about an armature-space axis, whatever its roll."""
    m3 = rest3(pbone)
    rot = Matrix.Rotation(angle_rad, 3, axis)
    pbone.rotation_mode = "QUATERNION"
    pbone.rotation_quaternion = (m3.inverted() @ rot @ m3).to_quaternion()


def set_world_offset(pbone, vec):
    pbone.location = rest3(pbone).inverted() @ Vector(vec)


def fcurves_of(action):
    """All fcurves of an action, on the layered Actions of Blender 4.4+ and the old flat ones."""
    try:
        return list(action.fcurves)
    except (AttributeError, RuntimeError):
        pass
    out = []
    for layer in action.layers:
        for strip in layer.strips:
            for cb in getattr(strip, "channelbags", []):
                out.extend(cb.fcurves)
    return out


def make_walk(arm_obj, name, height, frames=48, fps=24, key_step=4):
    """A simple procedural walk cycle. Keys 1..frames+1 so the last key equals the first (a clean loop).

    All swings are rotations about the armature X axis (forward is a negative angle for a -Y facing
    character) so they work whatever the bone roll. Returns the action."""
    scene = bpy.context.scene
    scene.render.fps = fps
    scene.render.fps_base = 1.0
    scene.frame_start = 1
    scene.frame_end = frames
    pose = arm_obj.pose
    pb = pose.bones
    arm_obj.animation_data_create()
    amp = max(0.7, min(1.3, height / 1.75))
    rad = math.radians

    def move(frame):
        phi = 2.0 * math.pi * (frame - 1) / frames
        s, c = math.sin(phi), math.cos(phi)
        for side, sign in (("L", 1.0), ("R", -1.0)):
            sp = sign * s
            cp = sign * c
            thigh = -rad(28) * sp
            flex = rad(38) * max(0.0, cp)
            set_world_rotation(pb["thigh." + side], AXIS_X, thigh)
            set_world_rotation(pb["shin." + side], AXIS_X, flex)
            set_world_rotation(pb["foot." + side], AXIS_X, -(thigh + flex) * 0.6)
            set_world_rotation(pb["upper_arm." + side], AXIS_X, rad(22) * sp)
            set_world_rotation(pb["forearm." + side], AXIS_X, -rad(10 + 16 * max(0.0, -sp)))
        set_world_offset(pb["hips"], (0, 0, 0.012 * amp * math.cos(2 * phi)))
        set_world_rotation(pb["hips"], AXIS_Z, rad(4) * s)
        set_world_rotation(pb["chest"], AXIS_Z, -rad(5) * s)
        set_world_rotation(pb["head"], AXIS_Z, rad(2) * s)

    keyed = [f for f in range(1, frames + 1, key_step)] + [frames + 1]
    animated = ["thigh.L", "shin.L", "foot.L", "upper_arm.L", "forearm.L", "thigh.R", "shin.R", "foot.R",
                "upper_arm.R", "forearm.R", "hips", "chest", "head"]
    for f in keyed:
        move(f)
        for bn in animated:
            pb[bn].keyframe_insert("rotation_quaternion", frame=f)
        pb["hips"].keyframe_insert("location", frame=f)
    action = arm_obj.animation_data.action
    action.name = f"{name}_walk"
    action.use_fake_user = True
    cycles = 0
    for fc in fcurves_of(action):
        try:
            fc.modifiers.new("CYCLES")
            cycles += 1
        except Exception:
            break
    # leave the rig in its A-pose at frame 1
    scene.frame_set(1)
    return action


def eval_positions(mesh_obj, frame):
    bpy.context.scene.frame_set(frame)
    dg = bpy.context.evaluated_depsgraph_get()
    ev = mesh_obj.evaluated_get(dg)
    me = ev.to_mesh()
    pos = [v.co.copy() for v in me.vertices]
    ev.to_mesh_clear()
    return pos


def strip_measure(mesh_obj, positions):
    """Height and top edge (metres, mesh space) of the mouth strip in a list of evaluated vertex positions.
    None when the mesh has no mouth strip."""
    idx = list(mesh_obj.get("bfs_mouth_strip_verts", []))
    if not idx:
        return None
    zs = [positions[i].z for i in idx]
    return {"top_z": max(zs), "bottom_z": min(zs), "height": max(zs) - min(zs), "indices": idx}


def walk_proof(mesh_obj, frame=13):
    """Largest distance (m) any vertex of the skinned mesh moves between frame 1 and `frame`."""
    a = eval_positions(mesh_obj, 1)
    b = eval_positions(mesh_obj, frame)
    bpy.context.scene.frame_set(1)
    return round(max((p - q).length for p, q in zip(a, b)), 4)


def keyed_bones(action):
    names = set()
    for fc in fcurves_of(action):
        if fc.data_path.startswith('pose.bones["'):
            names.add(fc.data_path.split('"')[1])
    return sorted(names)


def reset_pose(arm_obj):
    """Back to the rest pose (the A-pose): unassign the action and clear every pose bone."""
    if arm_obj.animation_data:
        arm_obj.animation_data.action = None
    for pb in arm_obj.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.location = (0, 0, 0)
    bpy.context.scene.frame_set(1)


# ---- reporting and preview --------------------------------------------------------------------

def mesh_stats(mesh_obj):
    mesh = mesh_obj.data
    zs = [v.co.z for v in mesh.vertices]
    xs = [v.co.x for v in mesh.vertices]
    ys = [v.co.y for v in mesh.vertices]
    mesh.calc_loop_triangles()
    return {
        "height_m": round(max(zs) - min(zs), 4),
        "min_z": round(min(zs), 5),
        "width_m": round(max(xs) - min(xs), 4),
        "depth_m": round(max(ys) - min(ys), 4),
        "triangles": len(mesh.loop_triangles),
        "vertices": len(mesh.vertices),
        "materials": [m.name for m in mesh.materials],
    }


def render_preview(out_png, height, size=256, repo_root=None):
    """256 x 256 preview, Eevee first, Workbench if Eevee cannot start headless. Returns the engine used."""
    scene = bpy.context.scene
    target = saveguard.prepare_write(out_png, repo_root)

    cam_data = bpy.data.cameras.new("preview_cam")
    cam_data.lens = 60
    cam = bpy.data.objects.new("preview_cam", cam_data)
    scene.collection.objects.link(cam)
    centre = Vector((0, 0, height * 0.5))
    fov = 2 * math.atan(18.0 / cam_data.lens)
    dist = (height * 1.3) / (2 * math.tan(fov / 2))
    pos = centre + Vector((0.55, -1.0, 0.18)).normalized() * dist
    cam.location = pos
    cam.rotation_euler = (centre - pos).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam

    sun_data = bpy.data.lights.new("preview_sun", "SUN")
    sun_data.energy = 2.4
    sun = bpy.data.objects.new("preview_sun", sun_data)
    sun.rotation_euler = (math.radians(48), math.radians(8), math.radians(35))
    scene.collection.objects.link(sun)

    floor_mesh = bpy.data.meshes.new("preview_floor")
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=2.5)
    bm.to_mesh(floor_mesh)
    bm.free()
    floor = bpy.data.objects.new("preview_floor", floor_mesh)
    scene.collection.objects.link(floor)
    fmat = bpy.data.materials.new("preview_floor_mat")
    fmat.diffuse_color = (0.62, 0.64, 0.68, 1.0)
    fmat.use_nodes = True
    fb = next(n for n in fmat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    fb.inputs["Base Color"].default_value = (0.62, 0.64, 0.68, 1.0)
    fb.inputs["Roughness"].default_value = 0.9
    floor_mesh.materials.append(fmat)

    world = bpy.data.worlds.new("preview_world")
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (0.82, 0.85, 0.9, 1.0)
    bg.inputs["Strength"].default_value = 0.9
    scene.world = world

    r = scene.render
    r.resolution_x = size
    r.resolution_y = size
    r.resolution_percentage = 100
    r.image_settings.file_format = "PNG"
    r.film_transparent = False
    try:
        scene.view_settings.view_transform = "Standard"
    except TypeError:
        pass

    used = None
    for engine in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT", "BLENDER_WORKBENCH"):
        try:
            r.engine = engine
        except TypeError:
            continue
        try:
            if engine.startswith("BLENDER_EEVEE"):
                scene.eevee.taa_render_samples = 24
        except (AttributeError, TypeError):
            pass
        r.filepath = str(target)
        try:
            bpy.ops.render.render(write_still=True)
        except RuntimeError as exc:
            print("PREVIEW_ENGINE_FAILED", engine, exc)
            continue
        if target.exists() and target.stat().st_size > 2000:
            used = engine
            break
        if target.exists():
            target.unlink()
    return used
