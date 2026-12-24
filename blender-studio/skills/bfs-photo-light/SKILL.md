---
name: bfs-photo-light
description: "Light a photoreal Blender scene to match a reference photo, above all a backlit one: a Nishita sky in Blender 5.2 with the sun disc at the photo's sun pixel (calibrated by test renders), a bounded haze volume box instead of a world volume, Cycles settings that worked (OptiX, adaptive sampling, volume steps), exposure measured with a probe rather than guessed (AgX hides big exposure changes), and the colour cast fixed by bfs.photopost. Use when the user says match the lighting, the sun is in the wrong place, backlit, sun through the trees, haze, mist, fog, god rays, too bright, too dark, washed out, the colours are too warm or too yellow, or photoreal light."
---

# Blender Studio: sky, sun, haze and exposure from a photo

Run from `<blender-studio>`. Blender headless only. Code: `projects\FRST\scripts\frst_lib.py` (`setup_cycles`, `make_sky`, `haze_box`, `make_camera`), `calibrate_sky_v001.py`, `bfs\sunfit.py`, `bfs\photopost.py`. Part of `bfs-photoreal`; sun angles come from `bfs-photo-decode`.

## Sky: Nishita in 5.2

`make_sky(scene, azimuth, elevation, strength=1.0, air=1.0, dust=1.5, ozone=1.0, size_deg=0.545)` builds `ShaderNodeTexSky` with `sky_type = "SINGLE_SCATTERING"`, `sun_disc = True`, `sun_size` 0.545 degrees, `sun_elevation` = elevation and **`sun_rotation` = the azimuth** (degrees to the right of +y, in radians), into a Background node. FRST: azimuth -9.34, elevation 18.48, strength 1.3, air 1.6 (`build_frst_v005.py` defaults).

The density and altitude values are set only `if hasattr(sky, key)`. A probe of `FRST_stageC_v002.blend` read back air 1.6 and sun intensity 1.0, but **no `dust_density` attribute**: the `--dust` option does nothing in 5.2.2. Ozone and altitude were not probed (unverified).

**Calibrate before building.** A tiny render per setting finds where the sky really puts its sun:

```
python -m bfs blender run projects/FRST/scripts/calibrate_sky_v001.py -- <absolute folder>
```

It renders 225 x 400 at 4 samples on the CPU with the Standard view, finds the brightest pixel, turns it back into angles with `sunfit.sun_angles` and writes `calibration.json` into the folder (it rewrites that file; the settings list is in the script). Give an absolute folder: a relative one is not joined to the repo, and the first run wrote its EXRs to `C:\projects\FRST\scenes\calib`.

| Asked (rotation, elevation) | Seen (azimuth, elevation) |
|---|---|
| 10, 20 | 9.86, 20.06 |
| -10, 20 | -10.22, 20.04 |
| -10, 25 | -10.04, 25.14 |
| 15, 28 | 14.92, 28.10 |

So `sun_rotation` equals the azimuth to within 0.25 degrees (`projects\FRST\scenes\calib\calibration.json`). Check the peak value: in the first run a sun outside the frame peaked at about 25 instead of about 1.6 million, and its angles are meaningless (log `20261204-132246...`).

## Haze: a bounded volume box

`haze_box(name, center, size, density, anisotropy=0.65, noise_scale=0.05, noise_amount=0.6, color, fade_y)` is a cube with a Principled Volume: density times a height factor (1 at the bottom of the box to 0.05 at the top) times noise (1 +- 0.6) times, when `fade_y` > 0, a ramp over the first part of the box's length so there is no mist right at the camera. FRST: centre (0, 120, 14), size (260, 280, 45), density 0.0035, colour (0.80, 0.88, 1.0), `fade_y` 0.16. The parameters `floor_z` and `falloff` are accepted but not used.

Why a box and not a world volume: the code's own note is that a bounded box keeps the sky above it blue. That a world volume greys the sky is the builder's account; no render in the repo compares the two (unverified).

## Cycles settings that worked

`setup_cycles(scene, w, h, samples)`: Cycles on the GPU, OPTIX tried first then CUDA (logs report OPTIX); adaptive sampling with threshold 0.02 (probe read `adaptive True`); OptiX denoiser; bounces max 6, diffuse 3, glossy 3, transmission 4, volume 2; `volume_step_rate` 1.0, `volume_max_steps` 256 (set only if present; not read back); view transform AgX. A `HIPEW initialization failed` warning appears in every log and is harmless here. Render times: 1.3 to 2 s at 450 x 800, 7.8 to 8.5 s at 900 x 1600 with 160 samples.

## Exposure: measure it

The FRST scene needed `scene.view_settings.exposure` about **-3.6**. How it was found: open a built .blend headless, render it small at several exposures, measure the mean display value of each, and interpolate to the photo's mean (sRGB mean of the FRST photo about 0.415, from `FRST_measure_v001.json`). The probe on stage C v002 (log `20261204-134119...`):

| Exposure | Mean display | Median | p95 |
|---|---|---|---|
| 0 | 0.805 | 0.814 | 0.992 |
| -2 | 0.605 | 0.603 | 0.907 |
| -4 | 0.371 | 0.319 | 0.761 |
| -6 | 0.186 | 0.136 | 0.515 |

0.415 falls at about -3.6 between -2 and -4. AgX compresses highlights: two stops (a quarter of the light) moved the mean only from 0.805 to 0.605 and p95 from 0.992 to 0.907, so a plain exposure change looks small by eye. The probe scripts lived in a session scratch folder and are not in the repo: write a new one under `projects\<CODE>\scripts\` for the next scene.

## Colour cast and how photopost fixes it

Stage D v003 against the photo (`FRST_measure_stageD_v003.json` against `FRST_measure_v001.json`): the top band is warm grey (sRGB 0.589, 0.559, 0.511) where the photo's sky is blue (0.586, 0.631, 0.679); shadows -0.089 against -0.027 and highlights -0.076 against +0.037 (blue minus red): the whole render is too yellow. `python -m bfs.photopost grade --in <render> --reference <photo> --out <new .png>` matches the colour of each of 8 tone bands to the photo's by statistics (skill `bfs-photo-match`). Fix the scene first where you can (sky, haze colour), then grade.

## Lessons

- `sun_rotation` is the azimuth; prove it once with the calibration renders, then trust the maths.
- A setting guarded by `hasattr` can silently do nothing: read the node back (`dust_density` did not exist).
- Exposure defaults went -1.0 (build v001), -1.4 (v002), then -3.6 (v003 to v010); the stage C v002 file still had -2.3 when probed, so -3.6 came in during v003, after the probe. The early guesses were off by more than two stops.
- The brightest-pixel sun finder does not work on an AgX render with haze: stage D measured (201, 566) against the calibrated (253, 437).

## Limits

- One sun, one sky model, one scene; no clouds, no light through fog shafts beyond what the volume gives.
- The haze values are starting values; haze density was changed again in later builds (`build_frst_v006.py` on use lower values) without a measured reason recorded here.
- The exposure was probed on stage C; later stages added geometry and were not re-probed.
- As of build v005, stage E and its grade were not measured; later measure files exist and are not read here.
