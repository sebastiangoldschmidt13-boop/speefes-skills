"""The standards: nothing unrun or unreadable counts as passed, every verifier question reaches a rule, accepted
differences stay visible; the style words and verify packs behave."""
import json
import shutil
import tempfile
import unittest
import uuid
from pathlib import Path

import numpy as np

import _env  # noqa: F401

from bfs import paths, standard, style, verify

AUTO = ("realcheck.position", "realcheck.making", "animguard", "nogap.joints", "angles", "hold", "craft", "matter.tools",
        "matter.scene", "review", "review.sound", "rhythm", "style", "style.shots")


def all_passed():
    return {name: {"status": "pass", "why": []} for name in AUTO}


def clean_verdicts():
    return {"fails": [], "missing": [], "not_sure": []}


class Standards(unittest.TestCase):
    def test_the_rules_load_and_every_auto_check_is_known(self):
        for r in standard.rules():
            if r["kind"] == "auto":
                self.assertIn(r["check"], AUTO, r["id"])

    def test_every_verifier_question_reaches_a_rule(self):
        covered = {r["check"].split(":", 1)[1] for r in standard.rules() if r["check"].startswith("verify:")}
        self.assertEqual(covered, set(verify.QUESTIONS))
        listed = standard.rules()
        for key in verify.QUESTIONS:
            report = standard.judge(listed, all_passed(), dict(clean_verdicts(), fails=[f"monitor / {key}: wrong"]))
            self.assertEqual(report["fail"], 1, key)

    def test_meeting_the_standard_is_reachable_and_nothing_unrun_counts(self):
        listed = standard.rules()
        done = standard.judge(listed, all_passed(), clean_verdicts())
        self.assertEqual(done["verdict"], "meets the standard")
        self.assertEqual(standard.exit_code(done), 0)
        self.assertTrue(done["owner_reminders"])
        none = standard.judge(listed, {})
        self.assertEqual(none["pass"], 0)
        self.assertEqual(standard.exit_code(none), 3)
        failed = standard.judge(listed, dict(all_passed(), animguard={"status": "fail", "why": ["hand inside head"]}), clean_verdicts())
        self.assertEqual(standard.exit_code(failed), 1)

    def test_a_doubt_or_a_missing_verdict_leaves_the_rule_unchecked(self):
        listed = standard.rules()
        unsure = standard.judge(listed, all_passed(), dict(clean_verdicts(), not_sure=["lamp / light: too small to tell"]))
        self.assertEqual(unsure["not run"], 1)
        missing = standard.judge(listed, all_passed(), dict(clean_verdicts(), missing=["lamp: no verdict"]))
        self.assertEqual(missing["not run"], len(verify.QUESTIONS))

    def test_accepted_differences_are_shown_and_only_cover_what_they_name(self):
        listed = standard.rules()
        accepted = [{"rule": "body-natural", "match": "knee_splayed", "reason": "the wide kneel is meant", "by": "lead"}]
        checks = dict(all_passed(), animguard={"status": "fail", "why": ["[knee_splayed] left knee"]})
        report = standard.judge(listed, checks, clean_verdicts(), accepted)
        row = next(r for r in report["rules"] if r["id"] == "body-natural")
        self.assertEqual(row["status"], "accepted")
        self.assertEqual(row["accepted"][0]["reason"], "the wide kneel is meant")
        self.assertIn("accepted", report["verdict"])
        checks = dict(all_passed(), animguard={"status": "fail", "why": ["[knee_splayed] left knee", "[inside] hand in head"]})
        report = standard.judge(listed, checks, clean_verdicts(), accepted)
        self.assertEqual(report["fail"], 1)

    def test_an_accepted_list_needs_a_reason(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "a.json"
            path.write_text(json.dumps({"schema": "bs.accepted.v1", "items": [{"rule": "body-natural", "match": "knee", "by": "lead"}]}))
            with self.assertRaises(standard.StandardError_):
                standard.load_accepted(path, standard.rules())

    def test_checks_run_only_with_what_they_need(self):
        calls = []
        standard.run_checks({"out": "x.json"}, call=lambda a, **k: calls.append(a) or (0, "{}", ""))
        self.assertEqual(calls, [])

    def run_style(self, code, text, err=""):
        opts = {"out": "x.json", "video": "v.mp4", "reference": "r.mp4"}

        def call(command, **_):
            return (code, text, err) if command[0] == "bfs.style" else (2, "", "no review in this test")

        return standard.run_checks(opts, call=call)

    def test_a_tool_that_fails_or_says_nothing_readable_is_not_run(self):
        self.assertEqual(self.run_style(2, "", "boom")["style"]["status"], "not run")
        self.assertEqual(self.run_style(1, "something went sideways")["style"]["status"], "not run")
        self.assertEqual(self.run_style(1, '{"faults": []}')["style"]["status"], "not run")
        self.assertEqual(self.run_style(0, "{ broken")["style"]["status"], "not run")
        self.assertEqual(self.run_style(3, '{"faults": []}')["style"]["status"], "not run")
        self.assertEqual(self.run_style(2, "")["review"]["status"], "not run")

    def test_a_readable_result_is_believed_even_after_log_lines(self):
        good = self.run_style(0, "Blender 5.2\n{\n \"faults\": []\n}\nbye\n")
        self.assertEqual(good["style"]["status"], "pass")
        bad = self.run_style(1, '{"faults": ["brightness: ours is darker"]}')
        self.assertEqual(bad["style"], {"status": "fail", "why": ["brightness: ours is darker"]})


class RealOutputs(unittest.TestCase):
    """Outputs captured from real runs on 2026-11-30: the old take with the backward knee, a set with flat pieces."""
    folder = Path(__file__).parent / "fixtures" / "standard"

    def test_the_backward_knee_is_read_as_a_fault(self):
        got = standard.read_guard(self.folder / "animguard_backward_knee.json")["animguard"]
        self.assertTrue(any(line.startswith("[knee_backwards]") for line in got), got)

    def test_flat_pieces_are_read_as_a_making_fault(self):
        got = standard.read_realcheck((self.folder / "realcheck_flat_set.txt").read_text(encoding="utf-8"))
        self.assertEqual(got["realcheck.position"], [])
        self.assertIn("no thickness", got["realcheck.making"][0])


class Style(unittest.TestCase):
    def picture(self, level, tint=(1.0, 1.0, 1.0), noise=0.0):
        rng = np.random.default_rng(1)
        base = np.full((360, 640, 3), level, np.float32) * np.array(tint)
        base[100:260, 200:440] *= 1.5
        return np.clip(base + rng.normal(0, noise, base.shape), 0, 255).astype(np.uint8)

    def test_words_and_differences(self):
        night = style.features(self.picture(25, (0.6, 0.7, 1.4)))
        words = style.label(night)
        self.assertIn("cool", words)
        self.assertTrue({"night or very dim", "dim"} & set(words))
        day = style.features(self.picture(150, (1.2, 1.0, 0.8)))
        faults = " ".join(style.differences(day, night))
        self.assertIn("brighter", faults)
        self.assertIn("warmer", faults)
        self.assertEqual(style.differences(night, night), [])

    def test_a_shot_that_jumps_away_is_a_fault_unless_the_reference_does_it_too(self):
        calm = {"brightness": 0.2, "warmth": 0.0, "colour": 0.3}
        rows = [calm, dict(calm, brightness=0.8), calm]
        faults, shared = style.unexplained(rows)
        self.assertIn("shot 2", faults[0])
        faults, shared = style.unexplained(rows, rows)
        self.assertEqual(faults, [])
        self.assertEqual(len(shared), 1)
        self.assertEqual(style.unexplained([calm, calm, calm]), ([], []))

    def test_shot_spans(self):
        self.assertEqual(style.shot_spans([1, 5], 9), [(1, 5), (5, 10)])
        with self.assertRaises(style.StyleError):
            style.shot_spans([5, 1], 9)


class Verify(unittest.TestCase):
    def write(self, folder, name, answers):
        (folder / f"verdict_{name}.json").write_text(json.dumps(answers), encoding="utf-8")

    def manifest(self, folder, **extra):
        (folder / "pack.json").write_text(json.dumps({"questions": verify.QUESTIONS, "things": {
            n: {"answer_file": f"verdict_{n}.json"} for n in ("monitor", "lamp")}, **extra}))

    def passes(self):
        return {k: {"answer": "pass", "what": "seen, same"} for k in verify.QUESTIONS}

    def test_boxes(self):
        self.assertEqual(verify.box_of({"front": [[0.2, 0.3], [0.4, 0.3], [0.4, 0.5], [0.2, 0.5]], "side": [[0.45, 0.31], [0.45, 0.49]]}),
                         [0.2, 0.3, 0.45, 0.5])
        with self.assertRaises(verify.VerifyError):
            verify.box_of({})

    def test_gathering_counts_nothing_missing_as_passed(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            self.manifest(folder)
            answers = self.passes()
            answers["light"] = {"answer": "fail", "what": "screen too dim"}
            answers["shape"] = {"answer": "pass"}
            self.write(folder, "monitor", answers)
            got = verify.gather(folder)
            self.assertFalse(got["passed"])
            self.assertIn("monitor / light: screen too dim", got["fails"])
            self.assertIn("lamp: no verdict", got["missing"])
            self.assertIn("monitor / shape: passed without saying what was seen", got["missing"])
            self.write(folder, "monitor", self.passes())
            self.write(folder, "lamp", self.passes())
            self.assertTrue(verify.gather(folder)["passed"])
            (folder / "verdict_lamp.json").write_text("not json")
            self.assertFalse(verify.gather(folder)["passed"])

    def test_a_verifier_is_trusted_only_if_it_catches_the_spoiled_pack(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            self.manifest(folder, expected_fails=list(verify.SPOILED))
            for name in ("monitor", "lamp"):
                self.write(folder, name, self.passes())
            got = verify.gather(folder)
            self.assertFalse(got["calibration"]["trusted"])
            for name in ("monitor", "lamp"):
                answers = self.passes()
                for key in ("light", "place"):
                    answers[key] = {"answer": "fail", "what": "much darker and shifted"}
                self.write(folder, name, answers)
            got = verify.gather(folder)
            self.assertTrue(got["calibration"]["trusted"])
            self.assertFalse(got["passed"])

    def test_a_pack_holds_a_row_for_each_time(self):
        work = paths.repo_root() / "renders" / "_checks" / f"verifytest_{uuid.uuid4().hex[:8]}"
        work.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, work, True)
        from PIL import Image
        Image.fromarray(np.full((360, 640, 3), 120, np.uint8)).save(work / "a.png")
        made = verify.pack(work / "a.png", work / "a.png", {"things": {"box": {"box": [0.2, 0.2, 0.6, 0.6]}}}, work / "pack",
                           spoiled=True)
        self.assertEqual(made["expected_fails"], list(verify.SPOILED))
        self.assertTrue((work / "pack" / "box.png").is_file())
        self.assertEqual(made["things"]["box"]["numbers"]["brightness"][1] < made["things"]["box"]["numbers"]["brightness"][0], True)


if __name__ == "__main__":
    unittest.main()
