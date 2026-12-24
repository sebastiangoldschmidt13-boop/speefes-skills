---
name: pixel-reveal-promo
description: "Make a sharp product promo where blocks and dots build every picture: dot photos, colour bands, globe, stacking cards. Use when the owner promotes an app, fintech, agency, template or course, or wants a pixel, dot-matrix or halftone reveal."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: product
  pack: reel-style-pack
  updated: 2026-12-22
---

# Pixel reveal promo

The look was studied from a public short video. The effect is quiet: fast build, then the picture stands and can be read.

**Category:** product. **Command:** `/pixel-reveal-promo`.

## When to use

- A product or service needs 15 to 25 calm, exact seconds.
- The brand has one strong marker colour.
- The owner has two or three good photos.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Plan check, preview, render | `tools/pixel_reveal.py` | always |
| Take a real screen or logo from a design | Figma MCP (`get_screenshot`, `download_assets`) | only for the owner's own file |
| Voiceover | ElevenLabs MCP or vidIQ `vidiq_voiceover_generate` | **ask first**: credits |
| Owner wants to edit it by hand | Canva MCP, Cardboard MCP | **ask first**: uploads the file |

## Steps

1. Write one question, the product, three facts and one call. Facts must be true: numbers come from the owner.
2. Copy `examples/plan.good.json` and write your shots. The kinds are listed by `python tools/pixel_reveal.py --help`.
3. Set `colors`: `marker` for the logo and key words, `band` for the warm half, `page` for the dark card.
4. `python ../video-style-studio/tools/make_film.py pixel-reveal-promo plan.json OUT` checks the plan and writes `OUT/sheet.jpg`. OUT is a work folder outside the skills and your notes. Fix every FAIL, look at the sheet once, improve, repeat.
5. The same command with `--go`, in the background, renders, adds sound, checks loudness, sync and flashes, and writes `OUT/final.mp4`. The owner's own song: `--sound song.mp3 --start SECOND`. No sound: `--mute`.

## The look, measured

| Part | Value |
|---|---|
| Stillness | 75% of the frames are still: snap, hold, snap |
| Colours | black, dark teal `#23434b`, lime `#d4ff70`, orange `#f7a008` |
| Type | small light sans in the middle, key word in a marker box |
| Pace | 9 cuts in 23 seconds at about 119 BPM; 11 of 12 on a sound |
| End | a warm picture held for 8 seconds with one word on each side |

## Moves that fit

Scattered squares fill to a picture. A selection box with corner handles grows round two words. Blocks eat the page from one corner. Panels slide apart and the sentence splits with them.

Size: made for [1080, 1920]. [1080, 1350] works too. Square is tight, and in wide format words overlap (tested 2026-12-22): the check warns.

## Colour

Two or three hue families, one accent for one thing. A clear lightness change at each scene change. Text contrast at least 4.5:1. At most 3 flashes a second. More: skill `motion-colour`.

## Test, compare, improve

Never stop at the first render. Up to three rounds before the owner sees it: look at the sheet, fix the two weakest things, run again. With a reference add `--ref REEL.mp4`: it prints the biggest gaps. Then `video-qc-check`, and look at the frames yourself.

## Sound and rights

`--go` writes music and effects for this style, in code, free and local. No song is included or downloaded. The owner brings a licensed file, or adds the song in the app. No real lyrics on screen without permission.

Details on colour, comparing, sound, rights and saving tokens: `../video-style-studio/references/pack-rules.md`. Read it only when a question comes up.

## Files

- `tools/pixel_reveal.py`: check, sheet, render.
- `tools/motionkit.py`: the shared drawing engine of the pack.
- `tools/test_pixel_reveal.py`.
- `examples/plan.good.json`, `plan.bad.json`.

## Limits

- The built-in pictures are simple drawings. Photos with a clear shape look much better as dots.
- Fine dots suffer in strong upload compression. Export at a high bit rate.

## Related

- `saas-launch-film`: when the product itself must act.
- `red-collage-reel`: when the brand is loud.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
