"""Render a face-rig clip headless: a static close-up of the head, Eevee, PNG frames, plus a metadata file.

blender -b --factory-startup --python render_face_proof.py -- --blend <keyed.blend> --out <new folder>
        [--size 640x360] [--lens 85] [--fill 0.85] [--no-render --meta-name proof_meta_v002.json]

--no-render only recomputes the metadata for frames that are already in --out (written to --meta-name, never over an
existing file); the camera and eye boxes come out the same as in a render run.

Reads the keyed file (from apply_face.py) and never saves a .blend. It refuses an --out folder under the repo's
`library\\` or `projects\\`, and refuses a folder that already holds frames (no overwrite: use a new versioned folder).

Camera: static, in front of the face, 85 mm lens by default on the 36 mm wide sensor, placed so the head (0.45 m) fills
`--fill` of the frame height: d = head_height / (fill * 2 * tan(vfov / 2)), the distance rule of CONTRACT-ADDENDUM.
Light: two sun lamps (a key from the front-left and above, a weaker fill from the other side) and a flat grey world.
No head or camera motion: only the eyes and lids move, so any change in the eye region is the face rig.

Writes <out>/frame_0001.png ... and <out>/proof_meta.json: image size, the pixel box of each eye region (the closed-lid
footprint of the eye, so it holds the eye at any gaze and the lid at any closing), pixels per metre at the face plane,
and the pixel position of each eye's centre at rest.
"""

import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import bpy  # noqa: E402
from bpy_extras.object_utils import world_to_camera_view  # noqa: E402
from mathutils import Vector  # noqa: E402

import charlib as cl  # noqa: E402
from bfs import face, paths  # noqa: E402

SENSOR_WIDTH_MM = 36.0
FORBIDDEN_OUT = ("library", "projects")


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "out": None, "size": "640x360", "lens": 85.0, "fill": 0.85, "meta_name": "proof_meta.json",
            "no_render": False}
    names = {"--blend": "blend", "--out": "out", "--size": "size", "--lens": "lens", "--fill": "fill",
             "--meta-name": "meta_name"}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--no-render":
            opts["no_render"] = True
            i += 1
            continue
        if a not in names:
            raise SystemExit(f"unknown argument {a}")
        i += 1
        key = names[a]
        opts[key] = type(opts[key])(argv[i]) if isinstance(opts[key], float) else argv[i]
        i += 1
    if not opts["blend"] or not opts["out"]:
        raise SystemExit("--blend and --out are required")
    w, _, h = opts["size"].partition("x")
    opts["w"], opts["h"] = int(w), int(h)
    return opts


def check_out_dir(out: Path, no_render=False, meta_name="proof_meta.json"):
    resolved = out.resolve()
    root = paths.repo_root().resolve()
    for name in FORBIDDEN_OUT:
        forbidden = (root / name).resolve()
        if resolved == forbidden or forbidden in resolved.parents:
            raise SystemExit(f"refusing to write renders under {forbidden}")
    if (resolved / meta_name).exists():
        raise SystemExit(f"{resolved / meta_name} already exists; use a new name or a new versioned folder (never overwrite)")
    if not no_render and resolved.exists() and any(resolved.glob("frame_*.png")):
        raise SystemExit(f"{resolved} already holds frames; use a new versioned folder (never overwrite)")
    if no_render and not any(resolved.glob("frame_*.png")):
        raise SystemExit(f"--no-render needs the frames to be in {resolved}")


def pick_eevee(scene):
    items = [i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    eevee = [i for i in items if "EEVEE" in i]
    if not eevee:
        raise SystemExit(f"no EEVEE engine in this Blender, engines are {items}")
    scene.render.engine = eevee[0]
    return eevee[0]


def main():
    opts = parse_args()
    out = Path(opts["out"])
    check_out_dir(out, opts["no_render"], opts["meta_name"])
    out.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.open_mainfile(filepath=str(opts["blend"]))
    scene = bpy.context.scene
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    mesh = next(o for o in bpy.data.objects if o.type == "MESH" and o.parent == arm)
    start, end = scene.frame_start, scene.frame_end

    # rest-pose geometry of the head and the eyes, for the camera and for the eye-region boxes
    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    rest = cl.eval_positions(mesh, start)
    arm.data.pose_position = "POSE"
    bpy.context.view_layer.update()
    names = {i: g.name for i, g in enumerate(mesh.vertex_groups)}
    owner = {}
    for v in mesh.data.vertices:
        if v.groups:
            owner[v.index] = names[max(v.groups, key=lambda g: g.weight).group]
    head_idx = [i for i, n in owner.items() if n == "head"]
    hz0, hz1 = min(rest[i].z for i in head_idx), max(rest[i].z for i in head_idx)
    head_h = hz1 - hz0
    cz = (hz0 + hz1) / 2.0
    y_face = float(arm.get("bfs_face_plane_y_m", -0.225))

    # camera
    r = scene.render
    r.resolution_x, r.resolution_y, r.resolution_percentage = opts["w"], opts["h"], 100
    cam_data = bpy.data.cameras.new("face_cam")
    cam_data.lens = opts["lens"]
    cam_data.sensor_width = SENSOR_WIDTH_MM
    cam_data.sensor_fit = "HORIZONTAL"
    sensor_h = SENSOR_WIDTH_MM * opts["h"] / opts["w"]
    vfov = 2.0 * math.atan(sensor_h / 2.0 / opts["lens"])
    dist = head_h / (opts["fill"] * 2.0 * math.tan(vfov / 2.0))
    cam = bpy.data.objects.new("face_cam", cam_data)
    scene.collection.objects.link(cam)
    cam.location = Vector((0.0, y_face - dist, cz))
    cam.rotation_euler = (math.radians(90.0), 0.0, 0.0)          # looks along +Y, level
    scene.camera = cam
    bpy.context.view_layer.update()      # a new object's world matrix is only valid after this (needed to project points)

    # light and world
    for name, energy, rot in (("face_key", 3.2, (55.0, 0.0, 25.0)), ("face_fill", 1.1, (62.0, 0.0, -40.0))):
        ld = bpy.data.lights.new(name, "SUN")
        ld.energy = energy
        ld.angle = math.radians(12.0)
        lo = bpy.data.objects.new(name, ld)
        lo.rotation_euler = tuple(math.radians(a) for a in rot)
        scene.collection.objects.link(lo)
    world = bpy.data.worlds.new("face_world")
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (0.42, 0.45, 0.5, 1.0)
    bg.inputs["Strength"].default_value = 0.8
    scene.world = world

    engine = pick_eevee(scene)
    try:
        scene.eevee.taa_render_samples = 32
    except (AttributeError, TypeError):
        pass
    try:
        scene.view_settings.view_transform = "Standard"
    except TypeError:
        pass
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.film_transparent = False

    # eye-region boxes (pixels): the closed-lid footprint of each eye, at the front plane of the eye block
    def project(p):
        c = world_to_camera_view(scene, cam, Vector(p))
        return (c.x * opts["w"], (1.0 - c.y) * opts["h"])

    regions, centres = {}, {}
    y_front = y_face - face.EYE_PROUD_M
    for s in ("L", "R"):
        idx = [i for i, n in owner.items() if n == f"eye_{s}"]
        x0, x1 = min(rest[i].x for i in idx), max(rest[i].x for i in idx)
        z0, z1 = min(rest[i].z for i in idx), max(rest[i].z for i in idx)
        bx0, bx1 = x0 - face.LID_SIDE_M, x1 + face.LID_SIDE_M
        bz0, bz1 = z0 - face.LID_OVER_BOTTOM_M, z1 + face.LID_REST_GAP_M + face.LID_THIN_H_M
        corners = [project((bx, y_front, bz)) for bx in (bx0, bx1) for bz in (bz0, bz1)]
        px = [c[0] for c in corners]
        py = [c[1] for c in corners]
        regions[s] = {"x0": int(math.floor(min(px))), "x1": int(math.ceil(max(px))),
                      "y0": int(math.floor(min(py))), "y1": int(math.ceil(max(py)))}
        centres[s] = project(((x0 + x1) / 2.0, y_front, (z0 + z1) / 2.0))
    ax = project((0.0, y_front, cz))
    bx = project((0.1, y_front, cz))
    px_per_m = abs(bx[0] - ax[0]) / 0.1

    scene.frame_start, scene.frame_end = start, end
    if not opts["no_render"]:
        r.filepath = str(out / "frame_####")
        bpy.ops.render.render(animation=True)

    frames = sorted(p.name for p in out.glob("frame_*.png"))
    meta = {
        "schema": "bfs.face-proof-meta.v1", "blend": str(opts["blend"]), "engine": engine,
        "size": [opts["w"], opts["h"]], "lens_mm": opts["lens"], "sensor_width_mm": SENSOR_WIDTH_MM,
        "head_height_m": round(head_h, 4), "fill": opts["fill"], "camera_distance_m": round(dist, 4),
        "camera_location_m": [round(c, 4) for c in cam.location], "fps": scene.render.fps / scene.render.fps_base,
        "frame_start": start, "frame_end": end, "frames_written": len(frames),
        "eye_regions_px": regions, "eye_centres_px": {k: [round(v[0], 2), round(v[1], 2)] for k, v in centres.items()},
        "px_per_m_at_face": round(px_per_m, 2),
        "note": "static camera and light, no head motion; only eye and lid bones and the mouth_open key are animated",
    }
    (out / opts["meta_name"]).write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print("BFS_FACE_PROOF_OK", json.dumps({k: meta[k] for k in ("frames_written", "engine", "eye_regions_px", "px_per_m_at_face")}))


main()
