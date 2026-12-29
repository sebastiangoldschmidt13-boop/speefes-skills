---
name: speefe-rblx-explainer
description: "Make a finished Roblox explainer Short in the real Roblox Studio: opens Studio with a stud world of ten classic map types and a working back end, proves numbers in play mode, films the owner's real avatar with Roblox's own animations, noobs, crowds, props and effects, cuts to a voice with captions, pictures and sounds. Use for a Roblox fact, tip, myth, dev trick or did-you-know Short, or rblx explainer."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: explainer
  pack: reel-style-pack
  updated: 2026-12-28
---

# Roblox explainer Short

From an idea to a finished Short in the **real Roblox Studio**, with the owner's own avatar. The sister of `speefe-mc`: same workflow, same editor. Scenes are built, acted and filmed over Studio's own MCP server, picture by picture, so nothing stutters. No plugin.

**Category:** explainer. **Command:** `/speefe-rblx-explainer`.

## When to use

- A Roblox fact, tip, limit, trap, myth or dev trick, or a tool like an AI helper, explained in 15 to 60 seconds with a voice.
- The owner says Roblox explainer, or wants the avatar, stud maps, noobs and obbies in a video.
- A list of 2 to 5 tips, mistakes or habits, told from a desk: "Desk film" below.
- Not for building or changing a real game: that is `roblox-studio-workflow`. Not for a trailer of the owner's game.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Is everything there? | `tools/rblx_scene.py doctor`, `open` | first. The owner signs in to Studio, never you |
| Topic, facts, script, shots, review | `../video-style-studio/references/explainer-method.md` | the part for the step you are at |
| Hook variants | skill `viral-video-script` | when the first line is weak |
| Prove a number | `tools/rblx_scene.py prove TEST.luau OUT.json` (Studio in play mode) | every number |
| Film | `tools/rblx_scene.py run` over Studio's own MCP server | always |
| What gets watched, which topic | `references/what-gets-views.md` | before the topic |
| Camera, movement, stage, effects, captions, sound | `references/how-its-filmed.md` | before the shot list |
| Luau for a test, or for a new device | skill `roblox-luau` | when needed |
| Voice, best | the owner's own recording, one WAV per line | ask once |
| Voice, the owner's own, copied on this PC | `voice_cut.py say CUT.json own`: speaks every line several times, checks each word, keeps the take closest to the owner | set up once: "Own voice" in `cut-format.md` of `video-style-studio`. Only the voice of a person who said yes; the recording never goes into a skill or online |
| Voice, free and local | Piper: `voice_cut.py say CUT.json VOICE.onnx` | read the licence of the voice first: some are for non-commercial use only |
| Voiceover | ElevenLabs MCP or vidIQ `vidiq_voiceover_generate` | **ask first**: credits |
| Pictures, GIFs, clips, panels, arrows, counters in the cut | `cut-format.md`, "picture graphics". Own captures only | where a picture explains more than words |
| Cut, captions, graphics, sound | `../video-style-studio/tools/voice_cut.py` with the skill `sound` | always |

## Steps

1. `python tools/rblx_scene.py doctor`, then `open`. Something missing: first table of `references/scene-plan.md`. Then ask the owner the three things below.
2. Topic: read `references/what-gets-views.md`, pitch five, each with its pattern (limit, levels, same input with two results, stuck, a number as people). The owner picks.
3. Facts: list every claim. Measure it: copy `examples/walk_speed.prove.luau`, change it, `python tools/rblx_scene.py prove TEST.luau OUT.json`. Always with a control. Say which settings were used: each game changes them. For a tool: the sentence of its official page.
4. Script into `lines` of the cut file (copy `examples/race.cut.json`, fields in `../video-style-studio/references/cut-format.md`). `python ../video-style-studio/tools/voice_cut.py text CUT.json` until there is no FAIL. The owner reads it before you film.
5. Look and shots: pick one look in `references/how-its-filmed.md`. One row per sentence: the words, the thing that shows them, what the avatar does, two cameras or more. A cut about every 1.5 s, on a word.
6. One scene plan per place (copy `examples/avatar.scene.json`, `ladder.scene.json` or `studio.scene.json`, fields in `references/scene-plan.md`). `python tools/rblx_scene.py check PLAN.json`.
7. `python tools/rblx_scene.py run PLAN.json SCENES/<name> --preview`. Open every sheet. **Is it the right avatar?** Is the face seen, is every text whole, does something move in the first picture? Fix, repeat.
8. `python tools/rblx_scene.py run PLAN.json SCENES/<name>`, in the background, once per scene. A missing camera alone: `--camera a,b`.
9. Voice: `voice_cut.py say`, or the owner's files. Write `shots` into the cut file: which clip starts on which spoken word (`cut-format.md`; the desk and the race film write theirs with `build`). Then `voice_cut.py check CUT.json` and `voice_cut.py make CUT.json OUT.mp4`. First shot `"open": true`, captions `"pop": true`, `"music": {"on": false}`. Pictures, panels, arrows and counters only where they show something.
10. Review your own film with `references/final-review.md`: avatar, every sign, letters, light, facts. Repair and look again, twice at most, then hold it. Also frame 0, `OUT_cuts.jpg` and each WARN second. Then `video-qc-check`. Hand over the film with title, description, tags, what was proved and what was not.

## Desk film: a list on one stage

The presenter stands behind a desk with a laptop, a beginner beside it. A hook shows two results. Then each point: the rule, a played example, what to do. A recap flies pictures of the film into a row, a question ends it. You only fill in a form with words. `tools/desk_film.py` decides stands, moves, cameras, graphics and sounds.

**Use it for** a comparison or a numbered list: "3 habits", "why does this one work and this one not". **Not for** a test with a number, a story, or one single thing: steps 5 and 6 above.

| Step | Do |
|---|---|
| 1 | One folder per film, `DIR`. Copy `examples/desk.form.json` to `DIR/form.json`. Add `"user"`: the presenter's Roblox name or number |
| 2 | `python tools/desk_film.py kinds`: what a line can show. Write the lines, one picture each |
| 3 | `python tools/desk_film.py check DIR/form.json` until it says `fine` |
| 4 | `python tools/desk_film.py cut DIR/form.json DIR/cut.json`, then `voice_cut.py text DIR/cut.json`. The owner reads the script |
| 5 | Voice: `voice_cut.py say DIR/cut.json own`, or files `DIR/voice/01.wav`, `02.wav` ... Then `voice_cut.py words DIR/cut.json` |
| 6 | `python tools/desk_film.py build DIR/form.json DIR`: writes `DIR/scene.json` and puts shots, graphics and sounds into `DIR/cut.json` |
| 7 | `python tools/rblx_scene.py check DIR/scene.json` |
| 8 | `python tools/rblx_scene.py run DIR/scene.json DIR/scenes/main --preview`. Open **every** sheet |
| 9 | `python tools/rblx_scene.py run DIR/scene.json DIR/scenes/main`, in the background. The folder must be `scenes/main`: the cut and the recap look there |
| 10 | `voice_cut.py check DIR/cut.json`, `voice_cut.py make DIR/cut.json OUT.mp4`, then the review of step 10 above |

The voice comes before the film: every camera is as long as its words. A new take or another word means 5, 6 and the filming again. `cut` writes the cut file new and empty: run `build` after it.

| Form | |
|---|---|
| `names` | the points, 2 to 5, at most 16 letters each. The recap picture of a point comes when the first word of its name is said |
| `look` | 0 to 3: the colours. `user`: the presenter |
| `lines` | in order: `part` 0 (hook), 1, 2 ... , `"recap"` (may be left out), `"end"` |
| `say`, `read`, `feel` | the sentence; how the voice should spell it; `calm`, `normal`, `hype`, `shock`, `dry`: voice and gestures |
| `show`, `items` | one of `kinds`. An item comes on the word that names it, so say it |
| `title` | the big key words, 2 to 24 letters. For `type` what is typed, up to 46. For `laptop` the name of the page |
| `page`, `source` | the exact sentence and where it stands. Both together make the line a fact, else it counts as an opinion |
| `clear` | `true`: the camera of this line stays wide and does not go near |

Line 1 is acted out, and so is at least one line of every point. How it is staged and why: "Desk film" in `references/how-its-filmed.md`.

## Test film: a race with real times

Two runners, the same distance, two to four kinds of ground, one clear result each. Use it when a question can be answered by watching: is jumping faster, does ice slow you down, who gets stuck. It may open with the words of a viewer.

| Step | Do |
|---|---|
| 1 | Write the question and the control. Measure in play mode: copy `examples/race.prove.luau`, change it, `python tools/rblx_scene.py prove TEST.luau RESULT.json`. It returns a list, one entry a run: `{course, hop, time, there, path}`. `hop`: does this runner jump. `there`: did it arrive. `path`: `[x, y]` every 0.1 s |
| 2 | `python tools/race_film.py rounds RESULT.json flat ramp water` prints the `rounds` for the form. Copy `examples/race.form.json` for the rest, its numbers are made up. `role` of a line: hook, who, guess, go, result, why, end |
| 3 | `python tools/race_film.py check FORM.json`, then `cut FORM.json DIR/cut.json`. Voice and words as in the desk film |
| 4 | `python tools/race_film.py build FORM.json DIR`, film with `run DIR/scene.json DIR/scenes/main` (`--preview` first), cut |

A race is never made faster or slower, and a tie is called a tie. What the parts of the film do: "Test film" in `references/how-its-filmed.md`.

## Before the first film: ask once, in one message

1. The Roblox name for the avatar, or the classic noob? Only the owner's own avatar, or one of a person who said yes.
2. The voice: their own recording, a free local voice, or a paid one?
3. The channel so far and any topic they want.

## Rules

- No number and no "always" or "never" without a fact that is written down with its proof. Film a control next to every test.
- Preview small, open every sheet, then export once. Never use a full export to find out whether a camera works.
- Fix every fault you know of before the owner sees anything. A film that did not pass `references/final-review.md` is never booked, also not in an automatic run.
- What the viewer has to type stands in the picture, letter by letter.
- Never copy another creator's script, set, skin, voice or title. No promise of views or money.
- Nobody but the owner posts or says post.
- **Every picture comes out of Roblox Studio.** When Studio is not signed in or does not answer, the film waits. `sketch` (Blender) is a draft for your own eyes, never a shot of the film.
- Leave nothing running: close what you opened, never what you did not open.

## The stud world

Ten own layouts of the kinds of maps every player knows: baseplate, brick battle arena, obby, tycoon, egg hub, town, tower defence, disaster island, sword fight, prison. Each has named marks to film at. `backend.luau` makes them play: lava, checkpoints, coins, pads, droppers, belts, buttons, gates, leaderboard. They live in one place file outside the owner's games.

## Colour

Two or three hue families, one accent for one thing. A clear lightness change at each scene change. Text contrast at least 4.5:1. At most 3 flashes a second. More: skill `motion-colour`.

## What was measured

| Tested in real Studio, Windows 11 | Result |
|---|---|
| Real avatar: Roblox emotes and own gestures, 2026-12-26 | more than 24 emotes and all gestures seen frame by frame, nothing uploaded |
| A 25 s explainer with a real avatar, 19 cameras, crowd, door, chest, 2026-12-26 | about 3 s a picture; Studio stopped answering once when the internet was gone for a moment, the missing cameras were filmed afterwards |
| Race film with 8 cameras, 2026-12-23 | 1002 pictures, about one hour |
| Back end in play mode, 2026-12-23 | 21 checks passed; walk and jump speeds measured with the owner's own character |
| Desk film, 2026-12-28 | one whole film in real Studio: 38 s, 19 cameras, script by a local model, own voice, cut and reviewed. Filming takes about 25 minutes since the window is narrow and tall: two strips a picture, about 1.1 s each |
| 16 reels of one more account, mid-November to December 2026 | small sample: last part of `references/what-gets-views.md` |
| 278 videos of four accounts, 2026-12-26 | the topic and the first sentence carry a film, the cut keeps people: `references/what-gets-views.md` |

## Files

- `tools/rblx_scene.py`: doctor, open, close, check, run, prove, clear, sketch.
- `tools/desk_film.py`: the desk film from a form: kinds, check, cut, build.
- `tools/race_film.py`, `test_race.py`, `examples/race.form.json`: the test film from a form and a measurement: courses, rounds, check, cut, build.
- `tools/anims.py`: emotes and gestures of the real avatar.
- `tools/stage.py`: people, crowds, props, devices, effects and cameras, frame by frame. `studio_stage.luau`: draws them in Studio, with light and moods. `tiles.py`: sharp tall pictures from Studio's wide window. `mcp_studio.py`: the wire. `sketch_blender.py`: the draft.
- `tools/stud_maps.py`, `backend.luau`, `backend_client.luau`: the world and its game logic. `tools/test_rblx.py`.
- `references/what-gets-views.md`, `how-its-filmed.md`, `scene-plan.md`, `final-review.md`.
- `examples/`: avatar, ladder, studio, the form of a desk film, a race with its cut, a test script for play mode, a broken plan.

## Limits

- The test film (`race_film.py`): one whole film made in real Studio on 2026-12-28 (flat, ramp and water, 16 cameras, 23 minutes of filming, 28 s long). The courses ice, stairs and blocks were measured, not filmed.
- Films were made on the baseplate and in one race. No record of a Studio run for filming on the other maps: preview first. Not run in Studio yet: `eyes` and `chase` in a finished film, the moods `night`, `storm` and `arcade`, `desk`, `podium`, `screen`. The camera check warns that some labels are cut off at the edge: open the sheets.
- Desk film: it needs a real avatar as presenter: with the classic noob `hype` and `shock` lines ask for emotes, and the plan check says FAIL.
- Desk film, lengths: lines are cut about every 1.9 s, into three shots at most. A `laptop` or `type` line up to 4 s stays one shot, and the last line always is one. Keep lines under about 20 words and the question under 8. `voice_cut.py check` warns over 3.2 s, and below 3.4 words a second: a calm desk film gets that warning.
- Desk film, words: write no word with a hyphen in `say`, a cut on it is not found ("is not said"). Do not use "its" and "it's" in the same film.
- Desk film, plan check: "no ground under the feet" for the presenter is expected: there is a step behind the desk. Labels cut off at the edge are only warnings: look at the sheets.
- `floor` colours only maps with one big plate, and a wrong colour name is noticed only by `run`: see `references/scene-plan.md`.
- A minimized Studio draws nothing. `run` brings the window back by itself, and stops when the picture stays empty. With `SPEEFE_HIDDEN=1` the window works outside of the screen (Windows). `SPEEFE_STRIPS=3` films faster, 4 is sharper.
- `close` ends Studio only when the stud world is the one thing open in it. Work in other places is never closed.
- The place file is a stage. It is never published and never one of the owner's games.
- Roblox's name, logo and looks have their own rules. Read the current brand and community guidelines before advertising with a film.
- The sound is checked by numbers. A person has to listen.

## Related

- `speefe-mc`: the same for Minecraft.
- `roblox-studio-workflow`, `roblox-luau`: work on real games.
- `game-beat-edit`: edits from game clips.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
