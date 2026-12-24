"""Tests for arcade_look.py. Standard library only (the pixel check uses Pillow when it is installed).

Run:  python skills\\bfs-arcade-look\\tests\\test_bfs_arcade_look.py     (from the repo root)

The pure-Python checks need neither Blender nor the repo. The last test starts Blender 5.x headless and is skipped,
with a message, when blender.exe is not found.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True      # no .pyc beside the tool (the vault copy takes no binaries)
SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "tools"))
import arcade_look as al  # noqa: E402

TOKENS = {
    "name": "Test", "version": "0",
    "colors": {"ink": "#1B1433", "cyan": "#19C6E0", "cyan-dark": "#0B8DA6", "gold": "#FFC53D", "gold-dark": "#D98E04",
               "lilac": "#F1EBFF", "mint": "#4BD66B"},
    "roles": {"accent": "cyan", "gold": "gold", "outline": "ink"},
    "grid": {"stroke_thick": 6, "stroke_thin": 4, "shadow_dx": 5, "shadow_dy": 6},
}


def make_repo():
    root = Path(tempfile.mkdtemp()) / "repo"
    (root / "renders").mkdir(parents=True)
    (root / "library").mkdir()
    (root / "projects").mkdir()
    return root


class PureChecks(unittest.TestCase):
    def test_real_tokens_file_reads(self):
        t = al.read_tokens()
        self.assertGreater(t["grid"]["stroke_thick"], 0)
        self.assertIn("cyan", t["colors"])
        self.assertIn("gold", t["roles"])
        self.assertIn(t["roles"]["outline"], t["colors"])

    def test_missing_key_is_named(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "t.json"
            p.write_text(json.dumps({"colors": {}, "roles": {}, "grid": {"stroke_thick": 6}}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "shadow_dx"):
                al.read_tokens(p)

    def test_hex_to_srgb(self):
        self.assertEqual(al.hex_to_srgb("#FFFFFF"), (1.0, 1.0, 1.0))
        r, g, b = al.hex_to_srgb("#19C6E0")
        self.assertAlmostEqual(r, 25 / 255)
        self.assertAlmostEqual(b, 224 / 255)
        with self.assertRaises(ValueError):
            al.hex_to_srgb("#FFF")

    def test_srgb_to_linear_known_values(self):
        self.assertAlmostEqual(al.srgb_to_linear(0.0), 0.0)
        self.assertAlmostEqual(al.srgb_to_linear(1.0), 1.0)
        self.assertAlmostEqual(al.srgb_to_linear(0.5), 0.21404114, places=6)
        self.assertAlmostEqual(al.srgb_to_linear(0.04), 0.04 / 12.92, places=9)
        self.assertEqual(al.hex_to_linear_rgba("#FFFFFF"), (1.0, 1.0, 1.0, 1.0))

    def test_roles_resolve_by_role_or_colour_name(self):
        for name, base in (("cyan", "cyan"), ("gold", "gold"), ("accent", "cyan")):
            r = al.resolve_role(TOKENS, name)
            self.assertEqual(r["base_name"], base)
            self.assertEqual(r["dark_name"], base + "-dark")
            self.assertEqual(r["dark_hex"], TOKENS["colors"][base + "-dark"])

    def test_role_without_dark_colour_is_refused(self):
        with self.assertRaisesRegex(ValueError, "mint-dark"):
            al.resolve_role(TOKENS, "mint")
        with self.assertRaisesRegex(ValueError, "neither a role nor a colour"):
            al.resolve_role(TOKENS, "nope")

    def test_outline_width_from_stroke_thick(self):
        self.assertAlmostEqual(al.outline_thickness(6, 1.0), 6 / 96)
        self.assertAlmostEqual(al.outline_thickness(6, 2.0), 0.125)
        self.assertAlmostEqual(al.outline_thickness(3, 2.0), 0.0625)
        with self.assertRaises(ValueError):
            al.outline_thickness(6, 0)

    def test_sun_direction_follows_the_icon_shadow(self):
        x, y, z = al.sun_direction(5, 6)
        self.assertGreater(x, 0)      # shadow falls right
        self.assertLess(y, 0)         # and toward the camera
        self.assertLess(z, 0)         # light travels down
        self.assertAlmostEqual(x * x + y * y + z * z, 1.0)
        self.assertAlmostEqual(abs(y / x), 6 / 5)
        with self.assertRaises(ValueError):
            al.sun_direction(0, 0)

    def test_refuses_to_write_into_library(self):
        repo = make_repo()
        for sub in ("library", "library/characters", "projects/X"):
            with self.assertRaisesRegex(ValueError, "refused"):
                al.check_out_dir(repo / sub / "out", repo)

    def test_refuses_outside_renders_and_cloud_folders(self):
        repo = make_repo()
        with self.assertRaisesRegex(ValueError, "not inside"):
            al.check_out_dir(repo / "elsewhere", repo)
        with self.assertRaisesRegex(ValueError, "not inside"):
            al.check_out_dir(Path(tempfile.gettempdir()) / "x", repo)

    def test_accepts_a_new_folder_and_refuses_existing_files(self):
        repo = make_repo()
        out = repo / "renders" / "arcade-look_v001"
        self.assertEqual(al.check_out_dir(out, repo), Path(os.path.realpath(out)))
        out.mkdir()
        (out / "prop.png").write_bytes(b"x")
        with self.assertRaisesRegex(ValueError, "already holds"):
            al.check_out_dir(out, repo)
        with self.assertRaisesRegex(ValueError, "already holds"):
            al.check_out_dir(out, repo, label="prop")
        al.check_out_dir(out, repo, label="other")       # a different label may share the folder


def _blender_ok():
    return al.blender_exe().is_file()


class BlenderRun(unittest.TestCase):
    @unittest.skipUnless(_blender_ok(), f"SKIPPED: blender.exe not found at {al.blender_exe()} (set BFS_BLENDER)")
    def test_sign_renders_with_the_look(self):
        repo = make_repo()
        out = repo / "renders" / "arcade-look_v001"
        env = dict(os.environ, BFS_REPO_ROOT=str(repo))
        proc = al.run_blender(["--prop", "sign", "--out-dir", str(out), "--size", "320x180"], env=env)
        self.assertIn("BFS_ARCADE_LOOK_OK", proc.stdout, proc.stdout[-1500:] + proc.stderr[-1500:])
        png = out / "prop-sign.png"
        self.assertGreater(png.stat().st_size, 0)
        report = json.loads((out / "prop-sign_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["object_count"], 2)
        self.assertEqual(len(report["objects"]), 2)
        self.assertEqual(report["objects"][0]["roles"], ["cyan"])
        self.assertEqual(report["objects"][1]["roles"], ["gold"])
        tokens = al.read_tokens()
        self.assertAlmostEqual(report["grid"]["stroke_thick"], tokens["grid"]["stroke_thick"])
        self.assertAlmostEqual(report["outline"]["thickness_m"],
                               al.outline_thickness(tokens["grid"]["stroke_thick"], report["outline"]["ref_size_m"]),
                               places=4)
        self.assertEqual(report["stage"]["sun_angle_rad"], 0.0)          # hard shadow: no sun width
        self.assertEqual(report["stage"]["ground_shadow_node"], True)
        self.assertEqual(report["stage"]["view_transform"], "Standard")
        self.assertEqual(report["png_bytes"], png.stat().st_size)
        # the library is never written: a run aimed at library\ is refused before Blender starts
        with self.assertRaises(ValueError):
            al.check_out_dir(repo / "library" / "x", repo)
        try:
            from PIL import Image
        except ImportError:
            return
        im = Image.open(png).convert("RGB")
        gold = tuple(round(c * 255) for c in al.hex_to_srgb(tokens["colors"]["gold"]))
        ink = tuple(round(c * 255) for c in al.hex_to_srgb(tokens["colors"]["ink"]))
        seen = {colour for _, colour in im.getcolors(maxcolors=1 << 24)}
        self.assertIn(gold, seen, "the flat base colour is the token colour exactly")
        self.assertIn(ink, seen, "the outline and the hard shadow are the ink token colour exactly")


if __name__ == "__main__":
    unittest.main(verbosity=1)
