"""Unit tests of the animation guard's pure logic: each fault planted in made-up measurements, clean data, the repair
plan, and the before/after comparison. No Blender here (the Blender side is proved by running it on real files)."""

import copy
import math
import unittest

import _env  # noqa: F401

from bfs import animguard as ag

HIPS = {"a": (0.0, 0.0, 0.9), "b": (0.0, 0.0, 1.1), "r": 0.15}
REST = {
    "hips": HIPS,
    "chest": {"a": (0.0, 0.0, 1.1), "b": (0.0, 0.0, 1.4), "r": 0.16},
    "head": {"a": (0.0, 0.0, 1.45), "b": (0.0, 0.0, 1.75), "r": 0.12},
    "upper_arm.L": {"a": (0.3, 0.0, 1.35), "b": (0.3, 0.0, 1.0), "r": 0.05},
    "forearm.L": {"a": (0.3, 0.0, 1.0), "b": (0.3, 0.0, 0.7), "r": 0.04},
    "hand.L": {"a": (0.3, 0.0, 0.7), "b": (0.3, 0.0, 0.6), "r": 0.04},
    "thigh.L": {"a": (0.1, 0.0, 0.9), "b": (0.1, 0.0, 0.5), "r": 0.07},
    "shin.L": {"a": (0.1, 0.0, 0.5), "b": (0.1, 0.0, 0.1), "r": 0.05},
    "foot.L": {"a": (0.1, 0.0, 0.08), "b": (0.1, -0.12, 0.04), "r": 0.04},
}
PARENTS = {"hips": None, "chest": "hips", "head": "chest", "upper_arm.L": "chest", "forearm.L": "upper_arm.L",
           "hand.L": "forearm.L", "thigh.L": "hips", "shin.L": "thigh.L", "foot.L": "shin.L"}
IDENTITY = (1.0, 0.0, 0.0, 0.0)


def posed(overrides=None, dz=0.0, rot=None):
    """One frame: every rest bone, moved by overrides (a, b pairs), dropped by dz, with its lowest point."""
    bones = {}
    for std, cap in REST.items():
        a, b = cap["a"], cap["b"]
        if overrides and std in overrides:
            a, b = overrides[std]
        a = (a[0], a[1], a[2] + dz)
        b = (b[0], b[1], b[2] + dz)
        bones[std] = {"a": a, "b": b, "rot": list((rot or {}).get(std, IDENTITY)),
                      "low": round(min(a[2], b[2]) - cap["r"], 6), "c": [round(a[0], 6), round(a[1], 6)]}
    low = min(bones.values(), key=lambda p: p["low"])
    return {"bones": bones, "body_low": low["low"], "lowest": next(k for k, v in bones.items() if v is low)}


def measure(frames, rest=None, floor=0.0, forward=(0.0, -1.0, 0.0), parents=None):
    rest = copy.deepcopy(REST if rest is None else rest)
    data = [{"frame": i + 1, **frame} for i, frame in enumerate(frames)]
    return {"schema": ag.SCHEMA, "frames": [1, len(frames)], "floor": floor, "forward": list(forward),
            "rig": {}, "missing": [], "parents": parents or {k: PARENTS.get(k) for k in rest},
            "rest": {k: {"a": v["a"], "b": v["b"], "r": v["r"]} for k, v in rest.items()},
            "frames_data": data}


def still(n=10, **kw):
    return [posed(**kw) for _ in range(n)]


def kinds(report):
    return sorted({f["kind"] for f in report["findings"]})


def find(report, kind):
    return [f for f in report["findings"] if f["kind"] == kind]


class Geometry(unittest.TestCase):
    def test_segment_distance(self):
        self.assertAlmostEqual(ag.segment_distance((0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0)), 1.0)
        self.assertAlmostEqual(ag.segment_distance((0, 0, 0), (1, 0, 0), (0.5, -1, 0), (0.5, 1, 0)), 0.0)
        self.assertAlmostEqual(ag.segment_distance((0, 2, 0), (0, 2, 0), (0, 0, 0), (0, 1, 0)), 1.0)

    def test_capsule_depth_and_excess(self):
        one = {"a": (0, 0, 0), "b": (0, 0, 1), "r": 0.1}
        two = {"a": (0.15, 0, 0), "b": (0.15, 0, 1), "r": 0.1}
        self.assertAlmostEqual(ag.capsule_depth(one, two), 0.05)
        self.assertAlmostEqual(ag.excess_depth(one, two, two, one), 0.0)   # overlap already at rest: not a fault
        far = {"a": (1, 0, 0), "b": (1, 0, 1), "r": 0.1}
        self.assertLess(ag.capsule_depth(one, far), 0)

    def test_turn_angle(self):
        q = (math.cos(math.radians(45)), 0.0, 0.0, math.sin(math.radians(45)))
        self.assertAlmostEqual(ag.turn_deg(IDENTITY, q), 90.0, places=4)
        self.assertAlmostEqual(ag.turn_deg(q, q), 0.0)

    def test_bend_offset_of_straight_leg_is_zero(self):
        off, length = ag.bend_offset((0, 0, 1), (0, 0, 0.5), (0, 0, 0))
        self.assertAlmostEqual(ag._len(off), 0.0)
        self.assertAlmostEqual(length, 1.0)


class Names(unittest.TestCase):
    def test_standard_rig_maps_to_itself(self):
        mapped, missing = ag.resolve_names(["root", "hips", "chest", "head", "upper_arm.L", "foot.R"])
        self.assertEqual(mapped["hips"], "hips")
        self.assertIn("forearm.L", missing)

    def test_roblox_rig_has_no_chest_or_neck(self):
        names = ["HumanoidRootPart", "LowerTorso", "UpperTorso", "Head", "LeftUpperArm", "LeftLowerArm", "LeftHand",
                 "LeftUpperLeg", "LeftLowerLeg", "LeftFoot"]
        mapped, missing = ag.resolve_names(names)
        self.assertEqual(mapped["hips"], "LowerTorso")
        self.assertEqual(mapped["spine"], "UpperTorso")
        self.assertIn("chest", missing)
        self.assertIn("neck", missing)
        self.assertEqual(mapped["thigh.L"], "LeftUpperLeg")

    def test_rigify_deform_names(self):
        names = ["root", "DEF-spine", "DEF-spine.002", "DEF-spine.004", "DEF-spine.005", "DEF-spine.006",
                 "DEF-upper_arm.L", "DEF-thigh.R"]
        mapped, _ = ag.resolve_names(names)
        self.assertEqual(mapped["hips"], "DEF-spine")
        self.assertEqual(mapped["head"], "DEF-spine.006")
        self.assertNotIn("thigh.R", mapped)            # split DEF limbs are not mapped: their joints are not ours


class Clean(unittest.TestCase):
    def test_standing_still_has_no_faults(self):
        report = ag.judge(measure(still(12)))
        self.assertEqual(report["findings"], [], report["findings"])
        self.assertEqual(report["counts"], {})

    def test_clean_motion_with_gentle_turns_passes(self):
        frames = []
        for i in range(12):
            angle = math.radians(2.0 * i)                      # 2 degrees a frame, smooth
            frames.append(posed(rot={"upper_arm.L": (math.cos(angle / 2), math.sin(angle / 2), 0.0, 0.0)}))
        self.assertEqual(ag.judge(measure(frames))["findings"], [])


class Faults(unittest.TestCase):
    def test_hand_eight_cm_inside_head_is_found(self):
        frames = still(10)
        for f in frames[3:7]:                                   # the hand moves into the head, 8 cm off its axis
            f["bones"]["hand.L"]["a"] = (0.08, 0.0, 1.6)
            f["bones"]["hand.L"]["b"] = (0.08, 0.0, 1.55)
        report = ag.judge(measure(frames))
        hits = find(report, "inside")
        pair = [h for h in hits if set(h["bones"]) == {"hand.L", "head"}]
        self.assertEqual(len(pair), 1, hits)
        self.assertEqual(pair[0]["bones"][0], "hand.L")         # the limb is named first: it is the one at fault
        self.assertAlmostEqual(pair[0]["value"], 0.08, delta=0.005)
        self.assertEqual(pair[0]["frames"], [4, 5, 6, 7])
        self.assertIn("hand.L is about 8 cm inside head", pair[0]["text"])      # capsules: said to be approximate

    def test_block_parts_are_judged_on_their_mesh(self):
        frames = still(6)
        for f in frames:                                         # capsules would say deep inside; the mesh says not
            f["bones"]["hand.L"]["a"] = (0.08, 0.0, 1.6)
            f["bones"]["hand.L"]["b"] = (0.08, 0.0, 1.55)
            f["overlaps"] = [{"a": "hand.L", "b": "head", "d": 0.02}]
        data = dict(measure(frames), solid_bones=["hand.L", "head"])
        self.assertFalse([h for h in find(ag.judge(data), "inside") if set(h["bones"]) == {"hand.L", "head"}])
        frames[2]["overlaps"] = [{"a": "head", "b": "hand.L", "d": 0.08}]
        hits = [h for h in find(ag.judge(dict(measure(frames), solid_bones=["hand.L", "head"])), "inside")
                if set(h["bones"]) == {"hand.L", "head"}]
        self.assertEqual((hits[0]["frames"], hits[0]["bones"][0]), ([3], "hand.L"))
        self.assertIn("8 cm inside head", hits[0]["text"])
        self.assertIn("measured on the mesh", hits[0]["text"])

    def test_upper_arm_five_cm_inside_chest_is_found(self):
        frames = still(10)
        for f in frames[2:6]:
            f["bones"]["upper_arm.L"]["a"] = (0.16, 0.0, 1.35)  # 0.16 from the chest axis: 5 cm into the chest
            f["bones"]["upper_arm.L"]["b"] = (0.16, 0.0, 1.0)
        hits = [h for h in find(ag.judge(measure(frames)), "inside") if set(h["bones"]) == {"upper_arm.L", "chest"}]
        self.assertEqual(len(hits), 1)
        self.assertAlmostEqual(hits[0]["value"], 0.05, delta=0.005)

    def test_touching_at_rest_is_not_a_fault(self):
        rest = copy.deepcopy(REST)
        rest["upper_arm.L"] = {"a": (0.2, 0.0, 1.35), "b": (0.2, 0.0, 1.0), "r": 0.05}   # touches the chest at rest
        frames = still(8, overrides={"upper_arm.L": ((0.2, 0.0, 1.35), (0.2, 0.0, 1.0))})
        report = ag.judge(measure(frames, rest=rest))
        self.assertEqual(find(report, "inside"), [])

    def test_sunk_body_is_found_with_depth(self):
        frames = [posed(dz=-0.05) for _ in range(8)]
        report = ag.judge(measure(frames))
        sunk = find(report, "sunk")
        self.assertEqual(len(sunk), 1)
        self.assertAlmostEqual(sunk[0]["value"], 0.05, places=3)

    def test_hovering_body_is_found(self):
        report = ag.judge(measure([posed(dz=0.2) for _ in range(8)]))
        self.assertIn("hover", kinds(report))

    def test_pop_is_found_on_the_frame_it_happens(self):
        frames = []
        for i in range(10):
            ang = math.radians(90.0 if i >= 4 else 0.0)            # frame 5 onwards: 90 degrees, in one frame
            frames.append(posed(rot={"forearm.L": (math.cos(ang / 2), math.sin(ang / 2), 0, 0)}))
        pops = find(ag.judge(measure(frames)), "pop")
        self.assertEqual([p["frames"] for p in pops], [[5]])
        self.assertEqual(pops[0]["bones"], ["forearm.L"])

    def test_jitter_is_found(self):
        frames = []
        for i in range(12):
            ang = math.radians(3.0 if i % 2 == 0 else -3.0)
            frames.append(posed(rot={"thigh.L": (math.cos(ang / 2), math.sin(ang / 2), 0, 0)}))
        self.assertIn("jitter", kinds(ag.judge(measure(frames))))

    def test_slide_of_planted_foot_is_found(self):
        frames = still(8)
        for i, f in enumerate(frames):
            f["bones"]["foot.L"]["c"] = [0.05 * i, 0.0]          # foot on the floor, moving 5 cm a frame
        slides = find(ag.judge(measure(frames)), "slide")
        self.assertEqual(len(slides), 1)
        self.assertEqual(slides[0]["bones"], ["foot.L"])
        self.assertEqual(slides[0]["frames"], [2, 3, 4, 5, 6, 7, 8])

    def test_knee_bending_backwards_is_found(self):
        frames = still(8)
        for f in frames[2:5]:
            f["bones"]["thigh.L"]["b"] = (0.1, 0.1, 0.5)       # the knee moves to the back (rest bend is forward)
            f["bones"]["shin.L"]["a"] = (0.1, 0.1, 0.5)
        back = find(ag.judge(measure(frames)), "knee_backwards")
        self.assertEqual(len(back), 1)
        self.assertEqual(back[0]["frames"], [3, 4, 5])

    def test_knee_pushed_out_to_the_side_is_found(self):
        frames = still(8)
        for f in frames[2:5]:
            f["bones"]["thigh.L"]["b"] = (0.4, 0.0, 0.5)       # the knee splays 30 cm out
            f["bones"]["shin.L"]["a"] = (0.4, 0.0, 0.5)
        splay = find(ag.judge(measure(frames)), "knee_splayed")
        self.assertEqual(len(splay), 1)
        self.assertGreater(splay[0]["value"], 0.25)

    def test_missing_chest_is_reported_not_passed(self):
        rest = copy.deepcopy(REST)
        del rest["chest"]
        m = measure(still(6), rest=rest)
        m["missing"] = ["chest"]
        report = ag.judge(m)
        self.assertTrue(any("chest" in n for n in report["not_checked"]), report["not_checked"])


class TurnedBody(unittest.TestCase):
    """The bend side turns with the body: a turned character's forward knee is not backwards, its backward knee is."""

    TURN_180 = (0.0, 0.0, 0.0, 1.0)          # 180 degrees about Z

    def _turned(self, knee_y):
        frames = still(8)
        for f in frames:
            f["body"] = self.TURN_180
        for f in frames[2:5]:
            f["bones"]["thigh.L"]["b"] = (0.1, knee_y, 0.5)
            f["bones"]["shin.L"]["a"] = (0.1, knee_y, 0.5)
        m = measure(frames)
        m["rest_body"] = (1.0, 0.0, 0.0, 0.0)
        return ag.judge(m)

    def test_forward_knee_on_a_turned_body_is_not_a_fault(self):
        # rest forward is -Y; turned 180 degrees, forward is +Y, so a knee at +Y is forward
        report = self._turned(knee_y=0.1)
        self.assertEqual(find(report, "knee_backwards"), [], report["findings"])

    def test_backward_knee_on_a_turned_body_is_a_fault(self):
        report = self._turned(knee_y=-0.1)               # -Y is now behind the turned body
        back = find(report, "knee_backwards")
        self.assertEqual(len(back), 1)
        self.assertEqual(back[0]["frames"], [3, 4, 5])


class Snap(unittest.TestCase):
    def test_planted_foot_jumping_in_one_frame_is_a_snap_not_a_slide(self):
        frames = still(8)
        for f in frames[3:]:
            f["bones"]["foot.L"]["c"] = [0.22, 0.0]     # from 0.10 to 0.22: a 12 cm step between frames 3 and 4
        report = ag.judge(measure(frames))
        snaps = find(report, "snap")
        self.assertEqual(len(snaps), 1, report["findings"])
        self.assertEqual(snaps[0]["frames"], [4])
        self.assertEqual(find(report, "slide"), [])


class Plan(unittest.TestCase):
    def test_inside_is_pushed_by_turning_the_part_parent(self):
        frames = still(10)
        for f in frames[3:7]:
            f["bones"]["hand.L"]["a"] = (0.08, 0.0, 1.6)
            f["bones"]["hand.L"]["b"] = (0.08, 0.0, 1.55)
        m = measure(frames)
        report = ag.judge(m)
        plan = ag.plan_from(report, m)
        head = [p for p in plan["push"] if p["block"] == "head"]
        self.assertEqual(head, [{"limb": "hand.L", "block": "head", "turn": "forearm.L", "frames": [4, 5, 6, 7]}])
        # the same hand is also 12 cm into the chest at 8 cm off the axis: that push is planned too
        self.assertTrue(any(p["block"] == "chest" for p in plan["push"]))

    def test_hover_and_knee_have_no_automatic_repair(self):
        frames = still(8)
        m = measure(frames)
        report = {"findings": [{"kind": "hover", "bones": ["head"], "frames": [1], "text": "x", "value": 0.2,
                                "unit": "m"},
                               {"kind": "knee_backwards", "bones": ["thigh.L", "shin.L"], "frames": [2],
                                "text": "y", "value": 0.0, "unit": "m"}]}
        plan = ag.plan_from(report, m)
        self.assertEqual({r["kind"] for r in plan["not_repaired"]}, {"hover", "knee_backwards"})
        self.assertTrue(all(r["reason"] for r in plan["not_repaired"]))

    def test_sunk_becomes_a_lift(self):
        m = measure([posed(dz=-0.05) for _ in range(6)])
        plan = ag.plan_from(ag.judge(m), m)
        self.assertEqual(plan["lift"], [{"frames": [1, 2, 3, 4, 5, 6]}])


class Verdict(unittest.TestCase):
    def _report(self, *findings):
        return {"findings": list(findings), "counts": {}}

    def _f(self, kind, bones, frames):
        return {"kind": kind, "bones": bones, "frames": frames, "text": kind}

    def test_repair_counts_only_when_recheck_is_clean(self):
        before = self._report(self._f("inside", ["hand.L", "head"], [4, 5]))
        after = self._report()
        before["counts"], after["counts"] = {"inside": 1}, {}
        verdict = ag.compare(before, after)
        self.assertEqual(len(verdict["repaired"]), 1)
        self.assertEqual(verdict["still"], [])

    def test_fix_that_does_not_help_is_not_repaired(self):
        before = self._report(self._f("inside", ["hand.L", "head"], [4, 5]))
        after = self._report(self._f("inside", ["hand.L", "head"], [4, 5]))
        before["counts"], after["counts"] = {"inside": 1}, {"inside": 1}
        verdict = ag.compare(before, after)
        self.assertEqual(verdict["repaired"], [])
        self.assertEqual(len(verdict["still"]), 1)

    def test_new_fault_after_fix_is_introduced_not_hidden(self):
        before = self._report(self._f("pop", ["forearm.L"], [5]))
        after = self._report(self._f("slide", ["foot.L"], [5, 6, 7]))
        before["counts"], after["counts"] = {"pop": 1}, {"slide": 1}
        verdict = ag.compare(before, after)
        self.assertEqual(len(verdict["repaired"]), 1)
        self.assertEqual([f["kind"] for f in verdict["introduced"]], ["slide"])

    def test_body_fault_on_another_lowest_part_is_still_the_same_fault(self):
        before = self._report(self._f("sunk", ["foot.R"], [2, 3]))
        after = self._report(self._f("sunk", ["foot.L"], [2, 3]))
        before["counts"], after["counts"] = {"sunk": 1}, {"sunk": 1}
        self.assertEqual(len(ag.compare(before, after)["still"]), 1)

    def test_different_bone_is_not_the_same_finding(self):
        before = self._report(self._f("pop", ["forearm.L"], [5]))
        after = self._report(self._f("pop", ["hand.R"], [5]))
        before["counts"], after["counts"] = {"pop": 1}, {"pop": 1}
        self.assertEqual(len(ag.compare(before, after)["repaired"]), 1)


class Frames(unittest.TestCase):
    def test_frames_argument(self):
        self.assertEqual(ag._frames_arg("3:9"), (3, 9))
        self.assertIsNone(ag._frames_arg(None))
        with self.assertRaises(ag.AnimGuardError):
            ag._frames_arg("9:3")

    def test_schema_is_checked(self):
        with self.assertRaises(ag.AnimGuardError):
            ag.judge({"schema": "other", "frames_data": [], "rest": {}})


if __name__ == "__main__":
    unittest.main()
