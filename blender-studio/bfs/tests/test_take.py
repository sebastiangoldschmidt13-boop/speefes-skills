"""One continuous take: smooth curves, camera limits, the sword anchors, limbs, effects and the commands."""
import _env  # noqa: F401
import json
import math
import tempfile
import unittest
from pathlib import Path

from bfs import deliver, take, take_fx

CODE = Path(__file__).resolve().parents[2]


def small(**changes):
    data = {"schema": take.SCHEMA, "code": "ABC", "version": 1, "fps": 30, "seconds": 2.0, "resolution": [320, 180],
            "assets": {"character": "a.blend", "set": "b.blend", "sword": "c.blend", "face_map": "d.json"},
            "camera": {"keys": [{"t": 0, "pos": [0, -4, 1], "look": [0, 0, 1], "lens": 35},
                                {"t": 2, "pos": [1, -3, 1], "look": [0, 0, 1], "lens": 50}]},
            "sword": [{"t": 0, "grip": [0, 0, 1], "aim": [0, 0, -1]}, {"t": 2, "grip": [0, 0, 1.5], "aim": [0, 0, 1]},
                      {"t": 1, "grip": [0, -0.5, 1.2], "aim": [0, -1, 0]}],
            "hands": {"R": [{"t": 0, "at": [0, 0, 1]}], "L": [{"t": 0, "at": [0, 0, 1]}]},
            "feet": {"R": [{"t": 0, "at": [0, 0, 0.1]}], "L": [{"t": 0, "at": [0, 0, 0.1]}]}}
    data["sword"].sort(key=lambda k: k["t"])
    data.update(changes)
    return data


SWORD = {"grip_z": 0.17, "base_z": 0.35, "tip_z": 1.1}


class Curves(unittest.TestCase):
    def test_monotone_passes_the_keys_holds_flat_and_never_overshoots(self):
        c = take.Curve([(0, 0.0), (1, 1.0), (2, 1.0), (3, 4.0)])
        self.assertAlmostEqual(c(1), 1.0)
        self.assertAlmostEqual(c(1.5), 1.0)
        values = [c(i / 100) for i in range(301)]
        self.assertTrue(all(b >= a - 1e-9 for a, b in zip(values, values[1:])))
        self.assertEqual((c(-5), c(9)), (0.0, 4.0))

    def test_natural_curve_has_no_corner_in_its_speed(self):
        c = take.Curve([(0, 0.0), (1, 3.0), (2, 1.0), (3, 2.0)], "natural")
        step = 1e-4
        for t in (1.0, 2.0):
            before = (c(t) - c(t - step)) / step
            after = (c(t + step) - c(t)) / step
            self.assertAlmostEqual(before, after, places=2)
            self.assertAlmostEqual(c(t), {1.0: 3.0, 2.0: 1.0}[t])

    def test_key_times_must_rise(self):
        with self.assertRaises(take.TakeError):
            take.Curve([(1, 0.0), (1, 2.0)])


class Partners(unittest.TestCase):
    def partner(self, **changes):
        data = {"name": "victim", "character": "e.blend", "face_map": "f.json",
                "hands": {"R": [{"t": 0, "at": [1, 0, 1]}], "L": [{"t": 0, "at": [1, 0, 1]}]},
                "feet": {"R": [{"t": 0, "at": [1, 0, 0.1]}], "L": [{"t": 0, "at": [1, 0, 0.1]}]},
                "body": {"turn": [{"t": 0, "v": 90}]}}
        data.update(changes)
        return data

    def test_a_partner_is_accepted_and_gets_its_own_body_on_the_same_clock(self):
        spec = take.validate(small(partners=[self.partner()], shutter=0.7, body={"turn": [{"t": 0, "v": 5}]}))
        own = take.partner_spec(spec, spec["partners"][0])
        self.assertEqual(own["body"]["turn"][0]["v"], 90)
        self.assertEqual(own["hands"]["R"][0]["at"], [1, 0, 1])
        self.assertEqual((own["fps"], own["seconds"], own["expressions"]), (30, 2.0, []))
        self.assertNotIn("partners", own)

    def test_bad_partners_and_shutters_are_refused(self):
        grabbing = self.partner(hands={"R": [{"t": 0, "at": [1, 0, 1], "grab": 1}], "L": [{"t": 0, "at": [1, 0, 1]}]})
        for bad in (small(partners=[{"character": "e.blend"}]), small(partners=self.partner()),
                    small(partners=[grabbing]), small(shutter=2)):
            with self.assertRaises(take.TakeError):
                take.validate(bad)


class Camera(unittest.TestCase):
    def test_a_gentle_move_passes_and_a_jump_is_caught(self):
        gentle = take.camera_path(small())
        self.assertEqual(len(gentle), 60)
        self.assertTrue(all(v["ok"] for v in take.smoothness(gentle, 30).values()))
        jumpy = take.camera_path(small(camera={"smooth_s": 0.0, "keys": [
            {"t": 0, "pos": [0, -4, 1], "look": [0, 0, 1]}, {"t": 1.0, "pos": [0, -4, 1], "look": [0, 0, 1]},
            {"t": 1.05, "pos": [6, -2, 1], "look": [0, 0, 1]}, {"t": 2, "pos": [6, -2, 1], "look": [0, 0, 1]}]}))
        report = take.smoothness(jumpy, 30)
        self.assertFalse(report["speed"]["ok"])
        self.assertFalse(report["accel"]["ok"])

    def test_bad_takes_are_refused(self):
        for bad in (small(schema="x"), small(camera={"keys": []}), small(sword=[]),
                    small(camera={"keys": [{"t": 0, "pos": [0, 0, 1], "look": [0, 0, 1]}] * 2})):
            with self.assertRaises(take.TakeError):
                take.validate(bad)

    def test_the_face_check_sees_what_is_in_front(self):
        view = {"pos": (0, -3, 1.5), "look": (0, 0, 1.5), "lens": 50}
        face = [(-0.2, -0.26, 1.35), (0.2, -0.26, 1.75)]
        self.assertTrue(take.crosses_face(view, [(0, -0.6, 1.55)], face))
        self.assertFalse(take.crosses_face(view, [(0, 0.8, 1.55)], face))          # behind the head
        self.assertFalse(take.crosses_face(view, [(0.9, -0.6, 1.55)], face))       # beside it


class SwordAndLimbs(unittest.TestCase):
    def test_anchors_sit_on_the_blade(self):
        states = take.sword_path(small())
        self.assertEqual(len(states), 60)
        tip = take.anchor("sword:tip", 1, states, SWORD)
        base = take.anchor("sword:base", 1, states, SWORD)
        self.assertAlmostEqual(tip[2], 1.0 - (1.1 - 0.17), places=5)
        self.assertAlmostEqual(base[2], 1.0 - (0.35 - 0.17), places=5)
        self.assertEqual(take.anchor("floor:1,2", 1, states, SWORD), (1.0, 2.0, 0.02))
        with self.assertRaises(take.TakeError):
            take.anchor("hand.R", 1, states, SWORD)

    def test_two_bone_reaches_and_keeps_its_lengths(self):
        middle, end = take.two_bone((0, 0, 1), (0.3, -0.2, 0.8), 0.28, 0.33, (-1, 0.5, 0))
        self.assertAlmostEqual(math.dist((0, 0, 1), middle), 0.28, places=5)
        self.assertAlmostEqual(math.dist(middle, end), 0.33, places=4)
        self.assertAlmostEqual(math.dist(end, (0.3, -0.2, 0.8)), 0.0, places=4)
        self.assertLess(middle[0], take.mul(take.add((0, 0, 1), end), 0.5)[0])     # bends toward the pole
        _, far = take.two_bone((0, 0, 0), (5, 0, 0), 0.28, 0.33, (0, 0, 1))
        self.assertAlmostEqual(math.dist((0, 0, 0), far), 0.61, places=3)

    def test_a_track_is_resampled_to_the_take(self):
        track = {"fps": 24, "frames": 25, "blink": [i / 24 for i in range(25)], "blinks": 1}
        out = take.resample_track(track, 30, 30)
        self.assertEqual((out["frames"], len(out["blink"]), out["blinks"]), (30, 30, 1))
        self.assertAlmostEqual(out["blink"][15], 0.5, places=3)


class Effects(unittest.TestCase):
    def test_effects_are_checked(self):
        with self.assertRaises(take_fx.EffectError):
            take_fx.check([{"kind": "strike", "from_s": 0, "for_s": 1}])
        with self.assertRaises(take_fx.EffectError):
            take_fx.check([{"kind": "snowstorm", "from_s": 0, "for_s": 1, "at": "floor:0,0"}])

    def test_a_strike_ends_on_its_anchors(self):
        effect = take_fx.check([{"kind": "strike", "from_s": 0, "for_s": 1, "from": "a", "to": "b"}])[0]
        strands, dropped = take_fx.strike(effect, 3, (0, 0, 5), (0.4, 0, 2))
        self.assertEqual(dropped, 0)
        self.assertEqual((strands[0][0][0], strands[0][0][-1]), ((0, 0, 5), (0.4, 0, 2)))

    def test_branches_over_the_face_are_reshaped_or_left_out(self):
        effect = take_fx.check([{"kind": "strike", "from_s": 0, "for_s": 1, "from": "a", "to": "b", "arcs": 9,
                                 "spread": 0.5}])[0]
        view = {"pos": (0, -3, 1.5), "look": (0, 0, 1.5), "lens": 50}
        face = [(-0.25, -0.26, 1.35), (0.25, -0.26, 1.75)]
        for frame in range(1, 20):
            strands, _ = take_fx.strike(effect, frame, (0.9, -0.5, 2.6), (0.7, -0.5, 0.2), view, face)
            self.assertFalse(any(take.crosses_face(view, s[0], face, 0.008) for s in strands))

    def test_floor_effects_stay_on_the_floor(self):
        items = take_fx.check([{"kind": "burst", "from_s": 0, "for_s": 1, "at": "x"},
                               {"kind": "cracks", "from_s": 0, "for_s": 1, "at": "x"},
                               {"kind": "debris", "from_s": 0, "for_s": 2, "at": "x"},
                               {"kind": "embers", "from_s": 0, "for_s": 2, "at": "x"}])
        strands, _ = take_fx.burst(items[0], 10, (0, 0, 0.02), 30)
        self.assertTrue(all(p[2] >= 0.014 for s, _ in strands for p in s))
        self.assertTrue(all(abs(p[2] - 0.012) < 1e-9 for s, _ in take_fx.cracks(items[1], (0, 0, 0)) for p in s))
        for track in take_fx.thrown(items[2], (0, 0, 0.05), 30, 60):
            self.assertTrue(all(pos[2] >= 0 for pos, _, _ in track.values()))
        self.assertTrue(take_fx.embers(items[3], (0, 0, 0), 30, 60))

    def test_ring_grows_and_fades(self):
        item = take_fx.check([{"kind": "ring", "from_s": 0, "for_s": 1, "at": "x"}])[0]
        first, last = take_fx.ring(item, 1, 30), take_fx.ring(item, 30, 30)
        self.assertLess(first[0], last[0])
        self.assertGreater(first[1], last[1])


class Files(unittest.TestCase):
    def test_names_follow_the_contract(self):
        files = take.names(small())
        self.assertEqual(files["scene"].name, "ABC_SC02_SH010_scene_v001.blend")
        self.assertEqual(files["video"]("final", "_epic").name, "ABC_take_v001_final_epic.mp4")

    def test_a_render_that_would_fill_the_disk_is_refused(self):
        with self.assertRaises(take.TakeError):
            take.need_space(CODE, 450, "final", floor=10_000)

    def test_missing_frames_and_the_encode(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "frame_0002.jpg").write_bytes(b"x")
            self.assertEqual(take.missing_frames(d, 3), [1, 3])
        command = take.encode_command("ffmpeg", "frames", 30, "a.wav", "out.mp4", "crisp", 10)
        text = " ".join(str(c) for c in command)
        self.assertIn("unsharp", text)
        self.assertIn("-crf 15", text)
        self.assertNotIn("noise", text)                                            # no grain on a crisp picture
        with self.assertRaises(take.TakeError):
            take.encode_command("ffmpeg", "frames", 30, None, "out.mp4", "pink")

    def test_quiet_sound_is_brought_to_the_target(self):
        self.assertEqual(take.gain_to_target(-21.8), 7.8)
        self.assertIsNone(take.gain_to_target(-70.0))                               # silence is not amplified
        self.assertIsNone(take.gain_to_target(None))
        command = " ".join(take.encode_command("ffmpeg", "frames", 30, "a.wav", "out.mp4", "crisp", 10, 7.8))
        self.assertIn("volume=7.8dB,alimiter=limit=0.84:level=false", command)
        self.assertNotIn("alimiter", " ".join(take.encode_command("ffmpeg", "frames", 30, None, "out.mp4", "crisp", 10, 7.8)))

    @unittest.skipUnless(Path(deliver.FFMPEG).is_file(), "no ffmpeg")
    def test_the_encode_runs(self):
        import subprocess

        import numpy as np

        from bfs import overlay
        with tempfile.TemporaryDirectory() as d:
            frames = Path(d)
            png = frames / "a.png"
            img = np.zeros((90, 160, 4), np.uint8)
            img[30:60, 50:110, :3], img[..., 3] = 220, 255
            png.write_bytes(overlay.png_bytes(img))
            for n in (1, 2, 3):
                subprocess.run([deliver.FFMPEG, "-n", "-v", "error", "-i", str(png),
                                str(frames / f"frame_{n:04d}.jpg")], check=True, capture_output=True, timeout=60)
            out = frames / "out.mp4"
            done = subprocess.run(take.encode_command(deliver.FFMPEG, frames, 30, None, out, "crisp", 3),
                                  capture_output=True, text=True, timeout=120)
            self.assertEqual(done.returncode, 0, done.stderr[-800:])
            self.assertTrue(out.stat().st_size > 0)

    def test_the_shipped_take_is_smooth(self):
        found = sorted((CODE / "projects" / "CINE" / "take").glob("CINE_take_v*.json"))
        if not found:
            self.skipTest("no take file")
        data = take.load(found[-1])
        report = take.smoothness(take.camera_path(data), data["fps"])
        self.assertTrue(all(v["ok"] for v in report.values()), json.dumps(report))


class FloorAnchor(unittest.TestCase):
    def test_where_the_blade_meets_the_floor(self):
        sword = {"grip_z": 0.17, "base_z": 0.36, "tip_z": 1.1}
        high = {"grip": (0.0, 0.0, 2.0), "aim": (0.0, 0.0, -1.0)}
        down = {"grip": (0.0, -1.0, 0.7), "aim": take.unit((0.1, 0.0, -1.0))}
        x, y, z = take.anchor("sword:floor", 1, [high, down], sword)
        self.assertAlmostEqual(z, 0.02)
        self.assertAlmostEqual(y, -1.0)
        self.assertAlmostEqual(x, 0.1 * (0.7 - 0.02), places=3)
        with self.assertRaises(take.TakeError):
            take.anchor("sword:floor", 1, [high, high], sword)


if __name__ == "__main__":
    unittest.main()
