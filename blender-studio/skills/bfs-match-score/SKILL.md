---
name: bfs-match-score
description: "Measure how close a render is to a reference photo or frame as one score (0-100) plus a ranked list of what to fix, and draw a difference sheet with the worst tiles outlined. Use when a render must match a reference, before saying a scene looks like the photo, or to decide what to change next."
---

# Blender Studio: score a render against a reference, and see where it differs

Run from `<blender-studio>`. Blender headless only.

```
python -m bfs.matchscore REFERENCE RENDER [--regions regions.json] [--json out.json] [--size 450,800]
python -m bfs.diffmap REFERENCE RENDER --out sheet.png [--json tiles.json] [--grid 6,10] [--top 8]
```

`matchscore` brings both pictures to one size and compares: luminance of each tenth from the top, edge density of each tenth (fine detail), luminance percentiles (tone curve), mean colour, saturation, shadow and highlight casts, and named boxes you give it (`--regions`, fractions u0,v0,u1,v1; FRST's are in `projects/FRST/reference/FRST_regions_v001.json`). Each check has a penalty and a hint of which part of a scene moves it. Score = 100 minus the weighted mean penalty.

`diffmap` cuts both pictures into tiles and writes one sheet: reference | render | render with tiles tinted red (too bright) or blue (too dark) and the worst outlined and numbered (green: too little detail, magenta: too much). The printed list says in words what is wrong in each tile.

How to use it:
1. Score the GRADED picture and the RAW render. A grade that matches the tone curve hides a raw render that is wrong: in FRST the raw bands were 0.4x the photo and the grade lifted everything, which pushed the near ground to 2x. Fix the raw render first so the grade only has to nudge.
2. Read the worst checks, change one thing in the scene, render, score again. Keep the change only if the score rose.
3. Add the regions that matter (the machine, the logs, the sky patch). Global numbers can hide a region that is wrong: FRST scored 81 on global checks and 64 once the regions were in.
4. Always look at the sheet. Equal numbers do not make equal pictures.

Limits: statistics of brightness, detail and colour only. It does not see shape, perspective, texture type or whether a log looks like a log. The edge-density check also counts phone sharpening and jpeg grain in a photo, so a clean render stays below it unless the grade adds clarity (`bfs.photopost grade --clarity 0.5 --micro 0.4`). Tuned on one forest photo; the weights are starting values.


## Depth, shadow and glint checks (added 2026-12-04)
`contrast_band_N` (luminance spread of each tenth over its mean: haze lowers it with distance, so a render with too much contrast far away has too little haze or too dark far trees), `ground_dapple` (spread of the lower 40 percent over its mean: the sun-and-shade patching; too much means shadows too harsh or too few gaps, too little means no tree shadows at all) and `ground_glint` (the share of bright specks on the ground: wet gloss, frost, sunlit patches). On FRST v041 they said: ground patching 1.2x too strong, glints only 60 percent of the photo's, mid-distance contrast 1.2 to 1.3x too high.
