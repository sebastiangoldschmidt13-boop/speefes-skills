"""The status board reads files only: take versions, the newest clip report, frames rendered, and says what is next."""
import _env  # noqa: F401
import json
import os
import tempfile
import unittest
from pathlib import Path

from bfs import shotstatus as st


def build(root: Path):
    """projects/REMA with takes v001 and v003, two clip reports for v001, a scene, 2 of 4 frames rendered."""
    take_dir, check_dir = root / "projects" / "REMA" / "take", root / "projects" / "REMA" / "check"
    take_dir.mkdir(parents=True)
    check_dir.mkdir()
    for v in ("001", "003"):
        (take_dir / f"REMA_take_v{v}.json").write_text("{}", encoding="utf-8")
    old = check_dir / "clip_v001.json"
    old.write_text(json.dumps({"exit": 0, "faults": [], "not_run": []}), encoding="utf-8")
    os.utime(old, (1_000_000, 1_000_000))
    (check_dir / "clip_v001_02.json").write_text(json.dumps(
        {"exit": 1, "faults": [{"check": "clipping"}, {"check": "motion"}], "not_run": ["x"],
         "clipping_seen": {"seen": 1, "hidden": 1}}), encoding="utf-8")
    (check_dir / "clip_v0010.json").write_text(json.dumps({"exit": 0}), encoding="utf-8")      # another version: not v001
    (root / "scene.blend").write_bytes(b"x")
    (root / "final").mkdir()
    (root / "check").mkdir()
    for k in (1, 2):
        (root / "final" / f"frame_{k:04d}.jpg").write_bytes(b"x")
    return take_dir / "REMA_take_v001.json"


class Status(unittest.TestCase):
    def test_take_names_and_newer_versions(self):
        self.assertEqual(st.take_id("projects/REMA/take/REMA_take_v336.json"), ("REMA", 336))
        self.assertEqual(st.take_id("a_take_v1.json"), (None, None))
        with tempfile.TemporaryDirectory() as folder:
            take = build(Path(folder))
            self.assertEqual(st.newer_takes(take), [3])
            self.assertEqual(st.newer_takes(take.with_name("REMA_take_v003.json")), [])

    def test_the_newest_clip_report_of_that_version_only(self):
        with tempfile.TemporaryDirectory() as folder:
            take = build(Path(folder))
            latest = st.latest_clip_report(take)
            self.assertEqual(latest.name, "clip_v001_02.json")           # v0010 is another take, v001 plain is older
            facts = st.clip_facts(latest)
            self.assertEqual((facts["exit"], facts["faults"], facts["camera_not_blocked"], facts["camera_blocked"]), (1, 2, 1, 1))
            self.assertEqual(st.clip_facts(None), {"report": None})

    def test_a_row_says_what_is_next_and_never_guesses(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            take = build(root)
            resolve = lambda segment: {"scene": root / "scene.blend", "frames": lambda preset: root / preset}
            segment = {"shots": [1], "film_first": 1, "film_last": 4, "take": str(take), "take_first": 1}
            row = st.row_for(0, segment, resolve)
            self.assertEqual((row["scene"], row["rendered"], row["newer_in_project"]), (True, (2, 4), [3]))
            self.assertIn("render 2 frames", row["next"])
            self.assertEqual(row["stale"], 0)                                  # the frames were written after the scene
            os.utime(root / "scene.blend", (4_000_000_000, 4_000_000_000))      # the scene is rebuilt later
            again = st.row_for(0, segment, resolve)
            self.assertEqual(again["stale"], 2)
            self.assertIn("2 frames are older than the scene (possibly stale)", again["next"])
            self.assertFalse(any("newer" in n for n in row["next"]))        # a higher number is another shot, not advice
            self.assertIn("clip check: 2 faults", row["next"])
            self.assertIn("REMA v1", st.table([row]))
            lost = st.row_for(0, {**segment, "take": str(root / "projects" / "REMA" / "take" / "REMA_take_v002.json")},
                              lambda s: (_ for _ in ()).throw(OSError("no take")))
            self.assertIsNone(lost["scene"])
            self.assertIn("not clip-checked", lost["next"])               # nothing found is not "fine"
            self.assertIn("?", st.table([lost]))

    def test_black_parts_notes_and_missing_takes(self):
        black = st.row_for(2, {"shots": [], "film_first": 5, "film_last": 9, "black": True})
        self.assertEqual(black["next"], [])
        self.assertIn("black", st.table([black]))
        none = st.row_for(3, {"shots": [3], "film_first": 10, "film_last": 12, "take": None})
        self.assertEqual(none["next"], ["no take: this part has no take yet"])
        flagged = st.row_for(4, {"shots": [4], "film_first": 1, "film_last": 2, "take": "x/REMA_take_v500.json",
                                 "note": "NOT READY: shows the wrong crowd"}, lambda s: (_ for _ in ()).throw(KeyError("s")))
        self.assertIn("its own note says it is not ready", flagged["next"])

    def test_the_gate_and_the_diff_columns(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            take = build(root)
            reports = root / "gate"
            reports.mkdir()
            (reports / "REMA_take_v001.json").write_text(json.dumps(
                {"rules": [{"id": "hands", "status": "fail"}, {"id": "floor", "status": "pass"}]}), encoding="utf-8")
            diff = root / "diff.json"
            diff.write_text(json.dumps({"rows": [{"segment": 0, "score": 0.81, "verdict": "far"}]}), encoding="utf-8")
            segments = [{"shots": [1], "film_first": 1, "film_last": 4, "take": str(take)}]
            rows = st.run(segments, reports=reports, diff=diff,
                          resolve=lambda s: {"scene": root / "scene.blend", "frames": lambda preset: root / preset})
            self.assertEqual(rows[0]["gate"], "1 failed")
            self.assertEqual(rows[0]["diff"], {"score": 0.81, "verdict": "far"})
            self.assertIn("0.81 far", st.table(rows))
            with self.assertRaises(st.LoopError):
                st.run(segments, shots={9})
            bad = root / "bad.json"
            bad.write_text("[]", encoding="utf-8")
            with self.assertRaises(st.LoopError):
                st.run(segments, diff=bad)


if __name__ == "__main__":
    unittest.main()
