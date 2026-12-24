---
name: bfs-photo-decode
description: "Read a reference photo as a build spec before modelling anything: measure it (luminance percentiles, ten brightness bands, region colours, the sun pixel, edge density per band), choose and state a camera model (one photo does not give the lens), get the sun's azimuth and elevation, put objects on the ground at picture pixels through the terrain, check sizes, and write it all down. Use when the user gives a photo and says make this as a 3D scene, copy this image one to one, photoreal, match the camera or the angle, where does the sun sit, how big is this, or place this object where it is in the picture."
---

# Blender Studio: decode a photo into numbers

Run from `<blender-studio>`. Blender headless only (the measuring and the maths here need no Blender). Tools: `projects\FRST\scripts\measure_photo_v001.py`, `bfs\sunfit.py`, `bfs\terrainfield.py` (tests in `bfs\tests\test_sunfit.py`, `test_terrainfield.py`). Part of `bfs-photoreal`.

## 1. Measure

```
python projects/FRST/scripts/measure_photo_v001.py <picture> <new measure .json>
```

Always pass both arguments. Run bare, it measures the FRST photo and **overwrites** `projects\FRST\reference\FRST_measure_v001.json` (the exists check only runs when you pass the two paths). Any picture is resized to 900 x 1600 first, and the region boxes are hard-coded for the FRST photo: copy the script to a new version for another photo and change `regions`.

What it writes (all in linear light unless it says sRGB):

| Key | Meaning |
|---|---|
| `sun_px`, `sun_blob_px` | centroid and size of the brightest 0.03 % of pixels (99.97th percentile of luminance) |
| `sun_radial_luma` | mean luminance in 20 px rings round the sun, out to 300 px |
| `bands` | ten horizontal tenths, top first: sRGB mean and linear luminance |
| `regions` | named boxes (sky, haze, slopes, track near and far, log, machine, brush): hex, saturation, value, luminance spread |
| `luma_percentiles_lin` | p1, 5, 25, 50, 75, 95, 99, 99.9 |
| `edge_density_by_band` | mean gradient per tenth: how much fine detail (twigs) each part holds |
| `valley_column_local_std` | contrast in 12 rows of the middle 40 % of the width: haze lowers it |
| `shadow_blue_minus_red`, `highlight_blue_minus_red` | colour of the darkest 20 % and brightest 20 % |

FRST photo (900 x 1600, `FRST_measure_v001.json`): sun at (253.5, 437.1), blob 632 px; p50 0.111, p95 0.820; band luminance from the top 0.433, 0.412, 0.377, 0.274, 0.142, 0.080, 0.105, 0.143, 0.113, 0.062; edge density 0.246 in the top band, 0.053 in band 5; shadows -0.027 (warm), highlights +0.037 (cool).

`python -m bfs.match read <photo> --out <projects\...target.json>` also measures a reference (light grid, palette, layout); it wrote `projects\FRST\reference\FRST_target_v001.json`. Its other commands were not used for FRST.

## 2. Camera model: assume the lens and say so

A single photo does not give the lens. `bfs.sunfit.CameraModel(position, yaw, pitch, fov_v, size)` takes the vertical field of view as an input; everything downstream follows from it. FRST used `fov_v=67` (the module's note: a phone's main camera is about 65 to 70 degrees along the long side of a portrait picture), the camera 1.55 m above the ground at the origin, yaw 0, pitch 2.0 (positive looks up). The pitch is the build scripts' default; how it was chosen is not recorded. `sunfit.fit_pitch_to_horizon(fov_v, size, horizon_y)` gives the pitch for a horizon row if one can be read. With fov 67 the focal length is about 1209 px and pitch 2.0 puts the horizon at about row 842 (worked out from that function's formula).

`sunfit.blender_camera(model)` gives sensor fit VERTICAL, lens in mm for a 36 mm sensor height, location and Euler angles; `frst_lib.make_camera` applies them.

**The tread gauge check** (a lens check, not yet carried out): two ray hits along one tread mark give its line; the second mark should land one machine gauge to the side. If the pixel where the photo shows the second mark is far from that point, the field of view or the pitch is wrong. FRST places the second mark at 1.85 m without checking it against the photo (unverified).

## 3. Sun angles

`sunfit.sun_angles(model, sun_px)` returns azimuth (degrees from +y towards +x) and elevation. FRST: azimuth -9.34, elevation 18.48 (every `FRST_BUILD` log line). Feed them to the sky (skill `bfs-photo-light`).

## 4. Place objects by pixel

On a terrain, use the terrain's ray, not a flat plane:

```
hit = tf.ray_hit(model.position, sunfit.camera_rays(model, [(x, y)])[0])    # (3,) world point or None
```

`sunfit.ground_point(model, px, z)` is only for flat ground at height z. FRST anchors (pixels in the 900 x 1600 photo, `build_frst_v005.py`): machine rear (765, 953), worker feet (652, 862), log ends (215, 1018) and (168, 1092), fallen trunk (560, 806) to (832, 716), one tread mark (350, 1330) to (690, 1065). The blockout log gives the ray hits: machine rear (2.8, 10.79, 0.57), worker feet (3.64, 21.81, 1.2), with the default floor slope 0.055.

## 5. Sizes

Height of an upright thing standing on ground level with the camera's feet, independent of the lens: `size = H * dy / h`, where H is the camera height, dy the thing's height in pixels, h the pixels from its foot up to the horizon row. Unreliable when the foot is near the horizon or the ground under it is higher or lower than under the camera (the FRST floor climbs). Not applied to FRST in any file (unverified there). Otherwise check sizes against real dimensions (skill `bfs-hard-surface-machine`).

## What to write down

The measure JSON; the assumed fov, camera height and pitch; the sun pixel and angles (FRST keeps `SUN_PIXEL` and `PHOTO_SIZE` in `frst_lib.py`); every pixel anchor with what it marks; every assumed size. Put them in the build script's constants, not only in a note.

## Numbers (FRST)

| Number | Value | Source |
|---|---|---|
| Vertical field of view | 67 degrees | assumed (the `sunfit` note on phone cameras); not measured |
| Camera height, yaw, pitch | 1.55 m above the ground at the origin, 0, 2.0 | build script defaults; how the pitch was chosen is not recorded |
| Sun pixel | (253.5, 437.1) | `FRST_measure_v001.json`, `SUN_PIXEL` in `frst_lib.py` |
| Sun azimuth, elevation | -9.34, 18.48 degrees | `FRST_BUILD` log lines |
| Focal length | about 1209 px | computed: 800 / tan(33.5 degrees) |
| Horizon row | about 842 | computed from `fit_pitch_to_horizon`'s formula |
| Floor slope | 0.055 default, 0.02 in build v005 | `terrainfield.PARAMS`, `build_frst_v005.py` |

## Lessons

- A ray towards a rising floor lands sooner, not later: with the floor climbing 0.055 per metre a ray dropping 0.1 per metre lands at about 10 m, not 15.5 m (`test_terrainfield.py`). Placing with a flat-ground formula puts things too far away.
- Two yaw conventions: in `sunfit`, positive yaw turns right; in Blender, a positive z rotation turns left. Convert when you hand an angle from one to the other.
- The terrain parameters are module-level: `build_frst_v005.py` sets `tf.PARAMS["slope_long"] = 0.02` in place, against the module's own advice to change a copy, because `frst_lib` calls `tf` without passing parameters. Set it before the first `ray_hit`, or anchors and ground disagree.
- The brightest-pixel centroid finds the sun in a photo, not in a render: stage D v003 measured (201, 566) against the photo's (253, 437) although the sky's sun was calibrated. Prove the sun with the calibration renders.

## Limits

- The lens is assumed (fov 67); nothing in FRST verified it.
- `measure_photo_v001.py` is FRST-specific (size and regions); there is no general `bfs` command for it yet.
- The gauge appears as 1.85 m (imprint offset in the build), 1.8 m (`rut_gauge` in `terrainfield.PARAMS`) and 1.58 m (track centres of the machine model at x = +-0.79): not reconciled.
- Pixel anchors were read by eye from the photo; their error was not measured.
