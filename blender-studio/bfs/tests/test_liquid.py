"""Liquid shapes: drops stay in their cone, fall, lie flat on the floor; marks and pools behave; takes accept them."""
import math
import unittest

import _env  # noqa: F401

from bfs import liquid, take_fx


class Drops(unittest.TestCase):
    def test_drops_leave_inside_the_cone(self):
        for drop in liquid.drops(3, (0, 0, 1), (0, 0, 1), 3.0, 30.0, 60, 0.02):
            speed = math.sqrt(sum(v * v for v in drop["vel"]))
            self.assertGreaterEqual(drop["vel"][2] / speed, math.cos(math.radians(30.5)))

    def test_a_drop_falls_and_lies_flat_on_the_floor(self):
        drop = {"pos": [0.0, 0.0, 0.5], "vel": [1.0, 0.0, 1.0], "radius": 0.02, "late": 0.0}
        track = liquid.flight(drop, list(range(1, 61)), 30, floor=0.0)
        last = track[60]
        self.assertTrue(last[4])
        self.assertLess(abs(last[0][2]), 0.01)
        self.assertEqual(track[59][0], last[0])
        self.assertGreater(track[1][2], 1.0)                    # stretched while it flies

    def test_bad_values_are_refused(self):
        for bad in (dict(count=0), dict(speed=0), dict(size=0), dict(spread_deg=200)):
            args = dict(seed=1, origin=(0, 0, 0), direction=(0, 0, 1), speed=1.0, spread_deg=10.0, count=3, size=0.01)
            args.update(bad)
            with self.assertRaises(liquid.LiquidError):
                liquid.drops(**args)
        with self.assertRaises(liquid.LiquidError):
            liquid.liquid("tar")


class LayersAndBends(unittest.TestCase):
    def test_liquids_stack_in_their_real_order(self):
        bands = liquid.layered([("oil", 0.1), ("water", 0.2), ("honey", 0.05), ("mercury", 0.02)], 0.04)
        self.assertEqual(bands[0]["liquids"], ["mercury"])
        self.assertEqual(bands[-1]["liquids"], ["oil"])
        for a, b in zip(bands, bands[1:]):
            self.assertAlmostEqual(a["to"], b["from"], places=4)
            self.assertGreaterEqual(a["density"], b["density"])
        litres = sum((b["to"] - b["from"]) * math.pi * 0.04 ** 2 * 1000 for b in bands)
        self.assertAlmostEqual(litres, 0.37, places=3)

    def test_a_bent_stream_passes_its_places_and_flings_at_sharp_turns(self):
        places = [(0, 0, 1), (1, 0, 1), (1.05, 0, 1.4), (0.4, 0, 1.5)]
        path = liquid.through(places)
        for p in places:
            self.assertLess(min(math.dist(p, q) for q in path), 1e-6)
        self.assertTrue(liquid.flung(path, 4.0))
        straight = liquid.through([(0, 0, 1), (1, 0, 1), (2, 0, 1)])
        self.assertEqual(liquid.flung(straight, 4.0), [])

    def test_every_liquid_has_real_values_and_the_order_holds(self):
        from bfs import matter
        for name in liquid.LIQUIDS:
            matter.value(name, "viscosity_mpas", "liquids")
        self.assertEqual(matter.check_tools(), [])


class Marks(unittest.TestCase):
    def test_a_mark_is_closed_and_near_its_radius(self):
        ring = liquid.outline(5, 0.2, 48, 0.3, 6)
        radii = [math.hypot(x, y) for x, y in ring]
        self.assertEqual(len(ring), 48)
        self.assertGreater(min(radii), 0.1)
        self.assertLess(max(radii), 0.5)

    def test_a_pool_only_grows(self):
        sizes = [liquid.spread(k / 10) for k in range(11)]
        self.assertEqual(sizes, sorted(sizes))
        self.assertAlmostEqual(sizes[-1], 1.0)

    def test_takes_know_the_wet_kinds(self):
        got = take_fx.check([{"kind": k, "from_s": 0, "for_s": 1, "at": "point:0,0,0", "points": [[1, 0, 1]]}
                             for k in take_fx.WET])
        self.assertEqual(len(got), len(take_fx.WET))
        with self.assertRaises(take_fx.EffectError):
            take_fx.check([{"kind": "splash", "from_s": 0, "for_s": 1, "at": "point:0,0,0", "liquid": "tar"}])


class Dropping(unittest.TestCase):
    def test_drips_swell_then_fall_to_the_floor(self):
        tracks = liquid.drip(2, (0.0, 0.0, 1.0), range(1, 91), 30, every=0.5, hang=0.2, size=0.02)
        self.assertGreaterEqual(len(tracks), 5)
        first = tracks[0]
        self.assertLess(first[1][3], first[6][3])                 # it grows while it hangs
        self.assertTrue(first[90][4])                             # and ends as a mark on the floor
        self.assertLess(first[90][0][2], 0.02)

    def test_a_poured_stream_lands_on_the_floor(self):
        path = liquid.arc((0.0, 0.0, 1.0), (1.0, 0.0, 0.2))
        self.assertEqual(path[-1][1][2], 0.0)
        self.assertGreater(path[-1][1][0], 0.3)
        with self.assertRaises(liquid.LiquidError):
            liquid.arc((0.0, 0.0, 0.0), (1.0, 0.0, 0.0))

    def test_rain_and_trickles(self):
        drops = liquid.rain(1, (0.0, 0.0, 0.0), 1.0, 3.0, range(1, 31), 30, per_second=60)
        self.assertEqual(len(drops), 60)
        path = liquid.trickle(3, (0.0, 0.0, 1.0), 0.8)
        self.assertAlmostEqual(path[-1][2], 0.2, places=6)
        self.assertTrue(all(b[2] < a[2] for a, b in zip(path, path[1:])))


if __name__ == "__main__":
    unittest.main()
