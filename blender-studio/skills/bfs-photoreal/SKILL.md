---
name: bfs-photoreal
description: "The master workflow for turning one reference photo into a photoreal Blender scene (a still, a model set or the first frame of an animation): decode the photo, fit the camera and the sun, block out and time an early render, add detail in order of picture area, compare with numbers and same-crop sheets, grade, and prove what still differs. Use when the user says make this photo as a 3D scene, photoreal, hyper realistic, realistic like the picture, copy this image one to one, rebuild this place, or match this forest, machine or lighting, and before starting any scene that is judged against a real photograph."
---

# Blender Studio: photo to photoreal scene (the whole method)

Run from `<blender-studio>`. Blender headless only. First worked example: project FRST (a backlit forest ravine with a mini excavator), scripts in `projects\FRST\scripts\`, renders in `renders\_checks\FRST_*`.

This skill is the order of work. The details live in five skills: `bfs-photo-decode` (measure the photo, camera, sun, placing), `bfs-photo-light` (sky, haze, exposure), `bfs-nature-scene` (terrain, trees, scatter, ground cover), `bfs-hard-surface-machine` (machines and figures from numbers), `bfs-photo-match` (numbers, sheets, grade, limits).

## The order (do not reorder)

1. **Decode.** Measure the photo into JSON (sun pixel, luminance percentiles, ten bands, region colours, edge density per band). Write down the assumed lens. Skill `bfs-photo-decode`.
2. **Lock camera and sun first.** `bfs.sunfit.CameraModel` with the assumed field of view, a pitch, a height (FRST: 1.55 m, pitch 2.0, fov_v 67). Sun azimuth and elevation come from the sun pixel (`sunfit.sun_angles`). Prove the sky puts its sun there with a calibration render before building anything else (skill `bfs-photo-light`).
3. **Blockout and time it.** Terrain, plain trunks, a box for each object and a cylinder for each person, placed by pixel; sky, haze, camera. Render small (450 x 800) and read the render seconds. FRST: `projects\FRST\scripts\build_frst_blockout_v001.py`.
4. **Detail by picture area, largest first.** FRST went: ground and trees with bark (stage A), leaves, twigs and far trees (B), logs, brush pile, fallen trunk (C), the real machine and worker in place of the box and cylinder (D), then 120000 leaves instead of 42000 (E, `build_frst_v005.py`). Each stage is a new build script version and a new .blend and .png.
5. **Compare after every stage.** Measure the render with the same script as the photo, run the compare, look at a same-crop sheet. Fix the biggest gap the eye and the numbers agree on (skill `bfs-photo-match`).
6. **Grade last.** `python -m bfs.photopost grade` matches tone and colour by statistics only. A grade does not fix a wrong scene.
7. **Proof.** Look at the final picture next to the photo, write down every difference that stays, and run the studio gates (below).

## Commands

```
python -m bfs blender run projects/FRST/scripts/build_frst_blockout_v001.py -- --out <new .blend> --png <new .png> [--w 450 --h 800 --samples 64 --haze 0.006 --pitch 2.0 --fov 67]
python -m bfs blender run projects/FRST/scripts/build_frst_v005.py -- --out <new .blend> --png <new .png> [--w 450 --h 800 --samples 128]
python projects/FRST/scripts/measure_photo_v001.py <picture> <new measure .json>
python projects/FRST/scripts/compare_to_photo_v001.py <render measure .json> [<photo measure .json>]
python -m bfs.photopost grade --in <render .png> --reference <photo> --out <new .png>
```

Outputs are always NEW files; the FRST build scripts refuse a path that exists. Give paths absolute or repo-relative: the build scripts join a relative path to the repo, but Blender itself resolves a relative path against its own working folder. The first blockout and calibration runs did exactly that and wrote to `C:\renders\_checks\...` and `C:\projects\FRST\...` (see their logs in `projects\_logs\blender\20261204-1324*` and `-1322*`).

Every option of the build scripts takes a value (`--trees 0`, not `--trees`); unknown option names are accepted silently, so spell them as in the `opt` dict at the top of the script.

## Numbers that matter

| Number | Value | Where it came from |
|---|---|---|
| Blockout render, 450 x 800, 96 samples | 1.3 to 1.8 s render, about 9 s whole run | `FRST_BLOCKOUT` lines in the blender logs |
| First blockout run | 1 min 34 s whole run | log `20261204-132459-942430_build_frst_blockout_v001.log` |
| Stage A, 450 x 800, 128 samples | 2.0 s render, 5.5 s whole run | `FRST_BUILD` log lines |
| Stages B to E, 900 x 1600, 160 samples | 7.8 to 8.5 s render, 18.5 to 20.7 s whole run | `FRST_BUILD` log lines and log timestamps |
| Final scene counts | 451 near trees, 917 far trees, 120000 leaves, 2500 twigs, 8550 brush segments | `FRST_BUILD` of stage E v003 |
| Device | OPTIX | `FRST_BUILD` |
| Exposure | -3.6 | exposure probe log, skill `bfs-photo-light` |

`seconds` in `FRST_BUILD` is the render only; the whole run is the log timestamp of the saved picture.

## Gates before "finished"

- Look at the render next to the photo (CLAUDE.md: look before saying it works).
- `python -m bfs.realcheck` and the standards gate `python -m bfs.standard check` (skill `bfs-standards`). As of 2026-12-04 14:10 no realcheck or standards log for FRST was found under `projects\_logs` (a `verify_scene_v001` run exists and was not read): treat both as not run.
- The repo rule says people are library characters (`python -m bfs.avatar`). The FRST worker and operator are boxes and cylinders (`frst_machine.py`): a known break of that rule, to fix before calling a FRST picture finished.

## Lessons

- Camera and sun first paid off: the calibration renders put the sky's sun within 0.3 degrees of the asked angles, so later gaps could not be blamed on the sun (`projects\FRST\scenes\calib\calibration.json`).
- Render early and small: a blockout at 450 x 800 renders in under 2 s on OPTIX, so a placement or exposure question costs seconds.
- A slow first run is a code problem, not a scene problem: the first blockout took 94 s, the next runs about 9 s. The noise lattice in `bfs\terrainfield.py` is now built once per seed (`functools.lru_cache`); the builder reported the uncached lattice as about 20 times slower (that factor is unverified; the logs only show 94 s against 9 s).
- Look at the crops, not only the full frame: the full-frame compare hid that the tread patch shows as a lighter rectangle with a hard edge and that the leaves read as chips (`renders\_checks\FRST_ground_compare_v004.png`).
- Defaults drift: the header of `build_frst_v005.py` still says `--exposure -1.0 --haze 0.006`; the code uses -3.6 and 0.0035. Trust the `opt` dict.

## Limits

- One worked example only (FRST). The method is general; the numbers are FRST's.
- These skills describe build v005 (stage E, the last build with logs read here). Builds v006 to v010 appeared on 2026-12-04 while they were written (saplings, pebbles, grass tufts, wood chips and sprouts from `frst_detail.py`, lower haze, a forked leader in `treegen`, other log and machine settings); they are not described or checked here.
- The lens is assumed, never measured (skill `bfs-photo-decode`).
- As of build v005 the last measure file was stage D v003 (stage E and its grade were not measured). Later files (`FRST_measure_stageH_v002_graded.json`, `FRST_measure_final_v001.json`) came after and are not read here.
- No route in `skills\bfs-master\references\routes.json` names these skills or `bfs.photopost` yet; the bfs-master coverage test fails for `bfs\photopost.py` until a route names it.
- A procedural scene is not the photograph. See `bfs-photo-match` for the list of what still differs.


## Round 2 additions (2026-12-04)

New tools in this chain: `bfs.matchscore` and `bfs.diffmap` (score and see where the render differs), `bfs.autotune` (a render, measure, adjust loop for global knobs: it moved a score about one point in 12 renders, because the remaining gaps were structure), `bfs.shaderlint` (silent shader-script mistakes), `bfs.heapgen` (brush heaps). `bfs.photopost grade` gained `--clarity` and `--micro`. Order of work: build, render RAW, score raw and graded with the named regions, read `diffmap`, change one thing in the scene, repeat; tune global knobs last with `autotune`. See Photo-Match for the lessons.
