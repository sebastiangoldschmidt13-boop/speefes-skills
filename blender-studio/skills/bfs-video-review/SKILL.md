---
name: bfs-video-review
description: "Review a rendered Blender Studio video for anything that makes it look broken or cheap: render bugs (black frames, fireflies, grain, banding, missing textures), glitches (one-frame pops, flicker, repeated frames), camera bugs (jumps, shake, jump cuts, focus, blockers, head cut off), encode and sound faults, and the look against a reference. Use when the user asks to review a video or render, says it glitches, looks buggy or not high end, and always before sending a finished video."
---

# Blender Studio: video review

Run from `<blender-studio>`. Tool: `bfs\review.py`, Blender `bfs\blender\review_camera.py`.

## Steps

1. Render and assemble the take.
2. Review it with everything it can use:

   `python -m bfs.review film --video <mp4> --take <take> --frames <rendered frames folder> --reference <video> --out renders\_checks\<new>`

3. **Open `findings.jpg` and `strip.jpg`.** A finding is a place to look, not a verdict. Look at the frame before fixing or dismissing it.
4. Fix in new versions (never overwrite), render, review again. Say which findings stay and why.
5. Look through the frames yourself at full size too: what the tool cannot see (below) is yours.

| Severity | Meaning |
|---|---|
| bug | broken: fix before anyone sees it |
| quality | looks less high-end: fix, or say why not |
| note | check by eye |

## What it looks for

| Area | Checks |
|---|---|
| render | black frames, magenta (missing texture), burnt white, crushed black, fireflies, grain, banding, frames suddenly softer, missing frames |
| time | one-frame pops, a part of the picture flashing, flicker, repeated frames, jumps nobody planned, still shots |
| camera | speed jerks, shake, lens or aperture jumps, jump cuts, **a jump where the reference's camera does not cut**, head out of or cut by the picture, face out of focus, something covering the face or close to the lens, camera nearly inside a thing |
| encode, sound | size, frame rate, frame count, pixel format, bit rate, frames out of order against the render, no or mono sound, length, loudness, clipping, silent gaps |
| look | sharpness, grain, contrast, colour strength, pure black, burnt white and movement against the reference |

## Camera jumps at "cuts"

A lightning flash looks like a cut to a cut detector. `bfs.match read` now marks such a boundary `camera_cut: false`. Carry the reference's one camera move through them instead of solving each shot on its own:

`python -m bfs.match follow --target <target> --ref <video> --take <take> --report <build report> --shots 1,2,3,4 --out <new take>`

## Sound

`python -m bfs.take assemble` brings the part of the sound the film uses to -14 LUFS with a limiter.

## Limits

The limits are starting values, set on made-up clips and one real film. It does not judge taste, acting or story, aliasing, edge shimmer or motion blur strength, and it hears nothing but level and gaps. It misses ugly but steady geometry: pointed corners where block limbs bend, stretched joint fillers, an awkward pose. Without `--take` it counts every clean jump as a cut and checks no camera.
