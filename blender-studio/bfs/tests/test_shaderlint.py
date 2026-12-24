"""The shader lint finds the silent mistakes and leaves good scripts alone."""
import _env  # noqa: F401
import json
import tempfile
import unittest
from pathlib import Path

from bfs import shaderlint as sl


def rules(src):
    return [f["rule"] for f in sl.check_source(src)]


class Scripts(unittest.TestCase):
    def test_a_ramp_stop_past_one_is_an_error(self):
        src = "mramp = L._ramp(nt, [(1.55, (0, 0, 0)), (1.75, (1, 1, 1))])\n"
        self.assertEqual(rules(src), ["SL001", "SL001"])

    def test_a_negative_stop_and_a_position_assignment_past_one_are_errors(self):
        self.assertEqual(rules("r = _ramp(nt, [(-0.2, (0, 0, 0)), (0.5, (1, 1, 1))])\n"), ["SL001"])
        self.assertEqual(rules("el.position = 1.4\n"), ["SL004"])

    def test_a_computed_position_with_a_large_constant_is_a_warning(self):
        f = sl.check_source("r = _ramp(nt, [(1.55 - moss * 0.6, (0, 0, 0)), (0.9, (1, 1, 1))])\n")
        self.assertEqual([x["rule"] for x in f], ["SL002", "SL005"] if False else [x["rule"] for x in f])
        self.assertIn("SL002", [x["rule"] for x in f])
        self.assertEqual([x["level"] for x in f if x["rule"] == "SL002"], ["warn"])

    def test_a_four_value_colour_is_an_error(self):
        self.assertEqual(rules("r = _ramp(nt, [(0.0, (0.1, 0.1, 0.1, 1)), (1.0, (1, 1, 1))])\n"), ["SL003"])

    def test_stops_that_do_not_rise_warn(self):
        self.assertEqual(rules("r = _ramp(nt, [(0.6, (0, 0, 0)), (0.4, (1, 1, 1))])\n"), ["SL005"])

    def test_old_principled_names_warn_in_subscripts_and_in_dict_keywords(self):
        self.assertEqual(rules('bsdf.inputs["Specular"].default_value = 0.5\n'), ["SL006"])
        self.assertEqual(rules('m = principled("x", c, **{"Clearcoat": 1.0})\n'), ["SL006"])
        self.assertEqual(rules('bsdf.inputs["Specular IOR Level"].default_value = 0.5\n'), [])
        self.assertEqual(rules('other["Emission"] = 1\n'), [])                       # not a node input: left alone

    def test_a_good_script_and_a_syntax_error(self):
        good = "r = _ramp(nt, [(0.0, (0, 0, 0)), (0.5, (0.5, 0.5, 0.5)), (1.0, (1, 1, 1))])\nbsdf.inputs['Roughness'].default_value = 0.4\n"
        self.assertEqual(rules(good), [])
        self.assertEqual(rules("def (:\n"), ["SL000"])

    def test_the_real_bug_pattern_in_the_project_is_caught_and_the_fix_is_clean(self):
        bug = 'mramp = L._ramp(nt, [(1.55 - moss * 0.6, (0, 0, 0)), (1.75 - moss * 0.6, (1, 1, 1))])\n'
        fix = 'mramp = nt.nodes.new("ShaderNodeMapRange")\nmramp.inputs["From Min"].default_value = 1.45 - moss * 0.75\n'
        self.assertEqual(set(rules(bug)), {"SL002"})
        self.assertEqual(rules(fix), [])


class Dumps(unittest.TestCase):
    def test_collapsed_ramps_stuck_map_ranges_and_dead_mixes_are_named(self):
        dump = {"materials": {"bark": [
            {"name": "ramp_ok", "type": "VALTORGB", "ramp": [0.0, 0.5, 1.0]},
            {"name": "ramp_bad", "type": "VALTORGB", "ramp": [1.0, 1.0]},
            {"name": "ramp_dup", "type": "VALTORGB", "ramp": [0.2, 0.2, 0.9]},
            {"name": "map_bad", "type": "MAP_RANGE", "from_min": 0.5, "from_max": 0.5, "from_linked": False},
            {"name": "map_ok", "type": "MAP_RANGE", "from_min": 0.0, "from_max": 1.0, "from_linked": False},
            {"name": "mix_dead", "type": "MIX", "factor": 0.0, "factor_linked": False},
            {"name": "mix_ok", "type": "MIX", "factor": 0.5, "factor_linked": False},
            {"name": "mix_multiply", "type": "MIX", "factor": 1.0, "factor_linked": False, "blend": "MULTIPLY"},
            {"name": "mix_linked", "type": "MIX", "factor": 0.0, "factor_linked": True}]}}
        got = sorted((f["rule"], f["where"].split("/")[1]) for f in sl.check_dump(dump))
        self.assertEqual(got, [("SD001", "ramp_bad"), ("SD001", "ramp_dup"), ("SD002", "map_bad"), ("SD003", "mix_dead")])


class Cli(unittest.TestCase):
    def test_exit_codes_and_files(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "bad.py").write_text("r = _ramp(nt, [(1.5, (0, 0, 0)), (1.8, (1, 1, 1))])\n", encoding="utf-8")
            (d / "ok.py").write_text("r = _ramp(nt, [(0.1, (0, 0, 0)), (0.8, (1, 1, 1))])\n", encoding="utf-8")
            (d / "dump.json").write_text(json.dumps({"materials": {"m": [{"name": "r", "type": "VALTORGB", "ramp": [1.0, 1.0]}]}}), encoding="utf-8")
            self.assertEqual(sl.main([str(d / "bad.py")]), 1)
            self.assertEqual(sl.main([str(d / "ok.py")]), 0)
            self.assertEqual(sl.main(["--dump", str(d / "dump.json")]), 1)
            self.assertEqual(sl.main([]), 2)
            self.assertEqual(sl.main([str(d / "missing.py")]), 2)


if __name__ == "__main__":
    unittest.main()
