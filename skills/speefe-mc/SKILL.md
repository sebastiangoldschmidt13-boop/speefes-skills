---
name: speefe-mc
description: "Make a finished Minecraft Short in the real game, in two styles: explainer (a fact, tip, myth, proved by the game's log) and story (one own change to the game that gets out of hand, with the owner's skin as host, levels and a twist). Films with mods and shaders, cuts to a voice. Use for any Minecraft video with a voice, mc explainer, did-you-know, or 'I added X to Minecraft'."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: explainer
  pack: reel-style-pack
  updated: 2026-12-28
---

# Minecraft Shorts, explainer and story

From an idea to a finished 24 to 60 second Short, all by itself. The real game opens, a set is built, the player acts, cameras film, and the log says what is true. Our own workflow, checks, editor and texts. The mod that moves the game is the Scene Engine by Tenax: installed separately, not part of this skill.

**Category:** explainer. **Command:** `/speefe-mc`.

## When to use

- Explainer style: a Minecraft fact, tip, trap, ladder or myth fits into 20 to 60 seconds with a voice.
- Story style: the owner adds something to the game, breaks it, or tells what happened. `references/story-format.md`.
- The owner says Minecraft explainer, or wants it filmed in the real game with mods and shaders.
- The game cannot be opened, or a scene is easier drawn: Blender mode at the end of this page. For a song or a map tour use `block-world-song-film`.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Is everything there? Set up | `tools/mc_scene.py doctor`, `setup --shaders --whisper` | first time on a computer. **ask first**: `setup` downloads about 6 GB |
| Topic, facts, script, shots, review | `../video-style-studio/references/explainer-method.md` | the part for the step you are at |
| Which kind of script, skeleton, check | `tools/script_types.py`, `references/script-types.md`: twelve kinds, from power ladder to detective | always, before the script |
| Hook variants | skill `viral-video-script` | when the first line is weak |
| Prove a number, film a scene | `tools/mc_scene.py` run, events, prove (real Minecraft with Flashback, Iris, Sodium, Complementary) | always |
| What the mods can do (actions, stand-ins, cameras) and their licences | `references/mods.md` | before you write a scene plan |
| Story style: script order, host, impact, cards | `references/story-format.md` | story |
| Bet, scale, ladder on one spot, growing machine, repair, tour: how the strong ones are built | `references/bets-and-scale.md` | before the script |
| Ideas people send on | `references/why-it-spreads.md` | story, before the pitch |
| Add one own thing to the game | `tools/mc_pack.py`, `references/add-to-the-game.md`; bigger things: skills `minecraft-datapack`, `minecraft-modding` | story |
| Thumbnail | skill `mc-thumbnail` | when a cover is needed |
| Commands and builds for a set | skills `minecraft-commands-scripting`, `minecraft-redstone-builds` | when a set needs them |
| Voice, best | the owner's own recording, one WAV per line | ask once |
| Voice, the owner's own, copied on this PC | `voice_cut.py say CUT.json own`: speaks every line several times, checks each word, keeps the take closest to the owner | set up once: "Own voice" in `cut-format.md` of `video-style-studio`. Only the voice of a person who said yes; the recording never goes into a skill or online |
| Voice, free and local | Piper: `voice_cut.py say CUT.json VOICE.onnx` | read the licence of the voice first: some are for non-commercial use only |
| Voiceover | ElevenLabs MCP or vidIQ `vidiq_voiceover_generate` | **ask first**: credits |
| Cut, captions, graphics, sound | `../video-style-studio/tools/voice_cut.py` with the skill `sound` | always |
| The result as a game sign | `hud_versus` for two sides, `hud_health` for a herd or a wall, `hud_toast` for one: only with numbers counted in the game | the first picture after the result, one per test |
| Is the topic wanted? | WebSearch, vidIQ MCP | vidIQ: **ask first**, credits |

## Steps

1. Pick the style with the owner: explainer or story. The steps are the same. For a story read `references/story-format.md` first and build the change with `tools/mc_pack.py`.
2. `python tools/mc_scene.py doctor`. Something missing: `references/real-game.md`. Then ask the owner the three things below.
3. Topic: pitch five, the owner picks. `../video-style-studio/references/explainer-method.md`, part 1.
4. Facts: list every claim. For each number write a small scene, `python tools/mc_scene.py run TEST.json SCENES --record`, then `prove SCENES/<name> health@land health@end`. Always with a control. What the game does not confirm is not said.
5. Kind first: `python tools/script_types.py pick`, then `new TYPE CUT.json`. Script into `lines` of the cut file (`examples/real.cut.json` shows the fields only: it is a 38 word test and fails the script check; fields in `../video-style-studio/references/cut-format.md`). `python tools/script_types.py check CUT.json` and `python ../video-style-studio/tools/voice_cut.py text CUT.json` until there is no FAIL. The owner reads it before you film.
6. Shot list: one row per sentence, what is seen, what is built, which scene. Then one scene plan per place (copy `examples/real.scene.json`, notes in `references/real-game.md`). `python tools/mc_scene.py check PLAN.json`.
7. `python tools/mc_scene.py run PLAN.json SCENES --preview`. Open every sheet. Fix, repeat. A changed scene is filmed again by itself.
8. Voice: `voice_cut.py say CUT.json ...`, or the owner's files. Write `shots` into the cut file: which clip starts on which spoken word (`cut-format.md`). Then `python tools/mc_scene.py run PLAN.json SCENES --export --cut CUT.json`, in the background, once: it films only the cameras and moments the cut shows. Without `--cut` it films everything.
9. `voice_cut.py check CUT.json` and `voice_cut.py make CUT.json OUT.mp4`. Every cut, caption, graphic and sound hangs on a spoken word.
10. Review: part 7 of the method. Look at frame 0, at `OUT_cuts.jpg` and at each WARN second. Then `video-qc-check`. Hand over the film with title, description, tags, what was proved and what was not.

## Before the first film: ask once, in one message

1. A skin file (64x64 PNG), slim or wide arms? Without one the game's own skin is used. Never pick one for them.
2. The voice: their own recording, a free local voice, or a paid one?
3. The channel so far and any topic they want.

## Rules

- No number and no "always" or "never" without a fact that is written down with its proof. Film a control next to every test.
- The picture shows what the voice names, and its end: alive, dead or gone. "Picture and voice" in `references/real-game.md`.
- Preview small, open every sheet, then export once. Never use a full export to find out whether a camera works.
- Fix every fault you know of before the owner sees anything.
- Never copy another creator's script, set, skin, voice or title. No promise of views or money.
- Nobody but the owner posts or says post.
- Leave nothing running: close what you opened, never what you did not open.

## Blender mode

Draws the same world without starting the game: quiet scenes, giants, a mountain cut open. No redstone, water, fights or proof. One file `short.json`, fields in `references/short-format.md`, start from `examples/short.good.json`.

1. `python tools/explainer.py check short.json`.
2. `python ../video-style-studio/tools/make_film.py speefe-mc short.json OUT` writes a sheet, the same with `--go` the film.

## What was measured

| Tested on 2026-12-23, Minecraft Java 26.3 | Result |
|---|---|
| The same 15 s script cut by our editor and the original one | cuts and captions within one frame, big words and sounds the same, both -14.3 LUFS; falling figures 1 to 2 frames apart between two recordings |
| Own change "hold it in", four levels in the lab | 7, 42, 87, 137 ticks held gave level 1 to 4; 91, 91, 41, 0 of 91 planks left |
| 12 block fall | stone 20 to 11 health, slime 20, slime while sneaking 20 and no bounce |
| Start of the game | 12 to 70 s. Film once 30 s, export about 30 s a camera |

## Colour

Two or three hue families, one accent for one thing. A clear lightness change at each scene change. Text contrast at least 4.5:1. At most 3 flashes a second. More: skill `motion-colour`.

Details on colour, comparing, sound, rights and saving tokens: `../video-style-studio/references/pack-rules.md`. Read it only when a question comes up.

## Files

- `tools/mc_scene.py`: doctor, setup, check, run, events, prove, stop, status. `tools/test_mc_scene.py`.
- `tools/script_types.py`, `test_script_types.py`, `references/script-types.md`, `script-types.json`: the kinds of script.
- `tools/mc_pack.py`: folder with commands to a small mod. `tools/test_mc_pack.py`.
- `references/story-format.md`, `bets-and-scale.md`, `why-it-spreads.md`, `add-to-the-game.md`, `examples/hold-it-in/`: story style.
- `references/real-game.md`: what must be installed, one scene from start to end, faults. `references/mods.md`: what the mods can do, who made them, their terms.
- `examples/real.scene.json`, `real.cut.json`: the fall test above.
- `tools/explainer.py`, `test_explainer.py`, `references/short-format.md`, `examples/short.good.json`, `short.bad.json`: Blender mode.

## Limits

- Needs Minecraft Java Edition, the Scene Engine, Java 25 and a graphics card. Tested on Windows 11 only.
- The Scene Engine is free for own videos. Its terms forbid selling it and passing it on, changed or not, anywhere but GitHub: never pack it into this skill.
- Blender mode (`explainer.py`) and its test need the skill `block-world-song-film` beside this one.
- One player and one world on this computer. No servers, no Bedrock.
- Exported clips can carry the game's sound (7 of 9 in one test, the two top-down cameras were silent). Check each clip; other sounds are placed in the cut.
- Minecraft's name, textures and worlds have their own rules. Read the current usage guidelines before advertising with a film.
- The sound is checked by numbers. A person has to listen.

## Related

- `speefe-rblx-explainer`: the same for Roblox.
- `block-world-song-film`: songs and maps in Blender.
- `mc-explainer` (by Tenax, its own licence): the project the Scene Engine comes from.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
