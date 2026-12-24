"""Build a Blender set piece from one schematic: one unit cube per non-air block, merged per block name.

blender -b --factory-startup --python build_schematic_setpiece.py -- --schematic <file> --id SCH-0001 --slug <slug> --report <json>

The schematic is read in place by the pure-Python reader in bfs/schematic (Blender's own Python runs it; no package).
1 block = 1 m. Minecraft (x east, y up, z south) maps to Blender (X = x, Y = -z, Z = y). The build is centred on the origin
in X and Y and sits on Z = 0.

Outputs (through bfs.saveguard: library only, never over an existing file; the version number is the first free one):
    library/schematics/<id>_<slug>_v###.blend        the build and its materials only
    library/schematics/previews/<id>_<slug>_v###.png 640 x 360, Eevee, three area lights, a floor (added AFTER the save,
                                                      so the .blend holds no camera, lights or floor)
The report JSON is written to --report (a scratch path is fine; it is not a library file).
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

from bfs import paths, saveguard  # noqa: E402
from bfs.schematic import read_any  # noqa: E402

# Flat colours (sRGB 0..1) for the common names. Matching is by keyword on the block name; everything else is "default".
COLOURS = {
    "stone": (0.50, 0.50, 0.52),
    "planks": (0.66, 0.50, 0.30),
    "log": (0.36, 0.25, 0.13),
    "glass": (0.62, 0.82, 0.90),
    "grass": (0.33, 0.58, 0.24),
    "dirt": (0.45, 0.32, 0.20),
    "default": (0.62, 0.40, 0.62),
}
WOODS = ("oak", "spruce", "birch", "jungle", "acacia", "dark_oak", "mangrove", "cherry", "bamboo", "crimson", "warped", "pale_oak")
STONES = ("stone", "cobble", "andesite", "diorite", "granite", "deepslate", "brick", "blackstone", "basalt", "tuff", "calcite")

LENS_MM = 50.0
SENSOR_W = 36.0


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    o = {"schematic": None, "id": None, "slug": None, "report": None, "azimuth": "35", "elevation": "24"}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--schematic", "--id", "--slug", "--report", "--azimuth", "--elevation"):
            i += 1
            o[a[2:]] = argv[i]
        else:
            raise SystemExit(f"unknown argument {a}")
        i += 1
    for k in ("schematic", "id", "slug", "report"):
        if not o[k]:
            raise SystemExit(f"--{k} is required")
    o["azimuth"], o["elevation"] = float(o["azimuth"]), float(o["elevation"])
    return o


def colour_key(name: str) -> str:
    n = name.split(":", 1)[-1]
    if "glass" in n:
        return "glass"
    if n.endswith("_log") or n.endswith("_wood") or n.endswith("_stem") or n.endswith("_hyphae"):
        return "log"
    if n == "planks" or any(n.startswith(w + "_") for w in WOODS):
        return "planks"
    if "grass" in n or "moss" in n or "leaves" in n:
        return "grass"
    if any(w in n for w in ("dirt", "farmland", "podzol", "mud", "mycelium", "coarse")):
        return "dirt"
    if any(w in n for w in STONES):
        return "stone"
    return "default"


def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def make_material(key: str, label: str):
    mat = bpy.data.materials.new(f"SCH_{label}")
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    r, g, b = (srgb_to_linear(c) for c in COLOURS[key])
    bsdf.inputs["Base Color"].default_value = (r, g, b, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.9
    mat.diffuse_color = (r, g, b, 1.0)
    return mat


# six faces as corner indices into a cube whose corner i has bits x=i&1, y=(i>>1)&1, z=(i>>2)&1; winding fixed to outward below
FACES = ((0, 2, 6, 4), (1, 5, 7, 3), (0, 4, 5, 1), (2, 3, 7, 6), (0, 1, 3, 2), (4, 6, 7, 5))
OUTWARD = ((-1, 0, 0), (1, 0, 0), (0, -1, 0), (0, 1, 0), (0, 0, -1), (0, 0, 1))


def outward_faces():
    corners = [Vector((i & 1, (i >> 1) & 1, (i >> 2) & 1)) for i in range(8)]
    out = []
    for f, n in zip(FACES, OUTWARD):
        a, b, c = corners[f[0]], corners[f[1]], corners[f[2]]
        normal = (b - a).cross(c - a)
        out.append(tuple(f) if normal.dot(Vector(n)) > 0 else tuple(reversed(f)))
    return out


def cube_mesh(name: str, cells):
    """cells: list of (X, Y, Z) integer min corners in Blender axes. One 8-vertex cube per cell, 6 quads."""
    faces = outward_faces()
    verts, polys = [], []
    for (x, y, z) in cells:
        base = len(verts)
        for i in range(8):
            verts.append((x + (i & 1), y + ((i >> 1) & 1), z + ((i >> 2) & 1)))
        for f in faces:
            polys.append(tuple(base + k for k in f))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], polys)
    me.update()
    me.validate()
    for p in me.polygons:
        p.use_smooth = False
    return me


def add_area(scene, name, cam_obj, centre, d, az_deg, el_deg, size_k, rel):
    az, el = math.radians(az_deg), math.radians(el_deg)
    to_cam = cam_obj.location - centre
    ang = math.atan2(to_cam.y, to_cam.x) + az
    pos = centre + Vector((math.cos(ang) * math.cos(el), math.sin(ang) * math.cos(el), math.sin(el))) * d
    data = bpy.data.lights.new(name, "AREA")
    data.shape = "SQUARE"
    data.size = max(0.05, d * size_k)
    data.energy = 14.0 * d * d * rel
    ob = bpy.data.objects.new(name, data)
    scene.collection.objects.link(ob)
    ob.location = pos
    ob.rotation_euler = (centre - pos).to_track_quat("-Z", "Y").to_euler()
    return round(data.energy, 1)


def next_free(directory: Path, stem: str, ext: str):
    n = 1
    while True:
        p = directory / f"{stem}_v{n:03d}{ext}"
        if not p.exists():
            return n, p
        n += 1


def main():
    o = parse_args()
    src = Path(o["schematic"])
    result, fmt = read_any(src)
    if len(result.regions) != 1:
        raise SystemExit(f"set piece builder handles one region; this file has {len(result.regions)}")
    region = result.regions[0]
    blocks = list(region.iter_blocks())
    if not blocks:
        raise SystemExit("no non-air blocks")
    xs = [b[0] for b in blocks]
    ys = [b[1] for b in blocks]
    zs = [b[2] for b in blocks]
    mn = (min(xs), min(ys), min(zs))
    mx = (max(xs), max(ys), max(zs))
    # centre in X and Y (Blender), base on Z = 0
    cx = (mn[0] + mx[0] + 1) / 2.0
    cz = (mn[2] + mx[2] + 1) / 2.0          # Minecraft z centre, becomes Blender -Y

    by_name = {}
    for x, y, z, name in blocks:
        # Blender cell min corner: X = x - cx, Y = -(z + 1) + cz  (cell spans Y from -(z+1)+cz to -z+cz), Z = y - min y
        by_name.setdefault(name, []).append((x - cx, -(z + 1) + cz, y - mn[1]))

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    coll = bpy.data.collections.new(f"{o['id']}_{o['slug']}")
    scene.collection.children.link(coll)

    mats = {}
    objects = []
    key_used = {}
    for name in sorted(by_name, key=lambda n: (-len(by_name[n]), n)):
        short = name.split(":", 1)[-1]
        key = colour_key(name)
        key_used[name] = key
        me = cube_mesh(f"{o['id']}_{short}", by_name[name])
        label = key
        if label not in mats:
            mats[label] = make_material(key, label)
        me.materials.append(mats[label])
        ob = bpy.data.objects.new(f"{o['id']}_{short}", me)
        coll.objects.link(ob)
        objects.append(ob)

    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    pts, tris = [], 0
    for ob in objects:
        ev = ob.evaluated_get(dg)
        me = ev.to_mesh()
        me.calc_loop_triangles()
        tris += len(me.loop_triangles)
        pts.extend(ob.matrix_world @ v.co for v in me.vertices)
        ev.to_mesh_clear()
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))

    scene["schematic_source"] = str(src)
    scene["schematic_format"] = fmt
    scene["schematic_blocks"] = len(blocks)
    scene["schematic_note"] = "1 cube = 1 block = 1 m; owner-supplied; origin not recorded; confirm before shipping"

    lib = paths.library_dir() / "schematics"
    ver, blend_path = next_free(lib, f"{o['id']}_{o['slug']}", ".blend")
    prev_path = lib / "previews" / f"{o['id']}_{o['slug']}_v{ver:03d}.png"
    saved = saveguard.safe_save_as(blend_path)

    rep = {
        "schema": "bs.setpiece-report.v1", "id": o["id"], "slug": o["slug"], "source": str(src), "format": fmt,
        "blocks": len(blocks), "block_names": len(by_name), "objects": len(objects), "materials": sorted(mats),
        "colour_key_by_name": key_used,
        "triangles": tris, "vertices": len(pts),
        "bbox_min_m": [round(c, 3) for c in lo], "bbox_max_m": [round(c, 3) for c in hi],
        "bbox_size_m": [round(c, 3) for c in (hi - lo)],
        "region_size_blocks": list(region.size), "blend": str(saved), "blender": bpy.app.version_string,
        "axes": "Blender X = Minecraft x, Y = -z (south is -Y), Z = y",
    }

    # ---- preview (added after the save; none of this is in the .blend) -------------------------------------
    centre = (lo + hi) / 2
    corners = [Vector((x, y, z)) for x in (lo.x, hi.x) for y in (lo.y, hi.y) for z in (lo.z, hi.z)]
    radius = max((hi - lo).length / 2, 0.5)
    r = scene.render
    r.resolution_x, r.resolution_y, r.resolution_percentage = 640, 360, 100
    r.image_settings.file_format = "PNG"
    cam_data = bpy.data.cameras.new("sch_cam")
    cam_data.lens, cam_data.sensor_width, cam_data.sensor_fit = LENS_MM, SENSOR_W, "HORIZONTAL"
    cam = bpy.data.objects.new("sch_cam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    az, el = math.radians(o["azimuth"]), math.radians(o["elevation"])
    direction = Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el)))

    def place(dist):
        cam.location = centre + direction * dist
        cam.rotation_euler = (centre - cam.location).to_track_quat("-Z", "Y").to_euler()
        bpy.context.view_layer.update()

    def fits(dist, margin=0.88):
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
    place(hi_d)

    floor_size = max(radius * 5, 4.0)
    fm = bpy.data.meshes.new("sch_floor")
    fm.from_pydata([(-floor_size, -floor_size, 0), (floor_size, -floor_size, 0), (floor_size, floor_size, 0), (-floor_size, floor_size, 0)], [], [(0, 1, 2, 3)])
    floor = bpy.data.objects.new("sch_floor", fm)
    scene.collection.objects.link(floor)
    floor.location = (centre.x, centre.y, lo.z - 0.003)
    fmat = bpy.data.materials.new("sch_floor_mat")
    fmat.use_nodes = True
    fb = next(n for n in fmat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    fb.inputs["Base Color"].default_value = (0.20, 0.21, 0.23, 1.0)
    fb.inputs["Roughness"].default_value = 0.95
    fm.materials.append(fmat)
    world = bpy.data.worlds.new("sch_world")
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (0.30, 0.31, 0.33, 1.0)
    bg.inputs["Strength"].default_value = 0.7
    scene.world = world

    d = max(radius * 2.6, 3.0)
    rep["light_watts"] = {"key": add_area(scene, "sch_key", cam, centre, d, 40, 35, 0.40, 1.0),
                          "fill": add_area(scene, "sch_fill", cam, centre, d, -50, 10, 0.57, 0.25),
                          "rim": add_area(scene, "sch_rim", cam, centre, d, 150, 25, 0.20, 0.60)}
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
    rep["engine"] = used
    target = saveguard.prepare_write(prev_path)
    r.filepath = str(target)
    try:
        bpy.ops.render.render(write_still=True)
    except RuntimeError as exc:
        rep["render_error"] = repr(exc)
    rep["preview"] = str(target) if target.exists() else None
    rep["preview_bytes"] = target.stat().st_size if target.exists() else 0
    rep["camera"] = {"lens_mm": LENS_MM, "azimuth_deg": o["azimuth"], "elevation_deg": o["elevation"], "distance_m": round(hi_d, 2)}
    Path(o["report"]).write_text(json.dumps(rep, indent=2), encoding="utf-8")
    print("SETPIECE_OK" if rep["preview"] else "SETPIECE_PREVIEW_FAILED", json.dumps({k: rep[k] for k in ("blocks", "triangles", "bbox_size_m", "blend", "preview")}))


main()
