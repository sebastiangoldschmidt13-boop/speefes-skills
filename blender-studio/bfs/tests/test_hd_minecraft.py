"""The high-end Minecraft character (bfs/blender/build_hd_minecraft.py): the plain base, without face parts.

The geometry is checked in plain Python. The saved character in library\\ is opened by headless Blender and only read:
nothing is written into the repo (the log goes to a temp folder)."""

import json
import math
import re
import shutil
import tempfile
import unittest
from collections import Counter
from pathlib import Path

import _env

from bfs import blender_run, cinematic, facemap, paths

import sys

sys.path.insert(0, str(_env.CODE_ROOT / "bfs" / "blender"))
import build_hd_minecraft as hd  # noqa: E402

ROOT = _env.CODE_ROOT
FRONT = -(4.0 + hd.OVERLAY_HEIGHT["head"]) * hd.UNIT          # the front of the head's outer layer, metres
FINGERS = ("finger1", "finger2", "finger3", "finger4")
PLUGS = ("plug_front", "plug_back")


def skin(alpha=255, colour=(40, 40, 40)):
    """A synthetic 64x64 skin: one colour, one alpha."""
    return [[[*colour, alpha] for _ in range(64)] for _ in range(64)]


def paint(sheet, part, side, col, row, rgba, layer="overlay"):
    x, y = hd.texel(part, layer, side, col, row)
    sheet[y][x] = list(rgba)


def hand():
    return {name: verts for name, verts, _ in hd.hand_pieces()}


def from_grip(verts):
    """Each hand vertex as (outward, depth, toward the tip) measured from the middle of the grip channel."""
    out = []
    for o, b, t in verts:
        oc, tc = hd.grip_centre(b)
        out.append((o - oc, b, t - tc))
    return out


class Layout(unittest.TestCase):
    def test_every_rectangle_lies_inside_the_skin(self):
        for part in hd.SKIN:
            for layer in ("base", "overlay"):
                for side, (x, y, w, h) in hd.rects(part, layer).items():
                    self.assertTrue(0 <= x and x + w <= 64 and 0 <= y and y + h <= 64, (part, layer, side))

    def test_columns_run_round_the_box_as_in_the_game(self):
        # front: column 0 at the character's right; the character's left side starts at the front
        self.assertEqual(hd.pixel_of("head", "front", -3.9, -4.0, 0.5), (0, 0))
        self.assertEqual(hd.pixel_of("head", "left", 4.0, -3.9, 0.5), (0, 0))
        self.assertEqual(hd.pixel_of("head", "back", 3.9, 4.0, 0.5), (0, 0))
        self.assertEqual(hd.pixel_of("head", "right", -4.0, 3.9, 0.5), (0, 0))
        self.assertEqual(hd.pixel_of("head", "front", 3.9, -4.0, 7.5), (7, 7))

    def test_a_texel_is_sampled_at_its_centre(self):
        u, v = hd.uv_of(8, 13)
        self.assertAlmostEqual(u * 64, 8.5)
        self.assertAlmostEqual((1 - v) * 64, 13.5)


class Bending(unittest.TestCase):
    def test_weights_add_to_one_and_change_smoothly(self):
        for part in hd.SKIN:
            last = hd.weights(part, -1.2)
            for i in range(1, 265):
                t = -1.2 + i * 0.05
                now = hd.weights(part, t)
                self.assertAlmostEqual(sum(now.values()), 1.0, places=6)
                for bone in set(now) | set(last):
                    self.assertLess(abs(now.get(bone, 0) - last.get(bone, 0)), 0.1, (part, t, bone))
                last = now

    def test_the_joints_are_where_the_bones_are_and_the_wrist_does_not_smear(self):
        self.assertAlmostEqual(hd.weights("arm.R", 5.0)["upper_arm.R"], 0.5)
        self.assertAlmostEqual(hd.weights("leg.L", 5.0)["shin.L"], 0.5)
        self.assertEqual(hd.weights("arm.R", 10.0), {"forearm.R": 1.0})
        self.assertEqual(hd.weights("leg.L", 12.0), {"foot.L": 1.0})

    def test_the_outer_layer_dips_only_at_elbows_and_knees(self):
        self.assertAlmostEqual(hd.flex("arm.L", 5.0), hd.FLEX_LEFT)
        self.assertEqual(hd.flex("arm.L", 1.0), 1.0)
        self.assertEqual(hd.flex("head", 5.0), 1.0)
        self.assertEqual(hd.pressed("leg.L", 0.0, -2.0, 5.0), (0.0, -2.0, 5.0))        # the base surface stays
        self.assertAlmostEqual(hd.pressed("leg.L", 0.0, -2.25, 5.0)[1], -2.0 - 0.25 * hd.FLEX_LEFT)


class Geometry(unittest.TestCase):
    def test_a_rounded_box_is_closed(self):
        verts, faces = hd.rounded_box((-2, -2, 0), (2, 2, 6), (0.4, 0.4, 0.6, 0.2), ((-1, 0, 1), (), (1, 2, 3)))
        edges = Counter()
        for ids, *_ in faces:
            for i, a in enumerate(ids):
                edges[frozenset((a, ids[(i + 1) % 4]))] += 1
        self.assertEqual(set(edges.values()), {2})
        for v in verts:
            self.assertTrue(-2 - 1e-6 <= v[0] <= 2 + 1e-6 and -1e-6 <= v[2] <= 6 + 1e-6)

    def test_voxels_only_where_the_outer_layer_has_pixels(self):
        sheet = skin(alpha=0)
        paint(sheet, "head", "front", 7, 3, (10, 10, 10, 255))
        paint(sheet, "head", "left", 0, 3, (10, 10, 10, 255))
        paint(sheet, "leg.L", "right", 1, 1, (10, 10, 10, 255))          # between the legs: painted flat
        paint(sheet, "arm.R", "front", 1, 11, (10, 10, 10, 255))         # on the hand: the hand is the glove
        paint(sheet, "head", "front", 2, 5, (239, 204, 89, 255))         # on the eyes: part of the flat panel
        cells = hd.overlay_cells(sheet)
        self.assertEqual({(c["part"], c["side"], c["col"], c["row"]) for c in cells},
                         {("head", "front", 7, 3), ("head", "left", 0, 3)})
        front = next(c for c in cells if c["side"] == "front")
        left = next(c for c in cells if c["side"] == "left")
        self.assertEqual((front["mit"], left["mit"]), ((False, True), (True, False)))   # one chamfered corner

    def test_every_voxel_face_has_an_area_and_is_turned_outward(self):
        for mitred in (False, True):
            faces = hd.voxel(0.0, 1.0, 2.0, 3.0, 0.5, 0.1, 8, mitred, False,
                             {k: True for k in ("lo", "hi", "q0", "q1", "bottom")}, extra=(2.25, 2.5, 2.75))
            surface = hd.Surface()
            for corners, outward in faces:
                self.assertGreater(math.sqrt(sum(c * c for c in hd.newell(corners))), 1e-6)
                surface.add(corners, [{"head": 1.0}] * 4, [([0, 1, 2, 3], outward, (0, 0), "hair")], "outer")
                turned = [surface.verts[i] for i in surface.faces[-1]]
                self.assertGreater(hd.dot3(hd.newell(turned), outward), 0.0)

    def test_the_worst_possible_skin_stays_under_the_triangle_budget(self):
        surface, counts = hd.build_surface(skin())
        self.assertGreater(counts["outer_voxels"], 900)
        self.assertEqual(counts["face_panels"], 1)
        self.assertLess(surface.triangles(), hd.TRIANGLE_BUDGET)
        self.assertEqual(len(surface.faces), len(surface.texels))
        top = max(v[2] for v in surface.verts)
        self.assertAlmostEqual(top, 32.5 * hd.UNIT, places=5)          # CHR-005's height, hat crown included
        self.assertAlmostEqual(min(v[2] for v in surface.verts), 0.0, places=4)


class FacePanel(unittest.TestCase):
    def test_the_eye_area_is_flat_and_nothing_stands_in_front_of_it(self):
        surface, _ = hd.build_surface(skin())
        l0, l1, t0, t1 = hd.panel_bounds()
        x0, x1 = l0 * hd.UNIT, l1 * hd.UNIT
        z0, z1 = (32.0 - t1) * hd.UNIT, (32.0 - t0) * hd.UNIT
        inside = [v for v in surface.verts if x0 + 1e-4 < v[0] < x1 - 1e-4 and z0 + 1e-4 < v[2] < z1 - 1e-4]
        self.assertTrue(inside)
        self.assertGreaterEqual(min(v[1] for v in inside), FRONT - 1e-6)
        ahead = []
        for face, layer in zip(surface.faces, surface.layers):
            if layer != "panel":
                continue
            normal = hd.newell([surface.verts[i] for i in face])
            if normal[1] / math.sqrt(sum(c * c for c in normal)) < -0.9999:
                ahead += [surface.verts[i] for i in face]
        self.assertAlmostEqual(min(v[1] for v in ahead), FRONT, places=6)
        self.assertAlmostEqual(max(v[1] for v in ahead), FRONT, places=6)
        # the flat front reaches past both painted eye rows (t 5 to 7): no part of an eye lies deeper than the rest
        self.assertLess(min(v[2] for v in ahead), (32.0 - 7.0) * hd.UNIT - 4e-4)
        self.assertGreater(max(v[2] for v in ahead), (32.0 - 5.0) * hd.UNIT + 1e-3)

    def test_the_row_under_the_panel_starts_where_the_panel_ends(self):
        under = [c for c in hd.overlay_cells(skin()) if c["part"] == "head" and c["side"] == "front"
                 and c["row"] == hd.EYE_ROWS[-1] + 1 and c["col"] in hd.EYE_COLS]
        self.assertEqual(len(under), len(hd.EYE_COLS))
        for cell in under:
            self.assertAlmostEqual(cell["t"][0], hd.panel_bounds()[3])
            self.assertGreater(cell["t"][1] - cell["t"][0], 0.5)

    def test_the_panel_shows_what_the_game_shows_from_the_front(self):
        sheet = skin(alpha=0)
        paint(sheet, "head", "front", 2, 5, (10, 10, 10, 255))

        def centre(col, row):
            p0, p1 = hd.column_edges("head", "front", col)
            return -4.0 + (p0 + p1) / 2.0, (hd.row_t("head", row) + hd.row_t("head", row + 1)) / 2.0

        self.assertEqual(hd.panel_texel(sheet, *centre(2, 5)), hd.texel("head", "overlay", "front", 2, 5))
        self.assertEqual(hd.panel_texel(sheet, *centre(5, 6)), hd.texel("head", "base", "front", 5, 6))
        l = centre(5, 6)[0]
        self.assertEqual(hd.panel_texel(sheet, l, 6.97), hd.texel("head", "base", "front", 5, 6))   # still the eye
        self.assertEqual(hd.panel_texel(sheet, l, 7.01), hd.texel("head", "base", "front", 5, 7))   # the chin begins
        paint(sheet, "head", "front", 3, 6, (10, 10, 10, 255))                                      # fringe over t 6.94
        l = centre(3, 6)[0]
        self.assertEqual(hd.panel_texel(sheet, l, 6.97), hd.texel("head", "overlay", "front", 3, 6))  # no skin sliver
        self.assertEqual(hd.panel_texel(sheet, l, 7.01), hd.texel("head", "base", "front", 3, 7))


class Hands(unittest.TestCase):
    def test_the_grip_is_through_the_hand_and_animate_py_uses_it(self):
        animate = (ROOT / "bfs" / "blender" / "animate.py").read_text(encoding="utf-8")
        self.assertIn("bfs_grip_axis_", animate)                              # animate.py holds along the rig's fist
        self.assertAlmostEqual(hd.GRIP_T, 11.0 + 0.01 / hd.UNIT)       # middle of the 2 pixel hand bone plus 1 cm

    def test_the_handle_leans_toward_the_fingertips_like_a_real_hold(self):
        right, left = hd.hold_dir("R"), hd.hold_dir("L")
        self.assertLess(right[1], -0.8)                                       # mostly forward
        self.assertAlmostEqual(right[0], -left[0])                            # mirrored left and right
        self.assertGreater(hd.grip_centre(-1.0)[1], hd.grip_centre(1.0)[1])   # front end nearer the fingertips

    def test_nothing_fills_the_grip_and_fingers_and_thumb_go_round_it(self):
        pieces = hand()
        self.assertEqual(sorted(pieces), sorted(FINGERS + PLUGS + ("heel", "thumb", "thumbtip")))
        R = hd.GRIP_RADIUS
        for name, verts in pieces.items():
            if name in PLUGS:                                  # the two ends: the handle goes through them
                continue
            for o, b, t in from_grip(verts):
                self.assertGreater(math.hypot(o, t), R - 0.1, (name, o, b, t))

        def around(name):
            seen = set()
            for o, _, t in from_grip(pieces[name]):
                seen |= {k for k, hit in (("outer", o > R - 0.1), ("inner", o < -R + 0.1),
                                          ("toward-tip", t > R - 0.1), ("toward-wrist", t < -R + 0.1)) if hit}
            return seen

        for finger in FINGERS:
            self.assertTrue({"outer", "inner", "toward-tip"} <= around(finger), finger)
        self.assertTrue({"toward-wrist", "inner", "outer"} <= around("thumb"))

    def test_the_end_of_the_thumb_lies_across_the_first_two_fingers(self):
        pieces = {name: from_grip(verts) for name, verts in hand().items()}
        tip = pieces["thumbtip"]
        low, high = min(b for _, b, _ in tip), max(b for _, b, _ in tip)
        for finger in FINGERS[:2]:
            depth = [b for _, b, _ in pieces[finger]]
            self.assertLess(max(low, min(depth)), min(high, max(depth)), finger)
        proudest_finger = min(o for finger in FINGERS for o, _, _ in pieces[finger])
        self.assertLess(min(o for o, _, _ in tip), proudest_finger - 0.3)

    def test_no_outline_of_a_hand_piece_crosses_itself(self):
        def cross(a, b, c):
            return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

        checked = 0
        for name, verts, faces in hd.hand_pieces():
            n = len(faces[-1][0])                     # an extruded piece ends in one cap polygon of n corners
            if n <= 4:
                continue
            for start in range(0, len(verts), n):
                ring = [(o, t) for o, _, t in verts[start:start + n]]
                for i in range(n):
                    for j in range(i + 2, n):
                        if i == 0 and j == n - 1:
                            continue
                        a, b, c, d = ring[i], ring[(i + 1) % n], ring[j], ring[(j + 1) % n]
                        self.assertFalse(cross(a, b, c) * cross(a, b, d) < -1e-12
                                         and cross(c, d, a) * cross(c, d, b) < -1e-12, (name, start // n, i, j))
                checked += 1
        self.assertGreater(checked, 40)

    def test_a_plug_closes_each_end_of_the_channel(self):
        pieces = {name: from_grip(verts) for name, verts in hand().items()}
        R = hd.GRIP_RADIUS
        for name in PLUGS:
            reach = [max(abs(o), abs(t)) for o, _, t in pieces[name]]
            self.assertGreaterEqual(min(reach), R - 1e-6, name)          # it reaches past the handle on every side
            self.assertLess(max(reach), R + 0.12, name)
            self.assertEqual(len({(o > 0, t > 0) for o, _, t in pieces[name]}), 4, name)
        self.assertLess(max(b for _, b, _ in pieces["plug_front"]), -1.0)
        self.assertGreater(min(b for _, b, _ in pieces["plug_back"]), 1.0)


class CommandLine(unittest.TestCase):
    def test_modes_and_arguments(self):
        mode, opts = hd.parse(["build", "--out", "x.blend", "--flat-hat", "--source", "s.blend"])
        self.assertEqual((mode, opts["out"], opts["flat_hat"], opts["source"]), ("build", "x.blend", True, "s.blend"))
        mode, opts = hd.parse(["sheet", "--out", "o.jpg", "--images", "a", "b", "--labels", "old", "new"])
        self.assertEqual((opts["images"], opts["labels"]), (["a", "b"], ["old", "new"]))
        for bad in ([], ["paint"], ["build"], ["build", "--out"], ["render", "--out", "x"],
                    ["build", "--out", "x.blend", "--pupil-size", "0.4"],
                    ["render", "--blend", "x", "--out-dir", "y", "--blink", "1"]):
            with self.assertRaises(SystemExit, msg=str(bad)):
                hd.parse(bad)


READER = r'''
import json, math, sys
from pathlib import Path
import bpy
from mathutils import Matrix, Vector

new, out = sys.argv[sys.argv.index("--") + 1:]


def plain(value):
    return value.to_list() if hasattr(value, "to_list") else value


def rig():
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    bones = {b.name: [list(b.head_local), list(b.tail_local), [list(r) for r in b.matrix_local]] for b in arm.data.bones}
    return arm, bones, {k: plain(arm[k]) for k in arm.keys()}


def pixels():
    image = next(i for i in bpy.data.images if tuple(i.size) == (64, 64))
    return [round(v, 4) for v in image.pixels]


bpy.ops.wm.open_mainfile(filepath=new)
source = Path(new).parent / rig()[2]["bfs_hd_source"]
bpy.ops.wm.open_mainfile(filepath=str(source))
_, old_bones, old_props = rig()
old_pixels = pixels()
bpy.ops.wm.open_mainfile(filepath=new)
arm, bones, props = rig()
meshes = {o.name: o for o in bpy.data.objects if o.type == "MESH"}
body = next(o for n, o in meshes.items() if n.endswith("_mesh"))
facts = {"old_bones": old_bones, "bones": bones, "old_props": sorted(old_props), "props": props,
         "skin_same": pixels() == old_pixels}
tris, zs = 0, []
for ob in meshes.values():
    ob.data.calc_loop_triangles()
    tris += len(ob.data.loop_triangles)
    zs += [v.co.z for v in ob.data.vertices]
facts["triangles"], facts["z"] = tris, [min(zs), max(zs)]
facts["objects"] = {n: {"props": sorted(o.keys()), "armature": o.find_armature() is not None,
                        "keys": [k.name for k in o.data.shape_keys.key_blocks] if o.data.shape_keys else []}
                    for n, o in meshes.items()}
facts["body"] = body.name
textures = []
for mat in body.data.materials:
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    link = bsdf.inputs["Base Color"].links[0]
    textures.append([mat.name, link.from_node.type, link.from_node.interpolation,
                     list(link.from_node.image.size), bool(link.from_node.image.packed_file),
                     bsdf.inputs["Alpha"].is_linked])
facts["textures"] = textures
uv = body.data.uv_layers.active
worst = 0.0
for poly in body.data.polygons:
    values = [tuple(uv.uv[i].vector) for i in poly.loop_indices]
    u, v = values[0]
    worst = max(worst, max(abs(a - u) + abs(b - v) for a, b in values),
                abs((u * 64) % 1 - 0.5) / 64, abs((v * 64) % 1 - 0.5) / 64)
facts["uv_worst"] = worst
sums = [sum(g.weight for g in v.groups) for v in body.data.vertices]
facts["weight_sum"] = [min(sums), max(sums)]
names = {g.index: g.name for g in body.vertex_groups}
head = [v.co for v in body.data.vertices if any(names[g.group] == "head" and g.weight > 0.5 for g in v.groups)]
facts["head_box"] = [[min(p[i] for p in head) for i in range(3)], [max(p[i] for p in head) for i in range(3)]]
facts["face_front"] = [list(v.co) for v in body.data.vertices if v.co.y < -0.2 and 1.35 < v.co.z < 1.6]

# where each hand says it holds things, against the point animate.py puts a prop's grip at
facts["grip"] = {}
for side in ("L", "R"):
    bone = arm.data.bones["hand." + side]
    world = arm.matrix_world @ bone.matrix_local
    point = world @ Vector(props["bfs_grip_point_" + side])
    along = (bone.tail_local - bone.head_local).normalized()
    wanted = arm.matrix_world @ ((bone.head_local + bone.tail_local) / 2.0) + along * 0.01
    axis = (world.to_3x3() @ Vector(props["bfs_grip_axis_" + side])).normalized()
    facts["grip"][side] = {"miss": (point - wanted).length, "axis": list(axis)}

# bend the right elbow and the right knee by 100 degrees and measure the vertices half way between the two bones
arm.animation_data_clear()
turns = {"forearm.R": Matrix.Rotation(math.radians(100), 3, "Y"), "shin.R": Matrix.Rotation(math.radians(100), 3, "X")}
for pb in arm.pose.bones:
    pb.rotation_mode = "QUATERNION"
    pb.rotation_quaternion, pb.location, pb.scale = (1, 0, 0, 0), (0, 0, 0), (1, 1, 1)
for name, turn in turns.items():
    m = arm.pose.bones[name].bone.matrix_local.to_3x3()
    arm.pose.bones[name].rotation_quaternion = (m.inverted() @ turn @ m).to_quaternion()
rest = [v.co.copy() for v in body.data.vertices]
off = [m for m in body.modifiers if m.type != "ARMATURE"]
for m in off:
    m.show_viewport = False
bpy.context.view_layer.update()
shown = body.evaluated_get(bpy.context.evaluated_depsgraph_get())
mesh = shown.to_mesh()
posed = [v.co.copy() for v in mesh.vertices]
facts["joints"] = {}
for upper, lower in (("upper_arm.R", "forearm.R"), ("thigh.R", "shin.R")):
    pivot = arm.data.bones[lower].head_local
    ratios = []
    for v in body.data.vertices:
        w = {names[g.group]: g.weight for g in v.groups}
        if 0.35 < w.get(upper, 0) < 0.65 and 0.35 < w.get(lower, 0) < 0.65:
            ratios.append((posed[v.index] - pivot).length / (rest[v.index] - pivot).length)
    facts["joints"][lower] = [len(ratios), min(ratios), max(ratios)]
facts["longest_stretch"] = max((posed[e.vertices[0]] - posed[e.vertices[1]]).length
                               - (rest[e.vertices[0]] - rest[e.vertices[1]]).length for e in body.data.edges)
shown.to_mesh_clear()
with open(out, "w", encoding="utf-8") as fh:
    json.dump(facts, fh)
print("HD_READ_OK")
'''


def latest(folder, pattern):
    found = sorted(folder.glob(pattern))
    return found[-1] if found else None


class SavedCharacter(unittest.TestCase):
    """The newest CHR-009 in library\\, read by headless Blender."""

    @classmethod
    def setUpClass(cls):
        library = paths.characters_dir()
        cls.file = latest(library, "CHR-009_minecraft-hd_v???.blend")
        if cls.file is None or not paths.blender_exe().is_file():
            raise unittest.SkipTest("no saved CHR-009 or no Blender on this machine")
        cls.map_file = library / "maps" / f"{cls.file.stem}_face.json"
        cls.tmp = Path(tempfile.mkdtemp(prefix="bfs-hd-test-"))
        script, out = cls.tmp / "hd_read.py", cls.tmp / "facts.json"
        script.write_text(READER, encoding="utf-8")
        run = blender_run.run(script, [cls.file, out], timeout=200, log_path=cls.tmp / "read.log")
        if not run.ok or not out.is_file():
            raise AssertionError("Blender could not read the character:\n" + blender_run.log_tail(run.log_path))
        cls.facts = json.loads(out.read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_the_rig_is_the_plain_characters(self):
        self.assertEqual(set(self.facts["bones"]), set(self.facts["old_bones"]))
        for name, old in self.facts["old_bones"].items():
            for a, b in zip(old, self.facts["bones"][name]):
                flat = lambda x: [v for row in x for v in (row if isinstance(row, list) else [row])]
                self.assertLess(max(abs(p - q) for p, q in zip(flat(a), flat(b))), 1e-6, name)
        self.assertTrue(set(self.facts["old_props"]) <= set(self.facts["props"]))

    def test_one_body_mesh_and_no_face_parts(self):
        objects = self.facts["objects"]
        self.assertEqual(sorted(objects), [self.facts["body"]])
        body = objects[self.facts["body"]]
        self.assertTrue(body["armature"])
        self.assertEqual(body["keys"], ["Basis", "blink", "mouth_open"])
        for key in ("bfs_mouth_strip_verts", "bfs_skin_sha256", "bfs_skin_source", "bfs_skin_layout"):
            self.assertIn(key, body["props"])

    def test_height_and_triangle_budget(self):
        self.assertLess(abs(self.facts["z"][0]), 1e-4)
        self.assertAlmostEqual(self.facts["z"][1], self.facts["props"]["bfs_height_m"], places=3)
        self.assertLess(self.facts["triangles"], hd.TRIANGLE_BUDGET)

    def test_the_skin_is_the_same_pixels_crisp_and_solid(self):
        self.assertTrue(self.facts["skin_same"])
        self.assertGreaterEqual(len(self.facts["textures"]), 8)
        for name, node, filtering, size, packed, see_through in self.facts["textures"]:
            self.assertEqual((node, filtering, size, packed, see_through),
                             ("TEX_IMAGE", "Closest", [64, 64], True, False), name)
        self.assertLess(self.facts["uv_worst"], 1e-5)          # every face samples one texel at its centre

    def test_each_hand_says_where_it_holds_a_sword(self):
        for side in ("L", "R"):
            grip = self.facts["grip"][side]
            self.assertLess(grip["miss"], 1e-5, side)
            self.assertLess(max(abs(a - b) for a, b in zip(grip["axis"], hd.hold_dir(side))), 1e-5, side)
        self.assertAlmostEqual(self.facts["props"]["bfs_grip_radius_m"], hd.GRIP_RADIUS * hd.UNIT, places=6)

    def test_it_bends_a_hundred_degrees_without_collapsing_or_tearing(self):
        low, high = self.facts["weight_sum"]
        self.assertAlmostEqual(low, 1.0, places=2)
        self.assertAlmostEqual(high, 1.0, places=2)
        for bone, (count, smallest, largest) in self.facts["joints"].items():
            self.assertGreater(count, 40, bone)
            self.assertGreater(smallest, 0.95, bone)          # distance to the joint kept: no collapsed volume
            self.assertLess(largest, 1.05, bone)
        self.assertLess(self.facts["longest_stretch"], 0.06)

    def test_the_face_map_frames_a_flat_face(self):
        face = facemap.load(self.map_file)
        for a, b in zip(face["head_box"], self.facts["head_box"]):
            self.assertLess(max(abs(p - q) for p, q in zip(a, b)), 1e-4)
        self.assertEqual(sorted(face["eyes"]), ["L", "R"])
        heights = []
        for side, eye in face["eyes"].items():
            area = facemap.to_world(eye["box"], face["head_box"])
            heights.append(area["z"])
            ys = [y for x, y, z in self.facts["face_front"]
                  if abs(x - area["x"]) < area["width"] / 2 - 1e-4 and abs(z - area["z"]) < area["height"] / 2 - 1e-4]
            self.assertTrue(ys, side)
            self.assertAlmostEqual(min(ys), eye["front_y"], delta=2e-5, msg=side)      # nothing raised over the eye
            self.assertAlmostEqual(eye["front_y"], FRONT, delta=2e-5, msg=side)
        band = cinematic.face_region({"face_map": str(self.map_file)}, "CU", 0)
        self.assertGreaterEqual(band["top_z_m"], face["head_box"][1][2])
        self.assertTrue(all(band["top_z_m"] - band["height_m"] < z < band["top_z_m"] for z in heights))


if __name__ == "__main__":
    unittest.main()
