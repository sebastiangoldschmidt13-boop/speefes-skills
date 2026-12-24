"""Blender-side helpers shared by build_animal.py and build_object.py. Runs only inside Blender (headless).

Armatures, skinned meshes and limits are made FROM a rig template (data\\rigs\\*.json, read through bfs.rigs), so the
template is the one place the bone names, parents and limits live. Render proofs are written under renders\\proof\\rigs\\
only, never over an existing file (bfs.saveguard refuses renders\\, so this module has its own small guard).
"""

import math
import os
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
CODE_ROOT = HERE.parents[1]
for p in (str(HERE), str(CODE_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

import charlib as cl  # noqa: E402  (Builder, the same box builder the characters use)
from bfs import paths, rigs  # noqa: E402

AXIS_INDEX = {"x": 0, "y": 1, "z": 2}
WORLD_AXIS = {"x": Vector((1, 0, 0)), "y": Vector((0, 1, 0)), "z": Vector((0, 0, 1))}


class RigBuildError(Exception):
    pass


# ---- armature and mesh from a template ----------------------------------------------------------------------------

def make_armature(name, rig, geometry, collection=None):
    """geometry: {bone: (head, tail)} in metres. Bones are created in the template's order with its parents."""
    names = rigs.bone_names(rig)
    missing = [n for n in names if n not in geometry]
    extra = [n for n in geometry if n not in names]
    if missing or extra:
        raise RigBuildError(f"geometry and template disagree: missing {missing}, extra {extra}")
    par = rigs.parents(rig)
    arm = bpy.data.armatures.new(name + "_Armature")
    obj = bpy.data.objects.new(name + "_rig", arm)
    (collection or bpy.context.scene.collection).objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        for n in names:
            head, tail = geometry[n]
            eb = arm.edit_bones.new(n)
            eb.head, eb.tail = Vector(head), Vector(tail)
            if (eb.tail - eb.head).length < 1e-4:
                raise RigBuildError(f"bone {n} has zero length")
        for n in names:
            if par[n]:
                arm.edit_bones[n].parent = arm.edit_bones[par[n]]
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
    arm.display_type = "OCTAHEDRAL"
    obj.show_in_front = True
    return obj


def make_mesh_object(name, builder, arm_obj, bone_names, collection=None):
    """A mesh skinned to arm_obj from a charlib.Builder (one vertex group per template bone). Returns (object, triangles)."""
    bm = builder.bm
    bm.verts.ensure_lookup_table()
    mesh = bpy.data.meshes.new(name + "_mesh")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name + "_mesh", mesh)
    (collection or bpy.context.scene.collection).objects.link(obj)
    for bn in bone_names:
        obj.vertex_groups.new(name=bn)
    for mname, rgba in builder.materials:
        mat = bpy.data.materials.new(f"{name}_{mname}")
        mat.diffuse_color = rgba
        mat.use_nodes = True
        bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = 0.7
        mesh.materials.append(mat)
    mesh.update()
    obj.parent = arm_obj
    mod = obj.modifiers.new("Armature", "ARMATURE")
    mod.object = arm_obj
    mesh.calc_loop_triangles()
    return obj, len(mesh.loop_triangles)


# ---- limits -----------------------------------------------------------------------------------------------------

def add_limits(arm_obj, rig):
    """One LIMIT_ROTATION constraint per limited bone, local space, the template's axis and degrees."""
    added = {}
    for bn, lim in rig["limits"].items():
        pb = arm_obj.pose.bones[bn]
        c = pb.constraints.new("LIMIT_ROTATION")
        c.name = "bs_limit"
        c.owner_space = "LOCAL"
        ax = lim["axis"]
        for a in "xyz":
            setattr(c, f"use_limit_{a}", a == ax)
        setattr(c, f"min_{ax}", math.radians(lim["min_deg"]))
        setattr(c, f"max_{ax}", math.radians(lim["max_deg"]))
        if lim.get("euler_order"):
            c.euler_order = lim["euler_order"]
            pb.rotation_mode = lim["euler_order"]
        else:
            pb.rotation_mode = "XYZ"
        try:
            c.use_transform_limit = True
        except AttributeError:
            pass
        added[bn] = ax
    return added


def axis_alignment(arm_obj, rig):
    """For each limited bone: dot product of the bone's LOCAL limit axis with the matching armature axis, from the rest
    matrix. +1 means a positive limit angle is a positive rotation about the armature axis (the sign the maths uses)."""
    out = {}
    for bn, lim in rig["limits"].items():
        m3 = arm_obj.data.bones[bn].matrix_local.to_3x3()
        ax = lim["axis"]                       # the bone-local axis the limit acts about
        want = lim.get("world_axis", ax)       # the armature axis that local axis is meant to line up with
        out[bn] = round(float((m3 @ WORLD_AXIS[ax]).dot(WORLD_AXIS[want])), 6)
    return out


def local_euler(arm_obj, bone, order="XYZ"):
    """The final (constraints applied) local rotation of a pose bone, as Euler radians, from the evaluated pose."""
    deps = bpy.context.evaluated_depsgraph_get()
    ev = arm_obj.evaluated_get(deps)
    pb = ev.pose.bones[bone]
    rest = pb.bone.matrix_local
    if pb.parent:
        base = pb.parent.matrix @ (pb.parent.bone.matrix_local.inverted() @ rest)
    else:
        base = rest
    return (base.inverted() @ pb.matrix).to_euler(order)


def set_euler(pb, axis, degrees):
    e = list(pb.rotation_euler)
    e[AXIS_INDEX[axis]] = math.radians(degrees)
    pb.rotation_euler = e


def key_euler(pb, frame):
    pb.keyframe_insert("rotation_euler", frame=frame)


# ---- evaluated mesh measurements ----------------------------------------------------------------------------------

def eval_group_min_z(mesh_obj, groups):
    """Lowest world z of the EVALUATED mesh (constraints and armature deformation applied) among the vertices whose
    strongest group is in `groups`. Returns {group: z}."""
    deps = bpy.context.evaluated_depsgraph_get()
    ev = mesh_obj.evaluated_get(deps)
    mesh = ev.to_mesh()
    mw = ev.matrix_world
    names = {g.index: g.name for g in mesh_obj.vertex_groups}
    src = mesh_obj.data.vertices
    low = {}
    for i, v in enumerate(mesh.vertices):
        if i >= len(src) or not src[i].groups:
            continue
        top = max(src[i].groups, key=lambda g: g.weight)
        gname = names.get(top.group)
        if gname in groups:
            z = (mw @ v.co).z
            if gname not in low or z < low[gname]:
                low[gname] = z
    ev.to_mesh_clear()
    return low


def eval_group_points(mesh_obj, group):
    """World positions of the evaluated vertices whose strongest group is `group`."""
    deps = bpy.context.evaluated_depsgraph_get()
    ev = mesh_obj.evaluated_get(deps)
    mesh = ev.to_mesh()
    mw = ev.matrix_world
    names = {g.index: g.name for g in mesh_obj.vertex_groups}
    src = mesh_obj.data.vertices
    pts = []
    for i, v in enumerate(mesh.vertices):
        if i < len(src) and src[i].groups:
            top = max(src[i].groups, key=lambda g: g.weight)
            if names.get(top.group) == group:
                pts.append(mw @ v.co)
    ev.to_mesh_clear()
    return pts


# ---- proof renders ---------------------------------------------------------------------------------------------

def proof_dir_ok(path):
    """A proof folder must be <repo>/renders/proof/rigs or a folder below it, and must not hold the file already."""
    root = Path(os.path.realpath(paths.repo_root())) / "renders" / "proof" / "rigs"
    target = Path(os.path.realpath(path))
    low = str(target).lower()
    if "onedrive" in low or "desktop" in low or "downloads" in low:
        raise RigBuildError(f"refused: {target} runs through OneDrive, Desktop or Downloads")
    try:
        target.relative_to(root)
    except ValueError:
        raise RigBuildError(f"refused: {target} is outside {root}")
    return target


def prepare_png(path):
    target = proof_dir_ok(path)
    if target.exists():
        raise RigBuildError(f"refused: {target} already exists (a new proof takes the next number)")
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def _principled(mat, rgba, rough=0.8):
    mat.diffuse_color = rgba
    mat.use_nodes = True
    b = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = rgba
    b.inputs["Roughness"].default_value = rough


def add_stage(size=(640, 360), floor_half=3.0):
    """Floor with a checker, a sun and a sky; 640 x 360. Returns the scene."""
    scene = bpy.context.scene
    r = scene.render
    r.resolution_x, r.resolution_y, r.resolution_percentage = size[0], size[1], 100
    r.image_settings.file_format = "PNG"
    r.film_transparent = False
    try:
        scene.view_settings.view_transform = "Standard"
    except TypeError:
        pass

    fm = bpy.data.meshes.new("stage_floor")
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=floor_half)
    bm.to_mesh(fm)
    bm.free()
    floor = bpy.data.objects.new("stage_floor", fm)
    floor.location.z = -0.002        # 2 mm below the ground line so a flat sole at z = 0 does not z-fight with it
    scene.collection.objects.link(floor)
    mat = bpy.data.materials.new("stage_floor_mat")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Roughness"].default_value = 0.95
    tex = nt.nodes.new("ShaderNodeTexChecker")
    tex.inputs["Color1"].default_value = (0.72, 0.74, 0.77, 1)
    tex.inputs["Color2"].default_value = (0.56, 0.58, 0.62, 1)
    tex.inputs["Scale"].default_value = floor_half * 2 / 0.25 / 2.0     # 0.25 m squares on the floor
    coord = nt.nodes.new("ShaderNodeTexCoord")
    nt.links.new(coord.outputs["Generated"], tex.inputs["Vector"])
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    fm.materials.append(mat)

    sun_d = bpy.data.lights.new("stage_sun", "SUN")
    sun_d.energy = 2.0
    sun = bpy.data.objects.new("stage_sun", sun_d)
    sun.rotation_euler = (math.radians(50), math.radians(10), math.radians(35))
    scene.collection.objects.link(sun)

    world = bpy.data.worlds.new("stage_world")
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (0.82, 0.85, 0.9, 1.0)
    bg.inputs["Strength"].default_value = 0.55
    scene.world = world
    return scene


def set_camera(location, target, lens=50.0, ortho_scale=None, name="stage_cam"):
    scene = bpy.context.scene
    cd = bpy.data.cameras.new(name)
    if ortho_scale:
        cd.type = "ORTHO"
        cd.ortho_scale = ortho_scale
    else:
        cd.lens = lens
    cam = bpy.data.objects.new(name, cd)
    scene.collection.objects.link(cam)
    cam.location = Vector(location)
    cam.rotation_euler = (Vector(target) - Vector(location)).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    return cam


def render_png(path):
    """Render the current frame to `path` (a new file under renders/proof/rigs). Eevee first, Workbench if it cannot
    start. Returns the engine used."""
    scene = bpy.context.scene
    target = prepare_png(path)
    used = None
    for engine in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT", "BLENDER_WORKBENCH"):
        try:
            scene.render.engine = engine
        except TypeError:
            continue
        try:
            if engine.startswith("BLENDER_EEVEE"):
                scene.eevee.taa_render_samples = 24
        except (AttributeError, TypeError):
            pass
        scene.render.filepath = str(target)
        try:
            bpy.ops.render.render(write_still=True)
        except RuntimeError as exc:
            print("RENDER_ENGINE_FAILED", engine, exc)
            continue
        if target.exists() and target.stat().st_size > 2000:
            used = engine
            break
        if target.exists():
            target.unlink()
    return used
