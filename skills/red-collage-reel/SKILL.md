---
name: red-collage-reel
description: "Make a bold red, black and grey collage reel with cut-outs, tiny print and one giant word. Use for a brand, agency, fashion, sport or motivation reel, a manifesto, a poster-like product teaser, or Swiss and brutalist style."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: product
  pack: reel-style-pack
  updated: 2026-12-22
---

# Red collage reel

The look was studied from a public short video. Three colours, one object, one word: the picture is a poster that moves.

**Category:** product. **Command:** `/red-collage-reel`.

## When to use

- A brand line or product needs 10 to 20 strong seconds.
- There are photos to cut out, but no footage.
- The owner says Swiss, brutalist, or red and black.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Plan check, preview, render | `tools/red_collage.py` | always |
| Cut out a photo | skill `remove-background` | for the owner's own photos |
| Take a real screen or logo from a design | Figma MCP (`get_screenshot`, `download_assets`) | only for the owner's own file |
| Owner wants to edit it by hand | Canva MCP, Cardboard MCP | **ask first**: uploads the file |

## Steps

1. Get one statement in 4 to 6 parts from `viral-video-script`.
2. Choose one object a part. Photos need a transparent background.
3. Make the plan from `examples/plan.good.json`.
4. `python ../video-style-studio/tools/make_film.py red-collage-reel plan.json OUT` checks the plan and writes `OUT/sheet.jpg`. OUT is a work folder outside the skills and your notes. Fix every FAIL, look at the sheet once, improve, repeat.
5. The same command with `--go`, in the background, renders, adds sound, checks loudness, sync and flashes, and writes `OUT/final.mp4`. The owner's own song: `--sound song.mp3 --start SECOND`. No sound: `--mute`.

## The look, measured

| Part | Value |
|---|---|
| Colours | red near `#c4000f`, black, light grey. Nothing else |
| Grounds | grey, black and red take turns, so each cut flips lightness |
| Subject | greyscale cut-out with a soft shadow, in front of a flat circle or square |
| Print | barcode, labels, lines, dotted orbit, corner frame, very small |
| Giant word | blurred, cropped by the edge, behind the subject |
| Words | light and bold cuts of one tight sans; fade in 3 to 5 frames |
| Move | 80% of the travel in the first quarter second, then a slow drift |
| Cuts | 7 in 15 seconds, 11 of 14 big changes on a sound |

## Moves that fit

Hard cut with a ground flip. The red shape grows and fills the picture. The subject slides out the way the next one comes in. End on a small wordmark on black.

## Colour

Two or three hue families, one accent for one thing. A clear lightness change at each scene change. Text contrast at least 4.5:1. At most 3 flashes a second. More: skill `motion-colour`.

## Test, compare, improve

Never stop at the first render. Up to three rounds before the owner sees it: look at the sheet, fix the two weakest things, run again. With a reference add `--ref REEL.mp4`: it prints the biggest gaps. Then `video-qc-check`, and look at the frames yourself.

## Sound and rights

`--go` writes music and effects for this style, in code, free and local. No song is included or downloaded. The owner brings a licensed file, or adds the song in the app. No real lyrics on screen without permission.

Details on colour, comparing, sound, rights and saving tokens: `../video-style-studio/references/pack-rules.md`. Read it only when a question comes up.

## Files

- `tools/red_collage.py`: check, sheet, render.
- `tools/test_red_collage.py`: 17 checks.
- `examples/plan.good.json`, `plan.bad.json`.

## Limits

- The built-in subjects are simple shapes. Real photos look much better.
- Red fills must not strobe: keep one fill per scene and run the flash check.

## Related

- `saas-launch-film`: for software.
- `brand-guidelines`: when the brand is not red.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
