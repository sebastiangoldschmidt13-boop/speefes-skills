"""The video reviewer finds planted faults and stays quiet about a clean film, planned cuts and planned lightning."""
import math
import subprocess
import tempfile
import unittest
from pathlib import Path

import _env  # noqa: F401
import numpy as np

from bfs import deliver, qa_video, review

W, H = 320, 180


def canvas(seed, frames):
    """A calm textured world, wider than the picture, to pan over."""
    rng = np.random.default_rng(seed)
    small = rng.integers(40, 190, (H // 6 + 1, (W + frames * 2) // 6 + 2)).astype(np.float32)
    big = np.repeat(np.repeat(small, 6, 0), 6, 1)[:H, : W + frames * 2]
    blur = (big + np.roll(big, 1, 0) + np.roll(big, 1, 1) + np.roll(big, 2, 1) + np.roll(big, 2, 0)) / 5
    return blur


def film(frames=30, seed=1, speed=1):
    world = canvas(seed, frames * speed)
    return np.stack([world[:, i * speed: i * speed + W] for i in range(frames)])


def rgb(grey):
    return np.repeat(np.clip(grey, 0, 255).astype(np.uint8)[..., None], 3, 2)


def words(findings, severity=None):
    return " | ".join(f["what"] for f in findings if severity in (None, f["severity"]))


class Time(unittest.TestCase):
    def test_a_clean_panning_film_is_quiet(self):
        self.assertEqual(review.temporal(film()), [])

    def test_a_black_frame_pops(self):
        frames = film()
        frames[9] = 0
        found = review.temporal(frames)
        self.assertIn("one-frame pops", words(found, "bug"))
        self.assertIn(10, found[0]["frames"])

    def test_a_part_that_flashes_for_one_frame(self):
        frames = film()
        frames[14, 40:60, 100:140] = 255
        found = review.temporal(frames)
        self.assertIn("part of the picture flashes", words(found, "bug"))

    def test_a_repeated_frame_stutters(self):
        frames = film()
        frames[19] = frames[18]
        self.assertIn("repeated frames", words(review.temporal(frames), "bug"))

    def test_a_still_shot_is_a_quality_note(self):
        frames = np.repeat(film(1), 20, 0)
        found = review.temporal(frames)
        self.assertIn("nothing moves", words(found, "quality"))
        self.assertEqual(words(found, "bug"), "")

    def test_flicker_is_found(self):
        frames = film(speed=2)
        for i in range(8, 15, 2):
            frames[i] = frames[i] + 3.0
        self.assertIn("flickers", words(review.temporal(frames), "bug"))

    def test_planned_cuts_and_lightning_are_not_faults(self):
        frames = np.concatenate([film(15, 1), film(15, 9)])
        frames[7:9] += 30
        found = review.temporal(frames, cuts=[16], light=[8, 9, 10])
        self.assertEqual(words(found, "bug"), "")

    def test_a_cut_nobody_planned(self):
        frames = np.concatenate([film(15, 1), film(15, 9)])
        self.assertIn("no cut is planned", words(review.temporal(frames), "bug"))


class Pictures(unittest.TestCase):
    def run_pictures(self, frames, **kw):
        return review.picture_findings([rgb(f) for f in frames], **kw)[0]

    def test_clean(self):
        self.assertEqual(words(self.run_pictures(film(8)), "bug"), "")

    def test_fireflies_vanish_real_highlights_stay(self):
        frames = film(8)
        for y, x in ((30, 40), (90, 200), (120, 260)):
            frames[3, y, x] = 255
        self.assertIn("3 fireflies", words(self.run_pictures(frames), "bug"))
        steady = film(8)
        steady[:, 60, 70] = 255                                   # a lamp that stays
        self.assertNotIn("firefl", words(self.run_pictures(steady)))
        corner = film(8)
        for i in range(8):                                        # a bright sharp thing moving two pixels a frame
            corner[i, 50:52, 100 + 2 * i: 102 + 2 * i] = 255
        self.assertNotIn("firefl", words(self.run_pictures(corner)))

    def test_black_and_magenta(self):
        pictures = [rgb(f) for f in film(6)]
        pictures[2] = np.zeros_like(pictures[2])
        pictures[4] = pictures[4].copy()
        pictures[4][20:60, 20:60] = (255, 0, 255)
        found = words(review.picture_findings(pictures)[0], "bug")
        self.assertIn("black frames at 3", found)
        self.assertIn("magenta at 5", found)

    def test_grain(self):
        noisy = film(5) + np.random.default_rng(3).normal(0, 12, (5, H, W))
        self.assertIn("grain", words(self.run_pictures(noisy), "quality"))

    def test_banding_is_told_from_a_smooth_ramp(self):
        ramp = np.tile(np.linspace(20, 90, W, dtype=np.float32), (H, 1))
        stepped = np.floor(ramp / 6) * 6
        dithered = ramp + np.random.default_rng(1).uniform(-1.2, 1.2, ramp.shape)
        self.assertGreater(review.banding(rgb(stepped))[0], review.LIMITS["banding_share"])
        self.assertLess(review.banding(rgb(dithered))[0], review.LIMITS["banding_share"])

    def test_blocks(self):
        smooth = film(1)[0]
        blocked = np.repeat(np.repeat(smooth[::8, ::8], 8, 0), 8, 1)[:H, :W]
        self.assertGreater(review.blockiness(blocked), review.LIMITS["blocky_ratio"])
        self.assertLess(review.blockiness(np.tile(np.linspace(0, 200, W), (H, 1))), review.LIMITS["blocky_ratio"])

    def test_look_against_a_reference(self):
        ours = {"contrast": 40.0, "sharpness": 10.0, "grain": 0.5, "colour": 0.3, "pure_black": 0.0,
                "burnt_white": 0.0, "motion": 1.0}
        theirs = dict(ours, contrast=180.0, sharpness=90.0)
        found = words(review.look_findings(ours, theirs), "quality")
        self.assertIn("flat picture", found)
        self.assertIn("softer than the reference", found)
        self.assertEqual(review.look_findings(theirs, theirs), [])


def spec(shots, seconds=2.0, **extra):
    return dict({"fps": 30, "seconds": seconds, "camera": {"smooth_s": 0.0, "shots": shots}}, **extra)


def shot(from_s, pos, look=(0.0, 0.0, 1.0), to=None, lens=35.0):
    keys = [{"t": from_s, "pos": list(pos), "look": list(look), "lens": lens},
            {"t": from_s + 1.0, "pos": list(to or pos), "look": list(look), "lens": lens}]
    return {"from_s": from_s, "in": {"type": "cut"}, "keys": keys}


class Camera(unittest.TestCase):
    def test_a_cut_to_nearly_the_same_view_is_a_jump_cut(self):
        same = spec([shot(0.0, (0, -4, 1), to=(0, -3.9, 1)), shot(1.0, (0.1, -4, 1), to=(0.1, -3.9, 1))])
        self.assertIn("jump cut", words(review.camera_findings(same), "quality"))
        turned = spec([shot(0.0, (0, -4, 1), to=(0, -3.9, 1)), shot(1.0, (4, 0, 1), to=(3.9, 0, 1))])
        self.assertNotIn("jump cut", words(review.camera_findings(turned)))

    def test_shake_and_lens_jumps(self):
        base = spec([shot(0.0, (0, -4, 1))], seconds=1.0)
        path = [{"pos": (0.02 * (i % 2), -4, 1), "look": (0, 0, 1), "lens": 35.0 + (10 if i == 12 else 0),
                 "fstop": 4.0, "shot": 0, "whip": 0.0, "flash": 0.0} for i in range(30)]
        found = words(review.camera_findings(base, path), "bug")
        self.assertIn("shakes back and forth", found)
        self.assertIn("lens jumps", found)

    def test_head_out_of_the_picture_or_cut(self):
        view = {"pos": (0, -4, 1), "look": (0, 0, 1), "lens": 35.0}

        def head(x, z=1.0):
            corners = [(x - 0.25, 0, z - 0.25), (x + 0.25, 0, z - 0.25), (x - 0.25, 0, z + 0.25), (x + 0.25, 0, z + 0.25)]
            return corners + [(x, 0, z)]
        self.assertEqual(review.head_findings([view], [head(0.0)]), [])
        self.assertIn("out of the picture", words(review.head_findings([view], [head(9.0)]), "bug"))
        self.assertIn("cuts the head", words(review.head_findings([view], [head(2.0)]), "quality"))

    def test_blur_and_the_scene_facts(self):
        self.assertEqual(review.blur_pixels(50, 2.0, 3.0, 3.0, 1920), 0.0)
        self.assertGreater(review.blur_pixels(85, 1.4, 2.0, 3.5, 1920), review.LIMITS["focus_blur_px"])
        rows = [{"frame": 4, "focus_blur_px": 9.0, "focus_m": 1.0, "face_m": 3.0, "near_m": 0.02, "near_of": "lamp",
                 "hidden_face": 0.8, "hidden_by": ["curtain"], "blocker_share": 0.4, "blocker_by": ["post"]}]
        found = review.scene_findings({"frames": rows, "missing_images": ["skin.png"]})
        self.assertIn("out of focus", words(found, "bug"))
        self.assertIn("2 cm from lamp", words(found, "bug"))
        self.assertIn("covers the face", words(found, "quality"))
        self.assertIn("curtain", words(found, "quality"))
        self.assertIn("missing texture", words(found, "bug"))
        calm = [{"frame": 1, "focus_blur_px": 0.4, "near_m": 1.0, "hidden_face": 0.0, "blocker_share": 0.0}]
        self.assertEqual(review.scene_findings({"frames": calm}), [])

    def test_planned_light_changes_come_from_the_take(self):
        keys = [{"t": t, "scale": 4.0 if 0.5 <= t < 0.6 else 1.0} for t in (0.0, 0.467, 0.5, 0.567, 0.6, 2.0)]
        plan = review.planned(spec([shot(0.0, (0, -4, 1)), shot(1.0, (4, 0, 1))], set_lights={"lamp": keys}))
        self.assertEqual(plan["cuts"], [31])
        self.assertTrue(any(14 <= f <= 20 for f in plan["light"]))
        self.assertFalse(any(f > 40 for f in plan["light"]))


class CutsAgainstReference(unittest.TestCase):
    def pictures(self, jump):
        world = np.random.default_rng(5).integers(0, 255, (90, 160)).astype(np.uint8)
        world = np.repeat(np.repeat(world, 6, 0), 6, 1)
        return [rgb(world[100:460, 100 + (jump if i >= 5 else 0): 740 + (jump if i >= 5 else 0)]) for i in range(10)]

    def test_a_jump_where_the_reference_runs_on(self):
        steady, jumping = self.pictures(0), self.pictures(40)
        found = review.jump_findings(jumping, steady, [6], 30, 30)
        self.assertIn("camera jumps at 6", words(found, "bug"))
        self.assertEqual(review.jump_findings(steady, steady, [6], 30, 30), [])
        self.assertEqual(review.jump_findings(jumping, jumping, [6], 30, 30), [])      # the reference cuts there too

    def test_motion_is_measured(self):
        first, second = self.pictures(0)[0], self.pictures(40)[7]
        moved = qa_video.picture_motion(first, second)
        self.assertAlmostEqual(moved["shift"][0], -40 / 640, places=2)
        self.assertAlmostEqual(moved["scale"], 1.0, places=2)
        other = np.random.default_rng(99).integers(0, 255, first.shape).astype(np.uint8)
        self.assertFalse(qa_video.same_view(first, other))


class File(unittest.TestCase):
    GOOD = {"video": {"pix_fmt": "yuv420p", "width": 1920, "height": 1080, "fps": 30.0, "duration": 2.0, "frames": 60,
                      "bit_rate": 12_000_000}, "audio": {"channels": 2, "duration": 2.0}}

    def test_a_good_file_is_quiet(self):
        take = spec([shot(0.0, (0, -4, 1))], resolution=[1920, 1080])
        self.assertEqual(review.encode_findings(self.GOOD, take, {"lufs": -14.0, "true_peak_db": -1.5}), [])

    def test_faults_of_the_file_and_sound(self):
        take = spec([shot(0.0, (0, -4, 1))], resolution=[1920, 1080], seconds=3.0)
        bad = {"video": dict(self.GOOD["video"], bit_rate=900_000, pix_fmt="yuv444p"),
               "audio": {"channels": 1, "duration": 1.2}}
        found = review.encode_findings(bad, take, {"lufs": -22.0, "true_peak_db": 0.0}, [(0.5, 1.1)])
        for words_wanted in ("60 frames, the take has 90", "low bit rate", "pixel format", "mono", "sound lasts",
                             "loudness -22.0", "can clip", "silent gaps"):
            self.assertIn(words_wanted, words(found))
        self.assertIn("no sound", words(review.encode_findings(dict(self.GOOD, audio=None)), "bug"))

    def test_frames_out_of_order(self):
        small = film(12, speed=6)
        swapped = small.copy()
        swapped[[5, 6]] = swapped[[6, 5]]
        self.assertEqual(review.encode_against_frames(small, small), [])
        self.assertIn("do not line up", words(review.encode_against_frames(swapped, small), "bug"))

    def test_spans(self):
        self.assertEqual(review.spans([3, 1, 2, 7, 9, 10]), "1-3, 7, 9-10")

    @unittest.skipUnless(Path(deliver.FFMPEG).is_file(), "no ffmpeg")
    def test_a_real_file_is_read(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "clip.mp4"
            subprocess.run([deliver.FFMPEG, "-n", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=320x180:r=30:d=1",
                            "-f", "lavfi", "-i", "sine=f=440:r=48000:d=1", "-pix_fmt", "yuv420p", "-c:v", "libx264",
                            "-c:a", "aac", "-shortest", str(out)], check=True, capture_output=True, timeout=120)
            facts = review.probe(out)
            self.assertEqual((facts["video"]["width"], facts["video"]["frames"]), (320, 30))
            self.assertEqual(len(list(review.decode(out))), 30)
            self.assertEqual(review.silent_gaps(out), [])


if __name__ == "__main__":
    unittest.main()
