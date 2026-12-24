"""Hit timing and spectral balance on built signals: clicks at known times, shifted, missing, extra, and a dull copy."""
import _env  # noqa: F401
import tempfile
import unittest
from pathlib import Path

import numpy as np

from bfs import deliver, soundsync as ss

SR = ss.SR
FPS = 30.0


def clicks(times, strengths=None, seconds=6.0, noise=0.003, seed=1):
    """Background noise with a decaying noise burst (20 ms) at each time."""
    rng = np.random.default_rng(seed)
    x = rng.normal(0, noise, int(seconds * SR)).astype(np.float32)
    n = int(0.05 * SR)
    burst = rng.normal(0, 1, n) * np.exp(-np.arange(n) / (0.012 * SR))
    for i, t in enumerate(times):
        k = int(t * SR)
        amp = (strengths[i] if strengths else 0.6)
        x[k:k + n] += (amp * burst)[:len(x) - k].astype(np.float32)
    return x


class Hits(unittest.TestCase):
    def test_clicks_are_found_where_they_are(self):
        times = [1.0, 2.0, 3.0, 4.5]
        found = ss.hits_of(clicks(times))
        self.assertEqual(len(found), 4)
        for (t, _), want in zip(found, times):
            self.assertAlmostEqual(t, want, delta=0.04)

    def test_silence_and_a_flat_hiss_have_no_hits(self):
        self.assertEqual(ss.hits_of(np.zeros(SR * 2, dtype=np.float32)), [])
        hiss = np.random.default_rng(3).normal(0, 0.05, SR * 3).astype(np.float32)
        self.assertLessEqual(len(ss.strong(ss.hits_of(hiss), 0.9)), 3)       # noise alone does not make a rhythm

    def test_two_bursts_closer_than_the_gap_are_one_hit(self):
        self.assertEqual(len(ss.hits_of(clicks([1.0, 1.04]))), 1)

    def test_the_start_of_the_file_is_not_a_hit(self):
        x = clicks([0.005, 1.0])                                            # a burst right at the start, one real hit
        found = ss.hits_of(x)
        self.assertEqual(len(found), 1)
        self.assertAlmostEqual(found[0][0], 1.0, delta=0.04)

    def test_strong_keeps_only_the_loud_ones(self):
        found = ss.hits_of(clicks([1.0, 2.0, 3.0], strengths=[0.8, 0.012, 0.8]))
        self.assertEqual(len(ss.strong(found, 0.3)), 2)


class Matching(unittest.TestCase):
    def setUp(self):
        self.ref = clicks([1.0, 2.0, 3.0, 4.0])
        late = 2 / FPS                                                       # ours: two frames late, the 3.0 s hit missing, one extra
        self.ours = clicks([1.0 + late, 2.0 + late, 4.0 + late, 5.0], seed=2)

    def test_matched_missing_and_extra(self):
        result = ss.analyse(self.ref, self.ours, FPS)
        self.assertEqual((result["matched"], result["missing_count"], result["extra_count"]), (3, 1, 1))
        self.assertAlmostEqual(result["missing"][0]["time_s"], 3.0, delta=0.05)
        self.assertEqual(result["missing"][0]["frame"], 91)
        self.assertAlmostEqual(result["offset_frames"]["median"], 2.0, delta=0.9)
        self.assertEqual(ss.exit_code(result), 1)

    def test_a_copy_matches_everything_on_the_frame(self):
        result = ss.analyse(self.ref, self.ref.copy(), FPS)
        self.assertEqual((result["missing_count"], result["extra_count"]), (0, 0))
        self.assertEqual(result["offset_frames"]["on_frame"], result["offset_frames"]["count"])
        self.assertEqual(ss.exit_code(result), 0)
        self.assertFalse(any(b["flag"] for b in result["bands"]))

    def test_a_hit_outside_the_tolerance_does_not_match(self):
        m = ss.match([(1.0, 1.0)], [(1.25, 1.0)], 0.1)
        self.assertEqual((len(m["matched"]), len(m["missing"]), len(m["extra"])), (0, 1, 1))
        one = ss.match([(1.0, 1.0), (1.05, 1.0)], [(1.02, 1.0)], 0.1)       # one of ours can match only one of theirs
        self.assertEqual((len(one["matched"]), len(one["missing"])), (1, 1))

    def test_impact_frames_say_how_far_the_nearest_hit_is(self):
        result = ss.analyse(self.ref, self.ours, FPS, impacts=[31, 91])      # 1.0 s is frame 31, 3.0 s is frame 91
        first, second = result["impacts"]
        self.assertAlmostEqual(first["reference_offset_frames"], 0.0, delta=1.2)
        self.assertAlmostEqual(first["our_offset_frames"], 2.0, delta=1.5)
        self.assertGreater(abs(second["our_offset_frames"]), 20)            # nothing of ours near 3.0 s: the nearest is a second away
        self.assertIsNone(ss.impact_offsets([], [31], FPS)[0])


class Balance(unittest.TestCase):
    def test_a_dull_copy_is_named_in_the_high_bands(self):
        rng = np.random.default_rng(5)
        ref = rng.normal(0, 0.1, SR * 3).astype(np.float32)                  # a flat spectrum
        dull = np.convolve(ref, np.ones(16) / 16, mode="same").astype(np.float32)    # a moving average takes the highs away
        rows = ss.compare_bands(ss.band_levels(ref), ss.band_levels(dull))
        flagged = {r["hz"] for r in rows if r["flag"]}
        self.assertTrue({4000, 8000} <= flagged, rows)
        self.assertFalse(any(r["flag"] for r in ss.compare_bands(ss.band_levels(ref), ss.band_levels(ref * 0.5))))   # level is not balance

    def test_the_result_can_be_written_as_json(self):
        import json
        json.dumps(ss.analyse(clicks([1.0, 2.0]), clicks([1.0, 2.5], seed=6), FPS, impacts=[31]))

    def test_the_report_lines_name_what_is_wrong(self):
        ref = clicks([1.0, 2.0, 3.0])
        text = "\n".join(ss.lines(ss.analyse(ref, clicks([1.0, 2.0], seed=4), FPS)))
        self.assertIn("missing in ours (1)", text)
        self.assertIn("balance (ours minus reference", text)


class Files(unittest.TestCase):
    @unittest.skipUnless(Path(str(deliver.FFMPEG)).exists(), "ffmpeg not found")
    def test_a_wav_is_read_through_ffmpeg(self):
        x = clicks([1.0, 2.0], seconds=3.0)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.wav"
            ss.write_wav(path, x)
            back = ss.load_audio(path)
            self.assertAlmostEqual(len(back) / SR, 3.0, delta=0.05)
            self.assertEqual(len(ss.hits_of(back)), 2)
            with self.assertRaises(ss.SyncError):
                ss.load_audio(Path(folder) / "none.wav")


if __name__ == "__main__":
    unittest.main()
