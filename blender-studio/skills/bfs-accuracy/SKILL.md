---
name: bfs-accuracy
description: "One accuracy check for everything in a Blender Studio shot against its reference: picture match, every object's place, size, light and colour with close-up pairs, body pose, framing, cuts, facing, nothing inside or floating, textures, sharpness and noise, black or silent stretches, with one overall score and nearer-or-further since last time. Use when the user asks how accurate it is, to check everything, an accuracy checker, or whether it is the same as the reference."
---

# Blender Studio: accuracy

Run from `<blender-studio>`. Tool: `bfs\accuracy.py`.

## Steps

1. Compare the stills (bfs-reference-match), run the scene check (bfs-scene-check), and keep the body report (bfs-body-pose).
2. `python -m bfs.accuracy check --take <take> --target <target> --compare <compare folder> --real <realcheck report> --layout <layout> --ref <reference> --body <body report> [--video <film>] --out renders\_checks\<new> --label <version>`.
3. **Open `objects.jpg`** (worst object first: theirs beside ours).
4. Fix the lowest area; run again: `since last:` says nearer or further. `python -m bfs.accuracy history`.

Areas are 0 to 100; an area without its input says not measured and does not count. Overall is a weighted mean.

## Limits

The weights and tolerances are starting values, not tuned to the owner's judgement. Facing counts only where the target has notes. A person annotated by their head is judged for light and colour, not size. The score is a guide; the pictures and the owner decide.
