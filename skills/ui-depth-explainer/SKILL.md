---
name: ui-depth-explainer
description: "Make a calm cinematic explainer from tilted cards, notes, browser pages, charts and short words with a cursor, no face needed. Use for a how-to, tips video, app or tool explainer, course teaser or voiceover video with screens."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: explainer
  pack: reel-style-pack
  updated: 2026-12-22
---

# UI depth explainer

The look was studied from a public short video. Flat cards look expensive because light, blur and perspective are treated as real.

**Category:** explainer. **Command:** `/ui-depth-explainer`.

## When to use

- A how-to or list of steps with a voiceover.
- An app, website or method must be shown without a screen recording.
- The owner says cinematic UI or floating cards.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Plan check, preview, render | `tools/depth_explainer.py` | always |
| Real screens as cards | skill `full-page-screenshot`, or `kind: image` with a file | when a real product is shown |
| Voiceover | ElevenLabs MCP or vidIQ `vidiq_voiceover_generate` | **ask first**: credits |
| Take a real screen or logo from a design | Figma MCP (`get_screenshot`, `download_assets`) | only for the owner's own file |
| Hand finish | After Effects or CapCut | only if the owner has it open |

## Steps

1. Write the voiceover first with `viral-video-script`. One idea per shot.
2. Make the plan from `examples/plan.good.json`: ground, cards, words with times, cursor, move.
3. `python ../video-style-studio/tools/make_film.py ui-depth-explainer plan.json OUT` checks the plan and writes `OUT/sheet.jpg`. OUT is a work folder outside the skills and your notes. Fix every FAIL, look at the sheet once, improve, repeat.
4. The same command with `--go`, in the background, renders, adds sound, checks loudness, sync and flashes, and writes `OUT/final.mp4`. The owner's own song: `--sound song.mp3 --start SECOND`. No sound: `--mute`.

## The look, measured

| Part | Value |
|---|---|
| Words | blur to sharp in 4 to 6 frames, one at a time, with the voice |
| Type | tight bold grotesque, plus one handwritten word a scene |
| Camera | always drifting; fast blurred move between ideas |
| Light | window shape and leaf shadows over the surface, dark corners |
| Grounds | paper, chalkboard green, meadow, dark page |
| Cuts | 5 in 35 seconds; 12 of 14 big changes within 80 ms of a sound |
| Palette | `#bebea7 #808361 #595238 #253c2a #191d1e #0c0d0f` |

## Moves that fit

Whip along the surface to the next card. Rack focus from card to words. The cursor clicks and the thing it clicks becomes the next scene. Change the ground when the topic changes, not before.

## Colour

Two or three hue families, one accent for one thing. A clear lightness change at each scene change. Text contrast at least 4.5:1. At most 3 flashes a second. More: skill `motion-colour`.

## Test, compare, improve

Never stop at the first render. Up to three rounds before the owner sees it: look at the sheet, fix the two weakest things, run again. With a reference add `--ref REEL.mp4`: it prints the biggest gaps. Then `video-qc-check`, and look at the frames yourself.

## Sound and rights

`--go` writes music and effects for this style, in code, free and local. No song is included or downloaded. The owner brings a licensed file, or adds the song in the app. No real lyrics on screen without permission.

Details on colour, comparing, sound, rights and saving tokens: `../video-style-studio/references/pack-rules.md`. Read it only when a question comes up.

## Files

- `tools/depth_explainer.py`: check, sheet, render.
- `tools/test_depth_explainer.py`: 20 checks.
- `examples/plan.good.json`, `plan.bad.json`.

## Limits

- Cards are drawn, not live. For a real screen, give an image.
- No voice is made. The voice comes from the owner or a paid tool.
- Rendering was tested on films under 10 seconds.

## Related

- `icon-type-explainer`: faster, flatter, one word at a time.
- `saas-launch-film`: when the video sells the product.
- `vox-explainer`: paper collage with facts.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
