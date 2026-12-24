"""Feeling marks, screen effects and the film tools (pure Python and a tiny ffmpeg run)."""
import _env
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from bfs import deliver, emotes, film, overlay, projects


class Marks(unittest.TestCase):
    def test_every_mark_has_shapes_and_known_colours(self):
        for mark in emotes.MARKS:
            pieces = emotes.shapes(mark)
            self.assertTrue(pieces, mark)
            for piece in pieces:
                self.assertIn(piece["colour"], emotes.COLOURS)
                self.assertTrue(all(len(p) >= 3 for p in piece["polys"]), mark)

    def test_moods_pick_marks(self):
        plan = {"ranges": [{"mood": "angry", "from_s": 1, "to_s": 9}, {"mood": "happy", "from_s": 0, "to_s": 1}]}
        self.assertEqual(emotes.from_plan(plan), [("anger", 1, 2.5)])

    def test_parse(self):
        self.assertEqual(emotes.parse_add("sweat:0.5:2"), ("sweat", 0.5, 2.0))
        for bad in ("rain:1:1", "sweat:1", "sweat:a:b", "sweat:1:0"):
            with self.assertRaises(emotes.EmoteError):
                emotes.parse_add(bad)

    def test_timing_is_in_order(self):
        t = emotes.timing("sweat", 1.0, 2.0)
        self.assertTrue(t["first"] < t["peak"] < t["settle"] <= t["fade"] <= t["last"])


class Overlays(unittest.TestCase):
    def test_drawings_are_rgba_and_clear_in_the_middle(self):
        for effect in ("focus-lines", "ink-lines"):
            img = overlay.draw(effect, 320, 180, 3)
            self.assertEqual(img.shape, (180, 320, 4))
            self.assertEqual(int(img[90, 160, 3]), 0)
            self.assertGreater(int(img[..., 3].max()), 150)
        self.assertGreater(int(overlay.draw("speed-lines", 320, 180)[..., 3].max()), 50)
        bars = overlay.draw("letterbox", 1920, 1080)
        self.assertEqual((int(bars[0, 0, 3]), int(bars[540, 0, 3])), (255, 0))

    def test_effect_text(self):
        self.assertEqual(overlay.parse_effect("flash:4:9"), ("flash", 4, 9))
        for bad in ("flash:9:4", "glitter:1:2", "flash:0:3"):
            with self.assertRaises(overlay.OverlayError):
                overlay.parse_effect(bad)

    @unittest.skipUnless(Path(deliver.FFMPEG).is_file(), "no ffmpeg")
    def test_effects_run_through_ffmpeg(self):
        with tempfile.TemporaryDirectory() as d:
            frames, out = Path(d) / "frames", Path(d) / "out"
            frames.mkdir()
            out.mkdir()
            dark = np.zeros((90, 160, 4), np.uint8)
            dark[..., 3] = 255
            for n in range(1, 7):
                (frames / f"frame_{n:04d}.png").write_bytes(overlay.png_bytes(dark))
            effects = [("flash", 2, 4), ("speed-lines", 1, 6), ("mono", 1, 6)]
            drawings = []
            for i, (name, _, _) in enumerate(effects):
                files = []
                for k in range(0 if name == "mono" else (overlay.VARIANTS if name.endswith("lines") else 1)):
                    path = Path(d) / f"{i}_{k}.png"
                    path.write_bytes(overlay.png_bytes(overlay.draw(name, 160, 90, k + 1)))
                    files.append(path)
                drawings.append(files)
            done = subprocess.run(overlay.command(deliver.FFMPEG, frames, effects, drawings, out), capture_output=True,
                                  text=True, timeout=120)
            self.assertEqual(done.returncode, 0, done.stderr[-800:])
            self.assertEqual(len(list(out.glob("frame_*.png"))), 6)


class NewFilms(_env.TempRootsCase):
    def test_a_new_film_makes_its_project_and_a_board(self):
        made = film.new_film("ABC", "anime", "Night walk", "minecraft")
        root = self.repo / "projects" / "ABC"
        self.assertEqual(made["film"]["look"], "anime-action")
        self.assertTrue((root / "project.json").is_file())
        self.assertTrue((root / "shots").is_dir())
        self.assertEqual(projects.new_scene("ABC", 1)["scene"], "SC01")
        with self.assertRaises(film.FilmError):
            film.new_film("ABC", "anime", "again")
        with self.assertRaises(film.FilmError):
            film.new_film("abc", "anime", "bad code")
        (root / "shots" / "ABC_SC01_SH010_anim_v001.blend").write_bytes(b"x")
        (root / "shots" / "ABC_SC01_SH020_plan_v001.json").write_text("{}")
        renders = self.repo / "renders"
        frames = renders / "ABC_SC01_SH010_render_v001"
        frames.mkdir(parents=True)
        (frames / "frame_0001.png").write_bytes(b"x")
        found = film.scan("ABC")
        self.assertEqual(sorted(found), ["ABC_SC01_SH010", "ABC_SC01_SH020"])
        self.assertIn("encode", film.next_step(found["ABC_SC01_SH010"]))
        self.assertIn("animate", film.next_step(found["ABC_SC01_SH020"]))
        self.assertIn("2 shots, 1 with rendered frames", film.board("ABC", found))


class Films(unittest.TestCase):
    def test_the_animatic_command_uses_frames_or_a_card(self):
        card = film.segment_command("ffmpeg", "ABC_SC01_SH020", {}, Path("x.mp4"), 2.0, 640, 360, 24,
                                    Path("C:/Windows/Fonts/arial.ttf"))
        self.assertIn("color=c=0x20242c:s=640x360:r=24:d=2.0", card)
        self.assertIn("(not rendered)", card[card.index("-filter_complex") + 1])

    def test_film_data_is_complete(self):
        stages = film.load("stages")["stages"]
        lessons = film.load("lessons")["lessons"]
        self.assertEqual(len(stages), 11)
        for lesson in lessons:
            self.assertTrue(lesson["url"].startswith("http"), lesson["id"])
            self.assertIn(lesson["basis"], ("page", "excerpt"), lesson["id"])
        looks = Path(film.DATA).parent / "looks"
        for kind in film.kinds().values():
            self.assertTrue((looks / f"{kind['look']}.json").is_file(), kind["id"])
            self.assertTrue((Path(film.DATA).parent / "delivery" / f"{kind['delivery']}.json").is_file(), kind["id"])
        json.dumps(stages)


if __name__ == "__main__":
    unittest.main()
