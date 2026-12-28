# Filming in real Minecraft

`tools/mc_scene.py` starts Minecraft Java with mods, builds a set, lets the player act, films it and reads the log.
The mods come from the Scene Engine by Tenax, which is installed next to this skill and is not part of it. Its own terms: free to use and change for your own videos, no selling, no passing on (changed or not) anywhere but GitHub. All plan fields are in its own `engine/README.md`: open the part you need, not the whole file. What it and the other mods can do: `mods.md`.

## What has to be there

| Part | For | Where it comes from |
|---|---|---|
| Minecraft Java Edition | the owner's own game | bought by the owner |
| Scene Engine | builds, acts, logs | `git clone https://github.com/tenaxtime/claude-mc-shorts` into `~/.claude/skills/claude-mc-shorts` |
| Java 25, Fabric, Flashback | game with replay camera | `mc_scene.py setup` |
| Iris, Sodium, Complementary | light and shadow | `mc_scene.py setup --shaders` |
| whisper.cpp | word times | `mc_scene.py setup --whisper` |
| ffmpeg, Python with numpy, Pillow, OpenCV | everything | the computer |
| Piper, ElevenLabs or a recording | voice | ask the owner once |

About 6 GB are downloaded the first time. Ask before `setup`, then run `doctor` until everything is OK.

`~/.speefe-mc.json` is optional: `{"engine": folder, "launcher": script.py}` or `{"gradle": gradle.bat, "loom": "1.19.7", "java": "-D..."}`. A launcher of the owner always goes first. It may be there so that only one game is open at a time.

## One scene, start to end

1. Write the plan: `name`, `length` in ticks (20 a second), `stage`, `player`, `looks` (skin), `setup`, `events`, `actions`, `props`, `visuals`, `cameras`, `export`.
2. `mc_scene.py check PLAN` finds waits that never end, a mob without `watch`, double names, cameras outside the scene.
3. `mc_scene.py run PLAN SCENES --preview`: films it once, then small pictures. About two minutes. Open every sheet in `SCENES/<name>/preview`.
4. Only cameras wrong? Change them and run `--preview` again, the recording is used again. Anything else changed? The tool notices and films again. The engine alone would show the old recording.
5. `mc_scene.py prove SCENES/<name> health@80 health@190` reads the player's values at a tick or at an event. That is the proof for `facts`.
6. `mc_scene.py run PLAN SCENES --export` once: 1080x1920 with shaders, about 30 s per camera and 5 s of film.

A game window opens and acts alone. Leave it. It closes by itself.

## What works well

- A striped tower (three blocks a colour) behind a fall makes height readable.
- Fall: `tp @a ~0.5 ~13 ~0.5 0 10` as an event. `~` counts from the scene's middle. `"protect": false` in `player`, or nothing hurts.
- Fixed cameras (`pos`, `look`) for a landing, `frame` cameras for a walk or a fight, a named `move` for a place.
- A frame camera loses somebody who falls 12 blocks. Take a fixed one, and one from above.
- `"fps": 60` on a camera that will be slowed down.
- Leave 0.3 s before and after each action inside the camera's `from` and `to`. The cut needs it.
- Say stone, place stone. The first comment is always about the wrong block.
- Many blocks at once: a `slow` window, or they appear in jumps. DRIFT in the output means the PC was too slow: film again.
- Skin: a 64x64 PNG in `looks.skin`, `"model": "slim"` for thin arms. Ask for it. Never choose one for the owner.
- An exported clip can carry the game's own sound: in one test 7 of 9 clips did, the two cameras looking straight down were silent (cause not known). Check each clip. `game:` sounds in the cut file add a single one on a word.
- Recordings are bt709 without a label. `voice_cut.py` knows that. Other editors show the colours slightly wrong.

## Picture and voice

Seen in eight finished films, 2026-12-28. Go through it with the shot list and again with the cut.

- Every mob and thing a line names is in the picture while the line is spoken. "Every cow died" over an empty floor proves nothing.
- "Died": show the moment of dying, not the place afterwards. A dead mob lies there for about one second (20 ticks), then it is smoke. The log ends with its last heart. In two films the pictures showed the death 4 to 6 ticks later than the log: look, do not trust the tick.
- "Still alive", "three are left": a tick after the last death, with all who are left in the picture.
- A first line that tells the result shows the result, not the start. Frame 0 has the subject in it: no shoulder camera, no face, no wide shot.
- The shoulder camera is for thinking and walking. While something happens the player hides it.
- A fall: one still camera from the side, level with the middle, the whole height in the picture, with the striped tower behind it. Then close, for the landing.
- Look for bodies in front of the lens. In a fight take the camera that sees most of the mobs, freely.
- Captions stand below the subject, not on it. In a fixed set that is one number for the whole film (`captions.y`).
- Every spoken line ends with a full stop, a question mark or an exclamation mark. Without it two lines become one caption.

## When it does not run

| You see | Do |
|---|---|
| `gradlew.bat is not recognized` | call it through `mc_scene.py`: the setting that hides it is taken away |
| no `gradle-wrapper.jar` | official Gradle in the version of `gradle-wrapper.properties`, checksum compared, named as `gradle` |
| certificate error behind a virus scanner | `"java": "-Djavax.net.ssl.trustStoreType=Windows-ROOT -Djavax.net.ssl.trustStore=NONE"`. Do not switch checking off |
| another game holds the slot | wait. Never close a game that is not yours |
| "command failed" in the log | that command did nothing. Read the line, fix the plan |

## Without the game

Blender mode draws the same world without starting Minecraft: steps in `short-format.md`. Good for a quiet scene, a giant, a cut-open mountain. Not for redstone, water, fights or proof.
