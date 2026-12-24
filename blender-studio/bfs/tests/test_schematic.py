"""Tests for the pure-Python schematic readers (bfs/schematic). Every file read here is written by the test itself,
with the inverse of the reader (NBT writer + bit packer), into a temp folder."""

import gzip
import random
import unittest

import _env  # noqa: F401
from pathlib import Path

from bfs import saveguard
from bfs.schematic import UnreadableSchematic, catalog, detect_format, nbt, read_any
from bfs.schematic import litematic as lm
from bfs.schematic import sponge as sp

STONE, OAK, GLASS, LOG, STAIRS = "minecraft:stone", "minecraft:oak_planks", "minecraft:glass", "minecraft:oak_log", "minecraft:oak_stairs"


def signed(n):
    n &= (1 << 64) - 1
    return n - (1 << 64) if n >= 1 << 63 else n


def palette6():
    return [{"Name": "minecraft:air"}, {"Name": STONE}, {"Name": OAK}, {"Name": GLASS},
            {"Name": LOG, "Properties": {"axis": "y"}}, {"Name": STAIRS, "Properties": {"facing": "north", "half": "bottom"}}]


class NbtRoundTrip(unittest.TestCase):
    def test_types_survive(self):
        root = {
            "b": nbt.Byte(-5), "s": nbt.Short(-300), "i": nbt.Int(70000), "l": nbt.Long(-(1 << 62)),
            "f": nbt.Float(1.5), "d": 2.25, "str": "héllo", "ba": nbt.ByteArray(b"\x00\x01\xff"),
            "ia": nbt.IntArray([1, -2, 3]), "la": nbt.LongArray([-1, 0, 1 << 62]),
            "list": nbt.TypedList([nbt.Int(1), nbt.Int(2)], nbt.TAG_INT), "empty": nbt.TypedList([], nbt.TAG_COMPOUND),
            "nested": {"x": nbt.Int(1)},
        }
        name, back = nbt.loads(nbt.dumps("root", root))
        self.assertEqual(name, "root")
        self.assertEqual(back, root)
        for k in ("b", "s", "i", "l"):
            self.assertIs(type(back[k]), type(root[k]))
        self.assertIsInstance(back["la"], nbt.LongArray)
        self.assertEqual(back["empty"].tag, nbt.TAG_COMPOUND)

    def test_unsigned_long_is_written_as_signed(self):
        _, back = nbt.loads(nbt.dumps("", {"la": nbt.LongArray([(1 << 64) - 1])}))
        self.assertEqual(list(back["la"]), [-1])

    def test_truncated_and_bad_root_raise(self):
        good = nbt.dumps("", {"a": nbt.Int(1)})
        with self.assertRaises(nbt.NBTError):
            nbt.loads(good[:-3])
        with self.assertRaises(nbt.NBTError):
            nbt.loads(b"\x01\x00\x00\x05")        # root is not a compound


class BitPacking(unittest.TestCase):
    def test_bits_for_palette(self):
        cases = {1: 2, 2: 2, 4: 2, 5: 3, 8: 3, 9: 4, 16: 4, 17: 5, 32: 5, 33: 6, 64: 6, 65: 7, 679: 10, 1635: 11}
        for size, bits in cases.items():
            self.assertEqual(lm.bits_for_palette(size), bits, size)
        with self.assertRaises(lm.LitematicError):
            lm.bits_for_palette(0)

    def test_entry_spans_two_longs(self):
        # 5 bits per entry: entry 12 occupies stream bits 60..64, so 4 bits in long 0 and 1 bit in long 1.
        values = [0] * 12 + [31]
        longs = lm.pack_bits(values, 5, spanning=True)
        self.assertEqual(longs, [signed(0xF << 60), 1])
        self.assertEqual(list(lm.unpack_bits(longs, 5, 13, spanning=True)), values)

    def test_non_spanning_rule_differs(self):
        values = [0] * 12 + [31]
        longs = lm.pack_bits(values, 5, spanning=False)       # 12 entries per long, the 13th starts a new long
        self.assertEqual(longs, [0, 31])
        self.assertEqual(list(lm.unpack_bits(longs, 5, 13, spanning=False)), values)
        # reading those longs with the spanning rule gives a different answer: the two rules are not interchangeable
        self.assertNotEqual(list(lm.unpack_bits(longs, 5, 13, spanning=True)), values)

    def test_round_trip_every_width(self):
        rnd = random.Random(7)
        for bits in range(2, 13):
            for count in (1, 2, 63, 64, 65, 200):
                values = [rnd.randrange(1 << bits) for _ in range(count)]
                for spanning in (True, False):
                    longs = lm.pack_bits(values, bits, spanning)
                    want = lm.spanning_length(count, bits) if spanning else lm.nonspanning_length(count, bits)
                    self.assertEqual(len(longs), want, (bits, count, spanning))
                    self.assertEqual(list(lm.unpack_bits(longs, bits, count, spanning)), values, (bits, count, spanning))

    def test_value_too_wide_is_refused(self):
        with self.assertRaises(ValueError):
            lm.pack_bits([4], 2)


class SyntheticLitematic(_env.TempRootsCase):
    def write(self, regions, name="t.litematic", **kw):
        p = self.repo / name
        lm.write_litematic(p, regions, **kw)
        return p

    def test_palette_lookup_and_positions(self):
        sx, sy, sz = 3, 2, 4                                   # 24 cells, 3 bits each = 72 bits: crosses a long boundary
        cells = [0] * (sx * sy * sz)

        def put(x, y, z, v):
            cells[x + z * sx + y * sx * sz] = v

        put(0, 0, 0, 1)
        put(2, 0, 0, 2)
        put(0, 0, 3, 3)
        put(1, 1, 2, 4)
        put(2, 1, 3, 5)
        path = self.write([{"name": "main", "size": (sx, sy, sz), "palette": palette6(), "cells": cells}])
        res = lm.read_litematic(path)
        self.assertEqual((res.version, len(res.regions)), (6, 1))
        r = res.regions[0]
        self.assertEqual((r.size, r.bits, r.packing), ((3, 2, 4), 3, "spanning"))
        self.assertEqual([p["name"] for p in r.palette], ["minecraft:air", STONE, OAK, GLASS, LOG, STAIRS])
        self.assertEqual(r.palette[4]["properties"], {"axis": "y"})
        self.assertEqual(r.palette[5]["properties"], {"facing": "north", "half": "bottom"})
        self.assertEqual(r.palette[0]["properties"], {})
        self.assertEqual(r.block_at(0, 0, 0)["name"], STONE)
        self.assertEqual(r.block_at(1, 1, 2)["name"], LOG)
        self.assertEqual(r.block_at(2, 1, 3)["properties"]["half"], "bottom")
        got = sorted(r.iter_blocks())
        self.assertEqual(got, sorted([(0, 0, 0, STONE), (2, 0, 0, OAK), (0, 0, 3, GLASS), (1, 1, 2, LOG), (2, 1, 3, STAIRS)]))
        self.assertEqual(r.non_air_count(), 5)
        self.assertEqual(res.non_air_total(), 5)
        self.assertEqual(res.metadata["TotalBlocks"], 5)          # the writer's count agrees with the reader's
        self.assertEqual(r.name_counts()[STONE], 1)

    def test_x_fastest_then_z_then_y(self):
        sx, sy, sz = 3, 2, 2
        for (x, y, z) in ((1, 0, 0), (0, 0, 1), (0, 1, 0), (2, 1, 1)):
            cells = [0] * 12
            cells[x + z * sx + y * sx * sz] = 1
            path = self.repo / f"order_{x}{y}{z}.litematic"
            lm.write_litematic(path, [{"name": "r", "size": (sx, sy, sz), "palette": palette6(), "cells": cells}])
            blocks = list(lm.read_litematic(path).regions[0].iter_blocks())
            self.assertEqual(blocks, [(x, y, z, STONE)])

    def test_random_fill_matches_across_all_palette_widths(self):
        rnd = random.Random(11)
        for n_pal in (3, 5, 9, 17, 33, 70, 300):
            palette = [{"Name": "minecraft:air"}] + [{"Name": f"minecraft:b{i}"} for i in range(1, n_pal)]
            size = (5, 3, 7)
            cells = [rnd.randrange(n_pal) for _ in range(5 * 3 * 7)]
            path = self.repo / f"rand_{n_pal}.litematic"
            lm.write_litematic(path, [{"name": "r", "size": size, "palette": palette, "cells": cells}])
            r = lm.read_litematic(path).regions[0]
            self.assertEqual(list(r.states), cells, n_pal)
            self.assertEqual(r.bits, lm.bits_for_palette(n_pal))
            self.assertEqual(r.non_air_count(), sum(1 for c in cells if c != 0))

    def test_negative_size_uses_absolute_value(self):
        cells = [1] * 24
        path = self.write([{"name": "n", "size": (-3, 2, -4), "palette": palette6(), "cells": cells}])
        r = lm.read_litematic(path).regions[0]
        self.assertEqual((r.size, r.raw_size), ((3, 2, 4), (-3, 2, -4)))
        self.assertEqual(r.non_air_count(), 24)

    def test_two_regions_and_a_single_entry_palette(self):
        path = self.write([
            {"name": "a", "size": (2, 2, 2), "palette": [{"Name": "minecraft:air"}], "cells": [0] * 8},
            {"name": "b", "size": (2, 1, 1), "palette": palette6(), "cells": [1, 2]},
        ])
        res = lm.read_litematic(path)
        self.assertEqual([r.name for r in res.regions], ["a", "b"])
        self.assertEqual(res.regions[0].bits, 2)                  # the minimum is 2 even for one palette entry
        self.assertEqual(res.regions[0].non_air_count(), 0)
        self.assertEqual(res.non_air_total(), 2)

    def test_cave_air_is_not_counted(self):
        pal = [{"Name": "minecraft:air"}, {"Name": "minecraft:cave_air"}, {"Name": "minecraft:void_air"}, {"Name": STONE}]
        path = self.write([{"name": "r", "size": (2, 2, 1), "palette": pal, "cells": [0, 1, 2, 3]}])
        self.assertEqual(lm.read_litematic(path).non_air_total(), 1)

    def test_non_spanning_layout_is_detected_by_length(self):
        # 6 bits, 21 cells: the spanning rule needs 2 longs, the non-spanning rule needs 3, so the length tells them apart
        palette = [{"Name": "minecraft:air"}] + [{"Name": f"minecraft:b{i}"} for i in range(1, 40)]
        cells = [(i * 7) % 40 for i in range(21)]
        root = lm.build_litematic_root([{"name": "r", "size": (21, 1, 1), "palette": palette, "cells": cells}])
        root["Regions"]["r"]["BlockStates"] = nbt.LongArray(lm.pack_bits(cells, 6, spanning=False))
        self.assertEqual(len(root["Regions"]["r"]["BlockStates"]), 3)
        path = self.repo / "nonspan.litematic"
        nbt.dump_file(path, "", root)
        r = lm.read_litematic(path).regions[0]
        self.assertEqual(r.packing, "nonspanning")
        self.assertEqual(list(r.states), cells)

    def test_wrong_long_count_is_refused_not_guessed(self):
        palette = [{"Name": "minecraft:air"}] + [{"Name": f"minecraft:b{i}"} for i in range(1, 40)]
        root = lm.build_litematic_root([{"name": "r", "size": (21, 1, 1), "palette": palette, "cells": [0] * 21}])
        root["Regions"]["r"]["BlockStates"] = nbt.LongArray([0] * 7)
        path = self.repo / "badlen.litematic"
        nbt.dump_file(path, "", root)
        with self.assertRaises(lm.LitematicError) as cm:
            lm.read_litematic(path)
        self.assertIn("longs", str(cm.exception))

    def test_palette_index_outside_palette_is_refused(self):
        root = lm.build_litematic_root([{"name": "r", "size": (2, 1, 1), "palette": palette6()[:5], "cells": [1, 4]}])
        # 5 entries -> 3 bits; write the value 7, which a 3-bit field holds but the palette does not
        root["Regions"]["r"]["BlockStates"] = nbt.LongArray(lm.pack_bits([1, 7], 3))
        path = self.repo / "badidx.litematic"
        nbt.dump_file(path, "", root)
        with self.assertRaises(lm.LitematicError) as cm:
            lm.read_litematic(path)
        self.assertIn("outside the palette", str(cm.exception))

    def test_unchecked_version_and_non_litematic_are_refused(self):
        root = lm.build_litematic_root([{"name": "r", "size": (1, 1, 1), "palette": palette6(), "cells": [1]}], version=3)
        path = self.repo / "v3.litematic"
        nbt.dump_file(path, "", root)
        with self.assertRaises(lm.LitematicError) as cm:
            lm.read_litematic(path)
        self.assertIn("Version 3", str(cm.exception))
        junk = self.repo / "junk.litematic"
        junk.write_bytes(gzip.compress(b"not nbt at all"))
        with self.assertRaises(lm.LitematicError):
            lm.read_litematic(junk)
        plain = self.repo / "plain.litematic"
        plain.write_bytes(b"\x00\x01\x02")
        with self.assertRaises(lm.LitematicError):
            lm.read_litematic(plain)


class SyntheticSponge(_env.TempRootsCase):
    def test_v2_palette_properties_and_order(self):
        palette = {"minecraft:air": 0, "minecraft:stone": 1, "minecraft:repeater[delay=2,facing=south,locked=false,powered=false]": 2}
        cells = [0] * 12
        cells[1 + 1 * 3 + 1 * 6] = 2         # x=1, z=1, y=1 in a 3 x 2 x 2 (W x H x L) schematic
        cells[0] = 1
        root = sp.build_sponge_root((3, 2, 2), palette, cells, version=2)
        path = self.repo / "t2.schem"
        nbt.dump_file(path, "Schematic", root)
        res = sp.read_sponge(path)
        r = res.regions[0]
        self.assertEqual((res.version, r.size, r.packing), (2, (3, 2, 2), "varint"))
        self.assertEqual(sorted(r.iter_blocks()), [(0, 0, 0, "minecraft:stone"), (1, 1, 1, "minecraft:repeater")])
        self.assertEqual(r.block_at(1, 1, 1)["properties"], {"delay": "2", "facing": "south", "locked": "false", "powered": "false"})

    def test_v3_wrapper_and_two_byte_varints(self):
        n_pal = 200                                   # ids above 127 take two bytes
        palette = {"minecraft:air": 0}
        palette.update({f"minecraft:b{i}": i for i in range(1, n_pal)})
        cells = [150, 0, 199, 127, 128, 1]
        root = sp.build_sponge_root((6, 1, 1), palette, cells, version=3)
        path = self.repo / "t3.schem"
        nbt.dump_file(path, "", root)
        res = sp.read_sponge(path)
        self.assertEqual(res.version, 3)
        self.assertEqual(list(res.regions[0].states), cells)
        self.assertEqual(res.non_air_total(), 5)

    def test_varint_round_trip(self):
        vals = [0, 1, 127, 128, 255, 300, 16383, 16384, 2097151, 2097152]
        self.assertEqual(list(sp.decode_varints(sp.encode_varints(vals), len(vals))), vals)

    def test_bad_sponge_data_is_refused(self):
        with self.assertRaises(sp.SpongeError):
            sp.decode_varints(b"\x80", 1)                       # ends mid-varint
        with self.assertRaises(sp.SpongeError):
            sp.decode_varints(b"\x01\x02", 3)                   # wrong count
        palette = {"minecraft:air": 0, "minecraft:stone": 2}     # id 1 missing
        root = sp.build_sponge_root((1, 1, 1), palette, [0])
        with self.assertRaises(sp.SpongeError):
            sp.parse_sponge(root)
        root = sp.build_sponge_root((2, 1, 1), {"minecraft:air": 0, "minecraft:stone": 1}, [0, 5])
        with self.assertRaises(sp.SpongeError):
            sp.parse_sponge(root)


class DetectAndCatalog(_env.TempRootsCase):
    def make_source(self):
        src = self.repo / "src"
        (src / "sub").mkdir(parents=True)
        cells = [1, 2, 0, 3, 0, 0, 4, 5]
        lm.write_litematic(src / "sub" / "house.litematic", [{"name": "r", "size": (2, 2, 2), "palette": palette6(), "cells": cells}])
        # a litematic hidden behind a .schematic extension (the owner's folder has one)
        lm.write_litematic(src / "tower.schematic", [{"name": "r", "size": (4, 4, 4), "palette": palette6(), "cells": [1] * 64}])
        nbt.dump_file(src / "farm.schem", "", sp.build_sponge_root((2, 1, 2), {"minecraft:air": 0, "minecraft:stone": 1}, [1, 1, 0, 1], 3))
        nbt.dump_file(src / "old.schematic", "Schematic", {
            "Width": nbt.Short(1), "Height": nbt.Short(1), "Length": nbt.Short(1), "Materials": "Alpha",
            "Blocks": nbt.ByteArray(b"\x01"), "Data": nbt.ByteArray(b"\x00")})
        (src / "broken.litematic").write_bytes(b"this is not a schematic")
        return src

    def test_detect_by_content(self):
        self.assertEqual(detect_format({"Regions": {}, "Version": 7}), "litematic")
        self.assertEqual(detect_format({"Schematic": {"Blocks": {}}}), "sponge")
        self.assertEqual(detect_format({"Palette": {}, "BlockData": b""}), "sponge")
        self.assertEqual(detect_format({"Blocks": b"", "Data": b"", "Materials": "Alpha"}), "legacy-mcedit")
        self.assertEqual(detect_format({"hello": 1}), "unknown")

    def test_read_any_names_the_reason_for_a_skip(self):
        src = self.make_source()
        with self.assertRaises(UnreadableSchematic) as cm:
            read_any(src / "old.schematic")
        self.assertIn("legacy", str(cm.exception))
        with self.assertRaises(UnreadableSchematic):
            read_any(src / "broken.litematic")

    def test_catalog_lists_every_file_with_a_status(self):
        src = self.make_source()
        cat = catalog.build_catalog(src)
        self.assertEqual(cat["schema"], "bs.schematics.v1")
        self.assertEqual(cat["file_count"], 5)
        self.assertEqual((cat["read_count"], cat["skipped_count"]), (3, 2))
        by = {e["file"]: e for e in cat["entries"]}
        self.assertEqual(by["house.litematic"]["status"], "read")
        self.assertEqual(by["house.litematic"]["total_non_air"], 5)
        self.assertEqual(by["house.litematic"]["count_check"], "matches")
        self.assertEqual(by["house.litematic"]["relative_path"], "sub\\house.litematic" if "\\" in str(Path("a") / "b") else "sub/house.litematic")
        self.assertEqual(by["house.litematic"]["top_blocks"][0]["count"], 1)
        self.assertEqual(by["tower.schematic"]["format"], "litematic")
        self.assertIn("extension_note", by["tower.schematic"])
        self.assertEqual(by["farm.schem"]["format"], "sponge-v3")
        self.assertEqual(by["farm.schem"]["total_non_air"], 3)
        self.assertTrue(by["old.schematic"]["status"].startswith("skipped: legacy"))
        self.assertTrue(by["broken.litematic"]["status"].startswith("skipped:"))
        self.assertEqual(len(by["tower.schematic"]["top_blocks"]), 1)

    def test_top_ten_is_capped_and_sorted(self):
        n = 14
        palette = [{"Name": "minecraft:air"}] + [{"Name": f"minecraft:b{i}"} for i in range(1, n + 1)]
        cells = []
        for i in range(1, n + 1):
            cells += [i] * i                                      # block i appears i times
        path = self.repo / "many.litematic"
        lm.write_litematic(path, [{"name": "r", "size": (len(cells), 1, 1), "palette": palette, "cells": cells}])
        e = catalog.catalog_entry(path, self.repo)
        self.assertEqual(len(e["top_blocks"]), 10)
        self.assertEqual(e["top_blocks"][0], {"name": "minecraft:b14", "count": 14})
        counts = [t["count"] for t in e["top_blocks"]]
        self.assertEqual(counts, sorted(counts, reverse=True))

    def test_pick_smallest_with_enough_blocks(self):
        cat = {"entries": [
            {"file": "a", "status": "read", "total_non_air": 43},
            {"file": "b", "status": "read", "total_non_air": 250},
            {"file": "c", "status": "read", "total_non_air": 200},
            {"file": "d", "status": "skipped: x", "total_non_air": None},
            {"file": "e", "status": "read", "total_non_air": 199},
        ]}
        self.assertEqual(catalog.pick_set_piece(cat)["file"], "c")
        self.assertEqual(catalog.pick_set_piece(cat, 201)["file"], "b")
        self.assertIsNone(catalog.pick_set_piece(cat, 9999))

    def test_catalog_write_goes_through_the_save_guard(self):
        src = self.make_source()
        cat = catalog.build_catalog(src)
        out = catalog.write_catalog(cat)
        self.assertEqual(out, (self.repo / "library" / "schematics" / "catalog.json").resolve())
        self.assertTrue(out.is_file())
        with self.assertRaises(saveguard.SaveGuardError):
            catalog.write_catalog(cat)                            # never overwrites
        with self.assertRaises(saveguard.SaveGuardError):
            catalog.write_catalog(cat, self.repo / "elsewhere" / "catalog.json")


if __name__ == "__main__":
    unittest.main()
