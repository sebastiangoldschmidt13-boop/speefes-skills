import unittest

from bfs import lids

SKIN, WHITE, IRIS, HAIR = (1.0, 0.8, 0.59), (0.91, 0.9, 0.9), (0.36, 0.02, 0.55), (0.19, 0.13, 0.13)


def report(**change):
    """A report in which everything passes."""
    state = lambda name, blink, changed, **more: dict(
        {"name": name, "blink": blink, "tilt": 0.0, "lower": 0.0, "changed": changed, "outside": 0, "eye_left": None,
         "covered": None, "tone": None}, **more)
    out = {"type": "mesh",
           "states": [state("open", 0.0, 0), state("half", 0.5, 900), state("shut", 1.0, 2000, eye_left=0, tone=0.008)],
           "size": {side: {"over_m": 0.001, "short_m": 0.0} for side in lids.SIDES},
           "angles": [{"name": name, "open_changed": 0, "peek": 0} for name, _, _ in lids.ANGLES]}
    out.update(change)
    return out


class Keys(unittest.TestCase):
    def test_open_and_shut(self):
        self.assertEqual(lids.corner_drops(0.0, 0.0, 0.11, 0.12), (0.0, 0.0))
        self.assertEqual(lids.corner_drops(1.0, 0.0, 0.11, 0.12), (1.0, 1.0))

    def test_a_shut_eye_is_covered_whole_whatever_the_slant(self):
        for tilt in (-25.0, 25.0):
            self.assertEqual(lids.corner_drops(1.0, tilt, 0.11, 0.12), (1.0, 1.0))

    def test_anger_lowers_the_inner_corner_and_sorrow_the_outer(self):
        inner, outer = lids.corner_drops(0.3, 20.0, 0.11, 0.12)
        self.assertGreater(inner, outer)
        inner, outer = lids.corner_drops(0.3, -20.0, 0.11, 0.12)
        self.assertLess(inner, outer)

    def test_the_slant_never_leaves_the_eye(self):
        for blink in (0.0, 0.2, 0.9):
            for tilt in (-60.0, 60.0):
                self.assertTrue(all(0.0 <= v <= 1.0 for v in lids.corner_drops(blink, tilt, 0.2, 0.05)))

    def test_bad_values_are_refused(self):
        for args in ((0.5, 0.0, 0.0, 0.1), (float("nan"), 0.0, 0.1, 0.1), (0.5, 90.0, 0.1, 0.1)):
            with self.assertRaises(lids.LidError):
                lids.corner_drops(*args)

    def test_the_line_rides_on_the_edge_and_settles_only_when_shut(self):
        self.assertEqual(lids.line_settle(0.5, 0.5), 0.0)
        self.assertEqual(lids.line_settle(1.0, 0.2), 0.0)
        self.assertEqual(lids.line_settle(1.0, 1.0), 1.0)

    def test_a_lid_follows_the_shape_of_a_stepped_eye(self):
        got = lids.columns([[0.0, 0.0, 0.02, 0.10], [0.02, 0.0, 0.05, 0.10], [0.05, 0.0, 0.06, 0.08],
                            [0.09, 0.0, 0.1, 0.05]])
        self.assertEqual(got, [(0.0, 0.05, 0.0, 0.10), (0.05, 0.06, 0.0, 0.08), (0.09, 0.1, 0.0, 0.05)])

    def test_what_is_left_of_a_span(self):
        self.assertEqual(lids.spare_spans((0.0, 1.0), [(0.2, 0.4)]), [(0.0, 0.2), (0.4, 1.0)])
        self.assertEqual(lids.spare_spans((0.0, 1.0), [(-1.0, 2.0)]), [])

    def test_every_shape_key_gets_a_value(self):
        self.assertEqual(set(lids.key_values(0.4, 5.0, 0.2, 0.11, 0.12)), set(lids.KEYS))


class Looking(unittest.TestCase):
    def test_classes(self):
        for colour, want in ((WHITE, "eye"), (IRIS, "eye"), (SKIN, "skin"), (HAIR, "other"), (None, "none")):
            self.assertEqual(lids.classify(colour, [WHITE, IRIS], SKIN), want, colour)

    def test_depths_split_into_layers(self):
        got = lids.depth_groups([-0.225, -0.2531, -0.2283, -0.2531, -0.225])
        self.assertEqual([len(g) for g in got], [2, 1, 2])
        self.assertLess(got[0][0], got[-1][0])                 # front first

    def test_the_visible_eye_is_found_and_hair_is_left_out(self):
        cells = [(0.0, 0.0, 0.05, 0.05, "eye"), (0.05, 0.0, 0.1, 0.05, "eye"), (0.05, 0.05, 0.1, 0.1, "other"),
                 (0.5, 0.5, 0.6, 0.6, "eye")]                  # the last one is far away
        self.assertEqual(lids.visible_box(cells, [0.0, 0.0, 0.1, 0.1], [0.0, 0.0, 0.05, 0.1]), [0.0, 0.0, 0.1, 0.1])
        with self.assertRaises(lids.LidError):
            lids.visible_box([(0.0, 0.0, 0.1, 0.1, "other")], [0.0, 0.0, 0.1, 0.1])

    def test_the_iris_reaches_the_painted_edge_only_when_close(self):
        self.assertEqual(lids.snap_iris([0, 0.002, 1, 0.10], [0, 0.0, 1, 0.102]), [0, 0.0, 1, 0.102])
        self.assertEqual(lids.snap_iris([0, 0.02, 1, 0.08], [0, 0.0, 1, 0.1]), [0, 0.02, 1, 0.08])

    def test_clip(self):
        self.assertEqual(lids.clip([0, 0, 2, 2], [1, 1, 3, 3]), [1, 1, 2, 2])
        self.assertIsNone(lids.clip([0, 0, 1, 1], [2, 2, 3, 3]))

    def test_a_slanted_lid_hides_half(self):
        share = lids.covered_share([0, 0, 1, 1], (0, 0.0), (1, 1.0), 1.0)
        self.assertAlmostEqual(share, 0.5, places=2)
        self.assertAlmostEqual(lids.covered_share([0, 0, 1, 1], (0, 0.0), (1, 0.0), 1.0), 1.0, places=2)


class Judge(unittest.TestCase):
    def faults(self, data):
        return " | ".join(lids.judge(data)["faults"])

    def test_a_good_report_passes(self):
        self.assertTrue(lids.judge(report())["ok"], self.faults(report()))

    def test_each_fault_is_named(self):
        for edit, words in (
                (lambda r: r["states"][0].update(changed=20), "still shows"),
                (lambda r: r["states"][1].update(outside=3), "outside the eye"),
                (lambda r: r["states"][1].update(changed=0), "should show"),
                (lambda r: r["states"][2].update(eye_left=420), "pixels of the eye still show"),
                (lambda r: r["states"][2].update(tone=0.2), "off the skin"),
                (lambda r: r["size"]["L"].update(over_m=0.02), "past the eye"),
                (lambda r: r["size"]["R"].update(short_m=0.004), "short of the eye"),
                (lambda r: r["angles"][0].update(peek=500), "peek past the lid"),
                (lambda r: r["angles"][1].update(open_changed=9), "seen from right"),
                (lambda r: r.update(angles=[]), "turned views"),
                (lambda r: r["states"][2].update(changed=None), "not measured"),
                (lambda r: r.update(states=r["states"][:2]), "shut state")):
            data = report()
            edit(data)
            self.assertIn(words, self.faults(data))

    def test_an_empty_report_is_refused(self):
        with self.assertRaises(lids.LidError):
            lids.judge({"states": [], "size": {}})
        with self.assertRaises(lids.LidError):
            lids.limits_for("paper")

    def test_bone_lids_may_keep_a_margin(self):
        data = report(type="bone")
        data["size"]["L"]["over_m"] = 0.005
        self.assertTrue(lids.judge(data)["ok"])
        data = report()
        data["size"]["L"]["over_m"] = 0.005
        self.assertFalse(lids.judge(data)["ok"])


if __name__ == "__main__":
    unittest.main()
