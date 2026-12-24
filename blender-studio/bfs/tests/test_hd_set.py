"""The HD hero sword and hall (bfs/blender/build_hd_sword.py and build_hd_hall.py).

The file checks always run. The Blender checks skip without blender.exe; they build in memory with temp roots (only
logs and JSON reports go to the temp folder, no .blend is written) and read the delivered library and set files
without changing them."""

import json
import re
import unittest
from pathlib import Path

import _env  # noqa: F401

from bfs import blender_run, naming, paths

BLENDER_OK = paths.blender_exe().is_file()
CODE = _env.CODE_ROOT
SWORD_PY = CODE / "bfs" / "blender" / "build_hd_sword.py"
HALL_PY = CODE / "bfs" / "blender" / "build_hd_hall.py"
MANIFEST = CODE / "data" / "models" / "hd-set.json"
SKILL = CODE / "skills" / "bfs-hd-set" / "SKILL.md"


def newest(folder, pattern, lowest=1):
    found = [p for p in folder.glob(pattern) if int(p.stem.rsplit("_v", 1)[1]) >= lowest]
    return max(found, key=lambda p: p.stem.rsplit("_v", 1)[1]) if found else None


SWORD_FILE = newest(CODE / "library" / "props", "OBJ-???_hero-sword_v???.blend")
HALL_FILE = newest(CODE / "projects" / "CINE" / "sets", "CINE_hall_v???.blend", lowest=2)


class Files(unittest.TestCase):
    def test_the_builders_compile(self):
        for script in (SWORD_PY, HALL_PY):
            compile(script.read_text(encoding="utf-8"), str(script), "exec")

    def test_delivered_names(self):
        self.assertIsNotNone(SWORD_FILE, "no hero-sword in library\\props")
        self.assertRegex(SWORD_FILE.name, naming.OBJECT_FILE_RE)
        self.assertIsNotNone(HALL_FILE, "no CINE_hall v002 or later")

    def test_object_number_is_used_once(self):
        number = SWORD_FILE.name[:7]
        slugs = {p.name.split("_")[1] for p in SWORD_FILE.parent.glob(f"{number}_*.blend")}
        self.assertEqual(slugs, {"hero-sword"})

    def test_manifest_points_at_the_newest_files(self):
        data = json.loads(MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(data["schema"], "bfs.hd-set.v1")
        self.assertEqual(CODE / data["sword"]["file"], SWORD_FILE)
        self.assertEqual(CODE / data["hall"]["file"], HALL_FILE)
        self.assertTrue(data["hall"]["stage_scenery"]["keep_lights"])
        self.assertEqual(CODE / data["hall"]["stage_scenery"]["blend"], HALL_FILE)

    def test_skill_has_name_and_description(self):
        text = SKILL.read_text(encoding="utf-8")
        head = re.match(r"^---\n(.*?)\n---\n", text, re.S)
        self.assertIsNotNone(head)
        self.assertIn("name: bfs-hd-set", head.group(1))
        self.assertRegex(head.group(1), r"description: \S")


class _Blender(_env.TempRootsCase):
    def build(self, script, *args, timeout=420):
        report = self.repo / "projects" / "hdset" / f"{self.id().rsplit('.', 1)[1]}.json"
        res = blender_run.run(script, [*args, "--report", report], timeout=timeout)
        self.assertTrue(res.ok, blender_run.log_tail(res.log_path))
        return json.loads(report.read_text(encoding="utf-8"))

    def probe(self, code):
        script = self._tmp / "probe.py"
        script.write_text(
            "import json, sys\n"
            f"sys.path[:0] = [{str(CODE / 'bfs' / 'blender')!r}, {str(CODE)!r}]\n"
            "import bpy\n"
            "from mathutils import Vector\n"
            "out = {}\n" + code + "\nprint('HDPROBE', json.dumps(out))\n", encoding="utf-8")
        res = blender_run.run(script, timeout=180)
        self.assertTrue(res.ok, blender_run.log_tail(res.log_path))
        text = Path(res.log_path).read_text(encoding="utf-8", errors="replace")
        line = next(row for row in text.splitlines() if row.startswith("HDPROBE "))
        return json.loads(line[len("HDPROBE "):])


@unittest.skipUnless(BLENDER_OK, "blender.exe not installed")
class Sword(_Blender):
    def check(self, facts):
        self.assertEqual(facts["object"], "hero-sword")
        self.assertLessEqual(facts["triangles"], 30000)
        self.assertAlmostEqual(facts["min"][2], 0.0, places=4)
        self.assertTrue(1.05 <= facts["max"][2] <= 1.15, facts["max"])
        self.assertLess(facts["max"][0] - facts["min"][0], 0.40)
        props = facts["properties"]
        self.assertEqual(props["bfs_prop"], "hero-sword")
        self.assertEqual(props["bfs_licence"], "self-made, procedural")
        for key, want in (("bfs_grip", [0, 0, 0.17]), ("bfs_hold_dir", [0, -0.85, 0.52]),
                          ("bfs_tip", [0, 0, facts["max"][2]])):
            for got, value in zip(props[key], want):
                self.assertAlmostEqual(got, value, places=4, msg=key)
        self.assertEqual(props["bfs_hold_off"], 0.0)
        self.assertTrue(0.30 < props["bfs_blade_base"][2] < 0.45)
        self.assertIn("hero_sword_glow", facts["materials"])

    def test_the_build_meets_the_interface(self):
        self.check(self.build(SWORD_PY))

    def test_saving_outside_library_and_projects_is_refused(self):
        target = self.repo / "elsewhere" / "sword.blend"
        res = blender_run.run(SWORD_PY, ["--out", target], timeout=120)
        self.assertFalse(res.ok)
        self.assertFalse(target.exists())

    def test_the_delivered_file_meets_the_interface(self):
        self.check(self.build(SWORD_PY, "--blend", SWORD_FILE))

    def test_the_delivered_file_goes_into_a_hand(self):
        out = self.probe(f"""
from pathlib import Path
path = Path({str(SWORD_FILE)!r})
with bpy.data.libraries.load(str(path), link=False) as (src, dst):
    out['names'] = list(src.objects)
glow = None
bpy.ops.wm.read_factory_settings(use_empty=True)
import animate as blender_animate
blender_animate.prop_file = lambda name: path
data = bpy.data.armatures.new('rig')
arm = bpy.data.objects.new('rig', data)
bpy.context.scene.collection.objects.link(arm)
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode='EDIT')
bone = data.edit_bones.new('hand.R')
bone.head, bone.tail = (-0.75, 0.0, 0.85), (-0.82, 0.0, 0.77)
bpy.ops.object.mode_set(mode='OBJECT')
palm = (Vector((-0.75, 0.0, 0.85)) + Vector((-0.82, 0.0, 0.77))) / 2
held = blender_animate.hold(arm, None, {{'prop': 'hero-sword', 'hand': 'R', 'from_s': 0, 'to_s': 1}}, 24)
bpy.context.scene.frame_set(1)          # hold() keys visibility: read the prop on a frame where it is shown
prop = bpy.data.objects[held['prop']]
grip = prop.matrix_world @ Vector(prop['bfs_grip'])
tip = prop.matrix_world @ Vector(prop['bfs_tip'])
out['gap'] = (grip - palm).length
out['aim'] = list((tip - grip).normalized())
out['parent'] = prop.parent_bone
socket = next(n for n in bpy.data.materials['hero_sword_glow'].node_tree.nodes
              if n.type == 'BSDF_PRINCIPLED').inputs['Emission Strength']
out['glow_unlinked'] = not socket.is_linked
""")
        self.assertEqual(out["names"], ["hero-sword"])
        self.assertLess(out["gap"], 0.02)
        length = (0.85 ** 2 + 0.52 ** 2) ** 0.5
        for got, want in zip(out["aim"], (0.0, -0.85 / length, 0.52 / length)):
            self.assertAlmostEqual(got, want, places=3)
        self.assertEqual(out["parent"], "hand.R")
        self.assertTrue(out["glow_unlinked"])


@unittest.skipUnless(BLENDER_OK, "blender.exe not installed")
class Hall(_Blender):
    def check(self, report):
        a = report["audit"]
        self.assertEqual(a["corridor_intrusions"], [])
        self.assertEqual(a["clear_radius_intrusions"], [])
        self.assertTrue(0.0 <= a["floor_top_max_m"] <= 0.012, a["floor_top_max_m"])
        self.assertGreater(a["standing_objects"], 100)
        self.assertEqual(a["unsupported_objects"], [], "braziers, crates, barrels and rubble rest on something")
        self.assertGreaterEqual(a["rays_cast"], 20000)
        self.assertEqual(a["rays_without_a_hit"], 0, a["miss_examples"])
        self.assertLessEqual(a["triangles"], 600000)
        self.assertLess(a["unique_meshes"], a["mesh_objects"] / 5, "meshes should be shared")
        torches = [n for n, light in a["lights"].items() if re.fullmatch(r"SET_torch_\d+", n)]
        windows = [light for n, light in a["lights"].items() if re.fullmatch(r"SET_window_\d+", n)]
        self.assertGreaterEqual(len(torches), 6)
        self.assertEqual({a["lights"][n]["type"] for n in torches}, {"POINT"})
        self.assertGreaterEqual(len(windows), 3)
        self.assertEqual({light["type"] for light in windows}, {"AREA"})
        self.assertEqual(sum(light["at"][1] > 7.2 for light in windows), 3, "three lamps outside the back windows")
        self.assertEqual(len(torches) + len(windows), len(a["lights"]), "only SET_ lights")
        self.assertEqual(a["anchor"], [0.0, -0.9, 0.0])
        self.assertEqual(a["atmosphere"]["SET_fog"], {"type": "MESH", "hidden_in_render": True})
        self.assertEqual(a["atmosphere"]["SET_dust"], {"type": "MESH", "hidden_in_render": False})
        self.assertTrue(a["keyable_emission"]["hall_window"]["unlinked"])
        self.assertGreater(a["flames"], 10)
        self.assertEqual(a["flames_that_cast_shadows"], 0)
        self.assertGreaterEqual(a["glass_panes"], 3)
        self.assertEqual(a["glass_that_casts_shadows"], 0)
        self.assertEqual(a["cameras"], 0)

    def test_the_build_passes_the_audit(self):
        self.check(self.build(HALL_PY, "--audit"))

    def test_the_delivered_set_passes_the_audit(self):
        self.check(self.build(HALL_PY, "--blend", HALL_FILE, "--audit"))


if __name__ == "__main__":
    unittest.main()
