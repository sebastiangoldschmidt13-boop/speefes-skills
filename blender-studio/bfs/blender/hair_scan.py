"""Find where a character's hair is, headless. Reads only; the character is never saved.

blender -b --factory-startup --python hair_scan.py -- --blend <file> --out <projects\\...hair.json>
        [--face <face.json>] [--picture <renders\\_checks\\...png>] [--samples 48] [--head <bone>] [--hair-colour r,g,b]

Two ways, both reported:
  names    meshes, materials, vertex groups and bones whose names say hair (hair, fringe, bangs, ponytail, tuft ...)
  colours  the head seen from the front, back, both sides and the top, reading the character's own textures; the
           non-skin colour that covers the back and sides most is taken for hair (bfs\\hair.py), and another colour
           that rules the top is reported as headwear. --face gives the skin and eyes (face_scan.py).
Named hair wins over colours where both exist. The map also gives, for each side, the points where locks can hang
(the bottom edge of the hair). The check picture shows the five views with the hair marked in magenta.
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
from mathutils import Vector  # noqa: E402

import face_scan  # noqa: E402
from bfs import facemap, hair, models, paths, saveguard  # noqa: E402

PLACES = 6                # points kept per side


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "out": None, "face": None, "picture": None, "samples": "48", "head": None, "hair-colour": None}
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


def rays(view, box):
    """(u, v) in the picture -> (start point, direction) for one view of the head box. Pictures read as a viewer sees
    them: u from their left, v from the top."""
    (x0, y0, z0), (x1, y1, z1) = box
    across = lambda a, b, u: a + u * (b - a)
    if view == "front":
        return lambda u, v: ((across(x0, x1, u), -5.0, across(z1, z0, v)), (0.0, 1.0, 0.0))
    if view == "back":
        return lambda u, v: ((across(x1, x0, u), 5.0, across(z1, z0, v)), (0.0, -1.0, 0.0))
    if view == "left":                                   # the character's left (+X)
        return lambda u, v: ((5.0, across(y0, y1, u), across(z1, z0, v)), (-1.0, 0.0, 0.0))
    if view == "right":
        return lambda u, v: ((-5.0, across(y1, y0, u), across(z1, z0, v)), (1.0, 0.0, 0.0))
    return lambda u, v: ((across(x0, x1, u), across(y1, y0, v), 5.0), (0.0, 0.0, -1.0))


def named_parts(arm, meshes):
    """What the names say: [{"kind", "name", "object"}], and a test for 'is this polygon hair by name'."""
    parts = []
    hair_materials, hair_objects, hair_groups = set(), set(), {}
    for ob in meshes:
        if hair.is_hair_name(ob.name.split("_", 1)[-1]):
            hair_objects.add(ob.name)
            parts.append({"kind": "object", "name": ob.name, "object": ob.name})
        for slot in ob.material_slots:
            if slot.material and hair.is_hair_name(slot.material.name):
                hair_materials.add(slot.material.name)
                parts.append({"kind": "material", "name": slot.material.name, "object": ob.name})
        for group in ob.vertex_groups:
            if hair.is_hair_name(group.name):
                hair_groups.setdefault(ob.name, set()).add(group.index)
                parts.append({"kind": "vertex group", "name": group.name, "object": ob.name})
    parts += [{"kind": "bone", "name": b.name, "object": arm.name} for b in arm.data.bones if hair.is_hair_name(b.name)]

    def is_named(ob, index):
        if ob.name in hair_objects:
            return True
        poly = ob.data.polygons[index] if index < len(ob.data.polygons) else None
        if poly is None:
            return False
        slots = ob.material_slots
        if poly.material_index < len(slots) and slots[poly.material_index].material \
                and slots[poly.material_index].material.name in hair_materials:
            return True
        wanted = hair_groups.get(ob.name)
        return bool(wanted) and all(any(g.group in wanted and g.weight > 0.5 for g in ob.data.vertices[i].groups)
                                    for i in poly.vertices)

    return parts, is_named


def tinted(grid, mask):
    return [[None if c is None else ((1.0, 0.15 + 0.2 * sum(c) / 3, 1.0) if mask[y][x] else c)
             for x, c in enumerate(row)] for y, row in enumerate(grid)]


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
    samples = int(opts["samples"])
    if not 16 <= samples <= 256:
        raise SystemExit("--samples is 16 to 256")
    face_map = facemap.load(opts["face"]) if opts["face"] else None

    bpy.ops.wm.open_mainfile(filepath=models.resolve(str(opts["blend"]), "plain"))
    arm, head_bone = None, None
    for ob in bpy.data.objects:
        if ob.type == "ARMATURE":
            names = [b.name for b in ob.data.bones]
            found = opts["head"] or (face_map or {}).get("head_bone") or facemap.find_head(names)
            if found in names:
                arm, head_bone = ob, found
                break
    if arm is None:
        raise SystemExit("no armature with a head bone (name it with --head <bone>)")
    arm.data.pose_position = "REST"
    meshes = face_scan.character_meshes(arm)
    bpy.context.view_layer.update()
    head = [p for m in meshes for p in face_scan.group_points(m, head_bone)]
    if not head:
        raise SystemExit(f"no mesh has vertices in the {head_bone!r} group")
    box = [[min(p[i] for p in head) for i in range(3)], [max(p[i] for p in head) for i in range(3)]]
    surfaces = [face_scan.Surface(m) for m in meshes]
    parts, is_named = named_parts(arm, meshes)

    views, named, hits = {}, {}, {}
    for view in hair.VIEWS:
        ray = rays(view, box)
        grid, mask, points = [], [], []
        for r in range(samples):
            row, flags, where = [], [], []
            for c in range(samples):
                start, direction = ray((c + 0.5) / samples, (r + 0.5) / samples)
                got = face_scan.look(surfaces, start, direction)
                row.append(None if got is None else got[0])
                flags.append(got is not None and is_named(got[2], got[3]))
                where.append(None if got is None else (got[1], direction))
            grid.append(row)
            mask.append(flags)
            points.append(where)
        views[view], named[view], hits[view] = grid, mask, points

    skin = tuple(face_map["skin"]) if face_map else facemap.skin_colour(facemap.patches(views["front"])[0], samples)
    seen = {v: [list(row) for row in g] for v, g in views.items()}
    if face_map and face_map.get("eyes"):                    # eyes are not hair
        for eye in face_map["eyes"].values():
            left, top, right, bottom = eye["box"]
            for r in range(int(top * samples), min(samples, int(bottom * samples) + 1)):
                for c in range(int(left * samples), min(samples, int(right * samples) + 1)):
                    seen["front"][r][c] = None
    painted = hair.find_painted(seen, skin)
    if opts["hair-colour"]:                                  # the user's own answer wins over the finder
        forced = [float(v) for v in opts["hair-colour"].split(",")]
        if len(forced) != 3 or not all(0 <= v <= 1 for v in forced):
            raise SystemExit("--hair-colour is r,g,b from 0 to 1")
        shades = [g["colour"] for g in hair.clusters(seen) if hair._distance(g["colour"], forced) <= 0.2] or [forced]
        painted = dict(painted, colour=forced, shades=[list(c) for c in shades], sure="given")
    by_name = sum(sum(row) for g in named.values() for row in g)

    if by_name:
        method, masks = "names", named
        colours = [views[v][r][c] for v in hair.VIEWS for r in range(samples) for c in range(samples) if named[v][r][c]]
        colour = [round(sum(c[i] for c in colours) / len(colours), 4) for i in range(3)]
    elif painted["colour"]:
        method, colour = "colours", painted["colour"]
        masks = {v: [[c is not None and any(hair._distance(c, s) <= 0.14 for s in painted["shades"]) for c in row]
                     for row in seen[v]] for v in hair.VIEWS}
    else:
        method, colour = "none", None
        masks = {v: [[False] * samples for _ in range(samples)] for v in hair.VIEWS}

    places = {}
    marker = (1.0, 0.0, 1.0)
    for side in hair.SIDES:
        flat = [[marker if masks[side][r][c] else (0.0, 0.0, 0.0) for c in range(samples)] for r in range(samples)]
        if side == "front":                                   # only the top part of the face is hairline
            flat = [[p if r < samples * 0.7 else (0.0, 0.0, 0.0) for p in row] for r, row in enumerate(flat)]
        found = []
        for u, v in hair.lock_places(flat, [marker], PLACES):
            column, row = min(samples - 1, int(u * samples)), min(samples - 1, int(v * samples) - 1)
            hit = hits[side][row][column]
            if hit is None:
                continue
            point, direction = hit
            outward = -Vector(direction)
            root = point + outward * 0.004
            found.append({"x": round(root.x, 5), "y": round(root.y, 5), "z": round(root.z, 5)})
        places[side] = found

    result = {"schema": hair.MAP_SCHEMA, "source_blend": str(opts["blend"]), "method": method, "head_bone": head_bone,
              "head_box": [[round(v, 5) for v in p] for p in box], "colour": colour, "named": parts,
              "painted": painted, "skin": [round(v, 4) for v in skin],
              "coverage": {v: round(sum(sum(r) for r in masks[v]) / max(1, sum(1 for r in views[v] for c in r if c is not None)), 3)
                           for v in hair.VIEWS}, "places": places}
    if picture_path:
        order = ("front", "left", "back", "right", "top")
        sheet = []
        for r in range(samples):
            row = []
            for view in order:
                row += tinted(views[view], masks[view])[r] + [None, None]
            sheet.append(row)
        picture_path.parent.mkdir(parents=True, exist_ok=True)
        picture_path.write_bytes(facemap.marked_png(sheet, {}, scale=5))
    saveguard.prepare_write(out).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("BFS_HAIR_SCAN_OK", json.dumps({"method": method, "coverage": result["coverage"],
                                          "places": {k: len(v) for k, v in places.items()}}))


main()
