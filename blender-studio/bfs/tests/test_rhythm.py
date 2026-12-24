"""The cut-rhythm check finds cuts, flashes, tiny shots and jump cuts."""
import unittest

import numpy as np

import _env  # noqa: F401

from bfs import rhythm


def shot(seed, frames, fps=30):
    base = np.random.default_rng(seed).integers(20, 220, (54, 96)).astype(np.uint8)
    return [base.copy() for _ in range(frames)]


class Rhythm(unittest.TestCase):
    def test_cuts_are_found_and_clean_rhythm_passes(self):
        film = np.array(shot(1, 30) + shot(2, 30) + shot(3, 45))
        got = rhythm.judge(film, 30)
        self.assertEqual(got["cuts"], [1, 31, 61])
        self.assertEqual(got["faults"], [])
        self.assertEqual(got["shots"], 3)

    def test_flash_tiny_shot_and_jump_cut(self):
        white = [np.full((54, 96), 255, np.uint8)] * 20
        film = np.array(shot(1, 30) + white + shot(2, 30))
        self.assertTrue(any("white" in f for f in rhythm.judge(film, 30, [1, 31, 51])["faults"]))
        tiny = np.array(shot(1, 30) + shot(2, 5) + shot(3, 30))
        self.assertTrue(any("only" in f for f in rhythm.judge(tiny, 30, [1, 31, 36])["faults"]))
        jump = np.array(shot(1, 30) + shot(1, 30))
        self.assertTrue(any("jump cut" in f for f in rhythm.judge(jump, 30, [1, 31])["faults"]))
        with self.assertRaises(rhythm.RhythmError):
            rhythm.judge(jump, 30, [5])


if __name__ == "__main__":
    unittest.main()
