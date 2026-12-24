---
name: mixed-media-lyric
description: "Make a lyric video where every line gets its own material: ink, torn paper, tiles, records, neon, felt, wall relief. Use for a collage, scrapbook, handmade or indie lyric video, or an album teaser."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: music
  pack: reel-style-pack
  updated: 2026-12-22
---

# Mixed media lyric film

The look was studied from a public short video. The rule of the style: a new line means a new material, and one colour family holds it together.

**Category:** music. **Command:** `/mixed-media-lyric`.

## When to use

- A song has short lines with clear pictures in them.
- The owner wants handmade and warm, not glossy.
- An album, single or poem needs 20 to 35 seconds.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Plan check, preview, render | `tools/mixed_media.py` | always |
| Beat grid of the owner's song | `viral-video-script/tools` and skill `beat-sync-editing` | with a song |
| Find the song's name or link | Spotify MCP `search` | read only, gives no audio file |
| Owner wants to edit it by hand | Canva MCP, Cardboard MCP | **ask first**: uploads the file |

## Steps

1. Write 8 to 12 short lines, or use lines the owner has the rights to. Give each line the material its meaning suggests: a message goes in the chat, a shout comes from the paper head.
2. Copy `examples/plan.good.json` and write your shots. The kinds are listed by `python tools/mixed_media.py --help`.
3. Pick `key`, the colour that appears in every shot. Set `bpm` to the song: the picture pulses on it.
4. `python ../video-style-studio/tools/make_film.py mixed-media-lyric plan.json OUT` checks the plan and writes `OUT/sheet.jpg`. OUT is a work folder outside the skills and your notes. Fix every FAIL, look at the sheet once, improve, repeat.
5. The same command with `--go`, in the background, renders, adds sound, checks loudness, sync and flashes, and writes `OUT/final.mp4`. The owner's own song: `--sound song.mp3 --start SECOND`. No sound: `--mute`.

## The look, measured

| Part | Value |
|---|---|
| Materials | 11 in 33 seconds. Never the same one twice in a row |
| Key colour | deep red to pink, in every world |
| Tempo | about 160 BPM (or 80 counted in half time); 7 of 9 cuts on a sound |
| Texture | paper fibre, grain, soft window light, small print errors |
| Type | a different face for each material, always short |

## Moves that fit

The whole picture shrinks and becomes a photo in the next world. A paper piece falls into the next shot. A letter repeats into a trail that leads to the next word.

Size: made for [1080, 1920]. [1080, 1350] works too. Square is tight, and in wide format words overlap (tested 2026-12-22): the check warns.

## Colour

Two or three hue families, one accent for one thing. A clear lightness change at each scene change. Text contrast at least 4.5:1. At most 3 flashes a second. More: skill `motion-colour`.

## Test, compare, improve

Never stop at the first render. Up to three rounds before the owner sees it: look at the sheet, fix the two weakest things, run again. With a reference add `--ref REEL.mp4`: it prints the biggest gaps. Then `video-qc-check`, and look at the frames yourself.

## Sound and rights

`--go` writes music and effects for this style, in code, free and local. No song is included or downloaded. The owner brings a licensed file, or adds the song in the app. No real lyrics on screen without permission.

Details on colour, comparing, sound, rights and saving tokens: `../video-style-studio/references/pack-rules.md`. Read it only when a question comes up.

## Files

- `tools/mixed_media.py`: check, sheet, render.
- `tools/motionkit.py`: the shared drawing engine of the pack.
- `tools/test_mixed_media.py`.
- `examples/plan.good.json`, `plan.bad.json`.

## Limits

- The original was made by hand in After Effects with physics over two weeks. This tool gets the look, not every accident of real paper.
- Scans of the owner's own paper, ink and fabric lift it most.

## Related

- `pixel-lyric-video`, `synthwave-lyric-edit`: other song looks.
- `beat-sync-editing`: cutting real clips to a song.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
