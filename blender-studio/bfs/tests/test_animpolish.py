"""animpolish: follow-through starts after the contact frame and never moves it; nothing crosses a cut; holds breathe."""
import math
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from bfs import animpolish as AP  # noqa: E402


def track(angles_deg):
    """Rotation about X per frame as quaternions."""
    a = np.radians(np.array(angles_deg, float))
    return np.stack([np.cos(a / 2), np.sin(a / 2), np.zeros_like(a), np.zeros_like(a)], 1)


def ang(q):
    return np.degrees(2 * np.arctan2(q[:, 1], q[:, 0]))


class T(unittest.TestCase):
    def test_contact_kept_and_overshoot_after(self):
        # a strike: 0 -> 90 deg in 3 frames, then a hold (contact at frame 4)
        a = [0, 0, 30, 60, 90] + [90] * 15
        q = {"RightLowerArm": track(a)}
        out = AP.polish_tracks(q, np.zeros(20, int), np.ones(20, bool), "r15")
        r = ang(out["RightLowerArm"])
        # drag smooths a little before the contact, but the contact frame stays within a few degrees
        self.assertLess(abs(r[4] - 90), 12)
        self.assertGreater(r[5:9].max(), 90.5)          # carries on past the pose
        self.assertLess(abs(r[-1] - 90), 1.0)           # and settles back

    def test_no_carry_across_cut(self):
        a = [0, 0, 30, 60, 90, 90, 90] + [0] * 8
        seg = np.array([0] * 7 + [1] * 8)
        q = {"RightLowerArm": track(a)}
        out = AP.polish_tracks(q, seg, np.ones(15, bool), "r15")
        r = ang(out["RightLowerArm"])
        self.assertLess(abs(r[7]), 1e-3)                # first frame of the next shot is untouched

    def test_hold_breathes(self):
        q = {"UpperTorso": track([10] * 60)}
        out = AP.polish_tracks(q, np.zeros(60, int), np.ones(60, bool), "r15")
        r = ang(out["UpperTorso"])
        self.assertLess(abs(r[3] - 10), 1e-3)           # not before 6 still frames
        self.assertGreater(np.ptp(r[20:]), 0.3)         # then a visible breath
        self.assertLess(np.ptp(r), 2.5)                 # but small


if __name__ == "__main__":
    unittest.main()
