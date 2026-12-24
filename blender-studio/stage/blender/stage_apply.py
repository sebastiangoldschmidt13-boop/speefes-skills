"""Headless Blender: build a camera, lights, ground and subject from a shot JSON, render PNG frames, write a report.

Run (always headless, always with a timeout):

    blender.exe --factory-startup -b --python stage_apply.py -- --shot <shot.json> --out <dir> [--data-root <dir>]
        [--frames 12,20]        render only these frames (a check before a long render)

The shot JSON format is documented in stage\\shot.py (bs.shot.v1). All maths (distance, look-at, light power
and colour, movement scale) comes from stage\\camera.py, stage\\lights.py and stage\\shot.py; this script only
turns the resolved plan into Blender objects.

Safety rules kept here:
* It never saves a .blend, anywhere. There is no save call in this file and `bpy.data.filepath` stays empty.
  A character .blend given in the shot is read with `bpy.data.libraries.load(link=False)`, never opened.
* It refuses an --out folder under the repo's `library\\` or `projects\\` folders, and refuses to write into a
  folder that already holds frames or a stage_report.json (no overwrite; the caller makes a new versioned folder).
* The render engine identifier is read from the running Blender (the enum item that contains EEVEE), not hardcoded.

Writes <out>\\frame_0001.png ... and <out>\\stage_report.json. Exit code 0 on success, 1 on any error.
"""

import json
import math
import sys
import time
import traceback
from pathlib import Path

import bmesh
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Euler, Matrix, Vector

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bfs import models  # noqa: E402
from stage import camera as cam  # noqa: E402
from stage import shot as shotmod  # noqa: E402

CAPSULE_HEIGHT_M = 1.8
CAPSULE_RADIUS_M = 0.22
FORBIDDEN_OUT = ("library", "projects")
FRONT_BAND_M = 0.03   # vertices within this distance of the top of the framed region decide how far the top edge sticks out


def parse_args(argv):
    args = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"shot": None, "out": None, "data_root": None, "frames": None}
    i = 0
    while i < len(args):
        flag = args[i]
        if flag in ("--shot", "--out", "--data-root", "--frames") and i + 1 < len(args):
            opts[flag[2:].replace("-", "_")] = args[i + 1]
            i += 2
        else:
            raise SystemExit(f"unknown or incomplete argument: {flag}")
    if not opts["shot"] or not opts["out"]:
        raise SystemExit("usage: -- --shot <shot.json> --out <dir> [--data-root <dir>] [--frames 12,20]")
    # Blender runs with its own working directory (C:\ here), so resolve relative paths against the repo root.
    repo = Path(__file__).resolve().parents[2]
    for key in ("shot", "out", "data_root"):
        if opts[key] and not Path(opts[key]).is_absolute():
            opts[key] = str((repo / opts[key]).resolve())
    return opts


def check_out_dir(out: Path):
    resolved = out.resolve()
    for name in FORBIDDEN_OUT:
        forbidden = (REPO_ROOT / name).resolve()
        if resolved == forbidden or forbidden in resolved.parents:
            raise SystemExit(f"refusing to write renders under {forbidden}")
    if resolved.exists() and (any(resolved.glob("frame_*.png")) or (resolved / "stage_report.json").exists()):
        raise SystemExit(f"{resolved} already holds frames or a report; use a new versioned folder (never overwrite)")


def clear_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.cameras, bpy.data.lights, bpy.data.materials):
        for block in list(coll):
            if block.users == 0:
                coll.remove(block)


def pick_eevee_engine(scene):
    items = [i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    eevee = [i for i in items if "EEVEE" in i]
    if not eevee:
        raise SystemExit(f"no EEVEE engine in this Blender, engines are {items}")
    scene.render.engine = eevee[0]
    return eevee[0], items


def make_material(name, colour, roughness=0.6):
    mat = bpy.data.materials.new(name)
    if mat.node_tree is None:
        mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (colour[0], colour[1], colour[2], 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    return mat


def make_world(scene, world_spec):
    world = bpy.data.worlds.new("StageWorld")
    if world.node_tree is None:
        world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    c = world_spec.get("colour", [0.01, 0.01, 0.01])
    bg.inputs["Color"].default_value = (c[0], c[1], c[2], 1.0)
    bg.inputs["Strength"].default_value = float(world_spec.get("strength", 1.0))
    scene.world = world


def add_haze(scene, haze):
    """Mist in a box around the set (a box, not the world, so the far background keeps its colour)."""
    mesh = bpy.data.meshes.new("StageHazeMesh")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((0.0, 0.0, 4.0)) @ Matrix.Diagonal((16.0, 16.0, 8.2, 1.0)))
    bm.to_mesh(mesh)
    bm.free()
    mat = bpy.data.materials.new("StageHaze")
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    volume = nodes.new("ShaderNodeVolumePrincipled")
    volume.inputs["Color"].default_value = (*haze["colour"], 1.0)
    volume.inputs["Density"].default_value = haze["density"]
    volume.inputs["Anisotropy"].default_value = haze["anisotropy"]
    links.new(volume.outputs["Volume"], out.inputs["Volume"])
    mesh.materials.append(mat)
    ob = bpy.data.objects.new("StageHaze", mesh)
    scene.collection.objects.link(ob)
    return ob


def make_ground(scene, colour):
    mesh = bpy.data.meshes.new("StageGroundMesh")
    half = 20.0
    mesh.from_pydata([(-half, -half, 0), (half, -half, 0), (half, half, 0), (-half, half, 0)], [], [(0, 1, 2, 3)])
    mesh.update()
    ob = bpy.data.objects.new("StageGround", mesh)
    scene.collection.objects.link(ob)
    mesh.materials.append(make_material("StageGroundMat", colour, 0.9))
    return ob


def make_backdrop(scene, spec, position):
    """An upright wall behind the subject (on the +Y side, facing the front camera) so light has somewhere to land."""
    mesh = bpy.data.meshes.new("StageBackdropMesh")
    y = position[1] + float(spec.get("distance_m", 4.0))
    half_w, height = 10.0, 8.0
    mesh.from_pydata([(-half_w, y, 0), (half_w, y, 0), (half_w, y, height), (-half_w, y, height)], [], [(0, 3, 2, 1)])
    mesh.update()
    ob = bpy.data.objects.new("StageBackdrop", mesh)
    scene.collection.objects.link(ob)
    mesh.materials.append(make_material("StageBackdropMat", spec.get("colour", [0.18, 0.18, 0.18]), 0.9))
    return ob


def make_capsule(scene, position):
    """A 1.8 m upright capsule (cylinder with two hemispherical caps), feet on z = 0."""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=48, v_segments=32, radius=CAPSULE_RADIUS_M)
    half_cyl = (CAPSULE_HEIGHT_M - 2.0 * CAPSULE_RADIUS_M) / 2.0
    for v in bm.verts:
        v.co.z += half_cyl if v.co.z > 1e-6 else (-half_cyl if v.co.z < -1e-6 else 0.0)
        v.co.z += CAPSULE_HEIGHT_M / 2.0
    for f in bm.faces:
        f.smooth = True
    mesh = bpy.data.meshes.new("StageCapsuleMesh")
    bm.to_mesh(mesh)
    bm.free()
    ob = bpy.data.objects.new("StageSubjectCapsule", mesh)
    ob.location = tuple(position)
    scene.collection.objects.link(ob)
    mesh.materials.append(make_material("StageSubjectMat", (0.5, 0.5, 0.5), 0.55))
    return [ob]


def is_effect(ob) -> bool:
    """Effects and feeling marks travel with the character but are not part of its size or framing."""
    return ob.name.startswith(("BFS_vfx", "BFS_mark"))


def is_held(ob) -> bool:
    """A prop fixed to a hand bone (animate.py). A raised sword must not shrink the figure in the frame. A prop that is
    itself the subject (an object shot) is not held, so it is framed as usual."""
    return ob.get("bfs_prop") is not None and ob.parent_type == "BONE"


def is_extra(ob) -> bool:
    """Not counted when the subject is measured: effects, marks and held props."""
    return is_effect(ob) or is_held(ob)


def world_bounds(objects):
    pts = []
    for ob in objects:
        if ob.type != "MESH":
            continue
        pts.extend(ob.matrix_world @ Vector(c) for c in ob.bound_box)
    if not pts:
        return None
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return lo, hi


def load_scenery(scene, item):
    """Append the objects of one scenery .blend (read only), scale and turn its top objects about Z, then place them at
    the given position. Cameras in that file are dropped, and its lights too unless the item says keep_lights (a world
    with its own sun). Returns the objects that were linked."""
    path = blend_file(item["blend"])
    if not path.is_file():
        raise SystemExit(f"scenery file not found: {path}")
    with bpy.data.libraries.load(str(path), link=False) as (src, dst):
        dst.objects = list(src.objects)
    dropped = {"CAMERA"} if item.get("keep_lights") else {"CAMERA", "LIGHT"}
    objs = [o for o in dst.objects if o is not None and o.type not in dropped]
    for ob in objs:
        scene.collection.objects.link(ob)
    turn = math.radians(item["rotation_z_deg"])
    spin = Matrix.Rotation(turn, 3, "Z")
    place = Vector(item["position"])
    for ob in objs:
        if ob.parent is None:
            ob.location = place + spin @ (Vector(ob.location) * item["scale"])
            ob.rotation_euler.z += turn
            ob.scale = Vector(ob.scale) * item["scale"]
    bpy.context.view_layer.update()
    return objs


def blend_file(value) -> Path:
    """A shot's .blend path: main:<target> is the owner's main model; a relative path is taken from the repo."""
    path = Path(models.resolve(str(value)))
    return path if path.is_absolute() else REPO_ROOT / path


def load_character(scene, blend_path, position):
    """Append every object of a character .blend (read only), drop its cameras and lights, stand it on z = 0."""
    path = blend_file(blend_path)
    if not path.is_file():
        raise SystemExit(f"character file not found: {path}")
    with bpy.data.libraries.load(str(path), link=False) as (src, dst):
        dst.objects = list(src.objects)
    objs = [o for o in dst.objects if o is not None]
    kept = []
    for ob in objs:
        if ob.type in {"CAMERA", "LIGHT"} and not is_effect(ob):
            bpy.data.objects.remove(ob, do_unlink=True)
        else:
            scene.collection.objects.link(ob)
            kept.append(ob)
    bpy.context.view_layer.update()
    bounds = world_bounds([o for o in kept if not is_effect(o)])
    if bounds is None:
        raise SystemExit(f"{path} has no mesh objects")
    lo, hi = bounds
    delta = Vector((position[0] - (lo.x + hi.x) / 2.0, position[1] - (lo.y + hi.y) / 2.0, position[2] - lo.z))
    for ob in kept:
        if ob.parent is None:
            ob.location = ob.location + delta
    bpy.context.view_layer.update()
    return kept


def evaluated_world_vertices(objects):
    """World-space vertices of every mesh object after the armature and modifiers (the shape the camera sees)."""
    dg = bpy.context.evaluated_depsgraph_get()
    pts = []
    for ob in objects:
        if ob.type != "MESH":
            continue
        ev = ob.evaluated_get(dg)
        me = ev.to_mesh()
        mw = ev.matrix_world
        pts.extend(tuple(mw @ v.co) for v in me.vertices)
        ev.to_mesh_clear()
    return pts


def measure_front_depth(verts, pos, azimuth_deg, top_z_m, band_m=FRONT_BAND_M):
    """How far the top edge of the framed region reaches toward the camera, from the aim axis (metres, horizontal).

    Takes the vertices within `band_m` of the top of the region and returns the largest offset toward the camera
    (azimuth 0 = the -Y side). A blocky head has a flat top, so this is half its depth; a rounded head gives a
    smaller number because its top is a point near the centre line.
    """
    az = math.radians(azimuth_deg)
    ux, uy = math.sin(az), -math.cos(az)
    band = [v for v in verts if v[2] >= top_z_m - band_m]
    if not band:
        return 0.0
    return max((v[0] - pos[0]) * ux + (v[1] - pos[1]) * uy for v in band)


def source_time(row, plan):
    """The animation frame (maybe a fraction) that output frame row["frame"] shows. frame_step 1 is frame for frame;
    0.8 turns 24 fps motion into 30 fps output by rendering the in-between times."""
    first = plan["frames"][0]["frame"]
    return first + (row["frame"] - first) * plan.get("frame_step", 1.0)


def set_output_frame(scene, row, plan):
    """Move the scene (animation and the keyed camera) to the time an output frame shows."""
    t = source_time(row, plan)
    whole = int(math.floor(t + 1e-6))
    scene.frame_set(whole, subframe=min(max(t - whole, 0.0), 0.999))


def measure_width(verts, pos, azimuth_deg, top_z_m, bottom_z_m):
    """How wide the framed part of the subject is across the camera's view (metres): the span along the camera's right
    axis of the vertices between the region's bottom and top, counted twice from the wider side of the aim axis."""
    az = math.radians(azimuth_deg)
    rx, ry = math.cos(az), math.sin(az)
    band = [(v[0] - pos[0]) * rx + (v[1] - pos[1]) * ry for v in verts if bottom_z_m <= v[2] <= top_z_m + 1e-6]
    if not band:
        return 0.0
    return 2.0 * max(abs(min(band)), abs(max(band)))


def add_glow_halo(scene, spec):
    """A halo round whatever emits light: bloom the emission pass alone and add it to the picture, so a bright sky or
    white cloth never blooms. Eevee, compositor of Blender 5 (a node group on the scene)."""
    scene.view_layers[0].use_pass_emit = True
    tree = bpy.data.node_groups.new("StageGlowHalo", "CompositorNodeTree")
    tree.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    layers = tree.nodes.new("CompositorNodeRLayers")
    layers.scene = scene
    emission = next((s for s in layers.outputs if s.name == "Emission"), None)
    if emission is None:
        raise SystemExit("glow_halo: this render engine gives no Emission pass")
    glare = tree.nodes.new("CompositorNodeGlare")
    for name, value in (("Type", "Bloom"), ("Threshold", 0.0), ("Strength", spec["strength"]), ("Size", spec["size"])):
        glare.inputs[name].default_value = value
    tree.links.new(emission, glare.inputs["Image"])
    add = tree.nodes.new("ShaderNodeMix")
    add.data_type, add.blend_type = "RGBA", "ADD"
    add.inputs[0].default_value = 1.0
    colours = [s for s in add.inputs if s.type == "RGBA"]
    tree.links.new(layers.outputs["Image"], colours[0])
    tree.links.new(glare.outputs["Glare"], colours[1])
    done = tree.nodes.new("NodeGroupOutput")
    tree.links.new(next(s for s in add.outputs if s.type == "RGBA"), done.inputs[0])
    scene.compositing_node_group = tree
    scene.render.use_compositing = True


def add_living_light(scene, plan, light_obs):
    """Key the lights that change (flicker, flash, fades, colour) at the animation time of each output frame."""
    for ob, spec in zip(light_obs, plan["lighting"]["lights"]):
        track = plan.get("light_anim", {}).get(spec["name"])
        if not track:
            continue
        for i, row in enumerate(plan["frames"]):
            at = source_time(row, plan)
            ob.data.energy = spec["energy_w"] * track["energy"][i]
            ob.data.keyframe_insert(data_path="energy", frame=at)
            colour = track["colour"][i]
            share = track.get("share", [None] * len(plan["frames"]))[i]
            if colour is None:
                ob.data.color = spec["colour"]
            else:
                s = 1.0 if share is None else share
                ob.data.color = [spec["colour"][c] * (1 - s) + colour[c] * s for c in range(3)]
            ob.data.keyframe_insert(data_path="color", frame=at)


def add_focus(plan, cam_data):
    """Depth of field: the focus distance per frame, from the shot's focus or rack."""
    focus = plan.get("focus")
    if not focus:
        return
    cam_data.dof.use_dof = True
    cam_data.dof.aperture_fstop = focus["fstop"]
    for i, row in enumerate(plan["frames"]):
        cam_data.dof.focus_distance = focus["distance_m"][i]
        cam_data.dof.keyframe_insert(data_path="focus_distance", frame=source_time(row, plan))


def write_masks(scene, plan, cam_ob, hide, out, frame_reports):
    """Second pass: a white-on-black silhouette of the subject per frame, so the frame can be measured without guessing
    which pixels are background. Every material becomes white emission, the world is black, the ground and backdrop
    are hidden, the view transform is Standard. Written after the real frames, so they are not affected."""
    mat = bpy.data.materials.new("StageMaskMat")
    if mat.node_tree is None:
        mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    emit = nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    emit.inputs["Strength"].default_value = 1.0
    out_node = nodes.new("ShaderNodeOutputMaterial")
    links.new(emit.outputs["Emission"], out_node.inputs["Surface"])
    bpy.context.view_layer.material_override = mat
    scene.render.use_compositing = False                # a mask is a plain silhouette: no halo
    bg = next(n for n in scene.world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Strength"].default_value = 0.0
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.exposure = 0.0
    for ob in hide:
        if ob is not None:
            ob.hide_render = True
    for row, rep in zip(plan["frames"], frame_reports):
        set_output_frame(scene, row, plan)
        bpy.context.view_layer.update()
        path = out / f"mask_{row['frame']:04d}.png"
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        rep["mask_file"] = path.name


def set_props(struct, values, prefix, applied, skipped):
    """Set each named property, read it back from Blender, and record the read-back value (or why it was refused)."""
    for name, value in values.items():
        key = f"{prefix}{name}"
        if not hasattr(struct, name):
            skipped[key] = "no such property in this Blender"
            continue
        try:
            setattr(struct, name, value)
            got = getattr(struct, name)
        except Exception as exc:  # property names and ranges move between Blender versions
            skipped[key] = str(exc)
            continue
        applied[key] = got
        if isinstance(value, float) and abs(got - value) > 1e-6 or not isinstance(value, float) and got != value:
            skipped[key] = f"asked for {value!r}, Blender holds {got!r}"


def build_lights(scene, lights):
    made = []
    for spec in lights:
        kind = spec["type"]
        if kind not in {"AREA", "POINT", "SPOT"}:
            raise SystemExit(f"light type {kind} is not supported (use AREA, POINT or SPOT)")
        data = bpy.data.lights.new(spec["name"], type=kind)
        data.energy = spec["energy_w"]
        data.color = spec["colour"]
        if kind == "AREA":
            data.shape = "SQUARE"
            data.size = spec["size_m"]
        else:
            data.shadow_soft_size = spec["size_m"] / 2.0
        if kind == "SPOT" and "spot_angle_deg" in spec:
            data.spot_size = math.radians(spec["spot_angle_deg"])
        ob = bpy.data.objects.new(f"Stage_{spec['name']}", data)
        ob.location = spec["location"]
        ob.rotation_mode = "XYZ"
        ob.rotation_euler = Euler([math.radians(a) for a in spec["rotation_euler_deg"]], "XYZ")
        scene.collection.objects.link(ob)
        made.append(ob)
    return made


def matrix_error(ob, expected):
    """Largest absolute difference between the object's rotation and the planned 3x3 matrix."""
    got = ob.matrix_world.to_3x3()
    return max(abs(got[r][c] - expected[r][c]) for r in range(3) for c in range(3))


def main():
    t0 = time.time()
    opts = parse_args(sys.argv)
    out = Path(opts["out"])
    check_out_dir(out)
    shot = shotmod.load_shot(opts["shot"])
    plan = shotmod.resolve_shot(shot, opts["data_root"])     # validates the shot; gives the framed region and the subject position
    out.mkdir(parents=True, exist_ok=True)

    clear_scene()
    scene = bpy.context.scene

    # ---- subject first: the camera distance depends on how deep the framed part of the subject is
    pos = plan["subject"]["position"]
    if plan["subject"]["blend"]:
        subject_objs = load_character(scene, plan["subject"]["blend"], pos)
        subject_kind = "character-blend"
    else:
        subject_objs = make_capsule(scene, pos)
        subject_kind = "capsule-proxy"
    bpy.context.view_layer.update()
    scenery_objs = []
    for item in plan.get("scenery", []):
        scenery_objs += load_scenery(scene, item)             # set pieces and props: placed, never framed or measured

    verts = evaluated_world_vertices([o for o in subject_objs if not is_extra(o)])    # after armature and modifiers
    subject_shot = shot.setdefault("subject", {})
    measured = {}
    if verts:
        measured["height_m"] = max(v[2] for v in verts) - pos[2]
        if subject_kind == "character-blend" and "height_m" not in subject_shot:
            subject_shot["height_m"] = round(measured["height_m"], 4)     # frame the real figure, not a assumed 1.8 m
            plan = shotmod.resolve_shot(shot, opts["data_root"])
        if "front_depth_m" not in subject_shot:
            region = plan["subject"]["framed_region"]
            measured["front_depth_m"] = measure_front_depth(
                verts, pos, plan["camera"]["azimuth_deg"], region["top_z_m"] + pos[2])
            subject_shot["front_depth_m"] = measured["front_depth_m"]
            plan = shotmod.resolve_shot(shot, opts["data_root"])
        if "width_m" not in subject_shot:
            region = plan["subject"]["framed_region"]
            top = region["top_z_m"] + pos[2]
            measured["width_m"] = round(measure_width(verts, pos, plan["camera"]["azimuth_deg"], top,
                                                      top - region["height_m"]), 4)
            subject_shot["width_m"] = measured["width_m"]
            plan = shotmod.resolve_shot(shot, opts["data_root"])
    engine, engines = pick_eevee_engine(scene)
    res_x, res_y = plan["resolution"]
    scene.render.resolution_x, scene.render.resolution_y = int(res_x), int(res_y)
    scene.render.resolution_percentage = 100
    scene.render.pixel_aspect_x = scene.render.pixel_aspect_y = 1.0
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = str(plan.get("bit_depth", 8))
    scene.render.film_transparent = False
    scene.view_settings.exposure = plan["exposure"]["ev"]
    if plan.get("view_transform"):
        scene.view_settings.view_transform = plan["view_transform"]
    applied, skipped = {}, {}
    quality = plan["quality"]
    set_props(scene.eevee, {"taa_render_samples": plan["samples"], **quality["eevee"]}, "eevee.", applied, skipped)
    set_props(scene.eevee.ray_tracing_options, quality["ray_tracing_options"], "eevee.ray_tracing_options.", applied, skipped)

    if plan.get("glow_halo"):
        add_glow_halo(scene, plan["glow_halo"])
    make_world(scene, plan["world"])
    if plan.get("haze"):
        add_haze(scene, plan["haze"])
    ground = make_ground(scene, plan["ground"].get("colour", [0.12, 0.12, 0.12]))
    backdrop = make_backdrop(scene, plan["backdrop"], pos) if plan.get("backdrop") else None
    bounds = world_bounds([o for o in subject_objs if not is_extra(o)])
    subject_info = {"kind": subject_kind, "objects": [o.name for o in subject_objs], "measured": measured}
    warnings = list(plan["warnings"])
    if bounds:
        lo, hi = bounds
        subject_info["bounds_min"], subject_info["bounds_max"] = list(lo), list(hi)
        subject_info["height_m"] = hi.z - lo.z
        planned = plan["subject"]["height_m"]
        if abs(subject_info["height_m"] - planned) > 0.05 * planned:
            warnings.append(f"subject measures {subject_info['height_m']:.3f} m but the shot says {planned} m; the framing uses the shot's number")

    cplan = plan["camera"]
    cam_data = bpy.data.cameras.new("StageCamera")
    cam_data.lens = cplan["lens_mm"]
    cam_data.sensor_fit = cplan["sensor_fit"]
    cam_data.sensor_width = cplan["sensor_width_mm"]
    cam_data.clip_start, cam_data.clip_end = 0.05, 200.0
    cam_ob = bpy.data.objects.new("StageCamera", cam_data)
    cam_ob.rotation_mode = "XYZ"
    cam_ob.rotation_euler = Euler([math.radians(a) for a in cplan["rotation_euler_deg"]], "XYZ")
    cam_ob.location = plan["frames"][0]["location"]
    scene.collection.objects.link(cam_ob)
    scene.camera = cam_ob

    light_obs = build_lights(scene, plan["lighting"]["lights"])
    for ob in light_obs:
        set_props(ob.data, quality["light"], f"light.{ob.name}.", applied, skipped)
    bpy.context.view_layer.update()
    rot_err = {"camera": matrix_error(cam_ob, cplan["matrix"])}
    for ob, spec in zip(light_obs, plan["lighting"]["lights"]):
        rot_err[spec["name"]] = matrix_error(ob, spec["matrix"])

    # keyframe the camera location (dolly = scale along the view axis), then render each frame to PNG. The keys sit at the
    # animation time each output frame shows (a fraction when frame_step is not 1), so the saved scene plays the same move
    scene.frame_start = plan["frames"][0]["frame"]
    scene.frame_end = int(math.ceil(source_time(plan["frames"][-1], plan) - 1e-6))
    for row in plan["frames"]:
        at = source_time(row, plan)
        cam_ob.location = row["location"]
        cam_ob.rotation_euler = Euler([math.radians(a) for a in row.get("rotation_euler_deg", cplan["rotation_euler_deg"])], "XYZ")
        cam_ob.keyframe_insert(data_path="location", frame=at)
        cam_ob.keyframe_insert(data_path="rotation_euler", frame=at)
        if "lens_mm" in row:                               # a cinematic move may change the lens
            cam_data.lens = row["lens_mm"]
            cam_data.keyframe_insert(data_path="lens", frame=at)
    add_living_light(scene, plan, light_obs)
    add_focus(plan, cam_data)
    if plan.get("motion_blur"):
        set_props(scene.render, {"use_motion_blur": True}, "render.", applied, skipped)

    region = plan["subject"]["framed_region"]
    # the fill is defined in the plane of the front of the framed region, so measure the two points there
    az_r = math.radians(plan["camera"]["azimuth_deg"])
    front = Vector((math.sin(az_r), -math.cos(az_r), 0.0)) * plan["subject"]["front_depth_m"]
    top_pt = Vector((pos[0], pos[1], pos[2] + region["top_z_m"])) + front
    bot_pt = Vector((pos[0], pos[1], pos[2] + region["top_z_m"] - region["height_m"])) + front
    frame_reports = []
    rows = shotmod.select_frames(plan["frames"], opts["frames"])
    for row in rows:
        set_output_frame(scene, row, plan)
        bpy.context.view_layer.update()
        top_ndc = world_to_camera_view(scene, cam_ob, top_pt)
        bot_ndc = world_to_camera_view(scene, cam_ob, bot_pt)
        # the real mesh: highest projected vertex inside the frame width (the silhouette top, to vertex precision)
        ndc = [world_to_camera_view(scene, cam_ob, Vector(v)) for v in verts]
        inside = [p for p in ndc if 0.0 <= p.x <= 1.0 and p.z > 0.0]
        mesh_top_y = max((p.y for p in inside), default=None)
        path = out / f"frame_{row['frame']:04d}.png"
        scene.render.filepath = str(path)
        t_frame = time.time()
        bpy.ops.render.render(write_still=True)
        frame_reports.append({
            "frame": row["frame"], "file": path.name, "bytes": path.stat().st_size if path.exists() else 0,
            "scale": row["scale"], "camera_distance_m": row["distance_m"], "source_time": round(source_time(row, plan), 4),
            "expected_fill": row["expected_fill"],
            "measured_fill": abs(top_ndc.y - bot_ndc.y),
            "measured_headroom_frac": 1.0 - top_ndc.y,
            "mesh_top_headroom_frac": None if mesh_top_y is None else 1.0 - mesh_top_y,
            "measured_subject_x_frac": top_ndc.x,
            "render_seconds": round(time.time() - t_frame, 2),
            "motion_offset_m": row.get("motion_offset_m"), "motion_rot_deg": row.get("motion_rot_deg"),
            "camera_matrix_error_in_blender": matrix_error(cam_ob, row["matrix"]) if "matrix" in row else None,
        })
    if plan["write_masks"]:
        write_masks(scene, dict(plan, frames=rows), cam_ob, [ground, backdrop], out, frame_reports)

    report = {
        "schema": "bs.stage-report.v1",
        "shot_id": plan["shot_id"], "style": plan["style"],
        "blender_version": bpy.app.version_string, "render_engine": engine, "engines_available": engines,
        "view_transform": scene.view_settings.view_transform, "display_device": scene.display_settings.display_device,
        "exposure": {**plan["exposure"], "applied_ev": scene.view_settings.exposure},
        "resolution": plan["resolution"], "quality": {"id": quality["id"], "samples": plan["samples"]},
        "frame_step": plan.get("frame_step", 1.0), "output_fps": plan.get("output_fps"),
        "glow_halo": plan.get("glow_halo"), "cine": plan.get("cine"), "focus": plan.get("focus"),
        "motion_blur": plan.get("motion_blur"),
        "settings_applied": applied, "settings_skipped": skipped,
        "camera": {k: v for k, v in cplan.items() if k != "matrix"},
        "look_at_matrix_max_error": rot_err,
        "applied_in_blender": {
            "camera": {
                "lens_mm": cam_data.lens, "sensor_width_mm": cam_data.sensor_width, "sensor_fit": cam_data.sensor_fit,
                "clip_start": cam_data.clip_start, "clip_end": cam_data.clip_end,
            },
            "lights": [
                {"name": ob.name, "type": ob.data.type, "energy_w": ob.data.energy, "colour": list(ob.data.color),
                 "size_m": getattr(ob.data, "size", None), "location": list(ob.location)}
                for ob in light_obs
            ],
            "objects": sorted(o.name for o in bpy.data.objects),
            "frame_start": scene.frame_start, "frame_end": scene.frame_end,
        },
        "movement": plan["movement"], "motion": plan.get("motion"),
        "lighting": {
            "rig": plan["lighting"]["rig"], "reference_key_w": plan["lighting"]["reference_key_w"],
            "reference_distance_m": plan["lighting"]["reference_distance_m"], "ratio": plan["lighting"]["ratio"],
            "lights": [{k: v for k, v in light.items() if k != "matrix"} for light in plan["lighting"]["lights"]],
        },
        "subject": {**plan["subject"], **subject_info},
        "scenery": {"items": plan.get("scenery", []), "objects": [o.name for o in scenery_objs]},
        "world": plan["world"], "ground": {"object": ground.name, **plan["ground"]},
        "backdrop": {"object": backdrop.name, **plan["backdrop"]} if backdrop else None,
        "frames": frame_reports,
        "sources": plan["sources"], "warnings": warnings,
        "saved_blend": False, "blend_filepath_after_run": bpy.data.filepath,
        "total_seconds": round(time.time() - t0, 2),
    }
    (out / "stage_report.json").write_text(json.dumps(report, indent=2, default=list), encoding="utf-8")
    print(f"STAGE_APPLY_OK {out / 'stage_report.json'}")


try:
    main()
except SystemExit as exc:
    if exc.code not in (0, None):
        print(f"STAGE_APPLY_REFUSED {exc.code}")
        raise SystemExit(1)
except Exception:
    traceback.print_exc()
    print("STAGE_APPLY_ERROR")
    raise SystemExit(1)
