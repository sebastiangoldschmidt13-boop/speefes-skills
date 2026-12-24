"""The tuning loop moves the right knob the right way, keeps only moves that help, and stops when it should."""
import _env  # noqa: F401
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

from bfs import autotune as at
from bfs import matchscore as ms


def picture(sky, ground):
    """Top third: sky (brightness sky), the rest: ground (brightness ground)."""
    img = np.zeros((90, 60, 3), dtype=np.float32)
    img[:30] = np.clip(sky, 0, 1)
    img[30:] = np.clip(ground, 0, 1)
    return img


REF = picture(0.8, 0.25)


def fake_evaluate(params):
    ours = picture(0.8 * params["sky"] / 2.0, 0.25 * params["gain"] / 1.0)
    return ms.compare(ms.analyse(REF), ms.analyse(ours))


class Knobs(unittest.TestCase):
    def test_a_knob_stays_inside_its_range_and_log_knobs_move_by_ratio(self):
        k = at.Knob("x", 1.0, 100.0, 10.0, log=True)
        up = k.moved(+1, 0.25)
        self.assertAlmostEqual(up / 10.0, 10.0 ** 0.5, places=6)                  # a quarter of two decades up
        self.assertEqual(k.moved(+1, 5.0), 100.0)                                   # clipped at the top
        with self.assertRaises(at.TuneError):
            at.Knob("bad", 2.0, 1.0, 1.5)
        with self.assertRaises(at.TuneError):
            at.Knob("bad", 1.0, 2.0, 3.0)

    def test_affects_matches_a_name_or_a_prefix(self):
        k = at.Knob("sky", 0, 4, 2, affects=[("band_luma_0", 1), ("edge", -1)])
        self.assertEqual(k.effect_on("band_luma_0"), 1)
        self.assertEqual(k.effect_on("edge_band_3"), -1)
        self.assertEqual(k.effect_on("band_luma_5"), 0)


class Loop(unittest.TestCase):
    def knobs(self, sky=1.0, gain=2.0):
        return [at.Knob("sky", 0.2, 6.0, sky, log=True, affects=[("band_luma_0", 1), ("band_luma_1", 1), ("band_luma_2", 1)]),
                at.Knob("gain", 0.2, 6.0, gain, log=True, affects=[("band_luma_6", 1), ("band_luma_7", 1), ("band_luma_8", 1), ("band_luma_9", 1)])]

    def test_it_raises_a_dark_sky_and_lowers_a_bright_ground(self):
        r = at.tune(self.knobs(), fake_evaluate, budget=40, target=99.0, step=0.12)
        self.assertGreater(r["best_score"], r["history"][0]["score"] + 15)
        self.assertGreater(r["best_params"]["sky"], 1.0)                              # the sky started too dark
        self.assertLess(r["best_params"]["gain"], 2.0)                                # the ground started too bright
        self.assertAlmostEqual(r["best_params"]["sky"], 2.0, delta=0.5)

    def test_scores_never_get_worse_as_the_best_is_kept(self):
        r = at.tune(self.knobs(), fake_evaluate, budget=25, target=99.0)
        best = r["history"][0]["score"]
        for h in r["history"]:
            best = max(best, h["score"])
        self.assertEqual(r["best_score"], best)

    def test_it_stops_at_the_target_the_budget_and_when_nothing_is_left(self):
        r = at.tune(self.knobs(2.0, 1.0), fake_evaluate, budget=10, target=90.0)
        self.assertEqual(r["trials"], 1)                                              # already at the target: one measurement
        r = at.tune(self.knobs(), fake_evaluate, budget=3, target=99.9)
        self.assertLessEqual(r["trials"], 3)
        r = at.tune([at.Knob("unrelated", 0, 1, 0.5, affects=[("pct_", 1)])], fake_evaluate_nokeys, budget=20, target=99.9)
        self.assertLess(r["trials"], 20)

    def test_a_knob_not_listed_is_never_moved(self):
        r = at.tune(self.knobs(), fake_evaluate, budget=12)
        self.assertEqual(set(r["best_params"]), {"sky", "gain"})


def fake_evaluate_nokeys(params):
    return ms.compare(ms.analyse(REF), ms.analyse(picture(0.3, 0.9)))


class RealCommands(unittest.TestCase):
    def test_a_spec_with_a_render_command_runs_and_writes_only_new_files(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            Image.fromarray((REF * 255).astype(np.uint8)).save(d / "ref.png")
            script = d / "render.py"
            script.write_text("import sys\nfrom PIL import Image\nimport numpy as np\nsky=float(sys.argv[2]); gain=float(sys.argv[3])\n"
                              "a=np.zeros((90,60,3),np.float32); a[:30]=min(1,0.8*sky/2.0); a[30:]=min(1,0.25*gain)\n"
                              "Image.fromarray((a*255).astype(np.uint8)).save(sys.argv[1])\n", encoding="utf-8")
            (d / "regions.json").write_text(json.dumps({"sky": [0, 0, 1, 0.3], "ground": [0, 0.7, 1, 1]}), encoding="utf-8")
            spec = {"reference": str(d / "ref.png"), "workdir": str(d / "work"), "size": [60, 90], "regions": str(d / "regions.json"),
                    "render": [sys.executable, str(script), "{png}", "{sky}", "{gain}"],
                    "knobs": [{"name": "sky", "lo": 0.2, "hi": 6.0, "start": 1.0, "log": True, "affects": [["band_luma_0", 1], ["band_luma_1", 1], ["band_luma_2", 1]]},
                              {"name": "gain", "lo": 0.2, "hi": 6.0, "start": 2.0, "log": True, "affects": [["band_luma_6", 1], ["band_luma_7", 1], ["band_luma_8", 1], ["band_luma_9", 1]]}],
                    "budget": 20, "target": 98.0}
            (d / "spec.json").write_text(json.dumps(spec), encoding="utf-8")
            self.assertEqual(at.main([str(d / "spec.json")]), 0)
            best = json.loads((d / "work" / "best.json").read_text(encoding="utf-8"))
            self.assertGreater(best["best_score"], 90.0)
            self.assertTrue((d / "work" / "trial_00.png").exists())
            self.assertEqual(at.main([str(d / "spec.json")]), 2)                      # the same workdir again: refused

    def test_a_missing_placeholder_or_failing_render_is_a_clear_error(self):
        with self.assertRaises(at.TuneError):
            at._format(["{nothing}"], {"a": 1})
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            from PIL import Image
            Image.fromarray((REF * 255).astype(np.uint8)).save(d / "ref.png")
            spec = {"reference": str(d / "ref.png"), "workdir": str(d / "w"), "render": [sys.executable, "-c", "raise SystemExit(3)"],
                    "knobs": [{"name": "k", "lo": 0, "hi": 1, "start": 0.5}]}
            (d / "s.json").write_text(json.dumps(spec), encoding="utf-8")
            self.assertEqual(at.main([str(d / "s.json")]), 2)


if __name__ == "__main__":
    unittest.main()
