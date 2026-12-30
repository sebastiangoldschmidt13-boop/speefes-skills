"""Build simple hand props and set pieces into library\\props, headless. All made here; nothing downloaded.

blender -b --factory-startup --python build_prop.py -- --kind <kind|all> [--sheet renders\\_checks\\...\\props.png]
        [--report <json>]

Each prop is one object with flat-colour materials, standing on its origin, with its grip point (`bfs_grip`, local
metres) and the way its own up axis points when held (`bfs_hold_dir`, world direction on a resting character).
animate.py puts them in a hand; a shot can also place them as scenery.
"""

import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bmesh  # noqa: E402
import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

from bfs import naming, paths, saveguard  # noqa: E402

COLOURS = {"steel": (0.55, 0.58, 0.62), "dark": (0.03, 0.03, 0.035), "wood": (0.17, 0.075, 0.025),
           "gold": (0.75, 0.47, 0.05), "red": (0.4, 0.015, 0.01), "blue": (0.02, 0.1, 0.4), "white": (0.8, 0.79, 0.74),
           "paper": (0.72, 0.65, 0.48), "glow": (1.0, 0.55, 0.12), "glass": (0.1, 0.5, 0.8)}
GLOWING = ("glow", "glass")


def box(c, sx, sy, sz, colour):
    return ("box", c, (sx, sy, sz), colour)


def rod(p0, p1, r0, r1, colour, sides=16):
    return ("rod", p0, p1, r0, r1, colour, sides)


def ball(c, radius, colour):
    return ("ball", c, radius, colour)


# kind: (grip, hold direction, pieces)
PROPS = {
    "sword": ((0, 0, 0.1), (0, -0.85, 0.52), [
        ball((0, 0, 0.02), 0.025, "gold"), rod((0, 0, 0.03), (0, 0, 0.19), 0.017, 0.017, "wood"),
        box((0, 0, 0.2), 0.2, 0.035, 0.028, "gold"), box((0, 0, 0.55), 0.058, 0.012, 0.68, "steel"),
        rod((0, 0, 0.89), (0, 0, 0.98), 0.029, 0.001, "steel", 4)]),
    "block-sword": ((0, 0, 0.12), (0, -0.85, 0.52), [
        box((0, 0, 0.03), 0.07, 0.055, 0.06, "gold"), box((0, 0, 0.14), 0.046, 0.038, 0.18, "dark"),
        box((0, 0, 0.26), 0.3, 0.062, 0.06, "gold"), box((-0.125, 0, 0.305), 0.05, 0.062, 0.05, "gold"),
        box((0.125, 0, 0.305), 0.05, 0.062, 0.05, "gold"), box((0, 0, 0.26), 0.05, 0.08, 0.05, "glass"),
        box((0, 0, 0.6), 0.12, 0.034, 0.62, "steel"), box((-0.056, 0, 0.6), 0.024, 0.04, 0.62, "white"),
        box((0.008, 0, 0.56), 0.022, 0.04, 0.5, "blue"), box((-0.008, 0, 0.945), 0.08, 0.034, 0.07, "steel"),
        box((-0.026, 0, 1.005), 0.044, 0.034, 0.05, "white")]),
    "staff": ((0, 0, 0.8), (0, -0.08, 1.0), [
        rod((0, 0, 0), (0, 0, 1.38), 0.018, 0.022, "wood"), ball((0, 0, 1.46), 0.07, "glass"),
        rod((0, 0, 1.36), (0, 0, 1.42), 0.032, 0.045, "gold")]),
    "torch": ((0, 0, 0.12), (0, -0.4, 0.92), [
        rod((0, 0, 0), (0, 0, 0.34), 0.016, 0.022, "wood"), rod((0, 0, 0.32), (0, 0, 0.39), 0.03, 0.038, "dark"),
        ball((0, 0, 0.42), 0.04, "glow"), rod((0, 0, 0.43), (0, 0, 0.52), 0.028, 0.001, "glow")]),
    "lantern": ((0, 0, 0.3), (0, 0, 1.0), [
        box((0, 0, 0.015), 0.14, 0.14, 0.03, "dark"), box((0, 0, 0.1), 0.09, 0.09, 0.14, "glow"),
        *[box((x, y, 0.1), 0.014, 0.014, 0.15, "dark") for x in (-0.055, 0.055) for y in (-0.055, 0.055)],
        box((0, 0, 0.19), 0.14, 0.14, 0.03, "dark"), rod((-0.04, 0, 0.2), (0, 0, 0.3), 0.006, 0.006, "dark"),
        rod((0, 0, 0.3), (0.04, 0, 0.2), 0.006, 0.006, "dark")]),
    "cup": ((0.055, 0, 0.05), (0, 0, 1.0), [
        rod((0, 0, 0), (0, 0, 0.1), 0.036, 0.043, "white"), rod((0, 0, 0.098), (0, 0, 0.102), 0.034, 0.034, "wood"),
        box((0.058, 0, 0.075), 0.036, 0.012, 0.012, "white"), box((0.072, 0, 0.052), 0.012, 0.012, 0.058, "white"),
        box((0.055, 0, 0.028), 0.036, 0.012, 0.012, "white")]),
    "book": ((0, 0, 0.03), (0, -0.55, 0.84), [
        box((0, 0, 0.11), 0.16, 0.04, 0.22, "red"), box((0.008, 0, 0.11), 0.152, 0.03, 0.208, "paper"),
        box((-0.075, 0, 0.11), 0.016, 0.044, 0.224, "red"), box((0, -0.022, 0.15), 0.08, 0.004, 0.02, "gold")]),
    "phone": ((0, 0, 0.03), (0, -0.3, 0.95), [
        box((0, 0, 0.075), 0.072, 0.01, 0.15, "dark"), box((0, 0.006, 0.075), 0.064, 0.002, 0.138, "glass")]),
    "ball": ((0, 0, 0.02), (0, 0, 1.0), [ball((0, 0, 0.11), 0.11, "red"), rod((0, 0, 0.1), (0, 0, 0.12), 0.112, 0.112, "white", 32)]),
    "shield": ((0, 0.03, 0.28), (0, 0, 1.0), [
        rod((0, 0, 0.28), (0, -0.03, 0.28), 0.28, 0.27, "blue", 32), rod((0, -0.03, 0.28), (0, -0.05, 0.28), 0.1, 0.07, "gold", 24),
        box((0, 0.035, 0.28), 0.03, 0.05, 0.14, "wood")]),
    "chair": ((0, 0.19, 0.9), (0, 0, 1.0), [
        box((0, 0, 0.44), 0.46, 0.44, 0.05, "wood"),
        *[box((x, y, 0.21), 0.045, 0.045, 0.42, "wood") for x in (-0.2, 0.2) for y in (-0.19, 0.19)],
        *[box((x, 0.2, 0.7), 0.045, 0.04, 0.5, "wood") for x in (-0.2, 0.2)], box((0, 0.2, 0.86), 0.42, 0.03, 0.14, "wood")]),
    "table": ((0, 0, 0.75), (0, 0, 1.0), [
        box((0, 0, 0.73), 1.1, 0.68, 0.05, "wood"),
        *[box((x, y, 0.355), 0.06, 0.06, 0.71, "wood") for x in (-0.49, 0.49) for y in (-0.28, 0.28)]]),
    "crate": ((0, 0, 0.5), (0, 0, 1.0), [
        box((0, 0, 0.25), 0.46, 0.46, 0.46, "wood"),
        *[box((x, y, 0.25), 0.06, 0.06, 0.5, "dark") for x in (-0.22, 0.22) for y in (-0.22, 0.22)],
        *[box((0, y, z), 0.5, 0.06, 0.05, "dark") for y in (-0.22, 0.22) for z in (0.025, 0.475)]]),
}


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"kind": None, "sheet": None, "report": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if opts["kind"] != "all" and opts["kind"] not in PROPS:
        raise SystemExit(f"--kind is all or one of {', '.join(PROPS)}")
    return opts


def material(name):
    mat = bpy.data.materials.get(f"prop_{name}")
    if mat:
        return mat
    rgba = (*COLOURS[name], 1.0)
    mat = bpy.data.materials.new(f"prop_{name}")
    mat.diffuse_color = rgba
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.35 if name in ("steel", "gold") else 0.75
    bsdf.inputs["Metallic"].default_value = 0.85 if name in ("steel", "gold") else 0.0
    if name in GLOWING:
        bsdf.inputs["Emission Color"].default_value = rgba
        bsdf.inputs["Emission Strength"].default_value = 2.0 if name == "glow" else 0.7
    return mat


def make(kind):
    grip, hold, pieces = PROPS[kind]
    bm = bmesh.new()
    names = []
    for piece in pieces:
        before = set(bm.faces)
        if piece[0] == "box":
            _, c, size, colour = piece
            bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation(c) @ Matrix.Diagonal((*size, 1.0)))
        elif piece[0] == "ball":
            _, c, radius, colour = piece
            bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=16, radius=radius, matrix=Matrix.Translation(c))
        else:
            _, p0, p1, r0, r1, colour, sides = piece
            p0, p1 = Vector(p0), Vector(p1)
            turn = Vector((0, 0, 1)).rotation_difference((p1 - p0).normalized()).to_matrix().to_4x4()
            bmesh.ops.create_cone(bm, cap_ends=True, segments=sides, radius1=r0, radius2=r1, depth=(p1 - p0).length,
                                  matrix=Matrix.Translation((p0 + p1) / 2) @ turn)
        if colour not in names:
            names.append(colour)
        for face in set(bm.faces) - before:
            face.material_index = names.index(colour)
            face.smooth = piece[0] == "ball"
    low = min(v.co.z for v in bm.verts)
    mesh = bpy.data.meshes.new(kind)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(kind, mesh)
    bpy.context.scene.collection.objects.link(obj)
    for name in names:
        mesh.materials.append(material(name))
    obj["bfs_prop"] = kind
    obj["bfs_grip"] = [float(v) for v in grip]
    obj["bfs_hold_dir"] = [float(v) for v in hold]
    obj["bfs_hold_off"] = 0.0 if kind in ("staff", "sword", "block-sword", "torch") else 0.02
    obj["bfs_licence"] = "self-made, procedural"
    return obj, low


def next_number(folder):
    taken = [int(m.group("number")) for p in folder.glob("OBJ-*.blend") if (m := naming.OBJECT_FILE_RE.match(p.name))
             if "number" in m.groupdict()]
    if not taken:
        taken = [int(p.name[4:7]) for p in folder.glob("OBJ-[0-9][0-9][0-9]_*")]
    return max(taken, default=0) + 1


def existing(folder, kind):
    return sorted(folder.glob(f"OBJ-???_{kind}_v*.blend"))


def sheet(files, picture):
    """One picture of every prop in a row, each at its own size."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    x = 0.0
    for path in files:
        with bpy.data.libraries.load(str(path), link=False) as (src, dst):
            dst.objects = list(src.objects)
        for ob in dst.objects:
            scene.collection.objects.link(ob)
            bpy.context.view_layer.update()
            xs = [(ob.matrix_world @ Vector(c)).x for c in ob.bound_box]
            ob.location.x = x - min(xs)
            x += max(xs) - min(xs) + 0.18
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.type, cam.data.ortho_scale = "ORTHO", x + 0.3
    cam.location = (x / 2 - 0.09 + 2.0, -6.0, 3.0)
    cam.rotation_euler = (Vector((x / 2 - 0.09, 0, 0.55)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    scene.camera = cam
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy, sun.rotation_euler = 3.0, (math.radians(45), 0, math.radians(30))
    scene.collection.objects.link(sun)
    world = bpy.data.worlds.new("w")
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (0.75, 0.78, 0.82, 1.0)
    scene.world = world
    items = [i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    scene.render.engine = next(i for i in items if "EEVEE" in i)
    scene.render.resolution_x, scene.render.resolution_y = 1600, 460
    picture = Path(picture).resolve()
    picture.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(picture)
    bpy.ops.render.render(write_still=True)


def main():
    opts = parse_args()
    folder = paths.library_dir() / "props"
    kinds = list(PROPS) if opts["kind"] == "all" else [opts["kind"]]
    if opts["sheet"]:
        picture = Path(opts["sheet"]).resolve()
        if (paths.repo_root() / "renders" / "_checks").resolve() not in picture.parents or picture.exists():
            raise SystemExit("--sheet is a new .png under renders\\_checks")
    made, files = [], []
    for kind in kinds:
        old = existing(folder, kind)
        if old and opts["kind"] == "all":
            files.append(old[-1])
            continue
        number = int(old[-1].name[4:7]) if old else next_number(folder)
        version = int(old[-1].stem.rsplit("_v", 1)[1]) + 1 if old else 1
        path = folder / f"OBJ-{number:03d}_{kind}_v{version:03d}.blend"
        saveguard.check_write_path(path)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        obj, low = make(kind)
        obj.data.calc_loop_triangles()
        size = [round(v, 4) for v in obj.dimensions]
        triangles = len(obj.data.loop_triangles)
        saveguard.safe_save_as(path)
        made.append({"kind": kind, "file": path.name, "size_m": size, "triangles": triangles, "lowest_m": round(low, 4)})
        files.append(path)
    if opts["sheet"]:
        sheet(files, opts["sheet"])
    if opts["report"]:
        saveguard.prepare_write(opts["report"]).write_text(json.dumps({"schema": "bfs.props.v1", "made": made}, indent=2),
                                                           encoding="utf-8")
    print("BFS_PROPS_OK", json.dumps([m["file"] for m in made]))


if __name__ == "__main__":
    main()
