"""Script breakdown: the structure read from a screenplay, the checks on the reading, and what it compiles to."""

import copy
import json
import tempfile
import unittest
import wave
from pathlib import Path

import _env

from bfs import mood, script

SCRIPT = """Title: Night walk

EXT. PLAINS - NIGHT

Speefe walks across the grass. Something moves behind a tree.

SPEEFE
(quietly)
Is somebody there?

A creeper steps out.

CUT TO:

INT. CABIN - DAY

SPEEFE
I am not happy about this.
(beat)
Not at all.

MARA (V.O.)
You will be.
"""


def read(summary, size="MS", **more):
    return dict({"summary": summary, "shot_size": size}, **more)


def filled():
    b = script.parse(SCRIPT, "night.fountain")
    b["project"], b["style"] = "MINE", "minecraft-blocky"
    b["cast"]["SPEEFE"] = {"behaviour": "hero", "blend": "C:/x/speefe.blend", "voice": None}
    b["cast"]["MARA"] = {"behaviour": "plain", "blend": None, "voice": None}
    beats = [beat for s in b["scenes"] for beat in s["beats"]]
    readings = [read("He walks.", "WS", subject="SPEEFE", base="walk-cycle", characters={"SPEEFE": {"mood": "calm"}},
                     sounds=["synth:step-grass", "find: night insects"]),
                read("He asks.", "MCU", characters={"SPEEFE": {"mood": "nervous"}}),
                read("The creeper.", "CU", subject="SPEEFE", event={"who": "SPEEFE", "event": "sees-monster"}),
                read("He is unhappy.", "MCU", characters={"SPEEFE": {"mood": "angry", "strength": 0.6}}),
                read("He insists.", "CU"),
                read("Mara answers.", "MS", subject="SPEEFE")]
    for beat, reading in zip(beats, readings):
        beat["reading"] = reading
    return b


class Parse(unittest.TestCase):
    def test_headings_cues_delivery_action_and_transitions(self):
        b = script.parse(SCRIPT)
        self.assertEqual([(s["int_ext"], s["place"], s["time"]) for s in b["scenes"]],
                         [("EXT", "PLAINS", "NIGHT"), ("INT", "CABIN", "DAY")])
        self.assertEqual(sorted(b["cast"]), ["MARA", "SPEEFE"])
        kinds = [(x["kind"], x.get("character"), x.get("parenthetical")) for s in b["scenes"] for x in s["beats"]]
        self.assertEqual(kinds, [("action", None, None), ("dialogue", "SPEEFE", "quietly"), ("action", None, None),
                                 ("dialogue", "SPEEFE", None), ("dialogue", "SPEEFE", "beat"),
                                 ("dialogue", "MARA", None)])
        self.assertEqual(b["scenes"][1]["beats"][0]["transition_before"], "CUT TO:")
        self.assertTrue(all(x["reading"] is None for s in b["scenes"] for x in s["beats"]))

    def test_shouting_in_action_is_not_a_character(self):
        b = script.parse("EXT. HILL - DAY\n\nBOOM!\nThe rocks fall.\n")
        self.assertEqual(b["cast"], {})

    def test_plain_text_becomes_one_scene_and_says_so(self):
        b = script.parse("A boy finds a map.\n\nHe runs home.")
        self.assertEqual(len(b["scenes"]), 1)
        self.assertEqual(len(b["scenes"][0]["beats"]), 2)
        self.assertTrue(b["parse_notes"])
        with self.assertRaises(script.ScriptError):
            script.parse("\n\n")


class Check(unittest.TestCase):
    def test_an_unread_script_is_not_ready(self):
        got = script.check(script.parse(SCRIPT))
        self.assertFalse(got["ready"])
        self.assertEqual(len(got["unread"]), 6)

    def test_a_filled_one_is_ready(self):
        got = script.check(filled())
        self.assertEqual(got, {"errors": [], "unread": [], "ready": True})

    def test_made_up_names_are_caught(self):
        for field, value, word in (("characters", {"SPEEFE": {"mood": "hungry"}}, "hungry"),
                                   ("shot_size", "HUGE", "HUGE"), ("angle", "sideways", "sideways"),
                                   ("subject", "BOB", "BOB"), ("sounds", ["synth:kazoo"], "kazoo"),
                                   ("event", {"who": "SPEEFE", "event": "sees-cake"}, "sees-cake"),
                                   ("colour", "red", "colour")):
            b = filled()
            b["scenes"][0]["beats"][0]["reading"][field] = value
            errors = " ".join(script.check(b)["errors"])
            self.assertIn(word, errors, field)


class Compile(unittest.TestCase):
    def test_shots_moods_lines_and_cues(self):
        built = script.compile_breakdown(filled(), Path("C:/out"))
        files = built["files"]
        self.assertEqual(built["report"]["shots"], 6)
        first = json.loads(files["MINE_SC01_SH010_stage.json"])
        self.assertEqual((first["shot_size"], first["world"]["colour"]), ("WS", script.NIGHT_WORLD["world"]["colour"]))
        self.assertEqual(first["subject"]["blend"].replace("\\", "/"), "C:/out/MINE_SC01_SH010_anim_v001.blend")
        creeper = json.loads(files["MINE_SC01_SH030_speefe_moodplan.json"])
        self.assertEqual((creeper["ranges"], creeper["events"][0]["event"]), ([], "sees-monster"))
        insists = json.loads(files["MINE_SC02_SH020_speefe_moodplan.json"])
        self.assertEqual(insists["ranges"][0]["mood"], "angry")                    # carried from the beat before
        lines = json.loads(files["voice_lines.json"])["lines"]
        self.assertEqual([x["character"] for x in lines], ["SPEEFE", "SPEEFE", "SPEEFE", "MARA"])
        self.assertEqual(lines[0]["length_from"], "estimate from the words")
        self.assertEqual(len(json.loads(files["sound_cues.json"])["cues"]), 2)
        self.assertIn("apply_mood.py", files["commands.txt"])
        self.assertIn("| MINE_SC01_SH010 |", files["shot_list.md"])
        moods = mood.load_moods()
        for name, text in files.items():                                          # every mood plan is a valid one
            if name.endswith("_moodplan.json"):
                plan = json.loads(text)
                mood.validate_plan(plan, moods, mood.load_behaviour(plan["behaviour"], moods))
        self.assertTrue(any("MARA has no character file" in w for w in built["report"]["warnings"]))

    def test_a_voice_file_moves_the_speakers_mouth(self):
        b = filled()
        line = next(beat for scene in b["scenes"] for beat in scene["beats"] if beat["kind"] == "dialogue")
        with tempfile.TemporaryDirectory() as d:
            with wave.open(str(Path(d) / f"{line['id']}.wav"), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(8000)
                w.writeframes(b"\x00\x00" * 8000)
            files = script.compile_breakdown(b, Path(d) / "out", voice_dir=d)["files"]
        plans = [json.loads(v) for k, v in files.items() if k.endswith("_moodplan.json")]
        spoken = [p for p in plans if p.get("speech")]
        self.assertEqual(len(spoken), 1)
        self.assertTrue(spoken[0]["speech"][0]["curve"].endswith("_mouth.json"))
        self.assertIn("voicelab mouth", files["commands.txt"])

    def test_a_voice_file_gives_the_length(self):
        with tempfile.TemporaryDirectory() as d:
            with wave.open(str(Path(d) / "SC01B002.wav"), "wb") as fh:
                fh.setnchannels(1)
                fh.setsampwidth(2)
                fh.setframerate(8000)
                fh.writeframes(b"\0\0" * 24000)
            beat = {"id": "SC01B002", "kind": "dialogue", "text": "hi", "reading": {}}
            self.assertEqual(script.beat_seconds(beat, d), (3.4, "voice file"))

    def test_an_unready_breakdown_does_not_compile(self):
        b = filled()
        b["scenes"][0]["beats"][0]["reading"] = None
        with self.assertRaises(script.ScriptError):
            script.compile_breakdown(b, Path("C:/out"))


if __name__ == "__main__":
    unittest.main()
