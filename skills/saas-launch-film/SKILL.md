---
name: saas-launch-film
description: "Make a software launch film: noise turns into a working prompt, results, a fixed error, a promise and the logo. Use when the owner launches or teases an app, SaaS, AI tool, website, plugin or feature and has no footage."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: product
  pack: reel-style-pack
  updated: 2026-12-22
---

# SaaS launch film

The look was studied from a public short video. The story goes from noise to calm: the product is the moment the light comes on.

**Category:** product. **Command:** `/saas-launch-film`.

## When to use

- A product or feature needs 20 to 35 seconds.
- There is a prompt, a result or a workflow to show.
- The owner wants the polish of a big software launch with their own brand.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Plan check, preview, render | `tools/saas_launch.py` | always |
| Take a real screen or logo from a design | Figma MCP (`get_screenshot`, `download_assets`) | only for the owner's own file |
| Screens of a website | skill `full-page-screenshot` | the owner's own site |
| Voiceover | ElevenLabs MCP or vidIQ `vidiq_voiceover_generate` | **ask first**: credits |
| Owner wants to edit it by hand | Canva MCP, Cardboard MCP | **ask first**: uploads the file |

## Steps

1. Write down: the noise the user lives in, the one thing they type, what comes out, the promise, the name. `viral-video-script` turns it into beats.
2. Copy `examples/plan.good.json` and write your shots. The kinds are listed by `python tools/saas_launch.py --help`.
3. Set `action` to the brand's own action colour. It is used for the button, the ring and the last word only.
4. `python ../video-style-studio/tools/make_film.py saas-launch-film plan.json OUT` checks the plan and writes `OUT/sheet.jpg`. OUT is a work folder outside the skills and your notes. Fix every FAIL, look at the sheet once, improve, repeat.
5. The same command with `--go`, in the background, renders, adds sound, checks loudness, sync and flashes, and writes `OUT/final.mp4`. The owner's own song: `--sound song.mp3 --start SECOND`. No sound: `--mute`.

## The look, measured

| Part | Value |
|---|---|
| Arc | noise, signals join, ring, brand, prompt, fan, code, growth, promise, logo |
| Grounds | black for the first third, then white, sky and cream |
| Accent | one strong blue near `#0028ff` for everything that acts |
| Type | small two-colour words in the middle of a lot of space |
| Pace | 9 cuts in 31 seconds, 11 of 14 big changes on a sound, about 108 BPM |

## Moves that fit

A line that splits and carries the eye to each item. Dots that stretch into arcs and close to a ring. Push into the send button, which throws the results out. The wrong line turns the sky red, the fix turns it back.

Size: made for [1080, 1920]. [1080, 1350] works too. Square is tight, and in wide format words overlap (tested 2026-12-22): the check warns.

## Colour

Two or three hue families, one accent for one thing. A clear lightness change at each scene change. Text contrast at least 4.5:1. At most 3 flashes a second. More: skill `motion-colour`.

## Test, compare, improve

Never stop at the first render. Up to three rounds before the owner sees it: look at the sheet, fix the two weakest things, run again. With a reference add `--ref REEL.mp4`: it prints the biggest gaps. Then `video-qc-check`, and look at the frames yourself.

## Sound and rights

`--go` writes music and effects for this style, in code, free and local. No song is included or downloaded. The owner brings a licensed file, or adds the song in the app. No real lyrics on screen without permission.

Details on colour, comparing, sound, rights and saving tokens: `../video-style-studio/references/pack-rules.md`. Read it only when a question comes up.

## Files

- `tools/saas_launch.py`: check, sheet, render.
- `tools/motionkit.py`: the shared drawing engine of the pack.
- `tools/test_saas_launch.py`.
- `examples/plan.good.json`, `plan.bad.json`.

## Limits

- Show only what the product really does. A drawn result is a picture, not proof.
- The landscapes are drawn. The owner's own photos make it look more real.

## Related

- `saas-motion-video`: other software film styles.
- `product-launch-motion`: when real screens lead.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
