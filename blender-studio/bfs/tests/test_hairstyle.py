"""Hair shaping does what it says and the check notices when it does not."""
import unittest

import _env  # noqa: F401

from bfs import cast, groom, hairstyle


class Shaping(unittest.TestCase):
    def test_wrong_settings_are_refused(self):
        for bad in (dict(type="5a"), dict(density="dense"), dict(parting="top"), dict(length={"top": 3}),
                    dict(length={"beard": 1}), dict(sweep=2)):
            with self.assertRaises(groom.GroomError, msg=bad):
                groom.shaping("shag", bad)
        self.assertEqual(groom.shaping("curls")["type"], "3b")

    def test_length_density_and_thickness(self):
        def run(**hair):
            return hairstyle.lengths(*groom.hairs("shag", 3, 0.2, 0.4, hair))
        base = run()
        longer, shorter = run(length={"back": 1.4}), run(length={"back": 0.6})
        self.assertGreater(longer["back"]["mean_cm"], base["back"]["mean_cm"] * 1.2)
        self.assertLess(shorter["back"]["mean_cm"], base["back"]["mean_cm"] * 0.8)
        self.assertAlmostEqual(longer["fringe"]["mean_cm"], base["fringe"]["mean_cm"], delta=0.8)
        self.assertGreater(run(density="thick")["back"]["hairs"], run(density="thin")["back"]["hairs"] * 1.7)

    def test_curly_hair_gets_more_points_and_coils_sit_shorter(self):
        made, guides = groom.hairs("curls", 3, 0.1, 0.5, {"type": "4c"})
        self.assertEqual(len(made[0]["points"]), 16)
        loose = hairstyle.lengths(*groom.hairs("bob", 3, 0.1, 0.0, {"type": "1b"}))
        coiled = hairstyle.lengths(*groom.hairs("bob", 3, 0.1, 0.0, {"type": "4c"}))
        self.assertLess(coiled["back"]["mean_cm"], loose["back"]["mean_cm"] * 0.9)

    def test_a_parting_parts_and_a_sweep_moves_the_fringe(self):
        for parting in ("left", "middle", "right"):
            settings = groom.shaping("bob", {"parting": parting})
            self.assertGreater(hairstyle.parted(groom.shape_guides(groom.style("bob"), settings), settings), 0.7, parting)
        tip = lambda sweep: sum(g["points"][-1][0] for g in groom.shape_guides(
            groom.style("shag"), groom.shaping("shag", {"sweep": sweep})) if g["region"] == "fringe")
        self.assertGreater(tip(0.8), tip(-0.8) + 0.5)

    def test_every_lock_has_a_region(self):
        for style in groom.STYLES:
            self.assertTrue(all(g.get("region") in groom.REGIONS for g in groom.style(style)), style)


class LineAndProduct(unittest.TestCase):
    def test_the_hairline_is_painted_where_it_is_asked(self):
        look = cast.look_of(str(cast.LOOKS / "realistic" / "rival.json"))
        rows = {}
        for line in ("low", "medium", "high", "receding"):
            made = dict(look, hair=dict(look["hair"], hairline=line, line_shape="straight"))
            rows[line] = hairstyle.hairline(made)["middle_cm"]
        self.assertGreater(rows["low"], rows["medium"])
        self.assertGreater(rows["medium"], rows["high"])
        self.assertLessEqual(rows["receding"], rows["high"])

    def test_shapes_move_the_line(self):
        peak = groom.hairline_rows(groom.shaping("short", {"line_shape": "peak"}))
        self.assertGreater(peak[16], peak[8])
        temples = groom.hairline_rows(groom.shaping("short", {"line_shape": "temples"}))
        self.assertLess(temples[4], temples[16])

    def test_gel_holds_and_wet_darkens_and_flattens(self):
        self.assertGreater(groom.PRODUCTS["gel"]["hold"], 1)
        self.assertLess(groom.PRODUCTS["wet"]["tone"], 1)
        loose = hairstyle.volume(groom.hairs("shag", 3, 0.2, 0.8, {})[0])
        gel = hairstyle.volume(groom.hairs("shag", 3, 0.2, 0.8, {"product": "gel"})[0])
        total = lambda v: v["above_cm"] + v["beside_cm"] + v["behind_cm"]
        self.assertLess(total(gel), total(loose))
        stiff = lambda hair: sum(g["stiff"] for g in groom.hairs("shag", 3, 0.05, 0.5, hair)[1])
        self.assertGreater(stiff({"product": "spray"}), stiff({}) * 1.8)


class Checks(unittest.TestCase):
    def test_every_cast_look_reads_and_keeps_its_eyes_clear(self):
        for path in sorted(cast.LOOKS.glob("*.json")):
            report = hairstyle.measure(cast.look_of(path.stem), density=0.35)
            self.assertLessEqual(report.get("eyes_covered", 0), hairstyle.EYES_CLEAR, f"{path.stem}: {report}")

    def test_a_bare_head_is_reported(self):
        none = hairstyle.coverage([])
        self.assertEqual(none["top"], 0.0)


if __name__ == "__main__":
    unittest.main()
