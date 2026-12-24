import json
import unittest
from pathlib import Path

import _env
from stage import camera as cam
from stage import lights as lit
from stage import presets as pre
from stage import shot as shotmod


class ChosenFrames(unittest.TestCase):
    def test_only_the_named_frames_are_kept(self):
        rows = [{"frame": n} for n in range(1, 11)]
        self.assertEqual(shotmod.select_frames(rows), rows)
        self.assertEqual([r["frame"] for r in shotmod.select_frames(rows, "7,2")], [2, 7])

    def test_wrong_frames_are_refused(self):
        rows = [{"frame": n} for n in range(1, 11)]
        for text in ("11", "0", "two", "1.5"):
            with self.assertRaises(ValueError):
                shotmod.select_frames(rows, text)


class ResolveShot(_env.TempCase):
    def setUp(self):
        super().setUp()
        self.root = _env.write_data_root(self.tmp / "data")

    def resolve(self, shot):
        return shotmod.resolve_shot(shot, self.root)

    def test_style_supplies_lens_shot_size_and_rig(self):
        plan = self.resolve({"style": "test-style"})
        self.assertEqual(plan["camera"]["lens_mm"], 85.0)
        self.assertEqual(plan["camera"]["shot_size"], "MCU")
        self.assertEqual(plan["lighting"]["rig"], "cinematic-three-point")
        self.assertTrue(plan["sources"]["style"].startswith("file:"))
        self.assertEqual(plan["warnings"], [])

    def test_scenery_is_optional_and_kept_as_given(self):
        self.assertEqual(self.resolve({"style": "test-style"})["scenery"], [])
        plan = self.resolve({"style": "test-style", "scenery": [
            {"blend": "C:/x/set.blend", "position": [0, 3, 0], "scale": 0.5, "rotation_z_deg": 90}]})
        self.assertEqual(plan["scenery"], [{"blend": "C:/x/set.blend", "position": [0.0, 3.0, 0.0], "scale": 0.5,
                                            "rotation_z_deg": 90.0, "keep_lights": False}])

    def test_glow_halo_is_off_by_default_and_checked(self):
        self.assertIsNone(self.resolve({"style": "test-style"})["glow_halo"])
        self.assertEqual(self.resolve({"style": "test-style", "glow_halo": True})["glow_halo"],
                         {"strength": 1.0, "size": 0.5})
        self.assertEqual(self.resolve({"style": "test-style", "glow_halo": {"size": 0.8}})["glow_halo"]["size"], 0.8)
        for bad in ({"strength": 0}, {"size": 2}, {"blur": 1}, "yes", {"strength": True}):
            with self.assertRaises(ValueError, msg=repr(bad)):
                self.resolve({"style": "test-style", "glow_halo": bad})

    def test_frame_step_is_checked_and_kept(self):
        self.assertEqual(self.resolve({"style": "test-style"})["frame_step"], 1.0)
        plan = self.resolve({"style": "test-style", "frames": 60, "frame_step": 0.8})
        self.assertEqual((plan["frame_step"], len(plan["frames"])), (0.8, 60))
        for bad in (0, -1, 5, True, "1"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                self.resolve({"style": "test-style", "frame_step": bad})

    def test_a_vertical_frame_is_framed_for_its_own_shape(self):
        base = {"style": "test-style", "resolution": [1920, 1080], "subject": {"height_m": 1.8}}
        wide = self.resolve(base)
        tall = self.resolve(dict(base, resolution=[1080, 1920]))
        self.assertEqual(tall["camera"]["aspect"], [1080, 1920])
        # the same share of the frame height is filled in both shapes
        self.assertAlmostEqual(tall["frames"][0]["expected_fill"], wide["frames"][0]["expected_fill"], places=6)
        # a tall frame sees more height at the same lens, so the same fill needs the camera closer (and then the
        # width has to be checked, which is the next test)
        self.assertLess(tall["camera"]["plane_distance_m"], wide["camera"]["plane_distance_m"])
        self.assertTrue(any("own shape" in w for w in tall["warnings"]))
        self.assertEqual(wide["warnings"], [])

    def test_a_wide_subject_makes_a_narrow_frame_step_back_and_can_be_turned_off(self):
        base = {"style": "test-style", "resolution": [1080, 1920], "subject": {"height_m": 1.8, "width_m": 3.0}}
        stepped = self.resolve(base)
        close = self.resolve(dict(base, fit_width=False))
        self.assertGreater(stepped["camera"]["plane_distance_m"], close["camera"]["plane_distance_m"])
        self.assertTrue(any("fits the narrow frame" in w for w in stepped["warnings"]))
        width_at = stepped["camera"]["plane_distance_m"] * stepped["camera"]["sensor_width_mm"] / stepped["camera"]["lens_mm"]
        self.assertAlmostEqual(3.0 / width_at, 0.9, places=6)
        # the 16:9 frame never changes for width
        wide = self.resolve(dict(base, resolution=[1920, 1080]))
        self.assertEqual(wide["camera"]["plane_distance_m"],
                         self.resolve({"style": "test-style", "resolution": [1920, 1080],
                                       "subject": {"height_m": 1.8}})["camera"]["plane_distance_m"])

    def test_scenery_lights_and_bit_depth_are_explicit(self):
        plan = self.resolve({"style": "test-style", "bit_depth": 16,
                             "scenery": [{"blend": "x.blend", "keep_lights": True}]})
        self.assertEqual(plan["bit_depth"], 16)
        self.assertTrue(plan["scenery"][0]["keep_lights"])
        self.assertEqual(self.resolve({"style": "test-style"})["bit_depth"], 8)
        for bad in ({"bit_depth": 10}, {"scenery": [{"blend": "x.blend", "keep_lights": "yes"}]}):
            with self.assertRaises(ValueError, msg=str(bad)):
                self.resolve(dict({"style": "test-style"}, **bad))

    def test_bad_scenery_is_refused(self):
        bad = [
            [{"position": [0, 0, 0]}],                          # no blend
            [{"blend": "x.blend", "position": [0, 0]}],         # two numbers
            [{"blend": "x.blend", "position": [0, "a", 0]}],    # not a number
            [{"blend": "x.blend", "scale": 0}],                 # no scale
        ]
        for scenery in bad:
            with self.assertRaises(ValueError, msg=str(scenery)):
                self.resolve({"style": "test-style", "scenery": scenery})

    def test_shot_overrides_the_style(self):
        plan = self.resolve({"style": "test-style", "lens_mm": 50, "shot_size": "WS"})
        self.assertEqual(plan["camera"]["lens_mm"], 50.0)
        self.assertEqual(plan["camera"]["requested_fill"], 0.30)

    def test_distance_comes_from_the_distance_rule(self):
        plan = self.resolve({"style": "test-style", "subject": {"height_m": 1.8, "framed_region": {"height_m": 0.7, "top_z_m": 1.8}}})
        self.assertAlmostEqual(plan["camera"]["distance_m"], cam.distance_for_shot(0.7, 0.80, 85, 36, (16, 9)), places=9)
        self.assertAlmostEqual(plan["camera"]["distance_m"], 3.6728395, places=5)  # 0.7 * 85 / (0.8 * 20.25)

    def test_headroom_default_is_the_middle_of_the_range_and_aim_follows(self):
        plan = self.resolve({"style": "test-style", "subject": {"height_m": 1.8, "framed_region": {"height_m": 0.7, "top_z_m": 1.8}}})
        self.assertAlmostEqual(plan["camera"]["headroom_frac"], 0.10)
        self.assertAlmostEqual(plan["camera"]["target"][2], 1.45, places=9)

    def test_camera_looks_at_its_target(self):
        plan = self.resolve({"style": "test-style"})
        c = plan["camera"]
        forward = cam.mat_vec(c["matrix"], (0, 0, -1))
        d = c["distance_m"]
        want = [(t - l) / d for t, l in zip(c["target"], c["location"])]
        for a, b in zip(forward, want):
            self.assertAlmostEqual(a, b, places=9)

    def test_dolly_in_three_frames(self):
        plan = self.resolve({"style": "test-style", "movement": "dolly-in", "frames": 3})
        rows = plan["frames"]
        self.assertEqual([r["frame"] for r in rows], [1, 2, 3])
        self.assertAlmostEqual(rows[0]["expected_fill"], 0.80, places=9)
        self.assertAlmostEqual(rows[2]["expected_fill"], 1.00, places=9)  # 0.8 / 0.8
        self.assertLess(rows[1]["distance_m"], rows[0]["distance_m"])
        self.assertLess(rows[2]["distance_m"], rows[1]["distance_m"])
        # the camera slides along its view axis: the aim point is fixed, rotation unchanged
        aim = plan["camera"]["target"]
        for r in rows:
            self.assertAlmostEqual(sum((a - b) ** 2 for a, b in zip(r["location"], aim)) ** 0.5, r["distance_m"], places=9)

    def test_exposure_defaults_to_auto_key_and_can_be_manual_or_offset(self):
        auto = self.resolve({"style": "test-style"})["exposure"]
        self.assertEqual(auto["mode"], "auto-key")
        self.assertAlmostEqual(auto["ev"], -3.3219281, places=5)       # 1000 W key at 3 m
        self.assertAlmostEqual(auto["key_white_card_linear_at_ev0"], 10.0, places=9)
        raw = self.resolve({"style": "test-style", "exposure_ev": 0})["exposure"]
        self.assertEqual((raw["mode"], raw["ev"]), ("manual", 0.0))
        lifted = self.resolve({"style": "test-style", "exposure_offset_ev": 0.7})["exposure"]
        self.assertAlmostEqual(lifted["ev"], auto["ev"] + 0.7, places=9)
        with self.assertRaises(ValueError):
            self.resolve({"style": "test-style", "exposure_ev": "bright"})

    def test_static_has_one_row_by_default(self):
        plan = self.resolve({"style": "test-style"})
        self.assertEqual(len(plan["frames"]), 1)
        self.assertEqual(plan["frames"][0]["scale"], 1.0)

    def test_lights_come_from_the_rig_with_power_rule_and_aim_at_region_centre(self):
        plan = self.resolve({"style": "test-style", "subject": {"height_m": 1.8, "framed_region": {"height_m": 0.7, "top_z_m": 1.8}}})
        lights = {l["name"]: l for l in plan["lighting"]["lights"]}
        self.assertEqual(set(lights), {"key", "fill", "rim"})
        self.assertAlmostEqual(lights["key"]["energy_w"], 1000.0)
        self.assertAlmostEqual(plan["lighting"]["ratio"]["key_to_fill"], 4.0, places=9)
        # key sits 3 m from the middle of the framed region (z = 1.45)
        key_loc = lights["key"]["location"]
        self.assertAlmostEqual(sum((a - b) ** 2 for a, b in zip(key_loc, (0, 0, 1.45))) ** 0.5, 3.0, places=9)

    def test_thirds_truck_keeps_rotation_and_shifts_aim_sideways(self):
        base = self.resolve({"style": "test-style"})
        shifted = self.resolve({"style": "test-style", "camera": {"thirds": {"position_frac": 0.333, "axis": "x"}}})
        self.assertEqual(base["camera"]["rotation_euler_deg"], shifted["camera"]["rotation_euler_deg"])
        dx = shifted["camera"]["location"][0] - base["camera"]["location"][0]
        expected = cam.thirds_offset(base["camera"]["distance_m"], 85, 36, (16, 9), 0.333)
        self.assertAlmostEqual(dx, expected, places=9)  # camera at azimuth 0: right axis is +X
        self.assertGreater(dx, 0)

    def test_unknown_shot_size_lens_warning_and_headroom_warning(self):
        with self.assertRaises(KeyError):
            self.resolve({"style": "test-style", "shot_size": "XXL"})
        plan = self.resolve({"style": "test-style", "lens_mm": 70, "headroom_frac": 0.3})
        self.assertEqual(len(plan["warnings"]), 2)

    def test_bad_region_raises(self):
        with self.assertRaises(ValueError):
            self.resolve({"style": "test-style", "subject": {"height_m": 1.8, "framed_region": {"height_m": 2.5, "top_z_m": 1.8}}})

    def test_missing_style_raises(self):
        with self.assertRaises(FileNotFoundError):
            self.resolve({"style": "does-not-exist"})

    def test_no_lens_anywhere_raises(self):
        with self.assertRaises(ValueError):
            self.resolve({"shot_size": "MS", "rig": "cinematic-three-point"})

    def test_unsupported_movement_fields_are_reported(self):
        cams = json.loads((self.root / "presets" / "cameras.json").read_text(encoding="utf-8"))
        cams["movements"]["orbit"] = {"start_scale": 1.0, "end_scale": 1.0, "arc_deg": 30, "frames": 24}
        (self.root / "presets" / "cameras.json").write_text(json.dumps(cams), encoding="utf-8")
        plan = self.resolve({"style": "test-style", "movement": "orbit", "frames": 2})
        self.assertEqual(plan["movement"]["unsupported_fields"], ["arc_deg"])


# Shot-size numbers come from the fixture; every expected value below is computed from the rule
# (framed height = subject height * framed_fraction, d = framed height * focal / (fill * sensor height)), not typed in.
MCU_FRAC = _env.CAMERAS["shot_sizes"]["MCU"]["framed_fraction"]
MCU_FILL = _env.CAMERAS["shot_sizes"]["MCU"]["subject_fill"]
LENS = _env.STYLE["lens_mm"]
SENSOR_H = 36 * 9 / 16
MCU_HEADROOM = (1 - MCU_FILL) / 2


def plane_distance(height_m, frac=MCU_FRAC, fill=MCU_FILL, lens=LENS):
    return height_m * frac * lens / (fill * SENSOR_H)


class FramedFraction(_env.TempCase):
    """The shot size's framed_fraction decides which part of the subject is framed; the camera aims at its centre."""

    def setUp(self):
        super().setUp()
        self.root = _env.write_data_root(self.tmp / "data")

    def resolve(self, shot):
        return shotmod.resolve_shot(shot, self.root)

    def test_mcu_frames_42_percent_of_a_1_8_m_figure(self):
        plan = self.resolve({"style": "test-style"})                    # MCU, 85 mm, no framed_region given
        region = plan["subject"]["framed_region"]
        framed = 1.8 * MCU_FRAC
        self.assertAlmostEqual(region["height_m"], framed, places=9)
        self.assertAlmostEqual(region["top_z_m"], 1.8, places=9)
        self.assertAlmostEqual(region["centre_z_m"], 1.8 - framed / 2.0, places=9)
        self.assertIn(f"framed_fraction {MCU_FRAC:g}", region["source"])
        self.assertAlmostEqual(plan["camera"]["framed_fraction"], MCU_FRAC)
        self.assertEqual(plan["sources"]["framed_fraction"], "cameras.json")
        # d = framed height * lens / (fill * sensor height), aimed at the centre of the framed part
        self.assertAlmostEqual(plan["camera"]["distance_m"], plane_distance(1.8), places=9)
        self.assertAlmostEqual(plan["camera"]["target"][2], 1.8 - framed / 2.0, places=9)
        self.assertAlmostEqual(plan["camera"]["headroom_frac"], MCU_HEADROOM, places=9)

    def test_headroom_stays_in_the_composition_band_for_mcu(self):
        h = self.resolve({"style": "test-style"})["camera"]["headroom_frac"]
        self.assertTrue(0.08 <= h <= 0.12)

    def test_wide_shots_frame_the_whole_body(self):
        for size in ("EWS", "WS"):
            region = self.resolve({"style": "test-style", "shot_size": size})["subject"]["framed_region"]
            self.assertEqual((region["height_m"], region["top_z_m"]), (1.8, 1.8))

    def test_each_size_uses_its_own_fraction(self):
        for size in ("MS", "MCU", "CU", "ECU"):
            frac = _env.CAMERAS["shot_sizes"][size]["framed_fraction"]
            region = self.resolve({"style": "test-style", "shot_size": size})["subject"]["framed_region"]
            self.assertAlmostEqual(region["height_m"], 1.8 * frac, places=9, msg=size)
            self.assertAlmostEqual(region["centre_z_m"], 1.8 - 1.8 * frac / 2.0, places=9, msg=size)

    def test_close_up_aims_at_the_head_and_the_head_top_touches_the_frame(self):
        plan = self.resolve({"style": "test-style", "shot_size": "CU"})   # framed part at fill 1.0, centred on its middle
        cu = _env.CAMERAS["shot_sizes"]["CU"]["framed_fraction"]
        self.assertAlmostEqual(plan["camera"]["target"][2], 1.8 - 1.8 * cu / 2.0, places=9)
        self.assertAlmostEqual(plan["camera"]["headroom_frac"], 0.0, places=9)

    def test_explicit_region_wins_over_the_fraction(self):
        plan = self.resolve({"style": "test-style", "subject": {"height_m": 1.8, "framed_region": {"height_m": 0.7, "top_z_m": 1.8}}})
        self.assertEqual(plan["subject"]["framed_region"]["source"], "explicit framed_region")
        self.assertAlmostEqual(plan["subject"]["framed_region"]["height_m"], 0.7)

    def test_the_region_scales_with_the_subject_height(self):
        region = self.resolve({"style": "test-style", "subject": {"height_m": 2.0}})["subject"]["framed_region"]
        self.assertAlmostEqual(region["height_m"], 2.0 * MCU_FRAC, places=9)
        self.assertAlmostEqual(region["top_z_m"], 2.0, places=9)

    def test_explicit_headroom_still_overrides_the_centre_aim(self):
        plan = self.resolve({"style": "test-style", "headroom_frac": 0.08})
        self.assertAlmostEqual(plan["camera"]["headroom_frac"], 0.08)
        frame_h = plane_distance(1.8) * SENSOR_H / LENS      # frame height at the framed plane
        self.assertAlmostEqual(plan["camera"]["target"][2], 1.8 + 0.08 * frame_h - frame_h / 2.0, places=6)

    def test_a_preset_without_framed_fraction_frames_the_whole_subject(self):
        cams = json.loads((self.root / "presets" / "cameras.json").read_text(encoding="utf-8"))
        for entry in cams["shot_sizes"].values():
            entry.pop("framed_fraction")
        (self.root / "presets" / "cameras.json").write_text(json.dumps(cams), encoding="utf-8")
        plan = self.resolve({"style": "test-style"})
        self.assertEqual(plan["subject"]["framed_region"]["height_m"], 1.8)
        self.assertIn("default 1.0", plan["sources"]["framed_fraction"])

    def test_front_depth_pushes_the_camera_back_and_keeps_the_fill_at_the_front_plane(self):
        flat = self.resolve({"style": "test-style"})
        deep = self.resolve({"style": "test-style", "subject": {"front_depth_m": 0.27}})
        self.assertAlmostEqual(deep["camera"]["plane_distance_m"], flat["camera"]["distance_m"], places=9)
        self.assertAlmostEqual(deep["camera"]["distance_m"], flat["camera"]["distance_m"] + 0.27, places=9)
        self.assertAlmostEqual(deep["camera"]["location"][1], -(plane_distance(1.8) + 0.27), places=9)   # azimuth 0: on the -Y side
        self.assertAlmostEqual(deep["frames"][0]["expected_fill"], MCU_FILL, places=9)             # fill is defined at the front plane
        self.assertAlmostEqual(deep["subject"]["front_depth_m"], 0.27)

    def test_dolly_with_front_depth_scales_the_front_plane_distance(self):
        # the movement scale multiplies the shot distance, the one the fill is defined at, so 0.8 gives fill 0.8 / 0.8
        plan = self.resolve({"style": "test-style", "movement": "dolly-in", "frames": 3, "subject": {"front_depth_m": 0.5}})
        plane = plan["camera"]["plane_distance_m"]
        end = plan["frames"][2]
        self.assertAlmostEqual(end["plane_distance_m"], 0.8 * plane, places=9)
        self.assertAlmostEqual(end["distance_m"], 0.8 * plane + 0.5, places=9)
        self.assertAlmostEqual(end["expected_fill"], 1.0, places=9)
        self.assertAlmostEqual(plan["frames"][0]["distance_m"], plan["camera"]["distance_m"], places=9)
        aim = plan["camera"]["target"]
        dist = sum((a - b) ** 2 for a, b in zip(end["location"], aim)) ** 0.5
        self.assertAlmostEqual(dist, end["distance_m"], places=9)

    def test_a_negative_scale_that_reaches_the_front_plane_is_refused(self):
        cams = json.loads((self.root / "presets" / "cameras.json").read_text(encoding="utf-8"))
        cams["movements"]["through"] = {"start_scale": 1.0, "end_scale": 0.0, "frames": 24, "ease": "linear"}
        (self.root / "presets" / "cameras.json").write_text(json.dumps(cams), encoding="utf-8")
        with self.assertRaises(ValueError):
            self.resolve({"style": "test-style", "movement": "through", "frames": 3})


class Fallbacks(_env.TempCase):
    def test_empty_data_root_uses_inline_copies_and_says_so(self):
        plan = shotmod.resolve_shot({"style": "cinematic-realistic"}, self.tmp / "nothing-here")
        for key in ("cameras", "lighting", "composition", "style"):
            self.assertEqual(plan["sources"][key], pre.FALLBACK)

    def test_missing_rig_is_filled_from_the_inline_stand_in_with_a_warning(self):
        root = _env.write_data_root(self.tmp / "data")
        (root / "styles" / "noir-low-key.json").write_text(json.dumps(
            {"schema": "bs.style.v1", "id": "noir-low-key", "lens_mm": 50, "shot_default": "MCU", "lighting_rig": "noir-low-key"}), encoding="utf-8")
        plan = shotmod.resolve_shot({"style": "noir-low-key"}, root)
        self.assertTrue(any("noir-low-key" in w for w in plan["warnings"]))
        self.assertEqual(plan["sources"]["rig"], pre.FALLBACK)


class RealPresets(unittest.TestCase):
    """When S3's files exist, every style that names a rig must resolve against them. Skipped if they are absent."""

    def test_every_real_style_resolves(self):
        styles_dir = _env.REPO_ROOT / "data" / "styles"
        if not (styles_dir.is_dir() and (_env.REPO_ROOT / "data" / "presets" / "cameras.json").is_file()
                and (_env.REPO_ROOT / "data" / "presets" / "lighting.json").is_file()):
            self.skipTest("data\\presets or data\\styles not written yet")
        files = sorted(styles_dir.glob("*.json"))
        if not files:
            self.skipTest("no style files yet")
        for path in files:
            with self.subTest(style=path.stem):
                style = json.loads(path.read_text(encoding="utf-8"))
                plan = shotmod.resolve_shot({"style": style["id"], "movement": "dolly-in", "frames": 3})
                self.assertFalse(plan["sources"]["lighting"].startswith("fallback"))
                self.assertEqual(len(plan["frames"]), 3)
                self.assertGreater(plan["camera"]["distance_m"], 0)
                self.assertGreaterEqual(len(plan["lighting"]["lights"]), 1)


if __name__ == "__main__":
    unittest.main()
