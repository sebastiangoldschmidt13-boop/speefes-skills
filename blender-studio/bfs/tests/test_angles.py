"""The angle check finds a planted turn, move and size, and says nothing about a thing that sits right."""
import unittest

import _env  # noqa: F401

from bfs import angles

CAM = {"pos": (2.0, -3.0, 1.2), "look": (0.0, 0.0, 0.8), "lens": 35.0}


def monitor(turn=0.0, right=0.0, up=0.0, scale=1.0):
    """A screen 0.5 wide, 0.4 high, 0.28 deep, facing -Y, its middle at (0.6, 0, 0.9), then changed as asked."""
    def quad(y):
        return [(0.35, y, 1.1), (0.85, y, 1.1), (0.85, y, 0.7), (0.35, y, 0.7)]
    front, back = angles.moved_face(quad(-0.14), quad(0.14), CAM, (turn, right, up, scale))
    return {"front": front, "back": back}


def reference(thing):
    return {"front": [angles.seen(CAM, p) for p in thing["front"]],
            "side": [angles.seen(CAM, thing["back"][1]), angles.seen(CAM, thing["back"][2])]}


class Faces(unittest.TestCase):
    def test_a_thing_that_sits_right_has_no_fault(self):
        built = monitor()
        row, faults = angles.check_thing("monitor", reference(built), built, CAM)
        self.assertEqual(faults, [])
        self.assertAlmostEqual(row["fix"]["turn_deg"], 0.0, delta=1.0)

    def test_a_planted_turn_move_and_size_are_solved(self):
        wanted = monitor(turn=24.0, right=0.08, up=0.03, scale=0.85)
        row, faults = angles.check_thing("monitor", reference(wanted), monitor(), CAM)
        fix = row["fix"]
        self.assertAlmostEqual(fix["turn_deg"], 24.0, delta=1.5)
        self.assertAlmostEqual(fix["right_m"], 0.08, delta=0.02)
        self.assertAlmostEqual(fix["up_m"], 0.03, delta=0.02)
        self.assertAlmostEqual(fix["scale"], 0.85, delta=0.03)
        self.assertIn("turn it +24 degrees", " ".join(faults))
        self.assertIn("too big", " ".join(faults))

    def test_a_read_turn_settles_what_the_picture_leaves_open(self):
        built = monitor(turn=-40.0)                                  # already turned as read: nothing more to do
        want = dict(reference(built), turn_guess=angles.face_angle(CAM, built["front"]))
        row, faults = angles.check_thing("monitor", want, built, CAM)
        self.assertEqual(faults, [])
        self.assertAlmostEqual(row["fix"]["turn_deg"], 0.0, delta=1.0)

    def test_a_face_that_was_never_recorded_is_not_passed(self):
        _, faults = angles.check_thing("lamp", reference(monitor()), {}, CAM)
        self.assertIn("not checked", faults[0])

    def test_lean_and_side(self):
        numbers = angles.quad_numbers([(0.1, 0.20), (0.3, 0.18), (0.3, 0.40), (0.1, 0.42)])
        self.assertGreater(numbers["roll"], 2.0)                 # climbs to the right


class People(unittest.TestCase):
    def test_which_way_a_face_looks(self):
        cam = {"pos": (0.0, -4.0, 1.0), "look": (0.0, 0.0, 1.0), "lens": 35.0}
        at = (0.0, 0.0, 1.0)
        self.assertAlmostEqual(angles.facing_deg(cam, (0.0, -1.0, 0.0), at), 0.0)
        self.assertAlmostEqual(abs(angles.facing_deg(cam, (0.0, 1.0, 0.0), at)), 180.0)
        self.assertAlmostEqual(angles.facing_deg(cam, (1.0, 0.0, 0.0), at), 90.0)       # toward the picture's right

    def test_head_place_size_body_line_and_facing(self):
        cam = {"pos": (0.0, -4.0, 1.0), "look": (0.0, 0.0, 1.0), "lens": 35.0}
        head = [(x, y, z) for x in (-0.2, 0.2) for y in (-0.2, 0.2) for z in (0.8, 1.2)]
        built = {"head": head, "axis": [(-0.8, 0.0, 0.6), (0.0, 0.0, 1.0)], "normal": (0.0, -1.0, 0.0), "at": (0.0, -0.2, 1.0)}
        pts = [angles.seen(cam, p) for p in head]
        box = [min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)]
        axis = [angles.seen(cam, p) for p in built["axis"]]
        right = {"head": box, "axis": axis, "facing_deg": 0}
        self.assertEqual(angles.check_thing("patient", right, built, cam)[1], [])
        wrong = {"head": [v + 0.08 for v in box], "axis": [axis[0], (axis[1][0], axis[1][1] + 0.2)], "facing_deg": 60}
        words = " ".join(angles.check_thing("patient", wrong, built, cam)[1])
        for expected in ("of the picture away", "body lies", "turn it +60 degrees"):
            self.assertIn(expected, words)

    def test_job_is_checked(self):
        with self.assertRaises(angles.AngleError):
            angles.check_job({"schema": angles.SCHEMA, "things": {"monitor": {"front": [[0, 0]]}}})
        with self.assertRaises(angles.AngleError):
            angles.check_job({"schema": angles.SCHEMA, "things": {"x": {}}})


if __name__ == "__main__":
    unittest.main()
