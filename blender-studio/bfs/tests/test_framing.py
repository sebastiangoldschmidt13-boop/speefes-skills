"""The camera sees only the built scene: void, backs of surfaces and things in the lens."""
import _env  # noqa: F401
import unittest

from bfs import framing


def row(frame, void=0, back=0, near=0, culprits=None):
    return {"frame": frame, "rays": 1000, "void": void, "back": back, "near": near, "culprits": culprits or {}}


class Judge(unittest.TestCase):
    def test_a_clean_take_passes_and_small_slips_are_allowed(self):
        self.assertTrue(framing.judge([row(1), row(4, void=2, back=30)])["ok"])

    def test_each_fault_is_named_with_its_frames_and_object(self):
        report = framing.judge([row(1), row(4, void=80, culprits={"void: the world": 80}), row(7, void=90),
                                row(10), row(13, back=200, culprits={"back: wall": 200}), row(16, near=40)])
        text = " | ".join(report["faults"])
        self.assertIn("empty space beyond the scene in frames 4-7", text)
        self.assertIn("back of surfaces in frames 13", text)
        self.assertIn("front of the lens in frames 16", text)
        self.assertEqual(report["worst"]["void"]["frame"], 7)
        self.assertIn("back: wall", report["culprits"])

    def test_nothing_to_judge_is_an_error(self):
        with self.assertRaises(framing.FramingError):
            framing.judge([])

    def test_cut_frames_are_always_checked(self):
        spec = {"fps": 30, "seconds": 2.0, "camera": {"shots": [
            {"from_s": 0.0, "keys": []}, {"from_s": 1.0, "keys": []}]}}
        wanted = framing.sample_frames(spec, 10)
        for frame in (1, 30, 31, 60):
            self.assertIn(frame, wanted)
        with self.assertRaises(framing.FramingError):
            framing.sample_frames(spec, 0)


if __name__ == "__main__":
    unittest.main()
