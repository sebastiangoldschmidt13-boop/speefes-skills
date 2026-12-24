"""Holes at bent joints: measure them in a built scene, picture them, or add bridges that close them. For bfs.nogap.

A blocky limb is two rigid boxes that touch end to end. Bent, the outer side of the joint opens. For every pair of
boxes the corners that touch at rest are followed through the frames: how far the child's corner moves away along the
parent's length is the opening. A bridge is a separate mesh whose one ring of corners follows the parent and the other
the child: it has no size at rest (invisible) and exactly fills the opening when bent. The source is only read.

With --see a folder, each open joint is also pictured at its widest frame: only its two boxes (and their bridge), the
widest wedge seen face-on, on a see-through backdrop. The share of backdrop inside the open wedge of the inner box is
the hole that can be seen, bridged or not; a wedge with nothing to measure is reported as not checked.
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
import numpy as np  # noqa: E402
from bpy_extras.object_utils import world_to_camera_view  # noqa: E402
from mathutils import Vector  # noqa: E402

from bfs import nogap, saveguard  # noqa: E402


SIDE = 240
INSET_M = 0.0015


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "out": None, "report": None, "step": "3", "bridge": None, "see": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not opts["blend"]:
        raise SystemExit("missing --blend")
    return opts


def body():
    """The armature and the character's own skinned meshes (no face parts, bridges or fur)."""
    arm = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    if arm is None:
        raise SystemExit("no armature in the file")
    found = [o for o in bpy.context.scene.objects if o.type == "MESH" and "bfs_part" not in o
             and any(m.type == "ARMATURE" and m.object == arm for m in o.modifiers)]
    if not found:
        raise SystemExit("no mesh is skinned to the armature")
    return arm, found


def owners(ob, arm):
    """vertex index -> the bone that holds it most."""
    out = {}
    for v in ob.data.vertices:
        best = max(((g.weight, ob.vertex_groups[g.group].name) for g in v.groups
                    if ob.vertex_groups[g.group].name in arm.data.bones), default=None)
        if best:
            out[v.index] = best[1]
    return out


def touching(ob, arm):
    """{joint: [(parent vertex, child vertex)]} for corners of the two boxes that meet at rest."""
    held = owners(ob, arm)
    rest = {i: ob.matrix_world @ ob.data.vertices[i].co for i in held}
    found = {}
    for parent, child in nogap.JOINTS:
        a = [i for i, b in held.items() if b == parent]
        b = [i for i, name in held.items() if name == child]
        pairs, used = [], set()
        for i in a:
            near = min(((rest[j] - rest[i]).length, j) for j in b if j not in used) if len(used) < len(b) else None
            if near and near[0] <= nogap.TOUCH_M:
                pairs.append((i, near[1]))
                used.add(near[1])
        if pairs:
            found[(parent, child)] = pairs
    return found


def posed(ob, deps):
    shaped = ob.evaluated_get(deps)
    mesh = shaped.to_mesh()
    points = [shaped.matrix_world @ v.co for v in mesh.vertices]
    shaped.to_mesh_clear()
    return points


def measure(step):
    arm, meshes = body()
    scene = bpy.context.scene
    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    joints = [(ob, touching(ob, arm)) for ob in meshes]
    arm.data.pose_position = "POSE"
    bridged = {tuple(j) for o in scene.objects if o.type == "MESH" and o.get("bfs_part") == "bridges"
               for j in json.loads(o.get("bfs_joints", "[]"))}
    worst = {}
    frames = list(range(scene.frame_start, scene.frame_end + 1, max(1, step)))
    for frame in frames:
        scene.frame_set(frame)
        deps = bpy.context.evaluated_depsgraph_get()
        for ob, found in joints:
            points = posed(ob, deps)
            for (parent, child), pairs in found.items():
                bone = arm.pose.bones[parent]
                along = (arm.matrix_world.to_3x3() @ (bone.tail - bone.head)).normalized()
                opening = max((points[j] - points[i]).dot(along) for i, j in pairs)
                key = (parent, child)
                if opening > worst.get(key, (0.0, 0))[0]:
                    worst[key] = (opening, frame)
    rows = [{"joint": [p, c], "opening_m": round(worst.get((p, c), (0.0, 0))[0], 4), "frame": worst.get((p, c), (0.0, 0))[1],
             "bridged": (p, c) in bridged, "corners": len(pairs)}
            for ob, found in joints for (p, c), pairs in found.items()]
    return {"frames_checked": len(frames), "joints": rows}


def only_joint(meshes, bridges, arm, joint):
    """Copies of the skinned meshes holding just this joint's two boxes (and their bridge faces)."""
    made = []
    for ob in meshes + bridges:
        held = owners(ob, arm)
        copy = ob.copy()
        copy.data = ob.data.copy()
        bpy.context.scene.collection.objects.link(copy)
        edit_mesh = bmesh.new()
        edit_mesh.from_mesh(copy.data)
        edit_mesh.verts.ensure_lookup_table()
        away = [v for v in edit_mesh.verts if held.get(v.index) not in joint]
        bmesh.ops.delete(edit_mesh, geom=away, context="VERTS")
        edit_mesh.to_mesh(copy.data)
        edit_mesh.free()
        copy.hide_render = False
        made.append(copy)
    return made


def see(rows, folder):
    """Adds "see_through" (0 to 1) and "picture" to every joint row."""
    arm, meshes = body()
    scene = bpy.context.scene
    bridges = [o for o in scene.objects if o.type == "MESH" and o.get("bfs_part") == "bridges"]
    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    found = {}
    for ob in meshes:
        for key, pairs in touching(ob, arm).items():
            found[key] = (ob, pairs)
    arm.data.pose_position = "POSE"
    for ob in scene.objects:
        if ob.type != "ARMATURE":
            ob.animation_data_clear()                       # effects switch themselves on again otherwise
        ob.hide_render = True
    camera = bpy.data.cameras.new("joint")
    camera.type, camera.ortho_scale = "ORTHO", 0.7
    cam = bpy.data.objects.new("joint", camera)
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.hide_render = False
    scene.render.engine = "CYCLES"
    scene.cycles.samples, scene.cycles.use_denoising = 6, False
    scene.render.film_transparent = True
    scene.use_nodes = False
    scene.render.use_motion_blur = False
    scene.render.resolution_x = scene.render.resolution_y = SIDE
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    folder.mkdir(parents=True, exist_ok=True)
    for row in rows:
        key = tuple(row["joint"])
        if row["opening_m"] <= nogap.OPEN_M or key not in found:
            row["see_through"] = 0.0
            continue
        ob, pairs = found[key]
        scene.frame_set(row["frame"])
        parts = only_joint(meshes, bridges, arm, set(key))
        deps = bpy.context.evaluated_depsgraph_get()
        points = posed(ob, deps)
        world = arm.matrix_world.to_3x3()
        upper, lower = arm.pose.bones[key[0]], arm.pose.bones[key[1]]
        along = (world @ (upper.tail - upper.head)).normalized()
        pivot = arm.matrix_world @ lower.head
        piece, rings = pieces_of(ob.data), {}
        for i, j in pairs:
            rings.setdefault(piece[i], []).append((i, j))
        # backdrop shows only through every layer, so the innermost box decides (an outer layer may be see-through paint)
        ends = [points[i] for i, _ in pairs] + [points[j] for _, j in pairs]
        middle = sum(ends, Vector()) / len(ends)
        radius = lambda ring: sum((points[i] - middle).length for i, _ in ring) / len(ring)
        inner = min(rings.values(), key=radius)
        opened = [(i, j) for i, j in inner if (points[j] - points[i]).dot(along) > nogap.OPEN_M / 2]
        widest = max(opened or inner, key=lambda p: (points[p[1]] - points[p[0]]).dot(along))
        # look at the widest wedge face-on: along the normal of the joint, its parent corner and its child corner
        facing = (points[widest[0]] - pivot).cross(points[widest[1]] - pivot)
        if facing.length < 1e-6:
            facing = along.cross(world @ (lower.tail - lower.head))
        if facing.length < 1e-6:
            facing = world @ Vector((1.0, 0.0, 0.0))
        facing.normalize()
        cam.location = middle + facing * 3.0
        cam.rotation_euler = (-facing).to_track_quat("-Z", "Y").to_euler()
        bpy.context.view_layer.update()
        path = folder / f"{key[0]}__{key[1]}_f{row['frame']:04d}.png"
        if path.exists():
            raise SystemExit(f"{path} exists")
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        outlines = []                       # the wedge on the open side: the joint, a parent corner, its child corner
        for i, j in opened:
            flat = [world_to_camera_view(scene, cam, p) for p in (pivot, points[i], points[j])]
            outlines.append(nogap.hull([(p.x * (SIDE - 1), (1 - p.y) * (SIDE - 1)) for p in flat]))
        image = bpy.data.images.load(str(path))
        data = np.empty(SIDE * SIDE * 4, dtype=np.float32)
        image.pixels.foreach_get(data)
        alpha = data.reshape(SIDE, SIDE, 4)[::-1, :, 3]
        bpy.data.images.remove(image)
        row["see_through"] = nogap.share_inside(outlines, alpha < 0.5)
        row["picture"] = str(path)
        row["outlines"] = [[[round(x, 1), round(y, 1)] for x, y in o] for o in outlines]
        for copy in parts:
            bpy.data.objects.remove(copy)
    return rows


def bridge(out):
    arm, meshes = body()
    scene = bpy.context.scene
    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    made, closed = [], []
    for ob in meshes:
        found = touching(ob, arm)
        uv = next((layer for layer in ob.data.uv_layers if layer.active_render), ob.data.uv_layers.active)
        verts, faces, weights, loops_uv, slots = [], [], [], [], []
        for (parent, child), pairs in found.items():
            # one ring per box layer: pairs whose parent corners belong to the same connected piece
            piece = pieces_of(ob.data)
            rings = {}
            for i, j in pairs:
                rings.setdefault(piece[i], []).append((i, j))
            for ring in rings.values():
                if len(ring) < 3:
                    continue
                points = [ob.matrix_world @ ob.data.vertices[i].co for i, _ in ring]
                middle = sum(points, Vector()) / len(points)
                bone = arm.data.bones[parent]
                axis = (arm.matrix_world.to_3x3() @ (bone.tail_local - bone.head_local)).normalized()
                side = (points[0] - middle).normalized()
                other = axis.cross(side).normalized()
                order = sorted(range(len(ring)), key=lambda k: math.atan2((points[k] - middle).dot(other),
                                                                         (points[k] - middle).dot(side)))
                base = len(verts)
                for k in order:
                    i, j = ring[k]
                    for index, owner in ((i, parent), (j, child)):
                        verts.append(ob.matrix_world @ ob.data.vertices[index].co)
                        weights.append(((owner, 1.0),))
                n = len(order)
                for k in range(n):
                    a, b = k, (k + 1) % n
                    i, j = ring[order[a]][0], ring[order[b]][0]
                    face = side_face(ob.data, i, j, ring)
                    faces.append([base + 2 * a, base + 2 * b, base + 2 * b + 1, base + 2 * a + 1])
                    slots.append(face.material_index if face else 0)
                    if uv is not None and face is not None:
                        at = {ob.data.loops[l].vertex_index: tuple(uv.data[l].uv) for l in face.loop_indices}
                        centre = [sum(uv.data[l].uv[c] for l in face.loop_indices) / face.loop_total for c in (0, 1)]
                        pull = lambda p: tuple(p[c] * 0.85 + centre[c] * 0.15 for c in (0, 1))
                        loops_uv.append([pull(at[i]), pull(at[j]), pull(at[j]), pull(at[i])])
                    else:
                        loops_uv.append([(0.0, 0.0)] * 4)
                    # a side face's two ends cross at the middle of its edge: fill from there too, just inside
                    inward = lambda p: p + (middle - p).normalized() * INSET_M
                    ends = [ob.matrix_world @ ob.data.vertices[v].co for v in (i, j)]
                    hub = len(verts)
                    verts.append(inward((ends[0] + ends[1]) / 2))
                    weights.append(((parent, 0.5), (child, 0.5)))
                    for end in (a, b):
                        pi, ci = ring[order[end]]
                        for index, owner in ((pi, parent), (ci, child)):
                            verts.append(inward(ob.matrix_world @ ob.data.vertices[index].co))
                            weights.append(((owner, 1.0),))
                        faces.append([hub, len(verts) - 2, len(verts) - 1])
                        slots.append(slots[-1])
                        value = loops_uv[-1 if end == a else -2]
                        at_end = value[0] if end == a else value[1]
                        loops_uv.append([at_end] * 3)
            closed.append([parent, child])
        if not faces:
            continue
        data = bpy.data.meshes.new(f"{ob.name}_bridges")
        data.from_pydata(verts, [], faces)
        for slot in ob.material_slots:
            data.materials.append(slot.material)
        layer = data.uv_layers.new(name=uv.name if uv else "UVMap")
        for polygon, corners, slot in zip(data.polygons, loops_uv, slots):
            polygon.material_index = slot
            for loop, value in zip(polygon.loop_indices, corners):
                layer.data[loop].uv = value
        piece_ob = bpy.data.objects.new(f"{ob.name}_bridges", data)
        ob.users_collection[0].objects.link(piece_ob)
        for name in sorted({bone for held in weights for bone, _ in held}):
            group = piece_ob.vertex_groups.new(name=name)
            for k, held in enumerate(weights):
                for bone, share in held:
                    if bone == name:
                        group.add([k], share, "REPLACE")
        piece_ob.parent = arm
        mod = piece_ob.modifiers.new("bridges", "ARMATURE")
        mod.object = arm
        piece_ob["bfs_part"] = "bridges"
        piece_ob["bfs_joints"] = json.dumps(closed)
        piece_ob.visible_shadow = False
        made.append(piece_ob.name)
    if not made:
        raise SystemExit("no joint has corners that meet at rest: nothing to bridge")
    arm.data.pose_position = "POSE"
    for image in bpy.data.images:
        if image.source == "FILE" and not image.packed_file and Path(bpy.path.abspath(image.filepath)).is_file():
            image.pack()
    return {"bridges": made, "joints": closed, "saved": str(saveguard.safe_save_as(out))}


def pieces_of(mesh):
    """vertex index -> number of the connected piece it is in."""
    parent = list(range(len(mesh.vertices)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for edge in mesh.edges:
        a, b = (root(v) for v in edge.vertices)
        parent[a] = b
    return {i: root(i) for i in range(len(mesh.vertices))}


def side_face(mesh, i, j, ring):
    """The box's side face along the ring edge i-j (not the end face), for its material and colour."""
    ends = {a for a, _ in ring}
    for polygon in mesh.polygons:
        corners = set(polygon.vertices)
        if i in corners and j in corners and not corners <= ends:
            return polygon
    return next((p for p in mesh.polygons if i in p.vertices), None)


def main():
    opts = parse_args()
    if opts["bridge"] and not opts["out"]:
        raise SystemExit("--bridge needs --out")
    if opts["out"]:
        saveguard.check_write_path(Path(opts["out"]))
    bpy.ops.wm.open_mainfile(filepath=opts["blend"])
    result = bridge(Path(opts["out"])) if opts["bridge"] else measure(int(opts["step"]))
    if opts["see"] and not opts["bridge"]:
        folder = Path(opts["see"])
        if (REPO / "renders").resolve() not in folder.resolve().parents:
            raise SystemExit("--see is a new folder under renders\\")
        see(result["joints"], folder)
    if opts["report"]:
        saveguard.prepare_write(opts["report"]).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("BFS_NOGAP_OK", json.dumps(result))


if __name__ == "__main__":
    main()
