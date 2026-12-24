"""Import one glTF prop headless, measure it, and render one preview PNG.

blender -b --factory-startup --python prop_probe.py -- --gltf <file.gltf> --slug <slug> --preview <png> --report <json>
        [--azimuth DEG] [--elevation DEG] [--scratch]

The source file is read in place and never changed. Nothing is saved as a .blend.
Measurements are taken on the evaluated meshes at frame 1 (what the imported scene looks like when it loads),
in world space, Blender axes (X right, Y depth, Z up), metres. A glTF unit is one metre, so a Blockbench block of
16 pixels is 1 m.

The preview: 640 x 360, Eevee, a neutral three-point rig placed relative to the camera, the prop centred and
fitted by projecting its bounding-box corners. It is a proof that the model loads and what it shows, not a judgement of quality.
Previews go through bfs.saveguard (library only, never over an existing file) unless --scratch is given.
"""

import json
import math
import sys
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

CODE_ROOT = Path(__file__).resolve().parents[2]
if str(CODE_ROOT) not in sys.path:
    sys.path.insert(0, str(CODE_ROOT))

from bfs import saveguard  # noqa: E402

LENS_MM = 50.0
SENSOR_W = 36.0
KEY = dict(az=40.0, el=35.0, size_k=0.40, rel=1.0)
FILL = dict(az=-50.0, el=10.0, size_k=0.57, rel=0.25)
RIM = dict(az=150.0, el=25.0, size_k=0.20, rel=0.60)
KEY_W_PER_M2 = 14.0          # watts per square metre of distance: keeps the key's illumination at the prop equal at any size


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    o = {"gltf": None, "slug": None, "preview": None, "report": None, "azimuth": 145.0, "elevation": 18.0, "scratch": False}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--scratch":
            o["scratch"] = True
        elif a in ("--gltf", "--slug", "--preview", "--report", "--azimuth", "--elevation"):
            i += 1
            o[a[2:]] = argv[i]
        else:
            raise SystemExit(f"unknown argument {a}")
        i += 1
    o["azimuth"], o["elevation"] = float(o["azimuth"]), float(o["elevation"])
    for k in ("gltf", "slug", "preview", "report"):
        if not o[k]:
            raise SystemExit(f"--{k} is required")
    return o


def helper_names(scene):
    """Objects the glTF importer makes for display only: bone custom shapes (the 2 m 'Icosphere' objects) and anything
    it parks in 'glTF_not_exported'. They are not part of the prop, so they are left out of every measurement."""
    names = set()
    for ob in scene.objects:
        if ob.type == "ARMATURE" and ob.pose:
            for pb in ob.pose.bones:
                if pb.custom_shape:
                    names.add(pb.custom_shape.name)
    for ob in bpy.data.objects:
        if any(c.name == "glTF_not_exported" for c in ob.users_collection):
            names.add(ob.name)
    return names


def evaluated_world_points(scene, skip=frozenset()):
    """(points, triangles, mesh_object_count) over every visible, non-helper mesh object at the current frame."""
    dg = bpy.context.evaluated_depsgraph_get()
    pts, tris, n = [], 0, 0
    for ob in scene.objects:
        if ob.type != "MESH" or ob.hide_render or ob.hide_viewport or ob.name in skip:
            continue
        ev = ob.evaluated_get(dg)
        me = ev.to_mesh()
        me.calc_loop_triangles()
        tris += len(me.loop_triangles)
        mw = ev.matrix_world
        pts.extend(mw @ v.co for v in me.vertices)
        ev.to_mesh_clear()
        n += 1
    return pts, tris, n


def bounds(pts):
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return lo, hi


def material_report():
    mats, all_resolved, any_image = [], True, False
    for m in bpy.data.materials:
        if m.users == 0:
            continue
        entry = {"name": m.name, "images": []}
        if m.use_nodes and m.node_tree:
            for n in m.node_tree.nodes:
                if n.type == "TEX_IMAGE":
                    any_image = True
                    img = n.image
                    # a packed image only loads its buffer when asked, so touch the pixels instead of trusting has_data
                    ok = bool(img and img.size[0] > 0 and len(img.pixels) > 0)
                    if not ok:
                        all_resolved = False
                    entry["images"].append({
                        "name": img.name if img else None,
                        "size": list(img.size) if img else None,
                        "embedded": bool(img and img.packed_file),
                        "has_data": ok,
                        "interpolation": n.interpolation,
                    })
        mats.append(entry)
    return mats, (all_resolved and any_image)


def add_area(scene, name, cam_obj, centre, d, spec):
    az, el = math.radians(spec["az"]), math.radians(spec["el"])
    # azimuth is measured from the camera direction: 0 = at the camera, positive = to the camera's left
    to_cam = (cam_obj.location - centre)
    base = math.atan2(to_cam.y, to_cam.x)
    ang = base + az
    pos = centre + Vector((math.cos(ang) * math.cos(el), math.sin(ang) * math.cos(el), math.sin(el))) * d
    data = bpy.data.lights.new(name, "AREA")
    data.shape = "SQUARE"
    data.size = max(0.05, d * spec["size_k"])
    data.energy = KEY_W_PER_M2 * d * d * spec["rel"]
    data.color = (1.0, 1.0, 1.0)
    ob = bpy.data.objects.new(name, data)
    scene.collection.objects.link(ob)
    ob.location = pos
    ob.rotation_euler = (centre - pos).to_track_quat("-Z", "Y").to_euler()
    return ob, round(data.energy, 2)


def main():
    o = parse_args()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    src = Path(o["gltf"])
    if not src.is_file():
        raise SystemExit(f"source not found: {src}")
    src_bytes = src.stat().st_size

    result = {"schema": "bfs.prop-probe.v1", "slug": o["slug"], "source": str(src), "source_bytes": src_bytes,
              "blender": bpy.app.version_string, "ok": False}
    try:
        bpy.ops.import_scene.gltf(filepath=str(src))
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"import failed: {exc!r}"
        Path(o["report"]).write_text(json.dumps(result, indent=2), encoding="utf-8")
        print("PROP_PROBE_FAILED", result["error"])
        return

    scene.frame_set(1)
    bpy.context.view_layer.update()
    skip = helper_names(scene)
    for name in skip:
        bpy.data.objects[name].hide_render = True
    # frame 1 as imported (an armature's first animation key may already move a part), then the rest pose the prop was built in
    pts_anim, tris_anim, _ = evaluated_world_points(scene, skip)
    for ob in scene.objects:
        if ob.type == "ARMATURE":
            ob.data.pose_position = "REST"
    bpy.context.view_layer.update()
    pts, tris, n_mesh = evaluated_world_points(scene, skip)
    if pts_anim:
        a_lo, a_hi = bounds(pts_anim)
        result["dimensions_m_frame1_animated"] = [round(c, 4) for c in (a_hi - a_lo)]
    result["helper_objects_excluded"] = sorted(skip)
    if not pts:
        result["error"] = "import made no mesh geometry"
        Path(o["report"]).write_text(json.dumps(result, indent=2), encoding="utf-8")
        print("PROP_PROBE_FAILED", result["error"])
        return
    lo, hi = bounds(pts)
    dims = hi - lo
    mats, resolved = material_report()
    n_obj = len(scene.objects)
    n_arm = sum(1 for ob in scene.objects if ob.type == "ARMATURE")
    n_actions = len(bpy.data.actions)
    result.update({
        "dimensions_m": [round(dims.x, 4), round(dims.y, 4), round(dims.z, 4)],
        "bounds_min_m": [round(c, 4) for c in lo],
        "bounds_max_m": [round(c, 4) for c in hi],
        "triangles": tris,
        "vertices": len(pts),
        "pose": "rest pose (armatures set to REST; the first animation frame can move parts, see dimensions_m_frame1_animated)",
        "mesh_objects": n_mesh,
        "objects": n_obj,
        "armatures": n_arm,
        "actions": n_actions,
        "action_names": [a.name for a in bpy.data.actions],
        "materials": mats,
        "textures_resolved": resolved,
    })

    # --- preview --------------------------------------------------------------------------
    centre = (lo + hi) / 2
    corners = [Vector((x, y, z)) for x in (lo.x, hi.x) for y in (lo.y, hi.y) for z in (lo.z, hi.z)]
    radius = max((hi - lo).length / 2, 0.05)

    r = scene.render
    r.resolution_x, r.resolution_y, r.resolution_percentage = 640, 360, 100
    r.image_settings.file_format = "PNG"
    r.film_transparent = False

    cam_data = bpy.data.cameras.new("probe_cam")
    cam_data.lens = LENS_MM
    cam_data.sensor_width = SENSOR_W
    cam_data.sensor_fit = "HORIZONTAL"
    cam = bpy.data.objects.new("probe_cam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    az, el = math.radians(o["azimuth"]), math.radians(o["elevation"])
    direction = Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el)))   # azimuth 0 = from -Y

    def place(dist):
        cam.location = centre + direction * dist
        cam.rotation_euler = (centre - cam.location).to_track_quat("-Z", "Y").to_euler()
        bpy.context.view_layer.update()

    def fits(dist, margin=0.86):
        place(dist)
        for c in corners:
            v = world_to_camera_view(scene, cam, c)
            if abs(v.x - 0.5) > margin / 2 or abs(v.y - 0.5) > margin / 2 or v.z <= 0:
                return False
        return True

    lo_d, hi_d = radius * 0.5, radius * 80
    for _ in range(40):
        mid = (lo_d + hi_d) / 2
        if fits(mid):
            hi_d = mid
        else:
            lo_d = mid
    dist = hi_d
    place(dist)
    # centre the projected corner box in the frame by nudging the aim point
    xs, ys = [], []
    for c in corners:
        v = world_to_camera_view(scene, cam, c)
        xs.append(v.x)
        ys.append(v.y)
    result["preview_fill"] = {"x": round(max(xs) - min(xs), 3), "y": round(max(ys) - min(ys), 3),
                              "centre_x": round((max(xs) + min(xs)) / 2, 3), "centre_y": round((max(ys) + min(ys)) / 2, 3)}

    # floor under the prop
    floor_size = max(radius * 6, 2.0)
    fm = bpy.data.meshes.new("probe_floor")
    fm.from_pydata([(-floor_size, -floor_size, 0), (floor_size, -floor_size, 0), (floor_size, floor_size, 0), (-floor_size, floor_size, 0)],
                   [], [(0, 1, 2, 3)])
    floor = bpy.data.objects.new("probe_floor", fm)
    scene.collection.objects.link(floor)
    floor.location = (centre.x, centre.y, lo.z - 0.002)
    fmat = bpy.data.materials.new("probe_floor_mat")
    fmat.use_nodes = True
    fb = next(n for n in fmat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    fb.inputs["Base Color"].default_value = (0.42, 0.43, 0.45, 1.0)
    fb.inputs["Roughness"].default_value = 0.95
    fm.materials.append(fmat)

    world = bpy.data.worlds.new("probe_world")
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (0.30, 0.31, 0.33, 1.0)
    bg.inputs["Strength"].default_value = 0.6
    scene.world = world

    light_d = max(radius * 3.0, 1.0)
    rig = {}
    for name, spec in (("key", KEY), ("fill", FILL), ("rim", RIM)):
        _, w = add_area(scene, "probe_" + name, cam, centre, light_d, spec)
        rig[name] = w
    result["light_rig"] = {"distance_m": round(light_d, 3), "watts": rig, "method": "cinematic-three-point azimuth/elevation/relative from CONTRACT-ADDENDUM, watts = 14 * d^2 * relative"}

    try:
        scene.view_settings.view_transform = "Standard"
    except TypeError:
        pass
    used = None
    for engine in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try:
            r.engine = engine
        except TypeError:
            continue
        try:
            scene.eevee.taa_render_samples = 32
        except (AttributeError, TypeError):
            pass
        used = engine
        break
    result["engine"] = used

    prev = Path(o["preview"])
    target = prev.resolve() if o["scratch"] else saveguard.prepare_write(prev)
    if o["scratch"]:
        target.parent.mkdir(parents=True, exist_ok=True)
    r.filepath = str(target)
    try:
        bpy.ops.render.render(write_still=True)
    except RuntimeError as exc:
        result["error"] = f"render failed: {exc!r}"
    result["preview"] = str(target) if target.exists() else None
    result["preview_bytes"] = target.stat().st_size if target.exists() else 0
    result["camera"] = {"lens_mm": LENS_MM, "azimuth_deg": o["azimuth"], "elevation_deg": o["elevation"], "distance_m": round(dist, 3)}
    result["ok"] = result["preview"] is not None and "error" not in result
    Path(o["report"]).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("PROP_PROBE_OK" if result["ok"] else "PROP_PROBE_FAILED", json.dumps({k: result.get(k) for k in ("slug", "dimensions_m", "triangles", "textures_resolved")}))


main()
