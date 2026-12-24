"""Unit tests of the clip check's judging: each fault planted in made-up measurements, and clean data. No Blender here
(the Blender side, bfs\\blender\\clip_check.py, is proved by running it on built takes)."""

import contextlib
import io
import json
import math
import unittest

import _env  # noqa: F401

from bfs import clipcheck as cc

FRAMES = list(range(1, 13))


def pair_row(frame, depth, a="hero", pa="forearm.R", b="held", pb="neck", oa="CHR_mesh", ob="SET_fig_held_CHR_mesh"):
    return {"frame": frame, "a": a, "pa": pa, "b": b, "pb": pb, "depth_m": depth, "oa": oa, "ob": ob, "point": [0, 0, 0]}


def line(step=(0.01, 0.0, 0.0), count=12):
    return [[step[0] * i, step[1] * i, step[2] * i] for i in range(count)]


def kinds(faults):
    return sorted(f["kind"] for f in faults)


def report(**changes):
    """A small clean report: one actor, standing still."""
    still = [[0.0, 0.0, 1.0]] * 12
    base = {"schema": cc.SCHEMA, "scene": "x.blend", "frames": FRAMES, "all_frames": FRAMES, "fps": 30, "cuts": [],
            "pair": None, "groups": {"hero": {"kind": "actor"}}, "pairs": [], "self": [], "hands": [], "attach": [],
            "motion": {"hero": {"points": {"head": still}, "turns": {}, "deform": {}}}, "overlays": [], "textures": [],
            "sizes": [], "visibility": [{"frame": f, "group": "hero", "in_frame": 1.0, "seen": 0.9, "blockers": {}}
                                        for f in FRAMES], "prop_distance_m": {}, "not_run_measured": []}
    base.update(changes)
    return base


class Names(unittest.TestCase):
    def test_parts_of_the_rigs_we_use(self):
        wanted = {"head": "head", "neck": "head", "jaw": "head", "pupil.L": "head", "brow.R": "head", "hips": "torso",
                  "chest": "torso", "shoulder.L": "torso", "upper_arm.L": "upper_arm.L", "forearm.R": "forearm.R",
                  "hand.R": "hand.R", "thigh.L": "thigh.L", "shin.R": "shin.R", "foot.L": "foot.L",
                  "LeftUpperArm": "upper_arm.L", "RightLowerArm": "forearm.R", "LeftHand": "hand.L",
                  "UpperTorso": "torso", "Head": "head", "RightUpperLeg": "thigh.R", "LeftLowerLeg": "shin.L",
                  "mixamorig:RightForeArm": "forearm.R", "DEF-spine.006": "head", "DEF-spine.002": "torso",
                  "DEF-f_index.01.L": "hand.L", "DEF-upper_arm.R.001": "upper_arm.R", "DEF-lip.T.L": "head",
                  "DEF-shin.L.001": "shin.L", "something": "other"}
        self.assertEqual({name: cc.part_of(name) for name in wanted}, wanted)

    def test_figure_objects_are_grouped_by_figure(self):
        listed = [("SET_fig_held_CHR-001_mesh", True), ("SET_fig_held_DET_soleL", True), ("SET_fig_guard_BFS_eyes", True),
                  ("SET_fig_guard_dome", False), ("SET_fig_crowd_a_HAIR_pixels", True), ("SET_fig_guard_heldR0", False),
                  ("SET_wall", False), ("SET_fig_lone_thing", False)]
        self.assertEqual(cc.figure_names(listed), {
            "SET_fig_held_CHR-001_mesh": "held", "SET_fig_held_DET_soleL": "held", "SET_fig_guard_BFS_eyes": "guard",
            "SET_fig_guard_dome": "guard", "SET_fig_crowd_a_HAIR_pixels": "crowd_a", "SET_fig_guard_heldR0": "guard",
            "SET_fig_lone_thing": "lone"})

    def test_own_parts_that_never_join(self):
        for a, b in (("hand.L", "head"), ("torso", "forearm.R"), ("hand.R", "forearm.L"), ("upper_arm.L", "head")):
            self.assertTrue(cc.self_pair(a, b), (a, b))
        for a, b in (("hand.L", "forearm.L"), ("forearm.L", "upper_arm.L"), ("upper_arm.L", "torso"), ("torso", "head"),
                     ("thigh.L", "torso"), ("hair", "head")):
            self.assertFalse(cc.self_pair(a, b), (a, b))


class Clipping(unittest.TestCase):
    def test_deeper_than_the_tolerance_is_a_fault_with_its_worst_frame(self):
        faults, meant = cc.judge_clipping([pair_row(1, 0.019), pair_row(2, 0.05), pair_row(3, 0.08), pair_row(4, 0.03)])
        self.assertEqual((len(faults), meant), (1, []))
        self.assertIn("8.0 cm", faults[0]["text"])
        self.assertIn("frames 2-4", faults[0]["text"])
        self.assertIn("worst frame 3", faults[0]["text"])
        self.assertEqual(cc.judge_clipping([pair_row(1, 0.019)]), ([], []))
        self.assertEqual(len(cc.judge_clipping([pair_row(1, 0.019)], tolerance=0.01)[0]), 1)

    def test_meant_contact_is_listed_with_its_depth_and_still_fails_when_too_deep(self):
        allows = [cc.parse_allow("hero,held")]
        faults, meant = cc.judge_clipping([pair_row(1, 0.06), pair_row(2, 0.145)], allows=allows)
        self.assertIn("meant contact, up to 6.0 cm", meant[0]["text"])
        self.assertIn("14.5 cm", faults[0]["text"])
        self.assertIn("over the 10.0 cm allowed", faults[0]["text"])
        faults, meant = cc.judge_clipping([pair_row(2, 0.145)], allows=[cc.parse_allow("held,hero=0.2")])
        self.assertEqual((faults, len(meant)), ([], 1))

    def test_the_camera_answer_splits_seen_from_hidden_overlaps(self):
        rows = [{**pair_row(1, 0.08), "seen": True}, {**pair_row(2, 0.09), "seen": False}, {**pair_row(3, 0.05), "seen": False}]
        faults, _ = cc.judge_clipping(rows)
        self.assertTrue(faults[0]["seen"])
        self.assertEqual((faults[0]["seen_frames"], faults[0]["hidden_frames"]), ([1], [2, 3]))
        self.assertIn("seen by the camera in frame 1", faults[0]["text"])
        self.assertIn("hidden from it in frames 2-3", faults[0]["text"])
        hidden, _ = cc.judge_clipping([{**pair_row(2, 0.09), "seen": False}])
        self.assertFalse(hidden[0]["seen"])
        self.assertIn("hidden from the camera in every frame", hidden[0]["text"])
        plain, _ = cc.judge_clipping([pair_row(2, 0.09)])                      # an old report: no camera answer, no claim
        self.assertNotIn("seen", plain[0])
        self.assertNotIn("camera", plain[0]["text"])
        mixed, _ = cc.judge_clipping([{**pair_row(1, 0.09), "seen": False}, pair_row(2, 0.09)])
        self.assertTrue(mixed[0]["seen"])
        self.assertIn("camera not asked in frame 2", mixed[0]["text"])

    def test_camera_only_moves_hidden_overlaps_to_the_notes_and_counts_both(self):
        hidden = {**pair_row(2, 0.09), "seen": False}
        shown = {**pair_row(3, 0.07, pb="head", pa="hand.R"), "seen": True}
        every = cc.judge(report(pairs=[hidden, shown]))
        self.assertEqual(every["clipping_seen"], {"seen": 1, "hidden": 1})
        self.assertEqual([f["seen"] for f in every["faults"]], [True, False])          # seen ones first
        self.assertIn("hidden from it", cc.summary(every))
        only = cc.judge(report(pairs=[hidden, shown]), camera_only=True)
        self.assertEqual(len(only["faults"]), 1)
        self.assertTrue(only["faults"][0]["seen"])
        self.assertTrue(any(n.startswith("not judged (camera only)") for n in only["notes"]))
        clean = cc.judge(report(pairs=[hidden]), camera_only=True)
        self.assertEqual((clean["faults"], clean["exit"]), ([], 2))                   # left unjudged is never a pass
        self.assertTrue(any("not judged (camera only)" in n for n in clean["not_run"]))
        old = cc.judge(report(pairs=[pair_row(2, 0.09)]), camera_only=True)           # no camera answer: kept, and said
        self.assertEqual(old["exit"], 1)
        self.assertTrue(any("camera only" in n for n in old["not_run"]))

    def test_allow_matches_group_part_object_and_wildcard_either_way(self):
        row = pair_row(1, 0.05)
        for text in ("held.neck,hero.forearm.R", "hero.forearm*,held.neck", "SET_fig_held*,hero", "hero,held"):
            self.assertEqual(cc.allowed_depth(row, [cc.parse_allow(text)]), cc.ALLOWED_MAX_M, text)
        for text in ("hero.hand.R,held.neck", "hero,hero", "set,held"):
            self.assertIsNone(cc.allowed_depth(row, [cc.parse_allow(text)]), text)
        for bad in ("hero", "hero,held=deep", "a,b,c", "a,=1", "a,b=0"):
            with self.assertRaises(cc.ClipError, msg=bad):
                cc.parse_allow(bad)

    def test_a_depth_at_the_limit_of_the_piece_is_read_as_at_least(self):
        faults, _ = cc.judge_clipping([{**pair_row(1, 0.145), "capped": True}])
        self.assertIn("14.5 cm or more (through the middle)", faults[0]["text"])
        done = cc.judge(report(pair=["hero", "held"], pairs=[{**pair_row(2, 0.145), "capped": True}]))
        self.assertIn("forearm.R>neck 14.5+", "\n".join(cc.contact_table(done)))

    def test_set_pieces_are_named_and_self_uses_the_wider_limit(self):
        faults, _ = cc.judge_clipping([pair_row(5, 0.1, pb="SET_floor_in", b="set", pa="head")])
        self.assertTrue(faults[0]["text"].startswith("hero head and set SET_floor_in"))
        rows = [{"frame": 1, "group": "hero", "pa": "forearm.R", "pb": "torso", "depth_m": 0.04},
                {"frame": 2, "group": "hero", "pa": "forearm.R", "pb": "torso", "depth_m": 0.07}]
        found = cc.judge_self(rows)
        self.assertEqual((len(found), found[0]["frames"]), (1, [2]))


class SurfacesTexturesSizes(unittest.TestCase):
    def test_flicker_only_where_seen_and_large_enough(self):
        row = {"frame": 1, "a": "SET_a", "b": "SET_b", "area_cm2": 12.0, "visible": True, "point": [0, 0, 0],
               "apart_mm": 0.0, "one_person": False}
        faults, notes = cc.judge_overlays([row])
        self.assertEqual((len(faults), notes), (1, []))
        self.assertEqual(cc.judge_overlays([{**row, "area_cm2": 0.5}]), ([], []))
        faults, notes = cc.judge_overlays([{**row, "visible": False}])
        self.assertEqual(faults, [])
        self.assertIn("does not see", notes[0])

    def test_a_face_layer_is_noted_but_a_coincident_one_is_a_fault(self):
        row = {"frame": 1, "a": "BFS_eyes", "b": "CHR_mesh", "area_cm2": 70.0, "visible": True, "point": [0, 0, 0],
               "apart_mm": 0.45, "one_person": True}
        faults, notes = cc.judge_overlays([row])
        self.assertEqual(faults, [])
        self.assertIn("made face layer", notes[0])
        self.assertEqual(len(cc.judge_overlays([{**row, "apart_mm": 0.0}])[0]), 1)
        self.assertEqual(len(cc.judge_overlays([{**row, "one_person": False}])[0]), 1)
        self.assertEqual(len(cc.judge_overlays([{**row, "a": "SET_fig_x_DET_sole"}])[0]), 1)

    def test_textures(self):
        image = {"material": "m", "image": "wood", "w": 512, "h": 512, "linked": True, "missing": False, "empty": False,
                 "needs_uv": True, "interpolation": "Linear", "library_skin": False}

        def entry(**changes):
            return {"object": "o", "uv_layers": 1, "faces": 6, "faces_no_material": 0, "images": [{**image, **changes}]}

        self.assertEqual(cc.judge_textures([entry()]), [])
        self.assertEqual(cc.judge_textures([entry(w=64, h=64, interpolation="Closest")]), [])
        self.assertEqual(cc.judge_textures([entry(w=64, h=64, library_skin=True)]), [])
        self.assertEqual(cc.judge_textures([entry(image=None, linked=False)]), [])
        for changes, word in (({"w": 64, "h": 32}, "very low resolution"), ({"image": None}, "empty image slot"),
                              ({"missing": True}, "missing image"), ({"w": 0, "h": 0}, "missing image"),
                              ({"empty": True}, "empty image (nothing")):
            self.assertIn(word, cc.judge_textures([entry(**changes)])[0]["text"], word)
        self.assertIn("without UVs", cc.judge_textures([{**entry(), "uv_layers": 0}])[0]["text"])
        self.assertEqual(cc.judge_textures([{**entry(needs_uv=False), "uv_layers": 0}]), [])
        bare = {"object": "box", "uv_layers": 0, "faces": 6, "faces_no_material": 6, "images": []}
        self.assertIn("no material", cc.judge_textures([bare])[0]["text"])

    def test_the_size_table_loads_and_names_its_sources(self):
        table = cc.load_sizes()
        for entry in list(table["rigs"].values()) + list(table["props"].values()):
            self.assertTrue(entry["source"].startswith("measured"), entry)
        self.assertIn("assumption", table["ranges"]["source"])

    def test_sizes(self):
        table = cc.load_sizes()
        ref = table["rigs"]["blocky"]
        actor = {"type": "actor", "group": "hero", "mesh": "CHR-001_mesh", "rig": "blocky", "head_m": ref["head_m"],
                 "height_m": ref["height_m"]}
        figure = {"type": "figure", "group": "held", "mesh": "SET_fig_held_CHR-001_mesh", "rig": None,
                  "head_m": ref["head_m"] * 0.86}
        sword = {"type": "prop", "group": "hero-sword", "name": "hero-sword", "length_m": 1.1}
        faults, notes, not_run = cc.judge_sizes([actor, figure, sword], table)
        self.assertEqual((faults, not_run), ([], []))
        self.assertTrue(any("1.57 m tall" in n for n in notes))
        faults, _, _ = cc.judge_sizes([{**actor, "height_m": 1.4}, {**figure, "head_m": ref["head_m"] * 0.5},
                                       {**sword, "length_m": 2.0}], table)
        self.assertEqual(len(faults), 4)             # actor height, small figure, its head against the actor's, sword
        _, _, not_run = cc.judge_sizes([{**sword, "name": "unknown-thing"}, {**figure, "mesh": "x", "head_m": 0.4}], table)
        self.assertEqual(len(not_run), 2)


class Visibility(unittest.TestCase):
    def rows(self, group, seen, face=None):
        return [{"frame": f, "group": group, "in_frame": 1.0, "seen": seen, "blockers": {"set": 3},
                 **({"face": face} if face else {})} for f in (1, 2)]

    def test_a_hidden_main_actor_is_a_fault_and_others_are_noted(self):
        faults, notes = cc.judge_visibility(self.rows("hero", 0.0) + self.rows("crowd", 0.0), main={"hero"})
        self.assertEqual([f["group"] for f in faults], ["hero"])
        self.assertTrue(any("crowd is out of sight" in n for n in notes))
        self.assertEqual(cc.judge_visibility(self.rows("hero", 0.4), main={"hero"})[0], [])
        self.assertEqual(cc.judge_visibility(self.rows("sword", 0.0), main={"sword"}, parked=["sword"]), ([], []))

    def test_why_a_face_is_not_seen(self):
        for face, word in (({"turned_deg": 120, "seen": 0.0, "in_frame": 1.0}, "turned away"),
                           ({"turned_deg": 20, "seen": 0.0, "in_frame": 0.0}, "out of frame"),
                           ({"turned_deg": 20, "seen": 0.0, "in_frame": 1.0, "behind": "held"}, "behind held")):
            _, notes = cc.judge_visibility(self.rows("hero", 0.5, face))
            self.assertIn(word, notes[0])
        _, notes = cc.judge_visibility(self.rows("hero", 0.5, {"turned_deg": 20, "seen": 0.8, "in_frame": 1.0}))
        self.assertIn("face seen in every frame", notes[0])


class Motion(unittest.TestCase):
    def test_smooth_motion_is_clean(self):
        points = [[0.3 * math.sin(f / 12), 0.0, 1.0] for f in range(12)]
        self.assertEqual(cc.judge_track("hero", "hand.R", FRAMES, points, 30), [])

    def test_too_fast_and_a_camera_cut_is_skipped(self):
        faults = cc.judge_track("hero", "head", FRAMES, line((0.2, 0, 0)), 30)
        self.assertEqual(kinds(faults), ["fast"])
        self.assertIn("6.0 m/s", faults[0]["text"])
        jumped = [[0.0, 0, 0]] * 6 + [[3.0, 0, 0]] * 6
        self.assertEqual(kinds(cc.judge_track("hero", "body", FRAMES, jumped, 30)), ["fast", "spike"])
        self.assertEqual(cc.judge_track("hero", "body", FRAMES, jumped, 30, cuts={7}), [])

    def test_a_one_frame_pop(self):
        points = line((0.005, 0, 0))
        points[5] = [points[5][0], 0.12, 0.0]
        self.assertIn("pop", kinds(cc.judge_track("hero", "hand.L", FRAMES, points, 30)))

    def test_shaking_is_found_and_a_slow_sway_is_not(self):
        shaking = [[0.02 * (-1) ** f, 0.0, 1.0] for f in range(12)]
        faults = cc.judge_track("held", "body", FRAMES, shaking, 30)
        self.assertEqual(kinds(faults), ["jitter"])
        self.assertIn("reversals on x", faults[0]["text"])
        sway = [[0.05 * math.sin(f * 0.5), 0.0, 1.0] for f in range(12)]
        self.assertEqual(cc.judge_track("held", "body", FRAMES, sway, 30), [])
        tiny = [[0.002 * (-1) ** f, 0.0, 1.0] for f in range(12)]
        self.assertEqual(cc.judge_track("held", "body", FRAMES, tiny, 30), [])

    def test_turns(self):
        def turns(degrees, axes=None):
            return [{"frame": i + 2, "deg": d, "axis": (axes[i] if axes else [0, 0, 1])} for i, d in enumerate(degrees)]

        self.assertEqual(cc.judge_turns("hero", "hand.R", turns([5, 6, 7, 6, 5]), 30), [])
        self.assertEqual(kinds(cc.judge_turns("hero", "hand.R", turns([5, 5, 150, 5, 5]), 30)), ["turn-fast", "turn-pop"])
        twitch = turns([12] * 6, [[0, 0, (-1) ** i] for i in range(6)])
        self.assertEqual(kinds(cc.judge_turns("hero", "hand.R", twitch, 30)), ["turn-jitter"])

    def test_broken_shape_and_a_group_meant_to_be_fast(self):
        motion = {"runner": {"points": {"body": line((0.2, 0, 0))}, "turns": {},
                             "deform": {"hand.L": [0.0] * 11 + [0.3]}}}
        self.assertEqual(kinds(cc.judge_motion(motion, FRAMES, 30)), ["deform", "fast"])
        self.assertEqual(kinds(cc.judge_motion(motion, FRAMES, 30, fast={"runner"})), ["deform"])


class HandsAndAll(unittest.TestCase):
    def hands(self, gaps):
        return [{"frame": f, "group": "held", "hand": "hand.R", "other": "hero", "part": "forearm.R", "gap_m": g,
                 "depth_m": 0.0} for f, g in enumerate(gaps, 1)]

    def test_a_held_hand_that_lets_go(self):
        faults, notes = cc.judge_hands(self.hands([0.0, 0.01, 0.12]))
        self.assertEqual(faults, [])
        self.assertIn("2 of 3 frames", notes[0])
        faults, _ = cc.judge_hands(self.hands([0.0, 0.01, 0.12]), holds=["held.hand.R,hero"])
        self.assertIn("12.0 cm away at frame 3", faults[0]["text"])
        for bad in ("held,hero", "held.hand.L,hero"):
            with self.assertRaises(cc.ClipError):
                cc.judge_hands(self.hands([0.0]), holds=[bad])

    def test_parts_that_come_apart(self):
        rows = [{"frame": 1, "group": "hero", "child": "hand.R", "parent": "forearm.R", "gap_m": 0.01},
                {"frame": 2, "group": "hero", "child": "hand.R", "parent": "forearm.R", "gap_m": 0.08}]
        faults, notes = cc.judge_attach(rows)
        self.assertEqual(notes, [])
        self.assertIn("8.0 cm between painted surfaces at frame 2", faults[0]["text"])
        faults, notes = cc.judge_attach([{**rows[1], "gap_all_m": 0.05}])
        self.assertIn("5.0 cm counting see-through layers", faults[0]["text"])
        faults, notes = cc.judge_attach([{**rows[1], "gap_all_m": 0.027}])
        self.assertEqual(faults, [])
        self.assertIn("2.7 cm counting see-through layers", notes[0])

    def test_exit_codes_not_run_is_never_a_pass(self):
        clean = cc.judge(report())
        self.assertEqual((clean["faults"], clean["not_run"], clean["exit"]), ([], [], 0))
        unrun = cc.judge(report(not_run_measured=["face of hero: no face parts"]))
        self.assertEqual(unrun["exit"], 2)
        self.assertIn("NOT a pass", cc.summary(unrun))
        missing = cc.judge(report(overlays=None))
        self.assertEqual(missing["exit"], 2)
        bad = cc.judge(report(pairs=[pair_row(3, 0.09)], not_run_measured=["x"]))
        self.assertEqual(bad["exit"], 1)
        self.assertIn("CLIPPING (1)", cc.summary(bad))

    def test_a_parked_prop_is_noted_and_unknown_names_are_refused(self):
        rows = report()["visibility"] + [{"frame": 1, "group": "blade", "in_frame": 0.0, "seen": None, "blockers": {}}]
        groups = {"hero": {"kind": "actor"}, "blade": {"kind": "prop"}}
        parked = cc.judge(report(groups=groups, visibility=rows, prop_distance_m={"blade": 56.0}))
        self.assertEqual(parked["exit"], 0)
        self.assertTrue(any("put away 56 m" in n for n in parked["notes"]))
        near = cc.judge(report(groups=groups, visibility=rows, prop_distance_m={"blade": 0.2}))
        self.assertIn("blade cannot be seen", near["faults"][0]["text"])
        for options in ({"main": ["nobody"]}, {"fast": ["nobody"]}):
            with self.assertRaises(cc.ClipError):
                cc.judge(report(), **options)
        with self.assertRaises(cc.ClipError):
            cc.judge({"schema": "other"})

    def test_tables_print_every_frame(self):
        done = cc.judge(report(pair=["hero", "held"], pairs=[pair_row(2, 0.07)], hands=self.hands([0.0] * 12)))
        self.assertIn("    2 | forearm.R>neck 7.0", cc.contact_table(done))
        self.assertEqual(len(cc.hands_table(done)), 13)
        self.assertEqual(len(cc.motion_table(done)), 12)
        json.dumps(done)

    def test_the_summary_stays_short(self):
        many = [pair_row(1, 0.05, pb=f"SET_{i}", b="set") for i in range(30)]
        done = cc.judge(report(pairs=many, notes_measured=[f"note {i}" for i in range(30)]))
        text = cc.summary(done)
        self.assertLess(len(text.splitlines()), 22)
        self.assertIn("and 25 more", text)

    def test_command_line_could_not_run(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cc.main(["scene", "--take", "no_such_take.json", "--out", "projects/x.json"]), 2)
            self.assertEqual(cc.main(["scene", "--out", "projects/x.json"]), 2)


if __name__ == "__main__":
    unittest.main()
