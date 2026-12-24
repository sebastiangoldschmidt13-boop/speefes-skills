---
name: bfs-photo-fit
description: "Read a reference photo with numbers before building from it: fit the camera (vertical field of view, pitch, height) from objects of known size with bfs.photofit, read heights, ground distances and metres per pixel, plan which details must be geometry and which can be texture, turn a direction in the photo into a Blender z rotation, place things at a pixel, and measure how far a built scene lands from the photo in pixels. Use when the user asks which camera or lens took this photo, how big is this, how far away is it, which way does it face, is the machine or person the right size, how much detail is needed, where exactly does this stand, or how close is the build to the photo in pixels."
---

# Blender Studio: reading a photo with numbers

Run from `<blender-studio>`. Blender headless only. Code: `bfs\photofit.py` (pure numpy, tests `bfs\tests\test_photofit.py`), built on `bfs\sunfit.py` (camera rays, `pixel_of`, `ground_point`). Part of `bfs-photoreal`. The camera model, the sun pixel and terrain placement are in `bfs-photo-decode`; sizes and facing of the machine in `bfs-hard-surface-machine`. Pixels: (0, 0) top left, x right, y down. World: x right, y forward, z up.

## Commands

```
python -m bfs.photofit fit   --obs <observations.json> [--size 900,1600]
python -m bfs.photofit check --obs <observations.json> --cam fov,pitch,height
python -m bfs.photofit plan  --cam fov,pitch,height --features "leaf=0.06@4,twig=0.01@8" [--size 900,1600]
```

Observations (schema `bs.photofit.v1`): `size`, `objects` (each `name`, `foot` and `head` pixels, `height_m`), optional `horizon_y` and `known_distances` (`a`, `b` pixels, `metres`). The file's `size` wins over `--size`. `fit` exits 0 when constrained, **1 when weak**, 2 on an error. `check` prints the height each object would have under a camera you give.

## The camera fit and why two objects are weak

`fit_camera` runs Levenberg-Marquardt over three unknowns (vertical fov, pitch, camera height). Each object of known height gives one equation, a horizon row one, a known ground distance one. Weak priors fill the rest: fov 65 +- 15 degrees, height 1.6 +- 0.6 m, weight 0.05. The result is flagged `weak` when there are fewer than three objects or their distances differ by less than a factor 1.8; the note then says the lens is mostly the prior. With two objects and three unknowns almost any pair of heights can be fitted, so small height errors prove little.

FRST (`projects\FRST\reference\FRST_observations_v001.json`: cab foot (773, 953), head (745, 750), 2.55 m; worker foot (652, 862), head (652, 802), 1.8 m), command output:

| Quantity | Fit (weak) | FRST build (`build_frst_v011.py`) |
|---|---|---|
| Vertical fov | 65.03 (horizontal 39.45) | 67 (assumed) |
| Pitch | -0.1 | 2.0 |
| Camera height | 1.933 m | 1.55 m above the ground at the origin |
| Cab height / distance | 2.53 m (-0.8 %), 16.1 m | `WINDOWS` says 17 m |
| Worker height / distance | 1.806 m (+0.3 %), 38.3 m | `WINDOWS` says 45 m |

Read this as: the two sizes are consistent with a camera like the build's, the lens is not measured (65.03 is the prior), and the distances disagree with the build's guesses by 1 and 7 m. Unresolved. To pin the lens add a third object at a clearly different depth, a horizon row, or a known ground distance (none is in the FRST file).

## Heights, distances, scale and the detail plan

- `height_from_pixels(cam, foot_px, head_px, ground_z=0)`: height of an upright thing whose foot stands on the plane z = ground_z; None when the foot pixel looks at or above the horizon.
- `distance_of(cam, foot_px)`, `distance_between(cam, px_a, px_b)`: ground distances on that plane.
- `metres_per_pixel(cam, d) = d / focal_px`; `feature_pixels(cam, size, d) = size * focal_px / d`.
- `detail_plan`: 3 px or more across is geometry, 1 to 3 px a bump or colour texture, under 1 px only the average colour.

FRST camera (67, 2.0, 1.555), command output: a 6 cm leaf at 4 m is 18.13 px (geometry); a 1 cm twig at 8 m is 1.51 px (bump or texture). Focal length about 1209 px, so one pixel covers about 8 mm at 10 m (from that output).

## Direction: bearing, Blender yaw, face widths

- `bearing_of(cam, foot_px)`: degrees to the right of straight ahead (+y).
- `facing_yaw_to_blender(bearing, away=True)`: `-bearing` to face away along the line of sight, `180 - bearing` to face the camera. **Positive Blender yaw turns LEFT**; `sunfit` yaw turns right.
- `yaw_from_faces(rear_px, side_px, width_m, depth_m)`: angle between the line of sight and a box's rear normal from the pixel widths of its rear and side faces (weak perspective). The box's turn against +y is that angle minus its bearing. Use it for far objects only.

## Placing by pixel and checking a build

On the real (sloped) terrain do not use the flat-plane functions; FRST places things with `tf.ray_hit(model.position, sunfit.camera_rays(model, [px])[0])` (machine rear at (765, 953), worker feet at (652, 862), `build_frst_v011.py`). After a build, `reprojection_errors(cam, [{"name", "world": [x, y, z], "pixel": [x, y]}])` gives each landmark's error in pixels, the mean and the worst; a point behind the camera is `inf` and left out of the mean.

## What was exercised on FRST

| Function | FRST | Tests |
|---|---|---|
| `fit` on the observations | yes (output above) | true camera recovered from four depths within 5 % fov, 0.8 deg pitch, 0.12 m height |
| `plan` | yes, FRST camera (output above) | geometry, texture, average cases |
| heights, distances | inside `fit` only | round trips to 6 places |
| `bearing_of`, `facing_yaw_to_blender`, `yaw_from_faces` | no; no FRST script imports photofit | yes |
| `reprojection_errors` | no; `verify_scene_v001.py` only re-renders a scene | yes |

The build's `machine_yaw` -14.6 equals `-bearing` for the test's bearing 14.6 (atan2(3.7, 14.2)), but how the build value was chosen is not recorded (unverified).

## Lessons

- Two objects cannot pin a lens: three unknowns, two equations. The weak flag and exit code 1 say so; report it.
- `yaw_from_faces` reads low when the box is close: the test box at 30 m reads more than 0.5 degrees low (the docstring says "a few degrees" closer than about ten times its depth). The FRST machine at about 16 m is in that zone.
- The angle from face widths is to the line of sight, not to the camera axis: subtract the bearing.
- Never copy a yaw between `sunfit` (right positive) and Blender (left positive) without the sign change.

## Limits

- The fit assumes flat ground under every object; the FRST track climbs, so heights and distances there are approximate.
- Lens distortion, a tilted horizon (roll) and camera yaw are not modelled.
- Foot and head pixels are read by hand; a pixel of noise is tested (fov within 12 %), larger errors are not.
- No reprojection error of any FRST build against the photo exists yet.
