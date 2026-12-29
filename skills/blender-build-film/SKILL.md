---
name: blender-build-film
description: "Timelapse montage from any 3D model or scene: starts in the empty Blender viewport with one cube, builds the thing from thousands of flying stones with real physics, a wave of light turns it photoreal, birds, drone, balloon and lanterns move, the camera flies through, all runs back into the cube and loops. Every sound synced, no song. 9:16. Use for a Blender timelapse, build video, assembly, reveal or showcase of a .blend, .glb, .fbx, .obj or the open Blender scene."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: product
  pack: reel-style-pack
  updated: 2026-12-23
---

# Blender build film

From the grey file with one cube to the finished, photoreal place in one unbroken take. The tool cuts the model into stones, plans flights, debris and camera, renders in Blender in the background and puts every sound, made in code, on the picture where the thing happens. No song, no pointer, no menus, no flat text: every letter is a real object in the scene.

**Category:** product. **Command:** `/blender-build-film`.

## When to use

- The owner gives a model, a building or a scene and wants a video of it being built and shown.
- The owner says build video, montage, assembly, timelapse, showcase, drone flight, satisfying.
- Not for a plain turntable or product shot: that is `product-video`. Not for making the model itself: that is `blender-pro-workflow`.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Plan, map, check, preview, film | `tools/montage.py` (Blender 5 in the background, free) | always |
| Copy of the scene that is open in Blender | Blender MCP, `execute_blender_code`: `bpy.ops.wm.save_as_mainfile(filepath=COPY, copy=True)` | the owner says "this scene". Then work with the copy |
| Sound of the film | skill `sound` (its `scripts/dsp.py`, in `~/.claude/skills/sound`; not part of this pack) with `tools/montage_sound.py` | always: without it no montage can be made, `make` says so at once |
| Hook line and caption | skill `viral-video-script` | the film is posted |
| Look at the finished film | skill `video-qc-check` | before hand-over |
| Parts one by one with a pointer | `tools/build_film.py`, the older mode, `references/plan-format.md` | only when the owner asks for it |
| Trend and outlier research | vidIQ MCP, Contendeo MCP | **ask first**: credits |

## Steps

1. Whose model is it? A public film needs an own model or a licence that allows it. No maker's name or logo in title or picture.
2. `python tools/montage.py plan MODEL plan.json --title "TWO|LINES"`. A hall, a room or a whole scene: `--kind place`.
3. Read `references/montage.md`. Set `az` so that the good side faces the letters, take out junk with `skip`. Give parts of the thing something to do with `moves` (a wheel turns, a lamp swings), choose the `actors`.
4. A place: `python tools/montage.py map plan.json map.jpg`, then set the free points of `flight` through doors, along the best part, out of an opening.
5. `python tools/montage.py check plan.json`. Every FAIL names what is missing.
6. `python tools/montage.py make plan.json OUT` and look at `sheet.jpg`: thing fills the picture, letters readable, no empty second, nothing cut off, no `TOO CLOSE`. Change the plan, repeat. Look at doubtful seconds in full size with `--at`.
7. Other renders running? Wait for them. `make plan.json OUT --draft` in the background: motion and sound, small. Look at every half second of the flight.
8. `make plan.json OUT --go` in the background for the HD film, `--size 4k` when it is approved. Look at `film-sheet.jpg` and at one bright, one dark and one fast picture in full size.
9. Hand over `final.mp4` and `share.mp4`. Say that you checked the sound by numbers and did not hear it.

## What makes it satisfying

| Part | Value |
|---|---|
| Start | always the empty Blender view: grey, grid, two axes, one selected cube. It shivers, jumps, slams flat like rubber |
| Rhythm | 120 BPM without a song. Every stone lands on a part of the beat, big ones on the beat, faster and faster to the last one |
| Contact | picture and sound on the same frame. Two clicks per stone, one hop, then it sits |
| Physics | all debris is solved by Blender's rigid bodies: falls, bounces, rolls off the roof, is blown away by the wave. The bounces that are heard are the bounces that are seen |
| Words and numbers | solid 3D letters with a fixed place on the ground. They never move with the camera. Each letter comes and leaves by itself: numbers spring out of the ground, the title falls on the beat, everything leaps back into the cube |
| Silence | the last stone, one orange blink, a hush. Then the light |
| Light | a ball of light rolls out and turns grey into real stone, metal, wet ground, grass and sky |
| Life | birds fly up at the wave, a drone brings the last stone, a balloon drifts by, lanterns rise. Parts of the thing turn, lock and swing |
| Camera | one curve without a cut: low in, a dive past the best part, out through an opening, wide. It leans into curves and kicks on heavy hits |
| End | everything flies back into the cube, last picture = first picture |

## Models and scenes

| Input | What the tool does |
|---|---|
| One object or hundreds of parts | cuts all of it along a grid into about `stones` pieces, straight joints, materials and smooth surfaces kept |
| Building or room | `kind` `place`: free points for the camera |
| Scene with ground and far houses | the core is built, the rest comes with the light |
| No floor | gets a round square of worn slabs in a meadow with woods and hills |
| Rig, drivers, modifiers | the state of the file as saved is baked. Use `moves` for parts that shall turn or swing |

The input file is only read. Copies and pictures lie in `~/speefe-work/blender-build-film` (`BUILD_FILM_WORK` changes that).

## Files

- `tools/montage.py`: plan, map, check, make.
- `tools/montage_plan.py`: time, stone flights, drone, list for the sound.
- `tools/montage_3d.py`: runs inside Blender: stones, working look, light wave, sky, letters.
- `tools/montage_real.py`: the photoreal look: sky, sun, worn materials, slabs, grass, woods, hills.
- `tools/montage_actors.py`: birds, drone, balloon, lanterns, turning and swinging parts.
- `tools/montage_physics.py`: rigid-body debris and its bounces.
- `tools/montage_sound.py`: all sounds, no song.
- `tools/test_montage.py`, `tools/test_montage_sound.py`.
- `tools/example_observatory.py`: makes a hollow building to try a flight through a place.
- `references/montage.md`: stages, every field, flight rules.
- `examples/montage-observatory.json`: a place. `examples/montage-car.json`: a car from outside. The models are not included: put the path of your own into `model`, then `montage.py plan MODEL PLAN.json` writes a first plan.
- Older mode with a pointer: `tools/build_film.py`, `build_plan.py`, `build_3d.py`, `build_look.py`, `build_sound.py`, `test_blender_build_film.py`, `references/plan-format.md`, `examples/plan.good.json`, `plan.bad.json`. The montage uses their reading, checking and mixing parts.

## Limits

- The examples name models that are not in the pack. Make the observatory with its tool, or put your own file in `model`.
- A 29 second film at 1080x1920 with 60 pictures a second takes about 70 minutes on an RTX 5080 laptop with two jobs. Look at the draft first: it takes about ten.
- Needs a graphics card that Cycles can use. Grass and woods are made in code: seen from very near they look simple.
- The way through a place is set by hand from the map: the tool keeps the drone off the walls but does not find doors.
- Very dense meshes (over 3 million triangles) were not tried.
- The way over the open Blender scene was not tried: the copy is an ordinary .blend from then on.
- Sound was checked by numbers. Listen once before you publish.

## Related

- `product-video`: one product, calm shots.
- `game-beat-edit`: cuts on a named song.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
