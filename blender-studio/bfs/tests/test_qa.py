"""The quality gate's judgments on made-up facts (pure Python; the Blender collector is checked by running it)."""

import unittest

import _env  # noqa: F401

from bfs import qa


def facts(**change):
    base = {
        "armature": {"name": "rig", "bones": ["root", "hips", "head"], "has_action": True},
        "objects": [{"name": "body", "type": "MESH", "scale": [1, 1, 1]}],
        "per_frame": [{"frame": 1, "body_height_m": 1.8, "body_min_z_m": 0.0},
                      {"frame": 24, "body_height_m": 1.8, "body_min_z_m": -0.01}],
        "hidden": {"cape": [{"frame": 1, "inside_fraction": 0.1}]},
        "textures": [{"material": "skin", "image": "skin.png", "ok": True}],
        "largest_bone_move_m": 0.2,
    }
    base.update(change)
    return base


def status(rows, check):
    return next(r["status"] for r in rows if r["check"] == check)


class Checks(unittest.TestCase):
    def test_a_good_scene_passes(self):
        rows = qa.evaluate(facts())
        self.assertEqual(qa.worst(rows), "PASS", rows)

    def test_wrong_units_fail_and_odd_character_height_warns(self):
        bad = facts(per_frame=[{"frame": 1, "body_height_m": 180.0, "body_min_z_m": 0.0}])
        self.assertEqual(status(qa.evaluate(bad), "size"), "FAIL")
        tall = facts(per_frame=[{"frame": 1, "body_height_m": 8.0, "body_min_z_m": 0.0}])
        self.assertEqual(status(qa.evaluate(tall), "size"), "WARN")

    def test_floating_or_sinking_warns(self):
        for rows in ([{"frame": 1, "body_height_m": 1.8, "body_min_z_m": 0.4}],
                     [{"frame": 1, "body_height_m": 1.8, "body_min_z_m": 0.0},
                      {"frame": 9, "body_height_m": 1.8, "body_min_z_m": -0.2}]):
            self.assertEqual(status(qa.evaluate(facts(per_frame=rows)), "floor"), "WARN")

    def test_a_buried_part_is_reported_by_name(self):
        rows = qa.evaluate(facts(hidden={"cape": [{"frame": 1, "inside_fraction": 0.9}]}))
        self.assertEqual(status(rows, "buried parts"), "WARN")
        self.assertIn("cape", next(r["detail"] for r in rows if r["check"] == "buried parts"))

    def test_missing_texture_fails_and_unapplied_scale_warns(self):
        rows = qa.evaluate(facts(textures=[{"material": "skin", "image": "skin.png", "ok": False}],
                                 objects=[{"name": "body", "type": "MESH", "scale": [2, 2, 2]}]))
        self.assertEqual(status(rows, "textures"), "FAIL")
        self.assertEqual(status(rows, "scale"), "WARN")
        self.assertEqual(qa.worst(rows), "FAIL")

    def test_an_action_that_moves_nothing_warns(self):
        self.assertEqual(status(qa.evaluate(facts(largest_bone_move_m=0.0)), "motion"), "WARN")

    def test_a_prop_without_an_armature_is_fine(self):
        rows = qa.evaluate(facts(armature=None, hidden={}, largest_bone_move_m=0.0))
        self.assertEqual(status(rows, "armature"), "INFO")
        self.assertEqual(qa.worst(rows), "PASS", rows)

    def test_black_and_frozen_frames(self):
        self.assertEqual(qa.evaluate_frames([])[0]["status"], "FAIL")
        black = [{"file": "frame_0001.png", "black": True, "changed_from_first": False}]
        self.assertEqual(qa.evaluate_frames(black)[0]["status"], "FAIL")
        same = [{"file": f"frame_000{i}.png", "black": False, "changed_from_first": False} for i in (1, 2)]
        self.assertEqual(qa.worst(qa.evaluate_frames(same)), "WARN")


if __name__ == "__main__":
    unittest.main()
