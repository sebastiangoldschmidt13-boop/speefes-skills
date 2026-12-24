"""Tests for check_shotlist.py. Standard library only. Builds a project folder in a temp directory.

Run:  python -m unittest discover -s skills\\bfs-edit-handoff\\tests -v   (from the repo root)
"""
import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "tools"))
import check_shotlist as cs  # noqa: E402

RENDER = "renders/IKF_SC01_SH010_render_v001.mp4"
VO = "audio/vo/IKF_SC01_SH010_vo_001.wav"
SFX = "audio/sfx/IKF_SC01_SH010_sfx_001_door-slam.wav"


def make_project(rows=None, files=True, doc=True):
    root = Path(tempfile.mkdtemp()) / "IKF"
    (root / "handoff").mkdir(parents=True)
    rows = rows if rows is not None else [["SH010", "SC01", "1", "120", "24", RENDER, VO, SFX, ""]]
    with open(root / "handoff" / "shotlist.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(cs.HEADER)
        writer.writerows(rows)
    if files:
        for rel in (RENDER, VO, SFX):
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"x")
    if doc:
        shots = [{"shot": r[0], "scene": r[1]} for r in rows]
        (root / "handoff" / "handoff.json").write_text(json.dumps(
            {"schema": cs.SCHEMA, "project": {"code": "IKF"}, "shots": shots}), encoding="utf-8")
    return root


class Rows(unittest.TestCase):
    def check(self, row):
        keys = cs.HEADER
        return cs.check_rows([dict(zip(keys, row))], "IKF")

    def test_good_row(self):
        self.assertEqual(self.check(["SH010", "SC01", "1", "120", "24", RENDER, VO, SFX, ""])[0], [])

    def test_shot_must_be_in_steps_of_ten(self):
        self.assertTrue(any("steps of 10" in f for f in self.check(["SH015", "SC01", "1", "9", "24", RENDER, VO, SFX, ""])[0]))

    def test_shot_zero_fails(self):
        self.assertTrue(self.check(["SH000", "SC01", "1", "9", "24", RENDER, VO, SFX, ""])[0])

    def test_scene_must_be_sc_and_two_digits(self):
        self.assertTrue(any("scene" in f for f in self.check(["SH010", "S1", "1", "9", "24", RENDER, VO, SFX, ""])[0]))

    def test_frame_order(self):
        self.assertTrue(any("frame_in" in f for f in self.check(["SH010", "SC01", "50", "9", "24", RENDER, VO, SFX, ""])[0]))

    def test_frames_must_be_whole(self):
        self.assertTrue(any("frame_in" in f for f in self.check(["SH010", "SC01", "a", "9", "24", RENDER, VO, SFX, ""])[0]))

    def test_render_for_another_shot_fails(self):
        bad = "renders/IKF_SC01_SH020_render_v001.mp4"
        self.assertTrue(any("render_mp4" in f for f in self.check(["SH010", "SC01", "1", "9", "24", bad, VO, SFX, ""])[0]))

    def test_bad_voice_name_fails(self):
        self.assertTrue(any("voice file" in f for f in self.check(["SH010", "SC01", "1", "9", "24", RENDER, "audio/vo/a.wav", SFX, ""])[0]))

    def test_bad_cue_name_fails(self):
        self.assertTrue(any("sound cue" in f for f in self.check(["SH010", "SC01", "1", "9", "24", RENDER, VO, "audio/sfx/boom.wav", ""])[0]))

    def test_missing_pieces_are_warnings_not_failures(self):
        fails, warns = self.check(["SH010", "SC01", "1", "9", "24", "", "", "", ""])
        self.assertEqual(fails, [])
        self.assertEqual(len(warns), 3)

    def test_duplicate_shot_fails(self):
        row = dict(zip(cs.HEADER, ["SH010", "SC01", "1", "9", "24", RENDER, VO, SFX, ""]))
        self.assertTrue(any("twice" in f for f in cs.check_rows([row, row], "IKF")[0]))

    def test_several_voice_files(self):
        vo = VO + ";audio/vo/IKF_SC01_SH010_vo_002.wav"
        self.assertEqual(self.check(["SH010", "SC01", "1", "9", "24", RENDER, vo, SFX, ""])[0], [])


class Project(unittest.TestCase):
    def test_good_project_passes(self):
        fails, warns, count = cs.check_project(make_project())
        self.assertEqual((fails, count), ([], 1))

    def test_missing_file_on_disk_fails(self):
        fails, _, _ = cs.check_project(make_project(files=False))
        self.assertTrue(any("not on disk" in f for f in fails))

    def test_missing_csv_fails(self):
        root = Path(tempfile.mkdtemp()) / "IKF"
        root.mkdir()
        self.assertTrue(any("not found" in f for f in cs.check_project(root)[0]))

    def test_wrong_header_fails(self):
        root = make_project()
        (root / "handoff" / "shotlist.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        self.assertTrue(any("header" in f for f in cs.check_project(root)[0]))

    def test_empty_list_fails(self):
        self.assertTrue(any("no rows" in f for f in cs.check_project(make_project(rows=[]))[0]))

    def test_json_schema_checked(self):
        root = make_project()
        (root / "handoff" / "handoff.json").write_text(json.dumps({"schema": "other", "project": {"code": "IKF"}, "shots": []}), encoding="utf-8")
        fails = cs.check_project(root)[0]
        self.assertTrue(any("schema" in f for f in fails))
        self.assertTrue(any("different shots" in f for f in fails))

    def test_missing_json_is_a_warning(self):
        fails, warns, _ = cs.check_project(make_project(doc=False))
        self.assertEqual(fails, [])
        self.assertTrue(any("handoff.json" in w for w in warns))


class CommandLine(unittest.TestCase):
    def run_tool(self, *args):
        return subprocess.run([sys.executable, str(SKILL / "tools" / "check_shotlist.py"), *args], capture_output=True,
                              text=True, encoding="utf-8", timeout=60)

    def test_pass_exits_zero(self):
        done = self.run_tool(str(make_project()))
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("PASS", done.stdout)

    def test_fail_exits_one(self):
        self.assertEqual(self.run_tool(str(make_project(files=False))).returncode, 1)

    def test_not_a_folder_exits_two(self):
        self.assertEqual(self.run_tool("no-such-folder").returncode, 2)


if __name__ == "__main__":
    unittest.main()
