"""Build the open humanoid: Blender's own Rigify human rig (IK and FK, fingers) with our own body, eyes and hair.

blender -b --factory-startup --python build_humanoid.py -- --out library\\characters\\CHR-00N_humanoid-rigify_v001.blend
        [--height 1.75] [--preview <png>] [--report <json>]

Rigify ships with Blender (open source). Its face bones are removed before generating: eyes, brows, lids and mouth
come from this studio's face parts, as on every other character. The body is tapered rounds laid along the rig's
deform bones, merged into one skin and weighted by Blender's automatic weights. Nothing is downloaded.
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

import addon_utils  # noqa: E402
import bmesh  # noqa: E402
import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

import apply_clip  # noqa: E402
import charlib as cl  # noqa: E402
from bfs import clips, naming, paths, saveguard  # noqa: E402

HEAD_BONE = "DEF-spine.006"
# (bone, radius at its head, radius at its tail, sideways stretch, front-back stretch) for a 1.75 m body
BODY = [
    ("DEF-spine", 0.105, 0.098, 1.28, 0.88), ("DEF-spine.001", 0.098, 0.105, 1.22, 0.84),
    ("DEF-spine.002", 0.108, 0.122, 1.28, 0.82), ("DEF-spine.003", 0.122, 0.07, 1.36, 0.78),
    ("DEF-spine.004", 0.047, 0.043, 1.0, 1.0), ("DEF-spine.005", 0.043, 0.045, 1.0, 1.0),
]
LIMBS = [  # per side
    ("DEF-shoulder", 0.036, 0.048),
    ("DEF-upper_arm", 0.052, 0.043), ("DEF-upper_arm.{s}.001", 0.043, 0.036),
    ("DEF-forearm", 0.039, 0.032), ("DEF-forearm.{s}.001", 0.032, 0.023), ("DEF-hand", 0.024, 0.022),
    ("DEF-thigh", 0.082, 0.065), ("DEF-thigh.{s}.001", 0.065, 0.048),
    ("DEF-shin", 0.05, 0.043), ("DEF-shin.{s}.001", 0.043, 0.03), ("DEF-foot", 0.04, 0.034), ("DEF-toe", 0.034, 0.026),
]
PALMS = ("palm.01", "palm.02", "palm.03", "palm.04")
FINGERS = ("f_index", "f_middle", "f_ring", "f_pinky", "thumb")
COLOURS = {"skin": (0.58, 0.34, 0.23, 1), "shirt": (0.055, 0.16, 0.38, 1), "pants": (0.045, 0.047, 0.055, 1),
           "shoes": (0.16, 0.025, 0.02, 1), "hair": (0.028, 0.015, 0.008, 1), "white": (0.82, 0.82, 0.8, 1),
           "iris": (0.04, 0.12, 0.2, 1)}


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"out": None, "height": "1.75", "preview": None, "report": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not opts["out"]:
        raise SystemExit("--out is required")
    opts["height"] = float(opts["height"])
    if not 0.4 <= opts["height"] <= 4.0:
        raise SystemExit("--height is 0.4 to 4 metres")
    return opts


def make_rig(height):
    """The generated Rigify rig, face bones left out, scaled to the height."""
    addon_utils.enable("rigify", default_set=True)
    bpy.ops.object.armature_human_metarig_add()
    meta = bpy.context.object
    k = height / meta.dimensions.z
    meta.scale = (k, k, k)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    bpy.ops.object.mode_set(mode="EDIT")
    bones = meta.data.edit_bones
    if "face" in bones:
        for bone in [bones["face"], *bones["face"].children_recursive]:
            bones.remove(bone)
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.pose.rigify_generate()
    rig = bpy.context.object
    bpy.data.objects.remove(meta, do_unlink=True)
    return rig, k * 1.98 / 1.75          # the radii above are written for 1.75 m


def capsule(bm, p0, p1, r0, r1, sx=1.0, sy=1.0, segments=20):
    """A tapered cylinder with a ball at each end, stretched across and front to back about its own axis."""
    p0, p1 = Vector(p0), Vector(p1)
    length = max((p1 - p0).length, 1e-5)
    stretch = Matrix.Diagonal((sx, sy, 1.0, 1.0))
    turn = cl.basis_for(p0, p1).to_4x4()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=segments, radius1=r0, radius2=r1, depth=1.0,
                          matrix=Matrix.Translation((p0 + p1) / 2) @ turn @ stretch @ Matrix.Diagonal(
                              (1.0, 1.0, length, 1.0)))
    for point, radius in ((p0, r0), (p1, r1)):
        bmesh.ops.create_uvsphere(bm, u_segments=segments, v_segments=10, radius=radius,
                                  matrix=Matrix.Translation(point) @ turn @ stretch)


def new_object(name, bm):
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def activate(obj, others=()):
    bpy.ops.object.select_all(action="DESELECT")
    for o in (obj, *others):
        o.select_set(True)
    bpy.context.view_layer.objects.active = obj


def head_shape(rig, k):
    bone = rig.data.bones[HEAD_BONE]
    base, top = bone.head_local, bone.tail_local
    centre = Vector((0.0, (base.y + top.y) / 2 - 0.004 * k, top.z - 0.112 * k))
    return centre, Vector((0.083 * k, 0.097 * k, 0.112 * k))


def body_mesh(rig, k):
    bm = bmesh.new()
    bones = rig.data.bones
    for name, r0, r1, sx, sy in BODY:
        capsule(bm, bones[name].head_local, bones[name].tail_local, r0 * k, r1 * k, sx, sy)
    for side in ("L", "R"):
        for pattern, r0, r1 in LIMBS:
            name = pattern.format(s=side) if "{s}" in pattern else f"{pattern}.{side}"
            flat = 0.62 if pattern in ("DEF-hand",) else 1.0
            capsule(bm, bones[name].head_local, bones[name].tail_local, r0 * k, r1 * k, 1.0, flat)
        for palm in PALMS:
            b = bones[f"DEF-{palm}.{side}"]
            capsule(bm, b.head_local, b.tail_local, 0.0145 * k, 0.0125 * k, segments=12)
        for finger in FINGERS:
            thick = 1.18 if finger == "thumb" else (0.88 if finger == "f_pinky" else 1.0)
            for n, (r0, r1) in enumerate(((0.0105, 0.0092), (0.0092, 0.0083), (0.0083, 0.0068)), 1):
                b = bones[f"DEF-{finger}.0{n}.{side}"]
                capsule(bm, b.head_local, b.tail_local, r0 * thick * k, r1 * thick * k, segments=10)
    hips = bones["DEF-spine"].head_local
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=20, radius=1.0, matrix=Matrix.Translation(
        hips + Vector((0.0, 0.004 * k, 0.012 * k))) @ Matrix.Diagonal((0.152 * k, 0.1 * k, 0.098 * k, 1.0)))
    for side, sign in (("L", 1), ("R", -1)):                          # shoes: a flat round from heel to toe
        ankle, tip = bones[f"DEF-foot.{side}"].head_local, bones[f"DEF-toe.{side}"].tail_local
        heel = Vector((ankle.x, ankle.y + 0.03 * k, 0.036 * k))
        toe = Vector((tip.x, tip.y - 0.012 * k, 0.03 * k))
        capsule(bm, heel, toe, 0.047 * k, 0.04 * k, 1.12, 0.74)
    centre, radii = head_shape(rig, k)
    bmesh.ops.create_uvsphere(bm, u_segments=40, v_segments=28, radius=1.0,
                              matrix=Matrix.Translation(centre) @ Matrix.Diagonal((*radii, 1.0)))
    capsule(bm, centre + Vector((0, -0.012 * k, -0.07 * k)), centre + Vector((0, -0.055 * k, -0.075 * k)),
            0.045 * k, 0.022 * k, 1.35, 0.75)                      # chin
    nose = centre + Vector((0, -radii.y, -0.018 * k))
    capsule(bm, nose + Vector((0, 0.006 * k, 0.012 * k)), nose + Vector((0, -0.006 * k, -0.01 * k)), 0.006 * k, 0.0105 * k,
            segments=12)
    for sign in (1, -1):                                              # ears
        bmesh.ops.create_uvsphere(bm, u_segments=14, v_segments=10, radius=1.0, matrix=Matrix.Translation(
            centre + Vector((sign * radii.x * 0.99, 0.008 * k, -0.008 * k))) @ Matrix.Diagonal(
            (0.011 * k, 0.019 * k, 0.029 * k, 1.0)))
    body = new_object("body", bm)
    activate(body)
    body.data.remesh_voxel_size = 0.0045 * k
    body.data.remesh_voxel_adaptivity = 0.0
    bpy.ops.object.voxel_remesh()
    smooth = body.modifiers.new("smooth", "SMOOTH")
    smooth.factor, smooth.iterations = 0.6, 6
    bpy.ops.object.modifier_apply(modifier=smooth.name)
    thin = body.modifiers.new("fewer", "DECIMATE")
    thin.ratio = min(1.0, 26000 / max(1, len(body.data.vertices)))
    bpy.ops.object.modifier_apply(modifier=thin.name)
    for poly in body.data.polygons:
        poly.use_smooth = True
    return body


def skin(body, rig):
    """Automatic weights; a vertex left without any goes to the nearest deform bone. Returns how many needed that."""
    activate(rig, (body,))
    bpy.ops.object.parent_set(type="ARMATURE_AUTO")
    deform = [b for b in rig.data.bones if b.use_deform]
    loose = [v for v in body.data.vertices if sum(g.weight for g in v.groups) < 1e-4]
    for v in loose:
        def far(b):
            a, d = b.head_local, b.tail_local - b.head_local
            t = max(0.0, min(1.0, (v.co - a).dot(d) / max(d.length_squared, 1e-9)))
            return (v.co - (a + d * t)).length
        name = min(deform, key=far).name
        group = body.vertex_groups.get(name) or body.vertex_groups.new(name=name)
        group.add([v.index], 1.0, "REPLACE")
    return len(loose)


def paint(body, rig, k):
    """Skin, shirt, trousers and shoes by where each face is, with the edges of the clothes cut into the mesh."""
    bones = rig.data.bones
    head = lambda n: bones[n].head_local
    waist = head("DEF-spine.001").z + 0.012 * k
    collar = head("DEF-spine.004").z + 0.026 * k
    ankle = head("DEF-foot.L").z + 0.012 * k
    elbows = {s: (head(f"DEF-forearm.{s}"), (bones[f"DEF-forearm.{s}"].tail_local - head(f"DEF-forearm.{s}")).normalized())
              for s in ("L", "R")}
    bm = bmesh.new()
    bm.from_mesh(body.data)
    cuts = [(Vector((0, 0, waist)), Vector((0, 0, 1))), (Vector((0, 0, collar)), Vector((0, 0, 1))),
            (Vector((0, 0, ankle)), Vector((0, 0, 1)))] + list(elbows.values())
    for point, normal in cuts:
        near = [f for f in bm.faces if abs((f.calc_center_median() - point).dot(normal)) < 0.03 * k
                and (f.calc_center_median() - point).length < 0.45 * k]
        geom = list(set(near) | {e for f in near for e in f.edges} | {v for f in near for v in f.verts})
        bmesh.ops.bisect_plane(bm, geom=geom, plane_co=point, plane_no=normal)
    mats = {}
    for name in ("skin", "shirt", "pants", "shoes"):
        mats[name] = material(name, COLOURS[name])
        body.data.materials.append(mats[name])
    order = list(mats)
    group_names = {g.index: g.name for g in body.vertex_groups}
    layer = bm.verts.layers.deform.verify()

    def area(face):
        total = {}
        for v in face.verts:
            for index, weight in v[layer].items():
                total[group_names[index]] = total.get(group_names[index], 0.0) + weight
        bone = max(total, key=total.get) if total else "DEF-spine"
        c = face.calc_center_median()
        side = "L" if c.x > 0 else "R"
        arm = bone.startswith(("DEF-upper_arm", "DEF-forearm", "DEF-hand", "DEF-f_", "DEF-thumb", "DEF-palm"))
        if c.z < ankle and bone.startswith(("DEF-foot", "DEF-toe", "DEF-shin")):
            return "shoes"
        if arm:
            point, normal = elbows[side]
            return "skin" if (c - point).dot(normal) > 0 or bone.startswith(("DEF-hand", "DEF-f_", "DEF-thumb",
                                                                            "DEF-palm")) else "shirt"
        if c.z > collar:
            return "skin"
        if c.z < waist:
            return "pants"
        return "shirt"

    for face in bm.faces:
        face.material_index = order.index(area(face))
        face.smooth = True
    bm.to_mesh(body.data)
    bm.free()


def material(name, rgba, rough=0.75):
    mat = bpy.data.materials.new(f"humanoid_{name}")
    mat.diffuse_color = rgba
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = rough
    return mat


def bind_to_head(obj, rig):
    obj.vertex_groups.new(name=HEAD_BONE).add([v.index for v in obj.data.vertices], 1.0, "REPLACE")
    obj.parent = rig
    obj.modifiers.new("Armature", "ARMATURE").object = rig


def surface_y(body, x, z):
    hit, location, _, _ = body.ray_cast(Vector((x, -5.0, z)), Vector((0.0, 1.0, 0.0)))
    return location.y if hit else 0.0


def eyes(rig, body, k):
    centre, radii = head_shape(rig, k)
    white, iris = material("white", COLOURS["white"], 0.4), material("iris", COLOURS["iris"], 0.3)
    bm = bmesh.new()
    marks = []
    for sign in (1, -1):
        x, z = sign * 0.031 * k, centre.z + 0.012 * k
        y = surface_y(body, x, z)
        for (w, h, depth, forward, slot) in ((0.0165, 0.0105, 0.004, 0.0015, 0), (0.0068, 0.0075, 0.0015, 0.0052, 1)):
            res = bmesh.ops.create_uvsphere(bm, u_segments=20, v_segments=12, radius=1.0, matrix=Matrix.Translation(
                (x, y - forward * k, z)) @ Matrix.Diagonal((w * k, depth * k, h * k, 1.0)))
            marks.append((len(bm.verts) - len(res["verts"]), len(bm.verts), slot))
    bm.verts.index_update()
    obj = new_object("eyes", bm)
    obj.data.materials.append(white)
    obj.data.materials.append(iris)
    for poly in obj.data.polygons:
        poly.material_index = next(slot for a, b, slot in marks if a <= poly.vertices[0] < b)
        poly.use_smooth = True
    bind_to_head(obj, rig)
    return obj


def hair(rig, k):
    """A cap over the skull: high over the forehead, down to the nape behind and in front of the ears at the sides."""
    centre, radii = head_shape(rig, k)
    bm = bmesh.new()
    shell, middle = radii * 1.085, centre + Vector((0, 0.004 * k, 0.004 * k))
    bmesh.ops.create_uvsphere(bm, u_segments=72, v_segments=48, radius=1.0,
                              matrix=Matrix.Translation(middle) @ Matrix.Diagonal((*shell, 1.0)))

    def line(co):
        front = max(-1.0, min(1.0, -(co.y - centre.y) / radii.y))      # 1 at the face, -1 at the back
        return centre.z + radii.z * (0.1 + 0.52 * max(0.0, front) - 0.62 * max(0.0, -front))

    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z <= line(v.co)], context="VERTS")
    edge = [v for v in bm.verts if v.is_boundary]
    for v in edge:                                                    # slide each edge point down to the line
        z = line(v.co)
        flat = Vector(((v.co.x - middle.x) / shell.x, (v.co.y - middle.y) / shell.y))
        room = math.sqrt(max(0.0, 1.0 - min(1.0, ((z - middle.z) / shell.z)) ** 2))
        if flat.length > 1e-6:
            flat *= room / flat.length
            v.co = Vector((middle.x + flat.x * shell.x, middle.y + flat.y * shell.y, z))
    obj = new_object("hair", bm)
    obj.data.materials.append(material("hair", COLOURS["hair"], 0.6))
    thick = obj.modifiers.new("thick", "SOLIDIFY")
    thick.thickness, thick.offset = 0.006 * k, 1.0
    activate(obj)
    bpy.ops.object.modifier_apply(modifier=thick.name)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    bind_to_head(obj, rig)
    return obj


def main():
    opts = parse_args()
    out = Path(opts["out"])
    info = naming.classify(out.name, "character-file")
    if not info or not info["ok"]:
        raise SystemExit(f"--out is not a valid character file name: {out.name}")
    char_id = naming.character_id(int(info["fields"]["number"]))
    preview = Path(opts["preview"]) if opts["preview"] else paths.previews_dir() / (out.stem + ".png")
    report_path = Path(opts["report"]) if opts["report"] else paths.logs_dir() / f"{out.stem}.report.json"
    for target in (out, preview, report_path):
        saveguard.check_write_path(target)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    rig, k = make_rig(opts["height"])
    body = body_mesh(rig, k)
    loose = skin(body, rig)
    paint(body, rig, k)
    extra = [eyes(rig, body, k), hair(rig, k)]
    rig.name = f"{char_id}_rig"
    body.name = f"{char_id}_mesh"
    low = min((body.matrix_world @ v.co).z for v in body.data.vertices)
    high = max((o.matrix_world @ v.co).z for o in (body, *extra) for v in o.data.vertices)
    rig["bfs_character"] = char_id
    rig["bfs_kind"] = "humanoid-rigify"
    rig["bfs_slug"] = "humanoid-rigify"
    rig["bfs_head_bone"] = HEAD_BONE
    rig["bfs_height_m"] = round(high - low, 4)
    rig["bfs_pose"] = "A-pose (Rigify rest)"
    rig["bfs_licence"] = ("rig generated by Rigify, the open-source rigging add-on shipped with Blender; body, eyes "
                          "and hair built here; no third-party assets")

    walk = clips.load_clip(REPO / "data" / "animations" / "walk-cycle.json")
    done, action = apply_clip.apply_plan(rig, clips.bone_plan(walk), 1, True)
    action.name = f"{char_id}_walk"
    action.use_fake_user = True
    scene.render.fps = 24
    scene.frame_start, scene.frame_end = 1, 48
    shift = cl.walk_proof(body, 13)
    cl.reset_pose(rig)
    body.data.calc_loop_triangles()
    report = {
        "schema": "bfs.character-build.v1", "id": char_id, "kind": "humanoid-rigify", "slug": "humanoid-rigify",
        "version": int(info["fields"]["version"]), "file": str(out), "preview": str(preview),
        "rig_source": f"Rigify human metarig, Blender {bpy.app.version_string}, face bones removed",
        "bones": len(rig.data.bones), "deform_bones": sum(b.use_deform for b in rig.data.bones),
        "head_bone": HEAD_BONE, "height_m": round(high - low, 4), "min_z": round(low, 5),
        "vertices": len(body.data.vertices), "triangles": len(body.data.loop_triangles),
        "vertices_without_automatic_weights": loose, "walk_action": action.name,
        "walk_keyed_bones": sorted(done["keyed"]), "walk_skipped": done["skipped"],
        "walk_max_vertex_shift_m": shift, "blender": bpy.app.version_string,
    }
    saved = saveguard.safe_save_as(out)
    report["file_bytes"] = saved.stat().st_size
    rig.hide_render = True
    report["preview_engine"] = cl.render_preview(preview, report["height_m"], 640)
    saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_CHARACTER_OK", json.dumps({n: report[n] for n in ("id", "kind", "height_m", "bones", "triangles", "file")}))


if __name__ == "__main__":
    main()
