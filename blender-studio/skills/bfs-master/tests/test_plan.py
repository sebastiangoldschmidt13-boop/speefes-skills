"""Tests for the bfs-master router. Standard library only.

Run:  python -m unittest discover -s skills\\bfs-master\\tests -v   (from the repo root)

Checks: the routes file is well formed, at least 20 sample goals land on the expected route, every route's own example
lands on itself, every named skill exists (repo skills folder, user skills folder or a plugin), every note a route reads
exists in the vault, the Routes.md note equals what routes.json generates, and all nine skills have a valid SKILL.md.
"""
import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_DIR = HERE.parent
sys.path.insert(0, str(SKILL_DIR / "tools"))
import plan  # noqa: E402

SKILLS_DIR = SKILL_DIR.parent
HOME = Path(os.environ.get("USERPROFILE") or Path.home())
VAULT = Path(os.environ.get("BFS_VAULT") or HOME / "OneDrive" / "Desktop" / "My Vault")
USER_SKILLS = HOME / ".claude" / "skills"
PLUGINS = HOME / ".claude" / "plugins"

NINE = ["bfs-master", "bfs-project-setup", "bfs-scene-animation", "bfs-character-library", "bfs-realism-harness", "bfs-voice-lines", "bfs-sound-lab", "bfs-edit-handoff", "bfs-stage-camera-light", "bfs-data-presets", "bfs-brain-analysis", "bfs-rigging", "bfs-efx-effects", "bfs-export-targets", "bfs-physics-materials", "bfs-world-building", "bfs-performance", "bfs-script-breakdown", "bfs-film-production", "bfs-custom-build", "bfs-cinematic", "bfs-camera-edit", "bfs-eyes", "bfs-scene-framing", "bfs-expressions", "bfs-score-sound", "bfs-hd-set", "bfs-eyelids", "bfs-weapon-grip", "bfs-hd-character", "bfs-light-mood", "bfs-reference-match", "bfs-character-versions", "bfs-fur-texture", "bfs-no-gap", "bfs-avatars", "bfs-placement", "bfs-body-pose", "bfs-scene-check", "bfs-accuracy", "bfs-video-review", "bfs-animation-guard", "bfs-standards", "bfs-crew", "bfs-edit-reel", "bfs-angles", "bfs-hold", "bfs-accessories", "bfs-detail-texture", "bfs-cast", "bfs-face", "bfs-hair", "bfs-liquid", "bfs-impact", "bfs-matter", "bfs-show-gate", "bfs-framework", "bfs-reality", "bfs-animation-craft", "bfs-throw", "bfs-two-actors", "bfs-sidebyside", "bfs-edit-finish", "bfs-clip-check", "bfs-shot-loop", "bfs-tidy", "bfs-measure", "bfs-shot-diff", "bfs-forest-realism", "bfs-tree-character", "bfs-relief-3d", "bfs-settle-physics", "bfs-texture-stack", "bfs-brush-heap", "bfs-shader-lint", "bfs-auto-tune", "bfs-match-score", "bfs-human-body", "bfs-reflections", "bfs-photo-lighting", "bfs-pbr-materials", "bfs-photo-fit", "bfs-photo-match", "bfs-photo-light", "bfs-hard-surface-machine", "bfs-nature-scene", "bfs-photo-decode", "bfs-photoreal", "bfs-sound-sync", "bfs-crossline", "bfs-shot-status", "bfs-dreamcore", "bfs-pov-walk", "bfs-car-from-reference", "bfs-night-banner", "bfs-final-folder", "bfs-painted-molten", "bfs-weapon-game-tool"]

# goal -> expected top route. Spread over: Minecraft, Roblox, own game, film scene, voice line, lip-sync,
# idle motion, sound search, repitch, variation, synth sfx, character pick, realism check, render, edit handoff, setup.
SAMPLES = [
    ("I want to start a new project called Ikarus Fire", "project-setup"),
    ("make the hair tuft jiggle", "jiggle-bones"),
    ("make the metal backpack shiny like chrome", "surface-preset"),
    ("light my prop like a studio", "light-any-model"),
    ("add glasses and a belt to the blocky character", "add-on-parts"),
    ("measure the joint distances on my character", "proportions-measure"),
    ("make a guide skeleton at 1.8 metres", "skeleton-guide"),
    ("add fingers and a thumb to my model", "add-bone-chains"),
    ("check that my shot is right", "quality-gate"),
    ("make the wind blow the cape", "wind-physics"),
    ("make the tail wave side to side", "bone-wave"),
    ("add a lake with moving water", "water-surface"),
    ("bake a cape that hangs from the chest", "cloth-hair-bake"),
    ("add grass footsteps to my walk animation", "motion-foley"),
    ("give my character a toon look with a black outline", "shader-look"),
    ("build a snowy world behind my character", "world-build"),
    ("export a crisp 4k video for youtube", "delivery-format"),
    ("make a video for instagram reels", "delivery-format"),
    ("make a youtube short", "delivery-format"),
    ("reframe my finished video for a vertical post", "video-reframe"),
    ("texture the door with oak wood", "texture-model"),
    ("make my character feel sad and tired", "mood-emotion"),
    ("give the hero a timid personality that reacts to monsters", "character-behaviour"),
    ("where are the eyes on my character", "face-scan"),
    ("give my character glowing eyes", "glow-eyes"),
    ("make the eyes move and the pupils shrink", "eyes-pupils"),
    ("break down my script into shots", "script-breakdown"),
    ("find the hair and make it swing in the wind", "hair-physics"),
    ("give the shot a cinematic orbit with flickering light", "cinematic-shot"),
    ("make my character look like a cartoon", "style-look"),
    ("add a scene for the second act", "scene-setup"),
    ("make a cinematic trailer", "cinematic-short"),
    ("watch this tiktok and make one like it", "reference-video"),
    ("add electric lightning", "action-effects"),
    ("give it a film look with grain", "film-grade"),
    ("make a soundtrack for my video", "score-and-sound"),
    ("i want this quality for everything", "cinematic-short"),
    ("i want to animate my minecraft character waving", "animate-actions"),
    ("make my roblox character dance", "animate-actions"),
    ("rig this fbx", "rig-own-model"),
    ("make a horror film", "film-production"),
    ("make my model talk", "talk-with-feeling"),
    ("put him on a chair", "poses"),
    ("make my character cry", "mood-emotion"),
    ("give my character a sword fight", "animate-actions"),
    ("use my main character in this one", "main-models"),
    ("use the real r15 rig", "roblox-r15"),
    ("i want a humanoid with ik and fk", "open-humanoid"),
    ("rig my model please", "rig-own-model"),
    ("make him walk over to the door", "animate-actions"),
    ("give her a lantern to carry", "props"),
    ("make the knight say this line while angry, talk with emotion", "talk-with-feeling"),
    ("add an anger mark above the head", "feeling-marks"),
    ("speed lines when he runs", "screen-effects"),
    ("i want to make my own movie", "film-production"),
    ("make an animatic", "animatic"),
    ("write a blender script for something new", "custom-build"),
    ("what is left on the shot board", "film-status"),
    ("add a new shot", "shot-setup"),
    ("what is the next version name for this file", "file-names"),
    ("make a film in minecraft style with creepers", "target-minecraft"),
    ("I need a roblox style film with an R15 character", "target-roblox-film"),
    ("make a walk cycle for my roblox game", "roblox-game-animation"),
    ("cutscene for our own game", "own-game-cinematic"),
    ("block out a film scene with two characters", "film-scene"),
    ("animate this shot headless and apply curves", "shot-animation"),
    ("lip sync the jaw to the line", "lip-sync"),
    ("add breathing and blinks while standing still", "idle-motion"),
    ("make a voice line for the boss", "voice-line"),
    ("download a better voice model", "voice-download"),
    ("search for a footstep sound on freesound", "sound-search"),
    ("fetch a sound from openverse", "sound-fetch"),
    ("repitch it down two semitones", "sound-repitch"),
    ("make five variations so it does not repeat", "sound-variation"),
    ("synth a whoosh", "sound-synth"),
    ("which base character should I pick", "character-pick"),
    ("download a character from mixamo", "character-outside"),
    ("check the animation for foot slide", "realism-check"),
    ("which tier and what thresholds", "realism-tier"),
    ("render the shot to png frames", "render-shot"),
    ("write the handoff for the editor", "edit-handoff"),
    ("colour grade and captions", "video-edit"),
    ("mix the audio under the picture", "sound-mix"),
    ("game handoff for the animation", "game-handoff"),
    ("give me the proof of what was verified", "proof-pack"),
]

REQUIRED = ["id", "title", "keywords", "example", "status", "skill", "uses", "read", "pending_read", "owner_yes", "steps"]


def skill_exists(name):
    if (SKILLS_DIR / name / "SKILL.md").is_file() or (USER_SKILLS / name / "SKILL.md").is_file():
        return True
    return any(PLUGINS.glob(f"**/skills/{name}/SKILL.md")) if PLUGINS.is_dir() else False


def frontmatter(path):
    text = path.read_text(encoding="utf-8")
    m = re.match(r"---\r?\n(.*?)\r?\n---", text, re.S)
    out = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" in line and not line.startswith((" ", "\t")):
                key, _, value = line.partition(":")
                out[key.strip()] = value.strip().strip('"')
    return out


class RoutesFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.routes = plan.load()

    def test_at_least_25_routes_with_unique_ids(self):
        ids = [r["id"] for r in self.routes]
        self.assertGreaterEqual(len(ids), 25)
        self.assertEqual(len(ids), len(set(ids)))

    def test_every_route_has_its_fields(self):
        for r in self.routes:
            for key in REQUIRED:
                self.assertIn(key, r, f"{r.get('id')} lacks {key}")
            self.assertTrue(r["keywords"], r["id"])
            self.assertTrue(r["steps"], r["id"])
            self.assertTrue(r["read"], f"{r['id']} reads no note")
            for k in r["keywords"]:
                self.assertEqual(k, k.lower(), f"{r['id']}: keyword not lower case: {k}")
            self.assertIn(r["status"], ("tool tested", "playbook"), r["id"])
            for field in ("steps", "read", "pending_read", "owner_yes"):
                for item in r[field]:
                    self.assertNotIn("\\", item, f"{r['id']}.{field}: use forward slashes")

    def test_no_route_uses_a_forbidden_pointer(self):
        """blender-toolkit needs a live Blender and animation-studio is 2D canvas work: neither is ever a route target."""
        for r in plan.load():
            for name in [r["skill"]] + r["uses"]:
                self.assertNotIn(name, ("blender-toolkit", "animation-studio"), r["id"])

    def test_samples_cover_the_brief_and_land_on_the_expected_route(self):
        self.assertGreaterEqual(len(SAMPLES), 20)
        for goal, expected in SAMPLES:
            hits = plan.match(goal, self.routes)
            self.assertTrue(hits, f"nothing matched: {goal}")
            self.assertEqual(hits[0]["id"], expected, f"'{goal}' went to {hits[0]['id']}, wanted {expected}")

    def test_every_route_example_lands_on_itself(self):
        for r in self.routes:
            hits = plan.match(r["example"], self.routes)
            self.assertTrue(hits, f"{r['id']} example matched nothing")
            self.assertEqual(hits[0]["id"], r["id"], f"{r['id']} example went to {hits[0]['id']}")

    def test_nonsense_goal_matches_nothing(self):
        self.assertEqual(plan.match("zzqx qwerty", self.routes), [])

    def test_a_keyword_must_start_at_a_word(self):
        self.assertFalse(plan.keyword_hit("pitch it down", "repitch it down"))
        self.assertTrue(plan.keyword_hit("variation", "five variations please"))

    def test_longer_keyword_beats_shorter(self):
        hits = plan.match("lip sync", self.routes)
        self.assertEqual(hits[0]["id"], "lip-sync")


class NamedThingsExist(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.routes = plan.load()

    def test_every_named_skill_exists(self):
        names = set()
        for r in self.routes:
            names.add(r["skill"])
            names.update(r["uses"])
        missing = sorted(n for n in names if not skill_exists(n))
        self.assertEqual(missing, [], f"skills not found: {missing}")

    @unittest.skipUnless(VAULT.is_dir(), "vault not found")
    def test_every_note_a_route_reads_exists(self):
        missing = []
        for r in self.routes:
            for note in r["read"]:
                if not (VAULT / (note + ".md")).is_file():
                    missing.append(f"{r['id']}: {note}")
        self.assertEqual(missing, [], f"notes not found: {missing}")

    @unittest.skipUnless(VAULT.is_dir(), "vault not found")
    def test_pending_notes_are_still_pending(self):
        """A note that has appeared must move from pending_read to read, so the check above covers it."""
        appeared = []
        for r in self.routes:
            for note in r["pending_read"]:
                if (VAULT / (note + ".md")).is_file():
                    appeared.append(f"{r['id']}: {note}")
        self.assertEqual(appeared, [], f"move these to read: {appeared}")


class RoutesNote(unittest.TestCase):
    @unittest.skipUnless(VAULT.is_dir(), "vault not found")
    def test_routes_md_equals_what_routes_json_generates(self):
        note = VAULT / "06-Projects" / "Blender-Studio" / "Routes.md"
        self.assertTrue(note.is_file(), "Routes.md is missing")
        self.assertEqual(note.read_text(encoding="utf-8").replace("\r\n", "\n"), plan.routes_md(plan.load()))

    def test_every_route_is_a_row_in_the_table(self):
        table = plan.table(plan.load())
        for r in plan.load():
            self.assertIn(f"| `{r['id']}` |", table)


class NineSkills(unittest.TestCase):
    def test_each_skill_has_a_valid_skill_md(self):
        for name in NINE:
            path = SKILLS_DIR / name / "SKILL.md"
            self.assertTrue(path.is_file(), f"{name}/SKILL.md missing")
            fm = frontmatter(path)
            self.assertEqual(fm.get("name"), name)
            desc = fm.get("description", "")
            self.assertTrue(desc, f"{name} has no description")
            self.assertLess(len(desc), 1000, f"{name} description is {len(desc)} characters")
            self.assertRegex(desc, r"(?i)use when|use for", f"{name} description has no trigger words")

    def test_every_route_skill_that_is_ours_is_one_of_the_nine(self):
        for r in plan.load():
            for name in [r["skill"]] + r["uses"]:
                if name.startswith("bfs-"):
                    self.assertIn(name, NINE, f"{r['id']} names unknown skill {name}")


class CommandLine(unittest.TestCase):
    def run_plan(self, *args):
        return subprocess.run([sys.executable, str(SKILL_DIR / "tools" / "plan.py"), *args], capture_output=True,
                              text=True, encoding="utf-8", timeout=60)

    def test_match_prints_the_route_and_exits_zero(self):
        done = self.run_plan("match", "lip sync the jaw")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("lip-sync", done.stdout)
        self.assertIn("bfs-voice-lines", done.stdout)

    def test_no_match_exits_one(self):
        self.assertEqual(self.run_plan("match", "zzqx qwerty").returncode, 1)

    def test_show_unknown_id_exits_two(self):
        self.assertEqual(self.run_plan("show", "nope").returncode, 2)

    def test_list_has_a_line_per_route(self):
        done = self.run_plan("list")
        self.assertEqual(done.returncode, 0)
        self.assertEqual(len(done.stdout.strip().splitlines()), len(plan.load()))


if __name__ == "__main__":
    unittest.main()
