"""Cinematic shorts: effects numbers, grades, beat plans, music and the build steps."""
import _env  # noqa: F401
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from bfs import beats, cinematic, deliver, grade, music, naming, overlay, vfx

CODE = Path(__file__).resolve().parents[2]


def effects(*items):
    return {"schema": vfx.SCHEMA, "fps": 24, "effects": list(items)}


class Effects(unittest.TestCase):
    def test_arcs_run_from_start_to_end_and_change_each_frame(self):
        item = vfx.validate(effects({"kind": "lightning", "at": [0, 0, 1], "to": [1, 0, 0], "arcs": 4}))["effects"][0]
        a, b = vfx.arcs(item, (0, 0, 1), (1, 0, 0), 3), vfx.arcs(item, (0, 0, 1), (1, 0, 0), 4)
        self.assertEqual(len(a), 4)
        self.assertEqual((a[0][0][0], a[0][0][-1]), ((0, 0, 1), (1, 0, 0)))
        self.assertNotEqual(a[0][0], b[0][0])
        self.assertEqual(a, vfx.arcs(item, (0, 0, 1), (1, 0, 0), 3))

    def test_sparks_fall_and_stay_above_the_floor(self):
        item = vfx.validate(effects({"kind": "sparks", "at": [0, 0, 1], "count": 20, "for_s": 1.5}))["effects"][0]
        tracks = vfx.particles(item, (0, 0, 1), 24)
        self.assertEqual(len(tracks), 20)
        for track in tracks:
            frames = sorted(track)
            self.assertTrue(all(track[f][0][2] >= 0.009 for f in frames))
            if len(frames) > 20:
                self.assertLess(track[frames[-1]][0][2], 1.6)

    def test_flash_starts_full_and_ends(self):
        item = vfx.validate(effects({"kind": "flash", "at": [0, 0, 1], "for_s": 0.5, "power": 100}))["effects"][0]
        first, last = vfx.frames_of(item, 24)
        self.assertEqual(vfx.flash_energy(item, first, 24), 100)
        self.assertEqual(vfx.flash_energy(item, last + 1, 24), 0)

    def test_bad_effects_are_refused(self):
        for bad in ({"kind": "rain", "at": [0, 0, 0]}, {"kind": "sparks"}, {"kind": "flash", "at": "hand.R", "power": -1}):
            with self.assertRaises(vfx.VfxError):
                vfx.validate(effects(bad))


class Grades(unittest.TestCase):
    def test_every_grade_builds_a_chain(self):
        for gid, g in grade.load()["grades"].items():
            graph = grade.chain(g, flash=(1, 4))
            self.assertTrue(graph.startswith("[0:v]") and graph.endswith("[out]"), gid)

    @unittest.skipUnless(Path(deliver.FFMPEG).is_file(), "no ffmpeg")
    def test_every_grade_runs_through_ffmpeg(self):
        with tempfile.TemporaryDirectory() as d:
            frames = Path(d) / "f"
            frames.mkdir()
            img = np.zeros((90, 160, 4), np.uint8)
            img[..., 0], img[30:60, 60:100, :3], img[..., 3] = 40, 230, 255
            for n in (1, 2):
                (frames / f"frame_{n:04d}.png").write_bytes(overlay.png_bytes(img))
            for gid, g in grade.load()["grades"].items():
                out = Path(d) / gid
                out.mkdir()
                done = subprocess.run(grade.command(deliver.FFMPEG, frames, out, g, flash=(1, 2)), capture_output=True,
                                      text=True, timeout=120)
                self.assertEqual(done.returncode, 0, f"{gid}: {done.stderr[-600:]}")
                self.assertEqual(len(list(out.glob("*.png"))), 2, gid)


    @unittest.skipUnless(Path(deliver.FFMPEG).is_file(), "no ffmpeg")
    def test_one_picture_is_graded_into_renders_only(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(grade.GradeError):
                grade.still(Path(d) / "a.png", Path(d) / "b.png", "clean")


class Beats(unittest.TestCase):
    def test_cuts_fall_on_beats_and_the_order_holds(self):
        p = beats.plan(beats.load("action-short"), 128, 20)
        beat = 60 / 128
        done = 0
        for shot in p["shots"]:
            self.assertEqual(shot["start_frame"], round(done * beat * 24) + 1)
            done += shot["beats"]
        roles = [s["role"] for s in p["shots"]]
        self.assertLess(roles.index("drop"), roles.index("stop"))
        self.assertLess(roles.index("stop"), roles.index("hit"))
        self.assertEqual(roles[-1], "black")
        self.assertAlmostEqual(p["seconds"], 20, delta=1.5)

    def test_a_short_one_is_not_padded(self):
        p = beats.plan(beats.load("action-short"), 128, 8)
        self.assertEqual(len(p["shots"]), 10)

    def test_bad_values_are_refused(self):
        with self.assertRaises(beats.BeatError):
            beats.plan(beats.load("action-short"), 20, 10)
        with self.assertRaises(beats.BeatError):
            beats.load("nothing")


class Music(unittest.TestCase):
    def test_the_stop_is_silent_and_the_hit_is_loud(self):
        p = beats.plan(beats.load("action-short"), 128, 12)
        x = music.render(p)
        self.assertAlmostEqual(len(x) / music.RATE, p["seconds"], places=2)
        self.assertLessEqual(float(np.abs(x).max()), 0.891)
        a, b = p["stop_s"][0]
        self.assertEqual(float(np.abs(x[int((a + 0.05) * 48000):int((b - 0.01) * 48000)]).max()), 0.0)
        rms = lambda t0, t1: float(np.sqrt(np.mean(x[int(t0 * 48000):int(t1 * 48000)] ** 2)))
        self.assertGreater(rms(p["hit_s"][0], p["hit_s"][0] + 0.3), 2 * rms(0.1, p["drop_s"] - 0.2))


class Shorts(unittest.TestCase):
    def make(self, folder, shots):
        plan = beats.plan(beats.load("action-short"), 128, 12)
        (folder / "beats.json").write_text(json.dumps(plan), encoding="utf-8")
        short = {"schema": cinematic.SCHEMA, "code": "ABC", "plan": str(folder / "beats.json"), "folder": str(folder),
                 "character": "main:roblox", "shots": shots}
        (folder / "short.json").write_text(json.dumps(short), encoding="utf-8")
        return folder / "short.json"

    def test_steps_per_shot_kind(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.make(Path(d), {"3": {"object": "library/props/OBJ-002_sword_v001.blend"},
                                       "9": {"animation": {"steps": []},
                                             "vfx": [{"kind": "flash", "at": [0, 0, 1]}]}})
            short = cinematic.load(path)
            labels = [s[0] for s in cinematic.steps(short, 3, short["beat_plan"]["shots"][2])]
            self.assertEqual(labels, ["stage", "render", "grade"])
            hit = cinematic.steps(short, 9, short["beat_plan"]["shots"][8])
            self.assertEqual([s[0] for s in hit], ["plan", "animate", "effects data", "effects", "stage", "render",
                                                   "grade"])
            stage = json.loads(hit[4][3])
            self.assertTrue(stage["glow_halo"])
            self.assertEqual(hit[6][2][4], "1:5")                   # the hit shot flashes
            mood = cinematic.steps(short, 1, short["beat_plan"]["shots"][0])
            self.assertEqual([s[0] for s in mood][:2], ["plan", "mood"])
            self.assertEqual(len(cinematic.build(short, only={1, 3}, dry_run=True, log=lambda s: None)), 0)

    def test_a_mood_plays_on_an_animation(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.make(Path(d), {"5": {"animation": {"steps": []},
                                             "mood": {"ranges": [{"from_s": 0, "to_s": 9, "mood": "angry"}]}}})
            short = cinematic.load(path)
            found = cinematic.steps(short, 5, short["beat_plan"]["shots"][4])
            self.assertEqual([s[0] for s in found],
                             ["plan", "animate", "face plan", "mood", "stage", "render", "grade"])
            files = cinematic.names(short, 5)
            animate, face, mood, stage = found[1][2], json.loads(found[2][3]), found[3][2], json.loads(found[4][3])
            self.assertEqual(animate[animate.index("--clip-out") + 1], str(files["clip"]))
            self.assertEqual(face["base"], str(files["clip"]))
            self.assertEqual(mood[mood.index("--blend") + 1], str(files["anim"]))   # the held prop is in that file
            self.assertEqual(stage["subject"]["blend"], str(files["acted"]))
            for key in ("clip", "face", "acted"):
                self.assertTrue(naming.SHOT_FILE_RE.match(files[key].name), files[key].name)

    def test_until_stage_never_renders(self):
        with tempfile.TemporaryDirectory() as d:
            short = cinematic.load(self.make(Path(d), {"2": {"mood": {}}}))
            seen = []
            cinematic.build(short, only={2}, dry_run=True, log=seen.append, until="stage")
            self.assertEqual([line.split()[-1] for line in seen], ["plan", "mood", "stage"])

    def test_a_close_up_keeps_the_top_of_a_big_head(self):
        short = {"face_map": "main:minecraft"}
        mapped = cinematic.repo_path(cinematic.models.resolve("main:minecraft", "face_map"))
        face = json.loads(mapped.read_text(encoding="utf-8"))
        head_top = face["head_box"][1][2]
        close = cinematic.face_region(short, "CU")
        self.assertGreater(close["top_z_m"], head_top)
        self.assertAlmostEqual(cinematic.face_region(short, "CU", -0.05)["top_z_m"], close["top_z_m"] - 0.05, places=3)
        self.assertLess(cinematic.face_region(short, "ECU")["top_z_m"], head_top)
        self.assertIsNone(cinematic.face_region(short, "MS"))

    def test_still_frames_show_the_effect(self):
        slot = {"frames": 40}
        self.assertEqual(cinematic.still_frames(slot, {}), [26])
        self.assertEqual(cinematic.still_frames(slot, {"vfx": [{"from_s": 0.0, "for_s": 0.4}]}), [6, 26])
        self.assertEqual(cinematic.still_frames(slot, {}, [0.0, 0.5, 2.0]), [1, 20, 40])

    def test_a_stopped_render_resumes_in_a_new_folder(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d) / "ABC_SC01_SH070_render_v001"
            self.assertEqual(cinematic.frame_folder(base, 3), base)
            base.mkdir()
            (base / "frame_0001.png").write_bytes(b"x")                      # stopped after one frame
            second = base.with_name(base.name + "_r2")
            self.assertEqual(cinematic.frame_folder(base, 3), second)
            second.mkdir()
            (second / "frame_0001.png").write_bytes(b"x")
            (second / "frame_0003.png").write_bytes(b"x")                    # finished
            self.assertEqual(cinematic.frame_folder(base, 3), second)

    def test_feelings_never_outlast_the_shot(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.make(Path(d), {"8": {"mood": {"ranges": [{"from_s": 0, "to_s": 9, "mood": "angry"}]}}})
            short = cinematic.load(path)
            slot = short["beat_plan"]["shots"][7]
            plan = json.loads(cinematic.steps(short, 8, slot)[0][3])
            self.assertLessEqual(plan["ranges"][0]["to_s"], plan["seconds"])

    def test_mistakes_are_refused(self):
        with tempfile.TemporaryDirectory() as d:
            for shots in ({"99": {}}, {"1": {"mood": {}, "object": "x.blend"}},
                          {"1": {"animation": {}, "object": "x.blend"}}, {"1": {"grade": "pink"}}):
                with self.assertRaises(cinematic.ShortError):
                    cinematic.load(self.make(Path(d), shots))


if __name__ == "__main__":
    unittest.main()
