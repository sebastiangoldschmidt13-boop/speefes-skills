"""Measure a character's eyes (white, iris, pupil, glint) and judge their proportions, headless. Reads only.

blender -b --factory-startup --python eye_check.py -- --blend <character or main:<target>> --map <face map or main:..>
        [--report <projects\\...json>] [--render <renders\\...png>]

The eye with its white comes from the face map; iris, pupil and glint come from the eye mesh itself. With an animated
file the pupil's smallest and largest size over the frames are measured too. --render writes a straight close-up of the
face. --motion yes poses the eyes (looking every way, half and fully shut), checks that white, iris, pupil, glint and
lid stay one eye, and with --render writes one picture per pose beside it. Maths and ranges: bfs\\eyes.py.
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

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

import apply_mood  # noqa: E402
import charlib as cl  # noqa: E402
from bfs import eyes, face, facemap, lids, models, saveguard  # noqa: E402


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "map": None, "report": None, "render": None, "motion": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not opts["blend"] or not opts["map"]:
        raise SystemExit("--blend and --map are required")
    return opts


def path_of(value, kind):
    path = Path(models.resolve(str(value), kind))
    return path if path.is_absolute() else REPO / path


def boxes(mesh_objects):
    """{(vertex group, material): [min x, min z, max x, max z]} of the eye meshes at rest."""
    found = {}
    for ob in mesh_objects:
        names = {g.index: g.name for g in ob.vertex_groups}
        for poly in ob.data.polygons:
            material = ob.material_slots[poly.material_index].material.name if ob.material_slots else ""
            for index in poly.vertices:
                vertex = ob.data.vertices[index]
                if not vertex.groups:
                    continue
                group = names.get(max(vertex.groups, key=lambda g: g.weight).group)
                point = ob.matrix_world @ vertex.co
                box = found.setdefault((group, material.split(".")[0]), [9.0, 9.0, -9.0, -9.0])
                box[0], box[1] = min(box[0], point.x), min(box[1], point.z)
                box[2], box[3] = max(box[2], point.x), max(box[3], point.z)
    return found


def width(box):
    return box[2] - box[0]


def middle(box):
    return [(box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0]


def measure(face_map) -> dict:
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and (o.name.startswith("BFS_eyes")
                                                                   or o.get("bfs_part") == "eyes")]
    if not meshes:
        meshes = [o for o in bpy.data.objects if o.type == "MESH"
                  and any(s.material and s.material.name.startswith("BFS_pupil") for s in o.material_slots)]
    if not meshes:
        raise SystemExit("no built eyes in this file (add_face_parts.py --parts pupils)")
    found = boxes(meshes)
    out = {"eyes": {}}
    for side in ("L", "R"):
        pupil = next((b for (g, m), b in found.items() if g == f"pupil.{side}" and m.startswith("BFS_pupil")), None)
        iris = next((b for (g, m), b in found.items() if g == f"look.{side}" and m.startswith(("BFS_iris",
                                                                                              "BFS_glow"))), None)
        if pupil is None or iris is None:
            continue
        area = facemap.to_world(face_map["eyes"][side]["box"], face_map["head_box"])
        eye = {"eye_w": area["width"], "iris_w": width(iris), "pupil_w": width(pupil), "iris_mid": middle(iris),
               "pupil_mid": middle(pupil), "iris_h": iris[3] - iris[1], "pupil_h": pupil[3] - pupil[1]}
        glint = next((b for (g, m), b in found.items() if g == f"look.{side}" and m.startswith("BFS_eye_highlight")),
                     None) or next((b for (g, m), b in found.items() if g == f"pupil.{side}"
                                    and m.startswith("BFS_eye_highlight")), None)
        if glint:
            eye["highlight_w"] = width(glint)
        out["eyes"][side] = eye
    arm.data.pose_position = "POSE"
    scene = bpy.context.scene
    if arm.animation_data and arm.animation_data.action:
        sizes = {side: [] for side in out["eyes"]}
        for frame in range(scene.frame_start, scene.frame_end + 1):
            scene.frame_set(frame)
            for side in sizes:
                bone = arm.pose.bones.get(f"pupil.{side}")
                if bone:
                    sizes[side].append(max(bone.scale))
        # the pupil bone scales two of its axes; the third stays 1, so read the smaller ones too
        for side in sizes:
            bone = arm.pose.bones.get(f"pupil.{side}")
            if not bone:
                continue
            seen = []
            for frame in range(scene.frame_start, scene.frame_end + 1):
                scene.frame_set(frame)
                axes = bone.bone.matrix_local.to_3x3()
                flat = [bone.scale[i] for i in range(3) if abs(axes.col[i].y) <= 0.7]
                seen.append(max(flat) if flat else 1.0)
            out.setdefault("animated", {})[side] = {"min": round(min(seen), 3), "max": round(max(seen), 3)}
    return out


def bounds(points) -> list:
    return [min(p.x for p in points), min(p.z for p in points), max(p.x for p in points), max(p.z for p in points)]


def open_quads(points) -> list:
    """The points of the pieces (four each, in order) that have some height: a shut-away piece covers nothing."""
    pieces = [points[i:i + 4] for i in range(0, len(points), 4)]
    return [p for piece in pieces if max(v.z for v in piece) - min(v.z for v in piece) > 1e-5 for p in piece]


def lid_sheet():
    """{tag: posed world points} of the mesh lids (lid_mesh.py), or None when the file has none."""
    ob = next((o for o in bpy.data.objects if o.type == "MESH" and o.get("bfs_part") == "lids"), None)
    if ob is None:
        return None
    names = {g.index: g.name for g in ob.vertex_groups}
    shown = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = shown.to_mesh()
    out = {}
    for vertex in ob.data.vertices:
        for g in vertex.groups:
            name = names.get(g.group, "")
            if name.startswith("tag:"):
                out.setdefault(name[4:], []).append(shown.matrix_world @ mesh.vertices[vertex.index].co)
    shown.to_mesh_clear()
    return out


def pose_lids(arm, blink, tilt=0.0, lower=0.0) -> None:
    """Pose whatever lids the character has, as apply_mood.py would."""
    sheet, measured = apply_mood.mesh_lids(arm)
    if sheet:
        keys = sheet.data.shape_keys
        if keys.animation_data:
            keys.animation_data.action = None
        for side, eye in measured.items():
            for part, value in lids.key_values(blink, tilt, lower, eye["width"], eye["height"]).items():
                keys.key_blocks[f"{side}_{part}"].value = value
        return
    for side in ("L", "R"):
        for name, value, scale, out_by in ((f"eyelid.{side}", blink, "bfs_eyelid_scale", "bfs_eyelid_forward"),
                                           (f"lowerlid.{side}", lower, "bfs_lowerlid_scale",
                                            "bfs_lowerlid_forward")):
            bone = arm.pose.bones.get(name)
            if bone and scale in arm:
                bone.scale = (1.0, face.lid_bone_scale(value, arm[scale]), 1.0)
                cl.set_world_offset(bone, Vector((0.0, -arm.get(out_by, 0.0) if value > 0.02 else 0.0, 0.0)))


def posed_boxes(arm, face_map) -> dict:
    """The eye parts as they are posed now: {side: {eye, iris, pupil, glint, lid, depth}}."""
    graph = bpy.context.evaluated_depsgraph_get()
    found, depth = {}, {}
    for ob in bpy.data.objects:
        if ob.type != "MESH" or not ob.name.startswith(("BFS_eyes", "BFS_lids")) or ob.get("bfs_part") == "lids":
            continue
        names = {g.index: g.name for g in ob.vertex_groups}
        shown = ob.evaluated_get(graph)
        mesh = shown.to_mesh()
        for poly in mesh.polygons:
            material = ob.material_slots[poly.material_index].material.name.split(".")[0]
            for index in poly.vertices:
                source = ob.data.vertices[index]
                group = names.get(max(source.groups, key=lambda g: g.weight).group)
                point = shown.matrix_world @ mesh.vertices[index].co
                key = (group, material)
                box = found.setdefault(key, [9.0, 9.0, -9.0, -9.0])
                box[0], box[1] = min(box[0], point.x), min(box[1], point.z)
                box[2], box[3] = max(box[2], point.x), max(box[3], point.z)
                depth[key] = min(depth.get(key, 9.0), point.y)
        shown.to_mesh_clear()
    out = {}
    for side in ("L", "R"):
        def pick(group, starts):
            keys = [k for k in found if k[0] == f"{group}.{side}" and k[1].startswith(starts)]
            if not keys:
                return None, None
            whole = [min(found[k][0] for k in keys), min(found[k][1] for k in keys),
                     max(found[k][2] for k in keys), max(found[k][3] for k in keys)]    # a lid of several bands
            return whole, min(depth[k] for k in keys)
        iris, iris_y = pick("look", ("BFS_iris", "BFS_glow"))
        pupil, pupil_y = pick("pupil", ("BFS_pupil",))
        if iris is None or pupil is None:
            continue
        glint, glint_y = pick("look", ("BFS_eye_highlight",))
        if glint is None:
            glint, glint_y = pick("pupil", ("BFS_eye_highlight",))
        sheet = lid_sheet()
        if sheet:                                    # mesh lids: the eye is the one measured when they were cut
            measured = json.loads(arm["bfs_lid_mesh"])[side]
            upper, lower = sheet.get(f"lid.{side}"), sheet.get(f"lower.{side}")
            if not upper or not lower:
                raise SystemExit(f"the lid object has no lids for eye {side}")
            upper = open_quads(upper) or upper[:4]          # an open eye: pieces without height cover nothing
            line = open_quads(sheet.get(f"lash.{side}", []))
            lid, lid_y = bounds(upper + line), min(p.y for p in upper)
            eye = list(measured["eye"])
        else:
            lid, lid_y = pick("eyelid", ("",))      # bone lids wear the face's own material: any material counts
            area = facemap.to_world(face_map["eyes"][side]["box"], face_map["head_box"])
            eye = [area["x"] - area["width"] / 2, area["z"] - area["height"] / 2, area["x"] + area["width"] / 2,
                   area["z"] + area["height"] / 2]
        parts = {"eye": eye, "iris": iris, "pupil": pupil, "depth": {"iris": iris_y, "pupil": pupil_y}}
        if sheet:                      # the upper lid's lower edge (it may slant) and the lower lid
            ends = sorted(upper, key=lambda p: p.x)
            left, right = ends[:2], ends[-2:]
            parts["lid_edge"] = [[min(p.x for p in left), min(p.z for p in left)],
                                 [max(p.x for p in right), min(p.z for p in right)]]
            parts["lid_top"] = max(p.z for p in upper)
            shown = open_quads(lower)
            if shown:
                parts["lower"], parts["depth"]["lower"] = bounds(shown), min(p.y for p in shown)
        if glint:
            parts["glint"], parts["depth"]["glint"] = glint, glint_y
        if lid:
            parts["lid"], parts["depth"]["lid"] = lid, lid_y
        out[side] = parts
    return out


def motion(face_map, picture=None) -> list:
    """Pose the eyes as apply_mood.py does, for every state, and measure (and picture) each."""
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    arm.data.pose_position = "POSE"
    cl.reset_pose(arm)                          # a file saved mid-animation must not move the head under the eyes
    for block in (k for m in bpy.data.meshes if m.shape_keys for k in [m.shape_keys] if k.animation_data):
        block.animation_data.action = None
    left, right, up = arm["bfs_look_range"] if "bfs_look_range" in arm else (0.0, 0.0, 0.0)
    states = []
    for name, x, y, blink in eyes.STATES:
        pose_lids(arm, blink)
        for side in ("L", "R"):
            look = arm.pose.bones.get(f"look.{side}")
            pupil = arm.pose.bones.get(f"pupil.{side}")
            if "bfs_gaze" in arm and pupil:
                cl.set_world_offset(pupil, Vector((x * arm["bfs_gaze"][0], 0.0, y * arm["bfs_gaze"][1])))
            elif look:
                cl.set_world_offset(look, Vector((x * (right if x >= 0 else left), 0.0, y * up)))
        bpy.context.view_layer.update()
        states.append({"name": name, "blink": blink, "eyes": posed_boxes(arm, face_map)})
        if picture:
            render(face_map, picture.with_name(f"{picture.stem}_{len(states):02d}_{name}.png"))
    return states


def render(face_map, path):
    (x0, y0, z0), (x1, y1, z1) = face_map["head_box"]
    scene = bpy.context.scene
    if "eyecam" in bpy.data.objects:                        # set up once, then only the picture changes
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        return
    cam = bpy.data.objects.new("eyecam", bpy.data.cameras.new("eyecam"))
    cam.data.type, cam.data.ortho_scale = "ORTHO", (x1 - x0) * 1.15
    cam.location = Vector(((x0 + x1) / 2.0, y0 - 2.0, z0 + (z1 - z0) * 0.32))
    cam.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    scene.collection.objects.link(cam)
    scene.camera = cam
    sun = bpy.data.objects.new("eyesun", bpy.data.lights.new("eyesun", "SUN"))
    sun.data.energy, sun.rotation_euler = 2.2, (math.radians(65.0), 0.0, math.radians(20.0))
    scene.collection.objects.link(sun)
    world = bpy.data.worlds.new("eyeworld")
    world.use_nodes = True
    next(n for n in world.node_tree.nodes if n.type == "BACKGROUND").inputs["Color"].default_value = (0.3, 0.32, 0.36, 1)
    scene.world = world
    engines = [i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    scene.render.engine = next(e for e in engines if "EEVEE" in e)
    scene.view_settings.view_transform = "Standard"
    scene.render.resolution_x, scene.render.resolution_y = 900, 560
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def main():
    opts = parse_args()
    if opts["report"]:
        saveguard.check_write_path(opts["report"])
    picture = None
    if opts["render"]:
        picture = Path(opts["render"])
        picture = picture if picture.is_absolute() else REPO / picture
        if (REPO / "renders").resolve() not in picture.resolve().parents or picture.exists():
            raise SystemExit("--render is a new picture under renders\\")
    face_map = json.loads(path_of(opts["map"], "face_map").read_text(encoding="utf-8"))
    bpy.ops.wm.open_mainfile(filepath=str(path_of(opts["blend"], "acting")))
    found = measure(face_map)
    verdict = eyes.judge(found)
    report = {"schema": "bfs.eye-check.v1", "blend": str(opts["blend"]), **found, "verdict": verdict}
    if opts["motion"] == "yes":
        if picture:
            picture.parent.mkdir(parents=True, exist_ok=True)
        report["motion"] = eyes.judge_motion(motion(face_map, picture))
        print("BFS_EYE_MOTION", json.dumps(report["motion"]))
    if opts["report"]:
        saveguard.prepare_write(opts["report"]).write_text(json.dumps(report, indent=2), encoding="utf-8")
    if picture and opts["motion"] != "yes":
        picture.parent.mkdir(parents=True, exist_ok=True)
        render(face_map, picture)
    print("BFS_EYE_CHECK", json.dumps(verdict))


if __name__ == "__main__":
    main()
