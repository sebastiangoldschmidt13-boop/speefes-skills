"""Mesh lids for a face whose eyes sit on a flat front (rules and numbers: bfs\\lids.py). Used by add_face_parts.py.

One object, BFS_lids, bound to the head bone: per eye an upper lid, its closed line and a lower lid, on every layer the
eye is painted on. Shape keys <side>_in, <side>_out, <side>_low and <side>_line move them; nothing shows at rest. The lid wears the face's own material, pinned to a skin spot just below the eye, so its colour is the skin's in
any light. The eye is measured from what the face shows, not from the coarse face map.
"""

import json

import bpy
from mathutils import Vector

import facecast
from bfs import facemap, lids

STEP_M = 0.0015           # spacing of the first look along a line; each change found is then narrowed down
FINE_M = 0.00002
LINES = 11                # lines looked along in each direction around an eye
AROUND = 0.3              # how far around the map's eye box to look, as a share of its larger side


def _key(hits):
    return tuple((round(h["y"], 3), tuple(round(v, 3) for v in h["colour"])) for h in hits)


def _changes(sample, low, high):
    """The places between low and high where sample(value) changes."""
    out, at, last = [], low, sample(low)
    while at < high:
        step_to = min(high, at + STEP_M)
        now = sample(step_to)
        if now != last:
            a, b = at, step_to
            while b - a > FINE_M:
                middle = (a + b) / 2.0
                a, b = (middle, b) if sample(middle) == last else (a, middle)
            out.append((a + b) / 2.0)
            last = sample(step_to)
        at = step_to
    return out


def _cuts(values):
    out = []
    for v in sorted(values):
        if not out or v - out[-1] > 0.0002:
            out.append(v)
    return out


def _middle(cell):
    return ((cell[0] + cell[2]) / 2.0, (cell[1] + cell[3]) / 2.0)


def read_eye(meshes, eye_box, iris_box, eye_colours, iris_colour, skin, front):
    """One eye of a painted face: {"eye": box of the eye that shows from the front, "iris": the box to build the iris
    in, "iris_front": the depth the iris is painted at, "cells": [(x0, z0, x1, z1, kind, hits)], "layers": [{"y",
    "x0", "x1", "spread"}] for every depth with some of the eye on it (also where a hat layer hides it from the
    front), front first}."""
    reach = AROUND * max(eye_box[2] - eye_box[0], eye_box[3] - eye_box[1])
    x0, z0, x1, z1 = lids.grown(eye_box, reach)
    xs = [x0, x1, iris_box[0], iris_box[2]]
    zs = [z0, z1, iris_box[1], iris_box[3]]
    for i in range(LINES):
        z = z0 + (z1 - z0) * (i + 0.5) / LINES
        xs += _changes(lambda x, z=z: _key(facecast.layers(meshes, x, z)), x0, x1)
        x = x0 + (x1 - x0) * (i + 0.5) / LINES
        zs += _changes(lambda z, x=x: _key(facecast.layers(meshes, x, z)), z0, z1)
    xs, zs = _cuts(xs), _cuts(zs)
    cells = []
    for a, b in zip(xs, xs[1:]):
        for c, d in zip(zs, zs[1:]):
            hits = facecast.layers(meshes, (a + b) / 2.0, (c + d) / 2.0)
            kind = lids.classify(hits[0]["colour"] if hits else None, eye_colours, skin)
            cells.append((a, c, b, d, kind, hits))
    eye = lids.visible_box([c[:5] for c in cells], eye_box, iris_box)
    iris = lids.snap_iris(iris_box, eye)
    in_iris = [c for c in cells if lids.inside(_middle(c), iris) and c[5]]
    painted = sorted(c[5][0]["y"] for c in in_iris
                     if lids.colour_gap(c[5][0]["colour"], iris_colour) <= lids.SAME["eye"])
    iris_front = front
    if painted:                      # the usual depth, or a detail painted just in front of it, so nothing pokes through
        usual = painted[len(painted) // 2]
        iris_front = min(v for v in painted if usual - v <= 0.005)
    cells = [c[:4] + ("eye" if lids.inside(_middle(c), iris) else c[4], c[5]) for c in cells]
    # every depth that has eye colour on it at the eye, and the depth the built iris sits at
    spots = [(h["y"], c) for c in cells if lids.inside(_middle(c), eye, 0.12)
             for h in c[5] if lids.classify(h["colour"], eye_colours, skin) == "eye"]
    spots += [(iris_front, c) for c in cells if lids.inside(_middle(c), iris)]
    found = []
    for group in lids.depth_groups([y for y, _ in spots]):
        own = [c for y, c in spots if group[0] <= y <= group[-1]]
        found.append({"y": group[0], "x0": min(c[0] for c in own), "x1": max(c[2] for c in own),
                      "z0": min(c[1] for c in own), "spread": group[-1] - group[0],
                      "rects": [list(c[:4]) for c in own]})
    return {"eye": eye, "iris": iris, "iris_front": iris_front, "cells": cells, "layers": found}


def hair_at(meshes, points, eye_colours, skin) -> bool:
    """Is it mostly hair (not skin, not eye) that shows at these places?"""
    kinds = [lids.classify(found["colour"] if found else None, eye_colours, skin)
             for found in (facecast.look(meshes, x, z) for x, z in points)]
    return kinds.count("other") * 2 > len(kinds)


def skin_spot(meshes, box, skin):
    """A look at plain skin just below the eye (then above it), or None."""
    width = box[2] - box[0]
    for z in [box[1] - d for d in (0.004, 0.008, 0.013, 0.02, 0.03)] + [box[3] + d for d in (0.004, 0.01)]:
        seen = [facecast.look(meshes, box[0] + width * share, z) for share in (0.5, 0.25, 0.75)]
        seen = [s for s in seen if s and lids.colour_gap(s["colour"], skin) <= lids.SAME["skin"]]
        if seen:
            return min(seen, key=lambda s: lids.colour_gap(s["colour"], skin))
    return None


def _world(face_map, side, key):
    got = facemap.to_world(face_map["eyes"][side][key], face_map["head_box"])
    return [got["x"] - got["width"] / 2.0, got["z"] - got["height"] / 2.0,
            got["x"] + got["width"] / 2.0, got["z"] + got["height"] / 2.0]


def plan(meshes, face_map, drawn_boxes, skin):
    """{side: {eye, cells, layers, front, spot, iris?, iris_front?}} for both eyes. drawn_boxes: {side: box} for eyes
    that are drawn by the parts (their white covers whatever is painted), else None for the side."""
    out = {}
    for side in lids.SIDES:
        entry = face_map["eyes"][side]
        front = entry.get("front_y", face_map["head_box"][0][1])
        if drawn_boxes.get(side):
            box = drawn_boxes[side]
            got = {"eye": box, "cells": [],
                   "layers": [{"y": front, "x0": box[0], "x1": box[2], "z0": box[1], "spread": 0.0, "rects": []}]}
        else:
            colours = [tuple(entry[k]) for k in ("sclera_colour", "iris_colour") if entry.get(k)]
            got = read_eye(meshes, _world(face_map, side, "box"), _world(face_map, side, "iris_box"), colours,
                           tuple(entry["iris_colour"]), skin, front)
        out[side] = dict(got, front=got["layers"][0]["y"], spot=skin_spot(meshes, got["eye"], skin))
    return out


def flat(eyes) -> bool:
    """Do the eyes lie on a few flat layers? A curved face gives a spread of depths instead."""
    return all(len(e["layers"]) <= 3 and all(layer["spread"] <= lids.FLAT_M for layer in e["layers"])
               for e in eyes.values())


class _Sheet:
    def __init__(self):
        self.points, self.faces, self.materials, self.uvs = [], [], [], []
        self.tags, self.moves = {}, {}

    def quad(self, tag, corners, y, material, uv):
        """corners: (x, z) lower left, lower right, upper right, upper left, so the face looks at the viewer."""
        first = len(self.points)
        self.points += [Vector((x, y, z)) for x, z in corners]
        self.faces.append(tuple(range(first, first + 4)))
        self.materials.append(material)
        self.uvs.append(uv)
        self.tags.setdefault(tag, []).extend(range(first, first + 4))
        return range(first, first + 4)

    def wall(self, tag, points, material, uv):
        """Any four points in order (a side of a lid, seen only from an angle)."""
        first = len(self.points)
        self.points += [Vector(v) for v in points]
        self.faces.append(tuple(range(first, first + 4)))
        self.materials.append(material)
        self.uvs.append(uv)
        self.tags.setdefault(tag, []).extend(range(first, first + 4))
        return range(first, first + 4)

    def move(self, key, vertex, dz=0.0, to=None):
        """On that shape key the vertex goes dz up (or to the point `to`)."""
        self.moves.setdefault(key, {})[vertex] = to - self.points[vertex] if to is not None else Vector((0, 0, dz))


def build(arm, head, meshes, face_map, eyes, skin_material, lash_material, gap):
    """The BFS_lids object. skin_material() makes a plain material, used only where no skin spot was found or a lid
    colour was asked for (then every eye's "spot" is None)."""
    sheet, report, facts = _Sheet(), {}, {}
    middle = (face_map["head_box"][0][0] + face_map["head_box"][1][0]) / 2.0
    skin_rgb = tuple(face_map["skin"])
    uv_layer = None
    fallback = None
    for side in lids.SIDES:
        eye = eyes[side]
        eye_colours = [tuple(face_map["eyes"][side][k]) for k in ("sclera_colour", "iris_colour")
                       if face_map["eyes"][side].get(k)]
        left, low, right, high = eye["eye"]
        near = lambda points: hair_at(meshes, points, eye_colours, skin_rgb)
        over = near([(left + (right - left) * (i + 0.5) / 7.0, high + 0.0015) for i in range(7)])
        z0, z1 = low - lids.MARGIN_M, high + (lids.HAIR_MARGIN_M if over else lids.MARGIN_M)   # one height for the eye
        height = z1 - z0
        # the lid's pieces, front layer first: on a front layer the shape of the eye painted there, on the deepest one
        # box with a margin (the layers in front hide what it has too much of)
        stacks = []
        for layer in eye["layers"]:
            if layer is eye["layers"][-1]:
                sides = []
                for edge, out in ((layer["x0"], -1.0), (layer["x1"], 1.0)):
                    hair = near([(edge + out * 0.0015, low + (high - low) * (i + 0.5) / 5.0) for i in range(5)])
                    sides.append(edge + out * (lids.HAIR_MARGIN_M if hair else lids.MARGIN_M))
                stacks.append((layer, [(sides[0], sides[1], z0, z1)]))
            else:
                m = lids.FRONT_MARGIN_M
                stacks.append((layer, [(a - m, b + m, c - m, d + m) for a, b, c, d in lids.columns(layer["rects"])]))
        every = [piece for _, pieces_ in stacks for piece in pieces_]
        x0, x1 = min(p[0] for p in every), max(p[1] for p in every)
        spot = eye["spot"]
        if spot:
            skin, uv = spot["material"], spot["uv"]
            uv_layer = uv_layer or spot["uv_layer"]
        else:
            fallback = fallback or skin_material()
            skin, uv = fallback, None
        inner, outer = (x0, x1) if (x0 + x1) / 2.0 >= middle else (x1, x0)    # inner: the end by the nose

        def slide(vertex, x, share, reach=height):
            """The vertex follows the lid's edge: `share` of the drop at x, between the two corners."""
            along = (x - inner) / (outer - inner)                  # 0 by the nose, 1 at the outer end
            sheet.move(f"{side}_in", vertex, -reach * share * (1.0 - along))
            sheet.move(f"{side}_out", vertex, -reach * share * along)

        if lash_material is not None:     # one closed line, in front of the front layer: unbroken from any side
            inset = (x1 - x0) * lids.LASH_INSET
            span = (x0 + inset, x1 - inset)
            y_line = eye["layers"][0]["y"] - gap * lids.DEPTHS["line"]
            top, bottom = lids.LASH
            over_front = [(max(a, span[0]), min(b, span[1])) for a, b, low_, high_ in stacks[0][1]
                          if high_ - low_ > 0.8 * height]  # only a full column carries the moving line: over a
                                                           # shorter one it would cross the hair above that eye part
            over_front = [(a, b) for a, b in over_front if b - a > 1e-4]
            for a, b in over_front:                      # rides the edge of the front lid, then settles
                made = sheet.quad(f"lash.{side}", ((a, z1), (b, z1), (b, z1), (a, z1)), y_line, lash_material, None)
                for vertex, x, share in ((made[0], a, bottom), (made[1], b, bottom), (made[2], b, top),
                                         (made[3], a, top)):
                    slide(vertex, x, share)
                    sheet.move(f"{side}_line", vertex, height * lids.LASH_SETTLE)
            for a, b in lids.spare_spans(span, over_front):    # over the deeper eye: there only once the eye is shut
                low_z, high_z = (z1 - height * (share - lids.LASH_SETTLE) for share in (bottom, top))
                made = sheet.quad(f"lash.{side}", ((a, low_z), (b, low_z), (b, high_z), (a, high_z)), y_line,
                                  lash_material, None)
                point = Vector(((a + b) / 2.0, y_line, (low_z + high_z) / 2.0))
                for vertex in made:
                    real, sheet.points[vertex] = sheet.points[vertex], point.copy()
                    sheet.move(f"{side}_line", vertex, to=real)

        target = z0 + height * lids.LOWER_REACH                    # where a fully raised lower lid ends
        for layer, pieces_ in stacks:
            y_low, y_up = (layer["y"] - gap * lids.DEPTHS[k] for k in ("low", "lid"))
            for a, b, bottom_z, top_z in pieces_:
                # upper lid: flat along the top at rest; its two lower corners come down on their keys
                made = sheet.quad(f"lid.{side}", ((a, top_z), (b, top_z), (b, top_z), (a, top_z)), y_up, skin, uv)
                slide(made[0], a, 1.0, top_z - bottom_z)
                slide(made[1], b, 1.0, top_z - bottom_z)
                made = sheet.quad(f"lower.{side}", ((a, bottom_z), (b, bottom_z), (b, bottom_z), (a, bottom_z)), y_low,
                                  skin, uv)
                rise = max(0.0, min(target, top_z) - bottom_z)
                for vertex in (made[2], made[3]):
                    sheet.move(f"{side}_low", vertex, rise)
                if layer is eye["layers"][-1]:
                    continue
                # walls from a front lid back to its layer: seen from an angle there is no gap to look under
                back = layer["y"] + 0.0003
                for x in (a, b):
                    made = sheet.wall(f"wall.{side}", ((x, y_up, top_z), (x, y_up, top_z), (x, back, top_z),
                                                       (x, back, top_z)), skin, uv)
                    for vertex in (made[1], made[2]):
                        slide(vertex, x, 1.0, top_z - bottom_z)
                    made = sheet.wall(f"wall.{side}", ((x, y_low, bottom_z), (x, y_low, bottom_z), (x, back, bottom_z),
                                                       (x, back, bottom_z)), skin, uv)
                    for vertex in (made[1], made[2]):
                        sheet.move(f"{side}_low", vertex, rise)
                # the top: flat on the lid's front at rest, reaching back as the lid comes down
                made = sheet.wall(f"wall.{side}", ((a, y_up, top_z), (b, y_up, top_z), (b, y_up, top_z),
                                                   (a, y_up, top_z)), skin, uv)
                for vertex, x in ((made[2], b), (made[3], a)):
                    along = (x - inner) / (outer - inner)
                    far = sheet.points[vertex].copy()
                    far.y = back
                    delta = far - sheet.points[vertex]
                    sheet.moves.setdefault(f"{side}_in", {})[vertex] = delta * (1.0 - along)
                    sheet.moves.setdefault(f"{side}_out", {})[vertex] = delta * along
        count = len(every)
        facts[side] = {"eye": [round(v, 6) for v in eye["eye"]], "width": round(x1 - x0, 6),
                       "height": round(height, 6), "inner_x": round(inner, 6),
                       "layers": [round(layer["y"], 6) for layer in eye["layers"]]}
        report[side] = dict(facts[side], pieces=count,
                            skin_from="the face" if spot else "a plain colour",
                            skin_colour=[round(v, 3) for v in spot["colour"]] if spot else None)

    mesh = bpy.data.meshes.new("BFS_lids")
    ob = bpy.data.objects.new("BFS_lids", mesh)
    bpy.context.scene.collection.objects.link(ob)
    mesh.from_pydata([tuple(v) for v in sheet.points], [], sheet.faces)
    layer = mesh.uv_layers.new(name=uv_layer or "UVMap")
    for poly, material, uv in zip(mesh.polygons, sheet.materials, sheet.uvs):
        if material.name not in [m.name for m in mesh.materials]:
            mesh.materials.append(material)
        poly.material_index = [m.name for m in mesh.materials].index(material.name)
        for loop in poly.loop_indices:
            layer.data[loop].uv = uv or (0.0, 0.0)
    mesh.update()
    ob.vertex_groups.new(name=head).add(list(range(len(sheet.points))), 1.0, "REPLACE")
    for tag, vertices in sheet.tags.items():                       # for the checks; they move nothing
        ob.vertex_groups.new(name=f"tag:{tag}").add(vertices, 0.0, "REPLACE")
    ob.shape_key_add(name="Basis", from_mix=False)
    for side in lids.SIDES:
        for part in lids.KEYS:
            name = f"{side}_{part}"
            block = ob.shape_key_add(name=name, from_mix=False)
            for vertex, delta in sheet.moves.get(name, {}).items():
                block.data[vertex].co = sheet.points[vertex] + delta
            block.slider_min, block.slider_max, block.value = 0.0, 1.0, 0.0
    ob.parent = arm
    ob.matrix_parent_inverse = arm.matrix_world.inverted()
    ob.modifiers.new("Armature", "ARMATURE").object = arm
    ob["bfs_part"] = "lids"
    ob["bfs_hidden_at_rest"] = True                                # nothing of it shows at rest (the quality gate)
    ob.visible_shadow = False      # a lid in front of a hat layer must not draw its own outline in shadow on the face
    arm["bfs_lid_mesh"] = json.dumps(facts)
    return ob, report
