---
name: motion-colour
description: "Colour rules and checks for moving pictures: palettes per scene, OKLab ramps, text contrast, colour change at cuts, flash safety. Use when a video needs a palette or transition colours, when text is hard to read, or a render flickers."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: support
  pack: reel-style-pack
  updated: 2026-12-23
---

# Motion colour

Colour is part of the edit, not a filter at the end. This skill plans it per scene and per cut, then measures the finished file.

**Category:** support. **Command:** `/motion-colour`.

## When to use

- Any video skill in this pack asks for a palette or a colour script.
- A cut feels weak or confusing.
- A title is hard to read.
- A finished film has strobes, bursts or fast cuts.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Ramps, mixes, contrast, plan check | `tools/motion_colour.py` | always |
| Measure a finished video | `motion_colour.py flash` with ffmpeg (the variable `FFMPEG`, else the PATH) | after every full render |
| Match shots of real footage | skill `video-colour-check` | footage |
| Take brand colours | Figma MCP `get_variable_defs` | only for the owner's own file |

## Steps

1. Name the feeling and the one thing that must stand out. That thing gets the accent.
2. Make the ramp: `python tools/motion_colour.py ramp "#113c75"`.
3. Write the colour script (one entry per scene, see `examples/colour-script.good.json`) and run `python tools/motion_colour.py check script.json`. Fix every FAIL.
4. Test each text colour: `python tools/motion_colour.py contrast "#f4f1e1" "#071537"`.
5. After the render: `python tools/motion_colour.py flash film.mp4`. It must say 3 or fewer flashes a second.

## What the research supports

| Rule | Basis |
|---|---|
| Two or three hues and clear lightness steps are liked more | study: O'Donovan and others 2011 |
| Neighbouring hues are the safest harmony; a figure reads better on a contrasting hue | study: Schloss and Palmer 2011 |
| Mix in OKLab, move along the shortest hue arc | standard: Ottosson 2020, CSS Color 4 |
| Text 4.5:1, large text 3:1 | standard: WCAG 1.4.3 |
| At most 3 flashes a second, no saturated red strobe | standard: WCAG 2.3.1 |
| Colour helps the eye find its place after a cut | study: Valuch and Ansorge 2015 |
| Excitement rises from blue and green to red; strong colour and brightness matter too | study: Wilms and Oberfeld 2018 |
| Pairs safe for colour-blind viewers: blue with orange, magenta with green, always with a lightness step | practice: Okabe and Ito |
| A colour script per scene | practice, not proof (Pixar) |

## Colour at each transition

| Transition | Colour move |
|---|---|
| Hard cut on the beat | Flip lightness: light ground to dark, or back. Keep one hue in both. |
| Whip or slide | Same ground colour on both sides, or the blur turns grey. |
| Push into an object | The object's colour becomes the next ground. |
| Fill or wipe | The accent fills the picture for 2 to 4 frames, then becomes the next ground. |
| Flash or burst | One flash only, off-white, never pure white to pure black and back. |
| Loop | The last ground equals the first. |

These moves come from the nine measured reels plus house choices.

## Files

- `tools/motion_colour.py`: ramp, mix, contrast, check, flash.
- `tools/test_motion_colour.py`: 15 checks.
- `examples/`: a colour script that passes and one that fails.

## Limits

- It measures flashes by average brightness in a grid. It is not a certified photosensitivity test.
- Liking is not views. None of these studies measured watch time on Reels or TikTok.
- Values marked house are starting points.

## Related

- `viral-video-script`: the beats the colours follow.
- `video-colour-check`: shot matching for footage.
- `color-motion`: palettes for app and web motion.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
