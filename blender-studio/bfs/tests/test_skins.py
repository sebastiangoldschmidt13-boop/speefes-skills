"""Tests for the original skins: PNG validity, 64x64 size, layout, design file, differs from the owner's skin and from
Steve and Alex, licence line in every catalogue entry. Skins are generated into a temp folder; the real library, the
design file and the catalogue are only read."""

import copy
import hashlib
import json
import math
import shutil
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

import _env  # noqa: F401  (puts the repo on sys.path)

from bfs.skins import make_original as M
from bfs.skins import verify_skin as V

REPO = _env.CODE_ROOT
DESIGNS_FILE = REPO / "data" / "skins" / "original-designs.json"
CATALOGUE = REPO / "library" / "textures" / "catalog.json"
STEVE = REPO / "library" / "textures" / "skins" / "steve_default_64.png"
ALEX = REPO / "library" / "textures" / "skins" / "alex_default_64.png"
LIB_ORIGINAL = REPO / "library" / "textures" / "skins" / "original"
LICENCE = "Blender Studio original, own work, free for any use"

# what a viewer sees on the front faces: (base rect, overlay dx, overlay dy)
LOOK = {
    "body": ((20, 20, 8, 12), 0, 16),
    "arm": ((44, 20, 3, 12), 0, 16),
    "leg": ((4, 20, 4, 12), 0, 16),
}
MIN_LOOK_GAP = {"body": 50.0, "arm": 35.0, "leg": 35.0}


def look(img, name):
    rect, dx, dy = LOOK[name]
    return V.region_mean(img, rect, dy, dx)


def dist(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def owner_path():
    entries = json.loads(CATALOGUE.read_text(encoding="utf-8"))["entries"]
    main = next(e for e in entries if e["id"] == "TEX-0001")
    return Path(main["source_path"])


class SkinCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="bfs-skins-"))
        cls.designs = M.load_designs(DESIGNS_FILE)
        cls.results = M.write_skins(cls.designs, cls.tmp / "out")
        cls.path = {r["name"]: Path(r["path"]) for r in cls.results}
        cls.img = {n: V.read_png(p) for n, p in cls.path.items()}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)


class DesignFile(SkinCase):
    def test_eight_designs_with_the_schema_and_licence(self):
        data = json.loads(DESIGNS_FILE.read_text(encoding="utf-8"))
        self.assertEqual(data["schema"], "bs.skin-design.v1")
        self.assertEqual(data["licence"], LICENCE)
        names = [d["name"] for d in data["designs"]]
        self.assertEqual(len(names), 8)
        self.assertEqual(len(set(names)), 8)
        for wanted in ("ember-hoodie", "tide-coat", "mint-sweater", "violet-stripe", "sand-explorer",
                       "night-robe", "forest-scout", "plain-grey"):
            self.assertIn(wanted, names)

    def test_designs_use_the_pattern_kinds_and_layers_asked_for(self):
        kinds = set()
        for d in self.designs:
            for key in ("body", "arms", "legs"):
                kinds.add(d["regions"][key].get("pattern", "plain"))
            for spec in d["overlay"].values():
                kinds.add(spec.get("pattern", "plain"))
        self.assertTrue({"plain", "hoops", "checks", "gradient"} <= kinds, kinds)

    def test_bad_designs_are_refused(self):
        good = copy.deepcopy(self.designs[0])
        bad = copy.deepcopy(good)
        bad["regions"]["body"]["colours"] = ["red"]
        with self.assertRaises(M.DesignError):
            M.validate_design(bad)
        bad = copy.deepcopy(good)
        bad["layers"] = ["jacket"]            # overlay keys no longer match layers
        with self.assertRaises(M.DesignError):
            M.validate_design(bad)
        bad = copy.deepcopy(good)
        bad["regions"]["body"]["pattern"] = "zigzag"
        with self.assertRaises(M.DesignError):
            M.validate_design(bad)


class PngValidity(SkinCase):
    def test_header_checksums_and_stream(self):
        for name, path in self.path.items():
            with self.subTest(skin=name):
                data = path.read_bytes()
                self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
                pos, tags, idat = 8, [], b""
                while pos < len(data):
                    length, = struct.unpack(">I", data[pos:pos + 4])
                    tag = data[pos + 4:pos + 8]
                    body = data[pos + 8:pos + 8 + length]
                    crc, = struct.unpack(">I", data[pos + 8 + length:pos + 12 + length])
                    self.assertEqual(zlib.crc32(tag + body) & 0xFFFFFFFF, crc, f"CRC of {tag!r}")
                    tags.append(tag)
                    if tag == b"IHDR":
                        w, h, depth, ctype, comp, filt, inter = struct.unpack(">IIBBBBB", body)
                        self.assertEqual((w, h), (64, 64))
                        self.assertEqual((depth, ctype, comp, filt, inter), (8, 6, 0, 0, 0))
                    if tag == b"IDAT":
                        idat += body
                    pos += 12 + length
                self.assertEqual(tags[0], b"IHDR")
                self.assertEqual(tags[-1], b"IEND")
                self.assertEqual(len(zlib.decompress(idat)), 64 * (1 + 64 * 4))

    def test_pillow_agrees_when_available(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow not installed")
        for name, path in self.path.items():
            with self.subTest(skin=name):
                with Image.open(path) as im:
                    im.load()
                    self.assertEqual(im.size, (64, 64))
                    self.assertEqual(im.mode, "RGBA")
                    self.assertEqual(im.tobytes(), self.img[name]["rgba"])

    def test_same_design_same_bytes(self):
        again = M.write_skins(self.designs, self.tmp / "again")
        self.assertEqual({r["name"]: r["sha256"] for r in again}, {r["name"]: r["sha256"] for r in self.results})

    def test_never_overwrites(self):
        target = self.tmp / "guard"
        M.write_skins(self.designs[:1], target)
        again = M.write_skins(self.designs[:1], target)
        self.assertEqual(again[0]["status"], "unchanged")
        f = target / f"{self.designs[0]['name']}.png"
        f.write_bytes(f.read_bytes() + b"x")
        with self.assertRaises(FileExistsError):
            M.write_skins(self.designs[:1], target)


class Layout(SkinCase):
    def rects(self, layer_index):
        out = []
        for part, (w, h, d, base, over) in M.part_table("slim").items():
            out += list(M.faces(w, h, d, *(base if layer_index == 0 else over)).values())
        return out

    @staticmethod
    def texels(rects):
        return {(x, y) for (rx, ry, rw, rh) in rects for y in range(ry, ry + rh) for x in range(rx, rx + rw)}

    def test_base_faces_opaque_and_everything_outside_the_faces_transparent(self):
        base, over = self.texels(self.rects(0)), self.texels(self.rects(1))
        for name, img in self.img.items():
            with self.subTest(skin=name):
                for y in range(64):
                    for x in range(64):
                        a = V.px(img, x, y)[3]
                        self.assertIn(a, (0, 255))
                        if (x, y) in base:
                            self.assertEqual(a, 255, f"base texel ({x},{y}) not opaque")
                        elif (x, y) not in over:
                            self.assertEqual(a, 0, f"texel ({x},{y}) outside every face is not transparent")

    def test_face_rectangles_match_the_alex_default_alpha_mask(self):
        alex = V.read_png(ALEX)
        base, over = self.texels(self.rects(0)), self.texels(self.rects(1))
        for (x, y) in base:
            self.assertEqual(V.px(alex, x, y)[3], 255, f"Alex has no base texel at ({x},{y})")
        for y in range(64):
            for x in range(64):
                if V.px(alex, x, y)[3] != 0:
                    self.assertIn((x, y), base | over, f"Alex paints ({x},{y}) outside every face rectangle")

    def test_regions_have_the_colours_the_design_file_says(self):
        for d in self.designs:
            with self.subTest(skin=d["name"]):
                self.assertEqual(V.verify_design(self.img[d["name"]], d), [])


class Difference(SkinCase):
    def references(self):
        refs = {"steve": V.read_png(STEVE), "alex": V.read_png(ALEX)}
        op = owner_path()
        if not op.is_file():
            self.fail(f"the owner's skin (TEX-0001) is not at {op}")
        refs["owner"] = V.read_png(op)
        return refs

    def test_each_design_differs_from_owner_steve_and_alex_in_a_region(self):
        for ref_name, ref in self.references().items():
            for d in self.designs:
                with self.subTest(skin=d["name"], against=ref_name):
                    differing = []
                    for region, (x0, y0, w, h) in V.BASE_REGIONS.items():
                        n = sum(1 for y in range(y0, y0 + h) for x in range(x0, x0 + w)
                                if V.px(self.img[d["name"]], x, y) != V.px(ref, x, y))
                        if n:
                            differing.append(region)
                    self.assertGreaterEqual(len(differing), 1)

    def test_visible_colour_gap_to_owner_steve_and_alex(self):
        for ref_name, ref in self.references().items():
            for d in self.designs:
                for part, gap in MIN_LOOK_GAP.items():
                    with self.subTest(skin=d["name"], against=ref_name, part=part):
                        self.assertGreaterEqual(dist(look(self.img[d["name"]], part), look(ref, part)), gap)

    def test_designs_differ_from_each_other(self):
        shas = {r["sha256"] for r in self.results}
        self.assertEqual(len(shas), len(self.results))
        names = list(self.img)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                with self.subTest(a=a, b=b):
                    self.assertGreaterEqual(dist(look(self.img[a], "body"), look(self.img[b], "body")), 40.0)


class Catalogue(SkinCase):
    @classmethod
    def entries(cls):
        return json.loads(CATALOGUE.read_text(encoding="utf-8"))["entries"]

    def test_owner_skin_stays_main(self):
        main = next(e for e in self.entries() if e["id"] == "TEX-0001")
        self.assertEqual(main["role"], "main")
        self.assertTrue(main["main_skin"])
        self.assertNotEqual(main.get("licence"), LICENCE)

    def test_eight_free_original_entries_with_the_licence_line(self):
        free = [e for e in self.entries() if e.get("status") == "free-original"]
        self.assertEqual(len(free), 8)
        self.assertEqual([e["id"] for e in free], [f"TEX-{n:04d}" for n in range(7, 15)])
        by_name = {d["name"]: d for d in self.designs}
        self.assertEqual({e["design"] for e in free}, set(by_name))
        for e in free:
            with self.subTest(entry=e["id"]):
                self.assertEqual(e["licence"], LICENCE)
                self.assertIs(e["commercial_ok"], True)
                self.assertEqual(e["size_px"], [64, 64])
                self.assertEqual(e["layers"], ["base"] + by_name[e["design"]]["layers"])
                p = Path(e["path"])
                self.assertEqual(p.resolve(), (LIB_ORIGINAL / f"{e['design']}.png").resolve())
                data = p.read_bytes()
                self.assertEqual(len(data), e["bytes"])
                self.assertEqual(hashlib.sha256(data).hexdigest(), e["sha256"])
                # the library file is exactly what the design file produces
                self.assertEqual(data, M.encode_png(M.render_design(by_name[e["design"]])))
                self.assertEqual(V.read_png(data)["width"], 64)

    def test_no_other_entry_carries_the_original_licence(self):
        others = [e for e in self.entries() if e.get("status") != "free-original"]
        for e in others:
            self.assertNotEqual(e.get("licence"), LICENCE, e["id"])

    def test_append_leaves_existing_entries_alone_and_is_repeatable(self):
        cat = self.tmp / "catalog.json"
        old = [{"id": "TEX-0001", "role": "main", "main_skin": True, "path": "x.png", "licence": "owner's own skin"},
               {"id": "TEX-0002", "role": "reference-default", "path": "y.png", "licence": "other"}]
        cat.write_bytes((json.dumps({"schema": "bs.textures.v1", "entries": old}, indent=4) + "\n").encode("utf-8"))
        results = M.write_skins(self.designs, self.tmp / "append-out")
        added = M.append_catalogue(cat, self.designs, results, DESIGNS_FILE)
        self.assertEqual(added, [f"TEX-{n:04d}" for n in range(3, 11)])
        data = json.loads(cat.read_text(encoding="utf-8"))
        self.assertEqual(data["entries"][:2], old)
        self.assertTrue(all(e["licence"] == LICENCE for e in data["entries"][2:]))
        self.assertEqual(M.append_catalogue(cat, self.designs, results, DESIGNS_FILE), [])
        self.assertEqual(len(json.loads(cat.read_text(encoding="utf-8"))["entries"]), 10)


if __name__ == "__main__":
    unittest.main()
