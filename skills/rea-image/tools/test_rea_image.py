"""Tests with made-up pictures only. Run: python test_rea_image.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import contextlib, io, json, os, shutil, tempfile, time, unittest, warnings

import numpy as np
from PIL import Image, ImageDraw, ImageFont, PngImagePlugin
from scipy import ndimage as ndi

import rea_image as R

HERE = os.path.dirname(os.path.abspath(__file__))
warnings.simplefilter("error", RuntimeWarning)


def scene(rim=False, blur=False, w=640, h=360):
    """Grey checker background, red box subject at x 0.10..0.40, y 0.25..0.90."""
    yy, xx = np.mgrid[0:h, 0:w]
    a = np.where((((xx // 16) + (yy // 16)) % 2)[..., None] == 0, 70, 110).astype(np.uint8).repeat(3, 2)
    if blur:
        a = ndi.gaussian_filter(a, (4, 4, 0))
    im = Image.fromarray(a)
    d = ImageDraw.Draw(im)
    x0, y0, x1, y1 = int(.10 * w), int(.25 * h), int(.40 * w), int(.90 * h)
    d.rectangle([x0, y0, x1 - 1, y1 - 1], fill=(190, 30, 30))
    for x in range(x0 + 12, x1 - 12, 24):
        d.rectangle([x, y0 + 20, x + 8, y1 - 20], fill=(150, 20, 20))
    if rim:
        d.rectangle([x0, y0, x1 - 1, y1 - 1], outline=(255, 240, 200), width=4)
    return np.asarray(im)


BOX = [0.09, 0.23, 0.33, 0.70]
FONT = lambda n: ImageFont.load_default(size=n)


def badge(a, text="11:41"):
    """A made-up player label: dark rounded plate with white letters, bottom right."""
    im = Image.fromarray(a.copy())
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([540, 312, 630, 350], radius=8, fill=(15, 15, 15))
    d.text((551, 316), text, font=FONT(26), fill=(255, 255, 255))
    return np.asarray(im)


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            code = R.main(list(argv))
        except SystemExit as e:
            code = e.code
    return code, out.getvalue()


class Measure(unittest.TestCase):
    def test_palette(self):
        a = np.zeros((90, 160, 3), np.uint8)
        a[:, :120] = (0, 0, 255)
        a[:, 120:] = (255, 128, 0)
        p = R.palette(a)
        self.assertEqual(p[0]["hex"], "#0000ff")
        self.assertAlmostEqual(p[0]["share"], 0.75, delta=0.01)
        self.assertEqual(p[1]["hex"], "#ff8000")

    def test_known_box(self):
        f = R.measure(scene(), BOX)[0]
        self.assertAlmostEqual(f["subject"]["area"], 0.30 * 0.65, delta=0.02)
        self.assertAlmostEqual(f["subject"]["anchor"][0], 0.25, delta=0.02)
        self.assertAlmostEqual(f["subject"]["anchor"][1], 0.575, delta=0.02)
        self.assertAlmostEqual(f["subject"]["off_centre"], 0.25, delta=0.02)
        self.assertEqual(f["subject"]["box_by"], "reviewer")

    def test_rim(self):
        plain = R.measure(scene(), BOX)[0]["edge_light"]["rim_share"]
        lit = R.measure(scene(rim=True), BOX)[0]["edge_light"]["rim_share"]
        self.assertLess(plain, 0.05)
        self.assertGreater(lit, 0.5)

    def test_blur(self):
        sharp = R.measure(scene(), BOX)[0]["sharpness"]["subject_over_back"]
        soft = R.measure(scene(blur=True), BOX)[0]["sharpness"]["subject_over_back"]
        self.assertGreater(soft, sharp * 1.5)

    def test_text_box(self):
        im = Image.new("RGB", (640, 360), (40, 90, 160))
        ImageDraw.Draw(im).text((80, 30), "HELLO WORLD", font=ImageFont.load_default(size=60), fill=(255, 255, 255))
        boxes = R.text_boxes(np.asarray(im), False)
        self.assertTrue(boxes)
        x, y, w, h = max(boxes, key=lambda b: b["box"][2])["box"]
        self.assertAlmostEqual(x, 80 / 640, delta=0.04)
        self.assertLess(y + h, 0.35)

    def test_player_label_is_not_picture(self):
        plain, marked = scene(), badge(scene())
        self.assertEqual(R.player_labels(plain), [])
        boxes = R.player_labels(marked)
        self.assertEqual(len(boxes), 1)
        x, y, w, h = boxes[0]
        self.assertTrue(530 < x < 560 and 305 < y < 325 and x + w <= 640 and y + h <= 360, boxes)
        a, b = R.measure(plain, BOX)[0], R.measure(marked, BOX)[0]
        self.assertEqual(b["text_boxes"], [])
        self.assertEqual(len(b["player_labels"]), 1)
        self.assertFalse(b["badge_zone"]["text_covered"])
        self.assertAlmostEqual(a["brightness"], b["brightness"], delta=0.005)
        self.assertAlmostEqual(a["contrast"], b["contrast"], delta=0.005)

    def test_round_player_button(self):
        im = Image.fromarray(scene())
        ImageDraw.Draw(im).ellipse([600, 140, 680, 220], fill=(20, 20, 20))
        self.assertEqual(len(R.player_labels(np.asarray(im))), 1)

    def test_report_words(self):
        f = R.measure(scene(), BOX)[0]
        r = json.loads(json.dumps(R.BLANK))
        r["light"]["rim"] = "none"
        f["edge_light"]["rim_share"] = 0.3
        f["vignette"] = -0.2
        w = R.words_for(r, f)
        self.assertIn("pale surfaces", w["edge"])
        self.assertIn("brighter than the middle", w["vignette"])
        self.assertNotIn("{", " ".join(w.values()))
        self.assertNotIn("None", " ".join(w.values()))

    def test_flat_background_is_quick(self):
        a = np.full((360, 640, 3), 250, np.uint8)
        start = time.time()
        self.assertEqual(R.measure(a)[0]["subject"]["mask"], "box only")  # grabCut took over two minutes here
        a[120:300, 100:260] = (200, 30, 30)
        R.measure(a)
        self.assertLess(time.time() - start, 40)

    def test_whole_words_only(self):
        self.assertTrue(R.said_no("none"))
        self.assertFalse(R.said_no("noticeable edge"))
        self.assertFalse(R.has_word("right", "bright edge on the left"))
        self.assertTrue(R.has_word("left", "bright edge on the left"))

    def test_flat_picture_is_safe(self):
        f = R.measure(np.full((90, 160, 3), 15, np.uint8))[0]
        self.assertEqual(f["hue_scheme"], "near monochrome")
        json.dumps(f, allow_nan=False)

    def test_page_crop(self):
        page = np.full((400, 700, 3), 15, np.uint8)
        page[30:282, 40:488] = scene(w=448, h=252)
        page[300:312, 40:300] = 230
        box, how = R.find_picture(page)
        self.assertEqual(how, "cut out of page")
        for got, want in zip(box, (40, 30, 448, 252)):
            self.assertAlmostEqual(got, want, delta=3)
        self.assertEqual(R.find_picture(scene())[1], "whole file")


class Commands(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="_t", dir=HERE)
        self.addCleanup(shutil.rmtree, self.d)
        self.out = os.path.join(self.d, "out")
        for name, rim in (("a", False), ("b", True)):
            Image.fromarray(scene(rim=rim)).save(os.path.join(self.d, name + ".png"))

    def p(self, *parts):
        return os.path.join(self.d, *parts)

    def fill(self, name, **extra):
        path = os.path.join(self.out, name, "review.json")
        with open(path, encoding="utf-8") as fh:
            r = json.load(fh)
        r.update(filled=True, verdict="<b>test</b>", type="box", subject_box=BOX, **extra)
        r["how"]["probs"]["painting/2D"] = 1.0
        R.jdump(r, path)

    def test_metadata_ai_mark(self):
        info = PngImagePlugin.PngInfo()
        info.add_text("parameters", "a cat, Negative prompt: none, Sampler: x, Stable Diffusion")
        Image.fromarray(scene()).save(self.p("ai.png"), pnginfo=info)
        m = R.metadata(self.p("ai.png"), R.load(self.p("ai.png")))
        self.assertTrue(m["ai_mark"])
        self.assertIn("stable diffusion", m["generator_names"])
        clean = R.metadata(self.p("a.png"), R.load(self.p("a.png")))
        self.assertFalse(clean["ai_mark"])

    def test_full_chain_and_exit_codes(self):
        self.assertEqual(run("look", self.p("*.png"), self.out)[0], 0)
        for n in ("a", "b"):
            for f in ("facts.json", "sheet.jpg", "review.json"):
                self.assertTrue(os.path.isfile(os.path.join(self.out, n, f)), f)
        self.assertEqual(run("apply", os.path.join(self.out, "a"))[0], 1)  # empty review
        self.assertEqual(run("style", self.out)[0], 1)
        self.fill("a")
        self.fill("b")
        run("look", self.p("*.png"), self.out)  # must keep the answers
        with open(os.path.join(self.out, "a", "review.json"), encoding="utf-8") as fh:
            self.assertTrue(json.load(fh)["filled"])
        for n in ("a", "b"):
            self.assertEqual(run("apply", os.path.join(self.out, n))[0], 0)
        with open(os.path.join(self.out, "a", "report.md"), encoding="utf-8") as fh:
            heads = [ln[3:].strip() for ln in fh if ln.startswith("## ")]
        self.assertEqual(heads, ["Verdict", "What is in it", "Layers", "Light", "Colour", "Composition", "Text", "How it was made", "Do not copy", "Recipe"])
        with open(os.path.join(self.out, "a", "report.html"), encoding="utf-8") as fh:
            page = fh.read()
        self.assertNotIn("<b>test</b>", page)
        self.assertNotIn("http", page)
        with open(os.path.join(self.out, "a", "recipe.json"), encoding="utf-8") as fh:
            rec = json.load(fh)
        self.assertEqual(set(rec), {"camera", "subject", "light", "background", "palette", "grade", "text", "tricks"})
        self.assertEqual(set(rec["camera"]), {"fov", "height", "side", "tilt"})
        self.assertEqual(set(rec["light"]), {"key", "rim", "fill", "colours"})
        self.assertEqual(run("style", self.out)[0], 0)
        self.assertTrue(os.path.isfile(os.path.join(self.out, "style.md")))
        same = run("compare", self.p("a.png"), os.path.join(self.out, "a"), "--subject", ",".join(map(str, BOX)))
        self.assertEqual(same[0], 0, same[1])
        os.remove(R.jload(os.path.join(self.out, "a", "facts.json"))["source"])
        gone = run("apply", os.path.join(self.out, "a"))
        self.assertEqual(gone[0], 0, gone[1])
        self.assertIn("source picture is gone", gone[1])
        typed = run("compare", self.p("b.png"), os.path.join(self.out, "style.json"), "--type", "box", "--subject", ",".join(map(str, BOX)))
        self.assertIn("type 'box'", typed[1])
        Image.new("RGB", (640, 360), (250, 250, 250)).save(self.p("white.png"))
        diff = run("compare", self.p("white.png"), os.path.join(self.out, "style.json"))
        self.assertEqual(diff[0], 1)
        self.assertIn("brightness", diff[1])
        lines = [ln for ln in diff[1].splitlines() if ln.startswith("- ")]
        self.assertTrue(lines and "darken" in diff[1], diff[1])
        self.assertIn("not compared", diff[1])
        self.assertNotIn("subject size", lines[0])
        ref = run("compare", self.p("white.png"), self.p("b.png"), "--top", "2")
        self.assertEqual(ref[0], 1, ref[1])
        self.assertIn("reference", ref[1])

    def test_mc_plan(self):
        run("look", self.p("a.png"), self.out)
        self.fill("a", mc_type="overlook", figure_box=BOX)
        path = os.path.join(self.out, "a", "review.json")
        r = R.jload(path)
        r["light"]["rim"] = "warm edge on the right side"
        R.jdump(r, path)
        # a stand-in for the sister tool, so the test does not depend on it
        fake = self.p("mc_thumb.py")
        with open(fake, "w", encoding="utf-8") as fh:
            fh.write("import json,sys\n"
                     "c = sys.argv[1]\n"
                     "if c == 'types': print('overlook  back view\\nitem  split')\n"
                     "elif c == 'new': json.dump({'words': {'text': 'DEMO'}, 'rim': {'side': 'both', 'power': 1}, 'grade': {'saturation': 1.18}}, open(sys.argv[3], 'w'))\n"
                     "else: print('0 FAIL, 0 WARN')\n")
        got = run("mc", os.path.join(self.out, "a"), self.p("plan.json"), "--tool", fake)
        self.assertEqual(got[0], 0, got[1])
        plan = R.jload(self.p("plan.json"))
        self.assertNotIn("words", plan)  # the reference has no text: the demo words must not stay
        self.assertEqual(plan["rim"]["side"], "right")
        self.assertEqual(plan["rim"]["colour"], "#ffb04a")  # "warm" in the review, not the figure's own colour
        right = {"camera": {"at": [0, -5, 2], "look": [0, 0, 1]}, "front": {"figures": [{"at": [1.5, 0, 0]}]}}
        self.assertEqual(R.screen_side(right), 1)
        self.assertEqual(plan["grade"], {"saturation": 1.18})
        self.assertEqual(plan["_rea_image"]["targets"]["figure_height"], 0.7)
        self.assertEqual(run("apply", os.path.join(self.out, "a"))[0], 0)
        with open(os.path.join(self.out, "a", "report.md"), encoding="utf-8") as fh:
            text = fh.read()
        for part in ("Camera:", "Light:", "Glow edge", "Background:", "Figure size:", "Words:", "Other route, by hand"):
            self.assertIn(part, text)
        run("mc", os.path.join(self.out, "a"), self.p("plan.json"), "--tool", fake, "--words", "MY OWN")
        self.assertEqual(R.jload(self.p("plan.json"))["words"]["text"], "MY OWN")
        self.assertEqual(run("mc", os.path.join(self.out, "a"), self.p("plan.json"), "--tool", fake, "--type", "nope")[0], 1)

    @unittest.skipUnless(os.path.isfile(os.path.join(HERE, "..", "references", "style.json")), "no shipped style here")
    def test_shipped_style(self):
        Image.new("RGB", (640, 360), (250, 250, 250)).save(self.p("white.png"))
        got = run("compare", self.p("white.png"), "style")
        self.assertEqual(got[0], 1, got[1])
        self.assertIn("shared style of 12 pictures", got[1])

    def test_missing_file(self):
        self.assertEqual(run("look", self.p("none.png"), self.out)[0], 2)
        self.assertEqual(run("apply", self.p("nothing"))[0], 2)


class Version2(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)

    def path(self, name, a=None):
        p = os.path.join(self.d, name)
        if a is not None:
            Image.fromarray(a).save(p)
        return p

    def test_words_leave_the_subject_guess(self):
        a = scene()
        x, y, w, h = R.auto_subject(a, [{"box": [0.55, 0.05, 0.4, 0.2]}])
        self.assertTrue(x < 0.3 < x + w and y < 0.6 < y + h, (x, y, w, h))

    def test_reads_words(self):
        im = Image.new("RGB", (640, 360), (30, 30, 60))
        ImageDraw.Draw(im).text((60, 40), "SECRET BASE", font=FONT(60), fill=(255, 255, 255))
        found = R.read_words(np.asarray(im))
        if not R._OCR[0]:
            self.skipTest("rapidocr is not installed")
        self.assertIn("SECRET", " ".join(t["words"] for t in found).upper())

    def test_grade_moves_colours_and_writes_a_lut(self):
        mine = self.path("mine.png", scene())
        warm = scene().astype(float) * [1.25, 0.95, 0.6] + [20, 0, 0]
        ref = self.path("ref.png", np.clip(warm, 0, 255).astype(np.uint8))
        code, _ = run("grade", mine, ref, self.path("out"), "--strength", "1")
        self.assertEqual(code, 0)
        done = np.asarray(Image.open(self.path("out/graded.png"))).reshape(-1, 3).mean(0)
        want = np.asarray(Image.open(ref)).reshape(-1, 3).mean(0)
        start = np.asarray(Image.open(mine)).reshape(-1, 3).mean(0)
        self.assertLess(np.abs(done - want).sum(), np.abs(start - want).sum() / 2)
        with open(self.path("out/grade.cube"), encoding="ascii") as fh:
            lines = fh.read().split("\n")
        self.assertEqual(lines[1], "LUT_3D_SIZE 33")
        self.assertEqual(len([ln for ln in lines[2:] if ln]), 33 ** 3)
        self.assertTrue(os.path.isfile(self.path("out/before-after.jpg")))

    def test_grade_zero_strength_changes_nothing(self):
        mine = self.path("mine.png", scene())
        run("grade", mine, self.path("ref.png", scene(rim=True)), self.path("out"), "--strength", "0")
        d = np.abs(np.asarray(Image.open(self.path("out/graded.png")), float) - scene())
        self.assertLess(d.max(), 3)


if __name__ == "__main__":
    unittest.main()
