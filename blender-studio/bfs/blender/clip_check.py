"""Blender side of bfs.clipcheck: measure a built take scene. Reads the scene; writes only the report. Never run by hand.

blender -b --factory-startup --python clip_check.py -- --blend <scene> --report <json> [--take <take.json>]
        [--frames 1,2,3] [--pair actor,figure]

Every frame: the actor against the held figure (parts and depths), both their hands, joined parts, each person's own
clipping, and where the head, hands and body are. The chosen frames: every other pair of groups, flickering surfaces
and what the camera sees. Textures and sizes: once for each object.

How depth is measured: each mesh is split into connected pieces. For two pieces whose boxes meet, points are laid
1.2 cm apart over the seen triangles of one inside the other's box; a point inside the other piece (half-space test
for a convex piece, else two-way ray parity from bfs\\blender\\scene_check.py) is as deep as it is far from that
piece's surface. Both directions; the larger counts. A face whose texture is see-through is not a surface.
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
import numpy as np  # noqa: E402
from bpy_extras.object_utils import world_to_camera_view  # noqa: E402
from mathutils import Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

import scene_check as sc  # noqa: E402
from bfs import clipcheck as cc, saveguard, take as takes  # noqa: E402

SPACING = 0.012          # metres between the points laid on a surface
MOST_POINTS = 30000      # for one piece against one piece; beyond it the points are spread wider
SEEN_DEPTH = 0.004       # shallower overlaps are not written down
PLANE_M = 0.0005         # surfaces this close to one plane flicker
SAME_WAY = math.cos(math.radians(0.5))
NECK_BAND = 0.2          # the neck: this share of the head's height above and below the head and torso joint ...
NECK_REACH = 0.9         # ... and within this share of it from the body's upright line
FLOOR_THICK = 0.6        # a set mesh named floor, no thicker than this and four times as wide, is a floor slab ...
FLOOR_REACH = 1.0        # ... and a person who is both above its top and up to this far under it goes through it
FACE_PARTS = ("BFS_eyes", "BFS_mouth", "BFS_brows")
PARTS = ["other"]


def part_id(name) -> int:
    if name not in PARTS:
        PARTS.append(name)
    return PARTS.index(name)


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "report": None, "take": None, "frames": None, "pair": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not opts["blend"] or not opts["report"]:
        raise SystemExit("need --blend and --report")
    return opts


class NotRun(dict):
    """What could not be measured: one line each, with the frames."""

    def add(self, text, frame=None):
        self.setdefault(text, set())
        if frame is not None:
            self[text].add(frame)

    def lines(self):
        return [t + (f" ({cc.span(f)})" if f else "") for t, f in self.items()]


# ---------------------------------------------------------------- what is in the scene

def rendered_objects(scene):
    """Every object a render of this frame would show to the camera (lights, effects and see-through haze left out)."""
    inside = {}

    def walk(layer):
        if layer.exclude or layer.collection.hide_render:
            return
        for ob in layer.collection.objects:
            inside[ob.name] = ob
        for child in layer.children:
            walk(child)

    walk(bpy.context.view_layer.layer_collection)
    deps = bpy.context.evaluated_depsgraph_get()
    out = []
    for name in sorted(inside):
        ob = inside[name]
        if ob.type not in ("MESH", "CURVES", "CURVE", "SURFACE", "FONT", "META"):
            continue
        if ob.evaluated_get(deps).hide_render or not ob.visible_camera:
            continue
        if ob.name.startswith(("BFS_vfx_", "SET_fog")) or ob.get("bfs_see_through"):
            continue
        out.append(ob)
    return out


def armature_of(ob):
    for m in ob.modifiers:
        if m.type == "ARMATURE" and m.object:
            return m.object
    parent = ob.parent
    while parent is not None:
        if parent.type == "ARMATURE":
            return parent
        parent = parent.parent
    return None


def grouping(scene, opts, spec):
    """({object name: group}, {group: {"kind", ...}}, actor group names in order)."""
    meshes = [o for o in scene.objects if o.type in ("MESH", "CURVES", "CURVE", "SURFACE", "FONT", "META")]
    arms = sorted((o for o in scene.objects if o.type == "ARMATURE"), key=lambda o: o.name)
    used = {armature_of(o) for o in meshes}
    arms = [a for a in arms if a in used]
    partners = {}
    if spec:
        report = takes.names(spec)["report"]
        if report.is_file():
            for p in json.loads(report.read_text(encoding="utf-8")).get("partners", []):
                partners[p.get("armature")] = p.get("name")
    arms.sort(key=lambda a: (a.name in partners, a.name))
    names, groups, actors = {}, {}, []
    for n, arm in enumerate(arms):
        group = partners.get(arm.name) or ("hero" if n == 0 else arm.name)
        while group in groups:
            group += "_2"
        groups[group] = {"kind": "actor", "armature": arm.name, "rig": arm.get("bfs_kind")}
        names[arm.name] = group
        actors.append(group)
    figures = cc.figure_names([(o.name, "bfs_set_avatar" in o) for o in meshes])
    assigned = {}
    for ob in meshes:
        arm = armature_of(ob)
        if ob.name in figures:
            group, kind = figures[ob.name], "figure"
            if group in actors:
                group += "_figure"
        elif arm is not None and arm.name in names:
            group, kind = names[arm.name], "actor"
        elif "bfs_grip" in ob:
            group, kind = str(ob.get("bfs_prop") or ob.name.split(".")[0]), "prop"
        else:
            group, kind = "set", "set"
        assigned[ob.name] = group
        groups.setdefault(group, {"kind": kind})
    return assigned, groups, actors


# ---------------------------------------------------------------- one object

def image_nodes(tree, seen=None):
    seen = set() if seen is None else seen
    for node in tree.nodes:
        if node.type == "TEX_IMAGE":
            yield node
        elif node.type == "GROUP" and node.node_tree and node.node_tree.name not in seen:
            seen.add(node.node_tree.name)
            yield from image_nodes(node.node_tree, seen)


ALPHA = {}


def alpha_of(image):
    """The image's alpha as rows x columns, or None when it cannot be read."""
    if image.name not in ALPHA:
        w, h = image.size
        got = None
        if w and h:
            pixels = np.empty(w * h * image.channels, np.float32)
            try:
                image.pixels.foreach_get(pixels)
                got = pixels.reshape(h, w, image.channels)[:, :, 3] if image.channels == 4 else np.ones((h, w), np.float32)
            except RuntimeError:
                got = None
        ALPHA[image.name] = got
    return ALPHA[image.name]


def plain_material(material) -> bool:
    """One flat colour: no picture and no pattern anywhere in it."""
    return not (material.use_nodes and material.node_tree is not None
                and any(n.type.startswith("TEX_") or n.type in ("GROUP", "ATTRIBUTE", "VERTEX_COLOR", "NEW_GEOMETRY")
                        for n in material.node_tree.nodes))


def see_through_image(material):
    """The image whose alpha cuts holes in this material, if there is one: only an alpha that really feeds a shader's
    opacity counts (a surface map packed into another image's alpha does not make anything see-through)."""
    if material is None or not material.use_nodes or material.node_tree is None:
        return None
    wanted = []
    for node in material.node_tree.nodes:
        if node.type == "BSDF_PRINCIPLED":
            wanted.append(node.inputs["Alpha"])
        elif node.type == "MIX_SHADER" and any(l.from_node.type == "BSDF_TRANSPARENT" for i in node.inputs for l in i.links):
            wanted.append(node.inputs[0])
    seen = set()
    while wanted:
        socket = wanted.pop()
        for link in socket.links:
            node = link.from_node
            if node.type == "TEX_IMAGE":
                if link.from_socket.name == "Alpha" and node.image:
                    return node.image
                continue
            if node.name not in seen:
                seen.add(node.name)
                wanted.extend(node.inputs)
    return None


class Geo:
    """One mesh object: its triangles, parts and pieces (fixed), and its corners in the world in the current frame."""

    def __init__(self, ob, group, kind):
        self.name, self.group, self.kind = ob.name, group, kind
        self.world = None
        self.version = 0
        self.topology = None
        self.bridge = "mesh_bridges" in ob.name or ob.get("bfs_part") == "bridges"
        self.body = False
        self.main = {}

    def update(self, ob, deps) -> bool:
        """Read this frame's corners. False when the object has no triangles."""
        shaped = ob.evaluated_get(deps)
        mesh = shaped.to_mesh()
        if mesh is None:
            return False
        try:
            mesh.calc_loop_triangles()
            n, m = len(mesh.vertices), len(mesh.loop_triangles)
            if not n or not m:
                return False
            co = np.empty(n * 3, np.float32)
            mesh.vertices.foreach_get("co", co)
            matrix = np.array(shaped.matrix_world, dtype=np.float64)
            world = co.reshape(n, 3).astype(np.float64) @ matrix[:3, :3].T + matrix[:3, 3]
            if self.topology != (n, m):
                self.build(ob, shaped, mesh, n, m, world)
                self.world = None
            if self.world is None or not np.array_equal(world, self.world):
                self.version += 1
                self.world = world
                self.planes, self.trees = {}, {}
                self.low = np.full((self.count, 3), np.inf)
                self.high = np.full((self.count, 3), -np.inf)
                np.minimum.at(self.low, self.piece_of_vert, world)
                np.maximum.at(self.high, self.piece_of_vert, world)
                a, b, c = (world[self.tris[:, i]] for i in range(3))
                cross = np.cross(b - a, c - a)
                size = np.linalg.norm(cross, axis=1)
                self.area = size / 2
                self.normal = cross / np.maximum(size, 1e-20)[:, None]
                self.tri_low = np.minimum(np.minimum(a, b), c)
                self.tri_high = np.maximum(np.maximum(a, b), c)
            return True
        finally:
            shaped.to_mesh_clear()

    def build(self, ob, shaped, mesh, n, m, world):
        self.topology = (n, m)
        tris = np.empty(m * 3, np.int32)
        mesh.loop_triangles.foreach_get("vertices", tris)
        self.tris = tris.reshape(m, 3)
        loops = np.empty(m * 3, np.int32)
        mesh.loop_triangles.foreach_get("loops", loops)
        loops = loops.reshape(m, 3)
        poly = np.empty(m, np.int32)
        mesh.loop_triangles.foreach_get("polygon_index", poly)
        # which triangles can be seen: not those on a see-through patch of an alpha texture
        self.visible = np.ones(m, bool)
        uv = None
        if mesh.uv_layers.active is not None:
            layer = next((l for l in mesh.uv_layers if l.active_render), mesh.uv_layers.active)
            uv = np.empty(len(mesh.loops) * 2, np.float32)
            layer.uv.foreach_get("vector", uv)
            uv = uv.reshape(-1, 2)
        slots = [s.material for s in shaped.material_slots]
        materials = np.array([mesh.polygons[p].material_index for p in poly], dtype=np.int32) if slots else None
        self.tri_uv = uv[loops].astype(np.float64) if uv is not None else None
        self.tri_alpha, self.alphas = np.full(m, -1, np.int32), []
        # the plain material of each triangle (no pattern in it), else "": two such faces of one material look the same
        plain = [mat.name if mat is not None and plain_material(mat) else "" for mat in slots]
        self.tri_plain = (np.array(plain, dtype=object)[materials.clip(0, len(plain) - 1)] if plain
                          else np.full(m, "", dtype=object))
        if uv is not None and materials is not None:
            weights = np.array([(i, j, 6 - i - j) for i in range(1, 5) for j in range(1, 6 - i)], float) / 6.0
            for slot, material in enumerate(slots):
                image = see_through_image(material)
                alpha = alpha_of(image) if image is not None else None
                if alpha is None:
                    continue
                chosen = np.nonzero(materials == slot)[0]
                if not len(chosen):
                    continue
                at = np.einsum("wk,tkc->twc", weights, uv[loops[chosen]])
                h, w = alpha.shape
                x = (np.mod(at[:, :, 0], 1.0) * w).astype(int).clip(0, w - 1)
                y = (np.mod(at[:, :, 1], 1.0) * h).astype(int).clip(0, h - 1)
                self.visible[chosen] = (alpha[y, x] >= 0.5).mean(axis=1) >= 0.1
                self.tri_alpha[chosen] = len(self.alphas)
                self.alphas.append(alpha)
        # parts: from each corner's strongest vertex group
        groups = [g.name for g in ob.vertex_groups]
        vert_part = np.zeros(n, np.int32)
        weight = np.zeros(n)
        grouped = False
        if groups:
            for v in mesh.vertices:
                if v.groups:
                    g = max(v.groups, key=lambda g: g.weight)
                    if g.group < len(groups) and g.weight > 0:
                        vert_part[v.index] = part_id(cc.part_of(groups[g.group]))
                        weight[v.index] = g.weight / max(1e-9, sum(x.weight for x in v.groups))
                        grouped = True
        self.grouped = grouped and self.kind in ("actor", "figure")
        self.vert_part, self.vert_weight = vert_part, weight
        a, b, c = (vert_part[self.tris[:, i]] for i in range(3))
        self.tri_part = np.where(b == c, b, a)
        self.pieces(mesh, n, world)

    def pieces(self, mesh, n, world):
        """Connected pieces and which are closed. Open pieces whose corners merely sit on one another are joined."""
        starts = np.empty(len(mesh.polygons), np.int32)
        totals = np.empty(len(mesh.polygons), np.int32)
        mesh.polygons.foreach_get("loop_start", starts)
        mesh.polygons.foreach_get("loop_total", totals)
        corner = np.empty(len(mesh.loops), np.int32)
        mesh.loops.foreach_get("vertex_index", corner)
        edges = []
        for s, t in zip(starts, totals):
            ring = corner[s:s + t]
            edges += list(zip(ring.tolist(), np.roll(ring, -1).tolist()))

        def connect(alias):
            parent = list(range(n))

            def root(i):
                while parent[i] != i:
                    parent[i] = parent[parent[i]]
                    i = parent[i]
                return i

            for a, b in edges:
                parent[root(alias[a])] = root(alias[b])
            for i in range(n):
                parent[root(i)] = root(alias[i])
            counts = {}
            for a, b in edges:
                x, y = alias[a], alias[b]
                if x != y:
                    counts[(min(x, y), max(x, y))] = counts.get((min(x, y), max(x, y)), 0) + 1
            opened = {root(a) for (a, b), k in counts.items() if k != 2}
            return [root(i) for i in range(n)], opened

        alias = list(range(n))
        roots, opened = connect(alias)
        if opened:
            first = {}
            for i in range(n):
                if roots[i] in opened:
                    alias[i] = first.setdefault(tuple(np.round(world[i], 5)), i)
            roots, opened = connect(alias)
        ids = {}
        self.piece_of_vert = np.array([ids.setdefault(r, len(ids)) for r in roots], dtype=np.int32)
        self.count = len(ids)
        self.closed = np.array([r not in opened for r in ids], dtype=bool)
        tri_piece = self.piece_of_vert[self.tris[:, 0]]
        order = np.argsort(tri_piece, kind="stable")
        cuts = np.searchsorted(tri_piece[order], np.arange(self.count + 1))
        self.piece_tris = [order[cuts[i]:cuts[i + 1]] for i in range(self.count)]
        self.seen_piece = np.array([bool(self.visible[t].any()) for t in self.piece_tris])

    def solid_at(self, tris, points):
        """For points on (the planes of) these triangles: is the surface there painted, not a see-through patch?"""
        out = self.visible[tris].copy()
        for index, alpha in enumerate(self.alphas):
            pick = np.nonzero(self.tri_alpha[tris] == index)[0]
            if not len(pick):
                continue
            t = tris[pick]
            a, b, c = (self.world[self.tris[t, i]] for i in range(3))
            u, v, w = b - a, c - a, points[pick] - a
            uu, uv, vv = (u * u).sum(1), (u * v).sum(1), (v * v).sum(1)
            wu, wv = (w * u).sum(1), (w * v).sum(1)
            det = np.where(np.abs(uu * vv - uv * uv) < 1e-20, 1.0, uu * vv - uv * uv)
            s_ = (vv * wu - uv * wv) / det
            t_ = (uu * wv - uv * wu) / det
            at = (self.tri_uv[t, 0] * (1 - s_ - t_)[:, None] + self.tri_uv[t, 1] * s_[:, None]
                  + self.tri_uv[t, 2] * t_[:, None])
            h, width = alpha.shape
            x = (np.mod(at[:, 0], 1.0) * width).astype(int).clip(0, width - 1)
            y = (np.mod(at[:, 1], 1.0) * h).astype(int).clip(0, h - 1)
            out[pick] = alpha[y, x] >= 0.5
        return out

    def onto(self, tris, points):
        """The points dropped onto the planes of these triangles."""
        n = self.normal[tris]
        away = ((points - self.world[self.tris[tris, 0]]) * n).sum(axis=1)
        return points - n * away[:, None]

    # -------- one piece

    def solid(self, piece):
        """(plane normals, plane offsets) of a closed convex piece, else None."""
        if piece not in self.planes:
            found = None
            tris = self.piece_tris[piece]
            tris = tris[self.area[tris] > 1e-10]
            if self.closed[piece] and len(tris) >= 4:
                verts = self.world[np.unique(self.tris[tris])]
                middle = verts.mean(axis=0)
                normals = self.normal[tris].copy()
                offsets = np.einsum("ij,ij->i", normals, self.world[self.tris[tris, 0]])
                flip = normals @ middle - offsets > 0
                normals[flip] *= -1
                offsets[flip] *= -1
                if (verts @ normals.T - offsets).max() <= 2e-4:
                    along = verts @ normals.T
                    most = float((along.max(axis=0) - along.min(axis=0)).min()) / 2      # half the thinnest side
                    found = (normals, offsets, tris, most)
            self.planes[piece] = found
        return self.planes[piece]

    def tree(self, piece):
        if piece not in self.trees:
            tris = self.piece_tris[piece]
            used = np.unique(self.tris[tris])
            local = np.searchsorted(used, self.tris[tris])
            self.trees[piece] = BVHTree.FromPolygons(self.world[used].tolist(), local.tolist(), epsilon=0.0)
        return self.trees[piece]


GRID = {}


def grid(n):
    if n not in GRID:
        GRID[n] = np.array([(i / n, j / n, (n - i - j) / n) for i in range(n + 1) for j in range(n + 1 - i)])
    return GRID[n]


def clipped(corners, low, high):
    """The part of a triangle inside a box, as a flat polygon (Sutherland-Hodgman)."""
    poly = corners
    for axis in range(3):
        for bound, sign in ((low[axis], 1.0), (high[axis], -1.0)):
            if not poly:
                return poly
            out = []
            for i, p in enumerate(poly):
                q = poly[i - 1]
                dp, dq = sign * (p[axis] - bound), sign * (q[axis] - bound)
                if (dp >= 0) != (dq >= 0):
                    k = dq / (dq - dp)
                    out.append([q[c] + (p[c] - q[c]) * k for c in range(3)])
                if dp >= 0:
                    out.append(p)
            poly = out
    return poly


def surface_points(geo, tris, low, high, spacing=SPACING, most=MOST_POINTS, seen=True):
    """Points over these triangles where they pass through the box: (points, triangle of each)."""
    low, high = low - 1e-5, high + 1e-5
    if seen:
        tris = tris[geo.visible[tris]]
    tris = tris[np.all((geo.tri_low[tris] <= high) & (geo.tri_high[tris] >= low), axis=1)]
    whole = np.all((geo.tri_low[tris] >= low) & (geo.tri_high[tris] <= high), axis=1)
    cut, cut_owner = [], []
    for t in tris[~whole]:
        poly = clipped(geo.world[geo.tris[t]].tolist(), low, high)
        for i in range(1, len(poly) - 1):
            cut.append((poly[0], poly[i], poly[i + 1]))
            cut_owner.append(t)
    fans = np.concatenate([geo.world[geo.tris[tris[whole]]], np.array(cut, dtype=float).reshape(-1, 3, 3)])
    owner = np.concatenate([tris[whole], np.array(cut_owner, dtype=tris.dtype)]).astype(np.int32)
    if not len(fans):
        return np.zeros((0, 3)), np.zeros(0, np.int32)
    edges = fans - np.roll(fans, 1, axis=1)
    longest = np.sqrt((edges ** 2).sum(axis=2)).max(axis=1)
    area = float(np.sqrt((np.cross(edges[:, 1], edges[:, 2]) ** 2).sum(axis=1)).sum()) / 2
    spacing = max(spacing, math.sqrt(2 * area / most))
    steps = np.clip(np.ceil(longest / spacing), 1, 120).astype(int)
    points, owners = [], []
    for n in np.unique(steps):
        mine = steps == n
        w = grid(int(n))
        points.append(np.einsum("pw,kwc->kpc", w, fans[mine]).reshape(-1, 3))
        owners.append(np.repeat(owner[mine], len(w)))
    points, owner = np.concatenate(points), np.concatenate(owners)
    if seen and geo.alphas:                           # see-through patches are not surfaces
        keep = geo.solid_at(owner, points)
        points, owner = points[keep], owner[keep]
    return points, owner


def inside_depths(dst, piece, points, labels):
    """(depth of each point inside the closed piece, 0 outside; the nearest triangle of each)."""
    solid = dst.solid(piece)
    if solid is not None:
        normals, offsets, tris, _ = solid
        depth = np.zeros(len(points))
        face = np.zeros(len(points), np.int32)
        for start in range(0, len(points), 4000):
            signed = points[start:start + 4000] @ normals.T - offsets
            top = signed.argmax(axis=1)
            most = signed[np.arange(len(top)), top]
            depth[start:start + 4000] = np.where(most < 0, -most, 0.0)
            face[start:start + 4000] = tris[top]
        return depth, face
    tree, own = dst.tree(piece), dst.piece_tris[piece]
    depth, face = np.zeros(len(points)), np.zeros(len(points), np.int32)
    far = []
    for i, p in enumerate(points):
        hit = tree.find_nearest(Vector(p))
        if hit[0] is not None and hit[3] > SEEN_DEPTH:
            far.append((hit[3], i, own[hit[2]]))
    found, tries = set(), 0
    for d, i, t in sorted(far, reverse=True):            # deepest first: one proof for each pair of parts is enough
        key = (labels[i], dst.tri_part[t])
        if key in found:
            continue
        if sc.inside(Vector(points[i]), {"tree": tree}):
            depth[i], face[i] = d, t
            found.add(key)
        tries += 1
        if tries > 600:
            break
    return depth, face


# ---------------------------------------------------------------- one frame

class Frame:
    def __init__(self, geos, groups):
        self.geos = geos
        self.groups = groups
        self.by_group = {}
        for g in geos:
            self.by_group.setdefault(g.group, []).append(g)
        self.necks = {name: neck(self.by_group[name]) for name, info in groups.items()
                      if info["kind"] in ("actor", "figure") and name in self.by_group}

    def boxes(self, group):
        """(low, high, [(geo, piece)]) of every seen piece of a group, bridges left out."""
        lows, highs, listed = [], [], []
        for g in self.by_group.get(group, []):
            if g.bridge:
                continue
            for p in np.nonzero(g.seen_piece)[0]:
                lows.append(g.low[p])
                highs.append(g.high[p])
                listed.append((g, int(p)))
        return np.array(lows).reshape(-1, 3), np.array(highs).reshape(-1, 3), listed

    def part_name(self, group, geo, tri, point) -> str:
        kind = self.groups[group]["kind"]
        if kind == "set":
            return geo.name
        if kind == "prop":
            return "prop"
        name = PARTS[geo.tri_part[tri]]
        zone = self.necks.get(group)
        if zone is not None and name in ("head", "torso"):
            base, up, height = zone
            away = point - base
            along = float(away @ up)
            if abs(along) <= NECK_BAND * height and np.linalg.norm(away - up * along) <= NECK_REACH * height:
                return "neck"
        return name


def nearest_part(body, worn) -> int:
    """The part of the body surface most of a worn thing's corners are nearest to (a sole sits on a foot box)."""
    tree, owner = triangles_tree([body])
    votes = {}
    for v in worn.world[::max(1, len(worn.world) // 80)]:
        hit = tree.find_nearest(Vector(v))
        if hit[0] is not None:
            part = int(body.tri_part[owner[hit[2]][1]])
            votes[part] = votes.get(part, 0) + 1
    return max(votes, key=votes.get) if votes else 0


def neck(geos):
    """(where head and torso join, the way up the neck, the head's height) from the body mesh."""
    body = next((g for g in geos if g.body), None)
    if body is None:
        return None
    head = body.world[body.vert_part == part_id("head")]
    torso = body.world[body.vert_part == part_id("torso")]
    if len(head) < 4 or len(torso) < 4:
        return None
    middle = head.mean(axis=0)
    up = middle - torso.mean(axis=0)
    up /= max(1e-9, np.linalg.norm(up))
    # the upright edge of the head box: its corners' spread along the neck
    along = (head - middle) @ up
    height = float(along.max() - along.min())
    height = min(height, diameter(head) / math.sqrt(3) * 1.05)
    return middle - up * height / 2, up, height


def measure_pair(frame, a, b, rows, number, not_run, only=None):
    """Worst depth between groups a and b for every pair of parts in this frame, added to rows."""
    la, ha, pa = frame.boxes(a)
    lb, hb, pb = frame.boxes(b)
    if not len(pa) or not len(pb):
        return
    worst, unmeasured = {}, []
    for start in range(0, len(pa), 256):
        meet = (np.all(la[start:start + 256, None, :] <= hb[None, :, :], axis=2)
                & np.all(lb[None, :, :] <= ha[start:start + 256, None, :], axis=2))
        for i, j in zip(*np.nonzero(meet)):
            one, two = pa[start + i], pb[j]
            if only and not only(one, two):
                continue
            if not one[0].closed[one[1]] and not two[0].closed[two[1]]:
                if one[0].tree(one[1]).overlap(two[0].tree(two[1])):
                    unmeasured.append((one[0].name, two[0].name))
                continue
            for src, dst, swap in ((one, two, False), (two, one, True)):
                sg, sp = src
                dg, dp = dst
                if not dg.closed[dp]:
                    continue
                points, owner = surface_points(sg, sg.piece_tris[sp], dg.low[dp], dg.high[dp])
                if not len(points):
                    continue
                depth, face = inside_depths(dg, dp, points, sg.tri_part[owner])
                keep = np.nonzero((depth > SEEN_DEPTH) & dg.visible[face])[0]
                if len(keep) and dg.alphas:                       # the nearest surface must be painted there
                    keep = keep[dg.solid_at(face[keep], dg.onto(face[keep], points[keep]))]
                if not len(keep):
                    continue
                keep = keep[np.argsort(-depth[keep], kind="stable")]
                # the deepest point for each pair of parts and neck zone (a neck contact is not hidden by a deeper one)
                key = ((sg.tri_part[owner[keep]].astype(np.int64) * 1000 + dg.tri_part[face[keep]]) * 4
                       + point_bands(frame, sg.group, dg.group, points[keep]))
                for k in keep[np.unique(key, return_index=True)[1]]:
                    mine = frame.part_name(sg.group, sg, owner[k], points[k])
                    theirs = frame.part_name(dg.group, dg, face[k], points[k])
                    left, right = ((dg, theirs), (sg, mine)) if swap else ((sg, mine), (dg, theirs))
                    if left[0].group != a:
                        left, right = right, left
                    key = (left[1], right[1])
                    # a point can be no deeper than half the thinnest side: there the real overlap may be larger
                    solid = dg.solid(dp)
                    capped = bool(solid is not None and depth[k] >= 0.97 * solid[3])
                    if (round(float(depth[k]), 3), capped) > (round(worst.get(key, (0,))[0], 3), worst.get(key, (0,))[-1]):
                        worst[key] = (float(depth[k]), left[0].name, right[0].name, points[k], capped)
    for (part_a, part_b), (depth, oa, ob, point, capped) in worst.items():
        rows.append({"frame": number, "a": a, "pa": part_a, "b": b, "pb": part_b, "depth_m": round(depth, 4), "oa": oa,
                     "ob": ob, "point": [round(float(v), 3) for v in point], "capped": capped})
    if unmeasured and not worst:
        one, two = unmeasured[0]
        not_run.add(f"depth between {a} and {b}: only open surfaces cross ({one} / {two})", number)


def point_bands(frame, a, b, points):
    """Which of the two groups' neck zones each point lies in, as bits."""
    code = np.zeros(len(points), np.int64)
    for bit, group in enumerate((a, b)):
        zone = frame.necks.get(group)
        if zone is not None:
            base, up, height = zone
            away = points - base
            along = away @ up
            reach = np.linalg.norm(away - along[:, None] * up, axis=1)
            code |= ((np.abs(along) <= NECK_BAND * height) & (reach <= NECK_REACH * height)).astype(np.int64) << bit
    return code


def measure_floors(frame, person, rows, number):
    """A slab is thin, so the depth measured into it stays near half its thickness however far a body goes through. For
    floor slabs the depth is therefore also taken straight down from the slab's top."""
    geos = [g for g in frame.by_group.get(person, []) if not g.bridge]
    for floor in frame.by_group.get("set", []):
        if "floor" not in floor.name.lower():
            continue
        low, high = floor.low.min(axis=0), floor.high.max(axis=0)
        size = high - low
        if size[2] > FLOOR_THICK or min(size[0], size[1]) < 4 * size[2]:
            continue
        top, above, under = high[2], False, {}
        for g in geos:
            used = np.unique(g.tris[g.visible])
            pts = g.world[used]
            over = np.all((pts[:, :2] >= low[:2]) & (pts[:, :2] <= high[:2]), axis=1)
            above = above or bool((over & (pts[:, 2] > top + SEEN_DEPTH)).any())
            for i in np.nonzero(over & (pts[:, 2] < top - SEEN_DEPTH) & (pts[:, 2] > top - FLOOR_REACH))[0]:
                part = int(g.vert_part[used[i]])
                if top - pts[i, 2] > under.get(part, (0.0,))[0]:
                    under[part] = (float(top - pts[i, 2]), g, int(used[i]), pts[i])
        if not above:
            continue
        for depth, g, vertex, point in under.values():
            tri = int(np.nonzero(np.any(g.tris == vertex, axis=1) & g.visible)[0][0])
            name = frame.part_name(person, g, tri, point)
            old = next((r for r in rows if r["frame"] == number and r["a"] == person and r["pa"] == name
                        and r["b"] == "set" and r["pb"] == floor.name), None)
            row = {"frame": number, "a": person, "pa": name, "b": "set", "pb": floor.name, "depth_m": round(depth, 4),
                   "oa": g.name, "ob": floor.name, "point": [round(float(v), 3) for v in point], "capped": False}
            if old is None:
                rows.append(row)
            elif depth > old["depth_m"]:
                old.update(row)


def measure_self(frame, group, rows, number, not_run):
    found = []

    def only(one, two):
        if not (one[0].body and two[0].body):
            return False
        a, b = (PARTS[g.tri_part[g.piece_tris[p][0]]] for g, p in (one, two))
        return cc.self_pair(a, b)

    measure_pair(frame, group, group, found, number, not_run, only)
    keys = {}
    for r in found:
        a, b = r["pa"], r["pb"]
        pa, pb = sorted((a, b), key=lambda p: (not p.startswith("hand"), not p.startswith("forearm"), p))
        if r["depth_m"] > keys.get((pa, pb), 0):
            keys[(pa, pb)] = r["depth_m"]
    rows += [{"frame": number, "group": group, "pa": a, "pb": b, "depth_m": d} for (a, b), d in keys.items()]


# ---------------------------------------------------------------- hands, joints, motion

def triangles_tree(geos, choose=None, seen=True):
    """One tree over the seen triangles of these objects, and (geo, triangle) of each."""
    verts, tris, owner = [], [], []
    base = 0
    for g in geos:
        mask = g.visible.copy() if seen else np.ones(len(g.tris), bool)
        if choose is not None:
            mask &= choose(g)
        listed = np.nonzero(mask)[0]
        if not len(listed):
            continue
        verts.append(g.world)
        tris.append(g.tris[listed] + base)
        owner += [(g, t) for t in listed]
        base += len(g.world)
    if not tris:
        return None, owner
    return BVHTree.FromPolygons(np.concatenate(verts).tolist(), np.concatenate(tris).tolist(), epsilon=0.0), owner


def part_points(body, name, spacing=0.02):
    tris = np.nonzero((body.tri_part == part_id(name)) & body.visible)[0]
    if not len(tris):
        return np.zeros((0, 3))
    verts = body.world[np.unique(body.tris[tris])]
    return surface_points(body, tris, verts.min(axis=0) - 0.001, verts.max(axis=0) + 0.001, spacing, 1500)[0]


def measure_hands(frame, group, other, pairs, rows, number, not_run):
    body = next((g for g in frame.by_group.get(group, []) if g.body), None)
    theirs = [g for g in frame.by_group.get(other, []) if not g.bridge]
    if body is None or not theirs:
        not_run.add(f"hands of {group} against {other}: no body mesh with parts", number)
        return
    tree, owner = triangles_tree(theirs)
    for side in ("L", "R"):
        name = f"hand.{side}"
        points = part_points(body, name)
        if not len(points) or tree is None:
            not_run.add(f"hand position of {group} {name}: no seen surface of it, or of {other}", number)
            continue
        best = None
        for p in points:
            hit = tree.find_nearest(Vector(p))
            if hit[0] is not None and (best is None or hit[3] < best[0]):
                best = (hit[3], owner[hit[2]], np.array(hit[0]))
        # and the other way: a corner of theirs against the middle of a face of the hand
        mine, _ = triangles_tree([body], lambda g: g.tri_part == part_id(name))
        low, high = points.min(axis=0) - best[0], points.max(axis=0) + best[0]
        for g in theirs:
            near = np.nonzero(np.all((g.world >= low) & (g.world <= high), axis=1))[0]
            for v in near[:1500]:
                hit = mine.find_nearest(Vector(g.world[v]))
                if hit[0] is not None and hit[3] < best[0]:
                    t = np.nonzero(np.any(g.tris == v, axis=1) & g.visible)[0]
                    if len(t):
                        best = (hit[3], (g, t[0]), g.world[v])
        gap, (g, t), where = best
        part = frame.part_name(other, g, t, where)
        depth, capped = 0.0, False
        for r in pairs:
            if r["frame"] != number:
                continue
            for me, them, mine_part, their_part in (("a", "b", "pa", "pb"), ("b", "a", "pb", "pa")):
                if r[me] == group and r[them] == other and r[mine_part] == name and r["depth_m"] > depth:
                    depth, part, capped = r["depth_m"], r[their_part], r.get("capped", False)
        rows.append({"frame": number, "group": group, "hand": name, "other": other, "part": part,
                     "gap_m": 0.0 if depth > 0 else round(float(gap), 4), "depth_m": round(float(depth), 4),
                     "capped": capped})


JOINED = [(f"hand.{s}", f"forearm.{s}") for s in "LR"] + [(f"forearm.{s}", f"upper_arm.{s}") for s in "LR"] \
    + [(f"upper_arm.{s}", "torso") for s in "LR"] + [("head", "torso")]


def gap_of_all(body, child, parent) -> float:
    """The same gap counting every layer, painted or see-through."""
    tree, _ = triangles_tree([body], lambda g: g.tri_part == part_id(parent), seen=False)
    tris = np.nonzero(body.tri_part == part_id(child))[0]
    verts = body.world[np.unique(body.tris[tris])]
    points = surface_points(body, tris, verts.min(axis=0) - 0.001, verts.max(axis=0) + 0.001, 0.01, 4000, seen=False)[0]
    return min(hit[3] for hit in (tree.find_nearest(Vector(p)) for p in points) if hit[0] is not None)


def measure_attach(frame, group, rows, number, not_run):
    body = next((g for g in frame.by_group.get(group, []) if g.body), None)
    if body is None:
        return
    for child, parent in JOINED:
        tree, _ = triangles_tree([body], lambda g: g.tri_part == part_id(parent))
        points = part_points(body, child)
        if tree is None or not len(points):
            not_run.add(f"join of {group} {child} to {parent}: no seen surface", number)
            continue
        gap = min(hit[3] for hit in (tree.find_nearest(Vector(p)) for p in points) if hit[0] is not None)
        if gap > 0.005:                                   # one part may pass into the other: then they are joined
            solids = [p for p in range(body.count) if body.closed[p]
                      and body.tri_part[body.piece_tris[p][0]] == part_id(parent)]
            for p in solids:
                if inside_depths(body, p, points, np.zeros(len(points)))[0].max() > SEEN_DEPTH:
                    gap = 0.0
                    break
        row = {"frame": number, "group": group, "child": child, "parent": parent, "gap_m": round(float(gap), 4)}
        if gap > cc.DETACH_M:
            row["gap_all_m"] = round(float(min(gap, gap_of_all(body, child, parent))), 4)
        rows.append(row)


def rotation_between(before, after):
    """(turn in degrees, axis, share of the size left over) of the best rigid fit from one set of corners to the next."""
    a, b = before - before.mean(axis=0), after - after.mean(axis=0)
    u, _, vt = np.linalg.svd(a.T @ b)
    flip = np.sign(np.linalg.det(vt.T @ u.T)) or 1.0
    turn = vt.T @ np.diag([1.0, 1.0, flip]) @ u.T
    degrees = math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(turn) - 1) / 2))))
    axis = np.array([turn[2, 1] - turn[1, 2], turn[0, 2] - turn[2, 0], turn[1, 0] - turn[0, 1]])
    axis /= max(1e-12, np.linalg.norm(axis))
    left = math.sqrt(float(np.mean(np.sum((a @ turn.T - b) ** 2, axis=1))))
    return degrees, axis, left / max(1e-6, 2 * float(np.max(np.linalg.norm(a, axis=1))))


MOVING = (("head", "head"), ("hand.L", "hand.L"), ("hand.R", "hand.R"), ("body", "torso"))


def main_piece(body, part):
    """The corners that mark where a part is: those of its largest piece (the part's main box)."""
    mine = np.nonzero(body.vert_part == part_id(part))[0]
    if len(mine) < 3:
        return None
    pieces = body.piece_of_vert[mine]
    sizes = {p: float(np.linalg.norm(body.high[p] - body.low[p])) for p in np.unique(pieces)}
    # the choice is made once (first frame), so the point never hops between layers
    chosen = body.main.setdefault(part, max(sizes, key=sizes.get))
    return mine[pieces == chosen]


def measure_motion(frame, scene, group, motion, number, index, memory, not_run):
    body = next((g for g in frame.by_group.get(group, []) if g.body), None)
    entry = motion.setdefault(group, {"points": {}, "turns": {}, "deform": {}, "screen": {}})
    for name, part in MOVING:
        mine = None if body is None else main_piece(body, part)
        if mine is None or len(mine) < 3:
            not_run.add(f"motion of {group} {name}: no body mesh with that part")
            continue
        verts = body.world[mine]
        centre = verts.mean(axis=0)
        points = entry["points"].setdefault(name, [])
        points.extend([None] * (index - len(points)))
        points.append([round(float(v), 5) for v in centre])
        screen = entry["screen"].setdefault(name, [])
        screen.extend([None] * (index - len(screen)))
        seen = world_to_camera_view(scene, scene.camera, Vector(centre)) if scene.camera else None
        screen.append([round(seen.x * scene.render.resolution_x, 1), round(seen.y * scene.render.resolution_y, 1)]
                      if seen is not None and seen.z > 0 else None)
        if name == "body":
            continue
        last = memory.get((group, name))
        rigid = float(np.mean(body.vert_weight[mine] > 0.99)) > 0.95
        if last is not None and last[0] == number - 1 and len(last[1]) == len(verts):
            degrees, axis, _ = rotation_between(last[1], verts)
            entry["turns"].setdefault(name, []).append({"frame": number, "deg": round(degrees, 2),
                                                        "axis": [round(float(v), 3) for v in axis]})
        if rigid:
            first = memory.setdefault((group, name, "first"), verts)
            shares = entry["deform"].setdefault(name, [])
            shares.extend([None] * (index - len(shares)))
            shares.append(round(rotation_between(first, verts)[2], 4) if len(first) == len(verts) else None)
        else:
            not_run.add(f"shape check of {group} {name}: its skin bends (weights shared between bones)")
        memory[(group, name)] = (number, verts)


# ---------------------------------------------------------------- flicker and sight

def overlap_2d(p, q):
    """The common part of two flat triangles given in the same plane axes: (area, its outline)."""
    def area_of(poly):
        return 0.5 * sum(poly[i - 1][0] * poly[i][1] - poly[i][0] * poly[i - 1][1] for i in range(len(poly)))

    if area_of(q) < 0:
        q = q[::-1]
    poly = list(p)
    for i in range(len(q)):
        (x0, y0), (x1, y1) = q[i - 1], q[i]
        side = [(x1 - x0) * (y - y0) - (y1 - y0) * (x - x0) for x, y in poly]
        out = []
        for k, point in enumerate(poly):
            a, b = side[k - 1], side[k]
            if (a >= 0) != (b >= 0):
                t = a / (a - b)
                prev = poly[k - 1]
                out.append((prev[0] + (point[0] - prev[0]) * t, prev[1] + (point[1] - prev[1]) * t))
            if b >= 0:
                out.append(point)
        poly = out
        if len(poly) < 3:
            return 0.0, []
    return abs(area_of(poly)), poly


def coplanar(one, two):
    """(area in m2, [(area, middle, normal)], mean distance between the planes in m) where two objects have faces
    in one plane facing the same way."""
    low = np.maximum(one.low.min(axis=0), two.low.min(axis=0)) - PLANE_M
    high = np.minimum(one.high.max(axis=0), two.high.max(axis=0)) + PLANE_M
    if np.any(low > high):
        return 0.0, [], 0.0
    chosen = []
    for g in (one, two):
        mask = g.visible & (g.area > 1e-8) & np.all((g.tri_low <= high) & (g.tri_high >= low), axis=1)
        chosen.append(np.nonzero(mask)[0])
    ia, ib = chosen
    if not len(ia) or not len(ib):
        return 0.0, [], 0.0
    total, patches, tried, apart = 0.0, [], 0, 0.0
    for start in range(0, len(ia), 300):
        mine = ia[start:start + 300]
        for x, y in zip(*np.nonzero(one.normal[mine] @ two.normal[ib].T > SAME_WAY)):
            a, b = mine[x], ib[y]
            if np.any(one.tri_low[a] > two.tri_high[b] + PLANE_M) or np.any(two.tri_low[b] > one.tri_high[a] + PLANE_M):
                continue
            n = one.normal[a]
            origin = one.world[one.tris[a, 0]]
            other = two.world[two.tris[b]] - origin
            if np.abs(other @ n).max() > PLANE_M:
                continue
            if one.tri_plain[a] and one.tri_plain[a] == two.tri_plain[b]:       # same flat colour: nothing can flicker
                continue
            tried += 1
            if tried > 20000:
                return total, sorted(patches, key=lambda p: -p[0])[:40], apart / max(total, 1e-12)
            u = one.world[one.tris[a, 1]] - origin
            u /= max(1e-12, np.linalg.norm(u))
            v = np.cross(n, u)
            flat = np.stack([u, v], axis=1)
            area, outline = overlap_2d([tuple(r) for r in (one.world[one.tris[a]] - origin) @ flat],
                                       [tuple(r) for r in other @ flat])
            if area <= 1e-6:
                continue
            corners = np.array(outline)
            middle = corners.mean(axis=0)
            if one.alphas or two.alphas:                      # keep the share painted on both surfaces
                spots = np.concatenate([[middle], middle + (corners - middle) * 0.75])
                spots = origin + spots[:, :1] * u + spots[:, 1:] * v
                painted = (one.solid_at(np.full(len(spots), a), spots) & two.solid_at(np.full(len(spots), b), spots))
                if not painted.any():
                    continue
                area *= float(painted.mean())
                at = spots[painted][0]
            else:
                at = origin + u * middle[0] + v * middle[1]
            total += area
            apart += area * float(np.abs(other @ n).mean())
            patches.append((area, at, n))
    return total, sorted(patches, key=lambda p: -p[0])[:40], apart / max(total, 1e-12)


class View:
    """What the take's camera sees in this frame."""

    def __init__(self, scene, geos):
        self.scene, self.camera = scene, scene.camera
        self.eye = np.array(self.camera.matrix_world.translation)
        self.tree, self.owner = triangles_tree(geos)

    def framed(self, point):
        seen = world_to_camera_view(self.scene, self.camera, Vector(point))
        return seen.z > self.camera.data.clip_start and 0 <= seen.x <= 1 and 0 <= seen.y <= 1

    def hits(self, point, most=300):
        """The surfaces between the camera and a point, nearest first: (distance short of the point, geo)."""
        start = Vector(self.eye)
        way = Vector(point) - start
        total = way.length
        way.normalize()
        travelled = 0.0
        for _ in range(most):
            hit = self.tree.ray_cast(start + way * travelled, way, total - travelled)
            if hit[0] is None:
                return
            at = (hit[0] - start).length
            geo, tri = self.owner[hit[2]]
            if not geo.alphas or geo.solid_at(np.array([tri]), np.array([hit[0]]))[0]:
                yield total - at, geo
            travelled = at + 4e-4
            if travelled >= total:
                return


SEEN_SLACK_M = 0.03     # a thin layer in front (clothes on skin) does not hide an overlap
SEEN_REACH = 3.0        # the surface the camera sees may lie this many depths in front of the overlap (a grazing view)


def overlap_seen(view, row) -> tuple:
    """(seen, why). Does the take camera see this overlap? It must be in frame, nothing else may stand in front, and the
    surface of one of the two touching objects must lie no deeper in front of it than the overlap itself (else it is
    inside). why: out of frame, behind <object>, inside (too deep behind the surface), or clear."""
    if not view.framed(row["point"]):
        return False, "out of frame"
    ours = {row["oa"], row["ob"]}
    reach = row["depth_m"] * SEEN_REACH + SEEN_SLACK_M
    for short, geo in view.hits(Vector(row["point"])):
        if geo.name in ours:
            return (True, "clear") if short <= reach else (False, "inside")
        if short > SEEN_SLACK_M:
            return False, f"behind {geo.name}"
    return True, "clear"


def sample_surface(geos, count, rng):
    pool = [(g, np.nonzero(g.visible)[0]) for g in geos]
    pool = [(g, t) for g, t in pool if len(t)]
    if not pool:
        return []
    weights = np.concatenate([g.area[t] for g, t in pool])
    if weights.sum() <= 0:
        return []
    which = [(g, i) for g, t in pool for i in t]
    out = []
    for k in rng.choice(len(which), size=count, p=weights / weights.sum()):
        g, t = which[k]
        u, v = math.sqrt(rng.random()), rng.random()
        a, b, c = g.world[g.tris[t]]
        out.append(a * (1 - u) + b * (u * (1 - v)) + c * (u * v))
    return out


def measure_face(frame, view, group, geos, not_run, number):
    face = [g for g in geos if any(name in g.name for name in FACE_PARTS)]
    body = next((g for g in geos if g.body), None)
    if not face or body is None:
        not_run.add(f"face of {group}: no face parts ({', '.join(FACE_PARTS)}) or no body mesh")
        return None
    points = np.concatenate([g.world for g in face])
    centre = points.mean(axis=0)
    head = np.nonzero((body.tri_part == part_id("head")) & body.visible)[0]
    if not len(head):
        not_run.add(f"face of {group}: no head surface")
        return None
    corners = body.world[body.tris[head]]
    middle = corners.reshape(-1, 3).mean(axis=0)
    tree, owner = triangles_tree([body], lambda g: g.tri_part == part_id("head"))
    away = centre - middle
    hit = tree.ray_cast(Vector(middle + away * 20), Vector(-away).normalized())     # the head surface the face sits on
    if hit[0] is None:
        not_run.add(f"face of {group}: its front was not found")
        return None
    g, t = owner[hit[2]]
    normal = g.normal[t] if g.normal[t] @ away > 0 else -g.normal[t]
    to_eye = view.eye - centre
    turned = math.degrees(math.acos(max(-1.0, min(1.0, float(normal @ to_eye) / np.linalg.norm(to_eye)))))
    picked = points[np.linspace(0, len(points) - 1, min(150, len(points))).astype(int)]
    seen, framed, behind = 0, 0, {}
    for p in picked:
        q = p + normal * 0.004
        if not view.framed(q):
            continue
        framed += 1
        if turned >= 90:
            continue
        # only the person's own skin right on the point, or own face parts (lids, brows), may lie in front of it
        wall = next((other for short, other in view.hits(q)
                     if not (other.group == group and (short <= 0.008 or ("BFS_" in other.name and short <= 0.05)))), None)
        if wall is None:
            seen += 1
        else:
            key = wall.name if wall.group in ("set", group) else wall.group
            behind[key] = behind.get(key, 0) + 1
    return {"turned_deg": round(turned, 1), "seen": round(seen / len(picked), 3),
            "in_frame": round(framed / len(picked), 3), "behind": max(behind, key=behind.get) if behind else None}


def measure_visibility(frame, view, groups, rows, number, not_run, rng):
    for name, info in groups.items():
        if info["kind"] == "set" or name not in frame.by_group:
            continue
        geos = frame.by_group[name]
        points = sample_surface(geos, 300, rng)
        if not points:
            not_run.add(f"sight of {name}: no surface to sample", number)
            continue
        framed = [p for p in points if view.framed(p)]
        seen, blockers = 0, {}
        for p in framed:
            wall = next((g for short, g in view.hits(p) if g.group != name and short > 0.004), None)
            if wall is None:
                seen += 1
            else:
                key = wall.name if wall.group == "set" else wall.group
                blockers[key] = blockers.get(key, 0) + 1
        row = {"frame": number, "group": name, "in_frame": round(len(framed) / len(points), 3),
               "seen": round(seen / len(framed), 3) if framed else None, "blockers": blockers}
        if info["kind"] in ("actor", "figure"):
            row["face"] = measure_face(frame, view, name, geos, not_run, number)
        rows.append(row)


# ---------------------------------------------------------------- textures and sizes

BLANK = {}


def is_blank(image) -> bool:
    """Nothing but zeros in every channel."""
    if image.name not in BLANK:
        w, h = image.size
        blank = False
        if w and h:
            pixels = np.empty(w * h * image.channels, np.float32)
            try:
                image.pixels.foreach_get(pixels)
                blank = float(np.abs(pixels).max()) <= 0.0
            except RuntimeError:
                blank = False
        BLANK[image.name] = blank
    return BLANK[image.name]


def texture_facts(ob, deps):
    shaped = ob.evaluated_get(deps)
    mesh = shaped.to_mesh()
    try:
        slots = [s.material for s in shaped.material_slots]
        indexes = [p.material_index for p in mesh.polygons]
        bare = sum(1 for i in indexes if not slots or slots[min(i, len(slots) - 1)] is None)
        entry = {"object": ob.name, "uv_layers": len(mesh.uv_layers), "faces": len(indexes), "faces_no_material": bare,
                 "images": []}
        for i in sorted(set(indexes)):
            material = slots[min(i, len(slots) - 1)] if slots else None
            if material is None or not material.use_nodes or material.node_tree is None:
                continue
            for node in image_nodes(material.node_tree):
                image = node.image
                fact = {"material": material.name, "linked": any(o.is_linked for o in node.outputs),
                        "image": image.name if image else None, "interpolation": node.interpolation,
                        "needs_uv": uses_uv(node.inputs.get("Vector"))}
                if image:
                    path = bpy.path.abspath(image.filepath, library=image.library) if image.filepath else ""
                    gone = (image.source in ("FILE", "SEQUENCE", "MOVIE") and not image.packed_file
                            and not (path and Path(path).is_file()))
                    w, h = image.size
                    empty = not gone and is_blank(image)
                    if not gone and not empty and see_through_image(material) == image:
                        alpha = alpha_of(image)
                        empty = alpha is not None and float(alpha.max()) <= 0.0
                    where = (path or "").replace("\\", "/").lower()
                    fact.update(w=w, h=h, missing=gone, empty=bool(empty),
                                library_skin="/textures/skins/" in where or image.name.lower().startswith(("skin-", "hair_")))
                entry["images"].append(fact)
        return entry
    finally:
        shaped.to_mesh_clear()


def uses_uv(socket, depth=0) -> bool:
    """Does this image look its picture up by the mesh's UVs?"""
    if socket is None or not socket.is_linked:
        return True
    link = socket.links[0]
    node = link.from_node
    if node.type == "UVMAP":
        return True
    if node.type == "TEX_COORD":
        return link.from_socket.name == "UV"
    if depth < 6 and node.type in ("MAPPING", "REROUTE", "VECT_MATH"):
        return uses_uv(node.inputs[0], depth + 1)
    return False


def diameter(points) -> float:
    """The longest distance between two of these points: the same however the thing is turned."""
    ways = [Vector((x, y, z)).normalized() for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1)
            if (x, y, z) != (0, 0, 0)]
    rng = random.Random(3)
    ways += [Vector((rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0, 1))).normalized() for _ in range(100)]
    projected = points @ np.array([tuple(w) for w in ways]).T
    far = np.unique(np.concatenate([projected.argmax(axis=0), projected.argmin(axis=0)]))
    chosen = points[far]
    return float(max(np.linalg.norm(chosen - p, axis=1).max() for p in chosen))


def measure_sizes(scene, frame, groups, not_run):
    rows = []
    for name, info in groups.items():
        geos = frame.by_group.get(name, [])
        if not geos or info["kind"] == "set":
            continue
        if info["kind"] == "prop":
            for g in geos:
                rows.append({"type": "prop", "group": name, "name": name, "length_m": round(diameter(g.world), 4)})
            continue
        body = next((g for g in geos if g.body), None)
        if body is None:
            not_run.add(f"size of {name}: no body mesh")
            continue
        head = body.world[body.vert_part == part_id("head")]
        row = {"type": info["kind"], "group": name, "mesh": body.name, "rig": info.get("rig"),
               "head_m": round(diameter(head), 4) if len(head) >= 4 else None}
        if info["kind"] == "actor":
            arm = scene.objects[info["armature"]]
            shown = arm.data.pose_position
            arm.data.pose_position = "REST"
            bpy.context.view_layer.update()
            deps = bpy.context.evaluated_depsgraph_get()
            shaped = scene.objects[body.name].evaluated_get(deps)
            mesh = shaped.to_mesh()
            heights = [(shaped.matrix_world @ v.co).z for v in mesh.vertices]
            shaped.to_mesh_clear()
            row["height_m"] = round(max(heights) - min(heights), 4)
            arm.data.pose_position = shown
            bpy.context.view_layer.update()
        rows.append(row)
    return rows


# ---------------------------------------------------------------- the whole scene

def main():
    opts = parse_args()
    report_path = Path(opts["report"])
    saveguard.check_write_path(report_path)
    spec = takes.load(opts["take"]) if opts["take"] else None
    bpy.ops.wm.open_mainfile(filepath=opts["blend"], load_ui=False)
    scene = bpy.context.scene
    every = list(range(scene.frame_start, scene.frame_end + 1))
    chosen = [int(v) for v in opts["frames"].split(",")] if opts["frames"] else every
    outside = [f for f in chosen if f not in every]
    if outside:
        raise SystemExit(f"frames {outside} are not in the scene ({scene.frame_start} to {scene.frame_end})")
    not_run = NotRun()
    assigned, groups, actors = grouping(scene, opts, spec)
    cuts = takes.cuts(spec) if spec else []
    if not spec:
        not_run.add("camera cuts: no take given, so a cut would read as a jump in motion")

    scene.frame_set(every[0])
    pair = None
    figures = [n for n, g in groups.items() if g["kind"] == "figure"]
    if opts["pair"]:
        pair = [s.strip() for s in opts["pair"].split(",")]
        if len(pair) != 2 or any(p not in groups for p in pair):
            raise SystemExit(f"--pair names two of: {', '.join(sorted(groups))}")
    elif actors and ("held" in figures or len(actors) > 1):
        pair = [actors[0], "held" if "held" in figures else actors[1]]

    geos, textures, sizes = {}, {}, []
    pairs, own, hands, attach, visibility = [], [], [], [], []
    motion, memory, overlays, cache = {}, {}, [], {}
    prop_away = {n: None for n, g in groups.items() if g["kind"] == "prop"}
    rng = np.random.default_rng(5)
    for index, number in enumerate(every):
        scene.frame_set(number)
        deps = bpy.context.evaluated_depsgraph_get()
        shown = []
        for ob in rendered_objects(scene):
            group = assigned.get(ob.name)
            if group is None:
                continue
            if ob.type != "MESH":
                not_run.add(f"{ob.type.lower()} object {ob.name} ({group}): only meshes are measured")
                continue
            geo = geos.get(ob.name) or Geo(ob, group, groups[group]["kind"])
            if not geo.update(ob, deps):
                continue
            geos[ob.name] = geo
            shown.append(geo)
            if ob.name not in textures:
                textures[ob.name] = {**texture_facts(ob, deps), "group": group}
        # each person's body mesh (most parts), and a part for the meshes that follow no bone
        for name, info in groups.items():
            if info["kind"] not in ("actor", "figure"):
                continue
            mine = [g for g in shown if g.group == name]
            candidates = [g for g in mine if g.grouped and not g.bridge]
            body = max(candidates, key=lambda g: len(set(g.vert_part.tolist())), default=None)
            if body is not None and len(set(body.vert_part.tolist())) < 4:
                body = None
            for g in mine:
                g.body = g is body
            if body is None:
                if index == 0:
                    not_run.add(f"parts of {name}: no mesh with body vertex groups; hands, motion and neck are not judged")
                continue
            # a part with no seen surface would drop out of every depth test without a word
            for part in set(body.tri_part.tolist()) - set(body.tri_part[body.visible].tolist()):
                not_run.add(f"{name} {PARTS[part]}: its body mesh has no seen surface there, so its clipping, hands and "
                            "sight are not judged", number)
            for g in mine:
                if g.grouped or getattr(g, "named", False):
                    continue
                ob = scene.objects[g.name]
                if "HAIR" in g.name.upper():
                    found = part_id("hair")
                elif ob.parent_type == "BONE" and ob.parent_bone:
                    found = part_id(cc.part_of(ob.parent_bone))
                else:                               # a worn thing belongs to the part it sits on
                    found = nearest_part(body, g)
                g.tri_part[:] = found
                g.vert_part[:] = found
                g.named = True
        frame = Frame(shown, groups)
        people = [n for n, g in groups.items() if g["kind"] in ("actor", "figure") and n in frame.by_group]
        for name in prop_away:
            mine = [g for g in frame.by_group.get(name, [])]
            others = [g for n in people for g in frame.by_group[n]]
            if mine and others:
                a = np.concatenate([g.world for g in mine]).mean(axis=0)
                away = min(float(np.linalg.norm(g.world - a, axis=1).min()) for g in others)
                prop_away[name] = away if prop_away[name] is None else min(prop_away[name], away)
        if index == 0:
            sizes = measure_sizes(scene, frame, groups, not_run)
        if pair and all(p in frame.by_group for p in pair):
            measure_pair(frame, pair[0], pair[1], pairs, number, not_run)
            measure_hands(frame, pair[0], pair[1], pairs, hands, number, not_run)
            measure_hands(frame, pair[1], pair[0], pairs, hands, number, not_run)
        for name in people:
            measure_self(frame, name, own, number, not_run)
            measure_attach(frame, name, attach, number, not_run)
            measure_motion(frame, scene, name, motion, number, index, memory, not_run)
        if number not in chosen:
            continue
        names = sorted(frame.by_group, key=lambda n: ({"actor": 0, "figure": 1, "prop": 2, "set": 3}[groups[n]["kind"]], n))
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                if pair and {a, b} == set(pair):
                    continue
                measure_pair(frame, a, b, pairs, number, not_run)
        for name in people:
            measure_floors(frame, name, pairs, number)
        if scene.camera is None:
            not_run.add("flicker in view and visibility: the scene has no camera")
            view = None
        else:
            view = View(scene, shown)
            measure_visibility(frame, view, groups, visibility, number, not_run, rng)
            for row in pairs:
                if row["frame"] == number and "seen" not in row:
                    row["seen"], row["seen_why"] = overlap_seen(view, row)
                    row["seen"] = bool(row["seen"])
        surfaces = [g for g in shown if not g.bridge]
        boxes = np.array([[g.low.min(axis=0), g.high.max(axis=0)] for g in surfaces])
        for i, one in enumerate(surfaces):
            meet = (np.all(boxes[i + 1:, 0] <= boxes[i, 1] + PLANE_M, axis=1)
                    & np.all(boxes[i + 1:, 1] >= boxes[i, 0] - PLANE_M, axis=1))
            for j in np.nonzero(meet)[0]:
                two = surfaces[i + 1 + j]
                key = (one.name, one.version, two.name, two.version)
                if key not in cache:
                    cache[key] = coplanar(one, two)
                total, patches, apart = cache[key]
                if total * 1e4 < cc.OVERLAY_MIN_CM2:
                    continue
                seen_at = None
                for _, middle, normal in patches:
                    if view is None or normal @ (view.eye - middle) <= 0 or not view.framed(middle):
                        continue
                    if all(short <= 0.0015 for short, _ in view.hits(middle + normal * 1e-4)):
                        seen_at = middle
                        break
                where = seen_at if seen_at is not None else patches[0][1]
                overlays.append({"frame": number, "a": one.name, "b": two.name, "area_cm2": round(total * 1e4, 2),
                                 "visible": seen_at is not None, "point": [round(float(v), 4) for v in where],
                                 "apart_mm": round(apart * 1000, 3),
                                 "one_person": one.group == two.group and one.kind in ("actor", "figure")})
    length = len(every)
    for entry in motion.values():
        for key in ("points", "deform", "screen"):
            for values in entry[key].values():
                values.extend([None] * (length - len(values)))
    result = {"schema": cc.SCHEMA, "scene": opts["blend"], "take": opts["take"], "frames": chosen, "all_frames": every,
              "fps": scene.render.fps / scene.render.fps_base, "cuts": cuts, "pair": pair,
              "groups": {n: {**g, "objects": sum(1 for v in assigned.values() if v == n)} for n, g in groups.items()},
              "pairs": pairs, "self": own, "hands": hands, "attach": attach, "motion": motion, "overlays": overlays,
              "textures": list(textures.values()), "sizes": sizes, "visibility": visibility,
              "prop_distance_m": {n: (None if v is None else round(v, 2)) for n, v in prop_away.items()},
              "not_run_measured": not_run.lines(), "notes_measured": []}
    saveguard.prepare_write(report_path).write_text(json.dumps(result), encoding="utf-8")
    print("BFS_CLIP_OK", json.dumps({"report": str(report_path), "pairs": len(pairs), "frames": len(every)}))


if __name__ == "__main__":
    main()
