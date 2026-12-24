"""Blender returns 0 when a --python script raises. The runner must report that as a failure."""

import tempfile
import unittest
from pathlib import Path

import _env  # noqa: F401

from bfs import blender_run, paths


class ScriptErrors(unittest.TestCase):
    def test_a_traceback_in_the_log_is_found(self):
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / "x.log"
            log.write_text("Blender\nTraceback (most recent call last):\n  boom\n", encoding="utf-8")
            self.assertTrue(blender_run.log_has_traceback(log))
            log.write_text("Blender 5.2\nBlender quit\n", encoding="utf-8")
            self.assertFalse(blender_run.log_has_traceback(log))
            self.assertFalse(blender_run.log_has_traceback(Path(d) / "missing.log"))

    def test_script_error_makes_the_result_not_ok(self):
        clean = blender_run.RunResult(returncode=0, timed_out=False, log_path="x", seconds=1.0)
        broken = blender_run.RunResult(returncode=0, timed_out=False, log_path="x", seconds=1.0, script_error=True)
        self.assertTrue(clean.ok)
        self.assertFalse(broken.ok)

    @unittest.skipUnless(paths.blender_exe().is_file(), "blender.exe is not installed")
    def test_a_real_raising_script_is_reported(self):
        with tempfile.TemporaryDirectory() as d:
            script = Path(d) / "raises.py"
            script.write_text("raise ValueError('boom')\n", encoding="utf-8")
            result = blender_run.run(script, [], timeout=120, log_path=Path(d) / "run.log")
            self.assertEqual(result.returncode, 0)          # what Blender itself says
            self.assertTrue(result.script_error)
            self.assertFalse(result.ok)


if __name__ == "__main__":
    unittest.main()
