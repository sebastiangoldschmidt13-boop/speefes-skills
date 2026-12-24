"""Tests for the effects library: the data files (schema bs.efx.v1) and the pure-Python parameter mapping.

Nothing here starts Blender. The Blender half (bfs\\blender\\efx.py) is exercised by the proof run
(python -m bfs.efx_proof), which renders a still per effect.
"""

import copy
import json
import math
import sys
import unittest
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[2]
if str(CODE_ROOT) not in sys.path:
    sys.path.insert(0, str(CODE_ROOT))

from bfs import efx  # noqa: E402
from sfxlab import recipes  # noqa: E402

EFX_DIR = CODE_ROOT / "data" / "efx"
REQUIRED_IDS = {"dust-puff-footstep", "spark-burst-impact", "smoke-wisp-slow", "landing-dust-ring",
                "impact-flash-screen", "muzzle-flash-small"}


def sample_particles():
    return {
        "schema": "bs.efx.v1", "id": "x-test", "kind": "efx", "description": "test", "duration_s": 1.0,
        "trigger": "impact", "build": "particles", "seed": 3, "fps": 24,
        "still": {"t_s": 0.5, "camera": {"distance_m": 2.0, "target_z_m": 0.5}},
        "emitter": {"shape": "disc", "radius_m": 0.1, "height_m": 0.0, "z_m": 0.0},
        "particles": {"count": 10, "emit_window_s": 0.5, "lifetime_s": 1.0, "lifetime_random": 0.2,
                      "velocity_mps": [1.0, 3.0], "size_m": [0.05, 0.1], "gravity_mps2": 4.905, "drag": 0.1,
                      "stretch": 4.0, "align_to_velocity": True},
        "look": {"colour": [1.0, 0.5, 0.2], "emission_strength": 2.0, "alpha": 1.0, "soft_edge": False},
        "mesh": None, "paired_sfx": "footstep-gravel", "paired_sfx_seconds": None, "paired_sfx_seed": 1,
        "paired_sfx_fit": "test", "sources": "house choice", "notes": "",
    }


def sample_mesh():
    d = sample_particles()
    d.update({"build": "mesh", "emitter": None,
              "mesh": {"shape": "star", "size_m": [0.0, 0.0], "points": 5, "outer_m": 0.2, "inner_m": 0.05,
                       "planes": 2, "peak_t_s": 0.02, "fall_tau_s": 0.01}})
    d["particles"] = dict(d["particles"], count=0)
    return d


class TestEffectFiles(unittest.TestCase):
    def files(self):
        return efx.list_effect_files(EFX_DIR)

    def test_the_six_required_effects_exist(self):
        ids = {p.stem for p in self.files()}
        self.assertTrue(REQUIRED_IDS <= ids, f"missing: {REQUIRED_IDS - ids}")

    def test_every_effect_has_all_keys_and_validates(self):
        for path in self.files():
            d = efx.load_effect(path)
            for key in efx.REQUIRED_KEYS:
                self.assertIn(key, d, f"{path.name} lacks {key}")
            self.assertEqual(efx.validate(d, recipes.PRESETS.keys()), [], path.name)

    def test_file_name_matches_id_and_schema(self):
        for path in self.files():
            d = efx.load_effect(path)
            self.assertEqual(d["id"], path.stem)
            self.assertEqual(d["schema"], "bs.efx.v1")

    def test_paired_sfx_is_a_real_preset(self):
        for path in self.files():
            d = efx.load_effect(path)
            self.assertIn(d["paired_sfx"], recipes.PRESETS, path.name)

    def test_kinds_and_sources(self):
        for path in self.files():
            d = efx.load_effect(path)
            self.assertIn(d["kind"], ("vfx", "efx"))
            self.assertTrue(d["sources"] == "house choice" or isinstance(d["sources"], list))

    def test_still_time_is_inside_the_effect(self):
        for path in self.files():
            d = efx.load_effect(path)
            self.assertLessEqual(d["still"]["t_s"], d["duration_s"])

    def test_files_are_plain_json(self):
        for path in self.files():
            json.loads(path.read_text(encoding="utf-8"))


class TestValidate(unittest.TestCase):
    presets = list(recipes.PRESETS)

    def test_sample_effects_are_valid(self):
        self.assertEqual(efx.validate(sample_particles(), self.presets), [])
        self.assertEqual(efx.validate(sample_mesh(), self.presets), [])

    def test_missing_key_is_reported(self):
        d = sample_particles()
        del d["trigger"]
        self.assertIn("missing key: trigger", efx.validate(d, self.presets))

    def test_unknown_preset_is_reported(self):
        d = sample_particles()
        d["paired_sfx"] = "no-such-preset"
        self.assertTrue(any("not a preset" in e for e in efx.validate(d, self.presets)))

    def test_mesh_effect_needs_zero_particles(self):
        d = sample_mesh()
        d["particles"]["count"] = 5
        self.assertTrue(any("count == 0" in e for e in efx.validate(d, self.presets)))

    def test_particle_effect_needs_emitter(self):
        d = sample_particles()
        d["emitter"] = None
        self.assertTrue(any("emitter" in e for e in efx.validate(d, self.presets)))

    def test_range_order_and_colour_are_checked(self):
        d = sample_particles()
        d["particles"]["velocity_mps"] = [3.0, 1.0]
        self.assertTrue(any("lo <= hi" in e for e in efx.validate(d, self.presets)))
        d = sample_particles()
        d["look"]["colour"] = [1.5, 0.0, 0.0]
        self.assertTrue(any("colour" in e for e in efx.validate(d, self.presets)))

    def test_still_outside_duration_is_reported(self):
        d = sample_particles()
        d["still"]["t_s"] = 5.0
        self.assertTrue(any("duration_s" in e for e in efx.validate(d, self.presets)))

    def test_stretch_below_one_is_reported(self):
        d = sample_particles()
        d["particles"]["stretch"] = 0.5
        self.assertTrue(any("stretch" in e for e in efx.validate(d, self.presets)))


class TestMapping(unittest.TestCase):
    def test_frames(self):
        self.assertEqual(efx.frames(0.5, 24), 12)
        self.assertEqual(efx.frames(0.01, 24), 1)  # any positive time is at least one frame
        self.assertEqual(efx.frames(0.0, 24), 0)

    def test_still_frame_counts_from_one(self):
        d = sample_particles()
        d["still"]["t_s"] = 0.0
        self.assertEqual(efx.still_frame(d), 1)
        d["still"]["t_s"] = 0.5
        self.assertEqual(efx.still_frame(d), 13)

    def test_size_random(self):
        self.assertAlmostEqual(efx.size_random_from_range(0.05, 0.1), 0.5)
        self.assertEqual(efx.size_random_from_range(0.1, 0.1), 0.0)
        self.assertEqual(efx.size_random_from_range(0.0, 0.0), 0.0)

    def test_map_particle_settings(self):
        m = efx.map_particle_settings(sample_particles())
        self.assertEqual(m["count"], 10)
        self.assertEqual(m["frame_start"], 1)
        self.assertEqual(m["frame_end"], 13)           # 0.5 s at 24 fps is 12 frames after frame 1
        self.assertEqual(m["lifetime"], 24.0)          # 1.0 s at 24 fps
        self.assertAlmostEqual(m["normal_factor"], 2.0)   # mean of 1 and 3
        self.assertAlmostEqual(m["factor_random"], 1.0)   # half the spread
        self.assertAlmostEqual(m["particle_size"], 0.1)
        self.assertAlmostEqual(m["size_random"], 0.5)
        self.assertAlmostEqual(m["effector_gravity_weight"], 0.5)  # 4.905 / 9.81
        self.assertEqual(m["instance_stretch"], 4.0)
        self.assertEqual(m["rotation_mode"], "VEL")
        self.assertEqual(m["seed"], 3)

    def test_negative_gravity_is_buoyancy(self):
        d = sample_particles()
        d["particles"]["gravity_mps2"] = -9.81
        self.assertAlmostEqual(efx.map_particle_settings(d)["effector_gravity_weight"], -1.0)

    def test_no_alignment_means_no_rotation(self):
        d = sample_particles()
        d["particles"]["align_to_velocity"] = False
        self.assertEqual(efx.map_particle_settings(d)["rotation_mode"], "NONE")

    def test_every_particle_file_maps_to_sane_numbers(self):
        for path in efx.list_effect_files(EFX_DIR):
            d = efx.load_effect(path)
            if d["build"] != "particles":
                continue
            m = efx.map_particle_settings(d)
            self.assertGreater(m["count"], 0)
            self.assertGreater(m["lifetime"], 0)
            self.assertLessEqual(m["frame_start"], m["frame_end"])
            self.assertTrue(0.0 <= m["size_random"] <= 1.0)
            self.assertGreaterEqual(m["normal_factor"], d["particles"]["velocity_mps"][0])
            self.assertLessEqual(m["normal_factor"], d["particles"]["velocity_mps"][1])


class TestFlashEnvelope(unittest.TestCase):
    def test_shape(self):
        self.assertEqual(efx.flash_envelope(-0.1, 0.02, 0.03), 0.0)
        self.assertEqual(efx.flash_envelope(0.0, 0.02, 0.03), 0.0)
        self.assertAlmostEqual(efx.flash_envelope(0.01, 0.02, 0.03), 0.5)
        self.assertAlmostEqual(efx.flash_envelope(0.02, 0.02, 0.03), 1.0)
        self.assertAlmostEqual(efx.flash_envelope(0.05, 0.02, 0.03), math.exp(-1.0))

    def test_falls_monotonically_after_the_peak(self):
        vals = [efx.flash_envelope(0.02 + i * 0.01, 0.02, 0.03) for i in range(10)]
        self.assertEqual(vals, sorted(vals, reverse=True))


class TestGeometry(unittest.TestCase):
    def test_star_outline(self):
        pts = efx.star_outline(7, 0.2, 0.05)
        self.assertEqual(len(pts), 14)
        radii = [math.hypot(x, y) for x, y in pts]
        for i, r in enumerate(radii):
            self.assertAlmostEqual(r, 0.2 if i % 2 == 0 else 0.05)
        self.assertAlmostEqual(pts[0][0], 0.0, places=9)  # first spike points up (+y)
        self.assertGreater(pts[0][1], 0.0)

    def test_camera_looks_at_the_origin_column_from_minus_y(self):
        cam = efx.camera_for_still(sample_particles())
        self.assertEqual(cam["target"], (0.0, 0.0, 0.5))
        self.assertAlmostEqual(cam["location"][1], -2.0)
        self.assertGreater(cam["location"][2], 0.5)


class TestProofOutputsExist(unittest.TestCase):
    """The proof run wrote a still and a paired WAV per effect (skipped where those folders are absent)."""

    def test_stills_and_wavs(self):
        stills = CODE_ROOT / "renders" / "proof" / "efx"
        wavs = CODE_ROOT / "library" / "efx-sfx"
        if not stills.exists() or not wavs.exists():
            self.skipTest("proof outputs not present")
        for path in efx.list_effect_files(EFX_DIR):
            self.assertTrue(list(stills.glob(f"{path.stem}_v*.png")), f"no still for {path.stem}")
            self.assertTrue(list(wavs.glob(f"{path.stem}_v*.wav")), f"no wav for {path.stem}")


if __name__ == "__main__":
    unittest.main()
