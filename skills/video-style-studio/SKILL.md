---
name: video-style-studio
description: "Pick the video style for a job, make the film with one command, and compare it with a reference. Use when the owner wants a video but names no style, asks which style to use, sends a reel to copy, or a render must be improved."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: support
  pack: reel-style-pack
  updated: 2026-12-23
---

# Video style studio

The front door of the pack. Pick here, build with the style skill, come back to compare.

**Category:** support. **Command:** `/video-style-studio`.

## When to use

- The owner wants a video and has not named a style.
- The owner sends a new reel to copy.
- A round of test, compare and improve is due.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Plan to finished film in one command | `tools/make_film.py` | every film of the pack |
| List, pick, compare, score | `tools/style_compare.py` | always |
| Music and effects for a finished picture | `tools/reel_sound.py` with the skill `sound` | every video without its own song |
| Take a reel apart | skill `rea-video:rea-video` (runs locally) | a new reel; look at the frames yourself as well |
| Words | skill `viral-video-script` | every video |
| Colours | skill `motion-colour` | every video |
| Final checks | skills `video-qc-check`, `video-colour-check`, `pacing-check`, `delivery-check` | before hand-over |
| Trend and outlier research | vidIQ MCP, Contendeo MCP | **ask first**: credits |
| A shot no tool here can draw | vidIQ `vidiq_generate_video`, ElevenLabs image or video | **ask first**: credits, and it needs an AI label |

## Steps

1. Ask for the goal, the platform and what exists (song, photos, screens, world, presenter). One question is often enough.
2. `python tools/style_compare.py pick "your brief"`. Show the best two with one line each and recommend one.
3. Load that style's skill and write its plan.
4. `python tools/make_film.py STYLE plan.json OUT`, look at `OUT/sheet.jpg`, improve, then the same with `--go` in the background. `--ref REEL.mp4` prints the gaps to a reference. Not for `speefe-rblx-explainer`: it films in Studio, follow its own steps.
5. Fix the two biggest gaps. At most three rounds, then show the owner (house).

## Styles

| Category | Skill | In one line |
|---|---|---|
| music | `pixel-lyric-video` | stepped pixel art with brush words |
| music | `block-world-song-film` | real Minecraft worlds and skins in Blender |
| music | `mixed-media-lyric` | a new material for every line |
| music | `synthwave-lyric-edit` | neon, record player, sunset, comic page |
| music | `game-beat-edit` | real game clips cut to every kick of a song |
| music | `block-trailer-animation` | a small story in a soft-lit block world |
| explainer | `ui-depth-explainer` | tilted cards on lit paper, calm voice |
| explainer | `icon-type-explainer` | pixel objects and one word at a time |
| explainer | `matte-type-tutorial` | the lesson happens behind the presenter |
| explainer | `speefe-mc` | a Minecraft fact, filmed in the real game, told and proved |
| explainer | `speefe-rblx-explainer` | the same in Roblox Studio on stud maps |
| product | `saas-launch-film` | from noise to a working prompt |
| product | `blender-build-film` | any 3D model builds itself from flying stones |
| product | `pixel-reveal-promo` | blocks and dots build each picture |
| product | `warm-brand-story` | cream, sunlit 3D room, two eyes |
| product | `red-collage-reel` | a red, black and grey poster that moves |
| behind the scenes | `storyboard-breakdown` | sketch left, film right |
| support | `viral-video-script` | hook, beats, words, sound plan |
| support | `motion-colour` | palettes, cuts, contrast, flashes |

## A new reel to copy

1. Measure it: length, size, cuts, tempo, palette, motion. Look at a sheet of at least 24 frames.
2. Write down the rule of the style in one sentence. If an existing style has the same rule, extend that one.
3. Build it with own drawings, own words and own brand names. Never reuse frames, logos, characters or lyrics.
4. Add the style to `tools/styles.json`, give it a skill with tests, and do the compare rounds.

## What the score means

It compares motion, stillness, cuts, brightness, contrast, colour strength, palette and detail. It is a house measure: it finds gaps, it does not judge taste. A film can score 95 and be dull. Look at it.

## Colour

Two or three hue families, one accent for one thing. A clear lightness change at each scene change. Text contrast at least 4.5:1. At most 3 flashes a second. More: skill `motion-colour`.

## Sound and rights

No song is included or downloaded. The owner brings a licensed file, or adds the song in the app. No real lyrics on screen without permission.

## Files

- `tools/make_film.py`: check, sheet, render, sound, checks, small copy.
- `references/pack-rules.md`: colour, comparing, sound, rights, saving tokens.
- `tools/hud.py` (14 game signs), `hud2.py` (comment cards and wall, crafting, tiers, film gauge, podium, ability titles, like, subscribe and follow buttons), `vfx_more.py` (8 effects, 6 transitions), `stickers.py` (111 icons), `reactions.py` (34 loops), `memefx.py`: all drawn here, no download. Tables in `references/cut-format.md`.
- `tools/voice_cut.py`: cuts filmed game scenes to a voice: script check, word times, captions, graphics, sound (`references/cut-format.md`). Used by both game explainers. `references/explainer-method.md`: their method.
- `tools/style_compare.py`: list, pick, sheet, score.
- `tools/styles.json`: the list.
- `tools/reel_sound.py`: cues, make, check, mux; nine voices, one per kind of style. For Minecraft films it also plays the real sounds of the owner's installed game (`"game_sounds": false` turns that off).
- `tools/asks.py`, `references/asks.json`: one short like, subscribe or follow line behind the ending, another one for every film: list, record, add, strip.
- `tools/topic_search.py`: asks YouTube whether somebody has told an idea already (needs `yt-dlp`).
- `tools/own_voice.py`: speaks lines in the owner's own voice, on this computer. `tools/feeling.py`: more melody for a spoken line. `tools/voice_mix.py`: clear voice in front, everything else under it.
- Tests: `tools/test_style_compare.py`, `test_reel_sound.py`, `test_make_film.py`, `test_voice_cut.py`, `test_topic_search.py`, `test_own_voice.py`, `test_voice_mix.py`, `test_asks.py`.
- `examples/`: two briefs, one clear and one too vague.
- `tools/story.py`, `story_fx.py`, `mc_host.py`, `test_story.py`: story style for `voice_cut.py`: host from a Minecraft skin, dark room, impact frames, cards. Fields: `../speefe-mc/references/story-format.md`.

## Limits

- Sound made in code needs the separate skill `sound` (its `scripts/dsp.py`, in `~/.claude/skills/sound`). It is not part of this pack. Without it: the owner's song (`--sound`) or no sound (`--mute`).
- `pick` matches words, it does not understand a brief. Read its answer critically.
- The score needs two videos of a similar kind.
- `reel_sound.py` was checked by numbers and pictures of the sound. Nobody has listened yet: listen before you publish.

## Related

- `video-edit-master`: editing real footage.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
