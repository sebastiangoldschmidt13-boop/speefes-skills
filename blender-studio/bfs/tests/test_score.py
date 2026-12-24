"""bfs.score: cues, styles, the written notes, the effects, the path guards and (when the sampler is here) a real render
that the checker passes, and faulty copies of it that the checker fails."""

import copy
import io
import json
import shutil
import unittest
from contextlib import redirect_stderr, redirect_stdout

import numpy as np
import soundfile as sf

from _env import TempRootsCase

from bfs import score, score_sfx
from bfs.saveguard import SaveGuardError

TAKE = score.DATA / "take-v1.cues.json"
UNPITCHED = {"taiko", "bass-drum", "cymbals", "reverse-cymbal", "kit"}
HAVE_TOOLS = all(p.is_file() for p in (score.fluidsynth_exe(), score.soundfont(),
                                       score.Path(score.deliver.FFMPEG)))
ROOM = shutil.disk_usage(score.paths.CODE_ROOT).free >= score.MIN_FREE_BYTES + 100 * 2 ** 20

SHORT = {
    "schema": "bs.cues.v1", "seconds": 6.0, "bpm": 96,
    "sections": [
        {"from_s": 0.0, "to_s": 1.6, "mood": "tension"}, {"from_s": 1.6, "to_s": 3.0, "mood": "drive"},
        {"from_s": 3.0, "to_s": 3.6, "mood": "silence"}, {"from_s": 3.6, "to_s": 4.6, "mood": "impact"},
        {"from_s": 4.6, "to_s": 6.0, "mood": "aftermath"}],
    "events": [
        {"t": 0.0, "kind": "wind", "for_s": 1.6, "intensity": 0.4},
        {"t": 0.6, "kind": "heartbeat", "intensity": 0.7},
        {"t": 1.6, "kind": "sword-draw", "intensity": 0.9},
        {"t": 2.2, "kind": "whoosh", "intensity": 0.9},
        {"t": 3.15, "kind": "heartbeat", "intensity": 0.15, "for_s": 0.3},
        {"t": 3.7, "kind": "impact", "for_s": 1.0, "intensity": 1.0},
        {"t": 4.6, "kind": "embers", "for_s": 1.4, "intensity": 0.6}],
}


def head(motif):
    """The first three steps of a motif, in the order they sound."""
    pitches = [n[3] for n in sorted(motif, key=lambda n: (n[0], n[1]))][:4]
    return [b - a for a, b in zip(pitches, pitches[1:])]


class Cues(unittest.TestCase):
    def test_the_take_file_loads_and_covers_the_film(self):
        cues = score.load_cues(TAKE)
        self.assertEqual(cues["seconds"], 15.0)
        self.assertEqual([s["mood"] for s in cues["sections"]],
                         ["tension", "drive", "silence", "impact", "aftermath"])
        times = {(e["kind"], e["t"]) for e in cues["events"]}
        for want in (("grip", 4.5), ("sword-draw", 5.0), ("whoosh", 6.2), ("lightning", 7.4), ("riser", 7.6),
                     ("whoosh", 9.3), ("impact", 9.45), ("boom", 9.45)):
            self.assertIn(want, times)

    def test_bad_cues_are_refused(self):
        good = score.load_cues(TAKE)
        for change in (lambda d: d.update(schema="x"), lambda d: d.update(bpm=0), lambda d: d.update(sections=[]),
                       lambda d: d["events"][0].update(kind="laser"), lambda d: d["events"][0].update(t=99),
                       lambda d: d["events"][0].update(intensity=True),
                       lambda d: d["sections"][1].update(from_s=1.0),
                       lambda d: d["sections"][0].update(mood="happy")):
            bad = copy.deepcopy(good)
            change(bad)
            with self.assertRaises(score.ScoreError):
                score.validate_cues(bad)

    def test_every_effect_kind_of_the_interface_exists(self):
        want = {"footstep", "cloth", "grip", "sword-draw", "whoosh", "charge", "lightning", "impact", "boom", "debris",
                "sparks", "embers", "riser", "heartbeat", "wind"}
        self.assertEqual(set(score_sfx.KINDS), want)
        self.assertEqual(set(score_sfx.MAKERS), want)


class Writing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cues = score.load_cues(TAKE)
        cls.styles = {name: score.load_style(name) for name in score.style_paths()}
        cls.pieces = {name: score.compose(cls.cues, s) for name, s in cls.styles.items()}

    def test_three_styles_in_three_keys(self):
        self.assertGreaterEqual(len(self.styles), 3)
        self.assertEqual(len({s["tonic"] for s in self.styles.values()}), len(self.styles))
        loops = {tuple(s["harmony"]["drive"]["chords"]) for s in self.styles.values()}
        self.assertEqual(len(loops), len(self.styles))

    def test_pitched_notes_stay_in_one_key(self):
        for name, piece in self.pieces.items():
            allowed = set(score.allowed_pitch_classes(self.styles[name]))
            for part, notes in piece["parts"].items():
                if part not in UNPITCHED:
                    outside = [n for n in notes if n["pitch"] % 12 not in allowed]
                    self.assertEqual(outside, [], f"{name}/{part}")

    def test_the_loop_is_stated_twice_and_resolves_on_the_tonic(self):
        for name, piece in self.pieces.items():
            by_mood = {}
            for s in piece["slots"]:
                by_mood.setdefault(s["mood"], []).append(s["chord"])
            self.assertEqual(by_mood["tension"], by_mood["drive"], name)
            self.assertEqual(by_mood["impact"], ["i"], name)
            self.assertEqual(by_mood["aftermath"][-1], "i", name)

    def test_the_bass_plays_the_chord_root_at_every_chord_change(self):
        for name, piece in self.pieces.items():
            style = self.styles[name]
            low = [n for notes in piece["parts"].values() for n in notes if n["role"] == "bass"]
            for slot in piece["slots"]:
                root = score.chord_pitch_classes(style, slot["chord"])[0]
                near = [n for n in low if abs(n["start"] - slot["from_s"]) < 0.025]
                self.assertTrue(near, f"{name}: no bass at {slot['from_s']}")
                for note in near:
                    self.assertEqual(note["pitch"] % 12, root, f"{name} at {slot['from_s']}")
                    self.assertLess(note["pitch"], 60, name)

    def test_the_motif_returns_with_the_same_head(self):
        for name, style in self.styles.items():
            heads = {key: head(style["motif"][key]) for key in score.MOTIFS}
            self.assertEqual(heads["hint"], heads["drive"], name)
            self.assertEqual(heads["drive"], heads["close"], name)
            self.assertEqual(len(heads["drive"]), 3, name)
            moods = {n["mood"] for notes in self.pieces[name]["parts"].values() for n in notes
                     if n["role"] == "motif"}
            self.assertTrue({"tension", "drive", "aftermath"} <= moods, f"{name}: motif only in {moods}")

    def test_nothing_is_written_inside_the_silence_and_the_hits_are_pinned(self):
        for name, piece in self.pieces.items():
            notes = [n for part in piece["parts"].values() for n in part]
            for n in notes:
                self.assertFalse(8.8 - 1e-4 < n["start"] < 9.4, f"{name}: note at {n['start']}")
                if n["start"] < 8.8:
                    self.assertLessEqual(n["start"] + n["dur"], 8.8 + 1e-4, name)
            for t in (5.0, 9.45):
                hits = [n for n in notes if n["pinned"] and abs(n["start"] - t) < 1e-4]
                self.assertGreaterEqual(len(hits), 3, f"{name}: too little lands on {t}")
            self.assertEqual(piece["pins"], [5.0, 9.45])

    def test_played_by_a_hand_not_a_grid_and_repeatable(self):
        cues = self.cues
        for name, piece in self.pieces.items():
            free = [n for part in piece["parts"].values() for n in part
                    if n["role"] in ("ostinato", "drums", "motif") and not n["pinned"]]
            self.assertGreater(len({n["vel"] for n in free}), 12, name)
            self.assertEqual(piece, score.compose(cues, self.styles[name]))
            self.assertNotEqual(piece["parts"], score.compose(cues, self.styles[name], seed=999)["parts"])

    def test_long_notes_not_only_bleeps(self):
        for name, piece in self.pieces.items():
            long_notes = [n for part in piece["parts"].values() for n in part if n["dur"] >= 1.0]
            self.assertGreaterEqual(len(long_notes), 20, name)

    def test_other_shapes_of_film_are_written_too(self):
        shapes = (
            [(0.0, 5.0, "drive"), (5.0, 8.0, "aftermath")],                      # starts on the drop, no silence
            [(0.0, 4.0, "tension"), (4.0, 4.6, "silence"), (4.6, 7.0, "impact"), (7.0, 12.0, "drive"),
             (12.0, 12.5, "silence"), (12.5, 20.0, "impact")],                   # two silences, no impact event
            [(1.0, 3.0, "aftermath")],
        )
        for shape in shapes:
            cues = score.validate_cues({"schema": "bs.cues.v1", "seconds": shape[-1][1], "bpm": 132, "events": [],
                                        "sections": [{"from_s": a, "to_s": b, "mood": m} for a, b, m in shape]})
            for name, style in self.styles.items():
                piece = score.compose(cues, style)
                notes = [n for part in piece["parts"].values() for n in part]
                self.assertGreater(len(notes), 10, name)
                for a, b, mood in shape:
                    inside = [n for n in notes if a - 1e-4 <= n["start"] < b - 0.01]
                    self.assertEqual(bool(inside), mood != "silence", f"{name}: {mood} {a}-{b}")

    def test_midi_bytes_hold_every_note(self):
        style = self.styles["dark-orchestral"]
        part = style["parts"][0]
        notes = self.pieces["dark-orchestral"]["parts"][part["id"]]
        data = score.part_midi(part, notes, self.cues, style, self.pieces["dark-orchestral"]["slots"])
        self.assertEqual(data[:4], b"MThd")
        self.assertGreaterEqual(data.count(bytes([0x90])), len(notes))
        self.assertTrue(data.endswith(b"\x00\xff\x2f\x00"))

    def test_a_longer_film_repeats_the_loop(self):
        cues = copy.deepcopy(self.cues)
        cues.update(seconds=30.0, sections=[{"from_s": 0.0, "to_s": 10.0, "mood": "tension"},
                                            {"from_s": 10.0, "to_s": 30.0, "mood": "drive"}], events=[])
        slots = score.harmony(score.validate_cues(cues), self.styles["dark-orchestral"])
        drive = [s["chord"] for s in slots if s["mood"] == "drive"]
        self.assertEqual(drive, ["i", "VI", "iv", "V"] * (len(drive) // 4))
        self.assertGreaterEqual(len(drive), 8)


class Effects(unittest.TestCase):
    def test_each_effect_is_stereo_finite_levelled_and_repeatable(self):
        for kind, spec in score_sfx.KINDS.items():
            one = score_sfx.render(kind, intensity=1.0, rng=np.random.default_rng(4))
            two = score_sfx.render(kind, intensity=1.0, rng=np.random.default_rng(4))
            self.assertEqual(one.shape[1], 2, kind)
            self.assertTrue(np.isfinite(one).all(), kind)
            np.testing.assert_array_equal(one, two)
            peak = 20 * np.log10(np.abs(one).max())
            self.assertAlmostEqual(peak, spec["level_db"], delta=0.05, msg=kind)
            if kind != "heartbeat":                          # the heartbeat sits in the middle on purpose
                self.assertGreater(np.abs(one[:, 0] - one[:, 1]).max(), 1e-4, f"{kind} is mono")

    def test_hits_start_at_once_and_end_quietly(self):
        for kind, spec in score_sfx.KINDS.items():
            x = score_sfx.render(kind, intensity=1.0, rng=np.random.default_rng(5))
            if spec["shape"] == "hit":
                loud = np.abs(x).max(axis=1)
                first = np.argmax(loud > loud.max() * 0.05) / score.RATE
                self.assertLess(first, 0.012, kind)
            self.assertLess(np.abs(x[-48:]).max(), np.abs(x).max() * 0.1, f"{kind} is cut off")

    def test_no_effect_is_only_hiss(self):
        for kind in score_sfx.KINDS:
            x = score_sfx.render(kind, intensity=1.0, rng=np.random.default_rng(6)).mean(axis=1)
            power = np.abs(np.fft.rfft(x)) ** 2
            f = np.fft.rfftfreq(len(x), 1 / score.RATE)
            self.assertLess(power[f > 8000].sum() / power.sum(), 0.35, kind)

    def test_a_riser_swells_and_a_weaker_event_is_quieter(self):
        x = score_sfx.render("riser", 1.2, 1.0, np.random.default_rng(1))
        q = len(x) // 4
        self.assertGreater(score.rms_db(x[-q:]) - score.rms_db(x[:q]), 12)
        self.assertLess(score_sfx.gain_db("impact", 0.2), score_sfx.gain_db("impact", 1.0) - 6)

    def test_unknown_effect(self):
        with self.assertRaises(ValueError):
            score_sfx.render("laser")


class OnsetMeasure(unittest.TestCase):
    def track(self, at):
        x = np.random.default_rng(2).standard_normal(score.count(3.0)) * 1e-4
        hit = score_sfx.render("grip", intensity=1.0, rng=np.random.default_rng(3)).mean(axis=1)
        i = score.count(at)
        x[i:i + len(hit)] += hit[:len(x) - i]
        return x

    def test_lands_only_where_the_sound_is(self):
        x = self.track(1.5)
        band = score_sfx.KINDS["grip"]["band"]
        self.assertTrue(score._lands(score.onset(x, 1.5, band)))
        for late in (-0.1, -0.06, 0.06, 0.1):
            self.assertFalse(score._lands(score.onset(x, 1.5 + late, band)), f"cue {late * 1000:+.0f} ms off")

    def test_a_sound_that_starts_just_outside_the_window_does_not_pass_at_its_edge(self):
        band = score_sfx.KINDS["grip"]["band"]
        for late in (0.03, -0.03):
            result = score.onset(self.track(1.5 + late), 1.5, band)
            self.assertFalse(score._lands(result), f"sound {late * 1000:+.0f} ms off: {result}")


class Guards(TempRootsCase):
    def test_output_paths(self):
        good = self.repo / "projects" / "X" / "audio" / "a.wav"
        cues = self.repo / "c.json"
        cues.write_text(json.dumps(SHORT), encoding="utf-8")
        with self.assertRaises(SaveGuardError):
            score.render(cues, "dark-orchestral", self.repo / "elsewhere" / "a.wav")
        good.parent.mkdir(parents=True)
        good.write_bytes(b"keep me")
        with self.assertRaises(SaveGuardError):
            score.render(cues, "dark-orchestral", good)
        self.assertEqual(good.read_bytes(), b"keep me")
        with self.assertRaises(score.ScoreError):
            score.render(cues, "dark-orchestral", good.with_suffix(".mp3"))
        with self.assertRaises(score.ScoreError):
            score.render(cues, "no-such-style", good.with_name("b.wav"))

    def test_picture_paths(self):
        ok = self.repo / "renders" / "_checks" / "score_v001" / "a.png"
        self.assertEqual(score.picture_path(ok).name, "a.png")
        for bad in (self.repo / "renders" / "a.png", self.repo / "renders" / "_checks" / "other" / "a.png",
                    self.repo / "projects" / "score_v001" / "a.png", ok.with_suffix(".jpg")):
            with self.assertRaises(score.ScoreError):
                score.picture_path(bad)
        ok.parent.mkdir(parents=True)
        ok.write_bytes(b"x")
        with self.assertRaises(score.ScoreError):
            score.picture_path(ok)

    def test_styles_command(self):
        text = io.StringIO()
        with redirect_stdout(text):
            self.assertEqual(score.main(["styles"]), 0)
        for name in score.style_paths():
            self.assertIn(name, text.getvalue())


@unittest.skipUnless(HAVE_TOOLS, "FluidSynth, the SoundFont or ffmpeg is not installed")
@unittest.skipUnless(ROOM, "less than 3.1 GB free: the tool refuses to render under its 3 GB floor")
class RealRender(unittest.TestCase):
    """One short film rendered once; the checker must pass it and fail damaged copies and wrong cues."""

    @classmethod
    def setUpClass(cls):
        class Roots(TempRootsCase):
            def runTest(self):
                pass

        cls.roots = Roots()
        cls.roots.setUp()
        cls.addClassCleanup(cls.roots.tearDown)             # also when the render itself fails
        cls.folder = cls.roots.repo / "projects" / "T" / "audio"
        cls.cue_file = cls.roots.repo / "short.cues.json"
        cls.cue_file.write_text(json.dumps(SHORT), encoding="utf-8")
        cls.cues = score.load_cues(cls.cue_file)
        cls.wav = cls.folder / "t_v001.wav"
        cls.info = score.render(cls.cue_file, "dark-orchestral", cls.wav)
        cls.result = score.check(cls.wav, cls.cues)
        cls.audio, _ = sf.read(str(cls.wav), dtype="float64", always_2d=True)

    def copy_of(self, name, audio):
        path = self.folder / f"{name}.wav"
        sf.write(str(path), audio, score.RATE, subtype="PCM_16")
        return path

    def faults(self, path, cues=None):
        return " | ".join(score.check(path, cues or self.cues)["faults"])

    def test_the_render_passes_its_check(self):
        self.assertEqual(self.result["faults"], [])
        self.assertAlmostEqual(self.result["lufs"], -14.0, delta=0.6)
        self.assertLessEqual(self.result["true_peak_dbtp"], -1.0)
        self.assertEqual(self.result["stems_used"], ["music", "sfx"])
        self.assertEqual(len(self.audio), score.count(6.0))

    def test_files_report_and_licence(self):
        report = json.loads(self.wav.with_suffix(".json").read_text(encoding="utf-8"))
        self.assertIn("GeneralUser", report["soundfont"]["licence_text"])
        self.assertIn("Nobody has listened", report["heard"])
        self.assertTrue((self.folder / score.LICENCE_NAME).is_file())
        for rel in report["stems"].values():
            self.assertTrue((self.folder / rel).is_file())
        self.assertTrue(all(e["onset_ms"] <= 20 for e in report["events"]
                            if score_sfx.KINDS[e["kind"]]["shape"] == "hit"))

    def test_a_good_file_copied_alone_still_passes(self):
        alone = self.roots.repo / "projects" / "T" / "alone" / "just_the.wav"
        alone.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.wav, alone)
        result = score.check(alone, self.cues)
        self.assertEqual(result["faults"], [])
        self.assertEqual(result["stems_used"], [])
        self.assertIn("no render report matches", " | ".join(result["warnings"]))

    def test_each_effect_reports_its_margin_over_the_music(self):
        for row in self.result["events"]:
            self.assertIn("best_over_music_db", row, row)
        self.assertGreater(self.result["silence"][0]["pickup_under_hit_db"] if "pickup_under_hit_db" in
                           self.result["silence"][0] else 99, 6)

    def test_never_overwrites(self):
        before = score.sha256(self.wav)
        with self.assertRaises(SaveGuardError):
            score.render(self.cue_file, "dark-orchestral", self.wav)
        self.assertEqual(score.sha256(self.wav), before)

    def test_clipping_and_loudness_fail(self):
        found = self.faults(self.copy_of("loud", np.clip(self.audio * 6.0, -1.0, 1.0)))
        self.assertIn("full scale", found)
        self.assertIn("loudness", found)

    def test_mono_fails(self):
        mono = np.repeat(self.audio.mean(axis=1, keepdims=True), 2, axis=1)
        self.assertIn("mono", self.faults(self.copy_of("mono", mono)))

    def test_a_filled_silence_fails(self):
        x = self.audio.copy()
        a, b = score.count(3.0), score.count(3.6)
        x[a:b] += x[score.count(1.7):score.count(1.7) + b - a]
        self.assertIn("silence", self.faults(self.copy_of("filled", x)))

    def test_no_fade_fails(self):
        x = self.audio.copy()
        n = score.count(0.4)
        x[-n:] = x[score.count(2.0):score.count(2.0) + n]
        self.assertIn("fade", self.faults(self.copy_of("nofade", x)))

    def test_late_sound_fails_without_any_report(self):
        shift = score.count(0.1)
        late = np.concatenate([np.zeros((shift, 2)), self.audio[:-shift]])
        found = self.faults(self.copy_of("late", late))
        self.assertIn("no energy onset within 20 ms", found)

    def test_moved_cues_fail_on_the_sound_itself(self):
        moved = copy.deepcopy(self.cues)
        for e in moved["events"]:
            if e["kind"] in ("sword-draw", "impact"):
                e["t"] += 0.1
        result = score.check(self.wav, moved)
        bad = {r["kind"] for r in result["events"] if r["status"] == "FAULT"}
        self.assertEqual(bad, {"sword-draw", "impact"})
        self.assertIn("not where this file was rendered", " | ".join(result["faults"]))

    def test_clicks_alone_fail(self):
        x = np.zeros_like(self.audio)
        rng = np.random.default_rng(8)
        for t in np.arange(0.1, 5.8, 0.4):
            i = score.count(t)
            x[i:i + 200] = rng.uniform(-0.5, 0.5, (200, 2))
        found = self.faults(self.copy_of("clicks", x))
        self.assertIn("isolated bursts", found)

    def test_command_line_exit_codes_and_picture(self):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            self.assertEqual(score.main(["check", str(self.wav), "--cues", str(self.cue_file)]), 0)
            mono = self.copy_of("mono2", np.repeat(self.audio[:, :1], 2, axis=1))
            self.assertEqual(score.main(["check", str(mono), "--cues", str(self.cue_file)]), 1)
            self.assertEqual(score.main(["check", str(self.folder / "none.wav"), "--cues", str(self.cue_file)]), 1)
            png = self.roots.repo / "renders" / "_checks" / "score_t" / "t.png"
            self.assertEqual(score.main(["picture", str(self.wav), "--cues", str(self.cue_file), "--out", str(png)]), 0)
        self.assertGreater(png.stat().st_size, 20000)
        shutil.rmtree(png.parent)


if __name__ == "__main__":
    unittest.main()
