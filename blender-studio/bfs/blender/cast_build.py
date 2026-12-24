"""The Blender side of bfs\\cast.py: read a character's facts, dress it in 3D hair and details, copy it, line it up.

    blender -b --python cast_build.py -- --mode facts|dress|copy|lineup --params <json> --report <json>

Hair and details are real meshes with soft edges and strand or cloth textures, each parented to one bone at rest so it
follows that bone. Characters are only read; dress and copy save NEW files through bfs.saveguard.
"""

import json
import math
import random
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
from mathutils import Matrix, Vector  # noqa: E402

from bfs import saveguard  # noqa: E402
import groom_mesh  # noqa: E402

HEAD_LOW, HEAD_TOP, HALF = 1.35, 1.828, 0.253          # the blocky head at rest (metres)
OUT = 0.016                                            # how far hair starts outside the head (clear of the hat layer)


def arm_object():
    return next(o for o in bpy.data.objects if o.type == "ARMATURE")


def skin_image():
    found = [i for i in bpy.data.images if i.size[0] == i.size[1] and i.size[0] in (64, 128, 256, 512)
             and "_surfaces" not in i.name and "_scalp" not in i.name]       # data maps are not the skin
    if not found:
        raise SystemExit("the character holds no skin picture")
    return max(found, key=lambda i: i.users)


def facts(params, report):
    bpy.ops.wm.open_mainfile(filepath=params["blend"])
    image = skin_image()
    w, h = image.size
    data = np.empty(w * h * 4, dtype=np.float32)
    image.pixels.foreach_get(data)
    rgba = (np.clip(data.reshape(h, w, 4)[::-1], 0, 1) * 255 + 0.5).astype(np.uint8)
    pixels = str(Path(report).with_suffix(".npy"))
    saveguard.check_write_path(pixels)
    np.save(pixels, rgba)
    k = w // 64
    hat = int((rgba[0:16 * k, 32 * k:64 * k, 3] > 127).sum() // (k * k))
    hair = sum(len(o.data.vertices) for o in bpy.data.objects if o.type == "MESH" and o.get("bfs_part") == "hair")
    hair += sum(len(o.data.attributes["position"].data) for o in bpy.data.objects if o.type == "CURVES" and o.get("bfs_part") == "hair")
    pieces = {o.get("bfs_piece") or o.name for o in bpy.data.objects
              if o.type == "MESH" and o.get("bfs_part") in ("accessory", "detail")}
    return {"skin_pixels": pixels, "face": [o.name for o in bpy.data.objects if o.name.startswith("BFS_")],
            "hair_verts": hair, "hat_verts": hat, "detail_pieces": len(pieces),
            "eyes_closed": bool(arm_object().get("bfs_eyes_closed", False))}


# ------------------------------------------------------------------ materials and shapes

def linear(rgb):
    out = []
    for v in rgb:
        v = max(0.0, min(1.0, v / 255.0))
        out.append(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
    return out


def textured(name, low, high, stretch=(16.0, 16.0, 3.0), rough=0.55, metal=0.0, bump=0.12):
    """A surface in two shades streaked by noise: strands for hair, weave for cloth."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nodes, links = m.node_tree.nodes, m.node_tree.links
    shader = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    coords = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = stretch
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 2.2
    noise.inputs["Detail"].default_value = 3.0
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.34, 0.68
    ramp.color_ramp.elements[0].color = (*linear(low), 1.0)
    ramp.color_ramp.elements[1].color = (*linear(high), 1.0)
    relief = nodes.new("ShaderNodeBump")
    relief.inputs["Strength"].default_value = bump
    relief.inputs["Distance"].default_value = 0.01
    links.new(coords.outputs["Object"], mapping.inputs["Vector"])
    links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], shader.inputs["Base Color"])
    links.new(noise.outputs["Fac"], relief.inputs["Height"])
    links.new(relief.outputs["Normal"], shader.inputs["Normal"])
    shader.inputs["Roughness"].default_value = rough
    shader.inputs["Metallic"].default_value = metal
    return m


def mesh_object(name, verts, faces, material, bevel=0.006):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(v) for v in verts], [], faces)
    mesh.update()
    ob = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(ob)
    mesh.materials.append(material)
    if bevel:
        mod = ob.modifiers.new("EDGE", "BEVEL")
        mod.width, mod.segments = bevel, 2
    return ob


BOX_FACES = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]


def block(name, centre, size, material, turn=(0.0, 0.0, 0.0), bevel=0.006):
    """A box whose origin is its own centre."""
    x, y, z = (s / 2 for s in size)
    verts = [(-x, -y, -z), (x, -y, -z), (x, y, -z), (-x, y, -z), (-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z)]
    ob = mesh_object(name, verts, BOX_FACES, material, min(bevel, min(size) / 3))
    ob.location = centre
    ob.rotation_euler = tuple(math.radians(a) for a in turn)
    return ob


# ------------------------------------------------------------------ clothing in three dimensions

def cutout(name, outline, y, thick, material):
    """A piece of cloth cut to `outline` [(x, z)], lying flat at depth `y` and `thick` metres proud."""
    n = len(outline)
    area = sum(outline[i][0] * outline[(i + 1) % n][1] - outline[(i + 1) % n][0] * outline[i][1] for i in range(n))
    ring = list(outline) if area > 0 else list(reversed(outline))
    verts = [(x, y - thick, z) for x, z in ring] + [(x, y, z) for x, z in ring]
    faces = [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))]
    faces += [(i, i + n, (i + 1) % n + n, (i + 1) % n) for i in range(n)]
    return mesh_object(name, verts, faces, material, 0.003)


def body_extent(meshes, test):
    pts = [o.matrix_world @ v.co for o in meshes for v in o.data.vertices]
    pts = [p for p in pts if test(p)]
    if not pts:
        return None
    return [(min(p[i] for p in pts), max(p[i] for p in pts)) for i in range(3)]


def details(look, meshes, arm):
    outfit = look["outfit"]
    main, second, accent = outfit["main"], outfit["second"], outfit["accent"]
    shade = lambda c, f: [min(255.0, v * f) for v in c]
    cloth = lambda name, c: textured(f"DET_{name}", shade(c, 0.78), shade(c, 1.12), (60.0, 60.0, 60.0), 0.8, 0.0, 0.2)
    metal = textured("DET_metal", (150, 140, 118), (232, 220, 186), (40.0, 4.0, 40.0), 0.28, 0.85, 0.05)
    leather = textured("DET_leather", shade(outfit["boots"], 0.7), shade(outfit["boots"], 1.2), (30.0, 30.0, 30.0), 0.45, 0.0, 0.25)
    made = []

    def put(piece, bone, ob):
        ob["bfs_part"], ob["bfs_piece"] = "detail", piece
        made.append((ob, bone))

    front = -0.142
    wanted = look.get("details", [])
    if "collar" in wanted:                  # two turned-down points at the neck and a stand behind
        m = cloth("collar", second)
        for side in (-1, 1):
            put("collar", "chest", cutout(f"DET_collar{side}", [(side * 0.012, 1.338), (side * 0.135, 1.352), (side * 0.118, 1.292),
                                                              (side * 0.062, 1.262)], front - 0.002, 0.012, m))
        put("collar", "chest", block("DET_collar_back", (0.0, 0.137, 1.328), (0.24, 0.016, 0.042), m))
    if "lapels" in wanted:                  # the jacket's folded edges, lying on the chest in a V
        m = cloth("lapel", shade(main, 1.45))
        for side in (-1, 1):
            put("lapels", "chest", cutout(f"DET_lapel{side}", [(side * 0.135, 1.322), (side * 0.178, 1.252), (side * 0.142, 1.232),
                                                             (side * 0.166, 1.2), (side * 0.036, 1.015), (side * 0.028, 1.05),
                                                             (side * 0.095, 1.3)], front + 0.001, 0.01, m))
    if "buttons" in wanted:
        for n, z in enumerate((1.14, 1.04, 0.94, 0.85)):
            put("buttons", "chest" if z > 1.07 else "spine", block(f"DET_button{n}", (0.0, front - 0.006, z), (0.036, 0.022, 0.036), metal, (0, 45, 0), 0.012))
    if "zip" in wanted:
        for n, (z, tall, bone) in enumerate(((1.18, 0.24, "chest"), (0.93, 0.24, "spine"))):
            put("zip", bone, block(f"DET_zip{n}", (0.0, front - 0.002, z), (0.018, 0.012, tall), metal, bevel=0.003))
        put("zip", "chest", block("DET_zip_pull", (0.006, front - 0.014, 1.27), (0.028, 0.012, 0.062), metal, (0, 8, 0), 0.005))
    if "belt" in wanted:
        m = textured("DET_belt", (28, 20, 16), (64, 46, 32), (30.0, 30.0, 30.0), 0.5)
        for n, (centre, size) in enumerate((((0.0, front, 0.785), (0.52, 0.02, 0.062)), ((0.0, 0.142, 0.785), (0.52, 0.02, 0.062)),
                                           ((-0.262, 0.0, 0.785), (0.02, 0.30, 0.062)), ((0.262, 0.0, 0.785), (0.02, 0.30, 0.062)))):
            put("belt", "hips", block(f"DET_belt{n}", centre, size, m))
        put("belt", "hips", block("DET_buckle", (0.0, front - 0.016, 0.785), (0.085, 0.018, 0.078), metal, bevel=0.008))
    if "pockets" in wanted:
        m = cloth("pocket", shade(main, 0.86))
        for side in (-1, 1):
            put("pockets", "spine", block(f"DET_pocket{side}", (side * 0.14, front - 0.001, 0.9), (0.135, 0.018, 0.105), m))
            put("pockets", "spine", block(f"DET_flap{side}", (side * 0.14, front - 0.009, 0.952), (0.145, 0.014, 0.028), cloth(f"flap{side}", accent)))
    if "hood" in wanted:
        put("hood", "chest", block("DET_hood", (0.0, 0.19, 1.265), (0.38, 0.1, 0.15), cloth("hood", second), (22, 0, 0), 0.045))
    if "badge" in wanted:
        put("badge", "chest", block("DET_badge", (0.135, front - 0.004, 1.19), (0.072, 0.018, 0.072), metal, (0, 45, 0), 0.01))
        put("badge", "chest", block("DET_badge_core", (0.135, front - 0.015, 1.19), (0.034, 0.012, 0.034), cloth("badge", accent), (0, 45, 0)))
    for side, bone_side in ((1, "L"), (-1, "R")):
        if "cuffs" in wanted:                     # a band round the wrist, laid out in the forearm bone's own axes
            bone = arm.data.bones[f"forearm.{bone_side}"]
            # the bone's own roll sits at 45 degrees to the block arm: use axes flat with the arm's faces instead
            head, tail = arm.matrix_world @ bone.head_local, arm.matrix_world @ bone.tail_local
            along_arm = (tail - head).normalized()
            across = along_arm.cross(Vector((0.0, 1.0, 0.0))).normalized()
            deep = across.cross(along_arm).normalized()
            frame = Matrix(((across.x, along_arm.x, deep.x, head.x), (across.y, along_arm.y, deep.y, head.y),
                            (across.z, along_arm.z, deep.z, head.z), (0.0, 0.0, 0.0, 1.0)))
            local = []
            for o in meshes:
                group = o.vertex_groups.get(bone.name)
                if group is None or "bridges" in o.name:
                    continue
                for v in o.data.vertices:
                    if any(g.group == group.index and g.weight > 0.5 for g in v.groups):
                        local.append(frame.inverted() @ (o.matrix_world @ v.co))
            if local:
                x0, x1 = min(p.x for p in local), max(p.x for p in local)
                z0, z1 = min(p.z for p in local), max(p.z for p in local)
                along = max(p.y for p in local) - 0.045
                m = cloth(f"cuff{bone_side}", accent)
                for n, (centre, size) in enumerate(((((x0 + x1) / 2, along, z1 + 0.005), (x1 - x0 + 0.028, 0.06, 0.016)),
                                                    (((x0 + x1) / 2, along, z0 - 0.005), (x1 - x0 + 0.028, 0.06, 0.016)),
                                                    ((x1 + 0.005, along, (z0 + z1) / 2), (0.016, 0.06, z1 - z0 + 0.01)),
                                                    ((x0 - 0.005, along, (z0 + z1) / 2), (0.016, 0.06, z1 - z0 + 0.01)))):
                    ob = block(f"DET_cuff{bone_side}{n}", (0.0, 0.0, 0.0), size, m, bevel=0.005)
                    bpy.context.view_layer.update()
                    ob.matrix_world = frame @ Matrix.Translation(centre)
                    put(f"cuff{bone_side}", f"forearm.{bone_side}", ob)
        if "soles" in wanted:
            foot = body_extent(meshes, lambda p: p.z < 0.07 and p.x * side > 0.005)
            if foot:
                (x0, x1), (y0, y1), (z0, _) = foot
                put(f"sole{bone_side}", f"foot.{bone_side}", block(f"DET_sole{bone_side}", ((x0 + x1) / 2, (y0 + y1) / 2 - 0.012, z0 + 0.019),
                                                                  (x1 - x0 + 0.014, y1 - y0 + 0.048, 0.038), leather, bevel=0.012))
                put(f"sole{bone_side}", f"foot.{bone_side}", block(f"DET_lace{bone_side}", ((x0 + x1) / 2, y0 - 0.004, z0 + 0.09),
                                                                  ((x1 - x0) * 0.6, 0.018, 0.018), metal, bevel=0.004))
    return made


def pixel_hair(look, meshes, seed=1):
    """The raised hair pixels of a blocky look: one small box a pixel (bfs.pixelhair), each wearing its own pixel of
    the skin picture, with a fine grain so it reads as texture and not flat plastic."""
    from bfs import pixelhair, skindetail
    image = groom_mesh.skin_picture()
    if image is None:
        raise SystemExit("no skin picture on this character")
    mat = bpy.data.materials.new(f"HAIR_pixels_{look['name']}")
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    shader = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    picture = nodes.new("ShaderNodeTexImage")
    picture.image, picture.interpolation = image, "Closest"
    where = nodes.new("ShaderNodeUVMap")
    where.uv_map = "pin"
    links.new(where.outputs["UV"], picture.inputs["Vector"])
    place = nodes.new("ShaderNodeTexCoord")
    fine = nodes.new("ShaderNodeTexNoise")
    fine.inputs["Scale"].default_value = 140.0
    links.new(place.outputs["Object"], fine.inputs["Vector"])
    shade = nodes.new("ShaderNodeMapRange")
    shade.inputs["From Min"].default_value, shade.inputs["From Max"].default_value = 0.3, 0.7
    shade.inputs["To Min"].default_value, shade.inputs["To Max"].default_value = 0.82, 1.14
    links.new(fine.outputs["Fac"], shade.inputs["Value"])
    mixed = nodes.new("ShaderNodeVectorMath")
    mixed.operation = "SCALE"
    links.new(picture.outputs["Color"], mixed.inputs[0])
    links.new(shade.outputs["Result"], mixed.inputs["Scale"])
    links.new(mixed.outputs["Vector"], shader.inputs["Base Color"])
    shader.inputs["Roughness"].default_value = 0.72
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = 0.35, 0.004
    links.new(fine.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], shader.inputs["Normal"])
    corners = {(f["face"]): (f["x"], f["y"]) for f in skindetail.faces(True) if f["part"] == "head" and f["layer"] == "base"}
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("pin")
    gear = [a["item"] for a in look.get("accessories", [])]
    for box in pixelhair.boxes(look["hair"]["style"], look.get("forehead", "medium"), seed, gear):
        x, y = corners[box["face"]]
        pin = ((x + box["u"] + 0.5) / 64.0, 1.0 - (y + box["v"] + 0.5) / 64.0)
        made = bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation(box["centre"])
                                     @ Matrix.Diagonal((*box["size"], 1.0)))
        for face in {f for v in made["verts"] for f in v.link_faces}:
            for loop in face.loops:
                loop[uv].uv = pin
    mesh = bpy.data.meshes.new(f"HAIR_pixels_{look['name']}")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mat)
    ob = bpy.data.objects.new(f"HAIR_pixels_{look['name']}", mesh)
    bpy.context.scene.collection.objects.link(ob)
    soft = ob.modifiers.new("soft", "BEVEL")
    soft.width, soft.segments = 0.0025, 2
    ob["bfs_part"] = "hair"
    return [ob]


def attach(ob, arm, bone):
    bpy.context.view_layer.update()
    world = ob.matrix_world.copy()
    ob.parent, ob.parent_type, ob.parent_bone = arm, "BONE", bone
    bpy.context.view_layer.update()
    ob.matrix_world = world


def surfaces(meshes, path):
    """Give skin, cloth and leather their own finish from the surface map (R roughness, G skin, B cloth, A leather):
    subsurface under skin, a weave and soft sheen on cloth, grain and gloss on leather."""
    image = bpy.data.images.load(path)
    image.colorspace_settings.name = "Non-Color"
    image.alpha_mode = "CHANNEL_PACKED"
    image.pack()
    done = set()
    for ob in meshes:
        for slot in ob.material_slots:
            m = slot.material
            if not m or m.name in done or not m.use_nodes:
                continue
            nodes, links = m.node_tree.nodes, m.node_tree.links
            shader = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
            if shader is None:
                continue
            done.add(m.name)
            data = nodes.new("ShaderNodeTexImage")
            data.image, data.interpolation = image, "Closest"
            parts = nodes.new("ShaderNodeSeparateColor")
            links.new(data.outputs["Color"], parts.inputs[0])
            links.new(parts.outputs["Red"], shader.inputs["Roughness"])
            under = nodes.new("ShaderNodeMath")
            under.operation = "MULTIPLY"
            under.inputs[1].default_value = 0.45
            links.new(parts.outputs["Green"], under.inputs[0])
            links.new(under.outputs[0], shader.inputs["Subsurface Weight"])
            shader.inputs["Subsurface Scale"].default_value = 0.012
            shader.inputs["Subsurface Radius"].default_value = (1.0, 0.45, 0.25)
            sheen = nodes.new("ShaderNodeMath")
            sheen.operation = "MULTIPLY"
            sheen.inputs[1].default_value = 0.35
            links.new(parts.outputs["Blue"], sheen.inputs[0])
            links.new(sheen.outputs[0], shader.inputs["Sheen Weight"])
            shader.inputs["Sheen Roughness"].default_value = 0.4
            shader.inputs["Coat Roughness"].default_value = 0.22
            gloss = nodes.new("ShaderNodeMath")
            gloss.operation = "MULTIPLY"
            gloss.inputs[1].default_value = 0.35
            links.new(data.outputs["Alpha"], gloss.inputs[0])
            links.new(gloss.outputs[0], shader.inputs["Coat Weight"])
            coords = nodes.new("ShaderNodeTexCoord")
            heights = []
            for kind, scale, strength, mask in (("weave", 210.0, 0.45, parts.outputs["Blue"]),
                                                ("grain", 75.0, 0.8, data.outputs["Alpha"]),
                                                ("pores", 140.0, 0.22, parts.outputs["Green"])):
                if kind == "weave_off":
                    pattern = nodes.new("ShaderNodeTexWave")
                    pattern.wave_type = "BANDS"
                    pattern.bands_direction = "Z"
                    pattern.inputs["Scale"].default_value = scale / 6.0
                    across = nodes.new("ShaderNodeTexWave")
                    across.wave_type = "BANDS"
                    across.bands_direction = "X"
                    across.inputs["Scale"].default_value = scale / 6.0
                    links.new(coords.outputs["Object"], across.inputs["Vector"])
                    links.new(coords.outputs["Object"], pattern.inputs["Vector"])
                    both = nodes.new("ShaderNodeMath")
                    both.operation = "MULTIPLY"
                    links.new(pattern.outputs["Fac"], both.inputs[0])
                    links.new(across.outputs["Fac"], both.inputs[1])
                    out = both.outputs[0]
                else:
                    pattern = nodes.new("ShaderNodeTexVoronoi" if kind == "grain" else "ShaderNodeTexNoise")
                    pattern.inputs["Scale"].default_value = 340.0 if kind == "weave" else scale     # cloth: fine, even grain
                    links.new(coords.outputs["Object"], pattern.inputs["Vector"])
                    out = pattern.outputs["Distance" if kind == "grain" else "Fac"]
                times = nodes.new("ShaderNodeMath")
                times.operation = "MULTIPLY"
                links.new(out, times.inputs[0])
                share = nodes.new("ShaderNodeMath")
                share.operation = "MULTIPLY"
                share.inputs[1].default_value = strength
                links.new(mask, share.inputs[0])
                links.new(share.outputs[0], times.inputs[1])
                heights.append(times.outputs[0])
            total = nodes.new("ShaderNodeMath")
            total.operation = "ADD"
            links.new(heights[0], total.inputs[0])
            links.new(heights[1], total.inputs[1])
            final = nodes.new("ShaderNodeMath")
            final.operation = "ADD"
            links.new(total.outputs[0], final.inputs[0])
            links.new(heights[2], final.inputs[1])
            bump = nodes.new("ShaderNodeBump")
            bump.inputs["Strength"].default_value = 0.55
            bump.inputs["Distance"].default_value = 0.004
            links.new(final.outputs[0], bump.inputs["Height"])
            links.new(bump.outputs["Normal"], shader.inputs["Normal"])
    return sorted(done)


def dress(params, report):
    look = params["look"]
    bpy.ops.wm.open_mainfile(filepath=params["blend"])
    arm = arm_object()
    was = arm.data.pose_position
    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and o.name.startswith("CHR-")]
    rng = random.Random(sum(map(ord, look["name"])))
    clothes = details(look, meshes, arm)
    blocky = look.get("style") == "blocky"
    locks = pixel_hair(look, meshes) if blocky else [] if look["hair"]["style"] == "none" else groom_mesh.build(arm, look["hair"]["style"], look["hair"]["colour"],
                                                                             rng.randrange(1, 999), fluff=float(look["hair"].get("fluff", 0.6)),
                                                                             hair=look["hair"])
    for ob in locks:
        attach(ob, arm, "head")
    for ob, bone in clothes:
        attach(ob, arm, bone)
    for o in bpy.data.objects:
        if o.get("bfs_hidden_at_rest"):          # shut lids wait inside the face until a blink is keyed
            o.hide_render = True
    if params.get("surfaces"):
        surfaces(meshes, params["surfaces"])
    arm.data.pose_position = was
    arm["bfs_look"] = look["name"]
    arm["bfs_eyes_closed"] = bool(params.get("closed"))
    saveguard.safe_save_as(params["out"])
    return {"hair": len(locks), "details": len(clothes), "saved": params["out"]}


def copy(params, report):
    bpy.ops.wm.open_mainfile(filepath=params["blend"])
    saveguard.safe_save_as(params["out"])
    return {"saved": params["out"]}


def lineup(params, report):
    import figures
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    count = len(params["blends"])
    gap = 1.45
    for i, blend in enumerate(params["blends"]):
        figures.place(blend, f"c{i}", at=((i - (count - 1) / 2) * gap, 0.0, 0.0), turn=14.0)
    floor = textured("LINE_floor", (70, 74, 84), (92, 96, 108), (1.0, 1.0, 1.0), 0.7)
    block("floor", (0, 0, -0.05), (40, 20, 0.1), floor, bevel=0)
    block("wall", (0, 3.0, 3), (40, 0.2, 8), textured("LINE_wall", (88, 92, 104), (104, 108, 120), (0.6, 0.6, 0.6), 0.9), bevel=0)
    for name, at, power, colour in (("key", (-4, -5, 5), 520, (1.0, 0.95, 0.88)), ("fill", (5, -4, 2.5), 160, (0.8, 0.86, 1.0)),
                                    ("rim", (2, 2.2, 3.6), 220, (0.85, 0.9, 1.0))):
        data = bpy.data.lights.new(name, "AREA")
        data.energy, data.size, data.color = power, 2.2, colour
        lamp = bpy.data.objects.new(name, data)
        scene.collection.objects.link(lamp)
        lamp.location = at
        lamp.rotation_euler = (Vector((0, 0, 1.1)) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
    cam_data = bpy.data.cameras.new("cam")
    cam_data.lens = 70
    cam = bpy.data.objects.new("cam", cam_data)
    scene.collection.objects.link(cam)
    wide = count * gap + 0.5
    distance = wide * cam_data.lens / 36.0
    cam.location = (0.0, -distance, 1.75)
    cam.rotation_euler = (Vector((0, 0, 1.02)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    world = bpy.data.worlds.new("w")
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.05, 0.055, 0.07, 1.0)
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 48
    scene.cycles.use_denoising = True
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = kind
            prefs.get_devices()
            for device in prefs.devices:
                device.use = device.type == kind
            scene.cycles.device = "GPU"
            break
        except TypeError:
            continue
    tall = int(round(2.35 / wide * 2400))
    scene.render.resolution_x, scene.render.resolution_y = 2400, max(600, tall)
    picture = Path(params["out"]).resolve()                  # a render: a new file under renders, checked by the caller
    if (REPO / "renders").resolve() not in picture.parents or picture.exists():
        raise SystemExit("the lineup picture is a new file under renders")
    picture.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(picture)
    scene.render.image_settings.file_format = "PNG"
    bpy.ops.render.render(write_still=True)
    return {"saved": params["out"], "characters": count}


MODES = {"facts": facts, "dress": dress, "copy": copy, "lineup": lineup}


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    opts = dict(zip((a.lstrip("-") for a in argv[0::2]), argv[1::2]))
    params = json.loads(Path(opts["params"]).read_text(encoding="utf-8"))
    out = MODES[opts["mode"]](params, opts["report"])
    saveguard.prepare_write(opts["report"]).write_text(json.dumps(out), encoding="utf-8")
    print("BFS_CAST_OK", json.dumps(out))


if __name__ == "__main__":
    main()
