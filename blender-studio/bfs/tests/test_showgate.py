"""The show gate: failures and unrun checks are never hidden."""
import json
import tempfile
import unittest
from pathlib import Path

import _env  # noqa: F401

from bfs import showgate, standard


class Deciding(unittest.TestCase):
    def test_anything_failed_or_unrun_is_not_finished(self):
        self.assertTrue(showgate.decide([showgate.row("a", "pass")])["verdict"].startswith("finished"))
        self.assertIn("failed", showgate.decide([showgate.row("a", "fail", ["x"])])["verdict"])
        unrun = showgate.decide([showgate.row("a", "pass"), showgate.row("b", "not run")])
        self.assertIn("not run", unrun["verdict"])
        hidden = showgate.decide([dict(showgate.row("t", "passed what ran"), not_run=["hold"])])
        self.assertIn("t: hold", hidden["not_run"])
        self.assertTrue(unrun["owner"])

    def test_a_standard_report_becomes_a_row_with_its_accepted_items(self):
        report = {standard.FAIL: 1, "rules": [
            {"id": "body-natural", "status": standard.FAIL, "why": ["arm in chest"], "accepted": []},
            {"id": "sound", "status": standard.NOT_RUN, "why": ["x"], "accepted": []},
            {"id": "held-things", "status": standard.ACCEPTED, "why": [], "accepted": [{"reason": "meant", "by": "lead", "finding": "f"}]}]}
        got = showgate.from_standard("take", report)
        self.assertEqual(got["status"], "fail")
        self.assertEqual(got["not_run"], ["sound"])
        self.assertIn("meant", got["accepted"][0])
        self.assertIn("arm in chest", showgate.summary(showgate.decide([got])))

    def test_a_tool_row_reads_exit_codes(self):
        run = lambda code: showgate.tool_row("x", ["y"], call=lambda c, **k: (code, "line", ""))["status"]
        self.assertEqual([run(0), run(1), run(2), run(3)], ["pass", "fail", "not run", "not run"])
        boom = showgate.tool_row("x", ["y"], call=lambda c, **k: (_ for _ in ()).throw(OSError("gone")))
        self.assertEqual(boom["status"], "not run")

    def test_takes_without_a_report_are_not_run_and_kept_reports_are_reused(self):
        reel = {"segments": [{"take": "a/T1.json", "film_first": 1, "film_last": 2}, {"black": True}]}
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            rows = showgate.take_rows(reel, folder, call=lambda c, **k: (2, "", "boom"), log=lambda *_: None)
            self.assertEqual(rows[0]["status"], "not run")
            kept = folder / "kept"
            kept.mkdir()
            (kept / "T1.json").write_text(json.dumps({standard.FAIL: 0, "rules": []}))
            rows = showgate.take_rows(reel, folder, reuse=kept, call=lambda *a, **k: self.fail("ran again"), log=lambda *_: None)
            self.assertEqual(rows[0]["status"], "passed what ran")


if __name__ == "__main__":
    unittest.main()
