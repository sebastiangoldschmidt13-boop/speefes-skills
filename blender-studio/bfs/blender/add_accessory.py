"""Accessories on a character, in Blender. Called by `python -m bfs.accessory` (never run by hand).

    blender -b --python add_accessory.py -- --mode add   --plan <plan.json> --report <json>
    blender -b --python add_accessory.py -- --mode check --character <blend> --report <json>

add: opens the character (read only), zeroes its pose for the build, makes every accessory from the body's own surface
at rest (nearest-point conform, thickness, soft edges), parents each to one bone so it follows that bone, restores the
pose and saves a NEW file through bfs.saveguard.

check: opens the character, poses it in a few test poses, and measures every ACC_ object against the body's surface:
the deepest vertex inside it (sink), the closest vertex to it (float), the parent bone and the material's texture.
Writes numbers only; the verdict is made by bfs.accessory.judge.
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
from mathutils import Matrix, Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

from bfs import accessory as acc  # noqa: E402
from bfs import saveguard  # noqa: E402

TAU = 2.0 * math.pi
BEVEL_M = 0.003                       # soft edge radius, metres
TEXTURE_IDS = ("ShaderNodeTexNoise", "ShaderNodeTexVoronoi", "ShaderNodeTexChecker", "ShaderNodeTexImage")

# shape: (gap to the body, max gap pulled in), metres. Points closer than gap are moved out to gap; points further than
# max gap are pulled in to max gap, so the piece hugs the body instead of hanging off it.
FIT = {"cap": (0.003, 0.012), "hood": (0.003, 0.03), "headband": (0.002, 0.012), "glasses": (0.002, 0.012),
       "scarf": (0.002, 0.02), "sash": (0.002, 0.015), "belt": (0.002, 0.012), "cape": (0.003, 0.012),
       "backpack": (0.003, 0.12), "pad": (0.003, 0.02), "wrist": (0.002, 0.012)}
THICK = {"cap": 0.006, "hood": 0.008, "headband": 0.006, "scarf": 0.012, "sash": 0.005, "belt": 0.008, "cape": 0.006,
         "pad": 0.010, "wrist": 0.006}

POSES = {
    "rest": {},
    "head-turn": {"head": ("z", 30.0), "neck": ("x", -12.0)},
    "arm-and-leg": {"upper_arm.L": ("x", -70.0), "upper_arm.R": ("x", 55.0), "thigh.L": ("x", 35.0),
                    "hips": ("z", 12.0)},
}


# ------------------------------------------------------------------ small geometry (lists of Vectors)

def perp(v):
    ref = Vector((1.0, 0.0, 0.0)) if abs(v.normalized().x) < 0.9 else Vector((0.0, 1.0, 0.0))
    return v.cross(ref).normalized()


def ellipsoid(c, rx, ry, rz, keep_above=None, rings=12, segs=18):
    verts, faces = [], []
    for i in range(rings + 1):
        phi = math.pi * i / rings
        for j in range(segs):
            th = TAU * j / segs
            verts.append(Vector((c.x + rx * math.sin(phi) * math.cos(th), c.y + ry * math.sin(phi) * math.sin(th),
                                 c.z + rz * math.cos(phi))))
    for i in range(rings):
        for j in range(segs):
            a, b = i * segs + j, i * segs + (j + 1) % segs
            cc, d = (i + 1) * segs + (j + 1) % segs, (i + 1) * segs + j
            faces.append((a, d, cc, b))
    if keep_above is not None:
        keep = [f for f in faces if all(verts[k].z >= keep_above for k in f)]
        return _reindex(verts, keep)
    return verts, faces


def _reindex(verts, faces):
    used = sorted({k for f in faces for k in f})
    remap = {old: new for new, old in enumerate(used)}
    return [verts[k] for k in used], [tuple(remap[k] for k in f) for f in faces]


def band(c, axis, rx, ry, height, segs=28, u=None):
    axis = axis.normalized()
    u = (u or perp(axis)).normalized()
    v = axis.cross(u).normalized()
    verts = []
    for side in (-0.5, 0.5):
        cc = c + axis * height * side
        for j in range(segs):
            th = TAU * j / segs
            verts.append(cc + u * (rx * math.cos(th)) + v * (ry * math.sin(th)))
    faces = [(j, (j + 1) % segs, segs + (j + 1) % segs, segs + j) for j in range(segs)]
    return verts, faces


def wrap(c, radius_of, z_of, height, segs=36):
    """A band round a vertical body: at each angle theta (0 = +X, pi/2 = back +Y) it sits radius_of(theta) from the
    centre c, its bottom edge at z_of(theta)."""
    verts = []
    for j in range(segs):
        th = TAU * j / segs
        r = radius_of(th)
        p = Vector((c.x + r * math.cos(th), c.y + r * math.sin(th), z_of(th)))
        verts.append(p)
        verts.append(p + Vector((0.0, 0.0, height)))
    faces = []
    for j in range(segs):
        k = (j + 1) % segs
        faces.append((2 * j, 2 * k, 2 * k + 1, 2 * j + 1))
    return verts, faces


def tube(path, radius, closed, sides=8):
    n = len(path)
    verts = []
    for i, p in enumerate(path):
        if closed:
            t = path[(i + 1) % n] - path[i - 1]
        else:
            t = path[min(i + 1, n - 1)] - path[max(i - 1, 0)]
        t = t.normalized() if t.length > 1e-9 else Vector((0.0, 0.0, 1.0))
        nn = perp(t)
        bb = t.cross(nn).normalized()
        for k in range(sides):
            a = TAU * k / sides
            verts.append(p + (nn * math.cos(a) + bb * math.sin(a)) * radius)
    faces = []
    for i in range(n if closed else n - 1):
        i2 = (i + 1) % n
        for k in range(sides):
            faces.append((i * sides + k, i * sides + (k + 1) % sides, i2 * sides + (k + 1) % sides, i2 * sides + k))
    return verts, faces


def panel(p0, p1, across, rows, bow=None):
    """A sheet from p0 to p1, `across` wide (centred), with an optional outward bow in the middle."""
    verts = []
    for i in range(rows + 1):
        t = i / rows
        c = p0.lerp(p1, t)
        if bow is not None:
            c = c + bow * math.sin(math.pi * t)
        for s in (-0.5, 0.5):
            verts.append(c + across * s)
    faces = [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(rows)]
    return verts, faces


def box(c, half):
    corners = [c + Vector((sx * half.x, sy * half.y, sz * half.z)) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return corners, faces


def face_normal(verts, f):
    a, b, c = verts[f[0]], verts[f[1]], verts[f[2]]
    return (b - a).cross(c - a)


def orient(verts, faces, bvh):
    """Turn the faces so their normals point away from the body (vote over the faces)."""
    score = 0.0
    for f in faces:
        n = face_normal(verts, f)
        if n.length == 0.0:
            continue
        cen = sum((verts[k] for k in f), Vector()) / len(f)
        hit = bvh.find_nearest(cen)
        if hit[0] is None:
            continue
        score += n.normalized().dot(cen - hit[0])
    if score < 0:
        return [tuple(reversed(f)) for f in faces]
    return faces


def thicken(verts, faces, t):
    """A thin skin of thickness t around an open or closed sheet. The sheet becomes the body-facing skin (its faces turned
    round), a copy t further out along the averaged normal becomes the outer skin, and a rim joins the two along every
    open edge. Explicit, so the thickness is exactly t (Blender's Solidify was seen to push some vertices inward)."""
    n = len(verts)
    acc_n = [Vector((0.0, 0.0, 0.0)) for _ in range(n)]
    for f in faces:
        fn = face_normal(verts, f)
        if fn.length == 0.0:
            continue
        fn = fn.normalized()
        for k in f:
            acc_n[k] += fn
    vn = [a.normalized() if a.length > 1e-12 else Vector((0.0, 0.0, 1.0)) for a in acc_n]
    allv = list(verts) + [verts[i] + vn[i] * t for i in range(n)]
    out_faces = [tuple(reversed(f)) for f in faces] + [tuple(k + n for k in f) for f in faces]
    used = set()
    for f in faces:
        for i in range(len(f)):
            used.add((f[i], f[(i + 1) % len(f)]))
    for a, b in used:
        if (b, a) not in used:
            out_faces.append((a, b, b + n, a + n))
    return allv, out_faces


def conform(verts, bvh, gap, maxgap):
    out = []
    for v in verts:
        co, n, _, _ = bvh.find_nearest(v)
        if co is None:
            out.append(v)
            continue
        s = (v - co).dot(n)
        if s < gap:
            out.append(co + n * gap)
        elif s > maxgap:
            out.append(co + n * maxgap)
        else:
            out.append(v)
    return out


# ------------------------------------------------------------------ scene helpers

def arm_of():
    arm = next((o for o in bpy.context.scene.objects if o.type == "ARMATURE"), None)
    if arm is None:
        raise SystemExit("no armature in the character file")
    return arm


def body_meshes(arm):
    out = []
    for ob in bpy.context.scene.objects:
        if ob.type == "MESH" and ob.name.startswith("HAIR_pixels") and ob.parent == arm:
            out.append(ob)                              # blocky hair is part of the head: gear sits over it
            continue
        if ob.type != "MESH" or ob.name.startswith("ACC_") or ob.get("bfs_part") not in (None, "bridges"):
            continue
        if any(m.type == "ARMATURE" and m.object == arm for m in ob.modifiers):
            out.append(ob)
    return out


def skin_groups(arm):
    """The bone names the body's skin is weighted to (a Rigify rig has control bones that move nothing)."""
    return {g.name for ob in body_meshes(arm) for g in ob.vertex_groups}


def body_bvh(bodies):
    """BVH of the bodies as they are now (evaluated, so the pose counts)."""
    dg = bpy.context.evaluated_depsgraph_get()
    verts, polys = [], []
    for ob in bodies:
        ev = ob.evaluated_get(dg)
        me = ev.to_mesh()
        base = len(verts)
        verts += [ev.matrix_world @ v.co for v in me.vertices]
        polys += [tuple(base + k for k in p.vertices) for p in me.polygons]
        ev.to_mesh_clear()
    return BVHTree.FromPolygons(verts, polys)


def zero_pose(arm):
    snap = {}
    for pb in arm.pose.bones:
        snap[pb.name] = (pb.rotation_mode, tuple(pb.location), tuple(pb.rotation_quaternion), tuple(pb.rotation_euler),
                         tuple(pb.scale))
        pb.rotation_mode = "QUATERNION"
        pb.location = (0.0, 0.0, 0.0)
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)
    bpy.context.view_layer.update()
    return snap


def restore_pose(arm, snap):
    for pb in arm.pose.bones:
        if pb.name in snap:
            mode, loc, quat, eul, scale = snap[pb.name]
            pb.rotation_mode = mode
            pb.location = loc
            pb.rotation_quaternion = quat
            pb.rotation_euler = eul
            pb.scale = scale
    bpy.context.view_layer.update()


def set_test_pose(arm, pose):
    """Rest, then the named test pose (bones by standard key, rotations in degrees about one local axis)."""
    names = {b.name: b for b in arm.data.bones}
    snap = zero_pose(arm)
    for key, (axis, deg) in POSES[pose].items():
        rig = acc.resolve_bone(key, list(names))
        if rig is None:
            continue
        pb = arm.pose.bones[rig]
        pb.rotation_mode = "XYZ"
        eul = [0.0, 0.0, 0.0]
        eul["xyz".index(axis)] = math.radians(deg)
        pb.rotation_euler = eul
    bpy.context.view_layer.update()
    return snap


def bone_world(arm, rig_name):
    b = arm.data.bones[rig_name]
    return arm.matrix_world @ b.head_local, arm.matrix_world @ b.tail_local


def bone_space(arm, rig_name):
    """The matrix a child made with parent type BONE at rest is placed in (measured, not assumed)."""
    probe = bpy.data.objects.new("ACC_probe_tmp", None)
    bpy.context.scene.collection.objects.link(probe)
    probe.parent = arm
    probe.parent_type = "BONE"
    probe.parent_bone = rig_name
    probe.matrix_parent_inverse = Matrix.Identity(4)
    probe.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()
    space = probe.matrix_world.copy()
    bpy.data.objects.remove(probe)
    return space


def srgb_to_linear(c):
    return [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]


def make_material(name, colour, texture):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    lin = srgb_to_linear(colour)
    dark = [c * 0.72 for c in lin] + [1.0]
    light = [min(1.0, c * 1.12) for c in lin] + [1.0]
    if texture == "knit":
        tex = nodes.new("ShaderNodeTexNoise")
        tex.inputs["Scale"].default_value = 160.0
        tex.inputs["Detail"].default_value = 6.0
        rough, bump_s = 0.85, 0.35
    elif texture == "weave":
        tex = nodes.new("ShaderNodeTexChecker")
        tex.inputs["Scale"].default_value = 110.0
        rough, bump_s = 0.6, 0.2
    elif texture == "leather":
        tex = nodes.new("ShaderNodeTexVoronoi")
        tex.inputs["Scale"].default_value = 48.0
        rough, bump_s = 0.45, 0.5
    else:  # metal
        tex = nodes.new("ShaderNodeTexNoise")
        tex.inputs["Scale"].default_value = 30.0
        rough, bump_s = 0.28, 0.05
        bsdf.inputs["Metallic"].default_value = 0.9
    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    colour_in = [s for s in mix.inputs if s.type == "RGBA" and s.enabled]
    colour_in[0].default_value = dark
    colour_in[1].default_value = light
    fac = tex.outputs["Fac"] if texture != "leather" else tex.outputs["Distance"]
    links.new(fac, mix.inputs["Factor"])
    links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = bump_s
    links.new(fac, bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    bsdf.inputs["Roughness"].default_value = rough
    return mat


def textured(mat) -> bool:
    if mat is None or not mat.use_nodes:
        return False
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        return False
    stack, seen = [], set()
    for name in ("Base Color", "Normal"):
        stack += [link.from_node for link in bsdf.inputs[name].links]
    while stack:
        node = stack.pop()
        if node.name in seen:
            continue
        seen.add(node.name)
        if node.bl_idname in TEXTURE_IDS:
            return True
        stack += [link.from_node for s in node.inputs for link in s.links]
    return False


def base_colour(mat):
    if mat is None or not mat.use_nodes:
        return None
    bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        return None
    return [round(c, 3) for c in bsdf.inputs["Base Color"].default_value[:3]]


# ------------------------------------------------------------------ the landmarks (rest boxes of body parts)

def landmarks(bodies, arm, bones):
    """{standard key: (min, max)} from each vertex's strongest bone (rest coordinates)."""
    rig_to_key = {}
    for key, rig in bones.items():
        if rig:
            rig_to_key.setdefault(rig, key)
    pts = {}
    for ob in bodies:
        names = {g.index: g.name for g in ob.vertex_groups}
        for v in ob.data.vertices:
            for g in v.groups:
                key = rig_to_key.get(names.get(g.group))
                if key is not None and g.weight >= 0.5:      # a vertex counts for every bone that holds at least half
                    pts.setdefault(key, []).append(ob.matrix_world @ v.co)
    out = {}
    for key, ps in pts.items():
        lo = Vector((min(p.x for p in ps), min(p.y for p in ps), min(p.z for p in ps)))
        hi = Vector((max(p.x for p in ps), max(p.y for p in ps), max(p.z for p in ps)))
        out[key] = (lo, hi)
    return out


def region(lm, key, fallback=()):
    for k in (key,) + tuple(fallback):
        if k in lm:
            return lm[k]
    return None


def size_of(box_):
    lo, hi = box_
    return (hi - lo) * 0.5, (lo + hi) * 0.5


# ------------------------------------------------------------------ the shapes: (part name, verts, faces, mode)

def surface_radius(bvh, c, z, th, default, offset, r_max):
    """Distance from c along angle th, at height z, to the OUTERMOST body surface on that ray, plus a margin. The body is
    layered (base and overlay skins, stepped edges), so every hit along the ray is collected and the farthest kept."""
    d = Vector((math.cos(th), math.sin(th), 0.0))
    origin = Vector((c.x, c.y, z))
    far, pos = None, origin
    for _ in range(24):
        hit = bvh.ray_cast(pos + d * 1e-5, d)
        if hit[0] is None:
            break
        dist = (hit[0] - origin).length
        if dist > r_max:              # the arms, the next figure: not the torso this band goes round
            break
        far = dist if far is None else max(far, dist)
        pos = hit[0]
    if far is None:
        return default
    return far + offset


def own_eyes(arm):
    """([x of the eye at -X, x of the eye at +X], their height, their width) from the character's face map, or None."""
    raw = arm.get("bfs_face_map") if arm is not None else None
    if not raw:
        return None
    face = json.loads(raw)
    eyes, box = face.get("eyes"), face.get("head_box")
    if not eyes or not box:
        return None
    (x0, _, z0), (x1, _, z1) = box
    found = []
    for eye in eyes.values():
        left, top, right, bottom = eye["box"]
        found.append((x0 + (left + right) / 2 * (x1 - x0), z1 - (top + bottom) / 2 * (z1 - z0), (right - left) * (x1 - x0)))
    found.sort()
    return [found[0][0], found[-1][0]], sum(f[1] for f in found) / len(found), sum(f[2] for f in found) / len(found)


def build_parts(shape, lm, arm, rig_of, side, bvh):
    """Every piece of one accessory, in world coordinates at rest. mode: shell (thickness and soft edge), closed (soft
    edge only), tube (no thickness: it is already round)."""
    head = region(lm, "head")
    neck = region(lm, "neck")
    chest = region(lm, "chest", ("spine",))
    hips = region(lm, "hips", ("spine",))
    if head is None and shape in ("cap", "hood", "headband", "glasses"):
        raise SystemExit("the character has no head bone to fit to")
    out = []
    if shape == "cap":
        hh, cc = size_of(head)
        top = head[0].z + 0.62 * (head[1].z - head[0].z)
        v, f = ellipsoid(cc, hh.x + 0.018, hh.y + 0.018, hh.z + 0.018, keep_above=top)
        out.append(("dome", v, f, "shell"))
        brim_y = head[0].y - 0.06
        v, f = panel(Vector((cc.x, head[0].y - 0.02, top)), Vector((cc.x, brim_y, top - 0.01)),
                     Vector((hh.x * 1.5, 0.0, 0.0)), 2)
        out.append(("brim", v, f, "shell"))
    elif shape == "hood":
        hh, cc = size_of(head)
        bottom = head[0].z + 0.22 * (head[1].z - head[0].z)
        v, f = ellipsoid(cc, hh.x + 0.035, hh.y + 0.035, hh.z + 0.035, keep_above=bottom)
        out.append(("hood", v, f, "shell"))
    elif shape == "headband":
        hh, cc = size_of(head)
        z = head[0].z + 0.8 * (head[1].z - head[0].z)
        v, f = band(Vector((cc.x, cc.y, z)), Vector((0, 0, 1)), hh.x + 0.008, hh.y + 0.008, 0.03)
        out.append(("band", v, f, "shell"))
    elif shape == "glasses":
        hh, cc = size_of(head)
        z = head[0].z + 0.62 * (head[1].z - head[0].z)
        y = head[0].y - 0.012
        rl = 0.42 * hh.x
        centres = [cc.x - 0.5 * hh.x * 0.95, cc.x + 0.5 * hh.x * 0.95]
        eyes = own_eyes(arm)
        if eyes:                                        # sit on this character's own eyes
            centres, z, wide = eyes
            rl = min(wide * 0.62, (centres[1] - centres[0]) / 2 - 0.008)
        for cx, label in zip(centres, ("L", "R")):
            path = [Vector((cx + rl * math.cos(TAU * j / 24), y, z + rl * math.sin(TAU * j / 24))) for j in range(24)]
            v, f = tube(path, 0.0035, True)
            out.append(("rim-" + label, v, f, "tube"))
        bridge = [Vector((centres[0] + rl, y, z)), Vector(((centres[0] + centres[1]) / 2, y, z + 0.01)),
                  Vector((centres[1] - rl, y, z))]
        v, f = tube(bridge, 0.0032, False)
        out.append(("bridge", v, f, "tube"))
    elif shape == "scarf":
        nk = neck
        if nk is None:  # no neck bone (Roblox R15): a neck band just under the head
            hh, cc = size_of(head)
            nk = (Vector((cc.x - 0.45 * hh.x, cc.y - 0.45 * hh.y, head[0].z - 0.10 * (head[1].z - head[0].z))),
                  Vector((cc.x + 0.45 * hh.x, cc.y + 0.45 * hh.y, head[0].z + 0.02 * (head[1].z - head[0].z))))
        nh, nc = size_of(nk)
        zc = nk[0].z + 0.6 * (nk[1].z - nk[0].z)
        path = [Vector((nc.x + (nh.x + 0.015) * math.cos(TAU * j / 24), nc.y + (nh.y + 0.015) * math.sin(TAU * j / 24), zc))
                for j in range(24)]
        v, f = tube(path, 0.014, True)
        out.append(("wrap", v, f, "tube"))
        front = nk[0].y - 0.02
        v, f = panel(Vector((nc.x + 0.02, front, zc - 0.02)), Vector((nc.x + 0.02, front - 0.02, zc - 0.32)),
                     Vector((0.05, 0.0, 0.0)), 6)
        out.append(("tail", v, f, "shell"))
    elif shape == "sash":
        hh, cc = size_of(hips)
        z0 = hips[0].z + 0.62 * (hips[1].z - hips[0].z)
        zmid = z0 + 0.025
        rmax = 1.3 * max(hh.x, hh.y)
        v, f = wrap(cc, lambda th: surface_radius(bvh, cc, zmid, th, max(hh.x, hh.y) + 0.01, 0.003, rmax),
                    lambda th: z0 + 0.06 * math.sin(th), 0.05)
        out.append(("band", v, f, "shell"))
    elif shape == "belt":
        hh, cc = size_of(hips)
        z0 = hips[0].z + 0.35 * (hips[1].z - hips[0].z)
        zmid = z0 + 0.02
        rmax = 1.3 * max(hh.x, hh.y)
        v, f = wrap(cc, lambda th: surface_radius(bvh, cc, zmid, th, max(hh.x, hh.y) + 0.01, 0.003, rmax),
                    lambda th: z0, 0.045)
        out.append(("band", v, f, "shell"))
    elif shape == "cape":
        hh, cc = size_of(chest)
        top = chest[1].z - 0.12          # below the neck's blended skin, which moves with the neck, not the chest
        bottom = hips[0].z if hips is not None else chest[0].z
        back = chest[1].y + 0.02
        v, f = panel(Vector((cc.x, back, top)), Vector((cc.x, back + 0.01, bottom)), Vector((1.8 * hh.x, 0, 0)), 8,
                     bow=Vector((0.0, 0.05, 0.0)))
        out.append(("sheet", v, f, "shell"))
    elif shape == "backpack":
        hh, cc = size_of(chest)
        depth = 0.16
        c = Vector((cc.x, chest[1].y + 0.02 + depth * 0.5, cc.z))
        v, f = box(c, Vector((0.45 * hh.x * 2.0 * 0.5 + 0.1 * hh.x, depth * 0.5, 0.42 * hh.z)))
        out.append(("bag", v, f, "closed"))
    elif shape == "pad":
        rig = rig_of(f"upper_arm.{side}")
        p0, _ = bone_world(arm, rig)
        v, f = ellipsoid(p0 + Vector((0.0, 0.0, 0.0)), 0.10, 0.10, 0.06, keep_above=p0.z)
        out.append(("pad", v, f, "shell"))
    elif shape == "wrist":
        rig = rig_of(f"forearm.{side}")
        h0, h1 = bone_world(arm, rig)
        axis = (h1 - h0)
        p = h0 + axis * 0.85
        fa = region(lm, f"forearm.{side}")
        r = 0.035
        if fa is not None:
            fh, _ = size_of(fa)
            r = max(0.02, 0.5 * min(fh.x, fh.y) + 0.01)
        v, f = band(p, axis, r, r, 0.03)
        out.append(("band", v, f, "shell"))
    else:
        raise SystemExit(f"no shape {shape}")
    return out


# ------------------------------------------------------------------ add

def add(plan_path, report_path):
    plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    problems = acc.validate_plan(plan)
    if problems:
        raise SystemExit("; ".join(problems))
    bpy.ops.wm.open_mainfile(filepath=plan["character"])
    arm = arm_of()
    names = [b.name for b in arm.data.bones]
    bones = acc.bones_for(names, skin_groups(arm))
    snap = zero_pose(arm)
    bodies = body_meshes(arm)
    if not bodies:
        raise SystemExit("no body mesh on the character's armature")
    bvh = body_bvh(bodies)
    lm = landmarks(bodies, arm, bones)
    scene = bpy.context.scene
    created, missing, spaces = [], [], {}
    for obj in plan["objects"]:
        key = obj["key"]
        rig = bones.get(key)
        if rig is None:
            missing.append({"item": obj["item"], "needs": key})
            continue
        if rig not in spaces:
            spaces[rig] = bone_space(arm, rig)
        side = obj.get("side")
        parts = build_parts(obj["shape"], lm, arm, lambda k: bones.get(k), side, bvh)
        mat = make_material(f"ACC_{obj['item']}_{side or 'mat'}_mat", obj["colour"], obj["texture"])
        for part_name, verts, faces, mode in parts:
            gap, maxgap = FIT[obj["shape"]]
            verts = conform(verts, bvh, gap, maxgap)
            if mode in ("shell", "closed"):
                faces = orient(verts, faces, bvh)
            if mode == "shell":
                verts, faces = thicken(verts, faces, THICK[obj["shape"]])
            name = f"ACC_{obj['item']}_{part_name}" + (f"_{side}" if side else "")
            me = bpy.data.meshes.new(name)
            me.from_pydata([tuple(v) for v in verts], [], faces)
            me.validate()
            for p in me.polygons:
                p.use_smooth = True
            ob = bpy.data.objects.new(name, me)
            scene.collection.objects.link(ob)
            ob.data.materials.append(mat)
            if mode in ("shell", "closed"):
                bev = ob.modifiers.new("Bevel", "BEVEL")
                bev.width = BEVEL_M
                bev.segments = 2
                bev.limit_method = "ANGLE"
                bev.angle_limit = math.radians(40)
                dg = bpy.context.evaluated_depsgraph_get()
                new = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
                old = ob.data
                ob.modifiers.clear()
                ob.data = new
                bpy.data.meshes.remove(old)
                ob.data.materials.clear()
                ob.data.materials.append(mat)
            ob.parent = arm
            ob.parent_type = "BONE"
            ob.parent_bone = rig
            ob.matrix_parent_inverse = spaces[rig].inverted()
            ob.matrix_basis = Matrix.Identity(4)
            ob["bfs_part"] = "accessory"
            ob["bfs_item"] = obj["item"]
            ob["bfs_bone"] = rig
            created.append({"name": name, "item": obj["item"], "bone": rig, "verts": len(ob.data.vertices),
                            "colour": obj["colour"], "texture": obj["texture"]})
    bpy.context.view_layer.update()
    restore_pose(arm, snap)
    result = {"schema": acc.SCHEMA, "objects": created, "missing": missing,
              "bones": {k: v for k, v in bones.items()}}
    result["saved"] = str(saveguard.safe_save_as(plan["out"]))
    Path(report_path).write_text(json.dumps(result, indent=2), encoding="utf-8")


# ------------------------------------------------------------------ check

def check(character, report_path):
    bpy.ops.wm.open_mainfile(filepath=character)
    arm = arm_of()
    names = [b.name for b in arm.data.bones]
    bones = acc.bones_for(names, skin_groups(arm))
    bodies = body_meshes(arm)
    accs = [ob for ob in bpy.context.scene.objects if ob.get("bfs_part") == "accessory"]
    objects = []
    for ob in accs:
        objects.append({"name": ob.name, "item": ob.get("bfs_item"), "expect_bone": ob.get("bfs_bone"),
                        "bone": ob.parent_bone, "parent_type": ob.parent_type, "parent": ob.parent.name if ob.parent else None,
                        "material": ob.material_slots[0].material.name if ob.material_slots and ob.material_slots[0].material else None,
                        "textured": bool(ob.material_slots and textured(ob.material_slots[0].material)),
                        "colour": base_colour(ob.material_slots[0].material) if ob.material_slots else None,
                        "poses": []})
    for pose in POSES:
        snap = set_test_pose(arm, pose)
        bvh = body_bvh(bodies)
        dg = bpy.context.evaluated_depsgraph_get()
        for ob, rec in zip(accs, objects):
            ev = ob.evaluated_get(dg)
            pts = [ev.matrix_world @ v.co for v in ev.data.vertices]
            sink, flt = 0.0, float("inf")
            for p in pts:
                co, n, _, dist = bvh.find_nearest(p)
                if co is None:
                    continue
                s = (p - co).dot(n)
                sink = max(sink, -s)
                flt = min(flt, dist)
            rec["poses"].append({"pose": pose, "sink_m": round(max(0.0, sink), 5),
                                 "float_m": round(flt if flt != float("inf") else 99.0, 5), "verts": len(pts)})
        restore_pose(arm, snap)
    missing = []
    for item in acc.ITEM_NAMES:
        spec = acc.ITEMS[item]
        if spec.get("sides"):
            for side in ("L", "R"):
                if bones.get(f"{spec['bone']}.{side}") is None:
                    missing.append(f"{item} {side}: {spec['bone']}.{side}")
        elif bones.get(spec["bone"]) is None:
            missing.append(f"{item}: {spec['bone']}")
    result = {"schema": acc.SCHEMA, "objects": objects, "missing_bones": missing, "bones": bones,
              "poses": list(POSES)}
    Path(report_path).write_text(json.dumps(result, indent=2), encoding="utf-8")


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"mode": None, "plan": None, "character": None, "report": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    return opts


def main():
    opts = parse_args()
    if opts["report"] is None:
        raise SystemExit("--report is needed")
    if opts["mode"] == "add":
        add(opts["plan"], opts["report"])
    elif opts["mode"] == "check":
        check(opts["character"], opts["report"])
    else:
        raise SystemExit("--mode must be add or check")


if __name__ == "__main__":
    main()
