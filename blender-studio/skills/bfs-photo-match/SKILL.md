---
name: bfs-photo-match
description: "Compare a photoreal render with its reference photo and decide the next fix: the same measurements on both (luminance percentiles, ten bands, region colours, edge density, warm and cool split), same-crop side-by-side sheets, what to look at first, the finishing grade with bfs.photopost (tone and colour matched by statistics only, sharpen, bloom, sun glow, vignette, grain), and an honest list of what still differs. Use when the user asks how close is it, compare with the photo, what is still different, does it look real, make it look like the picture, grade it like the photo, colour match, or before calling a photoreal still finished."
---

# Blender Studio: match a render to the photo

Run from `<blender-studio>`. Blender headless only (nothing here needs Blender). Tools: `projects\FRST\scripts\measure_photo_v001.py`, `compare_to_photo_v001.py`, `bfs\photopost.py` (tests `bfs\tests\test_photopost.py`). Part of `bfs-photoreal`.

## Commands

```
python projects/FRST/scripts/measure_photo_v001.py <render .png> <new measure .json>
python projects/FRST/scripts/compare_to_photo_v001.py <render measure .json> [<photo measure .json>]
python -m bfs.photopost stats <picture>
python -m bfs.photopost grade --in <render .png> --reference <photo> --out <new .png under renders or projects>
       [--tone 1.0 --colour 1.0 --saturation 1.0 --sharpen 0 --bloom 0 --bloom-threshold 0.6 --vignette 0
        --sun x,y --sun-glow 0 --sun-core 0 --grain 0 --scale 1.0]
```

`measure_photo` must get both paths or it overwrites the photo's own measure file (skill `bfs-photo-decode`). It resizes everything to 900 x 1600; a 450 x 800 render is upscaled, which is expected (not measured) to lower its edge density: compare full-size renders. The compare defaults to `projects\FRST\reference\FRST_measure_v001.json`. `photopost grade` refuses an `--out` that exists or lies outside `renders\` and `projects\`. The values in brackets are the argparse defaults (the module's header shows example values, not defaults).

## What the compare prints

Percentiles p1 to p99.9 with the ratio render / photo; band luminance per tenth with the ratio; region hex, value and saturation side by side; the sun pixel and blob size; edge density per band; shadow and highlight blue minus red.

Stage D v003 against the photo (`FRST_measure_stageD_v003.json`), the last stage measured as of build v005 (source: the two measure files):

| Measure | Photo | Render | Reading |
|---|---|---|---|
| p5 / p50 / p95 | 0.0079 / 0.111 / 0.820 | 0.0152 / 0.147 / 0.631 | shadows too light, highlights too dull: flat |
| band 0 (top) / band 9 (bottom) | 0.433 / 0.062 | 0.320 / 0.114 | sky too dark, foreground too bright |
| edge density band 0 / band 9 | 0.246 / 0.051 | 0.047 / 0.051 | the crowns have a fifth of the fine detail; the foreground matches |
| haze_valley | #5d5e5f, sat 0.07 | #6f6049, sat 0.35 | photo's haze is neutral grey, ours brown |
| track_near | #473e39, sat 0.25 | #6d583f, sat 0.43 | our mud too light and too saturated |
| shadow / highlight blue minus red | -0.027 / +0.037 | -0.089 / -0.076 | ours too yellow everywhere |

## Same-crop sheets

Put the same pixel box of the photo and the render side by side at the same size, one sheet per subject: `renders\_checks\FRST_ground_compare_v001..v004.png`, `FRST_machine_compare_v001..v002.png`, `FRST_worker_compare_v001.png`, `FRST_full_compare_v001.png`. As of 2026-12-04 14:10 no script that made these is in the repo (how they were made is unverified); later sheets (`FRST_full_compare_v002..v003`, `FRST_logs_compare_v001..v003`, `FRST_machine_compare_v003`) exist and are not described here; write one under `projects\<CODE>\scripts\` and give each sheet a new version. `python -m bfs.match compare --target <target.json> --ref <photo> --ours <render> --out <renders\_checks\new folder>` writes side-by-side sheets with an edge overlay and a history; it has not been tried on FRST.

## What to look at first, and how to choose the fix

1. Big shapes and placement in the full sheet: horizon, sun, the subject's size and facing. A wrong camera or placement makes every other fix wasted.
2. Brightness and contrast: percentiles and bands. Scene levers first (exposure, sky strength, haze density), grade last.
3. Colour: the warm and cool split and the region hues. Sky and haze colour in the scene, then `--colour`.
4. Detail by area: edge density per band against the crops. A band far below the photo needs geometry (twigs, leaves), not sharpening.
5. Fix the one gap that the numbers and the eye agree on, rebuild as a new version, measure again. Keep every measure file.

## The grade (`bfs.photopost`)

In linear light, in this order: tone (one monotone curve in log light moving the render's 11 luminance percentiles onto the photo's), colour (the average colour of each of 8 tone bands matched to the photo's, gains clipped to 0.4..2.5), sharpen (unsharp mask on luminance), saturation, bloom (glow above a threshold at three blur radii, scaled by `--scale`), sun glow and core disc at `--sun`, vignette, grain (seeded, strongest in mid tones). `--tone 0` or `--colour 0` turns a match off. The photo only supplies numbers; no pixel of it goes into the picture. The flags behind `renders\_checks\FRST_stageE_v003_graded_v001.png` were not recorded (unverified).

## Lessons

- Numbers find the band, crops find the cause: the edge-density gap pointed at the crowns; the crops showed straight parallel trunks, chip-like leaves, a visible tread patch edge and dark logs (`FRST_full_compare_v001.png`, `FRST_ground_compare_v004.png`).
- The sun centroid in the compare is unreliable on renders (stage D (201, 566) against (253, 437)); use the sky calibration instead (skill `bfs-photo-light`).
- A grade can match the histogram of a wrong scene: after the grade the graded stage E still shows a blown sky and the same geometry gaps by eye. Grade only after the scene is close.

## Limits: what still differs (FRST stage E, by eye on the sheets up to `FRST_full_compare_v001`)

- Trees: straight, near-parallel poles with sparse fine twigs; the photo's crowns are a dense twig mesh.
- Ground: leaves read as flat chips of similar size; the tread imprint sits on a lighter rectangle with a hard edge; mud too light and saturated (stage D numbers).
- Logs and trunks: dark, little visible moss; the photo's logs are pale with bright moss.
- Machine and worker: simplified boxes; the worker is half hidden; the machine's tracks read weaker than in the photo.
- Light: the sky is warm and the sun area blown; the photo's sky is blue with a small sun.
- As of build v005 measured only up to stage D v003; stage E and its grade were not measured (later measure files are not read here). The region boxes are FRST-specific. A procedural scene is not the photograph: these numbers say "nearer" or "further", never "the same".


## Round 2 lessons (2026-12-04, FRST v006 to v024)

The owner's notes on v006 (logs in the wrong direction, brush not a pile, ground, machine texture, less detail) were fixed by looking at crops of the photo and the render side by side, then measuring with the new tools. What changed the result:

- **Score the raw render first, then the graded one** (`bfs.matchscore`). The grade matches the tone curve to the photo, so it can hide a raw render that is 0.4x too dark in the trees and push the near ground to 2x. Raise sky strength (2.4) and haze (0.003) until the RAW bands are within about 0.7 to 1.3 of the photo's, then grade lightly.
- **Name regions** (`FRST_regions_v001.json`). Global numbers read 81; the same render with the machine, logs, slopes and track boxes read 64 and named the real faults (right slope too dark, far track in the pile's shadow).
- **Use `bfs.diffmap`** to see which tiles differ and how. It showed the right canopy darkening the sky and the dense brush pile shading the track, neither of which a global knob could fix.
- **Sparse beats dense.** A 1000-stick heap was opaque and shaded the lit track behind it; 520 sticks of 0.7 to 2.8 m read as the photo's tangle. Clearing trees on the right near the track let the sun reach the ground like the photo.
- **Edge density (fine detail) of a photo includes phone sharpening.** `bfs.photopost grade --clarity 0.5 --micro 0.4` (local contrast plus a fine sharpen) raised the match by about 5 points; a narrower pixel filter or turning the denoiser off changed edge density by under 10 percent, so they are not the lever. Thicken twigs instead (`twig_boost`, `twig_min` in `plant_trees`) so one-pixel twigs show.
- **Grade settings are part of the look.** Colour 1.0 and saturation 0.85 scored best globally but turned the ground grey; check the track_near region before accepting.
- **Lint the scripts** (`bfs.shaderlint`). A colour ramp stop past 1.0 silently collapses (the moss on the logs never showed); use a Map Range for values above 1.
- **A heap and a log are numbers first** (`bfs.heapgen`, tested); the Blender code only builds meshes from them.

Honest state at v024: match score about 69 with regions (80 on global checks). Still off: the logs read as smooth pipes without bark relief or broken ends; trees are denser and darker on the right than the photo's; bottom-right ground has too many bright leaf chips; people are mannequins; no real photo textures (Poly Haven would need the owner's yes).
