---
name: pixel-lyric-video
description: "Make a pixel-art lyric or music video: chunky pixels in steps, brush words, impact bursts, one picture idea through the song. Use when the owner wants a lyric video, music video, pixel animation or retro game look for a song."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: music
  pack: reel-style-pack
  updated: 2026-12-22
---

# Pixel lyric video

The look was studied from a public short video. The picture is drawn at 216x384 and enlarged 5 times without smoothing, so every pixel is a clean block.

**Category:** music. **Command:** `/pixel-lyric-video`.

## When to use

- A song needs a lyric video or teaser with drawn pictures.
- The owner says pixel, 8-bit or retro game.
- A short poem, quote or message should become a stepped animation.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Draw, preview, render, mux | `tools/pixel_film.py` with `tools/pixelkit.py` | always |
| Clean pixel sprites | Aseprite or skill `spritecook:spritecook-generate-sprites` | optional; SpriteCook spends credits, **ask first** |
| Find the song's name or link | Spotify MCP `search` | read only, gives no audio file |
| Owner wants to edit it by hand | Canva MCP, Cardboard MCP | **ask first**: uploads the file |

## Steps

1. Get the script and the tempo from `viral-video-script`. One beat = the unit for every pop.
2. Write the word cards. Add `"hits": [[[bar, beat], strength]]` for the impacts (strength 3 small, 5 big, 8 the biggest): the sound tool reads words and hits from this file.
3. Copy `examples/five_chains.py` and change the scenes. `frame(i)` returns a 384x216 picture. Drawing helpers are in `pixelkit.py`.
4. `python ../video-style-studio/tools/make_film.py pixel-lyric-video film.py OUT --cards cards.json` checks the plan and writes `OUT/sheet.jpg`. OUT is a work folder outside the skills and your notes. Fix every FAIL, look at the sheet once, improve, repeat.
5. The same command with `--go`, in the background, renders, adds sound, checks loudness, sync and flashes, and writes `OUT/final.mp4`. The owner's own song: `--sound song.mp3 --start SECOND`. No sound: `--mute`.

## The look, measured

| Part | Value |
|---|---|
| Pixel size | 5x5 at 1080 wide |
| Motion | held for 2 to 3 frames, about 12 steps a second |
| Words | brush capitals, cream fill, dark outline, hard offset shadow, slight tilt, two stacked lines |
| Key word | 1.6 to 2 times bigger, in colour |
| Impact | 4 to 5 stepped frames: ring, shards, dust |
| Cuts | few: 3 in 20 seconds. The scene changes by camera and light instead |
| Palette | night blues with cream, `#020514 #071537 #113c75 #166391 #f4f1e1 #53805f` |

## Moves that fit

Words pop hard on the beat, never fade. The camera falls, rises or is pulled. Something snaps, floats or lights up when a line ends. For a cut, let a pixel burst, a falling object or a change of light carry the eye.

## Colour

Two or three hue families, one accent for one thing. A clear lightness change at each scene change. Text contrast at least 4.5:1. At most 3 flashes a second. More: skill `motion-colour`.

## Test, compare, improve

Never stop at the first render. Up to three rounds before the owner sees it: look at the sheet, fix the two weakest things, run again. With a reference add `--ref REEL.mp4`: it prints the biggest gaps. Then `video-qc-check`, and look at the frames yourself.

## Sound and rights

`--go` writes music and effects for this style, in code, free and local. No song is included or downloaded. The owner brings a licensed file, or adds the song in the app. No real lyrics on screen without permission.

Details on colour, comparing, sound, rights and saving tokens: `../video-style-studio/references/pack-rules.md`. Read it only when a question comes up.

## Files

- `tools/pixelkit.py`: OKLab colour, dither, words, bursts, sprites.
- `tools/pixel_film.py`: check, sheet, render, mux.
- `tools/test_pixel_film.py`: 13 checks.
- `examples/five_chains.py`: a complete 30-second film. `cards.good.json`, `cards.bad.json`.

## Limits

- The lettering uses Segoe Print Bold from Windows. Set `PIXEL_FONT` to use another font.
- Every new story needs its own drawing code. The tool gives parts, not a template you fill in.
- The song swap was tested with a test track, not with a released song.

## Related

- `block-world-song-film`: the same idea with Minecraft blocks in 3D.
- `mixed-media-lyric`: a new material for each line.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
