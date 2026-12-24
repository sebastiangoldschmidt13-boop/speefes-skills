---
name: bfs-reference-match
description: "Make a Blender Studio picture or film as near to a reference video or image as it can get, and keep checking: measures the reference shot by shot (light, colour, layout, detail, lamps, camera motion, cuts, sound), solves cameras so the head lands where the reference's head is, scores every pass against it with side-by-side and edge-overlay sheets, names what to change worst first, and says nearer or further than last time. Use when the user says make it like this video or picture, one to one, the same as the reference, the same scenery, analyse this video or image, compare ours with it, or after any change to work that has a reference."
---

# Blender Studio: match a reference

Run from `<blender-studio>`. Tool: `bfs\match.py`. Shot lists and head boxes: `data\references\<name>\`. Targets and history: `projects\_match\`.

## The one rule

**After every change, compare again and look at the pictures.** A pass that was not compared is not finished.

## Steps

1. Watch the whole reference first (skill `video-deep-watch`), then check its shot list: look at five frames of every shot. Quick cuts are often missed (the first clip had 8 of 38 missed). Write the corrected list to `data\references\<name>\cuts.json` (`bfs.shot-list.v1`).
2. Measure: `python -m bfs.match read <video|picture> --shots <cuts.json> --out projects\_match\<name>_v001.json --sheet renders\_checks\<name>_read\grid.jpg`.
3. Read the grid sheet and write head boxes (start and end of each shot, `x0,y0,x1,y1`, y down) with place, what it shows and what ours shows, in `boxes.json` (`bfs.match-boxes.v1`). Read again with `--boxes` (a new target version); look at the drawn boxes.
   `read` also checks every boundary: where the view stays the same (a lightning flash, a light change) the shot gets `camera_cut: false`. The camera does not cut there, so ours must not either.
4. Camera: where several shots share one camera shot, carry the reference's move through them: `python -m bfs.match follow --target <t> --ref <video> --take <take> --report <build report> --shots 1,2,3,4 --out <new take>` (solving each on its own makes the camera jump). For a real single shot: `python -m bfs.match solve --target <t> --shot 3 --report <build report> --view <yaw>,<pitch> --lens 50` gives camera keys that draw our head in the reference's box.
5. Before any render: `python -m bfs.match framing --target <t> --take <take> --report <report>` scores framing, cuts and length from numbers.
6. Render only the needed stills: `python -m bfs.match frames --target <t> --take <take> --per-shot 1` (`3` where the light changes inside a shot, such as lightning: a still answers only its own moment), then `python -m bfs.take render --take <take> --preset preview --frames <list>`.
7. Compare: `python -m bfs.match compare --target <t> --ref <reference file> --ours <frames folder|video|picture> --take <take> --report <report> --grade <grade> --out renders\_checks\<new> --label <version>`.
8. **Open `sheet.jpg` and the worst `shot_NN.jpg`.** Left the reference, middle ours, right the edges (red theirs, green ours, yellow together).
9. Fix the top items in a new version. Compare again: `since last:` must say nearer; if a shot went further, undo that change or fix it. Repeat until `near`, or say what is still apart.
10. `python -m bfs.match history --target <t>` shows the whole run.
11. Lightning: `python -m bfs.match flashes <reference> --to <s>` gives flash times and a frame-by-frame strength curve; key the flash lamps and sky with it.
12. Everything at once, object by object: skill bfs-accuracy.
13. Before sending a video: skill bfs-video-review (it catches a camera that jumps where the reference's does not).

## Reading the scores (0 to 100)

| Score | Meaning |
|---|---|
| subject | our head's place and size against the reference's head box |
| layout | where light and dark sit |
| tone | brightness, contrast, blacks and highlights |
| colour | the colour mix and the warm/cool cast |
| detail | where the edges are and how soft the surroundings are |
| motion, timing, sound | films only: camera drift and zoom, cut times, loudness over time |

85 and up reads as near, 70 as close. A shot not rendered counts against the whole. The numbers are starting values, not tuned on the owner's judgement: **the pictures decide**, and the owner decides over both.

## What is matched and what is not

- Match: framing, shot sizes, timing, camera moves, light direction and colour, depth of field, mood, the place's layout, sound shape.
- Never put into our work: the reference's footage, audio, characters, costumes with their numbers or symbols, logos, written text. Make our own versions that sit in the same place with the same light.
- A `CHECK:` line about a near copy means: look whether reference material is in our frame.

## Limits

Head boxes are read by eye (about 0.02 to 0.05). Only one actor's head is scored. Layout and edge scores cannot tell a wrong object in the right place from the right one. Fast effect shots (sparks, lightning) score loosely. Motion reading needs texture in the picture.
