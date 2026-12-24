---
name: icon-type-explainer
description: "Make a kinetic explainer from pixel icons and one word at a time, light grey on near black with one red accent. Use for kinetic typography, a bold statement, an idea or skill explained without a presenter, a portfolio or service intro."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: explainer
  pack: reel-style-pack
  updated: 2026-12-22
---

# Icon and type explainer

The look was studied from public short videos. It is one style: a question on light grey, then the answer on black.

**Category:** explainer. **Command:** `/icon-type-explainer`.

## When to use

- One idea, 15 to 25 seconds, no footage and no presenter.
- The words carry the message and the objects make the joke.
- A portfolio, service or course needs an opener.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Plan check, preview, render | `tools/icon_type.py` | always |
| Heat picture of a person | skill `remove-background`, then `image` in the kind `heat` | only with the owner's own photo |
| Voiceover | ElevenLabs MCP or vidIQ `vidiq_voiceover_generate` | **ask first**: credits |
| Owner wants to edit it by hand | Canva MCP, Cardboard MCP | **ask first**: uploads the file |

## Steps

1. Get one question and one answer from `viral-video-script`. Split the answer into single words.
2. Copy `examples/plan.good.json` and write your shots. The kinds are listed by `python tools/icon_type.py --help`.
3. `python ../video-style-studio/tools/make_film.py icon-type-explainer plan.json OUT` checks the plan and writes `OUT/sheet.jpg`. OUT is a work folder outside the skills and your notes. Fix every FAIL, look at the sheet once, improve, repeat.
4. The same command with `--go`, in the background, renders, adds sound, checks loudness, sync and flashes, and writes `OUT/final.mp4`. The owner's own song: `--sound song.mp3 --start SECOND`. No sound: `--mute`.

## The look, measured

| Part | Value |
|---|---|
| Grounds | light grey `#e5e4e7` with a soft vignette, then near black `#0d0c10` |
| Accent | one red near `#f03a17`; blue only for one object |
| Type | tight bold sans in lower case, one word large, then the full line small |
| Objects | pixel shapes with a dark outline, turned in 3D |
| Beats | about 142 BPM. A word or an object changes on nearly every beat |
| Order | question, full line with icons, light to black, three one-word beats, scatter, letters roll in, name |

## Moves that fit

The soft light circle that wipes grey to black. Whip strokes behind a turning object. A burst of four points when a word lands. The icon that rolls through the letter places and leaves the word behind.

Size: made for [1080, 1920]. [1080, 1350] works too. Square is tight, and in wide format words overlap (tested 2026-12-22): the check warns.

## Colour

Two or three hue families, one accent for one thing. A clear lightness change at each scene change. Text contrast at least 4.5:1. At most 3 flashes a second. More: skill `motion-colour`.

## Test, compare, improve

Never stop at the first render. Up to three rounds before the owner sees it: look at the sheet, fix the two weakest things, run again. With a reference add `--ref REEL.mp4`: it prints the biggest gaps. Then `video-qc-check`, and look at the frames yourself.

## Sound and rights

`--go` writes music and effects for this style, in code, free and local. No song is included or downloaded. The owner brings a licensed file, or adds the song in the app. No real lyrics on screen without permission.

Details on colour, comparing, sound, rights and saving tokens: `../video-style-studio/references/pack-rules.md`. Read it only when a question comes up.

## Files

- `tools/icon_type.py`: check, sheet, render.
- `tools/motionkit.py`: the shared drawing engine of the pack.
- `tools/test_icon_type.py`.
- `examples/plan.good.json`, `plan.bad.json`.

## Limits

- The icons are drawn in code. A new one needs a small grid in `ICONS`, or a PNG beside the plan.
- One word at a time is easy to follow, but it cannot carry a long explanation. Use `ui-depth-explainer` for steps.

## Related

- `ui-depth-explainer`: for how-to steps with a voice.
- `explainer-video`: for a longer script.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
