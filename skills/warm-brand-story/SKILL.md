---
name: warm-brand-story
description: "Make a warm brand story: cream paper, a sunlit 3D room, misty hills, two cartoon eyes that become the name. Use for a friendly studio, agency, app or personal brand film, a calm about-us or manifesto, or a cosy 3D workspace."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: product
  pack: reel-style-pack
  updated: 2026-12-22
---

# Warm brand story

The look was studied from a public short video. One text style and one orange dot from start to end. The worlds change, the voice does not.

**Category:** product. **Command:** `/warm-brand-story`.

## When to use

- A studio, app or person explains why they exist in 15 to 25 seconds.
- The feeling matters more than the feature list.
- The name has a round letter that can become an eye.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Plan check, preview, render | `tools/warm_story.py` | always |
| Sunlit room and desk in 3D | `tools/warm_room.py` (Blender in the background, free) | for the kinds `room` and `glass` |
| Look inside the live scene | Blender MCP (`get_objects_summary`, `render_viewport_to_path`) | only if Blender is open and connected |
| Take a real screen or logo from a design | Figma MCP (`get_screenshot`, `download_assets`) | only for the owner's own file |
| Voiceover | ElevenLabs MCP or vidIQ `vidiq_voiceover_generate` | **ask first**: credits |
| A shot no tool here can draw | vidIQ `vidiq_generate_video`, ElevenLabs image or video | **ask first**: credits, and it needs an AI label |

## Steps

1. Write six short sentences: problem, what is missing, what we do, why it matters, the feeling, the name. At most seven words each.
2. Copy `examples/plan.good.json` and write your shots. The kinds are listed by `python tools/warm_story.py --help`.
3. Render the room once: `python tools/warm_room.py render f-room --view room --seconds 3` and `python tools/warm_room.py render f-side --view side --seconds 1.5`. `--picture screen.png` puts the owner's own screen on the monitor. Name the folders as `frames`. Without them the tool draws both in 2D.
4. `python ../video-style-studio/tools/make_film.py warm-brand-story plan.json OUT` checks the plan and writes `OUT/sheet.jpg`. OUT is a work folder outside the skills and your notes. Fix every FAIL, look at the sheet once, improve, repeat.
5. The same command with `--go`, in the background, renders, adds sound, checks loudness, sync and flashes, and writes `OUT/final.mp4`. The owner's own song: `--sound song.mp3 --start SECOND`. No sound: `--mute`.

## The look, measured

| Part | Value |
|---|---|
| Arc | problem, what is missing, what we do, why it matters, feeling, name |
| Colours | cream `#e7e5e0`, soft brown, sky blue, and one orange near `#e8862a` for the full stop |
| Type | one tight medium sans in one size. The dot is the only ornament |
| Pace | 12 of 14 cuts on a sound, about 102 BPM; soft camera, no shake |
| End | the eyes look round, one lands as a letter, the name holds 3 to 5 seconds |

## Moves that fit

The sentence stays while the world behind it changes. The camera flies through the hole of a letter. A bright flash opens the room.

Size: made for [1080, 1920]. [1080, 1350] works too. Square is tight, and in wide format words overlap (tested 2026-12-22): the check warns.

## Colour

Two or three hue families, one accent for one thing. A clear lightness change at each scene change. Text contrast at least 4.5:1. At most 3 flashes a second. More: skill `motion-colour`.

## Test, compare, improve

Never stop at the first render. Up to three rounds before the owner sees it: look at the sheet, fix the two weakest things, run again. With a reference add `--ref REEL.mp4`: it prints the biggest gaps. Then `video-qc-check`, and look at the frames yourself.

## Sound and rights

`--go` writes music and effects for this style, in code, free and local. No song is included or downloaded. The owner brings a licensed file, or adds the song in the app. No real lyrics on screen without permission.

Details on colour, comparing, sound, rights and saving tokens: `../video-style-studio/references/pack-rules.md`. Read it only when a question comes up.

## Files

- `tools/warm_story.py`: check, sheet, render.
- `tools/warm_room.py`: the Blender room.
- `tools/motionkit.py`: the shared drawing engine of the pack.
- `tools/test_warm_story.py`.
- `examples/plan.good.json`, `plan.bad.json`.

## Limits

- The landscapes are drawn and look like illustrations. Own photos make it a brand film.
- The room needs Blender 5 and a graphics card.

## Related

- `founder-video`: when the person speaks.
- `business-motion-film`: a longer company film.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
