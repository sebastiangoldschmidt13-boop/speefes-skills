---
name: speefe-rblx-explainer
description: "Make a finished Roblox explainer Short in the real Roblox Studio: opens Studio with a stud world of ten classic map types and a working back end, proves numbers in play mode, films the owner's real avatar with Roblox's own animations, noobs, crowds, props and effects, cuts to a voice with captions, pictures and sounds. Use for a Roblox fact, tip, myth, dev trick or did-you-know Short, or rblx explainer."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: explainer
  pack: reel-style-pack
  updated: 2026-12-27
---

# Roblox explainer Short

From an idea to a finished Short in the **real Roblox Studio**, with the owner's own avatar. The sister of `speefe-mc`: same workflow, same editor. Scenes are built, acted and filmed over Studio's own MCP server, picture by picture, so nothing stutters. No plugin.

**Category:** explainer. **Command:** `/speefe-rblx-explainer`.

## When to use

- A Roblox fact, tip, limit, trap, myth or dev trick, or a tool like an AI helper, explained in 15 to 60 seconds with a voice.
- The owner says Roblox explainer, or wants the avatar, stud maps, noobs and obbies in a video.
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
9. Voice: `voice_cut.py say`, or the owner's files. Then `voice_cut.py check CUT.json` and `voice_cut.py make CUT.json OUT.mp4`. First shot `"open": true`, captions `"pop": true`, `"music": {"on": false}`. Pictures, panels, arrows and counters only where they show something.
10. Review your own film with `references/final-review.md`: avatar, every sign, letters, light, facts. Repair and look again, twice at most, then hold it. Also frame 0, `OUT_cuts.jpg` and each WARN second. Then `video-qc-check`. Hand over the film with title, description, tags, what was proved and what was not.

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
| 278 videos of four accounts, 2026-12-26 | the topic and the first sentence carry a film, the cut keeps people: `references/what-gets-views.md` |

## Files

- `tools/rblx_scene.py`: doctor, open, close, check, run, prove, clear, sketch.
- `tools/anims.py`: emotes and gestures of the real avatar.
- `tools/stage.py`: people, crowds, props, devices, effects and cameras, frame by frame. `studio_stage.luau`: draws them in Studio, with light and moods. `tiles.py`: sharp tall pictures from Studio's wide window. `mcp_studio.py`: the wire. `sketch_blender.py`: the draft.
- `tools/stud_maps.py`, `backend.luau`, `backend_client.luau`: the world and its game logic. `tools/test_rblx.py`.
- `references/what-gets-views.md`, `how-its-filmed.md`, `scene-plan.md`, `final-review.md`.
- `examples/`: avatar, ladder, studio, a race with its cut, a test script for play mode, a broken plan.

## Limits

- Films were made on the baseplate and in one race. No record of a Studio run for filming on the other maps: preview first. Not run in Studio yet: `eyes` and `chase` in a finished film, the moods `night`, `storm` and `arcade`, `desk`, `podium`, `screen`. The camera check warns that some labels are cut off at the edge: open the sheets.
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
