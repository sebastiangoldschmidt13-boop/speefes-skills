import json
import unittest
from pathlib import Path

import cv2
import numpy as np

import _env

from bfs import match, take as takes

SIZE = (480, 270)


def room(shift=0, lift=1.0, tint=(1.0, 1.0, 1.0)):
    """A made-up room: dark wall, lighter floor, a bright window and a coloured block, `shift` pixels to the right."""
    picture = np.full((270, 480, 3), 30, np.uint8)
    picture[170:] = (120, 105, 90)
    cv2.rectangle(picture, (60 + shift, 40), (150 + shift, 120), (235, 240, 255), -1)
    cv2.rectangle(picture, (260 + shift, 90), (340 + shift, 200), (200, 60, 40), -1)
    for x in range(0, 480, 24):
        cv2.line(picture, (x, 170), (x, 269), (90, 80, 70), 1)
    return np.clip(picture * lift * np.array(tint), 0, 255).astype(np.uint8)


def film(path, shots, fps=30):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, SIZE)
    for picture, count in shots:
        for _ in range(count):
            writer.write(cv2.cvtColor(picture, cv2.COLOR_RGB2BGR))
    writer.release()


# a head 0.5 m wide and 0.36 m high whose face looks toward -Y: four corners, then the middle
FACE = [(-0.25, -0.25, 1.35), (-0.25, -0.25, 1.71), (0.25, -0.25, 1.35), (0.25, -0.25, 1.71), (0.0, -0.25, 1.53)]


class Pictures(unittest.TestCase):
    def setUp(self):
        self.ref = match.measure_picture(room())

    def test_the_same_picture_is_near_in_everything(self):
        result = match.compare_pictures(self.ref, match.measure_picture(room()))
        self.assertGreater(result["score"], 99)
        self.assertEqual(result["advice"], [])
        self.assertTrue(result["near_copy"])

    def test_a_darker_picture_is_told_to_brighten(self):
        result = match.compare_pictures(self.ref, match.measure_picture(room(lift=0.45)))
        self.assertLess(result["parts"]["tone"], 80)
        self.assertTrue(any(w.startswith("brighten by") for _, w in result["advice"]))

    def test_a_blue_cast_is_told_to_warm_up(self):
        result = match.compare_pictures(self.ref, match.measure_picture(room(tint=(0.6, 0.8, 1.6))))
        self.assertLess(result["parts"]["colour"], 80)
        self.assertTrue(any(w.startswith("warmer") for _, w in result["advice"]))

    def test_moving_things_costs_layout(self):
        moved = match.compare_pictures(self.ref, match.measure_picture(room(shift=130)))
        self.assertLess(moved["parts"]["layout"], match.compare_pictures(self.ref, self.ref)["parts"]["layout"] - 20)

    def test_a_missing_lamp_is_named(self):
        dim = room()
        dim[40:121, 60:151] = 30
        advice = " ".join(w for _, w in match.advise(self.ref, match.measure_picture(dim)))
        self.assertIn("light source near 0.2", advice)


class Boxes(unittest.TestCase):
    def test_score_and_words_for_a_head_too_small_and_off_to_the_side(self):
        wanted, ours = [0.4, 0.3, 0.6, 0.7], [0.2, 0.4, 0.3, 0.6]
        self.assertEqual(match.subject_score(wanted, wanted), 100)
        self.assertLess(match.subject_score(wanted, ours), 40)
        self.assertEqual(match.subject_score(wanted, None), 0)
        words = " ".join(w for _, w in match.advise_box(wanted, ours))
        self.assertIn("0.50x", words)
        self.assertIn("right", words)

    def test_boxes_are_checked(self):
        self.assertEqual(match.box_of("0.1,0.2,0.3,0.4"), [0.1, 0.2, 0.3, 0.4])
        for bad in ("0.3,0.2,0.1,0.4", "1,2,3,4", "0.1,0.2,0.3"):
            with self.assertRaises(match.MatchError):
                match.box_of(bad)
        with self.assertRaises(match.MatchError):
            match.merge_boxes({"shots": [{"no": 1}]}, {"schema": match.BOXES, "shots": [{"no": 2}]})

    def test_a_box_moves_from_start_to_end_through_the_shot(self):
        shot = {"start_s": 0.0, "end_s": 1.0, "boxes": {"start": {"head": [0, 0, 0.2, 0.2]}, "end": {"head": [0.4, 0, 0.6, 0.2]}}}
        self.assertEqual(match.box_at(shot, 0.1), [0, 0, 0.2, 0.2])
        self.assertAlmostEqual(match.box_at(shot, 0.5)[0], 0.2)
        self.assertEqual(match.box_at(shot, 0.9), [0.4, 0, 0.6, 0.2])
        self.assertIsNone(match.box_at({"start_s": 0.0, "end_s": 1.0}, 0.5))

    def test_the_solved_camera_draws_the_head_in_the_box(self):
        for box, view, lens in (([0.4, 0.3, 0.6, 0.62], (0, 0), 50), ([0.06, 0.14, 0.42, 0.58], (35, 25), 70),
                                ([0.47, 0.41, 0.53, 0.5], (-40, -10), 28)):
            got = match.solve(FACE, box, view, lens)
            seen = match.head_box(got, FACE)
            for a, b in zip(match.centre_of(seen), match.centre_of(box)):
                self.assertAlmostEqual(a, b, delta=0.01)
            self.assertAlmostEqual(seen[3] - seen[1], box[3] - box[1], delta=0.01)


class Films(unittest.TestCase):
    def test_cut_times(self):
        perfect = match.cut_score([1.0, 2.0], [1.0, 2.0])
        self.assertEqual((perfect["score"], perfect["missing"], perfect["extra"]), (100.0, 0, 0))
        poor = match.cut_score([1.0, 2.0], [1.05, 3.0, 4.0])
        self.assertEqual((poor["missing"], poor["extra"]), (1, 2))
        self.assertLess(poor["score"], 40)

    def test_a_push_in_reads_as_zoom(self):
        base = room()
        frames = []
        for i in range(30):
            m = cv2.getRotationMatrix2D((240, 135), 0, 1 + i * 0.006)
            frames.append(cv2.warpAffine(base, m, SIZE))
        moved = match.motion(frames, 30)
        self.assertGreater(moved["zoom"], 0.05)
        still = match.motion([base] * 30, 30)
        self.assertLess(abs(still["zoom"]), 0.01)
        self.assertIn("push in", " ".join(w for _, w in match.motion_advice(moved, still)))

    def test_flashes_are_found_with_their_strength(self):
        bright = [0.2] * 30 + [0.4, 0.5, 0.35] + [0.2] * 30
        found = match.flashes(bright, 30)
        self.assertEqual(len(found), 1)
        self.assertAlmostEqual(found[0]["from_s"], 1.0, delta=0.01)
        self.assertAlmostEqual(found[0]["to_s"], 1.1, delta=0.01)
        self.assertAlmostEqual(found[0]["strength"], 2.5, delta=0.05)
        self.assertEqual(match.flashes([0.2] * 40, 30), [])

    def test_progress_says_nearer_or_further(self):
        entry = lambda a, b: {"per_shot": {"1": a, "2": b}, "parts": {"tone": a}}
        words = " | ".join(match.progress(entry(40, 60), entry(70, 50)))
        self.assertIn("nearer", words)
        self.assertIn("shot 2 60 -> 50", words)
        self.assertIn("tone: 40 -> 70", words)


class Take(unittest.TestCase):
    def take_of(self, keys_a, keys_b):
        return {"fps": 30, "seconds": 2.0, "camera": {"smooth_s": 0.0, "shots": [{"from_s": 0.0, "keys": keys_a},
                                                                                {"from_s": 1.0, "keys": keys_b}]}}

    def target_of(self, box_a, box_b):
        shot = lambda n, a, b, box: {"no": n, "start_s": a, "end_s": b, "boxes": {"start": {"head": box}}}
        return {"seconds": 2.0, "shots": [shot(1, 0.0, 1.0, box_a), shot(2, 1.0, 2.0, box_b)]}

    def test_the_frames_to_render_answer_the_reference_moments(self):
        spec = self.take_of([{"t": 0.0, "pos": [0, -3, 1.5], "look": [0, 0, 1.5], "lens": 50}],
                            [{"t": 1.0, "pos": [0, -3, 1.5], "look": [0, 0, 1.5], "lens": 50}])
        target = self.target_of([0, 0, 1, 1], [0, 0, 1, 1])
        self.assertEqual(match.frames_to_render(target, spec, 1), [16, 46])
        self.assertEqual(match.frames_to_render(target, spec, 3, {2}), [34, 46, 58])

    def test_framing_before_a_render(self):
        a, b = [0.4, 0.3, 0.6, 0.62], [0.1, 0.1, 0.3, 0.42]
        keys = lambda box, t: [dict(match.solve(FACE, box, (0, 0), 50), t=t)]
        good = self.take_of(keys(a, 0.0), keys(b, 1.0))
        report = {"fps": 30, "face_points": [FACE] * 60}
        result = match.framing(self.target_of(a, b), good, report)
        self.assertGreater(result["framing"], 95)
        self.assertEqual(result["fixes"], [])
        longer = self.target_of(a, b)
        longer["shots"].append({"no": 3, "start_s": 2.0, "end_s": 3.0, "boxes": {"start": {"head": a}}})
        part = match.framing(longer, good, report)
        self.assertEqual(part["covered"], "2 of 3 reference shots")
        self.assertEqual([s["no"] for s in part["shots"]], [1, 2])
        swapped = match.framing(self.target_of(b, a), good, report)
        self.assertLess(swapped["framing"], 50)
        self.assertTrue(swapped["fixes"])
        with self.assertRaises(match.MatchError):
            match.framing(self.target_of(a, b), good, {"face_points": [FACE] * 10})


class CameraMove(unittest.TestCase):
    def textured(self, seed):
        small = np.random.default_rng(seed).integers(0, 255, (45, 80)).astype(np.uint8)
        return np.repeat(np.repeat(small, 8, 0), 8, 1)

    def test_light_is_not_a_camera_cut(self):
        dim = (self.textured(1) * 0.5).astype(np.uint8)
        lit = np.clip(self.textured(1) * 0.5 + 60, 0, 255).astype(np.uint8)
        frames = [dim] * 10 + [lit] * 10 + [self.textured(2)] * 10
        shots = [{"no": n, "start_s": s} for n, s in ((1, 0.0), (2, 1.0), (3, 2.0))]
        match.mark_camera_cuts(shots, frames, 10)
        self.assertEqual([s.get("camera_cut") for s in shots], [None, False, True])
        self.assertEqual(match.camera_cuts(shots), [2.0])

    def test_a_wild_measurement_does_not_bend_the_move(self):
        track = [(i / 10, 1 + 0.01 * i, 0.0, 0.0) for i in range(20)]
        track[7] = (0.7, 3.0, 0.4, 0.0)
        scale, x, _ = match.smooth_track(track)(0.7)
        self.assertAlmostEqual(scale, 1.07, places=2)
        self.assertAlmostEqual(x, 0.0, places=2)

    def test_the_reference_move_is_carried_over_as_one_camera(self):
        def truth(t):
            far = 3.75 / (1 + 0.2 * t)
            return {"pos": (0.0, -0.25 - far, 1.53), "look": (0.0, -0.25, 1.53), "lens": 35.0}
        shot = {"no": 1, "start_s": 0.0, "end_s": 1.0,
                "boxes": {"start": {"head": match.head_box(truth(0.1), FACE)}, "end": {"head": match.head_box(truth(0.9), FACE)}}}
        keys, checks = match.follow(lambda t: (1 + 0.2 * t, 0.0, 0.0), [shot], [FACE] * 30, 30, 0.0, 1.0, 35.0, (0.0, 0.0))
        far = [takes.length(takes.sub(k["look"], k["pos"])) for k in keys]
        self.assertAlmostEqual(far[0] / far[-1], 1.2, places=2)
        self.assertTrue(all(c["score"] > 90 for c in checks), checks)
        left, _ = match.follow(lambda t: (1.0, -0.05 * t, 0.0), [shot], [FACE] * 30, 30, 0.0, 1.0, 35.0, (0.0, 0.0))
        self.assertGreater(left[-1]["pos"][0], left[0]["pos"][0])      # the picture slides left: the camera goes right

    def test_follow_refuses_a_real_cut(self):
        target = {"shots": [{"no": 1, "start_s": 0.0, "end_s": 1.0}, {"no": 2, "start_s": 1.0, "end_s": 2.0, "camera_cut": True}]}
        with self.assertRaises(match.MatchError):
            match.follow_take(target, "x.mp4", {"seconds": 2.0}, {}, [1, 2])


class PartOfAFilm(unittest.TestCase):
    def test_a_take_that_starts_later_answers_its_own_moments(self):
        spec = {"fps": 30, "seconds": 0.5, "film_first": 301, "camera": {"shots": [{"from_s": 0.0, "keys": []}]}}
        target = {"shots": [{"no": 1, "start_s": 0.0, "end_s": 1.0}, {"no": 2, "start_s": 10.0, "end_s": 10.5}]}
        self.assertEqual(match.offset_of(spec), 10.0)
        self.assertEqual(match.our_time(target["shots"][1], 10.25, [(0.0, 0.5)], True, 10.0), 0.25)
        self.assertEqual(match.frames_to_render(target, spec, 1), [9])      # shot 2's middle; shot 1 is not ours



class WholeRound(_env.TempRootsCase):
    def test_read_then_compare_our_frames_and_keep_history(self):
        ref = self._tmp / "ref.avi"
        film(ref, [(room(), 30), (room(shift=150, tint=(0.7, 1.0, 1.2)), 30)])
        target, pictures = match.read_reference(ref)
        self.assertEqual(len(target["shots"]), 2)
        self.assertAlmostEqual(target["shots"][1]["start_s"], 1.0, delta=0.05)
        self.assertEqual(len(pictures), 6)
        frames = self.repo / "renders" / "ours"
        frames.mkdir(parents=True)
        for shot in target["shots"]:
            for moment in shot["frames"]:
                number = int(round(moment["t"] * 30)) + 1
                match.write_picture(frames / f"frame_{number:04d}.jpg", pictures[moment["t"]])
        out = match.output_folder(self.repo / "renders" / "_checks" / "round1")
        result = match.compare(target, ref, match.Ours(frames, tuple(target["size"]), 30), out, tag="round1")
        self.assertEqual(result["verdict"], "near", result)
        self.assertEqual(result["shots_judged"], 2)
        self.assertTrue((out / "sheet.jpg").is_file() and (out / "shot_01.jpg").is_file())
        self.assertIn("reference footage", result.get("check", ""))      # the frames are the reference's own
        ours = match.Ours(frames, tuple(target["size"]), 30)
        moment = target["shots"][0]["frames"][0]["t"]
        self.assertIsNotNone(ours.at(moment))
        self.assertIsNone(ours.at(moment + 0.12))                     # a still of another moment does not answer
        only = match.output_folder(self.repo / "renders" / "_checks" / "round2")
        part = match.compare(target, ref, match.Ours(frames, tuple(target["size"]), 30), only, shot_list={1})
        self.assertEqual(part["verdict"], "not complete")
        ledger = self.repo / "projects" / "_match" / "x_history.jsonl"
        match.remember(ledger, match.entry_of(part, "now"))
        match.remember(ledger, match.entry_of(result, "later"))
        self.assertEqual([e["when"] for e in match.past(ledger)], ["now", "later"])
        with self.assertRaises(match.MatchError):
            match.output_folder(out)
        with self.assertRaises(match.MatchError):
            match.output_folder(self.repo / "projects" / "x")


if __name__ == "__main__":
    unittest.main()
