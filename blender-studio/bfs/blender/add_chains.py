"""Add bone chains (fingers, toes, a tail) to ANY rig, with optional box geometry, headless.

blender -b --factory-startup --python add_chains.py -- --blend <file> --spec <data/chains id> --out <projects\\...blend>
        [--geometry yes|no] [--colour r,g,b] [--curl <deg>] [--report <json>]

For every parent in the spec that the rig has, the chains of bfs/chains.py are added as new bones (parents before
children, deforming). With --geometry yes each bone gets a box on the rig's main mesh, weighted fully to it; the box
takes the material most used by the parent bone's vertices, or a flat material of --colour (use it for a skinned
character: new boxes have no UVs, so an image material would show one pixel). With --curl the chains are keyed from
straight at frame 1 to a curl at frame 24 and back at 48, about world Y, to show that they bend. Nothing is removed;
saved through bfs.saveguard under projects only, never over a file.
"""

import json
import math
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bmesh  # noqa: E402
import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

import charlib as cl  # noqa: E402
from bfs import chains, models, paths, saveguard  # noqa: E402


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "spec": None, "out": None, "geometry": "yes", "colour": None, "curl": None, "report": None}
    names = {"--blend": "blend", "--spec": "spec", "--out": "out", "--geometry": "geometry", "--colour": "colour",
             "--curl": "curl", "--report": "report"}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a not in names or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {a}")
        opts[names[a]] = argv[i + 1]
        i += 2
    if not opts["blend"] or not opts["spec"] or not opts["out"]:
        raise SystemExit("--blend, --spec and --out are required")
    if opts["geometry"] not in ("yes", "no"):
        raise SystemExit("--geometry must be yes or no")
    return opts


def main_mesh(arm):
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and o.parent == arm and o.parent_type != "BONE"
              and not o.name.startswith("BFS_")]       # added eyes, hair and brows are not the body
    return max(meshes, key=lambda o: len(o.data.vertices)) if meshes else None


def parent_material(mesh, bone):
    """Material index most used by faces whose vertices belong to the bone's group (0 if none)."""
    group = mesh.vertex_groups.get(bone)
    if group is None:
        return 0
    owned = {v.index for v in mesh.data.vertices if any(g.group == group.index and g.weight > 0.5 for g in v.groups)}
    counts = Counter(p.material_index for p in mesh.data.polygons if all(i in owned for i in p.vertices))
    return counts.most_common(1)[0][0] if counts else 0


def flat_material(mesh, colour):
    mat = bpy.data.materials.new("chain_flat")
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*colour, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.8
    mesh.data.materials.append(mat)
    return len(mesh.data.materials) - 1


def add_boxes(mesh, arm, bones, material_for):
    """One box per new bone, in the mesh's own space, weighted 1.0 to that bone."""
    to_mesh = mesh.matrix_world.inverted() @ arm.matrix_world
    bm = bmesh.new()
    bm.from_mesh(mesh.data)
    layer = bm.verts.layers.deform.verify()
    for b in bones:
        group = mesh.vertex_groups.get(b["name"]) or mesh.vertex_groups.new(name=b["name"])
        head, tail = to_mesh @ Vector(b["head"]), to_mesh @ Vector(b["tail"])
        z = (tail - head).normalized()
        ref = Vector((0, 1, 0)) if abs(z.dot(Vector((0, 1, 0)))) < 0.9 else Vector((1, 0, 0))
        y = (ref - z * z.dot(ref)).normalized()
        rot = Matrix((y.cross(z), y, z)).transposed().to_4x4()
        m = Matrix.Translation((head + tail) / 2) @ rot @ Matrix.Diagonal((b["width_m"], b["width_m"],
                                                                           (tail - head).length, 1.0))
        made = bmesh.ops.create_cube(bm, size=1.0, matrix=m)
        for v in made["verts"]:
            v[layer][group.index] = 1.0
        for f in {f for v in made["verts"] for f in v.link_faces}:
            f.material_index = material_for[b["root_parent"]]
            f.smooth = False
    bm.to_mesh(mesh.data)
    bm.free()
    mesh.data.update()


def key_curl(arm, bones, degrees):
    """Keys: straight at 1, curled at 24, straight at 48, each segment turned about world Y by `degrees`."""
    if arm.animation_data is None:
        arm.animation_data_create()
    for b in bones:
        pb = arm.pose.bones[b["name"]]
        m3 = cl.rest3(pb)
        sign = -1.0 if b["name"].endswith(".R") else 1.0
        for frame, deg in ((1, 0.0), (24, sign * degrees), (48, 0.0)):
            rot = Matrix.Rotation(math.radians(deg), 3, Vector((0, 1, 0)))
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = (m3.inverted() @ rot @ m3).to_quaternion()
            pb.keyframe_insert("rotation_quaternion", frame=frame)
    bpy.context.scene.frame_start, bpy.context.scene.frame_end = 1, 48


def main():
    opts = parse_args()
    opts["blend"] = models.resolve(str(opts["blend"]), "acting")
    spec_path = REPO / "data" / "chains" / f"{opts['spec']}.json"
    if not spec_path.is_file():
        raise SystemExit(f"no chain spec {opts['spec']} in data\\chains")
    spec = chains.load_spec(spec_path)
    out = Path(opts["out"])
    if out.suffix.lower() != ".blend":
        raise SystemExit("--out must be a .blend")
    if paths.library_dir().resolve() in out.resolve().parents:
        raise SystemExit("refused: chains are added on a copy, never saved into library\\")
    saveguard.check_write_path(out)
    report_path = Path(opts["report"]) if opts["report"] else None
    if report_path:
        saveguard.check_write_path(report_path)

    bpy.ops.wm.open_mainfile(filepath=str(opts["blend"]))
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not arms:
        raise SystemExit("no armature in the file")
    arm = next((o for o in arms if o.get("bfs_character")), arms[0])
    present = [p for p in spec["parents"] if p in arm.data.bones]
    if not present:
        raise SystemExit(f"none of the parents {spec['parents']} are in {arm.name}")
    planned = []
    for parent in present:
        b = arm.data.bones[parent]
        world_head, world_tail = list(arm.matrix_world @ b.head_local), list(arm.matrix_world @ b.tail_local)
        for item in chains.plan(spec, parent, world_head, world_tail):
            item["root_parent"] = parent
            planned.append(item)
    clash = [p["name"] for p in planned if p["name"] in arm.data.bones]
    if clash:
        raise SystemExit(f"these bones already exist (nothing was changed): {', '.join(clash[:6])}")

    bpy.context.view_layer.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    inverse = arm.matrix_world.inverted()
    for item in planned:
        eb = arm.data.edit_bones.new(item["name"])
        eb.head, eb.tail = inverse @ Vector(item["head"]), inverse @ Vector(item["tail"])
        eb.parent = arm.data.edit_bones[item["parent"]]
        eb.use_deform = True
    bpy.ops.object.mode_set(mode="OBJECT")

    mesh = main_mesh(arm)
    boxes = 0
    if opts["geometry"] == "yes":
        if mesh is None:
            raise SystemExit("--geometry yes needs a mesh parented to the armature")
        if opts["colour"]:
            index = flat_material(mesh, tuple(float(c) for c in opts["colour"].split(",")))
            material_for = {p: index for p in present}
        else:
            material_for = {p: parent_material(mesh, p) for p in present}
        add_boxes(mesh, arm, planned, material_for)
        boxes = len(planned)
    if opts["curl"] is not None:
        key_curl(arm, planned, float(opts["curl"]))
    saved = saveguard.safe_save_as(out)
    report = {"schema": "bfs.add-chains.v1", "spec": spec["id"], "source_blend": str(opts["blend"]),
              "parents": present, "bones_added": [p["name"] for p in planned], "boxes_added": boxes,
              "curl_deg": None if opts["curl"] is None else float(opts["curl"]), "saved": str(saved)}
    if report_path:
        saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_ADD_CHAINS_OK", json.dumps({"bones": len(planned), "boxes": boxes, "saved": report["saved"]}))


main()
