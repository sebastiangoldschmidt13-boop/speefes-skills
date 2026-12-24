---
name: block-trailer-animation
description: "Make an original Blender animation in a soft-lit block world: own cast with moving eyes and late arms, creatures, god rays, glowing crystals, shallow focus, trailer camera moves, block title, sound, 9:16 up to native 4K. Use for a Minecraft-style animation, block trailer, cinematic block short or a small story with own characters."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: music
  pack: reel-style-pack
  updated: 2026-12-22
---

# Block trailer animation

One plan file becomes a finished film. World, cast, creatures, names and score are the pack's own, made in code. Light, colour, rhythm and camera follow values measured in 130 trailer shots.

**Category:** music. **Command:** `/block-trailer-animation`.

## When to use

- The owner wants a cinematic block animation, a trailer look or a small story with figures.
- The owner says Blender Minecraft animation or block short.
- Not for the owner's real game world: that is `block-world-song-film`. Not for cutting game clips: that is `game-beat-edit`.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Ideas, check, preview, film | `tools/trailer.py` | always |
| Cuts on the hits of a song | `song_map.py` in `game-beat-edit/tools`, then `--song song.json` | the owner brings a song file |
| 3D pictures | Blender 5 in the background, free | always |
| Find the song's name or link | Spotify MCP `search` | read only, gives no audio file |
| Look at the finished film | skills `video-qc-check`, `pacing-check` | before hand-over |
| Trend and outlier research | vidIQ MCP, Contendeo MCP | **ask first**: credits |

## Steps

1. Write an own story in three lines: hook, turn, ending. Own names, own figures. A request for a known game character, scene or trailer copy: say up front that this makes an original, and offer one.
2. `python tools/trailer.py ideas` lists camera presets, places, acting, moods and story shapes.
3. Copy `examples/plan.good.json` and change it. Fields: `references/plan-format.md`. Look: `references/style.md`.
4. `python tools/trailer.py check plan.json`. Repair each `fix`, decide on each `note`.
5. `python tools/trailer.py make plan.json OUT` and look at `OUT/preview.jpg`: face lit, subject clear, second figure not cut. Repeat until it is right. OUT is a work folder outside the skills and your notes.
6. `python tools/trailer.py make plan.json OUT --go --scale 50 --samples 24` for motion and sound.
7. `python tools/trailer.py make plan.json OUT --go --size 4k` for the final. It takes the shared 4K lock and gives it back. A stopped render goes on where it was.
8. Look at one bright, one dark and one fast picture at 100 %. Then hand over `final.mp4`, `share.mp4` (1080 wide, under 28 MB) and `description.txt`.

## What makes it look like a trailer

| Part | Value |
|---|---|
| First second | something changes: a light dies, eyes open |
| Shot length | about 2 s, one clear action each |
| Light | subject lit, surroundings nearly black, warm lamp against blue air |
| Face | eyes jump first, the head follows, blink on the turn |
| Body | short move the other way, then the pose; forearms and ears arrive late |
| Camera | one move per shot, slow drift, one fast or rising move in the film |
| Focus | on the face; the background is soft |
| End | the last picture is the first one again, so the film loops |

## Phone check

A face that looks right on a big screen is often too dark on a phone. Raise `light.key` until the eyes and the mouth read at thumbnail size. The cave may stay dark.

## Files

- `tools/trailer.py`: ideas, check, make.
- `tools/trailer_motion.py`: acting, creatures, camera. Plain numbers, no Blender.
- `tools/trailer_scene.py`: places, cast, light, render. Runs inside Blender.
- `tools/test_trailer.py`.
- `references/style.md`: measured values and what is only a house value.
- `references/plan-format.md`: every field.
- `examples/plan.good.json`: the demo film Glimwake. `plan.bad.json`: typical mistakes.

## Limits

- Three places, three outfits, two creatures. More need code in `trailer_scene.py`.
- No game textures and no game mobs. An own skin file gives its main colours only.
- The mouth does not follow speech, and hands have no fingers.
- 4K needs much shadow memory. In 4K the first demo ran out of it (Blender logs `Shadow buffer full` and goes on), and the light flickered in two shots. The scene now uses the largest shadow pool (2048). The tool reads Blender's log, makes a shot again with half the shadow detail when shadows do not fit, and stops if that does not help. Compare a 4K film with a half-size render once before you post it.
- 4K takes about 5 to 7 seconds a picture on an RTX 5080 laptop, so about 45 minutes for 15 seconds. EEVEE is the default; `--engine cycles` has better bounce light and was about 7 times slower at 1080x1920.
- Sound was checked by numbers. Listen once before you publish.

## Related

- `block-world-song-film`: the owner's real world with own figures.
- `game-beat-edit`: cuts, block words, song map.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
