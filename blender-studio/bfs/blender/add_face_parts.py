"""Eyebrows, eyelids, moving eyes with pupils, and glowing eyes on any character, placed from its face map, headless.

blender -b --factory-startup --python add_face_parts.py -- --blend <file> --map <face.json> --out <projects\\...blend>
        [--parts brows,lids,pupils,glow] [--brow-colour r,g,b] [--lid-colour r,g,b] [--lid-type auto|mesh|bone] [--glow-colour r,g,b]
        [--glow-strength 1.4] [--glow-area iris|eye] [--glow-pulse <Hz>] [--pupil-shape <shape>]
        [--pupil-size 0.36] [--gaze pupil|eye] [--lash yes|no]
        [--pupil-colour r,g,b] [--iris-colour r,g,b] [--highlight yes|no] [--lift 0.03]
        [--eye-shape square|round|oval] [--iris-shape square|round|oval] [--draw-eyes yes|no] [--eye-colour r,g,b]
        [--mouth-shape soft|square] [--mouth-colour r,g,b] [--mouth-width 0.35] [--mouth-height 0.2]
        [--report <json>]
        pupil shapes: square, round, oval, slit, diamond, star, heart, none

The face map (bfs\\blender\\face_scan.py) says where the eyes are, how far forward the face stands there and what colour
the irises and the skin are. Every part is its own object bound to the armature; the character's mesh, shape keys and
UVs are not touched.

  brows  bones brow.L, brow.R and one dark bar each, just above the eyes, in front of whatever is there (hair too).
  lids   in the face's own skin, exactly over the eye that shows. A flat face gets mesh lids (lid_mesh.py,
         bfs\\lids.py): one object BFS_lids with shape keys for each eye (upper lid corners, lower lid), its closed
         line, and the hair over an eye kept in front. A round face or a face rig's raised eyes get bone lids:
         eyelid.L, eyelid.R and lowerlid.L, lowerlid.R, hidden just inside the face and drawn out by scaling.
         --lid-type auto picks; apply_mood.py does the blinking.
  pupils eyes that move: an iris plate on bone look.L / look.R over a patch of the eye's white (or skin), and a
         pupil on bone pupil.L / pupil.R that grows and shrinks. On a face rig (eye_L, eye_R) the iris and pupil
         ride on the rig's own eyes. A near-black dot eye grows and shrinks as a whole instead (--iris-colour
         gives it an iris and pupil). An eye with "draw_white": true in a hand file also gets its white drawn, so a
         face without eyes gets whole eyes.
  shapes a round or oval --eye-shape draws a new eye over the old one (skin first, then the new white), and the
         iris and pupil move inside it; --iris-shape rounds the iris on any eye.
  mouth  a drawn mouth with shape keys mouth_open, mouth_round, smile and frown (bfs.mouthshape), between the eyes
         and the chin, or over a painted mouth (which gets covered). Moods and spoken lines move it.
  glow   the irises (or whole eyes) emit their own colour at full brightness, or --glow-colour; with pupils the
         glowing iris moves. It lights nothing and has no halo by itself: the halo is the shot option "glow_halo"
         (stage). --glow-pulse makes the strength breathe.
Colours are sRGB 0..1. Saved through bfs.saveguard under projects only, never over a file.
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

import lid_mesh  # noqa: E402
from bfs import face, facemap, models, mouthshape, paths, saveguard  # noqa: E402
from facecast import colour_at, front_y, seen_at  # noqa: E402,F401  (other tools take them from here)

PARTS = ("brows", "lids", "pupils", "glow", "mouth")
PUPIL_SHAPES, EYE_SHAPES = facemap.PUPIL_SHAPES, facemap.EYE_SHAPES
GAP = 0.0015           # metres between layers in front of the face: glow, then lids, then brows


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "map": None, "out": None, "parts": "brows,lids", "brow-colour": "0.12,0.08,0.06",
            "lid-colour": None, "glow-colour": None, "glow-strength": "1.4", "glow-area": "iris", "glow-pulse": None,
            "pupil-shape": "square", "pupil-size": "0.36", "gaze": "pupil", "lash": "yes",
            "lid-type": "auto", "pupil-colour": None, "highlight": "no", "iris-colour": None,
            "eye-shape": "square", "iris-shape": "square", "draw-eyes": "no", "eye-colour": "0.97,0.97,0.98",
            "lift": "0.03", "report": None, "mouth-colour": "0.24,0.06,0.07", "mouth-shape": "soft",
            "mouth-width": None, "mouth-height": None, "mouth-tilt": "0", "brow-thick": "0.045", "brow-len": "1.15",
            "brow-tilt": "0", "brow-uneven": "0"}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not opts["blend"] or not opts["map"] or not opts["out"]:
        raise SystemExit("--blend, --map and --out are required")
    opts["parts"] = [p.strip() for p in opts["parts"].split(",") if p.strip()]
    if not opts["parts"] or any(p not in PARTS for p in opts["parts"]):
        raise SystemExit(f"--parts takes {', '.join(PARTS)}")
    if opts["glow-area"] not in ("iris", "eye"):
        raise SystemExit("--glow-area is iris or eye")
    if opts["pupil-shape"] not in PUPIL_SHAPES:
        raise SystemExit("--pupil-shape takes " + ", ".join(PUPIL_SHAPES))
    if opts["gaze"] not in ("pupil", "eye") or opts["lash"] not in ("yes", "no"):
        raise SystemExit("--gaze is pupil or eye, --lash is yes or no")
    if opts["lid-type"] not in ("auto", "mesh", "bone"):
        raise SystemExit("--lid-type is auto, mesh or bone")
    if not 0.1 <= float(opts["pupil-size"]) <= 0.9:
        raise SystemExit("--pupil-size is 0.1 to 0.9 of the iris")
    if opts["mouth-shape"] not in mouthshape.SHAPES:
        raise SystemExit("--mouth-shape is " + " or ".join(mouthshape.SHAPES))
    for key, low, high in (("mouth-width", 0.1, 0.8), ("mouth-height", 0.05, 0.7)):
        if opts[key] is not None and not low <= float(opts[key]) <= high:
            raise SystemExit(f"--{key} is {low} to {high} of the head")
    for key, low, high in (("brow-thick", 0.01, 0.12), ("brow-len", 0.5, 2.0), ("brow-tilt", -30.0, 30.0),
                           ("brow-uneven", -0.05, 0.05), ("mouth-tilt", -15.0, 15.0)):
        if not low <= float(opts[key]) <= high:
            raise SystemExit(f"--{key} is {low} to {high}")
    if opts["highlight"] not in ("yes", "no"):
        raise SystemExit("--highlight is yes or no")
    for key in ("eye-shape", "iris-shape"):
        if opts[key] not in EYE_SHAPES:
            raise SystemExit(f"--{key} takes " + ", ".join(EYE_SHAPES))
    if opts["draw-eyes"] not in ("yes", "no"):
        raise SystemExit("--draw-eyes is yes or no")
    if opts["eye-shape"] != "square":
        opts["draw-eyes"] = "yes"                 # a new shape of eye has to be drawn
    return opts


def colour(text):
    values = tuple(float(c) for c in text.split(","))
    if len(values) != 3 or not all(0.0 <= v <= 1.0 for v in values):
        raise SystemExit(f"a colour is r,g,b from 0 to 1, not {text!r}")
    return values


def linear(c):
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c)


def material(name, rgb, emission=0.0):
    mat = bpy.data.materials.new(name)
    if mat.node_tree is None:
        mat.use_nodes = True
    nodes = mat.node_tree.nodes
    bsdf = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    if emission:
        out = next(n for n in nodes if n.type == "OUTPUT_MATERIAL")
        emit = nodes.new("ShaderNodeEmission")
        emit.inputs["Color"].default_value = (*linear(rgb), 1.0)
        emit.inputs["Strength"].default_value = emission
        mat.node_tree.links.new(emit.outputs["Emission"], out.inputs["Surface"])
        nodes.remove(bsdf)
    else:
        bsdf.inputs["Base Color"].default_value = (*linear(rgb), 1.0)
        bsdf.inputs["Roughness"].default_value = 0.9
        for socket in ("Specular IOR Level", "Specular"):
            if socket in bsdf.inputs:
                bsdf.inputs[socket].default_value = 0.2
                break
    return mat


def prism(bm, corners, centre, size):
    """A thin plate with this outline: front face toward -Y, back face, and the sides between them."""
    width, depth, height = size
    ring = lambda y: [bm.verts.new((centre.x + x * width, centre.y + y, centre.z + z * height)) for x, z in corners]
    front, back = ring(-depth / 2.0), ring(depth / 2.0)
    faces = [bm.faces.new(front), bm.faces.new(list(reversed(back)))]
    for i in range(len(corners)):
        j = (i + 1) % len(corners)
        faces.append(bm.faces.new((front[j], front[i], back[i], back[j])))
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    return front + back


def drape(bm, meshes, centre, size, lift, steps=12):
    """A patch lying on the face: a grid over (x, z) whose every point sits `lift` in front of the frontmost surface
    around it (so a small bump between two points cannot poke through). It bends and catches the light as the face
    under it does. `centre.y` is used where nothing is hit."""
    width, height = size[0], size[2]
    near_x, near_z = 0.75 * width / steps, 0.75 * height / steps
    grid = []
    for j in range(steps + 1):
        row = []
        for i in range(steps + 1):
            x = centre.x + (i / steps - 0.5) * width
            z = centre.z + (j / steps - 0.5) * height
            y = min(front_y(meshes, x + dx * near_x, z + dz * near_z, centre.y)
                    for dx in (-1, 0, 1) for dz in (-1, 0, 1))
            row.append(bm.verts.new((x, y - lift, z)))
        grid.append(row)
    for j in range(steps):
        for i in range(steps):
            face_ = bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
            face_.smooth = True
    return [v for row in grid for v in row]


def part_object(name, arm, boxes, meshes=()):
    """One object of flat pieces: [(vertex group, centre, size, material[, shape])], bound to the armature. A piece is
    a box, with a shape name a thin plate of that outline facing the front (size x wide, size z tall), or with the
    shape ("drape", lift) a patch lying on the face."""
    mesh = bpy.data.meshes.new(name)
    ob = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(ob)
    bm = bmesh.new()
    layer = bm.verts.layers.deform.verify()
    for uv_name in sorted({m[2] for _, _, _, m, *_ in boxes if isinstance(m, tuple)}):
        bm.loops.layers.uv.new(uv_name)          # made before any geometry: adding a layer later moves the elements
    groups = []
    for group, centre, size, mat, *shape in boxes:
        pin = None
        if isinstance(mat, tuple):                       # (material, uv, uv layer name): one spot of its picture
            mat, pin, uv_name = mat
        if group not in groups:
            groups.append(group)
            ob.vertex_groups.new(name=group)
        if mat.name not in [m.name for m in mesh.materials]:
            mesh.materials.append(mat)
        if shape and isinstance(shape[0], tuple) and shape[0][0] == "turn":
            made = bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation(centre)
                                         @ Matrix.Rotation(shape[0][1], 4, "Y") @ Matrix.Diagonal((*size, 1.0)))
        elif shape and isinstance(shape[0], tuple):
            made = {"verts": drape(bm, meshes, centre, size, shape[0][1])}
        elif shape and shape[0] != "square":
            made = {"verts": prism(bm, facemap.outline(shape[0]), centre, size)}
        else:
            made = bmesh.ops.create_cube(bm, size=1.0,
                                         matrix=Matrix.Translation(centre) @ Matrix.Diagonal((*size, 1.0)))
        for v in made["verts"]:
            v[layer][groups.index(group)] = 1.0
        slot = [m.name for m in mesh.materials].index(mat.name)
        uvs = bm.loops.layers.uv.get(uv_name) if pin else None
        for f in {f for v in made["verts"] for f in v.link_faces}:
            f.material_index = slot
            if uvs:
                for loop in f.loops:
                    loop[uvs].uv = pin
    bm.to_mesh(mesh)
    bm.free()
    ob.parent = arm
    ob.matrix_parent_inverse = arm.matrix_world.inverted()
    ob.modifiers.new("Armature", "ARMATURE").object = arm
    return ob


def drawn_sizes(opts, face_map, side):
    """((white width, height), (iris width, height)) in metres for an eye that is drawn."""
    eye = facemap.to_world(face_map["eyes"][side]["box"], face_map["head_box"])
    other = facemap.to_world(face_map["eyes"]["R" if side == "L" else "L"]["box"], face_map["head_box"])
    apart = abs(eye["x"] - other["x"])
    if opts["eye-shape"] == "round":
        d = min(max(eye["width"], eye["height"]) * 1.1, 0.9 * apart)
        white = (d, d)
    elif opts["eye-shape"] == "oval":
        w = min(eye["width"], 0.9 * apart)
        white = (w, max(eye["height"] * 1.1, w * 1.35))
    else:
        white = (eye["width"], eye["height"])
    if opts["iris-shape"] == "round":
        d = 0.62 * min(white)
        iris = (d, d)
    elif opts["iris-shape"] == "oval":
        iris = (0.55 * white[0], 0.72 * white[1])
    else:
        iris = (0.6 * min(white), 0.6 * min(white))
    return white, iris


def mouth_object(arm, head, meshes, plan, shape, fallback_y, mat):
    """A mouth lying on the face with the shape keys of bfs.mouthshape, bound to the head bone. Every column is placed
    just in front of whatever the face is at that spot, in every shape, so it follows a round head too."""
    mesh = bpy.data.meshes.new("BFS_mouth")
    ob = bpy.data.objects.new("BFS_mouth", mesh)
    bpy.context.scene.collection.objects.link(ob)

    rows = 6

    def points(key):
        front, back = [], []
        for x, top, bottom in mouthshape.columns(plan, key, shape):
            for r in range(rows):
                z = top + (bottom - top) * r / (rows - 1)
                y = front_y(meshes, x, z, fallback_y)
                front.append(Vector((x, y - 1.5 * GAP, z)))
                back.append(Vector((x, y - 0.2 * GAP, z)))
        return front + back

    base = points(None)
    half = len(base) // 2
    at = lambda column, row: column * rows + row
    faces = []
    for i in range(mouthshape.COLUMNS - 1):
        for r in range(rows - 1):
            a, b, c, d = at(i, r), at(i, r + 1), at(i + 1, r + 1), at(i + 1, r)
            faces.append((a, b, c, d))                                      # front
            faces.append((half + d, half + c, half + b, half + a))          # back
        a, d = at(i, 0), at(i + 1, 0)
        faces.append((a, d, half + d, half + a))                            # upper side
        b, c = at(i, rows - 1), at(i + 1, rows - 1)
        faces.append((b, half + b, half + c, c))                            # lower side
    for r in range(rows - 1):
        a, b = at(0, r), at(0, r + 1)
        faces.append((a, half + a, half + b, b))
        a, b = at(mouthshape.COLUMNS - 1, r), at(mouthshape.COLUMNS - 1, r + 1)
        faces.append((a, b, half + b, half + a))
    mesh.from_pydata([tuple(v) for v in base], [], faces)
    mesh.materials.append(mat)
    mesh.update()
    ob.shape_key_add(name="Basis", from_mix=False)
    for key in mouthshape.KEYS:
        block = ob.shape_key_add(name=key, from_mix=False)
        for i, v in enumerate(points(key)):
            block.data[i].co = v
        block.slider_min, block.slider_max, block.value = 0.0, 1.0, 0.0
    ob.vertex_groups.new(name=head).add(list(range(len(base))), 1.0, "REPLACE")
    ob.parent = arm
    ob.matrix_parent_inverse = arm.matrix_world.inverted()
    ob.modifiers.new("Armature", "ARMATURE").object = arm
    ob["bfs_part"] = "mouth"
    return ob


def add_bones(arm, bones):
    """{name: (head, tail, parent)} in world space; parents are listed before their children."""
    bpy.context.view_layer.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    inverse = arm.matrix_world.inverted()
    for name, (head, tail, parent) in bones.items():
        eb = arm.data.edit_bones.new(name)
        eb.head, eb.tail = inverse @ Vector(head), inverse @ Vector(tail)
        eb.parent = arm.data.edit_bones[parent]
        eb.use_deform = True
    bpy.ops.object.mode_set(mode="OBJECT")


def bone_lids(opts, face_map, meshes, eyes, found, travel, arm, head, bones, lash, skin_rgb, report):
    """Lids on bones for faces that are not flat: boxes hidden inside the head, drawn out and down by their bones."""
    thin, depth = 0.002, 0.003
    height = face_map["head_box"][1][2] - face_map["head_box"][0][2]
    closed, forward, lower_closed, lower_forward = [], [], [], []
    boxes, plain = [], None
    for side, eye in eyes.items():
        spot = found[side]["spot"]
        if spot:                                             # the face's own skin, in any light
            shade = (spot["material"], spot["uv"], spot["uv_layer"]) if spot["uv"] else spot["material"]
        else:
            plain = plain or material("BFS_lid", skin_rgb)
            shade = plain
        if opts["draw-eyes"] == "yes" or face_map["eyes"][side].get("draw_white"):
            white_size, _ = drawn_sizes(opts, face_map, side)
            eye = dict(eye, width=max(eye["width"], white_size[0]), height=max(eye["height"], white_size[1]))
        # a hair taller than the eye, so no painted sliver shows above or below a shut lid
        eye = dict(eye, height=eye["height"] + 0.012 * height)
        top = eye["z"] + eye["height"] / 2.0
        # a small margin past the eye's box, so no painted eye pixel peeks out beside a shut lid
        left, right = eye["x"] - eye["width"] * 0.54, eye["x"] + eye["width"] * 0.54
        if travel and opts["gaze"] == "eye" and not (opts["draw-eyes"] == "yes"
                                                      or face_map["eyes"][side].get("draw_white")):
            # wide enough to cover the iris wherever it has moved
            iris = facemap.to_world(face_map["eyes"][side]["iris_box"], face_map["head_box"])
            left = min(left, iris["x"] - iris["width"] / 2 - travel["left"])
            right = max(right, iris["x"] + iris["width"] / 2 + travel["right"])
        # hidden inside the head even where it curves away; apply_mood brings it out while it shows
        under = [front_y(meshes, x, z, None) for x in (left, (left + right) / 2.0, right)
                 for z in (top, top - thin)]
        deepest = max([v for v in under if v is not None] + [eye["front"]])
        y = deepest + depth / 2.0 + GAP
        forward.append(y - (eye["front"] - depth / 2.0 - 2 * GAP))
        wide, mid = right - left, (left + right) / 2.0
        boxes.append((f"eyelid.{side}", Vector((mid, y, top - thin / 2.0)), (wide, depth, thin), shade))
        if lash:                 # a thin closed-eye line, a little above the lid's edge and inside its width
            boxes.append((f"eyelid.{side}", Vector((eye["x"], y - depth * 0.62, top - thin * 0.76)),
                          (eye["width"] * 0.94, depth * 0.3, thin * 0.085), lash))
        bottom = eye["z"] - eye["height"] / 2.0                  # the lower lid, for smiles and squints
        below = [seen[0] for x in (left, mid, right) for z in (bottom, bottom + thin)
                 for seen in [seen_at(meshes, x, z)] if seen]
        y_low = max([v for v in below if v is not None] + [eye["front"], y - depth / 2.0 - GAP]) + depth / 2.0 + GAP
        boxes.append((f"lowerlid.{side}", Vector((mid, y_low, bottom + thin / 2.0)), (wide, depth, thin), shade))
        bones[f"lowerlid.{side}"] = ((eye["x"], y_low, bottom),
                                     (eye["x"], y_low, bottom + max(eye["height"], 0.02)), head)
        lower_closed.append((eye["height"] * 0.55) / thin)
        lower_forward.append(y_low - (eye["front"] - depth / 2.0 - 2 * GAP))
        bones[f"eyelid.{side}"] = ((eye["x"], y, top), (eye["x"], y, top - max(eye["height"], 0.02)), head)
        closed.append((eye["height"] * 1.03) / thin)
    arm["bfs_eyelid_scale"] = float(max(closed))
    arm["bfs_eyelid_forward"] = float(max(forward))
    arm["bfs_lowerlid_scale"] = float(max(lower_closed))
    arm["bfs_lowerlid_forward"] = float(max(lower_forward))
    report["lids"] = {"type": "bone", "closed_scale": round(max(closed), 3), "forward_m": round(max(forward), 4),
                      "skin_from": {side: "the face" if found[side]["spot"] else "a plain colour" for side in eyes}}
    return boxes


def main():
    opts = parse_args()
    opts["blend"] = models.resolve(str(opts["blend"]), "plain")
    face_map = facemap.load(opts["map"])
    if not face_map.get("eyes"):
        raise SystemExit("this face map has no eyes: give them in a hand file and scan again")
    out = Path(opts["out"])
    if out.suffix.lower() != ".blend":
        raise SystemExit("--out must be a .blend")
    if paths.library_dir().resolve() in out.resolve().parents:
        raise SystemExit("refused: face parts go on a copy, never into library\\")
    saveguard.check_write_path(out)
    report_path = Path(opts["report"]) if opts["report"] else None
    if report_path:
        saveguard.check_write_path(report_path)

    bpy.ops.wm.open_mainfile(filepath=str(opts["blend"]))
    head = face_map.get("head_bone") or "head"
    arm = next((o for o in bpy.data.objects if o.type == "ARMATURE" and head in o.data.bones), None)
    if arm is None:
        raise SystemExit(f"no armature with the head bone {head!r} the face map names")
    wanted = {"brows": ("brow.L", "brow.R"), "lids": ("eyelid.L", "eyelid.R"),
              "pupils": ("look.L", "look.R", "pupil.L", "pupil.R"), "glow": (), "mouth": ()}
    clash = [n for p in opts["parts"] for n in wanted[p] if n in arm.data.bones]
    if "glow" in opts["parts"] and "BFS_glow" in bpy.data.objects:
        clash.append("BFS_glow")
    if "lids" in opts["parts"] and "BFS_lids" in bpy.data.objects:
        clash.append("BFS_lids")
    if "mouth" in opts["parts"] and "BFS_mouth" in bpy.data.objects:
        clash.append("BFS_mouth")
    if clash:
        raise SystemExit(f"already on this character (nothing was changed): {', '.join(clash)}")
    if "lids" in opts["parts"] and any(b in arm.data.bones for b in face.LID_BONES):
        raise SystemExit("this character has face-rig lids already; leave 'lids' out")
    rig_eyes = all(b in arm.data.bones for b in face.EYE_BONES)     # eyes that move already: irises ride on them
    if "pupils" in opts["parts"] and "glow" not in opts["parts"] and "BFS_glow" in bpy.data.objects:
        raise SystemExit("add pupils and glow in one run, so the glow moves with the eyes")
    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    meshes = [o for o in bpy.data.objects
              if o.type == "MESH" and o.find_armature() == arm and not o.name.startswith("BFS_")]
    (x0, y0, z0), (x1, _, z1) = face_map["head_box"]
    height = z1 - z0
    eyes = {side: dict(facemap.to_world(face_map["eyes"][side]["box"], face_map["head_box"]),
                       front=face_map["eyes"][side].get("front_y", y0)) for side in ("L", "R")}
    report = {"schema": "bfs.add-face-parts.v1", "source_blend": str(opts["blend"]), "map": str(opts["map"]),
              "parts": opts["parts"], "bones_added": [], "objects": []}
    bones, builds = {}, []
    # how far a moving eye may travel: past the eye's edge by part of the iris, the same distance for both eyes
    travel = None
    if "pupils" in opts["parts"] and not rig_eyes:
        reach = {"right": [], "left": [], "up": []}
        for side in ("L", "R"):
            entry = face_map["eyes"][side]
            eye = facemap.to_world(entry["box"], face_map["head_box"])
            iris = facemap.to_world(entry["iris_box"], face_map["head_box"])
            if opts["draw-eyes"] == "yes" or entry.get("draw_white"):
                white_size, iris_size = drawn_sizes(opts, face_map, side)
                spare_x, spare_z = (white_size[0] - iris_size[0]) / 2.0, (white_size[1] - iris_size[1]) / 2.0
                reach["right"].append(spare_x)
                reach["left"].append(spare_x)
                reach["up"].append(max(0.0, spare_z))
                continue
            spare = 0.4 * iris["width"]
            reach["right"].append((eye["x"] + eye["width"] / 2) - (iris["x"] + iris["width"] / 2) + spare)    # toward +X
            reach["left"].append((iris["x"] - iris["width"] / 2) - (eye["x"] - eye["width"] / 2) + spare)     # toward -X
            reach["up"].append(0.2 * iris["height"])
        travel = {k: max(0.0, min(v)) for k, v in reach.items()}

    if "brows" in opts["parts"]:
        thick, depth = float(opts["brow-thick"]) * height, 0.012 * height / 0.48
        boxes, dark = [], None
        report["brows"] = {}
        floating = []
        for side, eye in eyes.items():
            length = max(eye["width"] * float(opts["brow-len"]), 0.14 * (x1 - x0))
            z = eye["z"] + eye["height"] / 2.0 + float(opts["lift"]) * height + thick / 2.0
            if side == "R":                                      # a small difference between the sides
                z += float(opts["brow-uneven"]) * height
            outer = 1.0 if side == "L" else -1.0                 # +x is the character's left
            turn = -outer * math.radians(float(opts["brow-tilt"]))          # about +Y: the outer end rises
            z += abs(math.sin(turn)) * length / 2.0 * 0.35         # a tilted brow's low end stays off the eye
            seen = [front_y(meshes, eye["x"] + k * length / 2.0, z, None) for k in (-0.9, 0.0, 0.9)]
            if sum(v is not None for v in seen) < 2:           # it would hang in the air beside the head
                floating.append(side)
                continue
            surface = min(v for v in seen if v is not None)
            y = surface - depth / 2.0 - 2 * GAP
            dark = dark or material("BFS_brow", colour(opts["brow-colour"]))
            boxes.append((f"brow.{side}", Vector((eye["x"], y, z)), (length, depth, thick), dark, ("turn", turn)))
            bones[f"brow.{side}"] = ((eye["x"], y, z), (eye["x"], y, z + 0.1 * height), head)
            report["brows"][side] = {"x": round(eye["x"], 5), "y": round(y, 5), "z": round(z, 5)}
        if floating:                                          # both or neither: one brow looks wrong
            boxes = []
            for name in [n for n in bones if n.startswith("brow.")]:
                del bones[name]
            report["brows"] = {"skipped": "no head surface above the eyes (side " + ", ".join(floating) + ")"}
        else:
            builds.append(("BFS_brows", boxes))

    drawn_boxes = {}
    for side, eye in eyes.items():
        if opts["draw-eyes"] == "yes" or face_map["eyes"][side].get("draw_white"):
            (w, h), _ = drawn_sizes(opts, face_map, side)
            drawn_boxes[side] = [eye["x"] - w / 2.0, eye["z"] - h / 2.0, eye["x"] + w / 2.0, eye["z"] + h / 2.0]
    found = {}
    if {"lids", "pupils"} & set(opts["parts"]):             # what shows of each eye, measured from the face itself
        found = lid_mesh.plan(meshes, face_map, drawn_boxes, tuple(face_map["skin"]))

    mesh_lids = None
    if "lids" in opts["parts"]:
        lash = material("BFS_lash", colour(opts["brow-colour"])) if opts["lash"] == "yes" else None
        skin_rgb = colour(opts["lid-colour"]) if opts["lid-colour"] else tuple(face_map["skin"])
        if opts["lid-colour"]:
            found = {side: dict(got, spot=None) for side, got in found.items()}
        kind = opts["lid-type"]
        if kind == "auto":
            kind = "mesh" if not rig_eyes and lid_mesh.flat(found) else "bone"
        if kind == "mesh":
            mesh_lids = (found, lash, skin_rgb)
        else:
            boxes = bone_lids(opts, face_map, meshes, eyes, found, travel, arm, head, bones, lash, skin_rgb, report)
            builds.append(("BFS_lids", boxes))

    glow_materials = []
    strength = float(opts["glow-strength"])
    if "glow" in opts["parts"] and not 0.0 < strength <= 100.0:
        raise SystemExit("--glow-strength is above 0 and at most 100")

    def glow_material(side, rgb):
        top = max(rgb) or 1.0
        bright = rgb if opts["glow-colour"] else tuple(v / top for v in rgb)     # the iris hue at full brightness
        mat = material(f"BFS_glow_{side}", bright, emission=strength)
        glow_materials.append(mat)
        report.setdefault("glow", {})[side] = {"colour": [round(v, 4) for v in bright], "strength": strength}
        return mat

    if "pupils" in opts["parts"]:
        boxes = []
        travels = {k: round(v, 5) for k, v in travel.items()} if travel else "the face rig's own eye movement"
        report["pupils"] = {"shape": opts["pupil-shape"], "travel_m": travels}
        if travel:
            arm["bfs_look_range"] = [travel["left"], travel["right"], travel["up"]]
        white = material("BFS_eye_highlight", (1.0, 1.0, 1.0), emission=1.0) if opts["highlight"] == "yes" else None
        limits, ratios_built, gaze = [], [], []
        for side, eye in eyes.items():
            entry = face_map["eyes"][side]
            iris = facemap.to_world(entry["iris_box"], face_map["head_box"])
            own = tuple(entry["iris_colour"])
            # a near-black eye is a dot: a pupil drawn on it could not be seen, so the dot itself grows and shrinks
            drawn = opts["draw-eyes"] == "yes" or bool(entry.get("draw_white"))
            dot = not opts["iris-colour"] and max(own) < 0.25 and not drawn
            if drawn and not opts["iris-colour"] and max(own) < 0.25:
                own = (0.3, 0.5, 0.75)                        # a drawn eye needs an iris its pupil shows on
            if rig_eyes and not dot:                         # an iris a little smaller than the rig's eye block
                iris = dict(iris, width=iris["width"] * 0.86, height=iris["height"] * 0.86)
            if opts["iris-colour"]:
                own = colour(opts["iris-colour"])
            if "glow" in opts["parts"] and opts["glow-colour"]:
                own = colour(opts["glow-colour"])
            if not drawn and not rig_eyes and "iris" in found[side]:      # stretched to the painted eye's edges
                left, low, right, high = found[side]["iris"]
                iris = dict(iris, x=(left + right) / 2.0, z=(low + high) / 2.0, width=right - left, height=high - low)
            behind = tuple(entry.get("sclera_colour") or face_map["skin"])
            front, thin = eye["front"], GAP / 4.0
            if not drawn and not rig_eyes and "iris_front" in found[side]:    # on the layer the iris is painted on
                front = found[side]["iris_front"]
            sunk = front - eye["front"] > 0.003            # behind a hat layer: a draped patch would lie on the hat

            def at(depth, dx=0.0, dz=0.0, iris=iris, front=front):
                return Vector((iris["x"] + dx, front - depth * GAP, iris["z"] + dz))

            if dot:
                sample = (face_map["head_box"][1][0] - face_map["head_box"][0][0]) / face_map.get("samples", [96])[0]
                spare = max(0.024 if rig_eyes else 0.0, 2.5 * sample)    # the rig's eye block moves about 10 mm
                boxes.append((head, at(0.3), (iris["width"] + spare, thin, iris["height"] + spare),
                              material(f"BFS_eye_back_{side}", behind), "square" if sunk else ("drape", 0.3 * GAP)))
                carrier = f"eye_{side}" if rig_eyes else f"look.{side}"
                if not rig_eyes:
                    bones[carrier] = ((iris["x"], front, iris["z"]), (iris["x"], front, iris["z"] + 0.05), head)
                bones[f"pupil.{side}"] = ((iris["x"], front, iris["z"]), (iris["x"], front - 0.04, iris["z"]), carrier)
                dot_mat = glow_material(side, own) if "glow" in opts["parts"] else material(f"BFS_iris_{side}", own)
                boxes.append((f"pupil.{side}", at(0.6), (iris["width"], thin, iris["height"]), dot_mat,
                              opts["iris-shape"]))
                if white:
                    spot = 0.28 * min(iris["width"], iris["height"])
                    boxes.append((f"pupil.{side}", at(1.15, -spot * 0.6, spot * 0.6), (spot, thin, spot), white))
                limits.append(1.6)                           # house limit for a growing dot
                report["pupils"]["shape"] = "the eye dot itself"
                continue
            if drawn:                                        # the white of the eye, in the shape asked for
                area = facemap.to_world(entry["box"], face_map["head_box"])
                white_size, iris_size = drawn_sizes(opts, face_map, side)
                if not entry.get("draw_white"):              # cover the painted or modelled eye with skin first
                    spare = 0.024 if rig_eyes else 0.0       # the rig's eye block moves behind the new eye
                    boxes.append((head, Vector((area["x"], front - 0.05 * GAP, area["z"])),
                                  (area["width"] * 1.08 + spare, thin, area["height"] * 1.08 + spare),
                                  material(f"BFS_eye_cover_{side}", tuple(face_map["skin"])), ("drape", 0.05 * GAP)))
                    behind = colour(opts["eye-colour"])
                iris = dict(iris, x=area["x"], z=area["z"], width=iris_size[0], height=iris_size[1])
                boxes.append((head, Vector((area["x"], front - 0.2 * GAP, area["z"])),
                              (white_size[0], thin, white_size[1]), material(f"BFS_eye_white_{side}", behind),
                              opts["eye-shape"]))
            elif not rig_eyes:                               # what shows where the iris has moved away from
                boxes.append((head, at(0.3), (iris["width"], thin, iris["height"]),
                              material(f"BFS_eye_back_{side}", behind), "square" if sunk else ("drape", 0.3 * GAP)))
            iris_mat = glow_material(side, own) if "glow" in opts["parts"] else material(f"BFS_iris_{side}", own)
            carrier = f"eye_{side}" if rig_eyes else f"look.{side}"
            boxes.append((carrier, at(0.6, iris=iris), (iris["width"], thin, iris["height"]), iris_mat,
                          opts["iris-shape"]))
            if not rig_eyes:
                bones[carrier] = ((iris["x"], front, iris["z"]), (iris["x"], front, iris["z"] + 0.05), head)
            bones[f"pupil.{side}"] = ((iris["x"], front, iris["z"]), (iris["x"], front - 0.04, iris["z"]), carrier)
            if opts["pupil-shape"] != "none":
                dark = (colour(opts["pupil-colour"]) if opts["pupil-colour"] else tuple(v * 0.2 for v in own))
                span = float(opts["pupil-size"]) * min(iris["width"], iris["height"])
                size = {"square": (span, thin, span), "round": (span * 1.15, thin, span * 1.15),
                        "oval": (span * 0.8, thin, span * 1.35), "slit": (span * 0.5, thin, iris["height"] * 0.88),
                        "diamond": (span * 1.2, thin, span * 1.45), "star": (span * 1.5, thin, span * 1.5),
                        "heart": (span * 1.4, thin, span * 1.4)}[opts["pupil-shape"]]
                limits.append(min(iris["width"] / size[0], iris["height"] / size[2]))   # how far it may grow
                ratios_built.append(size[0] / iris["width"])
                if opts["gaze"] == "pupil" and not rig_eyes and not drawn:
                    gaze.append(((iris["width"] - size[0]) / 2.0 * 0.8, (iris["height"] - size[2]) / 2.0 * 0.4))
                boxes.append((f"pupil.{side}", at(0.9, iris=iris), size, material(f"BFS_pupil_{side}", dark),
                              opts["pupil-shape"]))
                if white:
                    dot = span * 0.3
                    moves = f"pupil.{side}" if opts["gaze"] == "pupil" and not rig_eyes and not drawn else carrier
                    boxes.append((moves, at(1.15, -span * 0.45, span * 0.45, iris=iris), (dot, thin, dot), white,
                                  "round" if opts["iris-shape"] != "square" else "square"))
        if limits:
            arm["bfs_pupil_max"] = float(min(limits))
            report["pupils"]["largest_scale"] = round(min(limits), 3)
        if gaze:                  # the iris stays on its painted place; looking moves the pupil and glint inside it
            arm["bfs_gaze"] = [float(min(g[0] for g in gaze)), float(min(g[1] for g in gaze))]
            arm["bfs_look_range"] = [0.0, 0.0, 0.0]
            report["pupils"]["gaze_m"] = [round(v, 5) for v in arm["bfs_gaze"]]
        if ratios_built:                       # moods keep the pupil inside its range of the iris (bfs\eyes.py)
            arm["bfs_pupil_ratio"] = float(sum(ratios_built) / len(ratios_built))
            report["pupils"]["to_iris"] = round(arm["bfs_pupil_ratio"], 3)
        builds.append(("BFS_eyes", boxes))
    elif "glow" in opts["parts"]:
        boxes = []
        for side, eye in eyes.items():
            entry = face_map["eyes"][side]
            area = facemap.to_world(entry["iris_box" if opts["glow-area"] == "iris" else "box"], face_map["head_box"])
            rgb = colour(opts["glow-colour"]) if opts["glow-colour"] else tuple(entry["iris_colour"])
            mat = glow_material(side, rgb)
            y = eye["front"] - GAP / 2.0
            carrier = f"eye_{side}" if rig_eyes else head
            boxes.append((carrier, Vector((area["x"], y, area["z"])), (area["width"], GAP / 2.0, area["height"]), mat))
            report["glow"][side].update({"x": round(area["x"], 5), "z": round(area["z"], 5)})
        builds.append(("BFS_glow", boxes))
    if "mouth" in opts["parts"]:
        try:
            plan = mouthshape.layout(face_map, None if opts["mouth-width"] is None else float(opts["mouth-width"]),
                                     None if opts["mouth-height"] is None else float(opts["mouth-height"]))
        except mouthshape.MouthError as exc:
            raise SystemExit(str(exc))
        plan["tilt"] = math.tan(math.radians(float(opts["mouth-tilt"])))
        front = min(e["front"] for e in eyes.values())
        if plan["cover"]:                                # skin over the painted mouth, so there are not two
            y = front_y(meshes, plan["x"], plan["z"], front)
            builds.append(("BFS_mouth_cover", [(head, Vector((plan["x"], y, plan["z"])),
                                                (plan["cover"][0], GAP / 8.0, plan["cover"][1]),
                                                material("BFS_mouth_cover", tuple(face_map["skin"])),
                                                ("drape", 0.1 * GAP))]))
        mouth_object(arm, head, meshes, plan, opts["mouth-shape"], front,
                     material("BFS_mouth", colour(opts["mouth-colour"])))
        report["objects"].append("BFS_mouth")
        report["mouth"] = {"shape": opts["mouth-shape"], "keys": list(mouthshape.KEYS),
                           "covers_painted_mouth": bool(plan["cover"]),
                           **{k: round(plan[k], 5) for k in ("x", "z", "width", "closed", "open_down")}}
    arm.data.pose_position = "POSE"

    if bones:
        add_bones(arm, bones)
    for name, boxes in builds:
        made = part_object(name, arm, boxes, meshes)
        if name == "BFS_lids":
            made["bfs_hidden_at_rest"] = True            # the quality gate expects this
        report["objects"].append(name)
    if mesh_lids:
        found, lash, skin_rgb = mesh_lids
        _, per_eye = lid_mesh.build(arm, head, meshes, face_map, found,
                                    lambda: material("BFS_lid", skin_rgb), lash, GAP)
        report["lids"] = {"type": "mesh", "eyes": per_eye}
        report["objects"].append("BFS_lids")
    report["bones_added"] = sorted(bones)

    if opts["glow-pulse"] and glow_materials:
        hz = float(opts["glow-pulse"])
        if not 0.05 <= hz <= 8.0:
            raise SystemExit("--glow-pulse is 0.05 to 8 Hz")
        scene = bpy.context.scene
        last = max(scene.frame_end, 48)
        for mat in glow_materials:
            socket = next(n for n in mat.node_tree.nodes if n.type == "EMISSION").inputs["Strength"]
            base = socket.default_value
            for f in range(1, last + 1):
                socket.default_value = base * (0.75 + 0.25 * math.sin(2 * math.pi * hz * (f - 1) / 24.0))
                socket.keyframe_insert("default_value", frame=f)
        report["glow_pulse_hz"] = hz

    arm["bfs_face_map"] = json.dumps({k: face_map.get(k) for k in ("head_box", "eyes", "mouth", "shape_keys_aligned")})
    report["saved"] = str(saveguard.safe_save_as(out))
    if report_path:
        saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_FACE_PARTS_OK", json.dumps({"parts": opts["parts"], "saved": report["saved"]}))


if __name__ == "__main__":        # hair_physics.py uses the part builders from here
    main()
