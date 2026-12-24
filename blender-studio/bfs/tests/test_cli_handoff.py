import contextlib
import csv
import io
import json
import unittest

import _env  # noqa: F401

from bfs import handoff
from bfs.__main__ import main

CODE = "ZTT"


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Cli(_env.TempRootsCase):
    def setup_project(self):
        self.assertEqual(run("new-project", "--code", CODE, "--title", "Test film", "--target", "film")[0], 0)
        self.assertEqual(run("new-scene", "--project", CODE, "--scene", "1")[0], 0)
        self.assertEqual(run("new-shot", "--project", CODE, "--scene", "1", "--shot", "10")[0], 0)
        self.assertEqual(run("new-shot", "--project", CODE, "--scene", "1", "--shot", "20", "--frames", "48")[0], 0)

    def test_commands_run_and_name_counts_up(self):
        self.setup_project()
        code, out, _ = run("name", "--project", CODE, "--scene", "1", "--shot", "10", "--task", "anim")
        self.assertEqual((code, out.strip()), (0, "ZTT_SC01_SH010_anim_v001.blend"))
        shot = self.repo / "projects" / CODE / "scenes" / "SC01" / "SH010"
        (shot / "ZTT_SC01_SH010_anim_v001.blend").write_text("x")
        code, out, _ = run("name", "--project", CODE, "--scene", "1", "--shot", "10", "--task", "anim")
        self.assertEqual(out.strip(), "ZTT_SC01_SH010_anim_v002.blend")
        code, out, err = run("name", "--project", CODE, "--scene", "1", "--shot", "10", "--task", "anim", "--version", "1")
        self.assertEqual(code, 1)
        self.assertIn("already exists", err)
        code, out, _ = run("name", "--project", CODE, "--scene", "1", "--shot", "10", "--task", "light", "--path")
        self.assertTrue(out.strip().endswith("ZTT_SC01_SH010_light_v001.blend"))

    def test_errors_exit_1_without_traceback(self):
        code, _, err = run("new-scene", "--project", "NOPE", "--scene", "1")
        self.assertEqual(code, 1)
        self.assertIn("error:", err)
        code, _, err = run("new-project", "--code", "bad", "--title", "t", "--target", "film")
        self.assertEqual(code, 1)

    def test_check_name_exit_codes(self):
        self.assertEqual(run("check-name", "IKF_SC01_SH010_anim_v003.blend")[0], 0)
        self.assertEqual(run("check-name", "CHR-001_blocky-base_v001.blend")[0], 0)
        self.assertEqual(run("check-name", "IKF_SC01_SH015_anim_v003.blend")[0], 1)
        self.assertEqual(run("check-name", "not-a-name.blend")[0], 1)
        self.assertEqual(run("check-name", "sfx-library/raw/openverse/openverse_a1_door-slam.wav")[0], 0)

    def test_handoff_files(self):
        self.setup_project()
        root = self.repo / "projects" / CODE
        (root / "renders" / "ZTT_SC01_SH010_render_v001.mp4").write_text("x")
        (root / "renders" / "ZTT_SC01_SH010_render_v002.mp4").write_text("x")
        (root / "audio" / "vo" / "ZTT_SC01_SH010_vo_001.wav").write_text("x")
        (root / "audio" / "vo" / "ZTT_SC01_SH010_vo_001.json").write_text("{}")
        (root / "audio" / "vo" / "ZTT_SC01_SH010_vo_002.wav").write_text("x")
        (root / "audio" / "sfx" / "ZTT_SC01_SH010_sfx_001_door.wav").write_text("x")
        (root / "audio" / "vo" / "ZTT_SC01_SH020_vo_001.wav").write_text("x")
        code, out, _ = run("handoff", "--project", CODE)
        self.assertEqual(code, 0)
        rows = list(csv.reader(open(root / "handoff" / "shotlist.csv", encoding="utf-8", newline="")))
        self.assertEqual(rows[0], ["shot", "scene", "frame_in", "frame_out", "fps", "render_mp4", "vo_files", "sfx_cues", "notes"])
        self.assertEqual(rows[0], handoff.CSV_HEADER)
        self.assertEqual(len(rows), 3)
        r10 = dict(zip(rows[0], rows[1]))
        self.assertEqual(r10["shot"], "SH010")
        self.assertEqual(r10["scene"], "SC01")
        self.assertEqual(r10["frame_out"], "120")
        self.assertEqual(r10["fps"], "24")
        self.assertEqual(r10["render_mp4"], "renders/ZTT_SC01_SH010_render_v002.mp4")
        self.assertEqual(r10["vo_files"], "audio/vo/ZTT_SC01_SH010_vo_001.wav;audio/vo/ZTT_SC01_SH010_vo_002.wav")
        self.assertEqual(r10["sfx_cues"], "audio/sfx/ZTT_SC01_SH010_sfx_001_door.wav")
        r20 = dict(zip(rows[0], rows[2]))
        self.assertEqual(r20["frame_out"], "48")
        self.assertEqual(r20["render_mp4"], "")
        self.assertEqual(r20["vo_files"], "audio/vo/ZTT_SC01_SH020_vo_001.wav")
        doc = json.loads((root / "handoff" / "handoff.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["schema"], "bfs.handoff.v1")
        self.assertEqual(doc["project"]["code"], CODE)
        self.assertEqual([s["shot"] for s in doc["shots"]], ["SH010", "SH020"])

    def test_handoff_archives_instead_of_overwriting(self):
        self.setup_project()
        run("handoff", "--project", CODE)
        csv_path = self.repo / "projects" / CODE / "handoff" / "shotlist.csv"
        csv_path.write_text("old,content\n", encoding="utf-8")
        run("handoff", "--project", CODE)
        archived = list((csv_path.parent / "_archive").glob("shotlist_*.csv"))
        self.assertEqual(len(archived), 1)
        self.assertEqual(archived[0].read_text(encoding="utf-8"), "old,content\n")
        self.assertTrue(csv_path.read_text(encoding="utf-8").startswith("shot,scene,"))

    def test_handoff_unknown_project(self):
        code, _, err = run("handoff", "--project", "NOPE")
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
