"""Start here for anything the studio has no tool for yet: copy this file, change `build`, run it headless.

    copy bfs\\blender\\custom_template.py projects\\<CODE>\\scripts\\<what>_v001.py
    python -m bfs blender run projects\\<CODE>\\scripts\\<what>_v001.py -- --out projects\\<CODE>\\<what>_v001.blend
           [--open <file.blend or main:minecraft>] [--preview renders\\_checks\\<what>_v001.png]

Rules the studio keeps, already done for you here: headless only (never the open Blender), outputs only under
projects\\ or library\\ and never over a file, pictures only under renders\\, nothing downloaded or uploaded.
The helpers below cover meshes, materials, bones, keys, camera, light and a preview render; the rest of bpy is yours.
"""

import math
import sys
from pathlib import Path

REPO = next(p for p in Path(__file__).resolve().parents if (p / "bfs").is_dir() and (p / "stage").is_dir())
for _p in (str(REPO), str(REPO / "bfs" / "blender")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bmesh  # noqa: E402
import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

from bfs import models, paths, saveguard  # noqa: E402


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"out": None, "open": None, "preview": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not opts["out"]:
        raise SystemExit("--out is required")
    return opts


# ---- helpers ------------------------------------------------------------------------------------------------------

def material(name, rgb, rough=0.7, metal=0.0, glow=0.0):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*rgb, 1.0)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    if glow:
        bsdf.inputs["Emission Color"].default_value = (*rgb, 1.0)
        bsdf.inputs["Emission Strength"].default_value = glow
    return mat


def obj(name, bm_or_verts, faces=None, mat=None, at=(0, 0, 0)):
    """A mesh object from a bmesh, or from vertex and face lists."""
    mesh = bpy.data.meshes.new(name)
    if isinstance(bm_or_verts, bmesh.types.BMesh):
        bm_or_verts.to_mesh(mesh)
        bm_or_verts.free()
    else:
        mesh.from_pydata(bm_or_verts, [], faces or [])
    ob = bpy.data.objects.new(name, mesh)
    ob.location = at
    bpy.context.scene.collection.objects.link(ob)
    if mat:
        mesh.materials.append(mat)
    return ob


def box(name, size, at, mat=None):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Diagonal((*size, 1.0)))
    return obj(name, bm, mat=mat, at=at)


def ball(name, radius, at, mat=None):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=20, radius=radius)
    ob = obj(name, bm, mat=mat, at=at)
    for p in ob.data.polygons:
        p.use_smooth = True
    return ob


def rod(name, p0, p1, r0, r1=None, mat=None, sides=24):
    p0, p1 = Vector(p0), Vector(p1)
    turn = Vector((0, 0, 1)).rotation_difference((p1 - p0).normalized()).to_matrix().to_4x4()
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=sides, radius1=r0, radius2=r0 if r1 is None else r1,
                          depth=(p1 - p0).length, matrix=Matrix.Translation((p0 + p1) / 2) @ turn)
    return obj(name, bm, mat=mat)


def key(ob, frame, location=None, rotation_deg=None, scale=None):
    if location is not None:
        ob.location = location
        ob.keyframe_insert("location", frame=frame)
    if rotation_deg is not None:
        ob.rotation_euler = [math.radians(v) for v in rotation_deg]
        ob.keyframe_insert("rotation_euler", frame=frame)
    if scale is not None:
        ob.scale = scale
        ob.keyframe_insert("scale", frame=frame)


def preview(path, size=(640, 360), frame=1):
    """A three-quarter picture of everything, framed by its bounds."""
    target = Path(path).resolve()
    if (paths.repo_root() / "renders").resolve() not in target.parents or target.exists():
        raise SystemExit("--preview is a new .png under renders\\")
    scene = bpy.context.scene
    scene.frame_set(frame)
    meshes = [o for o in scene.objects if o.type == "MESH" and not o.hide_render]
    corners = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box] or [Vector((0, 0, 0)), Vector((1, 1, 1))]
    low = Vector([min(c[i] for c in corners) for i in range(3)])
    high = Vector([max(c[i] for c in corners) for i in range(3)])
    centre, reach = (low + high) / 2, max((high - low).length, 0.5)
    cam = bpy.data.objects.new("preview_cam", bpy.data.cameras.new("preview_cam"))
    cam.data.lens = 55
    narrow = math.atan(18.0 / cam.data.lens * min(size) / max(size))          # half the narrower field of view
    cam.location = centre + Vector((0.6, -1.0, 0.35)).normalized() * (reach / 2.0 / math.tan(narrow) * 1.1)
    cam.rotation_euler = (centre - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    scene.camera = cam
    sun = bpy.data.objects.new("preview_sun", bpy.data.lights.new("preview_sun", "SUN"))
    sun.data.energy, sun.rotation_euler = 3.0, (math.radians(45), 0.0, math.radians(30))
    scene.collection.objects.link(sun)
    world = bpy.data.worlds.new("preview_world")
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (0.6, 0.66, 0.75, 1.0)
    scene.world = world
    engines = [i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    scene.render.engine = next(i for i in engines if "EEVEE" in i)
    scene.render.resolution_x, scene.render.resolution_y = size
    target.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(target)
    bpy.ops.render.render(write_still=True)
    for extra in (cam, sun):
        bpy.data.objects.remove(extra, do_unlink=True)


# ---- change this ----------------------------------------------------------------------------------------------------

def build():
    """Make the thing. The example: a small rocket on a pad that lifts off over two seconds."""
    white, red, dark = material("white", (0.75, 0.75, 0.72)), material("red", (0.5, 0.03, 0.02)), material(
        "dark", (0.03, 0.03, 0.04))
    flame = material("flame", (1.0, 0.45, 0.05), glow=4.0)
    parts = [rod("body", (0, 0, 0.4), (0, 0, 1.4), 0.22, mat=white), rod("nose", (0, 0, 1.4), (0, 0, 1.85), 0.22, 0.0, red),
             ball("window", 0.09, (0, -0.2, 1.08), dark), rod("fire", (0, 0, 0.4), (0, 0, 0.0), 0.16, 0.0, flame)]
    parts += [box(f"fin{n}", (0.06, 0.28, 0.34), (0.26 * math.cos(a), 0.26 * math.sin(a), 0.5), red)
              for n, a in enumerate((0.0, 2.09, 4.19))]
    for n in (0, 1, 2):
        parts[-3 + n].rotation_euler.z = (0.0, 2.09, 4.19)[n] - math.pi / 2
    box("pad", (1.6, 1.6, 0.1), (0, 0, -0.05), dark)
    lift = bpy.data.objects.new("rocket", None)
    bpy.context.scene.collection.objects.link(lift)
    for part in parts:
        part.parent = lift
    key(lift, 1, location=(0, 0, 0))
    key(lift, 24, location=(0, 0, 0.05))
    key(lift, 48, location=(0, 0, 1.6))
    bpy.context.scene.frame_start, bpy.context.scene.frame_end = 1, 48


def main():
    opts = parse_args()
    out = Path(opts["out"])
    saveguard.check_write_path(out)
    if opts["open"]:
        bpy.ops.wm.open_mainfile(filepath=models.resolve(opts["open"]))
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
    build()
    saved = saveguard.safe_save_as(out)
    if opts["preview"]:
        preview(opts["preview"], frame=bpy.context.scene.frame_end)
    print("BFS_CUSTOM_OK", saved)


if __name__ == "__main__":
    main()
