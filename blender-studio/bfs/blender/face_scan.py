"""Find a character's eyes and mouth and write its face map, headless. Reads only; the character is never saved.

blender -b --factory-startup --python face_scan.py -- --blend <character.blend> --out <projects\\...\\face.json>
        [--picture <renders\\_checks\\...png>] [--hand <hand.json>] [--samples 96] [--head <bone>]

How it looks: on the rest pose it casts one ray per sample straight at the front of the head (the box of the 'head'
vertex group) and takes the colour of whatever it hits first, reading the character's own image textures at that
point and passing through see-through texels, so a hair or hat layer counts exactly where it is opaque. A rig with
eye_L and eye_R vertex groups (the face rig) gives the eyes from those groups instead. bfs\\facemap.py finds the eyes
and mouth in that picture. --hand replaces any of them (see bfs.facemap.apply_hand) and says so in the file.

The map also says whether the character's blink and mouth_open shape keys act where its eyes and mouth really are
(shape_keys_aligned); apply_mood leaves a misplaced shape key alone.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Vector  # noqa: E402
from mathutils.geometry import barycentric_transform  # noqa: E402

from bfs import facemap, models, paths, saveguard  # noqa: E402

ADDED = "BFS_"           # brows, lids and glow objects this studio adds are not part of the face


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "out": None, "picture": None, "hand": None, "samples": "96", "head": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not opts["blend"] or not opts["out"]:
        raise SystemExit("--blend and --out are required")
    return opts


def group_points(ob, name):
    group = ob.vertex_groups.get(name)
    if group is None:
        return []
    return [ob.matrix_world @ v.co for v in ob.data.vertices
            if any(g.group == group.index and g.weight > 0.5 for g in v.groups)]


def character_meshes(arm):
    return [o for o in bpy.data.objects
            if o.type == "MESH" and o.find_armature() == arm and not o.name.startswith(ADDED)]


def linear_to_srgb(v):
    return 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055


class Surface:
    """Colour of a mesh at a ray hit, from the material's image or flat colour."""

    def __init__(self, ob):
        self.ob = ob
        dg = bpy.context.evaluated_depsgraph_get()
        self.ev = ob.evaluated_get(dg)
        self.mesh = self.ev.data
        self.images = {}

    def image_of(self, material):
        if material is None or material.node_tree is None:
            return None, (0.8, 0.8, 0.8)
        bsdf = next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        sockets = [bsdf.inputs["Base Color"]] if bsdf else []
        sockets += [n.inputs[0] for n in material.node_tree.nodes if n.type == "EMISSION"]
        for socket in sockets:
            seen, stack = set(), [link.from_node for link in socket.links]
            while stack:                     # walk back from the colour input to the first image
                node = stack.pop()
                if node in seen:
                    continue
                seen.add(node)
                if node.type == "TEX_IMAGE" and node.image:
                    return node.image, None
                stack += [link.from_node for s in node.inputs for link in s.links]
        colour = tuple(sockets[0].default_value[:3]) if sockets else tuple(material.diffuse_color[:3])
        return None, tuple(linear_to_srgb(c) for c in colour)

    def pixels(self, image):
        if image.name not in self.images:
            w, h = image.size
            data = np.empty(w * h * 4, dtype=np.float32)
            image.pixels.foreach_get(data)
            self.images[image.name] = data.reshape(h, w, 4)
        return self.images[image.name]

    def colour(self, face_index, point):
        """(r, g, b, alpha) at a point on a polygon, both in the mesh's own space."""
        poly = self.mesh.polygons[face_index]
        slots = self.ev.material_slots
        material = slots[poly.material_index].material if poly.material_index < len(slots) else None
        image, flat = self.image_of(material)
        if image is None:
            return (*flat, 1.0)
        uv_layer = self.mesh.uv_layers.active
        if uv_layer is None:
            return (0.8, 0.8, 0.8, 1.0)
        loops = list(poly.loop_indices)
        verts = [self.mesh.vertices[self.mesh.loops[i].vertex_index].co for i in loops]
        uvs = [Vector((*uv_layer.data[i].uv, 0.0)) for i in loops]
        best = None
        for k in range(1, len(loops) - 1):            # the triangle fan that holds the point
            a, b, c = verts[0], verts[k], verts[k + 1]
            mapped = barycentric_transform(point, a, b, c, uvs[0], uvs[k], uvs[k + 1])
            outside = _outside(point, a, b, c)
            if best is None or outside < best[0]:
                best = (outside, mapped)
        uv = best[1]
        data = self.pixels(image)
        h, w = data.shape[:2]
        x, y = int((uv.x % 1.0) * w) % w, int((uv.y % 1.0) * h) % h
        return tuple(float(v) for v in data[y, x])


def _outside(p, a, b, c) -> float:
    """How far a point of the triangle's plane lies outside it (0 inside), from barycentric weights."""
    v0, v1, v2 = b - a, c - a, p - a
    d00, d01, d11, d20, d21 = v0.dot(v0), v0.dot(v1), v1.dot(v1), v2.dot(v0), v2.dot(v1)
    den = d00 * d11 - d01 * d01
    if abs(den) < 1e-12:
        return float("inf")
    v = (d11 * d20 - d01 * d21) / den
    w = (d00 * d21 - d01 * d20) / den
    return max(0.0, -v) + max(0.0, -w) + max(0.0, v + w - 1.0)


def look(surfaces, start, direction):
    """The first opaque thing seen from `start` along `direction` (world space), passing through see-through texels:
    (colour, hit point, mesh object, polygon index) or None."""
    direction = Vector(direction).normalized()
    hits = []
    for s in surfaces:
        inv = s.ob.matrix_world.inverted()
        local = (inv.to_3x3() @ direction).normalized()
        origin = Vector(start)
        for _ in range(8):                             # walk through see-through layers
            hit, location, _, index = s.ev.ray_cast(inv @ origin, local)
            if not hit:
                break
            world = s.ob.matrix_world @ location
            colour = s.colour(index, location)
            if colour[3] >= 0.5:
                hits.append(((world - Vector(start)).dot(direction), colour[:3], world, s.ob, index))
                break
            origin = world + direction * 1e-4
    if not hits:
        return None
    _, colour, point, ob, index = min(hits, key=lambda h: h[0])
    return colour, point, ob, index


def see(surfaces, x, z):
    """(colour, y) of the first opaque thing seen from the front at (x, z), or (None, None)."""
    got = look(surfaces, (x, -5.0, z), (0.0, 1.0, 0.0))
    return (None, None) if got is None else (got[0], got[1].y)


def rig_eyes(meshes, head_box):
    """Eyes from the face rig's vertex groups as picture boxes, or None."""
    (x0, _, z0), (x1, _, z1) = head_box
    eyes = {}
    for side in ("L", "R"):
        pts = [p for m in meshes for p in group_points(m, f"eye_{side}")]
        if not pts:
            return None
        box = [(min(p.x for p in pts) - x0) / (x1 - x0), (z1 - max(p.z for p in pts)) / (z1 - z0),
               (max(p.x for p in pts) - x0) / (x1 - x0), (z1 - min(p.z for p in pts)) / (z1 - z0)]
        box = [round(max(0.0, min(1.0, v)), 4) for v in box]
        eyes[side] = {"box": box, "iris_box": box, "iris_colour": [0.1, 0.07, 0.06]}
    return eyes


def shape_alignment(meshes, result, head_box):
    """{shape key: True when the vertices it moves lie where the scanned eyes or mouth are}."""
    out = {}
    eyes = result.get("eyes")
    if not eyes:
        return out
    boxes = [facemap.to_world(e["box"], head_box) for e in eyes.values()]
    eye_low = min(b["z"] - b["height"] / 2 for b in boxes)
    eye_high = max(b["z"] + b["height"] / 2 for b in boxes)
    for name in ("blink", "mouth_open"):
        moved = []
        for m in meshes:
            keys = m.data.shape_keys
            if keys and name in keys.key_blocks:
                basis, block = keys.reference_key, keys.key_blocks[name]
                moved += [m.matrix_world @ basis.data[i].co for i in range(len(m.data.vertices))
                          if (block.data[i].co - basis.data[i].co).length > 1e-5]
        if not moved:
            continue
        low, high = min(p.z for p in moved), max(p.z for p in moved)
        if name == "blink":
            overlap = min(high, eye_high) - max(low, eye_low)
            out[name] = overlap > 0.5 * (eye_high - eye_low)
        else:
            out[name] = high < eye_low - 0.005
    return out


def main():
    opts = parse_args()
    out = Path(opts["out"])
    if out.suffix.lower() != ".json":
        raise SystemExit("--out must be a .json")
    saveguard.check_write_path(out)
    picture_path = Path(opts["picture"]) if opts["picture"] else None
    if picture_path:
        root = (paths.repo_root() / "renders" / "_checks").resolve()
        if root not in picture_path.resolve().parents or picture_path.exists():
            raise SystemExit("--picture is a new .png under renders\\_checks")
    hand = json.loads(Path(opts["hand"]).read_text(encoding="utf-8")) if opts["hand"] else None
    samples = int(opts["samples"])
    if not 24 <= samples <= 512:
        raise SystemExit("--samples is 24 to 512")

    bpy.ops.wm.open_mainfile(filepath=models.resolve(str(opts["blend"]), "plain"))
    arm, head_bone = None, None
    for ob in bpy.data.objects:
        if ob.type == "ARMATURE":
            names = [b.name for b in ob.data.bones]
            own = ob.data.get("bfs_head_bone") or ob.get("bfs_head_bone")      # a rig that says which bone moves the head
            wanted = opts["head"] or (own if own in names else None)
            found = wanted if wanted in names else (None if wanted else facemap.find_head(names))
            if found:
                arm, head_bone = ob, found
                break
    if arm is None:
        raise SystemExit("no armature with a head bone (name it with --head <bone>)")
    arm.data.pose_position = "REST"
    meshes = character_meshes(arm)
    for m in meshes:
        if m.data.shape_keys:
            if m.data.shape_keys.animation_data:
                m.data.shape_keys.animation_data.action = None
            for block in m.data.shape_keys.key_blocks[1:]:
                block.value = 0.0
    bpy.context.view_layer.update()
    head = [p for m in meshes for p in group_points(m, head_bone)]
    if not head:
        raise SystemExit(f"no mesh has vertices in the {head_bone!r} group")
    box = [[min(p[i] for p in head) for i in range(3)], [max(p[i] for p in head) for i in range(3)]]
    (x0, y0, z0), (x1, _, z1) = box
    cols = samples
    rows = max(8, int(round(samples * (z1 - z0) / (x1 - x0))))
    surfaces = [Surface(m) for m in meshes]
    picture, depth = [], []
    for r in range(rows):
        z = z1 - (r + 0.5) / rows * (z1 - z0)
        line = [see(surfaces, x0 + (c + 0.5) / cols * (x1 - x0), z) for c in range(cols)]
        picture.append([colour for colour, _ in line])
        depth.append([y for _, y in line])

    result = facemap.scan(picture)
    method = "scan"
    eyes = rig_eyes(meshes, box)
    if eyes:
        result["eyes"], result["sure"], method = eyes, "good", "face rig groups"
        result["mouth"] = facemap.find_mouth(picture, eyes)
    if hand:
        result = facemap.apply_hand(result, hand)
        method += " + hand file"
    if result.get("eyes"):
        for eye in result["eyes"].values():        # how far forward the surface at each eye stands
            left, top, right, bottom = eye["box"]
            seen = [depth[r][c] for r in range(int(top * rows), max(int(top * rows) + 1, int(bottom * rows)))
                    for c in range(int(left * cols), max(int(left * cols) + 1, int(right * cols)))
                    if r < rows and c < cols and depth[r][c] is not None]
            eye["front_y"] = round(min(seen), 5) if seen else round(y0, 5)
    face = {"schema": facemap.SCHEMA, "source_blend": str(opts["blend"]), "method": method, "head_bone": head_bone,
            "head_box": [[round(v, 5) for v in p] for p in box], "samples": [cols, rows], **result,
            "shape_keys_aligned": shape_alignment(meshes, result, box)}
    facemap.validate(face)
    if picture_path:                       # checked above: a new file under renders\_checks
        picture_path.parent.mkdir(parents=True, exist_ok=True)
        picture_path.write_bytes(facemap.marked_png(picture, result))
    saveguard.prepare_write(out).write_text(json.dumps(face, indent=2), encoding="utf-8")
    print("BFS_FACE_SCAN_OK", json.dumps({"method": method, "sure": face["sure"], "eyes": bool(face["eyes"]),
                                          "mouth": bool(face["mouth"]),
                                          "shape_keys_aligned": face["shape_keys_aligned"]}))


if __name__ == "__main__":        # hair_scan.py uses the looking from here
    main()
