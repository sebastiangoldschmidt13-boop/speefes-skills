"""Our own simple set pieces, placed where a reference picture shows them. Called by `python -m bfs.layout build`.

Every mesh and lamp is named SET_... so the take builder treats them as the set and can key the lamps. All geometry and
colours are made here; nothing is loaded or downloaded.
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
from mathutils import Matrix, Vector  # noqa: E402

from bfs import avatar as avatars, layout as screen, saveguard  # noqa: E402

UP = Vector((0.0, 0.0, 1.0))


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"layout": None, "camera": None, "out": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not all(opts.values()):
        raise SystemExit("need --layout, --camera and --out")
    return opts


def linear(rgb):
    return tuple((c / 255 / 12.92) if c / 255 <= 0.04045 else (((c / 255 + 0.055) / 1.055) ** 2.4) for c in rgb)


MATERIALS = {}
BEDS, STANDS = {}, {}              # what other pieces rest on


def surface_of(rough, metal, emit):
    if emit:
        return "screen"
    if metal >= 0.5:
        return "metal"
    return "fabric" if rough >= 0.75 else "plastic"


def textured(m, shader, rgb, rough, surface):
    """Procedural surface texture in object space: weave for cloth, brushing for metal, grain for plastic and leather,
    scan lines for screens. Colour, roughness and a bump."""
    tree = m.node_tree
    nodes, links = tree.nodes, tree.links
    spot = nodes.new("ShaderNodeTexCoord")
    scale = nodes.new("ShaderNodeMapping")
    links.new(spot.outputs["Object"], scale.inputs["Vector"])
    if surface == "metal":
        scale.inputs["Scale"].default_value = (6.0, 6.0, 140.0)
    if surface in ("fabric", "screen"):
        a, b = nodes.new("ShaderNodeTexWave"), nodes.new("ShaderNodeTexWave")
        a.bands_direction, b.bands_direction = "X", "Z"
        a.inputs["Scale"].default_value = b.inputs["Scale"].default_value = 55.0 if surface == "fabric" else 38.0
        a.inputs["Distortion"].default_value = b.inputs["Distortion"].default_value = 1.2 if surface == "fabric" else 0.0
        for w in (a, b):
            links.new(scale.outputs["Vector"], w.inputs["Vector"])
        both = nodes.new("ShaderNodeMath")
        both.operation = "MULTIPLY"
        links.new(a.outputs["Fac"], both.inputs[0])
        links.new(b.outputs["Fac" if surface == "fabric" else "Fac"], both.inputs[1])
        grain = both.outputs["Value"]
        strength = 0.2 if surface == "fabric" else 0.12
    else:
        noise = nodes.new("ShaderNodeTexVoronoi" if surface == "leather" else "ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = {"metal": 1.0, "leather": 34.0, "plastic": 9.0}[surface]
        links.new(scale.outputs["Vector"], noise.inputs["Vector"])
        grain = noise.outputs["Distance" if surface == "leather" else "Fac"]
        strength = {"metal": 0.16, "leather": 0.22, "plastic": 0.12}[surface]
    ramp = nodes.new("ShaderNodeValToRGB")
    base = linear(rgb)
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.15, 0.85
    ramp.color_ramp.elements[0].color = (*[c * (1 - strength) for c in base], 1.0)
    ramp.color_ramp.elements[1].color = (*[min(1.0, c * (1 + strength)) for c in base], 1.0)
    links.new(grain, ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], shader.inputs["Base Color"])
    if surface == "screen":
        links.new(ramp.outputs["Color"], shader.inputs["Emission Color"])
        return
    spread = nodes.new("ShaderNodeMapRange")
    spread.inputs["To Min"].default_value = max(0.02, rough - 0.12)
    spread.inputs["To Max"].default_value = min(1.0, rough + 0.12)
    links.new(grain, spread.inputs["Value"])
    links.new(spread.outputs["Result"], shader.inputs["Roughness"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = {"fabric": 0.35, "leather": 0.4, "metal": 0.06, "plastic": 0.08}[surface]
    bump.inputs["Distance"].default_value = 0.004
    links.new(grain, bump.inputs["Height"])
    links.new(bump.outputs["Normal"], shader.inputs["Normal"])


def material(rgb, rough=0.6, metal=0.0, emit=0.0, name=None, surface=None):
    surface = surface or surface_of(rough, metal, emit)
    key = (tuple(rgb), rough, metal, emit, name, surface)
    if key in MATERIALS:
        return MATERIALS[key]
    m = bpy.data.materials.new(name or f"SET_mat_{len(MATERIALS):03d}")
    m.use_nodes = True
    shader = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    shader.inputs["Base Color"].default_value = (*linear(rgb), 1.0)
    shader.inputs["Roughness"].default_value = rough
    shader.inputs["Metallic"].default_value = metal
    if emit:
        shader.inputs["Emission Color"].default_value = (*linear(rgb), 1.0)
        shader.inputs["Emission Strength"].default_value = emit
    textured(m, shader, rgb, rough, surface)
    MATERIALS[key] = m
    return m


def noisy(rgb, spread, scale, rough=0.8, emit=0.0, name="SET_noisy"):
    """A surface whose brightness wanders with noise (plaster, floor, storm cloud)."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    tree = m.node_tree
    shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
    spot = tree.nodes.new("ShaderNodeTexCoord")
    noise = tree.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = 8.0
    noise.inputs["Roughness"].default_value = 0.65
    ramp = tree.nodes.new("ShaderNodeValToRGB")
    low, high = linear([max(0, c - spread) for c in rgb]), linear([min(255, c + spread) for c in rgb])
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.38, 0.66
    ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color = (*low, 1.0), (*high, 1.0)
    tree.links.new(spot.outputs["Object"], noise.inputs["Vector"])
    tree.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    tree.links.new(ramp.outputs["Color"], shader.inputs["Base Color"])
    shader.inputs["Roughness"].default_value = rough
    if emit:
        tree.links.new(ramp.outputs["Color"], shader.inputs["Emission Color"])
        shader.inputs["Emission Strength"].default_value = emit
    return m


def link(ob):
    bpy.context.scene.collection.objects.link(ob)
    return ob


def mesh(name, verts, faces, mat, smooth=False):
    data = bpy.data.meshes.new(name)
    data.from_pydata([tuple(v) for v in verts], [], faces)
    data.materials.append(mat)
    if smooth:
        for p in data.polygons:
            p.use_smooth = True
    return link(bpy.data.objects.new(name, data))


def box(name, middle, size, axes, mat, bevel=0.012):
    """A box: size along (across, away, up) about `middle`; a third axis in `axes` tips it."""
    across, away = axes[0], axes[1]
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    turn = Matrix((across, away, axes[2] if len(axes) > 2 else UP)).transposed()
    for v in bm.verts:
        v.co = Vector(middle) + turn @ Vector((v.co.x * size[0], v.co.y * size[1], v.co.z * size[2]))
    data = bpy.data.meshes.new(name)
    bm.to_mesh(data)
    bm.free()
    data.materials.append(mat)
    ob = link(bpy.data.objects.new(name, data))
    if bevel:
        mod = ob.modifiers.new("edge", "BEVEL")
        mod.width, mod.segments = bevel, 2
    return ob


def tube(name, start, end, radius, mat, sides=10):
    start, end = Vector(start), Vector(end)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=sides, radius1=radius, radius2=radius, depth=(end - start).length)
    turn = (end - start).to_track_quat("Z", "Y").to_matrix()
    for v in bm.verts:
        v.co = (start + end) / 2 + turn @ v.co
    data = bpy.data.meshes.new(name)
    bm.to_mesh(data)
    bm.free()
    data.materials.append(mat)
    for p in data.polygons:
        p.use_smooth = True
    return link(bpy.data.objects.new(name, data))


def ball(name, middle, radius, mat, squash=(1.0, 1.0, 1.15)):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=20, radius=radius)
    for v in bm.verts:
        v.co = Vector(middle) + Vector((v.co.x * squash[0], v.co.y * squash[1], v.co.z * squash[2]))
    data = bpy.data.meshes.new(name)
    bm.to_mesh(data)
    bm.free()
    data.materials.append(mat)
    for p in data.polygons:
        p.use_smooth = True
    return link(bpy.data.objects.new(name, data))


def shifted(p, spot, across=0.0, away=0.0, up=0.0):
    return Vector(p) + Vector(spot["across"]) * across + Vector(spot["away"]) * away + UP * up


# ---- pieces ----------------------------------------------------------------------------------------------

def spun(across, away, degrees):
    """The two level directions turned about the upright axis (anticlockwise seen from above)."""
    turn = Matrix.Rotation(math.radians(degrees), 3, "Z")
    return turn @ Vector(across), turn @ Vector(away)


def quad(middle, across, wide, high, up=UP):
    """Top-left, top-right, bottom-right, bottom-left of an upright face."""
    a, u = Vector(across) * (wide / 2), Vector(up) * (high / 2)
    return [Vector(middle) - a + u, Vector(middle) + a + u, Vector(middle) + a - u, Vector(middle) - a - u]


def mark(ob, piece, front=None, back=None):
    """Record on a built object where its faces are, so the angle check reads what was built."""
    ob["bfs_piece"] = piece
    for key, points in (("bfs_front", front), ("bfs_back", back)):
        if points:
            ob[key] = [float(v) for point in points for v in point]
    return ob


def window(p, s, cam):
    axes = (Vector(s["across"]), Vector(s["away"]))
    sky = noisy(p.get("colour", [38, 62, 120]), 42, 1.7, rough=1.0, emit=p.get("emit", 0.9), name="SET_storm_sky")
    mesh(f"SET_{p['id']}_sky", s["corners"], [[0, 1, 2, 3]], sky)
    dark = material([14, 16, 26], 0.5)
    c = [Vector(v) - axes[1] * 0.03 for v in s["corners"]]
    mark(bpy.data.objects[f"SET_{p['id']}_sky"], p["id"], front=[c[3], c[2], c[1], c[0]])
    for a, b in ((0, 1), (1, 2), (2, 3), (3, 0)):
        tube(f"SET_{p['id']}_frame{a}", c[a], c[b], 0.045, dark, 4)
    for share in (0.34, 0.67):
        tube(f"SET_{p['id']}_mull{int(share * 100)}", c[0].lerp(c[1], share), c[3].lerp(c[2], share), 0.025, dark, 4)
    tube(f"SET_{p['id']}_rail", c[0].lerp(c[3], 0.55), c[1].lerp(c[2], 0.55), 0.025, dark, 4)
    box(f"SET_{p['id']}_sill", (c[0] + c[1]) / 2 - axes[1] * 0.07 - UP * 0.03, ((c[1] - c[0]).length * 1.04, 0.16, 0.05), axes,
        material([150, 150, 175], 0.45), 0.012)
    latch = c[0].lerp(c[1], 0.34).lerp(c[3].lerp(c[2], 0.34), 0.3) - axes[1] * 0.05
    box(f"SET_{p['id']}_latch", latch, (0.03, 0.03, 0.11), axes, material([140, 130, 100], 0.3, 0.9), 0.006)


def curtain(p, s, cam):
    mat = material(p.get("colour", [205, 190, 205]), 0.85)
    across, away = Vector(s["across"]), Vector(s["away"])
    columns, rows, folds = 90, 24, p.get("folds", 8)
    bl, br, tr, tl = (Vector(v) for v in s["corners"])
    verts = []
    for r in range(rows + 1):
        h = r / rows
        for k in range(columns + 1):
            u = k / columns
            point = bl.lerp(br, u).lerp(tl.lerp(tr, u), h)
            wave = math.sin(u * folds * 2 * math.pi) * 0.07 + math.sin(u * folds * 4.7 + h * 3) * 0.012
            verts.append(point + away * wave * (1.0 - 0.35 * h))
    faces = [[r * (columns + 1) + k, r * (columns + 1) + k + 1, (r + 1) * (columns + 1) + k + 1, (r + 1) * (columns + 1) + k]
             for r in range(rows) for k in range(columns)]
    cloth = mesh(f"SET_{p['id']}", verts, faces, mat, smooth=True)
    thick = cloth.modifiers.new("cloth", "SOLIDIFY")
    thick.thickness = 0.012
    rail = material([120, 112, 118], 0.35, 0.8)
    tube(f"SET_{p['id']}_rail", tl + UP * 0.03 - across * 0.1, tr + UP * 0.03 + across * 0.1, 0.02, rail)
    for k in range(folds + 1):
        at = tl.lerp(tr, k / folds)
        tube(f"SET_{p['id']}_ring{k}", at + UP * 0.03 - away * 0.03, at + UP * 0.03 + away * 0.03, 0.034, rail, 14)


def panel(p, s, cam):
    """A pinned-up board of our own diamonds."""
    rng = random.Random(3)
    bl, br, tr, tl = (Vector(v) for v in s["corners"])
    away = Vector(s["away"])
    mesh(f"SET_{p['id']}", s["corners"], [[0, 1, 2, 3]], material(p.get("colour", [170, 175, 200]), 0.8))
    paints = ([210, 120, 120], [110, 170, 190], [215, 185, 110], [140, 120, 190])
    for r in range(5):
        for k in range(3):
            u, v = (k + 0.5) / 3, (r + 0.5) / 5
            at = bl.lerp(br, u).lerp(tl.lerp(tr, u), v) - away * 0.01
            w, h = (br - bl).length / 3 * 0.42, (tl - bl).length / 5 * 0.42
            across = Vector(s["across"])
            mesh(f"SET_{p['id']}_d{r}{k}", [at - across * w, at - UP * h, at + across * w, at + UP * h], [[0, 1, 2, 3]],
                 material(rng.choice(paints), 0.7))


def balloons(p, s, cam):
    rng = random.Random(p.get("seed", 5))
    mat = material(p.get("colour", [196, 52, 196]), 0.18, 0.0, p.get("emit", 0.12))
    radius = s["width"] * 0.2
    spots = [(-0.3, 0.28, 0.0), (0.05, 0.33, 0.1), (0.34, 0.2, -0.05), (-0.12, 0.0, -0.1), (0.2, -0.12, 0.05),
             (-0.05, -0.3, 0.0)]
    knot = shifted(s["middle"], s, up=-s["height"] * 0.75)
    string = material([60, 60, 80], 0.5)
    for i, (dx, dz, dy) in enumerate(spots):
        at = shifted(s["middle"], s, dx * s["width"], dy * s["width"] + rng.uniform(-0.03, 0.03), dz * s["height"])
        ball(f"SET_{p['id']}_{i}", at, radius * rng.uniform(0.9, 1.08), mat)
        tube(f"SET_{p['id']}_string{i}", at - UP * radius, knot, 0.004, string, 5)
        tube(f"SET_{p['id']}_knot{i}", at - UP * (radius * 1.13), at - UP * (radius * 1.26), radius * 0.09, mat, 10)


def bed(p, s, cam):
    """A bed seen side on: legs on the floor, a flat part and a raised head end toward the right of the picture. With
    floor points its place, length, width, rotation and deck height come from the picture."""
    across, away = Vector(s["across"]), Vector(s["away"])
    axes = (across, away)
    steel = material([150, 160, 180], 0.3, 0.8)
    sheet = material(p.get("sheet", [120, 150, 205]), 0.8)
    grounded = "ground" in p
    width = p.get("length") or (s["width"] / 0.92 if grounded else s["width"])   # floor points are the legs
    deck = max(0.35, s["top"] - 0.07 if grounded else s["bottom"] + s["height"] * 0.55)
    depth = p.get("wide") or (s["wide"] / 0.84 if grounded else 0.85)
    middle = Vector((s["middle"][0], s["middle"][1], 0.0))
    flat = width * 0.68
    box(f"SET_{p['id']}_mattress", middle + across * (-(width - flat) / 2) + UP * deck, (flat, depth, 0.14), axes, sheet, 0.05)
    start = middle + across * (-width / 2 + flat) + UP * deck
    end = middle + across * (width / 2) + UP * (deck + p.get("raise", 0.28))
    slope = (end - start).normalized()
    tipped = slope.cross(away).normalized()
    tipped = tipped if tipped.z > 0 else -tipped
    box(f"SET_{p['id']}_back", (start + end) / 2, ((end - start).length, depth, 0.14), (slope, away, tipped), sheet, 0.05)
    for side in (-1, 1):
        for way in (-1, 1):
            foot = middle + across * (side * width * 0.46) + away * (way * depth * 0.42)
            tube(f"SET_{p['id']}_leg{side}{way}", foot + UP * 0.07, foot + UP * (deck - 0.05), 0.022, steel)
            ball(f"SET_{p['id']}_wheel{side}{way}", foot + UP * 0.05, 0.05, material([25, 25, 30], 0.5), (1, 1, 1))
        rail = [middle + across * (side * width * 0.5) + away * (w * depth * 0.45) for w in (-1, 1)]
        top = deck + (0.45 if side < 0 else 0.55)
        for foot in rail:
            tube(f"SET_{p['id']}_post{side}{len(bpy.data.objects)}", foot + UP * (deck - 0.1), foot + UP * top, 0.022, steel)
        box(f"SET_{p['id']}_board{side}", (rail[0] + rail[1]) / 2 + UP * (top - 0.14), (0.05, depth * 0.9, 0.24), axes,
            material(p.get("board", [60, 150, 165]), 0.5), 0.02)
    far = depth * 0.46
    a = middle + across * (-width * 0.5) + away * far + UP * (deck + 0.24)
    b = middle + across * (width * 0.18) + away * far + UP * (deck + 0.24)
    tube(f"SET_{p['id']}_rail", a, b, 0.016, steel)                  # the guard rail on the far side
    for k in range(6):
        low = a.lerp(b, k / 5) - UP * 0.17
        tube(f"SET_{p['id']}_bar{k}", low, a.lerp(b, k / 5), 0.008, steel, 8)
    for side in (-1, 1):
        under = middle + away * (side * depth * 0.4) + UP * (deck - 0.12)
        tube(f"SET_{p['id']}_frame{side}", under - across * (width * 0.47), under + across * (width * 0.47), 0.02, steel)
        for way in (-1, 1):
            hub = middle + across * (way * width * 0.46) + away * (side * depth * 0.42) + UP * 0.05
            tube(f"SET_{p['id']}_hub{side}{way}", hub - away * 0.035, hub + away * 0.035, 0.016, steel, 10)
    crank = middle - across * (width * 0.52) - away * (depth * 0.1) + UP * (deck - 0.2)
    tube(f"SET_{p['id']}_crank", crank, crank - across * 0.09, 0.009, steel, 8)
    tube(f"SET_{p['id']}_handle", crank - across * 0.09, crank - across * 0.09 - away * 0.08, 0.012, material([30, 30, 34], 0.5), 8)
    for side in (-1, 1):
        edge = middle + away * (side * depth * 0.5) + UP * (deck + 0.065)
        tube(f"SET_{p['id']}_piping{side}", edge - across * (width * 0.49), edge + across * (width * (flat / width - 0.5)),
             0.007, material([150, 175, 225], 0.7), 8)
    BEDS[p["id"]] = {"hinge": start + UP * 0.07, "across": across, "away": away, "deck_top": deck + 0.07,
                     "slope_deg": math.degrees(math.asin(max(-1.0, min(1.0, slope.z)))), "depth": depth, "width": width,
                     "near": middle - away * (depth / 2) + UP * (deck + 0.07)}


def sleeper(p, s, cam):
    """Our own blocky sleeper: a head with closed eyes on a pillow at the upper right of the box, the body lying down to
    the lower left under a blanket."""
    across, away = Vector(s["across"]), Vector(s["away"])
    bl, br, tr, tl = (Vector(v) for v in s["corners"])
    middle, width, height = Vector(s["middle"]), s["width"], s["height"]
    head = p.get("head", 0.55) * height
    at = middle + across * (width * 0.5 - head * 0.65) + UP * (height * 0.5 - head * 0.62)
    foot = middle - across * (width * 0.5) - UP * (height * 0.28)
    neck = at - across * (head * 0.55) - UP * (head * 0.35)
    along = (neck - foot).normalized()
    tipped = along.cross(away).normalized()
    tipped = tipped if tipped.z > 0 else -tipped
    lean = (along, away, tipped)
    blanket = material(p.get("colour", [52, 150, 140]), 0.85)
    length = (neck - foot).length
    box(f"SET_{p['id']}_body", foot.lerp(neck, 0.5), (length * 0.96, 0.5, head * 0.5), lean, blanket, 0.09)
    box(f"SET_{p['id']}_fold", foot.lerp(neck, 0.86) + tipped * (head * 0.27), (length * 0.2, 0.54, head * 0.12), lean,
        material(p.get("fold", [222, 226, 236]), 0.9), 0.03)
    box(f"SET_{p['id']}_pillow", at + across * (head * 0.2) - UP * (head * 0.5), (head * 1.8, 0.6, head * 0.42), (across, away),
        material([215, 222, 240], 0.9), 0.08)
    skin = material(p.get("skin", [196, 154, 120]), 0.65)
    box(f"SET_{p['id']}_head", at, (head, head, head), (across, away), skin, 0.02)
    hair = material(p.get("hair", [74, 48, 38]), 0.7)
    box(f"SET_{p['id']}_hair", at + UP * (head * 0.46) + across * (head * 0.04), (head * 1.14, head * 1.14, head * 0.26),
        (across, away), hair, 0.03)
    box(f"SET_{p['id']}_hairside", at + across * (head * 0.5) + UP * (head * 0.06), (head * 0.2, head * 1.14, head * 0.8),
        (across, away), hair, 0.03)
    box(f"SET_{p['id']}_fringe", at + UP * (head * 0.29) - away * (head * 0.5), (head * 0.9, 0.03, head * 0.16), (across, away), hair, 0.008)
    dark = material([30, 20, 18], 0.6)
    for side in (-0.22, 0.14):
        box(f"SET_{p['id']}_eye{int(side * 100)}", at + across * (head * side) + UP * (head * 0.02) - away * (head * 0.505),
            (head * 0.18, 0.012, head * 0.035), (across, away), dark, 0.0)


def monitor(p, s, cam):
    across, away = Vector(s["across"]), Vector(s["away"])
    axes = (across, away)
    middle, w, h = Vector(s["middle"]), s["width"], s["height"]
    w, h = w * p.get("size", 1.0) * p.get("wide", 1.0), h * p.get("size", 1.0)
    d = w * 0.55 * p.get("deep", 1.0) / p.get("wide", 1.0)         # front to back
    if p.get("on") in STANDS:                                     # it rests on its stand: no gap, nothing inside
        top, across, away = STANDS[p["on"]]
        across, away = spun(across, away, p.get("turn", 0.0))     # its own turn, on top of the stand's
        axes = (across, away)
        middle = top + UP * (h / 2 + 0.001) + Vector(p.get("nudge", (0.0, 0.0, 0.0)))
    for k in range(3):
        box(f"SET_{p['id']}_button{k}", middle - away * (d / 2 + 0.003) + across * (w * (-0.25 + 0.16 * k)) - UP * (h * 0.43),
            (w * 0.09, 0.012, h * 0.05), axes, material([150, 160, 175], 0.4), 0.004)
    tube(f"SET_{p['id']}_knob", middle + across * (w * 0.5), middle + across * (w * 0.56), h * 0.09,
         material([60, 62, 70], 0.35, 0.6), 14)
    back = middle + away * (d / 2 + 0.012) - UP * (h * 0.3)
    run_ = [back, back + away * 0.06 - UP * 0.16, back + away * 0.1 - UP * 0.55, Vector((back.x + 0.1, back.y, 0.015))]
    for k in range(len(run_) - 1):
        tube(f"SET_{p['id']}_cable{k}", run_[k], run_[k + 1], 0.007, material([18, 18, 22], 0.5), 8)
    case = box(f"SET_{p['id']}_case", middle, (w, d, h), axes, material([24, 24, 30], 0.4), 0.03)
    mark(case, p["id"], front=quad(middle - away * (d / 2), across, w, h), back=quad(middle + away * (d / 2), across, w, h))
    front = middle - away * (d / 2 + 0.006)
    box(f"SET_{p['id']}_glass", front, (w * 0.78, 0.008, h * 0.74), axes, material([6, 30, 26], 0.15, 0.0, 0.6), 0.0)
    glow = material(p.get("colour", [90, 235, 170]), 0.4, 0.0, p.get("emit", 5.0))
    rng = random.Random(9)
    for row in range(3):
        points = []
        for k in range(15):
            u = k / 14 - 0.5
            spike = rng.uniform(0.04, 0.09) if k in (4, 10) else rng.uniform(-0.012, 0.012)
            points.append(front - away * 0.008 + across * (u * w * 0.7) + UP * (h * (0.22 - row * 0.22) + spike * h * 2))
        for k in range(14):
            tube(f"SET_{p['id']}_line{row}_{k}", points[k], points[k + 1], 0.0035, glow, 4)


def stand(p, s, cam):
    across, away = Vector(s["across"]), Vector(s["away"])
    steel = material([40, 42, 52], 0.35, 0.7)
    middle, w = Vector((s["middle"][0], s["middle"][1], 0.0)), s["width"]
    top = s["top"]
    for dx in (-1, 1):
        for dy in (-1, 1):
            tube(f"SET_{p['id']}_leg{dx}{dy}", middle + across * (dx * w * 0.5) + away * (dy * w * 0.4),
                 middle + across * (dx * w * 0.28) + away * (dy * w * 0.2) + UP * top, 0.018, steel)
    for share in (0.45, 0.98):
        box(f"SET_{p['id']}_shelf{int(share * 100)}", middle + UP * (top * share), (w * 0.68, w * 0.5, 0.025), (across, away), steel)
    STANDS[p["id"]] = (middle + UP * (top * 0.98 + 0.013), across, away)
    for dy in (-1, 1):
        tube(f"SET_{p['id']}_brace{dy}", middle + across * (-w * 0.42) + away * (dy * w * 0.32) + UP * (top * 0.22),
             middle + across * (w * 0.42) + away * (dy * w * 0.32) + UP * (top * 0.22), 0.01, steel)
        for dx in (-1, 1):
            ball(f"SET_{p['id']}_caster{dx}{dy}", middle + across * (dx * w * 0.5) + away * (dy * w * 0.4) + UP * 0.022,
                 0.022, material([22, 22, 26], 0.45), (1, 1, 1))


def device(p, s, cam):
    axes = (Vector(s["across"]), Vector(s["away"]))
    lean = Matrix.Rotation(math.radians(-p.get("roll", 0.0)), 3, axes[1])            # positive: climbs to the right
    level, up = lean @ axes[0], lean @ UP
    axes = (level, axes[1], up)
    box(f"SET_{p['id']}", s["middle"], (s["width"], 0.1, s["height"]), axes, material([205, 210, 225], 0.5), 0.02)
    front = Vector(s["middle"]) - axes[1] * 0.056
    glass = box(f"SET_{p['id']}_glass", front, (s["width"] * 0.7, 0.006, s["height"] * 0.55), axes,
                material([90, 170, 230], 0.2, 0.0, 2.2), 0.0)
    mark(glass, p["id"], front=quad(front - axes[1] * 0.003, level, s["width"] * 0.7, s["height"] * 0.55, up))
    for k, dx in enumerate((-0.25, 0.2)):
        a = Vector(s["middle"]) + axes[0] * (dx * s["width"]) - UP * (s["height"] * 0.5)
        tube(f"SET_{p['id']}_cable{k}", a, a - UP * 0.9 + axes[0] * (dx * 0.2), 0.008, material([30, 30, 40], 0.5), 6)


def chair(p, s, cam):
    across, away = Vector(s["across"]), Vector(s["away"])
    mat = material(p.get("colour", [28, 24, 30]), 0.5, surface="leather")
    seat = p.get("seat", 0.42)
    middle, w = Vector((s["middle"][0], s["middle"][1], 0.0)), s["width"]
    box(f"SET_{p['id']}_seat", middle + UP * (seat - 0.03), (w, w if p.get("style") == "stool" else 0.42, 0.06), (across, away), mat)
    if p.get("style") == "stool":                              # one post and a five-spoke base: nothing near the legs
        steel = material([120, 126, 140], 0.3, 0.85)
        tube(f"SET_{p['id']}_post", middle + UP * 0.05, middle + UP * (seat - 0.06), 0.03, steel, 14)
        for k in range(5):
            a = k * 2 * math.pi / 5 + 0.6
            foot = middle + across * (math.cos(a) * 0.17) + away * (math.sin(a) * 0.17) + UP * 0.028
            tube(f"SET_{p['id']}_spoke{k}", middle + UP * 0.06, foot, 0.013, steel, 8)
            ball(f"SET_{p['id']}_caster{k}", Vector((foot.x, foot.y, 0.022)), 0.022, material([22, 22, 26], 0.45), (1, 1, 1))
        return
    for dx in (-1, 1):
        for dy in (-1, 1):
            tube(f"SET_{p['id']}_leg{dx}{dy}", middle + across * (dx * w * 0.42) + away * (dy * 0.17),
                 middle + across * (dx * w * 0.42) + away * (dy * 0.17) + UP * (seat - 0.05), 0.022, mat)


def letter(p, s, cam):
    axes = (Vector(s["across"]), Vector(s["away"]))
    mesh(f"SET_{p['id']}", s["corners"], [[0, 1, 2, 3]], material(p.get("colour", [225, 222, 214]), 0.9))


def card(p, s, cam):
    """A sealed card lying on the floor, with our own plain round seal."""
    corners = [Vector(screen.on_floor(cam, x, y, 0.012)) for x, y in ((p["box"][0], p["box"][3]), (p["box"][2], p["box"][3]),
                                                                      (p["box"][2], p["box"][1]), (p["box"][0], p["box"][1]))]
    mesh(f"SET_{p['id']}", corners, [[0, 1, 2, 3]], material(p.get("colour", [188, 146, 82]), 0.6))
    middle = sum(corners, Vector()) / 4 + UP * 0.004
    ball(f"SET_{p['id']}_seal", middle, (corners[1] - corners[0]).length * 0.09, material([140, 30, 38], 0.4), (1, 1, 0.12))


def door(p, s, cam):
    axes = (Vector(s["across"]), Vector(s["away"]))
    box(f"SET_{p['id']}", s["middle"], (s["width"], 0.08, s["height"]), axes, material(p.get("colour", [38, 34, 46]), 0.35), 0.01)
    knob = Vector(s["middle"]) + axes[0] * (s["width"] * 0.35) - axes[1] * 0.09
    ball(f"SET_{p['id']}_handle", knob, 0.05, material([150, 130, 90], 0.3, 0.9), (1, 1, 1))


def sidewall(p, s, cam):
    mesh(f"SET_{p['id']}", s["corners"], [[0, 1, 2, 3]], noisy(p.get("colour", [88, 120, 150]), 6, 1.5, rough=0.85,
                                                                name=f"SET_{p['id']}_mat"))


def plate(p, s, cam):
    """A painted board with a little thickness."""
    box(f"SET_{p['id']}", s["middle"], (s["width"], 0.05, s["height"]), (Vector(s["across"]), Vector(s["away"])),
        material(p.get("colour", [60, 90, 160]), 0.7), 0.006)


def aim(arm, name, direction):
    """Turn one pose bone so it points along `direction` (armature space), twisting no more than needed."""
    bone = arm.pose.bones[name]
    now = (bone.matrix.to_3x3() @ Vector((0.0, 1.0, 0.0))).normalized()
    swing = now.rotation_difference(direction.normalized()).to_matrix()
    bone.matrix = Matrix.Translation(bone.head.copy()) @ (swing @ bone.matrix.to_3x3()).to_4x4()
    bpy.context.view_layer.update()


def avatar(p, s, cam):
    """A library character lying on its back along the bed: head where the picture shows it and as big as it shows it,
    legs flat toward the left, arms along the body, face turned to the camera by head_turn degrees. The posed meshes are
    kept as real geometry; the rig is not (a set holds no second rig)."""
    across, away = Vector(s["across"]).normalized(), Vector(s["away"]).normalized()
    with bpy.data.libraries.load(str(avatars.path_of(p["avatar"])), link=False) as (src, dst):
        dst.objects = list(src.objects)
    parts = [o for o in dst.objects if o is not None and o.type in ("ARMATURE", "MESH", "CURVES")]
    for ob in parts:
        link(ob)
    arm = next(o for o in parts if o.type == "ARMATURE")
    arm.animation_data_clear()
    resting = BEDS.get(p.get("on"))
    scale = p.get("scale") or s["height"] / 0.48
    half, head_half = 0.128 * scale, 0.255 * scale
    if resting:                     # on the mattress by construction: legs flat on the deck, head back on the raised part
        across, away = resting["across"].normalized(), resting["away"].normalized()
        a_ = math.radians(abs(p.get("head_turn", 35.0)))                 # a turned head reaches further back
        reach_back = head_half * (abs(math.cos(a_)) + abs(math.sin(a_)))
        extra = math.asin(max(0.0, min(0.9, (reach_back - half + 0.012 + p.get("lift", 0.0)) / (0.915 * scale))))
        tilt = math.radians(resting["slope_deg"]) + extra
    else:
        tilt = math.radians(p.get("tilt", 28.0))
    along = (across * math.cos(tilt) + UP * math.sin(tilt)).normalized()        # from the feet to the head
    front = along.cross(away).normalized()
    front = front if front.z > 0 else -front
    y_axis, z_axis = -front, along
    turn = Matrix((y_axis.cross(z_axis), y_axis, z_axis)).transposed()
    head_bone = arm.data.bones["head"]
    head_local = Vector((0.0, 0.0, head_bone.head_local.z + 0.24))
    if resting:
        hips_local = arm.data.bones["hips"].head_local.copy()
        target = resting["hinge"] + UP * (half + p.get("rise", 0.0)) + across * (0.02 + p.get("slide", 0.0))
        arm.matrix_world = Matrix.Translation(target - turn @ (hips_local * scale)) @ turn.to_4x4() @ Matrix.Scale(scale, 4)
    else:
        target = Vector(s["middle"])
        arm.matrix_world = Matrix.Translation(target - turn @ (head_local * scale)) @ turn.to_4x4() @ Matrix.Scale(scale, 4)
    arm.data.pose_position = "POSE"
    bpy.context.view_layer.update()
    inside = lambda world: (turn.inverted() @ world).normalized()
    flat = Vector((-across.x, -across.y, 0.0)).normalized()
    for side, out in (("L", 1.0), ("R", -1.0)):
        aim(arm, f"upper_arm.{side}", inside(-along + away * 0.0) + Vector((0.12 * out, 0.0, 0.0)))
        aim(arm, f"forearm.{side}", inside(-along) + Vector((0.05 * out, -0.12, 0.0)))
        aim(arm, f"hand.{side}", inside(-along))
        aim(arm, f"thigh.{side}", inside(flat))
        aim(arm, f"shin.{side}", inside(flat))
    angle = math.radians(p.get("head_turn", 35.0))
    toward = -1.0 if front.cross(-away).dot(along) < 0 else 1.0                  # which way brings the face to us
    head = arm.pose.bones["head"]
    spin = Matrix.Rotation(angle * toward, 3, inside(along))
    head.matrix = Matrix.Translation(head.head.copy()) @ (spin @ head.matrix.to_3x3()).to_4x4()
    bpy.context.view_layer.update()
    head_matrix = arm.matrix_world @ arm.pose.bones["head"].matrix @ arm.data.bones["head"].matrix_local.inverted()
    face_at = head_matrix @ Vector((0.0, -0.26, arm.data.bones["head"].head_local.z + 0.2))
    face_normal = (head_matrix.to_3x3() @ Vector((0.0, -1.0, 0.0))).normalized()
    deps = bpy.context.evaluated_depsgraph_get()
    for ob in parts:
        strands = ob.type == "CURVES" and "bfs_groom" in ob
        if not strands and (ob.type != "MESH" or ob.hide_render or ob.get("bfs_hidden_at_rest")):
            continue
        shaped = ob.evaluated_get(deps)
        if strands:                          # real hair: hung by gravity for this head pose, kept in the rest's size
            import groom_mesh
            loc, rot, size = head_matrix.decompose()
            data = ob.data.copy()
            groom_mesh.settle_copy(data, ob["bfs_groom"],
                                   Matrix.Translation(loc / size.x) @ rot.to_matrix().to_4x4())
        else:
            data = bpy.data.meshes.new_from_object(shaped, preserve_all_data_layers=True, depsgraph=deps)
        copy = bpy.data.objects.new(f"SET_{p['id']}_{ob.name}", data)
        copy.matrix_world = shaped.matrix_world.copy()
        link(copy)
        copy["bfs_set_avatar"] = p["avatar"]
        copy["bfs_face"] = [*face_normal, *face_at]
        low, high = head_bone.head_local.z, head_bone.head_local.z + 0.48
        corners = [head_matrix @ Vector((x, y, z)) for x in (-0.255, 0.255) for y in (-0.255, 0.255) for z in (low, high)]
        copy["bfs_piece"] = p["id"]
        copy["bfs_head"] = [float(v) for c in corners for v in c]
        copy["bfs_axis"] = [float(v) for point in (arm.matrix_world @ arm.pose.bones["hips"].head,
                                                    sum(corners, Vector()) / 8) for v in point]
    hips = arm.matrix_world @ arm.pose.bones["hips"].head
    chest = arm.matrix_world @ arm.pose.bones["neck"].head
    if resting:                                         # a wedge pillow under the upper back, touching body and bed
        rise = math.radians(resting["slope_deg"])
        slope = (across * math.cos(rise) + UP * math.sin(rise)).normalized()
        up_normal = slope.cross(away).normalized()
        up_normal = up_normal if up_normal.z > 0 else -up_normal
        reach = 0.62 * scale
        gap = max(0.02, half + reach * math.sin(tilt - rise) - half)
        under = resting["hinge"] + slope * reach + up_normal * (gap / 2)
        box(f"SET_{p['id']}_pillow", under, (0.34 * scale, 0.66 * scale, gap), (slope, away, up_normal),
            material([214, 222, 240], 0.9), min(0.012, gap * 0.3))
    if p.get("blanket"):
        cloth = noisy(p["blanket"], 9, 14.0, rough=0.9, name=f"SET_{p['id']}_blanket_mat")
        lean = (along, away, front)
        box(f"SET_{p['id']}_blanket_body", hips.lerp(chest, 0.36) + front * (0.02 * scale),
            ((chest - hips).length * 0.72, 0.64 * scale, 2 * half + 0.035), lean, cloth, 0.05)
        legs_at = hips + flat * (0.4 * scale)
        if resting:
            legs_at.z = resting["deck_top"] + half + 0.012
        box(f"SET_{p['id']}_blanket_legs", legs_at, (0.86 * scale, 0.64 * scale, 2 * half + 0.028), (flat, away, UP),
            cloth, 0.05)
    for ob in parts:
        bpy.data.objects.remove(ob)


def ivpole(p, s, cam):
    """A drip stand with a bag and its tube."""
    across, away = Vector(s["across"]), Vector(s["away"])
    steel = material([150, 158, 175], 0.3, 0.85)
    base = Vector((s["middle"][0], s["middle"][1], 0.0))
    top = base + UP * s["top"]
    tube(f"SET_{p['id']}_pole", base + UP * 0.05, top, 0.014, steel)
    for k in range(5):
        a = k * 2 * math.pi / 5
        foot = base + across * (math.cos(a) * 0.24) + away * (math.sin(a) * 0.24) + UP * 0.03
        tube(f"SET_{p['id']}_foot{k}", base + UP * 0.07, foot, 0.012, steel, 8)
        ball(f"SET_{p['id']}_wheel{k}", Vector((foot.x, foot.y, 0.022)), 0.022, material([22, 22, 26], 0.45), (1, 1, 1))
    tube(f"SET_{p['id']}_hook", top - across * 0.13, top + across * 0.13, 0.009, steel, 8)
    bag = top - across * 0.11 - UP * 0.16
    box(f"SET_{p['id']}_bag", bag, (0.13, 0.045, 0.22), (across, away), material([175, 205, 225], 0.18), 0.022)
    run_ = [bag - UP * 0.12, bag - UP * 0.38 + across * 0.05, bag - UP * 0.5 - across * 0.04, bag - UP * 0.62 + across * 0.09]
    for k in range(len(run_) - 1):
        tube(f"SET_{p['id']}_line{k}", run_[k], run_[k + 1], 0.006, material([200, 215, 235], 0.25), 8)


MAKE = {"ivpole": ivpole, "sidewall": sidewall, "plate": plate, "avatar": avatar, "window": window, "curtain": curtain, "panel": panel, "balloons": balloons, "bed": bed, "sleeper": sleeper,
        "monitor": monitor, "stand": stand, "device": device, "chair": chair, "letter": letter, "door": door, "card": card}


def room(plan, cam):
    away, across = (Vector(v) for v in screen.level(cam))
    eye = Vector((cam["pos"][0], cam["pos"][1], 0.0))
    floor = plan["floor"]
    mid = eye + away * 6.0
    mesh("SET_floor", [mid + across * x + away * y for x, y in ((-14, -9), (14, -9), (14, 14), (-14, 14))], [[0, 1, 2, 3]],
         noisy(floor["colour"], floor.get("spread", 14), floor.get("scale", 2.2), floor.get("rough", 0.55), name="SET_floor_mat"))
    wall = plan["wall"]
    at = eye + away * wall["depth"]
    mesh("SET_wall", [at + across * x + UP * z for x, z in ((-12, 0), (12, 0), (12, 7), (-12, 7))], [[0, 1, 2, 3]],
         noisy(wall["colour"], wall.get("spread", 8), wall.get("scale", 1.3), wall.get("rough", 0.9), name="SET_wall_mat"))
    box("SET_skirting", at - away * 0.02 + UP * 0.06, (24, 0.05, 0.12), (across, away),
        material([max(0, c - 40) for c in wall["colour"]], 0.7), 0.006)
    seam = material([max(0, c - 30) for c in floor["colour"]], 0.65)
    for k in range(-6, 8):
        box(f"SET_floor_seam_a{k + 6}", eye + across * (k * 1.2) + away * 3.0 + UP * 0.0012, (0.012, 12.0, 0.0022), (across, away), seam, 0.0)
        box(f"SET_floor_seam_b{k + 6}", eye + away * (k * 1.2 + 2.0) + UP * 0.0012, (16.0, 0.012, 0.0022), (across, away), seam, 0.0)
    plate_mat = material([196, 200, 212], 0.45)
    for k, x in enumerate((0.55, 0.72)):
        spot = eye + across * x + away * (wall["depth"] - 0.03) + UP * 0.45
        box(f"SET_wall_socket{k}", spot, (0.09, 0.025, 0.09), (across, away), plate_mat, 0.008)
        for dx in (-0.018, 0.018):
            box(f"SET_wall_socket{k}_hole{int(dx * 1000)}", spot + across * dx - away * 0.014, (0.012, 0.006, 0.012),
                (across, away), material([30, 30, 36], 0.5), 0.002)


def lamps(plan, cam):
    away, across = (Vector(v) for v in screen.level(cam))
    eye = Vector((cam["pos"][0], cam["pos"][1], 0.0))
    for lamp in plan["lamps"]:
        data = bpy.data.lights.new(lamp["id"], lamp.get("type", "AREA"))
        data.color = linear(lamp["colour"])
        data.energy = lamp["power"]
        if data.type == "AREA":
            data.size = lamp.get("size", 1.0)
        else:
            data.shadow_soft_size = lamp.get("size", 0.15)
        ob = link(bpy.data.objects.new(lamp["id"], data))
        ob.location = eye + across * lamp["at"][0] + away * lamp["at"][1] + UP * lamp["at"][2]
        target = eye + across * lamp["look"][0] + away * lamp["look"][1] + UP * lamp["look"][2]
        ob.rotation_euler = (target - ob.location).to_track_quat("-Z", "Y").to_euler()


def main():
    opts = parse_args()
    plan = screen.validate(json.loads(Path(opts["layout"]).read_text(encoding="utf-8")))
    cam = json.loads(opts["camera"])
    out = Path(opts["out"])
    saveguard.check_write_path(out)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    MATERIALS.clear()
    room(plan, cam)
    carried = {"avatar", "monitor"}                   # built after what they rest on
    for piece in sorted(plan["pieces"], key=lambda q: q["kind"] in carried):
        spot = screen.spot_of(cam, piece)
        level_away = Vector(screen.level(cam)[0])
        if "world" in piece:                              # a floor piece put at a known place (under the character)
            at = Vector((piece["world"][0], piece["world"][1], 0.0))
            a = math.radians(piece.get("facing", 0.0))   # which way it faces: 0 is toward -Y, like the character
            spot = dict(spot, middle=(at.x, at.y, spot["middle"][2]), across=(math.cos(a), math.sin(a), 0.0),
                        away=(math.sin(a), -math.cos(a), 0.0), width=piece.get("width", spot["width"]))
        if piece.get("push"):                             # moved back from the camera until nothing is inside anything
            shift = level_away * piece["push"]
            spot = dict(spot, middle=tuple(Vector(spot["middle"]) + shift),
                        corners=[tuple(Vector(c) + shift) for c in spot["corners"]])
        MAKE[piece["kind"]](piece, spot, cam)
    lamps(plan, cam)
    world = bpy.data.worlds.new("SET_world")
    world.use_nodes = True
    back = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    back.inputs["Color"].default_value = (*linear(plan["world"]), 1.0)
    bpy.context.scene.world = world
    objects = list(bpy.context.scene.collection.objects)
    resting = {name: {k: (list(v) if hasattr(v, "to_tuple") else v) for k, v in bed_.items()} for name, bed_ in BEDS.items()}
    result = {"pieces": len(plan["pieces"]), "objects": len(objects), "camera": cam, "beds": resting,
              "saved": str(saveguard.safe_save_as(out))}
    print("BFS_LAYOUT_OK", json.dumps(result))


if __name__ == "__main__":
    main()
