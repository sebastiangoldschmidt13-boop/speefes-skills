"""Export one character for one target, headless. Measures, scales, exports, writes a facts JSON.

blender -b --factory-startup <character.blend> --python export_character.py -- --plan <plan.json> --facts <facts.json>

The source .blend is opened by Blender's command line and is NEVER saved. Everything below changes the in-memory
copy only. The judging (budgets, pass or warn or fail) is done in Python by bfs.export; this script only measures.

The plan (written by bfs.export) holds: mode ("model" or "film"), scale_factor, unit_system, formats, stem,
out_dir, influence_nb, fbx options, and for film the resolution, fps and frame step.

Scale: the data is scaled, not the object. Mesh vertices and shape keys (Mesh.transform), armature edit bones, and the
location keys of pose bones in every action are multiplied by scale_factor, so the rig, the mesh and the walk action
agree. It is verified in two poses (rest and frame 12): the bounding box after must be scale_factor times the one before.

Blender 5.2 notes found by asking the running Blender (not guessed):
  Mesh.transform(matrix, shape_keys=...) exists; an Action has layers and slots, no fcurves (fcurves live in
  layer.strips[].channelbags[]); the glTF export_format enum lists its values only in the error text of a bad call.
"""

import json
import math
import re
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
CODE_ROOT = HERE.parent.parent
if str(CODE_ROOT) not in sys.path:
    sys.path.insert(0, str(CODE_ROOT))

from bfs import saveguard  # noqa: E402  (only its FORBIDDEN_* constants are used)

MID_WALK_FRAME = 12


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    if len(argv) != 4 or argv[0] != "--plan" or argv[2] != "--facts":
        raise SystemExit("usage: -- --plan <plan.json> --facts <facts.json>")
    return argv[1], argv[3]


def r(x, n=6):
    return round(float(x), n) + 0.0


def refuse_bad_path(path):
    p = Path(path)
    for part in p.resolve().parts:
        low = part.lower()
        if low in saveguard.FORBIDDEN_NAMES or any(f in low for f in saveguard.FORBIDDEN_CONTAINS):
            raise SystemExit(f"refused: {p} runs through '{part}'")
    if p.exists():
        raise SystemExit(f"refused: {p} already exists (never overwrite)")


def scene_objects():
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    return meshes, arms


def set_pose_position(arms, value):
    for a in arms:
        a.data.pose_position = value


def measure(meshes):
    """World-space bounding box and triangle counts of the evaluated meshes in the current pose (Blender axes)."""
    deps = bpy.context.evaluated_depsgraph_get()
    deps.update()
    per_mesh = {}
    lo = np.full(3, np.inf)
    hi = np.full(3, -np.inf)
    for o in meshes:
        eo = o.evaluated_get(deps)
        me = eo.to_mesh()
        me.calc_loop_triangles()
        per_mesh[o.name] = len(me.loop_triangles)
        n = len(me.vertices)
        if n:
            co = np.empty(n * 3, dtype=np.float64)
            me.vertices.foreach_get("co", co)
            co = co.reshape(n, 3)
            m = np.array(eo.matrix_world)
            world = co @ m[:3, :3].T + m[:3, 3]
            lo = np.minimum(lo, world.min(axis=0))
            hi = np.maximum(hi, world.max(axis=0))
        eo.to_mesh_clear()
    return {"min": [r(v) for v in lo], "max": [r(v) for v in hi],
            "size": [r(h - l) for l, h in zip(lo, hi)], "triangles_by_mesh": per_mesh,
            "triangles_total": int(sum(per_mesh.values()))}


def fcurves_of(action):
    for layer in action.layers:
        for strip in layer.strips:
            for cb in strip.channelbags:
                for fc in cb.fcurves:
                    yield fc


def scale_data(f, meshes, arms):
    """Scale mesh data, bones and pose-bone location keys by f. Returns counts for the report."""
    for o in meshes:
        o.data.transform(Matrix.Scale(f, 4), shape_keys=True)
        o.data.update()
    for a in arms:
        bpy.ops.object.select_all(action="DESELECT")
        a.select_set(True)
        bpy.context.view_layer.objects.active = a
        bpy.ops.object.mode_set(mode="EDIT")
        for eb in a.data.edit_bones:
            eb.head = eb.head * f
            eb.tail = eb.tail * f
        bpy.ops.object.mode_set(mode="OBJECT")
    keys_scaled = 0
    curves_scaled = 0
    for action in bpy.data.actions:
        for fc in fcurves_of(action):
            if fc.data_path.startswith("pose.bones[") and fc.data_path.endswith(".location"):
                curves_scaled += 1
                for kp in fc.keyframe_points:
                    kp.co[1] *= f
                    kp.handle_left[1] *= f
                    kp.handle_right[1] *= f
                    keys_scaled += 1
                fc.update()
    for o in bpy.data.objects:
        if o.parent is None:
            o.location = o.location * f
    bpy.context.view_layer.update()
    return {"location_curves_scaled": curves_scaled, "location_keys_scaled": keys_scaled}


def object_facts(meshes, arms):
    ident = True
    detail = []
    for o in list(meshes) + list(arms):
        s = tuple(r(x) for x in o.scale)
        rot = tuple(r(x) for x in o.rotation_euler)
        loc = tuple(r(x) for x in o.location)
        ok = s == (1.0, 1.0, 1.0) and rot == (0.0, 0.0, 0.0)
        ident = ident and ok
        detail.append({"name": o.name, "type": o.type, "scale": list(s), "rotation_euler": list(rot),
                       "location": list(loc), "parent": o.parent.name if o.parent else None})
    return ident, detail


def image_facts(meshes):
    used = set()
    for o in meshes:
        for slot in o.material_slots:
            m = slot.material
            if m and m.node_tree:
                for n in m.node_tree.nodes:
                    if n.type == "TEX_IMAGE" and n.image:
                        used.add(n.image.name)
    out = []
    for i in bpy.data.images:
        if i.name in used:
            out.append({"name": i.name, "width": int(i.size[0]), "height": int(i.size[1]),
                        "packed": i.packed_file is not None, "source": i.source})
    return out


def max_influences(meshes):
    mx = 0
    for o in meshes:
        for v in o.data.vertices:
            mx = max(mx, len([g for g in v.groups if g.weight > 1e-6]))
    return mx


def verify_options(op_name, names):
    """Every option this script passes must exist on the running Blender's operator. Returns the names checked."""
    op = getattr(bpy.ops.export_scene, op_name)
    have = set(op.get_rna_type().properties.keys())
    missing = [n for n in names if n not in have]
    if missing:
        raise SystemExit(f"Blender {bpy.app.version_string} has no {op_name} option(s): {missing}")
    return sorted(names)


def gltf_format_values():
    """The glTF export_format enum shows its values only in the error text of a bad call."""
    try:
        bpy.ops.export_scene.gltf(filepath=str(Path(bpy.app.tempdir) / "never.glb"), export_format="NOT_A_FORMAT")
    except TypeError as e:
        m = re.search(r"\(([^)]*)\)", str(e))
        if m:
            return [s.strip().strip("'\"") for s in m.group(1).split(",") if s.strip()]
    return []


def select_only(objs):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    if objs:
        bpy.context.view_layer.objects.active = objs[0]


def export_glb(path, plan, objs):
    opts = {
        "filepath": str(path), "export_format": "GLB", "use_selection": True, "export_yup": True,
        "export_apply": False, "export_skins": True, "export_influence_nb": int(plan["influence_nb"]),
        "export_leaf_bone": False, "export_animations": True, "export_animation_mode": "ACTIONS",
        "export_materials": "EXPORT", "export_image_format": "AUTO", "export_cameras": False,
        "export_lights": False, "export_extras": False, "export_normals": True,
    }
    verified = verify_options("gltf", [k for k in opts])
    select_only(objs)
    bpy.ops.export_scene.gltf(**opts)
    return {"operator": "export_scene.gltf", "options": {k: v for k, v in opts.items() if k != "filepath"},
            "option_names_verified_on_running_blender": verified}


def export_fbx(path, plan, objs):
    fb = plan["fbx"]
    opts = {
        "filepath": str(path), "use_selection": True, "object_types": {"ARMATURE", "MESH"},
        "apply_scale_options": fb["apply_scale_options"], "global_scale": 1.0,
        "axis_forward": fb["axis_forward"], "axis_up": fb["axis_up"], "add_leaf_bones": bool(fb["add_leaf_bones"]),
        "bake_anim": True, "path_mode": "COPY", "embed_textures": True, "mesh_smooth_type": "FACE",
        "use_mesh_modifiers": True, "use_triangles": False,
    }
    verified = verify_options("fbx", [k for k in opts])
    select_only(objs)
    bpy.ops.export_scene.fbx(**opts)
    shown = {k: (sorted(v) if isinstance(v, set) else v) for k, v in opts.items() if k != "filepath"}
    return {"operator": "export_scene.fbx", "options": shown, "option_names_verified_on_running_blender": verified}


def build_proxy_film_stage(box_min, box_max, film):
    """A temporary camera and lights for the frame sequence. A proxy for evidence, not a shot."""
    sc = bpy.context.scene
    centre = Vector([(a + b) / 2 for a, b in zip(box_min, box_max)])
    height = box_max[2] - box_min[2]
    lens, sensor_w, fill = 50.0, 36.0, 0.85
    sensor_h = sensor_w * 9 / 16
    vfov = 2 * math.atan((sensor_h / 2) / lens)
    dist = height / (fill * 2 * math.tan(vfov / 2))      # addendum distance rule
    az, el = math.radians(35), math.radians(8)
    # the blocky base faces -Y: the camera sits on the -Y side, turned 35 degrees
    pos = centre + Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el))) * dist
    cam_data = bpy.data.cameras.new("export-proxy-cam")
    cam_data.lens, cam_data.sensor_width = lens, sensor_w
    cam = bpy.data.objects.new("export-proxy-cam", cam_data)
    sc.collection.objects.link(cam)
    cam.location = pos
    cam.rotation_euler = (centre - pos).to_track_quat("-Z", "Y").to_euler()
    sc.camera = cam
    sun_d = bpy.data.lights.new("export-proxy-key", "SUN")
    sun_d.energy = 3.0
    sun = bpy.data.objects.new("export-proxy-key", sun_d)
    sc.collection.objects.link(sun)
    sun.rotation_euler = (math.radians(50), 0, math.radians(-35))
    fill_d = bpy.data.lights.new("export-proxy-fill", "AREA")
    fill_d.energy = 150.0
    fill_d.size = 2.0
    fl = bpy.data.objects.new("export-proxy-fill", fill_d)
    sc.collection.objects.link(fl)
    fl.location = centre + Vector((-2.0, -2.0, 1.2))
    fl.rotation_euler = (centre - fl.location).to_track_quat("-Z", "Y").to_euler()
    if sc.world is None:
        sc.world = bpy.data.worlds.new("export-proxy-world")
    sc.world.use_nodes = True
    bg = next((n for n in sc.world.node_tree.nodes if n.type == "BACKGROUND"), None)
    if bg:
        bg.inputs["Color"].default_value = (0.35, 0.37, 0.4, 1.0)
        bg.inputs["Strength"].default_value = 0.6
    res = film["resolution"]
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = int(res[0]), int(res[1]), 100
    sc.render.fps = int(film["fps"])
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    try:
        sc.eevee.taa_render_samples = 16
    except Exception:
        pass
    return {"camera": {"lens_mm": lens, "sensor_width_mm": sensor_w, "distance_m": r(dist),
                       "subject_fill": fill, "position": [r(v) for v in pos]},
            "lights": ["SUN key energy 3.0", "AREA fill energy 150 W"], "proxy": True}


def main():
    plan_path, facts_path = parse_args()
    plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    started = time.time()
    meshes, arms = scene_objects()
    facts = {"schema": "bfs.export-facts.v1", "blender": bpy.app.version_string, "file": bpy.data.filepath,
             "mode": plan["mode"], "scale_factor": plan["scale_factor"], "outputs": [], "errors": []}
    if not meshes:
        raise SystemExit("no mesh object in the file")

    ident, detail = object_facts(meshes, arms)
    facts["object_transforms_identity"] = ident
    facts["objects"] = detail
    facts["scene_unit_system_before"] = bpy.context.scene.unit_settings.system
    facts["scene_unit_scale_before"] = r(bpy.context.scene.unit_settings.scale_length)
    facts["images"] = image_facts(meshes)
    facts["max_bone_influences"] = max_influences(meshes)
    facts["actions"] = [{"name": a.name, "frame_range": [r(a.frame_range[0]), r(a.frame_range[1])]} for a in bpy.data.actions]
    facts["frame_range"] = [bpy.context.scene.frame_start, bpy.context.scene.frame_end]

    # --- before: rest pose and a mid-walk pose
    sc = bpy.context.scene
    set_pose_position(arms, "REST")
    facts["before_rest"] = measure(meshes)
    set_pose_position(arms, "POSE")
    sc.frame_set(MID_WALK_FRAME)
    facts["before_mid_walk"] = measure(meshes)
    sc.frame_set(sc.frame_start)

    # --- scale
    f = float(plan["scale_factor"])
    if abs(f - 1.0) > 1e-12:
        facts["scale_applied"] = scale_data(f, meshes, arms)
    else:
        facts["scale_applied"] = {"location_curves_scaled": 0, "location_keys_scaled": 0, "note": "factor 1.0, nothing scaled"}
    if plan.get("unit_system"):
        sc.unit_settings.system = plan["unit_system"]
        sc.unit_settings.scale_length = 1.0
    facts["scene_unit_system_after"] = sc.unit_settings.system

    # --- after
    set_pose_position(arms, "REST")
    facts["after_rest"] = measure(meshes)
    set_pose_position(arms, "POSE")
    sc.frame_set(MID_WALK_FRAME)
    facts["after_mid_walk"] = measure(meshes)
    sc.frame_set(sc.frame_start)
    ratios = []
    for k in ("rest", "mid_walk"):
        b, a = facts["before_" + k]["size"], facts["after_" + k]["size"]
        ratios.append(max(abs(x - f * y) for x, y in zip(a, b)))
    facts["scale_verify_max_abs_err_units"] = r(max(ratios))

    out_dir = Path(plan["out_dir"])
    objs = list(meshes) + list(arms)
    if plan["mode"] == "model":
        facts["exporter_format_enum_values_from_error_text"] = gltf_format_values()
        facts["exports"] = []
        glb = out_dir / f"{plan['stem']}.glb"
        refuse_bad_path(glb)
        facts["exports"].append(export_glb(glb, plan, objs))
        facts["outputs"].append(str(glb))
        if "fbx" in plan["formats"]:
            fbx = out_dir / f"{plan['stem']}.fbx"
            refuse_bad_path(fbx)
            facts["exports"].append(export_fbx(fbx, plan, objs))
            facts["outputs"].append(str(fbx))
    else:
        film = plan["film"]
        blend = out_dir / f"{plan['stem']}.blend"
        frames = out_dir / "frames"
        refuse_bad_path(blend)
        frames.mkdir(parents=True, exist_ok=True)
        facts["film_stage"] = build_proxy_film_stage(facts["after_rest"]["min"], facts["after_rest"]["max"], film)
        sc.frame_step = int(film["frame_step"])
        sc.render.filepath = str(frames / "frame_")
        bpy.ops.wm.save_as_mainfile(filepath=str(blend), copy=True)
        facts["outputs"].append(str(blend))
        t0 = time.time()
        bpy.ops.render.render(animation=True)
        facts["film_render_seconds"] = r(time.time() - t0, 2)
        facts["film_frames"] = sorted(str(p) for p in frames.glob("frame_*.png"))
        facts["outputs"].extend(facts["film_frames"])
        facts["film_settings"] = {"resolution": [sc.render.resolution_x, sc.render.resolution_y], "fps": sc.render.fps,
                                  "frame_start": sc.frame_start, "frame_end": sc.frame_end, "frame_step": sc.frame_step,
                                  "engine": sc.render.engine}
    facts["seconds"] = r(time.time() - started, 2)
    Path(facts_path).write_text(json.dumps(facts, indent=2), encoding="utf-8")
    print("export_character: ok", facts["seconds"], "s")


main()
