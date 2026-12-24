"""World building. Most tests are pure Python; the last class runs headless Blender (skipped when it is not installed)
with temp roots, so no real project, library or vault file is touched."""

import contextlib
import copy
import hashlib
import io
import json
import math
import os
import random
import subprocess
import sys
import unittest

import _env  # noqa: F401

from bfs import blender_run, paths, saveguard, world

BLENDER_OK = paths.blender_exe().is_file()
FIVE = ["desert", "minecraft-forest", "minecraft-plains", "night-clearing", "snow"]
BUILD = _env.CODE_ROOT / "bfs" / "blender" / "build_world.py"
STAGE_APPLY = _env.CODE_ROOT / "stage" / "blender" / "stage_apply.py"

_PLANS = {}


def plan_of(name, seed=None):
    key = (name, seed)
    if key not in _PLANS:
        preset = world.load_preset(name)
        if seed is not None:
            preset["seed"] = seed
        _PLANS[key] = (preset, world.plan_world(preset))
    return _PLANS[key]


def small(**changes):
    raw = {
        "schema": "bs.world.v1", "id": "tiny", "seed": 7, "extent_m": {"x": [-24, 24], "y": [-24, 28]},
        "terrain": {"rim": {"height_blocks": 4, "width_m": 10}, "blend_m": 4},
        "clear": {"cameras": [{"azimuth_deg": 0, "distance_m": 14, "half_width_subject_m": 5}]},
        "scatter": [{"prop": "tree-oak", "count": 6, "min_spacing_m": 7}, {"prop": "grass-tuft", "count": 60, "min_spacing_m": 1},
                    {"prop": "rock", "count": 8, "min_spacing_m": 3}],
    }
    raw.update(changes)
    return raw


# an independent description of the empty zones, written again here so the module is not checked against itself
def own_inside_clear(spec, x, y):
    if math.hypot(x, y) <= spec["stand_radius_m"]:
        return True
    for lane in spec["walk"]:
        (ax, ay), (bx, by) = lane["from"], lane["to"]
        steps = 400
        if min(math.hypot(x - ax - (bx - ax) * i / steps, y - ay - (by - ay) * i / steps)
               for i in range(steps + 1)) <= lane["half_width_m"] - 0.01:
            return True
    for c in spec["cameras"]:
        a = math.radians(c.get("azimuth_deg", 0))
        toward, across = (math.sin(a), -math.cos(a)), (math.cos(a), math.sin(a))
        t = x * toward[0] + y * toward[1]
        s = x * across[0] + y * across[1]
        length = c["distance_m"] + c.get("behind_m", 3.0)
        if 0 <= t <= length:
            hs, hc = c.get("half_width_subject_m", 7.0), c.get("half_width_camera_m", 3.0)
            if abs(s) <= hs + (hc - hs) * t / length:
                return True
    return False


def normal(points):
    a, b, c = points[0], points[1], points[2]
    u = [b[i] - a[i] for i in range(3)]
    v = [c[i] - a[i] for i in range(3)]
    return (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])


class Presets(unittest.TestCase):
    def test_the_five_presets_exist_and_load(self):
        self.assertEqual([n for n in FIVE if n in world.preset_ids()], FIVE)
        for name in FIVE:
            preset = world.load_preset(name)
            self.assertEqual(preset["id"], name)
            self.assertEqual(preset["schema"], "bs.world.v1")
            self.assertEqual(preset["sun"]["mode"], "off", "a sun is an option, never silently on")
            self.assertTrue(preset["sources"], name)

    def test_defaults_fill_and_partial_blocks_merge(self):
        preset = world.resolve_preset({"schema": "bs.world.v1", "id": "a", "terrain": {"hill_height_blocks": 1}})
        self.assertEqual(preset["block_m"], 1.0)
        self.assertEqual(preset["terrain"]["hill_height_blocks"], 1)
        self.assertEqual(preset["terrain"]["surface"], "grass")

    def test_bad_presets_are_refused(self):
        bad = [
            {"schema": "x", "id": "a"},
            small(id="Not A Slug"),
            small(colour="blue"),
            small(block_m=10),
            small(extent_m={"x": [-200, 200], "y": [-10, 10]}),
            small(extent_m={"x": [5, 20], "y": [-10, 10]}),
            small(scatter=[{"prop": "dragon", "count": 1, "min_spacing_m": 1}]),
            small(scatter=[{"prop": "rock", "count": -1, "min_spacing_m": 1}]),
            small(scatter=[{"prop": "rock", "count": 1, "min_spacing_m": 1, "spacing": 2}]),
            small(sun={"mode": "on"}),
            small(terrain={"surface": "lava"}),
            small(clear={"stand_radius_m": 0}),
            small(clear={"walk": [{"from": [0, 0], "to": [1, 1]}]}),
            small(palette={"grass": [[2, 0, 0]]}),
            small(setpieces=[{"position": [0, 0, 0]}]),
        ]
        for raw in bad:
            with self.assertRaises(world.WorldError, msg=json.dumps(raw)[:120]):
                world.resolve_preset(raw)

    def test_resolving_does_not_change_the_input(self):
        raw = small()
        before = copy.deepcopy(raw)
        world.resolve_preset(raw)
        self.assertEqual(raw, before)


class Seeds(unittest.TestCase):
    def test_noise_is_repeatable_and_in_range(self):
        values = [world.fbm(5, x * 0.37, -x * 0.21, 3) for x in range(-200, 200)]
        self.assertEqual(values, [world.fbm(5, x * 0.37, -x * 0.21, 3) for x in range(-200, 200)])
        self.assertTrue(all(0 <= v < 1 for v in values))
        self.assertGreater(max(values) - min(values), 0.3)

    def test_same_seed_same_world_other_seed_other_world(self):
        preset = world.resolve_preset(small())
        a, b = world.plan_world(preset), world.plan_world(preset)
        for key in ("grid", "terrain", "props", "placements"):
            self.assertEqual(a[key], b[key], key)
        other = world.resolve_preset(small(seed=8))
        c = world.plan_world(other)
        self.assertNotEqual(a["grid"]["levels"], c["grid"]["levels"])
        self.assertNotEqual(a["placements"], c["placements"])

    def test_same_world_in_another_process_with_another_hash_seed(self):
        code = ("import sys, json, hashlib; sys.path.insert(0, sys.argv[1]); from bfs import world; "
                "p = world.plan_world(world.resolve_preset(json.loads(sys.argv[2]))); "
                "print(hashlib.sha256(json.dumps([p['terrain'], p['props'], p['placements']], sort_keys=True).encode()).hexdigest())")
        digests = set()
        for hash_seed in ("1", "2"):
            env = {**os.environ, "PYTHONHASHSEED": hash_seed}
            out = subprocess.run([sys.executable, "-c", code, str(_env.CODE_ROOT), json.dumps(small())], env=env,
                                 capture_output=True, text=True, timeout=120, check=True)
            digests.add(out.stdout.strip())
        self.assertEqual(len(digests), 1)


class Terrain(unittest.TestCase):
    def test_never_below_zero_and_has_hills(self):
        for name in FIVE:
            _, plan = plan_of(name)
            levels = plan["grid"]["levels"]
            self.assertEqual(min(levels.values()), 0, name)
            self.assertGreaterEqual(max(levels.values()), 3, name)

    def test_flat_ground_at_zero_wherever_the_zones_are(self):
        for name in FIVE:
            for seed in (None, 12345):
                preset, plan = plan_of(name, seed)
                levels, b = plan["grid"]["levels"], preset["block_m"]
                rng = random.Random(1)
                checked = 0
                for _ in range(6000):
                    x, y = rng.uniform(-45, 45), rng.uniform(-45, 20)
                    if own_inside_clear(preset["clear"], x, y):
                        checked += 1
                        self.assertEqual(levels[(math.floor(x / b), math.floor(y / b))], 0, (name, seed, x, y))
                self.assertGreater(checked, 500, name)

    def test_only_visible_faces_on_flat_ground(self):
        preset = world.resolve_preset(small(terrain={"hill_height_blocks": 0, "rim": None}, scatter=[]))
        plan = world.plan_world(preset)
        nx, ny = 48, 52
        faces = sum(len(g["faces"]) for g in plan["terrain"].values())
        # one top per column; the outer border is one base block high, split in two by the grass fringe
        self.assertEqual(faces, nx * ny + 2 * 2 * (nx + ny))

    def test_side_faces_follow_height_steps(self):
        preset = world.resolve_preset(small(terrain={"fringe": False}, scatter=[]))
        plan = world.plan_world(preset)
        levels = plan["grid"]["levels"]
        expected = len(levels)
        for (i, j), h in levels.items():
            for other in ((i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1)):
                expected += max(0, h - levels.get(other, -1))
        self.assertEqual(sum(len(g["faces"]) for g in plan["terrain"].values()), expected)

    def test_box_faces_point_outward(self):
        wanted = {"-x": (-1, 0, 0), "+x": (1, 0, 0), "-y": (0, -1, 0), "+y": (0, 1, 0), "-z": (0, 0, -1), "+z": (0, 0, 1)}
        for side, points in world.box_faces(0, 0, 0, 2, 3, 4).items():
            n = normal(points)
            length = math.sqrt(sum(c * c for c in n))
            self.assertEqual(tuple(round(c / length) for c in n), wanted[side], side)

    def test_block_size_option(self):
        preset = world.resolve_preset(small(block_m=2.0, scatter=[]))
        plan = world.plan_world(preset)
        self.assertEqual(len(plan["grid"]["levels"]), 24 * 26)
        zs = {v[2] for g in plan["terrain"].values() for v in g["verts"]}
        self.assertEqual(min(zs), -2.0)
        self.assertTrue(all(abs(z / 0.5 - round(z / 0.5)) < 1e-6 for z in zs))     # blocks and quarter-block fringes


class Scatter(unittest.TestCase):
    def test_minimum_spacing_and_no_two_feet_overlap(self):
        for name in FIVE:
            preset, plan = plan_of(name)
            placed = plan["placements"]
            for n, item in enumerate(preset["scatter"]):
                group = [p for p in placed if p["entry"] == f"scatter-{n}"]
                for i, a in enumerate(group):
                    for b in group[i + 1:]:
                        self.assertGreaterEqual(math.dist((a["x"], a["y"]), (b["x"], b["y"])), item["min_spacing_m"] - 1e-3,
                                                (name, item["prop"]))
            for i, a in enumerate(placed):
                for b in placed[i + 1:]:
                    if abs(a["x"] - b["x"]) < 5:
                        self.assertGreaterEqual(math.dist((a["x"], a["y"]), (b["x"], b["y"])), a["core"] + b["core"] - 1e-3,
                                                (name, a["prop"], b["prop"]))

    def test_nothing_in_the_clear_zones(self):
        for name in FIVE:
            for seed in (None, 999):
                preset, plan = plan_of(name, seed)
                self.assertEqual(plan["audit"]["prop_vertices_in_clear_zones"], 0)
                self.assertEqual(plan["audit"]["raised_terrain_vertices_in_clear_zones"], 0)
                bad = [(x, y) for g in plan["props"].values() for x, y, _ in g["verts"]
                       if abs(x) < 45 and -45 < y < 12 and own_inside_clear(preset["clear"], x, y)]
                self.assertEqual(bad, [], (name, seed))
                for p in plan["placements"]:       # the whole circle of every prop is outside, not only its corners
                    if abs(p["x"]) > 40 or p["y"] > 20:
                        continue
                    for k in range(24):
                        a = k / 24 * 2 * math.pi
                        x, y = p["x"] + math.cos(a) * p["radius"], p["y"] + math.sin(a) * p["radius"]
                        self.assertFalse(own_inside_clear(preset["clear"], x, y), (name, p))

    def test_every_prop_vertex_lies_within_its_prop_radius(self):
        preset = world.resolve_preset(small(scatter=[{"prop": p, "count": 2, "min_spacing_m": 2} for p in sorted(world.PROPS)],
                                            extent_m={"x": [-40, 40], "y": [-30, 40]}))
        plan = world.plan_world(preset)
        self.assertEqual(sorted({p["prop"] for p in plan["placements"]}), sorted(world.PROPS))
        for g in plan["props"].values():
            for x, y, _ in g["verts"]:
                self.assertTrue(any(math.hypot(x - p["x"], y - p["y"]) <= p["radius"] + 1e-3 for p in plan["placements"]), (x, y))

    def test_a_prop_stays_inside_the_world_and_on_the_ground(self):
        for name in FIVE:
            preset, plan = plan_of(name)
            (x0, x1), (y0, y1) = preset["extent_m"]["x"], preset["extent_m"]["y"]
            for p in plan["placements"]:
                self.assertTrue(x0 <= p["x"] - p["radius"] + 1e-3 and p["x"] + p["radius"] <= x1 + 1e-3, p)
                self.assertTrue(y0 <= p["y"] - p["radius"] + 1e-3 and p["y"] + p["radius"] <= y1 + 1e-3, p)
                self.assertGreaterEqual(p["z"], 0)

    def test_impossible_counts_warn_instead_of_overlapping(self):
        preset = world.resolve_preset(small(scatter=[{"prop": "tree-oak", "count": 500, "min_spacing_m": 12}]))
        plan = world.plan_world(preset)
        self.assertLess(plan["counts"]["scatter"][0]["placed"], 500)
        self.assertTrue(any("placed" in w for w in plan["warnings"]))

    def test_placement_in_a_clear_zone_is_refused(self):
        with self.assertRaisesRegex(world.WorldError, "clear zone"):
            world.plan_world(world.resolve_preset(small(placements=[{"prop": "campfire", "position": [0, -6]}])))
        plan = world.plan_world(world.resolve_preset(small(placements=[{"prop": "campfire", "position": [14, 14]}])))
        self.assertEqual(plan["placements"][0]["prop"], "campfire")

    def test_extra_walk_lane_is_kept_empty(self):
        raw = small(clear={"walk": [{"from": [0, 0], "to": [0, 24], "half_width_m": 3}], "cameras": []})
        plan = world.plan_world(world.resolve_preset(raw))
        for g in plan["props"].values():
            for x, y, _ in g["verts"]:
                self.assertFalse(abs(x) < 2.99 and 0 < y < 24, (x, y))


class Meshes(unittest.TestCase):
    def test_merged_per_material_and_modest(self):
        for name in FIVE:
            _, plan = plan_of(name)
            self.assertLess(plan["counts"]["material_groups"], 60, name)
            self.assertLess(plan["counts"]["triangles"]["total"], 150000, name)
            self.assertGreater(plan["counts"]["props_placed"], 100, name)
            self.assertEqual(plan["warnings"], [], name)

    def test_faces_are_valid_and_never_doubled(self):
        for name in FIVE:
            _, plan = plan_of(name)
            self.assertEqual(plan["audit"]["coincident_faces"], 0, name)
            for source in (plan["terrain"], plan["props"]):
                for key, g in source.items():
                    for f in g["faces"]:
                        self.assertIn(len(f), (3, 4))
                        self.assertEqual(len(set(f)), len(f), key)
                        self.assertTrue(all(0 <= i < len(g["verts"]) for i in f), key)
                        self.assertGreater(sum(c * c for c in normal([g["verts"][i] for i in f])), 1e-12, key)

    def test_touching_blocks_share_no_face_and_buried_blocks_vanish(self):
        grid = {"levels": {(0, 0): 0, (1, 0): 0, (2, 0): 3}}
        mesh = world.Mesh()
        cells = {(0, 0, 0): ("log", "log#0", None), (1, 0, 0): ("log", "log#0", None), (2, 0, 1): ("log", "log#0", None)}
        world.mesh_blocks(mesh, 1.0, grid, cells)
        # two blocks side by side on the ground: 6 + 6 faces, minus 2 touching, 2 bottoms, and the one against the step
        self.assertEqual(len(mesh.export()["log#0"]["faces"]), 12 - 2 - 2 - 1)

    def test_snow_lies_on_open_tops_only(self):
        grid = {"levels": {(0, 0): 0}}
        mesh = world.Mesh()
        block = ("pine-leaves", "pine-leaves#0", "snow#0")
        world.mesh_blocks(mesh, 1.0, grid, {(0, 0, 2): block, (0, 0, 3): block})
        snow = mesh.export()["snow#0"]
        self.assertEqual(len(snow["faces"]), 5)                       # one layer: top and four sides
        self.assertAlmostEqual(min(v[2] for v in snow["verts"]), 4.0)
        self.assertAlmostEqual(max(v[2] for v in snow["verts"]), 4.0 + world.SNOW_LAYER)

    def test_materials_are_linear_and_the_flame_glows(self):
        preset = world.resolve_preset(small())
        specs = world.material_specs(preset, ["grass#0", "flame#1"])
        self.assertAlmostEqual(specs["grass#0"]["colour"][0], world.srgb_to_linear(preset["palette"]["grass"]["colours"][0][0]), places=5)
        self.assertGreater(specs["flame#1"]["emission"], 0)
        self.assertEqual(specs["grass#0"]["emission"], 0)


class SetPieces(unittest.TestCase):
    def test_footprint_turns_with_the_piece(self):
        pts = world.footprint_polygon((-3.5, -7, 0), (3.5, 7, 7), (-10, 22, 0), 1.0, 90, margin=0.0)
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        self.assertAlmostEqual(min(xs), -17)
        self.assertAlmostEqual(max(xs), -3)
        self.assertAlmostEqual(min(ys), 18.5)
        self.assertAlmostEqual(max(ys), 25.5)

    def test_flat_and_empty_under_a_set_piece(self):
        preset = world.resolve_preset(small())
        foot = {"name": "a", "points": [(8, 10), (18, 10), (18, 20), (8, 20)]}
        plan = world.plan_world(preset, [foot])
        for (i, j), h in plan["grid"]["levels"].items():
            if 8 <= i + 0.5 <= 18 and 10 <= j + 0.5 <= 20:
                self.assertEqual(h, 0)
        for g in plan["props"].values():
            for x, y, _ in g["verts"]:
                self.assertFalse(8 < x < 18 and 10 < y < 20, (x, y))

    def test_set_piece_between_camera_and_character_is_refused_unless_allowed(self):
        preset = world.resolve_preset(small())
        foot = {"name": "wall", "points": [(-2, -9), (2, -9), (2, -8), (-2, -8)]}
        with self.assertRaisesRegex(world.WorldError, "clear zone"):
            world.plan_world(preset, [foot])
        plan = world.plan_world(preset, [{**foot, "allow_in_clear": True}])
        self.assertTrue(any("clear zone" in w for w in plan["warnings"]))

    def test_a_thin_set_piece_across_a_walk_lane_is_noticed(self):
        lane = {"kind": "capsule", "a": (-10, 0), "b": (10, 0), "r": 2.0}
        self.assertTrue(world.zone_overlaps_polygon(lane, [(6, -8), (7, -8), (7, 8), (6, 8)]))
        self.assertFalse(world.zone_overlaps_polygon(lane, [(6, 4), (7, 4), (7, 8), (6, 8)]))


BASE_SHOT = {"schema": "bs.shot.v1", "id": "base", "style": "minecraft-blocky", "shot_size": "MS", "frames": 48,
             "resolution": [1280, 720], "subject": {}, "backdrop": {"distance_m": 4.0}, "angle": "three-quarter"}


def fake_report(preset_name="minecraft-plains"):
    preset = world.load_preset(preset_name)
    return {"schema": world.REPORT_SCHEMA, "blend": "C:\\worlds\\w_v001.blend", "stage_hints": world.stage_hints(preset),
            "zones": world.clear_zones(preset)}


class Stage(_env.TempRootsCase):
    def test_sky_strength_undoes_the_stage_exposure(self):
        for name in FIVE:
            preset = world.load_preset(name)
            hints = world.stage_hints(preset)
            shown = hints["world"]["strength"] * 2.0 ** hints["exposure_ev_total"]
            self.assertAlmostEqual(shown, preset["stage"]["sky_brightness"], places=3, msg=name)
        self.assertEqual(world.stage_hints(world.load_preset("night-clearing"))["rig"], "ember-firelight")

    def test_stage_shot_copy(self):
        base = copy.deepcopy(BASE_SHOT)
        report = fake_report()
        shot = world.make_stage_shot(base, report, shot_id="w", shot_size="WS", frames=1, angle=None)
        self.assertEqual(base, BASE_SHOT)
        self.assertNotIn("backdrop", shot)
        self.assertEqual(shot["scenery"], [{"blend": report["blend"], "position": [0.0, 0.0, world.STAGE_LIFT_M],
                                            "scale": 1.0, "rotation_z_deg": 0.0}])
        self.assertEqual((shot["shot_size"], shot["frames"], shot["angle"], shot["id"]), ("WS", 1, "three-quarter", "w"))
        from stage import shot as shotmod

        resolved = shotmod.resolve_shot(shot)
        self.assertEqual(len(resolved["scenery"]), 1)
        self.assertIsNone(resolved["backdrop"])
        with self.assertRaises(world.WorldError):
            world.make_stage_shot(base, {"schema": "other"})

    def test_camera_to_character_ground_is_empty_for_the_usual_shots(self):
        for name in FIVE:
            report = fake_report(name)
            for size in ("EWS", "WS", "MS", "MCU"):
                for angle, camera in (("eye-level", None), ("three-quarter", None), ("eye-level", {"azimuth_deg": -35}),
                                      ("high-angle", None)):
                    if size == "EWS" and (angle == "three-quarter" or camera):
                        continue                     # the far shot is only planned straight on
                    shot = world.make_stage_shot(BASE_SHOT, report, shot_size=size, frames=1, angle=angle, camera=camera)
                    check = world.sightline_check(shot, report["zones"])
                    self.assertTrue(check["clear"], (name, size, angle, camera, check))

    def test_an_unplanned_camera_is_reported(self):
        report = fake_report()
        side = world.make_stage_shot(BASE_SHOT, report, shot_size="WS", camera={"azimuth_deg": 90})
        self.assertFalse(world.sightline_check(side, report["zones"])["clear"])

    def test_cli_shot_writes_once_and_only_under_projects(self):
        (self.repo / "base.json").write_text(json.dumps(BASE_SHOT), encoding="utf-8")
        (self.repo / "report.json").write_text(json.dumps(fake_report()), encoding="utf-8")
        out = self.repo / "projects" / "_checks" / "world_a.json"
        args = ["shot", "--base", str(self.repo / "base.json"), "--report", str(self.repo / "report.json"), "--shot-size", "WS"]
        quiet = io.StringIO()
        with contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet):
            self.assertEqual(world.main(args + ["--out", str(out)]), 0)
            first = out.read_bytes()
            self.assertEqual(world.main(args + ["--out", str(out)]), 1)
            self.assertEqual(world.main(args + ["--out", str(self.repo / "renders" / "x.json")]), 1)
        self.assertEqual(out.read_bytes(), first)
        self.assertFalse((self.repo / "renders").exists())
        self.assertEqual(json.loads(first)["frames"], 1)

    def test_sun_rotation(self):
        def travel(sun):
            rx, _, rz = (math.radians(v) for v in world.sun_rotation_deg(sun))
            x, y, z = 0.0, math.sin(rx), -math.cos(rx)          # local -Z turned about X, then about Z
            return (x * math.cos(rz) - y * math.sin(rz), x * math.sin(rz) + y * math.cos(rz), z)

        for got, wanted in zip(travel({"azimuth_deg": 0, "elevation_deg": 90}), (0, 0, -1)):
            self.assertAlmostEqual(got, wanted)
        half = math.sqrt(0.5)
        for got, wanted in zip(travel({"azimuth_deg": 0, "elevation_deg": 45}), (0, half, -half)):     # from -Y
            self.assertAlmostEqual(got, wanted)
        for got, wanted in zip(travel({"azimuth_deg": 90, "elevation_deg": 45}), (-half, 0, -half)):   # from +X
            self.assertAlmostEqual(got, wanted)

    def test_versions_never_reuse_a_number(self):
        folder = self.repo / "projects" / "_worlds"
        self.assertEqual(world.next_version_path(folder, "snow").name, "snow_v001.blend")
        folder.mkdir(parents=True)
        for name in ("snow_v001.blend", "snow_v004_report.json", "snow-2_v009.blend"):
            (folder / name).write_bytes(b"x")
        self.assertEqual(world.next_version_path(folder, "snow").name, "snow_v005.blend")
        with self.assertRaises(saveguard.SaveGuardError):
            saveguard.check_write_path(folder / "snow_v001.blend")


@unittest.skipUnless(BLENDER_OK, "blender.exe not installed")
class RealBlender(_env.TempRootsCase):
    def preset_file(self, **changes):
        path = self._tmp / "tiny.json"
        path.write_text(json.dumps(small(**changes)), encoding="utf-8")
        return path

    def build(self, *args):
        res = blender_run.run(BUILD, ["--preset", str(self._tmp / "tiny.json"), *args], timeout=240)
        return res, blender_run.log_tail(res.log_path, 30)

    def test_build_report_versions_and_refusals(self):
        self.preset_file()
        res, log = self.build()
        self.assertTrue(res.ok, log)
        folder = self.repo / "projects" / "_worlds"
        blend = folder / "tiny_v001.blend"
        report = json.loads((folder / "tiny_v001_report.json").read_text(encoding="utf-8"))
        self.assertTrue(blend.is_file())
        planned = world.plan_world(world.resolve_preset(small()))
        self.assertEqual(report["counts"]["triangles"], planned["counts"]["triangles"])
        self.assertEqual(report["seed"], 7)
        self.assertTrue(all(n.startswith("WORLD_") for n in report["objects"]), report["objects"])
        self.assertNotIn("WORLD_Sun", report["objects"])
        self.assertEqual(report["counts"]["objects"], planned["counts"]["material_groups"])
        self.assertAlmostEqual(report["world_bounds"]["min"][2], -1.0)
        self.assertEqual(report["world_bounds"]["min"][:2], [-24.0, -24.0])

        digest = hashlib.sha256(blend.read_bytes()).hexdigest()
        res, log = self.build("--out", str(blend))
        self.assertFalse(res.ok, log)
        self.assertIn("already exists", log)
        self.assertEqual(hashlib.sha256(blend.read_bytes()).hexdigest(), digest)
        res, log = self.build("--out", str(self._tmp / "outside_v001.blend"))
        self.assertFalse(res.ok, log)
        self.assertFalse((self._tmp / "outside_v001.blend").exists())
        res, log = self.build("--seed", "9")
        self.assertTrue(res.ok, log)
        second = json.loads((folder / "tiny_v002_report.json").read_text(encoding="utf-8"))
        self.assertEqual(second["seed"], 9)
        self.assertNotEqual(second["placements"], report["placements"])

    def test_set_piece_is_placed_and_source_untouched(self):
        source = _env.CODE_ROOT / "library" / "schematics" / "SCH-0001_decorated-nether-portal_v001.blend"
        if not source.is_file():
            self.skipTest("the set piece file is not in this checkout")
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        self.preset_file(setpieces=[{"blend": str(source), "position": [10, 16, 0], "scale": 0.5, "rotation_z_deg": 90}])
        res, log = self.build()
        self.assertTrue(res.ok, log)
        report = json.loads((self.repo / "projects" / "_worlds" / "tiny_v001_report.json").read_text(encoding="utf-8"))
        piece = report["setpieces"][0]
        xs, ys = [p[0] for p in piece["footprint"]], [p[1] for p in piece["footprint"]]
        self.assertAlmostEqual(max(xs) - min(xs), 14 * 0.5 + 1.0, places=3)
        self.assertAlmostEqual(max(ys) - min(ys), 7 * 0.5 + 1.0, places=3)
        self.assertGreater(report["counts"]["triangles_with_setpieces"], report["counts"]["triangles"]["total"])
        self.assertTrue(any(n.startswith("SCH-0001_") for n in report["objects"]))
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), digest)

    def test_only_the_instanced_sun_lights_a_stage_render(self):
        try:
            from PIL import Image, ImageStat
        except ImportError:
            self.skipTest("Pillow is not installed")
        self.preset_file(scatter=[], sun={"strength": 20})
        means = {}
        for mode in ("off", "object", "instanced"):
            res, log = self.build("--sun", mode)
            self.assertTrue(res.ok, log)
            version = {"off": 1, "object": 2, "instanced": 3}[mode]
            report = json.loads((self.repo / "projects" / "_worlds" / f"tiny_v{version:03d}_report.json").read_text(encoding="utf-8"))
            self.assertEqual("WORLD_Sun" in report["objects"], mode == "object")
            self.assertEqual("WORLD_SunInstance" in report["objects"], mode == "instanced")
            shot = world.make_stage_shot(BASE_SHOT, report, shot_id=mode, shot_size="WS", frames=1, angle="high-angle",
                                         resolution=[128, 72], samples=4)
            shot_file = self._tmp / f"{mode}.json"
            shot_file.write_text(json.dumps(shot), encoding="utf-8")
            out = self._tmp / f"render_{mode}"
            res = blender_run.run(STAGE_APPLY, ["--shot", str(shot_file), "--out", str(out)], timeout=240)
            self.assertTrue(res.ok, blender_run.log_tail(res.log_path, 30))
            with Image.open(out / "frame_0001.png") as im:
                means[mode] = ImageStat.Stat(im.convert("L").crop((0, 50, 128, 72))).mean[0]     # near ground
        self.assertAlmostEqual(means["object"], means["off"], delta=1.0, msg=str(means))      # the stage drops it
        self.assertGreater(means["instanced"], means["off"] + 8.0, msg=str(means))


if __name__ == "__main__":
    unittest.main()
