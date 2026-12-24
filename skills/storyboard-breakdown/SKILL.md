---
name: storyboard-breakdown
description: "Turn a finished video into a breakdown: pencil storyboard on the left, film on the right, cutting together. Use for a process, before and after, making-of or sketch-to-final post, or a second post from a video that exists."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: behind the scenes
  pack: reel-style-pack
  updated: 2026-12-22
---

# Storyboard breakdown

The look was studied from a public short video. It is the cheapest good post there is: every finished video of this pack can become a second one.

**Category:** behind the scenes. **Command:** `/storyboard-breakdown`.

## When to use

- A finished video exists and needs a second life.
- The owner wants to show skill, not only the result.
- A client should see plan and result together.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Find cuts, check, preview, render | `tools/storyboard.py` | always |
| Real sketches | photos or scans of the owner's storyboard, named in `sketches` | when they exist |
| Caption and hook | skill `viral-video-script` | before posting |
| Owner wants to edit it by hand | Canva MCP, Cardboard MCP | **ask first**: uploads the file |

## Steps

1. Take a finished film the owner made or may show. Put it beside a plan copied from `examples/plan.good.json` and set `film`.
2. `python tools/storyboard.py cuts film.mp4` lists the cuts it finds. Look at them: fast flashes can give one or two extra. Put the right ones in `cuts`.
3. `python ../video-style-studio/tools/make_film.py storyboard-breakdown plan.json OUT` checks the plan and writes `OUT/sheet.jpg`. OUT is a work folder outside the skills and your notes. Fix every FAIL, look at the sheet once, improve, repeat.
4. The same command with `--go`, in the background, renders, adds sound, checks loudness, sync and flashes, and writes `OUT/final.mp4`. The owner's own song: `--sound song.mp3 --start SECOND`. No sound: `--mute`.

## The look, measured

| Part | Value |
|---|---|
| Left | pencil sketch on white, 39% of the width |
| Right | the finished film with a thin white frame, 53% of the width |
| Labels | small pixel letters above each panel |
| Ground | a very dark, blurred editing timeline |
| Cuts | sketch and film change in the same frame; 10 of 10 on a sound |
| Films that work | one flat colour, one object and one word a scene |

The sketches are made from colour edges, so pale figures on a bright ground stay visible. A sketch drawn by hand is always better: say so to the owner.

## Test, compare, improve

Never stop at the first render. Up to three rounds before the owner sees it: look at the sheet, fix the two weakest things, run again. With a reference add `--ref REEL.mp4`: it prints the biggest gaps. Then `video-qc-check`, and look at the frames yourself.

## Sound and rights

`--go` writes music and effects for this style, in code, free and local. No song is included or downloaded. The owner brings a licensed file, or adds the song in the app. No real lyrics on screen without permission.

Details on colour, comparing, sound, rights and saving tokens: `../video-style-studio/references/pack-rules.md`. Read it only when a question comes up.

## Files

- `tools/storyboard.py`: check, cuts, sheet, render.
- `tools/motionkit.py`: the shared drawing engine of the pack.
- `tools/test_storyboard.py`.
- `examples/plan.good.json` (built-in demo film), `plan.bad.json`.

## Limits

- A sketch made from the film is an effect, not proof of planning. Do not claim it was drawn first.
- Only use films the owner made or may show, music included.

## Related

- `demo-video`: to show a product instead of a process.
- All style skills of this pack: they make the film for the right side.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
