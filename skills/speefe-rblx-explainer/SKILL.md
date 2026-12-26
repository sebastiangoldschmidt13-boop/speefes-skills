---
name: speefe-rblx-explainer
description: "Make a finished Roblox explainer Short in the real Roblox Studio: opens Studio with a stud world of ten classic map types and a working back end, proves numbers in play mode, films noobs or real avatars, cuts to a voice with captions. Use for a Roblox fact, tip, myth, dev trick or did-you-know Short, or rblx explainer."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: explainer
  pack: reel-style-pack
  updated: 2026-12-23
---

# Roblox explainer Short

The Roblox sister of `speefe-mc`: same workflow, same editor, but the scenes are built and filmed in Roblox Studio over Studio's own MCP server. No plugin is needed.

**Category:** explainer. **Command:** `/speefe-rblx-explainer`.

## When to use

- A Roblox fact, tip, trap, myth or dev trick fits into 20 to 60 seconds with a voice.
- The owner says Roblox explainer, or wants stud maps, noobs and obbies in a video.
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
| Judge pictures without Studio | `tools/rblx_scene.py sketch` (Blender) | early, or when Studio is not signed in |
| Luau for a test, or for a new device | skill `roblox-luau` | when needed |
| Voice, best | the owner's own recording, one WAV per line | ask once |
| Voice, the owner's own, copied on this PC | `voice_cut.py say CUT.json own`: speaks every line several times, checks each word, keeps the take closest to the owner | set up once: "Own voice" in `cut-format.md` of `video-style-studio`. Only the voice of a person who said yes; the recording never goes into a skill or online |
| Voice, free and local | Piper: `voice_cut.py say CUT.json VOICE.onnx` | read the licence of the voice first: some are for non-commercial use only |
| Voiceover | ElevenLabs MCP or vidIQ `vidiq_voiceover_generate` | **ask first**: credits |
| Cut, captions, graphics, sound | `../video-style-studio/tools/voice_cut.py` with the skill `sound` | always |

## Steps

1. `python tools/rblx_scene.py doctor`, then `open`. Something missing: first table of `references/scene-plan.md`. Then ask the owner the three things below.
2. Topic: pitch five, the owner picks. `../video-style-studio/references/explainer-method.md`, part 1.
3. Facts: list every claim. Measure it: copy `examples/walk_speed.prove.luau`, change it, `python tools/rblx_scene.py prove TEST.luau OUT.json`. Always with a control. Say which settings were used: each game changes them.
4. Script into `lines` of the cut file (copy `examples/race.cut.json`, fields in `../video-style-studio/references/cut-format.md`). `python ../video-style-studio/tools/voice_cut.py text CUT.json` until there is no FAIL. The owner reads it before you film.
5. Shot list: one row per sentence. Pick the map (`python tools/stud_maps.py list`), then one scene plan per place (copy `examples/race.scene.json`, fields in `references/scene-plan.md`). `python tools/rblx_scene.py check PLAN.json`.
6. `python tools/rblx_scene.py sketch PLAN.json OUT` or, in Studio, `run PLAN.json SCENES/<name> --preview`. Open every sheet. Fix, repeat.
7. `python tools/rblx_scene.py run PLAN.json SCENES/<name>`, in the background, once per scene.
8. Voice: `voice_cut.py say`, or the owner's files. Then `voice_cut.py check CUT.json` and `voice_cut.py make CUT.json OUT.mp4`. For the look of the Minecraft films put `"captions": {"caps": true, "size": 50, "y": 0.615}` and `"music": {"on": false}` in the cut file. Keep timers away from name labels: jumpers carry them up to the edge.
9. Review: part 7 of the method. Look at frame 0, at `OUT_cuts.jpg` and at each WARN second. Then `video-qc-check`. Hand over the film with title, description, tags, what was proved and what was not.

## Before the first film: ask once, in one message

1. A Roblox name for the avatar, or the classic noob?
2. The voice: their own recording, a free local voice, or a paid one?
3. The channel so far and any topic they want.

## Rules

- No number and no "always" or "never" without a fact that is written down with its proof. Film a control next to every test.
- Preview small, open every sheet, then export once. Never use a full export to find out whether a camera works.
- Fix every fault you know of before the owner sees anything.
- Never copy another creator's script, set, skin, voice or title. No promise of views or money.
- Nobody but the owner posts or says post.
- Leave nothing running: close what you opened, never what you did not open.

## The stud world

Ten own layouts of the kinds of maps every player knows: baseplate, brick battle arena, obby, tycoon, egg hub, town, tower defence, disaster island, sword fight, prison. Each has named marks to film at. `backend.luau` makes them play: lava, checkpoints, coins, pads, droppers, belts, buttons, gates, leaderboard. They live in one place file outside the owner's games.

## Colour

Two or three hue families, one accent for one thing. A clear lightness change at each scene change. Text contrast at least 4.5:1. At most 3 flashes a second. More: skill `motion-colour`.

## Files

- `tools/rblx_scene.py`: doctor, open, close, check, sketch, run, prove, clear.
- `tools/stud_maps.py`, `backend.luau`, `backend_client.luau`: the world and its game logic.
- `tools/stage.py`: people, props, devices and cameras, frame by frame. `studio_stage.luau`: draws them in Studio. `tiles.py`: sharp tall pictures from Studio's wide window. `mcp_studio.py`: the wire. `sketch_blender.py`: the stand-in.
- `tools/test_rblx.py`.
- `references/scene-plan.md`: set-up, maps, every field.
- `examples/`: a race, its cut, a test script for play mode, a broken plan.

## Limits

- **Run in real Studio on 2026-12-23** (Windows 11): 8 cameras of the race film (1002 pictures, about one hour) on one map, the back end test in play mode (21 checks passed), the walk and jump race with the player's own R15 character and the speed measurement. On 2026-12-26 a whole film with a real avatar on the baseplate: 20 cameras, 936 pictures, 26 minutes. No record of a Studio run for filming on the other maps. The camera check warns that some labels are cut off at the edge: open the sheets.
- A minimized Studio draws nothing. `run` brings the window back by itself, and stops when the picture stays empty. With `SPEEFE_HIDDEN=1` the window works outside of the screen (Windows). `SPEEFE_STRIPS=3` films faster, 4 is sharper.
- `close` ends Studio only when the stud world is the one thing open in it. Work in other places is never closed.
- The place file is a stage. It is never published and never one of the owner's games.
- `sketch --film` clips are drawn by Blender. Do not call them Roblox footage.
- Roblox's name, logo and looks have their own rules. Read the current brand and community guidelines before advertising with a film.
- The sound is checked by numbers. A person has to listen.

## Related

- `speefe-mc`: the same for Minecraft.
- `roblox-studio-workflow`, `roblox-luau`: work on real games.
- `game-beat-edit`: edits from game clips.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
