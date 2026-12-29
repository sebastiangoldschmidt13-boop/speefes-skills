---
name: matte-type-tutorial
description: "Make a talking-head tutorial where the lesson happens behind the head: panels, canvas, big words, captions on the chest. Use when the owner speaks to camera and teaches editing, design, software or a trick, or wants text behind a person."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: explainer
  pack: reel-style-pack
  updated: 2026-12-23
---

# Matte type tutorial

The look was studied from a public short video. The face stays, the lesson moves behind it, so nobody has to choose between person and screen.

**Category:** explainer. **Command:** `/matte-type-tutorial`.

## When to use

- The owner or a presenter explains 3 to 6 steps to camera.
- The steps happen in an app that can be shown as a panel.
- Text should stand behind a person.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Plan check, preview, render | `tools/matte_type.py` | always |
| Cut the presenter out, green screen | ffmpeg `chromakey` (the variable `FFMPEG`, else the PATH), see below | for a green or blue wall |
| Cut the presenter out, any wall | skill `remove-background` per frame, or Cardboard MCP `matte_media` | Cardboard: **ask first**, it uploads the clip |
| Words with times | skill `remotion-captions` or a local Whisper | for `captions` |
| Voiceover | ElevenLabs MCP or vidIQ `vidiq_voiceover_generate` | **ask first**: credits |

## Steps

1. Write the steps with `viral-video-script`, record the presenter against an even wall, chest up, light from one side.
2. Copy `examples/plan.good.json` and write your shots. The kinds are listed by `python tools/matte_type.py --help`.
3. Make the frames: `ffmpeg -i talk.mp4 -vf "chromakey=0x00b140:0.14:0.06,fps=30,scale=1080:-2" presenter/%05d.png`. Set `presenter` to that folder. Check the hair on one frame before you go on.
4. Put the caption times in `captions`: one to three words each.
5. `python ../video-style-studio/tools/make_film.py matte-type-tutorial plan.json OUT` checks the plan and writes `OUT/sheet.jpg`. OUT is a work folder outside the skills and your notes. Fix every FAIL, look at the sheet once, improve, repeat.
6. The same command with `--go`, in the background, renders, adds sound, checks loudness, sync and flashes, and writes `OUT/final.mp4`. The owner's own song: `--sound song.mp3 --start SECOND`. No sound: `--mute`.

## The look, measured

| Part | Value |
|---|---|
| Presenter | lower 60% of the picture, dark room, one strong colour of clothes |
| Lesson | behind the head: blue canvas, dark app panel, timeline or fan of pictures |
| Big words | heavy wide sans with a thin serif italic over it; the italic cuts a gap out of the word below |
| Captions | 1 to 3 words, small, on the chest |
| Pace | 9 cuts in 27 seconds, 9 of 11 on a sound; a short blurred zoom at every step |
| Order | show the finished effect, explain it in steps, show it again |

Size: made for [1080, 1920]. [1080, 1350] works too. Square is tight, and in wide format words overlap (tested 2026-12-22): the check warns.

## Colour

Two or three hue families, one accent for one thing. A clear lightness change at each scene change. Text contrast at least 4.5:1. At most 3 flashes a second. More: skill `motion-colour`.

## Test, compare, improve

Never stop at the first render. Up to three rounds before the owner sees it: look at the sheet, fix the two weakest things, run again. With a reference add `--ref REEL.mp4`: it prints the biggest gaps. Then `video-qc-check`, and look at the frames yourself.

## Sound and rights

`--go` writes music and effects for this style, in code, free and local. No song is included or downloaded. The owner brings a licensed file, or adds the song in the app. No real lyrics on screen without permission.

Details on colour, comparing, sound, rights and saving tokens: `../video-style-studio/references/pack-rules.md`. Read it only when a question comes up.

## Files

- `tools/matte_type.py`: check, sheet, render.
- `tools/motionkit.py`: the shared drawing engine of the pack.
- `tools/test_matte_type.py`.
- `examples/plan.good.json` (drawn stand-in person), `plan.bad.json`.

## Limits

- The drawn person is a stand-in for tests. The style needs a real presenter who agreed to be shown.
- The panels are drawn, not copies of a real app. Use the owner's own screen recordings for exact menus.
- The key only works as well as the light on the wall.

## Related

- `ui-depth-explainer`: the same lesson without a person.
- `cut-silences`, `cut-mistakes` (not in this pack, optional): clean the recording first.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
