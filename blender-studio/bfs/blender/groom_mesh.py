"""Hair meshes from bfs\\groom.py strands: smooth tapered locks over a dark under-layer, on the head bone, with physics.

    build(arm, style, colour, seed)    the hair on a character at rest (used by cast_build.py)
    settle_copy(mesh, groom, delta)    a posed set figure: the strands hang as gravity and the head demand (figures.py)
    animate(objects, arm, total, fps)  the take's actor: simulated on every frame as shape keys (take_build.py)
As a script: a head-shake test film of a character.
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

import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

from bfs import groom  # noqa: E402

RINGS, SIDES = 13, 8                       # cross-sections along a strand, points around each
TAPER = ((0.0, 0.72), (0.12, 1.0), (0.5, 0.94), (0.78, 0.66), (0.92, 0.36), (1.0, 0.04))
THICK = 0.40                               # a lock is this thick for its width


def linear(rgb):
    out = []
    for v in rgb:
        v = max(0.0, min(1.0, v / 255.0))
        out.append(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
    return out


def palette(colour):
    """Four root-to-tip colour pairs: under, base, light, shine."""
    c = [float(v) for v in colour]
    to = lambda k, add=0.0: [max(0.0, min(255.0, v * k + add)) for v in c]
    return [(to(0.42), to(0.68)), (to(0.56), to(0.92)), (to(0.68), to(1.08, 6)), (to(0.8), to(1.2, 22))]


def material(name, root, tip):
    """Dark at the root to light at the tip, with fine streaks running along the lock."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nodes, links = m.node_tree.nodes, m.node_tree.links
    shader = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    uv = nodes.new("ShaderNodeUVMap")
    uv.uv_map = "strand"
    parts = nodes.new("ShaderNodeSeparateXYZ")
    links.new(uv.outputs["UV"], parts.inputs[0])
    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (26.0, 1.3, 1.0)       # many thin streaks across, long ones along
    links.new(uv.outputs["UV"], mapping.inputs["Vector"])
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 1.0
    noise.inputs["Detail"].default_value = 4.0
    links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    mix = nodes.new("ShaderNodeMath")
    mix.operation = "MULTIPLY_ADD"
    mix.inputs[1].default_value = 0.85
    links.new(noise.outputs["Fac"], mix.inputs[0])
    centred = nodes.new("ShaderNodeMath")
    centred.operation = "SUBTRACT"
    centred.inputs[1].default_value = 0.42
    links.new(parts.outputs["Y"], mix.inputs[2])
    links.new(mix.outputs[0], centred.inputs[0])
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.02, 0.98
    ramp.color_ramp.elements[0].color = (*linear(root), 1.0)
    ramp.color_ramp.elements[1].color = (*linear(tip), 1.0)
    links.new(centred.outputs[0], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], shader.inputs["Base Color"])
    relief = nodes.new("ShaderNodeBump")
    relief.inputs["Strength"].default_value = 0.45
    relief.inputs["Distance"].default_value = 0.006
    links.new(noise.outputs["Fac"], relief.inputs["Height"])
    links.new(relief.outputs["Normal"], shader.inputs["Normal"])
    shader.inputs["Roughness"].default_value = 0.36
    shader.inputs["Coat Weight"].default_value = 0.25
    shader.inputs["Coat Roughness"].default_value = 0.18
    return m


def curve_points(points, count=RINGS):
    """A smooth run through the strand's points (Catmull-Rom), `count` places evenly in its parameter."""
    p = [Vector(v) for v in points]
    p = [p[0] * 2 - p[1], *p, p[-1] * 2 - p[-2]]
    out, spans = [], len(points) - 1
    for n in range(count):
        x = n / (count - 1) * spans
        i = min(spans - 1, int(x))
        t = x - i
        a, b, c, d = p[i], p[i + 1], p[i + 2], p[i + 3]
        out.append(0.5 * ((2 * b) + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3))
    return out


def taper(k):
    for (a, x), (b, y) in zip(TAPER, TAPER[1:]):
        if k <= b:
            return x + (y - x) * (k - a) / (b - a)
    return TAPER[-1][1]


def ring_vertices(points, width):
    """The strand's surface: RINGS rings of SIDES points, flat side turned away from the head."""
    path = curve_points(points)
    centre = Vector(groom.CENTRE)
    out, across_before = [], None
    for n, here in enumerate(path):
        along = (path[min(n + 1, RINGS - 1)] - path[max(n - 1, 0)]).normalized()
        outward = here - centre
        outward -= along * outward.dot(along)
        if outward.length < 1e-5:
            outward = along.orthogonal()
        across = along.cross(outward.normalized()).normalized()
        if across_before is not None and across.dot(across_before) < 0:
            across = -across
        across_before = across
        up = across.cross(along).normalized()
        share = taper(n / (RINGS - 1))
        w, t = width * share / 2, width * share * THICK / 2
        for s in range(SIDES):
            a = 2 * math.pi * s / SIDES
            out.append(here + across * (math.cos(a) * w) + up * (math.sin(a) * t))
    return out


def all_vertices(strands, points=None):
    out = []
    for i, s in enumerate(strands):
        out += ring_vertices(points[i] if points else s["points"], s["width"])
    return out


def strand_mesh(name, strands, materials):
    verts = all_vertices(strands)
    faces, shades, uvs = [], [], []
    for i, s in enumerate(strands):
        base = i * RINGS * SIDES
        shift = (i * 0.137) % 1.0
        for r in range(RINGS - 1):
            for k in range(SIDES):
                j = (k + 1) % SIDES
                faces.append((base + r * SIDES + k, base + r * SIDES + j, base + (r + 1) * SIDES + j, base + (r + 1) * SIDES + k))
                u0, u1 = shift + k / SIDES * 0.35, shift + (k + 1) / SIDES * 0.35
                v0, v1 = r / (RINGS - 1), (r + 1) / (RINGS - 1)
                uvs.append(((u0, v0), (u1, v0), (u1, v1), (u0, v1)))
                shades.append(s["shade"])
        for end, order, v in ((0, range(SIDES - 1, -1, -1), 0.0), (RINGS - 1, range(SIDES), 1.0)):
            faces.append(tuple(base + end * SIDES + k for k in order))
            uvs.append(tuple((shift, v) for _ in range(SIDES)))
            shades.append(s["shade"])
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(v) for v in verts], [], faces)
    mesh.update()
    for m in materials:
        mesh.materials.append(m)
    layer = mesh.uv_layers.new(name="strand")
    for poly, shade, uv in zip(mesh.polygons, shades, uvs):
        poly.material_index = shade
        poly.use_smooth = True
        for loop, value in zip(poly.loop_indices, uv):
            layer.data[loop].uv = value
    return mesh


def under_layer(name, mat):
    """A rounded dark shell over the crown, back and upper sides, so no skin shows between locks."""
    h, g = groom.HALF, 0.012
    plates = (((0.0, 0.02, groom.TOP + g / 2), (2 * h + 2 * g, 2 * h - 0.03, g + 0.014)),
              ((0.0, h + g / 2, 1.665), (2 * h + 2 * g, g + 0.012, 0.33)),
              ((-(h + g / 2), 0.075, 1.74), (g + 0.012, 0.37, 0.18)),
              ((h + g / 2, 0.075, 1.74), (g + 0.012, 0.37, 0.18)))
    out = []
    for n, (centre, size) in enumerate(plates):
        x, y, z = (s / 2 for s in size)
        verts = [(centre[0] + a * x, centre[1] + b * y, centre[2] + c * z) for c in (-1, 1) for b in (-1, 1) for a in (-1, 1)]
        faces = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (1, 3, 7, 5), (3, 2, 6, 7), (2, 0, 4, 6)]
        mesh = bpy.data.meshes.new(f"{name}{n}")
        mesh.from_pydata(verts, [], faces)
        mesh.update()
        mesh.materials.append(mat)
        layer = mesh.uv_layers.new(name="strand")
        for poly in mesh.polygons:
            for loop in poly.loop_indices:
                co = mesh.vertices[mesh.loops[loop].vertex_index].co
                layer.data[loop].uv = ((co.x + co.y) * 0.6, 0.15 + (co.z - 1.5) * 0.5)
        ob = bpy.data.objects.new(f"{name}{n}", mesh)
        bpy.context.scene.collection.objects.link(ob)
        bevel = ob.modifiers.new("EDGE", "BEVEL")
        bevel.width, bevel.segments = 0.011, 3
        out.append(ob)
    return out


def build(arm, style, colour, seed=3, kind="real", fluff=0.6, hair=None):
    """The hair objects of a style on a character at rest: the strands (one mesh) and the under-layer. `hair` holds
    the shaping of real hair (bfs.groom.shaping: type, density, thickness, length, parting, sweep, volume)."""
    if kind == "real":
        return real_build(arm, style, colour, seed, fluff, hair)
    if kind == "voxel":
        return voxel_build(arm, style, colour, seed)
    mats = [material(f"HAIR_{style}_m{i}", a, b) for i, (a, b) in enumerate(palette(colour))]
    strands = groom.style(style, seed)
    mesh = strand_mesh(f"HAIR_{style}_strands", strands, mats)
    ob = bpy.data.objects.new(f"HAIR_{style}_strands", mesh)
    bpy.context.scene.collection.objects.link(ob)
    ob["bfs_groom"] = json.dumps({"style": style, "strands": [{k: s[k] for k in ("points", "width", "shade", "stiff", "margin")}
                                                              for s in strands]})
    made = [ob, *under_layer(f"HAIR_{style}_under", mats[0])]
    for part in made:
        part["bfs_part"] = "hair"
    return made


# ------------------------------------------------------------------ voxel hair (the default)

CUBE_FACES = (((0, 2, 3, 1), (0, 0, -1)), ((4, 5, 7, 6), (0, 0, 1)), ((0, 1, 5, 4), (0, -1, 0)),
              ((1, 3, 7, 5), (1, 0, 0)), ((3, 2, 6, 7), (0, 1, 0)), ((2, 0, 4, 6), (-1, 0, 0)))


def voxel_vertices(stored, points=None):
    """Every voxel's corners, moved with its lock when `points` (per lock, head rest space) are given."""
    half = groom.CELL / 2 * 1.012                          # a hair over its cell, so no slit shows between cubes
    columns, out = stored["columns"], []
    for centre, lock, down in stored["cells"]:
        move = (0.0, 0.0, 0.0)
        if points is not None and lock >= 0:
            x = down * (groom.POINTS - 1)
            a = min(groom.POINTS - 2, int(x))
            t = x - a
            rest, now = columns[lock]["points"], points[lock]
            move = tuple((now[a][q] - rest[a][q]) * (1 - t) + (now[a + 1][q] - rest[a + 1][q]) * t for q in range(3))
        for dz in (-half, half):
            for dy in (-half, half):
                for dx in (-half, half):
                    out.append((centre[0] + dx + move[0], centre[1] + dy + move[1], centre[2] + dz + move[2]))
    return out


def voxel_material(name, colour):
    """Matte like the skin, with a faint grain inside each cube."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nodes, links = m.node_tree.nodes, m.node_tree.links
    shader = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    coords = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (95.0, 95.0, 34.0)
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 1.0
    links.new(coords.outputs["Object"], mapping.inputs["Vector"])
    links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.36, 0.66
    ramp.color_ramp.elements[0].color = (*linear([v * 0.9 for v in colour]), 1.0)
    ramp.color_ramp.elements[1].color = (*linear([min(255.0, v * 1.08 + 3) for v in colour]), 1.0)
    links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], shader.inputs["Base Color"])
    shader.inputs["Roughness"].default_value = 0.68
    return m


def voxel_build(arm, style, colour, seed=3):
    c = [float(v) for v in colour]
    shades = [[max(0.0, min(255.0, v * k + add)) for v in c] for k, add in ((0.55, 0), (0.74, 0), (0.92, 2), (1.08, 16))]
    mats = [voxel_material(f"HAIR_{style}_v{i}", s) for i, s in enumerate(shades)]
    cells = groom.voxel_plan(style, seed)
    columns, place = groom.voxel_columns(cells)
    shade = groom.voxel_shades(cells, seed)
    order = sorted(cells, key=lambda cell: (cell[2], cell[1], cell[0]))
    stored = {"voxel": True, "columns": columns, "cells": [[groom.centre_of(cell), *place[cell]] for cell in order]}
    verts = voxel_vertices(stored)
    faces, face_mats = [], []
    for n, cell in enumerate(order):
        for corners, step in CUBE_FACES:
            beside = (cell[0] + step[0], cell[1] + step[1], cell[2] + step[2])
            if groom.in_head(beside):
                continue
            other = cells.get(beside)
            if other is not None and other[0] == cells[cell][0]:
                continue                                   # a face between two cubes of one lock is never seen
            faces.append(tuple(n * 8 + k for k in corners))
            face_mats.append(shade[cell])
    mesh = bpy.data.meshes.new(f"HAIR_{style}_voxels")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    for m in mats:
        mesh.materials.append(m)
    for poly, index in zip(mesh.polygons, face_mats):
        poly.material_index = index
    ob = bpy.data.objects.new(f"HAIR_{style}_voxels", mesh)
    bpy.context.scene.collection.objects.link(ob)
    ob["bfs_groom"] = json.dumps(stored)
    ob["bfs_part"] = "hair"
    return [ob]


def posed_vertices(stored, locks):
    """The mesh's vertices when the swinging locks are at `locks` (head rest space)."""
    if stored.get("voxel"):
        return voxel_vertices(stored, locks)
    return all_vertices(stored["strands"], locks)


# ------------------------------------------------------------------ real hair (the default)

ROOT_RADIUS, TIP_RADIUS = 0.00105, 0.00012      # metres, on a head half a metre wide


def hair_shader(name, colour, product="none"):
    """Blender's hair shading with each hair a little lighter or darker than the next."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nodes, links = m.node_tree.nodes, m.node_tree.links
    nodes.clear()
    output = nodes.new("ShaderNodeOutputMaterial")
    shader = nodes.new("ShaderNodeBsdfHairPrincipled")
    shader.parametrization = "COLOR"
    info = nodes.new("ShaderNodeHairInfo")
    ramp = nodes.new("ShaderNodeValToRGB")
    made = groom.PRODUCTS[product]
    c = [float(v) * made["tone"] for v in colour]
    stops = ((0.0, 0.62), (0.45, 0.9), (0.8, 1.05), (1.0, 1.22))
    ramp.color_ramp.elements[0].position = stops[0][0]
    ramp.color_ramp.elements[0].color = (*linear([v * stops[0][1] for v in c]), 1.0)
    ramp.color_ramp.elements[1].position = stops[-1][0]
    ramp.color_ramp.elements[1].color = (*linear([min(255.0, v * stops[-1][1]) for v in c]), 1.0)
    for position, k in stops[1:-1]:
        element = ramp.color_ramp.elements.new(position)
        element.color = (*linear([min(255.0, v * k) for v in c]), 1.0)
    links.new(info.outputs["Random"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], shader.inputs["Color"])
    shader.inputs["Roughness"].default_value = made["gloss"]
    shader.inputs["Radial Roughness"].default_value = min(0.7, made["gloss"] + 0.1)
    shader.inputs["Random Roughness"].default_value = 0.2
    links.new(shader.outputs[0], output.inputs["Surface"])
    return m


def write_curves(curves, points):
    curves.attributes["position"].data.foreach_set("vector", [c for p in points for c in p])
    curves.update_tag()


def real_build(arm, style, colour, seed=3, fluff=0.6, hair=None):
    settings = groom.shaping(style, hair)
    made, guides = groom.hairs(style, seed, fluff=fluff, hair=settings)
    count = len(made[0]["points"])
    curves = bpy.data.hair_curves.new(f"HAIR_{style}_curves")
    curves.add_curves([count] * len(made))
    points = [p for h in made for p in h["points"]]
    write_curves(curves, points)
    radius = curves.attributes.get("radius") or curves.attributes.new("radius", "FLOAT", "POINT")
    wide = groom.THICKNESS[settings["thickness"]]
    thick = [wide * (ROOT_RADIUS + (TIP_RADIUS - ROOT_RADIUS) * (i / (count - 1)) ** 1.4) for i in range(count)]
    radius.data.foreach_set("value", thick * len(made))
    curves.materials.append(hair_shader(f"HAIR_{style}_hair", colour, settings["product"]))
    ob = bpy.data.objects.new(f"HAIR_{style}_curves", curves)
    bpy.context.scene.collection.objects.link(ob)
    ob["bfs_groom"] = json.dumps({"curves": True, "count": count, "shaping": settings,
                                  "guides": [{k: g[k] for k in ("points", "width", "stiff", "margin")} for g in guides],
                                  "owners": [h["lock"] for h in made], "ats": [[round(a, 3) for a in h["at"]] for h in made]})
    ob["bfs_part"] = "hair"
    return [ob]


def rest_of(curves):
    flat = [0.0] * (len(curves.attributes["position"].data) * 3)
    curves.attributes["position"].data.foreach_get("vector", flat)
    return [flat[i:i + 3] for i in range(0, len(flat), 3)]


def move_curves(curves, data, rest, guides_world, delta):
    """Write a curves object's hairs for lock shapes given in the world."""
    back = delta.inverted()
    now = [[list(back @ Vector(p)) for p in run] for run in guides_world]
    owners = [o for o in data["owners"] for _ in range(data.get("count", groom.HAIR_POINTS))]
    ats = [a for row in data["ats"] for a in row]
    write_curves(curves, groom.moved_hairs(rest, owners, ats, [g["points"] for g in data["guides"]], now))


def pose_of(delta):
    """(rotation rows, translation) for bfs.groom from a 4x4 matrix taking rest space to the world."""
    return ([[delta[i][j] for j in range(3)] for i in range(3)], [delta[0][3], delta[1][3], delta[2][3]])


def head_delta(arm):
    head = arm.pose.bones["head"]
    return arm.matrix_world @ head.matrix @ head.bone.matrix_local.inverted()


def coords(stored, world, delta):
    """Simulated world points as the flat vertex list of a mesh that stays in head rest space."""
    back = delta.inverted()
    local = [[list(back @ Vector(p)) for p in pts] for pts in world]
    return [c for v in posed_vertices(stored, local) for c in v]


def settle_copy(mesh, stored, delta):
    """A set figure's own copy of the hair mesh, draped for the pose it stands in."""
    data = json.loads(stored)
    if data.get("curves"):
        head = pose_of(delta)
        move_curves(mesh, data, rest_of(mesh), [groom.settle(g, head) for g in data["guides"]], delta)
        return True
    locks = data["columns"] if data.get("voxel") else data["strands"]
    expected = len(data["cells"]) * 8 if data.get("voxel") else len(locks) * RINGS * SIDES
    if len(mesh.vertices) != expected:
        return False
    head = pose_of(delta)
    mesh.vertices.foreach_set("co", coords(data, [groom.settle(s, head) for s in locks], delta))
    mesh.update()
    return True


def animate(objects, arm, total, fps):
    """Hair physics over the take: one shape key a frame for every strand mesh among `objects`."""
    hair = [o for o in objects if o.type in ("MESH", "CURVES") and "bfs_groom" in o]
    if not hair:
        return 0
    scene = bpy.context.scene
    now = scene.frame_current
    deltas = []
    for f in range(1, total + 1):
        scene.frame_set(f)
        deltas.append(head_delta(arm).copy())
    poses = [pose_of(d) for d in deltas]
    for ob in hair:
        data = json.loads(ob["bfs_groom"])
        if data.get("curves"):                      # curves have no shape keys: the shapes wait for apply_frame
            runs = [groom.simulate(g, poses, fps) for g in data["guides"]]
            ob["bfs_groom_frames"] = json.dumps({"deltas": [[list(r) for r in d] for d in deltas],
                                                 "runs": [[[[round(c, 4) for c in p] for p in run[f]] for run in runs] for f in range(total)]})
            ob.data["bfs_rest"] = json.dumps(rest_of(ob.data))
            continue
        runs = [groom.simulate(s, poses, fps) for s in (data["columns"] if data.get("voxel") else data["strands"])]
        ob.shape_key_add(name="Basis", from_mix=False)
        for f in range(total):
            key = ob.shape_key_add(name=f"groom{f + 1}", from_mix=False)
            key.data.foreach_set("co", coords(data, [run[f] for run in runs], deltas[f]))
            for frame, value in ((f, 0.0), (f + 1, 1.0), (f + 2, 0.0)):
                if 1 <= frame <= total:
                    key.value = value
                    key.keyframe_insert("value", frame=frame)
    scene.frame_set(now)
    return len(hair)


def apply_frame(scene, frame):
    """Before a frame is rendered: put every simulated curves hair where it is at that frame."""
    for ob in scene.objects:
        if ob.type != "CURVES" or "bfs_groom_frames" not in ob:
            continue
        data, baked = json.loads(ob["bfs_groom"]), json.loads(ob["bfs_groom_frames"])
        n = max(0, min(len(baked["runs"]) - 1, frame - 1))
        move_curves(ob.data, data, json.loads(ob.data["bfs_rest"]), baked["runs"][n], Matrix(baked["deltas"][n]))


def mask_materials(mask_file):
    """Every hair shows flat red, the painted scalp flat green, all else black: the second pictures of a seam check."""
    mask = bpy.data.images.load(str(mask_file))
    mask.colorspace_settings.name = "Non-Color"
    for m in bpy.data.materials:
        if not m.use_nodes:
            continue
        nodes, links = m.node_tree.nodes, m.node_tree.links
        output = next((n for n in nodes if n.type == "OUTPUT_MATERIAL"), None)
        if output is None:
            continue
        glow = nodes.new("ShaderNodeEmission")
        if m.name.startswith("HAIR_"):
            glow.inputs["Color"].default_value = (1.0, 0.0, 0.0, 1.0)
        elif "skin" in m.name.lower():
            picture = nodes.new("ShaderNodeTexImage")
            picture.image, picture.interpolation = mask, "Closest"
            links.new(picture.outputs["Color"], glow.inputs["Color"])
        else:
            glow.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)
        links.new(glow.outputs[0], output.inputs["Surface"])


def portrait(blend, out, mask_file=None):
    """Close-up pictures of a character's head from the front, three quarters and the side (Cycles)."""
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    scene = bpy.context.scene
    for o in list(scene.objects):
        if o.type in ("LIGHT", "CAMERA"):
            bpy.data.objects.remove(o)
    for name, at, power, colour in (("key", (-1.8, -2.4, 3.0), 90, (1.0, 0.94, 0.86)), ("rim", (1.9, 1.7, 2.7), 150, (0.72, 0.83, 1.0)),
                                    ("fill", (2.4, -1.8, 1.5), 26, (0.9, 0.92, 1.0))):
        data = bpy.data.lights.new(name, "AREA")
        data.energy, data.size, data.color = power, 1.1, colour
        lamp = bpy.data.objects.new(name, data)
        scene.collection.objects.link(lamp)
        lamp.location = at
        lamp.rotation_euler = (Vector((0, 0, 1.58)) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
    data = bpy.data.cameras.new("cam")
    data.lens = 90
    cam = bpy.data.objects.new("cam", data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    world = bpy.data.worlds.new("w")
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.05, 0.056, 0.072, 1.0)
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 96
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
    scene.render.resolution_x = scene.render.resolution_y = 800
    scene.render.image_settings.file_format = "PNG"
    out.mkdir(parents=True, exist_ok=True)
    for n, angle in enumerate((0.0, 40.0, 100.0)):
        a = math.radians(angle)
        cam.location = (2.35 * math.sin(a), -2.35 * math.cos(a), 1.72)
        cam.rotation_euler = (Vector((0.0, 0.0, 1.56)) - cam.location).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = str(out / f"view_{n}.png")
        bpy.ops.render.render(write_still=True)
    if mask_file:
        mask_materials(mask_file)
        scene.cycles.samples = 4
        scene.cycles.use_denoising = False
        scene.view_settings.view_transform = "Standard"
        world.node_tree.nodes["Background"].inputs[0].default_value = (0, 0, 0, 1)
        for n, angle in enumerate((0.0, 40.0, 100.0)):
            a = math.radians(angle)
            cam.location = (2.35 * math.sin(a), -2.35 * math.cos(a), 1.72)
            cam.rotation_euler = (Vector((0.0, 0.0, 1.56)) - cam.location).to_track_quat("-Z", "Y").to_euler()
            scene.render.filepath = str(out / f"mask_{n}.png")
            bpy.ops.render.render(write_still=True)


def bar_of(points, side):
    """A brow as a bar: its middle height, thickness, length and tilt (degrees, the outer end up is positive)."""
    n = len(points)
    mx, mz = sum(p[0] for p in points) / n, sum(p[1] for p in points) / n
    xx = sum((p[0] - mx) ** 2 for p in points) / n
    zz = sum((p[1] - mz) ** 2 for p in points) / n
    xz = sum((p[0] - mx) * (p[1] - mz) for p in points) / n
    angle = 0.5 * math.atan2(2 * xz, xx - zz)
    along = [(p[0] - mx) * math.cos(angle) + (p[1] - mz) * math.sin(angle) for p in points]
    across = [-(p[0] - mx) * math.sin(angle) + (p[1] - mz) * math.cos(angle) for p in points]
    return {"z": round(mz, 4), "length": round(max(along) - min(along), 4), "thick": round(max(across) - min(across), 4),
            "tilt": round(side * math.degrees(angle), 2)}


def skin_picture():
    """The character's skin picture: the image its body takes its colour from."""
    for ob in bpy.data.objects:
        if ob.type != "MESH" or not ob.name.startswith("CHR-"):
            continue
        for slot in ob.material_slots:
            tree = slot.material.node_tree if slot.material else None
            if tree is None:
                continue
            for node in tree.nodes:
                if node.type == "TEX_IMAGE" and node.image and node.image.size[0] >= 128 \
                        and "_surfaces" not in node.image.name:
                    return node.image
    return None


def painted_eyes(scene):
    """The eyes read from the skin picture: on each half of the face, the biggest patch of texels in this character's
    own eye colours. {} when it is not a cast character with the finer 256 skin, or its eyes are shut."""
    image = skin_picture()
    arm = next(o for o in scene.objects if o.type == "ARMATURE")
    name = arm.get("bfs_look")
    path = REPO / "data" / "cast" / f"{name}.json"
    if image is None or image.size[0] != 256 or image.size[1] != 256 or not name or not path.is_file():
        return {}
    eyes = json.loads(path.read_text(encoding="utf-8"))["eyes"]
    if eyes.get("closed"):
        return {}
    iris, white = eyes["iris"], eyes.get("white", [236, 234, 232])
    wanted_colours = [iris, [v * 0.7 for v in iris], white, [v * 0.86 for v in white]]
    flat = [0.0] * (256 * 256 * 4)
    image.pixels.foreach_get(flat)

    def texel(u, v):                                   # u, v on the 32 x 32 face, v from the top
        x, y = 32 + u, 256 - 1 - (32 + v)
        i = (y * 256 + x) * 4
        return (flat[i] * 255, flat[i + 1] * 255, flat[i + 2] * 255)

    marked = {(u, v) for v in range(9, 28) for u in range(32)
              if min(sum((texel(u, v)[c] - colour[c]) ** 2 for c in range(3)) for colour in wanted_colours) < 24 ** 2}
    out = {}
    for key, wanted in (("eyeL", lambda u: u >= 16), ("eyeR", lambda u: u < 16)):
        todo = {t for t in marked if wanted(t[0])}
        patches = []
        while todo:
            stack, patch = [todo.pop()], []
            while stack:
                u, v = stack.pop()
                patch.append((u, v))
                for nb in ((u + 1, v), (u - 1, v), (u, v + 1), (u, v - 1)):
                    if nb in todo:
                        todo.remove(nb)
                        stack.append(nb)
            patches.append(patch)
        patches = [p for p in patches if len(p) >= 4]
        if not patches:
            continue
        best = max(patches, key=len)
        us, vs = [t[0] for t in best], [t[1] for t in best]
        w, h = 2 * groom.HALF / 32, (groom.TOP - groom.LOW) / 32
        out[key] = [round(-groom.HALF + min(us) * w, 4), round(groom.TOP - (max(vs) + 1) * h, 4),
                    round(-groom.HALF + (max(us) + 1) * w, 4), round(groom.TOP - min(vs) * h, 4)]
    return out if len(out) == 2 else {}


def face_boxes(blend, out):
    """The face parts' boxes and the lowest hair over the face, measured at rest, and a straight front picture."""
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    scene = bpy.context.scene
    arm = next(o for o in scene.objects if o.type == "ARMATURE")
    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()

    def box(points):
        return [round(min(p.x for p in points), 4), round(min(p.z for p in points), 4),
                round(max(p.x for p in points), 4), round(max(p.z for p in points), 4)]

    parts = {}
    eyes = scene.objects.get("BFS_eyes")
    if eyes is not None:
        pts = [eyes.matrix_world @ v.co for v in eyes.data.vertices]
        for key, side in (("eyeL", 1), ("eyeR", -1)):
            mine = [p for p in pts if p.x * side > 0]
            if mine:                                  # the iris and patch, plus the white painted on its outer side
                parts[key] = box(mine)
                parts[key][2 if side > 0 else 0] += side * groom.HALF / 4
    for key, name in (("brows", "BFS_brows"), ("mouth", "BFS_mouth")):
        ob = scene.objects.get(name)
        if ob is not None:
            parts[key] = box([ob.matrix_world @ v.co for v in ob.data.vertices])
    brows = scene.objects.get("BFS_brows")
    if brows is not None:
        pts = [brows.matrix_world @ v.co for v in brows.data.vertices]
        for key, side in (("browL", 1), ("browR", -1)):
            mine = [p for p in pts if p.x * side > 0]
            if mine:
                parts[key] = bar_of([(p.x, p.z) for p in mine], side)
    mouth = scene.objects.get("BFS_mouth")
    if mouth is not None:
        pts = [mouth.matrix_world @ v.co for v in mouth.data.vertices]
        low_x, high_x = min(p.x for p in pts), max(p.x for p in pts)
        end = (high_x - low_x) * 0.12
        left = [p.z for p in pts if p.x > high_x - end]
        right = [p.z for p in pts if p.x < low_x + end]
        parts["mouth_tilt"] = round(math.degrees(math.atan2(sum(left) / len(left) - sum(right) / len(right),
                                                            high_x - low_x - end)), 2)
    painted = painted_eyes(scene)
    if painted:                                   # the eyes as the skin picture shows them, not as intended
        parts.update(painted)
    arm_closed = bool(arm.get("bfs_eyes_closed"))
    parts["eyes_closed"] = arm_closed
    low = []
    for ob in scene.objects:
        if ob.type == "CURVES" and ob.get("bfs_part") == "hair":
            for p in rest_of(ob.data):
                q = ob.matrix_world @ Vector(p)
                if q.y < -groom.HALF and abs(q.x) < 0.16:
                    low.append(q.z)
    low.sort()
    parts["fringe_z"] = round(low[int(len(low) * 0.02)], 4) if low else None
    for o in list(scene.objects):
        if o.type in ("LIGHT", "CAMERA"):
            bpy.data.objects.remove(o)
    data = bpy.data.cameras.new("cam")
    data.type, data.ortho_scale = "ORTHO", 0.8
    cam = bpy.data.objects.new("cam", data)
    scene.collection.objects.link(cam)
    cam.location, cam.rotation_euler = (0.0, -3.0, 1.58), (math.pi / 2, 0.0, 0.0)
    scene.camera = cam
    lamp = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    lamp.data.energy, lamp.rotation_euler = 3.0, (math.radians(55), 0.0, math.radians(-20))
    scene.collection.objects.link(lamp)
    world = bpy.data.worlds.new("w")
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.12, 0.13, 0.15, 1.0)
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = scene.render.resolution_y = 800
    out.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(out / "front.png")
    bpy.ops.render.render(write_still=True)
    (out / "face.json").write_text(json.dumps(parts), encoding="utf-8")


def demo(blend, out, total):
    """The character's head shaking and nodding with its hair simulated, as pictures."""
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    scene = bpy.context.scene
    for o in list(scene.objects):
        if o.type in ("LIGHT", "CAMERA"):
            bpy.data.objects.remove(o)
    arm = next(o for o in scene.objects if o.type == "ARMATURE")
    arm.animation_data_clear()
    arm.data.pose_position = "POSE"
    head = arm.pose.bones["head"]
    head.rotation_mode = "QUATERNION"
    rest = head.bone.matrix_local.to_3x3()
    for f in range(1, total + 1):
        t = (f - 1) / 30.0
        yaw = math.radians(48 * math.sin(t * 5.2) * min(1.0, t * 3))
        nod = math.radians(24 * math.sin(t * 3.1) * max(0.0, min(1.0, t - 0.6)))
        turn = Matrix.Rotation(yaw, 3, "Z") @ Matrix.Rotation(nod, 3, "X")
        head.rotation_quaternion = (rest.inverted() @ turn @ rest).to_quaternion()
        head.keyframe_insert("rotation_quaternion", frame=f)
    scene.frame_start, scene.frame_end = 1, total
    animate(list(scene.objects), arm, total, 30)
    for name, at, power, colour in (("key", (-2.2, -3.0, 3.2), 150, (1.0, 0.95, 0.88)), ("rim", (2.2, 1.6, 2.8), 190, (0.75, 0.85, 1.0)),
                                    ("fill", (2.8, -2.2, 1.4), 45, (0.9, 0.92, 1.0))):
        data = bpy.data.lights.new(name, "AREA")
        data.energy, data.size, data.color = power, 1.4, colour
        lamp = bpy.data.objects.new(name, data)
        scene.collection.objects.link(lamp)
        lamp.location = at
        lamp.rotation_euler = (Vector((0, 0, 1.55)) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
    data = bpy.data.cameras.new("cam")
    data.lens = 85
    cam = bpy.data.objects.new("cam", data)
    scene.collection.objects.link(cam)
    cam.location = (0.75, -3.3, 1.75)
    cam.rotation_euler = (Vector((0.0, 0.0, 1.55)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    world = bpy.data.worlds.new("w")
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.045, 0.05, 0.065, 1.0)
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 32
    scene.render.resolution_x = scene.render.resolution_y = 900
    scene.render.image_settings.file_format = "PNG"
    out.mkdir(parents=True, exist_ok=True)
    for f in range(1, total + 1):
        scene.frame_set(f)
        apply_frame(scene, f)
        scene.render.filepath = str(out / f"frame_{f:04d}.png")
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:]
    opts = dict(zip((a.lstrip("-") for a in argv[0::2]), argv[1::2]))
    target = Path(opts["out"]).resolve()
    if (REPO / "renders").resolve() not in target.parents or target.exists():
        raise SystemExit("--out is a new folder under renders")
    if opts.get("mode") == "face":
        face_boxes(opts["blend"], target)
    elif opts.get("mode") in ("portrait", "seam"):
        portrait(opts["blend"], target, opts.get("mask"))
    else:
        demo(opts["blend"], target, int(opts.get("frames", 60)))
    print("BFS_GROOM_OK", target)
