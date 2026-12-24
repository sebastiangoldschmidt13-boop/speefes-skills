"""The finishing moves of a cut: fades, hits and shakes on single frames, and the edit file checks."""
import _env  # noqa: F401
import unittest

import numpy as np

from bfs import editfx


def edit(*effects):
    return {"schema": editfx.SCHEMA, "effects": list(effects)}


def grey(level=100):
    return np.full((72, 128, 3), level, np.uint8)


class EditFx(unittest.TestCase):
    def test_fades_run_from_black_and_back_to_black(self):
        effects = [{"kind": "fade_in", "first": 1, "last": 11}, {"kind": "fade_out", "first": 20, "last": 30}]
        self.assertEqual(editfx.process(grey(), effects, 1).max(), 0)
        self.assertEqual(int(editfx.process(grey(), effects, 6)[0, 0, 0]), 50)
        self.assertEqual(int(editfx.process(grey(), effects, 15)[0, 0, 0]), 100)
        self.assertEqual(editfx.process(grey(), effects, 30).max(), 0)
        self.assertEqual(editfx.process(grey(), effects, 40).max(), 0)

    def test_a_flash_dies_away_and_an_impact_frame_is_hard(self):
        flash = [{"kind": "flash", "at": 5, "frames": 4, "strength": 1.0}]
        first, later = editfx.process(grey(), flash, 5)[0, 0, 0], editfx.process(grey(), flash, 7)[0, 0, 0]
        self.assertEqual(int(first), 255)
        self.assertTrue(100 < int(later) < 255)
        self.assertEqual(int(editfx.process(grey(), flash, 9)[0, 0, 0]), 100)
        picture = grey(40)
        picture[:, 100:] = 220
        hard = editfx.process(picture, [{"kind": "impact", "at": 2, "frames": 2, "style": "ink"}], 2)
        self.assertEqual((int(hard[0, 0, 0]), int(hard[0, 120, 0])), (0, 255))
        turned = editfx.process(grey(), [{"kind": "impact", "at": 2, "frames": 1, "style": "invert"}], 2)
        self.assertEqual(int(turned[0, 0, 0]), 155)

    def test_a_shake_moves_the_picture_without_showing_an_edge_and_settles(self):
        shake = {"kind": "shake", "at": 3, "frames": 5, "px": 10}
        self.assertNotEqual(editfx.offset(shake, 3), (0, 0))
        self.assertEqual(editfx.offset(shake, 8), (0, 0))
        self.assertGreater(int(editfx.process(grey(), [shake], 3).min()), 90)

    def test_bad_edit_files_are_refused(self):
        for bad in ({"schema": "x"}, edit({"kind": "nope"}), edit({"kind": "flash", "at": 1}),
                    edit({"kind": "impact", "at": 1, "frames": 9, "style": "ink"}),
                    edit({"kind": "fade_in", "first": 9, "last": 3})):
            with self.assertRaises(editfx.EditError):
                editfx.validate(bad)
        with self.assertRaises(editfx.EditError):
            editfx.validate(edit({"kind": "fade_out", "first": 90, "last": 99}), total=80)


if __name__ == "__main__":
    unittest.main()
