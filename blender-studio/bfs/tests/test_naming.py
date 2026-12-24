import unittest

import _env  # noqa: F401  (puts the repo on sys.path)
from pathlib import Path
import tempfile

from bfs import naming


class Validators(unittest.TestCase):
    def test_project_code(self):
        for ok in ("IKF", "AB", "A1B2C3", "X9"):
            self.assertTrue(naming.is_project_code(ok), ok)
        for bad in ("ikf", "I", "1AB", "ABCDEFG", "IK-F", "", "IKf", None):
            self.assertFalse(naming.is_project_code(bad), bad)

    def test_scene(self):
        self.assertTrue(naming.is_scene("SC01"))
        self.assertTrue(naming.is_scene("SC99"))
        for bad in ("SC00", "SC1", "SC001", "sc01", "S01", ""):
            self.assertFalse(naming.is_scene(bad), bad)

    def test_shot_steps_of_ten(self):
        for ok in ("SH010", "SH020", "SH990"):
            self.assertTrue(naming.is_shot(ok), ok)
        for bad in ("SH000", "SH015", "SH001", "SH10", "SH0100", "sh010"):
            self.assertFalse(naming.is_shot(bad), bad)

    def test_task_version_slug(self):
        self.assertTrue(naming.is_task("anim"))
        self.assertTrue(naming.is_task("render"))
        for bad in ("a", "toolongname", "Anim", "an1m", "an-im"):
            self.assertFalse(naming.is_task(bad), bad)
        self.assertTrue(naming.is_version("v001"))
        self.assertTrue(naming.is_version("v999"))
        for bad in ("v000", "v1", "v0001", "001", "V001"):
            self.assertFalse(naming.is_version(bad), bad)
        self.assertTrue(naming.is_slug("blocky-base"))
        for bad in ("Blocky", "a_b", "a b", "", "é"):
            self.assertFalse(naming.is_slug(bad), bad)

    def test_scene_and_shot_builders(self):
        self.assertEqual(naming.scene_id(1), "SC01")
        self.assertEqual(naming.scene_id("3"), "SC03")
        self.assertEqual(naming.scene_id("SC07"), "SC07")
        self.assertEqual(naming.shot_id(10), "SH010")
        self.assertEqual(naming.shot_id("SH120"), "SH120")
        for bad in (0, 100, "abc", None):
            with self.assertRaises(ValueError):
                naming.scene_id(bad)
        for bad in (5, 15, 0, 1000, "x"):
            with self.assertRaises(ValueError):
                naming.shot_id(bad)


class Builders(unittest.TestCase):
    def test_contract_examples(self):
        self.assertEqual(naming.shot_file("IKF", 1, 10, "anim", 3), "IKF_SC01_SH010_anim_v003.blend")
        self.assertEqual(naming.character_file(1, "blocky-base", 1), "CHR-001_blocky-base_v001.blend")
        self.assertEqual(naming.voice_line("IKF", 1, 10, 1), "IKF_SC01_SH010_vo_001.wav")
        self.assertEqual(naming.voice_line("IKF", 1, 10, 1, "json"), "IKF_SC01_SH010_vo_001.json")
        self.assertEqual(naming.sfx_cue("IKF", 1, 10, 2, "door-slam"), "IKF_SC01_SH010_sfx_002_door-slam.wav")
        self.assertEqual(naming.library_sound("openverse", "abc123", "door-slam", "ogg"), "openverse_abc123_door-slam.ogg")
        self.assertEqual(naming.render_dir_name("IKF", 1, 10, 2), "IKF_SC01_SH010_render_v002")
        self.assertEqual(naming.render_mp4_name("IKF", 1, 10, 2), "IKF_SC01_SH010_render_v002.mp4")
        self.assertEqual(naming.render_frame_name(7), "frame_0007.png")

    def test_builders_reject_bad_parts(self):
        with self.assertRaises(ValueError):
            naming.shot_file("ikf", 1, 10, "anim", 1)
        with self.assertRaises(ValueError):
            naming.shot_file("IKF", 1, 15, "anim", 1)
        with self.assertRaises(ValueError):
            naming.shot_file("IKF", 1, 10, "ANIM", 1)
        with self.assertRaises(ValueError):
            naming.shot_file("IKF", 1, 10, "anim", 0)
        with self.assertRaises(ValueError):
            naming.character_file(0, "x", 1)
        with self.assertRaises(ValueError):
            naming.character_file(1, "Bad_Slug", 1)
        with self.assertRaises(ValueError):
            naming.voice_line("IKF", 1, 10, 1, "mp3")
        with self.assertRaises(ValueError):
            naming.library_sound("open_verse", "a", "b")


class Classify(unittest.TestCase):
    def kind(self, name, kind=None):
        r = naming.classify(name, kind)
        return (r["kind"], r["ok"]) if r else None

    def test_every_pattern(self):
        self.assertEqual(self.kind("IKF_SC01_SH010_anim_v003.blend"), ("shot-file", True))
        self.assertEqual(self.kind("CHR-001_blocky-base_v001.blend"), ("character-file", True))
        self.assertEqual(self.kind("IKF_SC01_SH010_vo_001.wav"), ("voice-line", True))
        self.assertEqual(self.kind("IKF_SC01_SH010_vo_001.json"), ("voice-line", True))
        self.assertEqual(self.kind("IKF_SC01_SH010_sfx_001_door-slam.wav"), ("sfx-cue", True))
        self.assertEqual(self.kind("IKF_SC01_SH010_render_v001.mp4"), ("render-mp4", True))
        self.assertEqual(self.kind("IKF_SC01_SH010_render_v001"), ("render-dir", True))
        self.assertEqual(self.kind("frame_0001.png"), ("render-frame", True))

    def test_animal_and_object_files(self):
        self.assertEqual(self.kind("ANM-001_blocky-quad_v001.blend"), ("animal-file", True))
        self.assertEqual(self.kind("OBJ-001_door-hinge_v001.blend"), ("object-file", True))
        self.assertEqual(self.kind("library/props/OBJ-012_crate-lid_v003.blend"), ("object-file", True))
        self.assertEqual(naming.check_name("ANM-001_blocky-quad_v001.blend"), (True, "animal-file"))
        self.assertEqual(naming.check_name("OBJ-001_door-hinge_v001.blend", "object-file"), (True, "object-file"))
        self.assertEqual(naming.animal_file(1, "blocky-quad", 1), "ANM-001_blocky-quad_v001.blend")
        self.assertEqual(naming.object_file(1, "door-hinge", 2), "OBJ-001_door-hinge_v002.blend")
        for bad in ("ANM-000_x_v001.blend", "OBJ-000_x_v001.blend", "ANM-001_x_v000.blend", "OBJ-001_x_v001.fbx",
                    "ANM-1_x_v001.blend", "OBJ-001_Door_v001.blend", "ANM-001_x_v001"):
            ok, _ = naming.check_name(bad)
            self.assertFalse(ok, bad)
        # a name of one kind is not accepted as the other kind
        self.assertFalse(naming.check_name("ANM-001_blocky-quad_v001.blend", "object-file")[0])
        self.assertFalse(naming.check_name("OBJ-001_door-hinge_v001.blend", "character-file")[0])
        # the character counter ignores them
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "ANM-001_blocky-quad_v001.blend").write_bytes(b"x")
            self.assertEqual(naming.next_character(d, "blocky-base"), (1, 1, "CHR-001_blocky-base_v001.blend"))
        with self.assertRaises(ValueError):
            naming.animal_file(0, "x", 1)
        with self.assertRaises(ValueError):
            naming.object_file(1, "Bad Slug", 1)

    def test_paths_are_judged_by_the_last_part(self):
        self.assertEqual(self.kind("projects\\IKF\\scenes\\SC01\\SH010\\IKF_SC01_SH010_anim_v003.blend"), ("shot-file", True))
        self.assertEqual(self.kind("C:/x/IKF_SC01_SH010_anim_v003.blend"), ("shot-file", True))

    def test_library_sound_needs_its_folder_or_kind(self):
        self.assertIsNone(self.kind("openverse_abc123_door-slam.wav"))
        self.assertEqual(self.kind("sfx-library\\raw\\openverse\\openverse_abc123_door-slam.wav"), ("library-sound", True))
        self.assertEqual(self.kind("openverse_abc123_door-slam.wav", "library-sound"), ("library-sound", True))

    def test_rejects(self):
        for bad in (
            "IKF_SC01_SH015_anim_v001.blend",       # shot not in steps of 10
            "IKF_SC00_SH010_anim_v001.blend",       # scene 0
            "IKF_SC01_SH010_anim_v000.blend",       # version 0
            "IKF_SC01_SH010_anim_v001.txt",         # not a blend
            "ikf_SC01_SH010_anim_v001.blend",       # lower case code
            "IKF_SC01_SH010_anim_1.blend",          # version shape
            "CHR-000_x_v001.blend",                 # character 0
            "CHR-001_x_v001.fbx",                   # not a blend
            "IKF_SC01_SH010_vo_000.wav",            # index 0
            "IKF_SC01_SH010_vo_001.mp3",
            "something.blend",
            "",
        ):
            ok, _ = naming.check_name(bad)
            self.assertFalse(ok, bad)

    def test_check_name_messages(self):
        self.assertEqual(naming.check_name("IKF_SC01_SH010_anim_v003.blend"), (True, "shot-file"))
        ok, msg = naming.check_name("IKF_SC01_SH015_anim_v003.blend")
        self.assertFalse(ok)
        self.assertIn("steps of 10", msg)


class NextVersion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_empty_folder_gives_v001(self):
        self.assertEqual(naming.next_shot_file(self.dir, "IKF", 1, 10, "anim"), ("IKF_SC01_SH010_anim_v001.blend", 1))

    def test_missing_folder_gives_v001(self):
        self.assertEqual(naming.next_shot_file(self.dir / "nope", "IKF", 1, 10, "anim")[1], 1)

    def test_scans_and_never_overwrites(self):
        for v in (1, 2, 5):
            (self.dir / f"IKF_SC01_SH010_anim_v{v:03d}.blend").write_text("x")
        (self.dir / "IKF_SC01_SH010_layout_v009.blend").write_text("x")      # another task
        (self.dir / "IKF_SC01_SH020_anim_v007.blend").write_text("x")        # another shot
        self.assertEqual(naming.next_shot_file(self.dir, "IKF", 1, 10, "anim")[1], 6)
        with self.assertRaises(FileExistsError):
            naming.next_shot_file(self.dir, "IKF", 1, 10, "anim", version=2)
        self.assertEqual(naming.next_shot_file(self.dir, "IKF", 1, 10, "anim", version=9)[1], 9)

    def test_gap_is_not_refilled(self):
        (self.dir / "IKF_SC01_SH010_anim_v003.blend").write_text("x")
        self.assertEqual(naming.next_shot_file(self.dir, "IKF", 1, 10, "anim")[1], 4)

    def test_v999_is_last(self):
        (self.dir / "IKF_SC01_SH010_anim_v999.blend").write_text("x")
        with self.assertRaises(ValueError):
            naming.next_shot_file(self.dir, "IKF", 1, 10, "anim")

    def test_character_numbering(self):
        self.assertEqual(naming.next_character(self.dir, "blocky-base"), (1, 1, "CHR-001_blocky-base_v001.blend"))
        (self.dir / "CHR-001_blocky-base_v001.blend").write_text("x")
        self.assertEqual(naming.next_character(self.dir, "r15-base"), (2, 1, "CHR-002_r15-base_v001.blend"))
        self.assertEqual(naming.next_character(self.dir, "blocky-base"), (1, 2, "CHR-001_blocky-base_v002.blend"))
        (self.dir / "CHR-002_r15-base_v001.blend").write_text("x")
        self.assertEqual(naming.next_character(self.dir, "stylized-base")[0], 3)

    def test_index_and_render_versions(self):
        self.assertEqual(naming.next_index(self.dir, "IKF_SC01_SH010_vo", "wav"), 1)
        (self.dir / "IKF_SC01_SH010_vo_001.wav").write_text("x")
        (self.dir / "IKF_SC01_SH010_vo_001.json").write_text("x")
        (self.dir / "IKF_SC01_SH010_vo_004.wav").write_text("x")
        self.assertEqual(naming.next_index(self.dir, "IKF_SC01_SH010_vo", "wav"), 5)
        (self.dir / "IKF_SC01_SH010_sfx_002_door.wav").write_text("x")
        self.assertEqual(naming.next_index(self.dir, "IKF_SC01_SH010_sfx", "wav"), 3)
        (self.dir / "IKF_SC01_SH010_render_v001").mkdir()
        (self.dir / "IKF_SC01_SH010_render_v002.mp4").write_text("x")
        self.assertEqual(naming.next_render_version(self.dir, "IKF", 1, 10), 3)


if __name__ == "__main__":
    unittest.main()
