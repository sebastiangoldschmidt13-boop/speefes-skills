---
name: bfs-hard-surface-machine
description: "Model a machine or vehicle in headless Blender from numbers: numpy boxes, cylinders and oriented boxes with bevel modifiers, a tracked undercarriage with chevron lugs, a slewing upper structure with hood, counterweight, cab, open door and boom, a painted finish with a dirt mask, our own wordmark on the nameplate, and a simple figure in hi-vis beside it; then set its size and facing against the photo. Use when the user asks for an excavator, digger, tractor, construction or forestry machine, truck, vehicle, hard surface model, a machine like the one in this photo, or says the machine is the wrong size, faces the wrong way or the door looks wrong."
---

# Blender Studio: hard-surface machine from numbers

Run from `<blender-studio>`. Blender headless only. Code: `projects\FRST\scripts\frst_machine.py` (uses `frst_lib.py`); preview `preview_machine_v001.py`; placed in the scene by `build_frst_v005.py`. Part of `bfs-photoreal`.

```
python -m bfs blender run projects/FRST/scripts/preview_machine_v001.py -- --png renders/_checks/<new prefix>
python -m bfs blender run projects/FRST/scripts/build_frst_v005.py -- --out <new .blend> --png <new .png> [--machine_yaw -14 --slew -3 --name <our word>]
```

The preview writes `<prefix>_rear_left.png` and `<prefix>_front_right.png` (900 x 900, 96 samples, exposure -2.0, about 3.3 s for both, log `20261204-134527...`). It has **no exists check**: always give a new prefix. The build refuses existing `--out` and `--png`. Paths absolute or repo-relative.

## Parts kit

| Helper | Makes |
|---|---|
| `box_arrays(dims, loc, rot)` | a box (8 verts, 6 quads), optionally rotated |
| `obox(a, b, w, h)` | a box from point a to point b with a w by h section (boom, arm) |
| `cyl_arrays(a, b, r0, r1, sides, cap)` | a capped cylinder or cone between two points (wheels, rams, hoses) |
| `merge(parts)` | one mesh from several |
| `part(parent, name, arrays, material, collection, bevel, segments)` | the object, parented, with a BEVEL modifier (limit ANGLE) and smooth shading when bevel > 0 |
| `track_arrays(x_center, width=0.40, length=1.75, radius=0.265, z0=0.27, lug_pitch=0.088)` | a rubber track: a 4.5 cm thick band round a stadium loop, and a chevron lug (two bars slanted 0.45 rad) every 8.8 cm |

## The excavator (`build_excavator(collection, location, yaw_deg, slew_deg, name_text)`)

Local axes: x the machine's right, y forward towards the bucket, z up; origin on the ground under the middle of the tracks.

- Undercarriage: tracks at x = +-0.79; idler and sprocket wheels (r 0.225) at y = +-0.875; four bottom rollers (r 0.075); side frames; centre block; a 1.98 m blade at the front.
- Upper structure: an empty `upper` at y 0.1 turned by `slew_deg`; slew ring (r 0.78), deck 1.9 x 2.4, hood across the whole width (bevel 6 cm, 3 segments), counterweight (bevel 10 cm, 4 segments), bumper, tail lights, nameplate (0.82 x 0.2 m), louvres, vents, warning decals.
- Cab on the left: x -0.95..0.15 (it was -0.93..0.04 for the stage E renders), y -0.35..0.98, floor 0.84 to roof 2.55; black posts and roof; glass with transmission 1.0 and IOR 1.45; seat; operator (`build_operator`).
- Door: an empty hinged at the cab's front left edge, turned -170 degrees, frame and glass under it.
- Boom and arm (`obox`, orange), rotator, two grapple jaws, boom and arm rams with steel rods, hoses, handrail, exhaust, mirror, work light.
- Wordmark: a FONT curve (size 0.15, extrude 6 mm, centred, white) on the nameplate. Its text is `name_text`, set from the build option `--name`. Use our own word only (the code default is our own placeholder), never a maker's name or logo, even when the photo shows one: describe it as "the maker's name plate" in notes.

Paint and dirt (`mats`, `_dirty`): yellow `#d9a012`, roughness 0.42, coat 0.25; orange boom; black, rubber, dark steel. `_dirty` mixes towards mud `#3a2e24` by a mask that is full at world height 0.2 m and gone at 1.6 m, broken by noise (scale 7); applied to paint, orange, black, rubber and dark steel.

The worker (`build_worker(collection, location, yaw_deg, scale)`): cylinder legs, box boots, hips and torso, two reflective strips, cylinder arms, gloves, neck, head, helmet (top at 1.85 m) and visor; red trousers, hi-vis jacket `#c9dc1c`. FRST stands it at photo pixel (652, 862), yaw 195.

## Numbers

| Number | Value | Source |
|---|---|---|
| Overall width | 1.98 m (blade; tracks outer edge also 1.98) | module doc and code |
| Track length | 2.45 m stated; the belt loop in the code is 2.28 m end to end (1.75 + 2 x 0.265) | module doc against `track_arrays` |
| Cab roof | 2.55 m stated (roof slab top about 2.62 m) | module doc against code |
| Track centres | 1.58 m (x = +-0.79) | code |
| 6 tonne class real dimensions | not checked against a maker's sheet | unverified |
| Yaw, slew in the scene | -14, -3 degrees (v010: -14.6, -1, root moved 0.5 m right) | `build_frst_v005.py`, `build_frst_v010.py` defaults |

## Orientation rules

- Blender's z rotation turns **left** for positive angles (counter-clockwise seen from above). With the machine's forward on local +y, it faces `(-sin yaw, cos yaw)`. To face away from the camera along the line of sight `(dx, dy)` to it, set `yaw = -atan2(dx, dy)`: negative for a machine right of centre. For the blockout's rear hit (2.8, 10.79) that is about -14.5, the scene's default -14 (worked out here).
- `bfs.sunfit` uses the opposite sign (positive yaw turns right). Never copy a yaw between the two without flipping it.
- A door hinged at its front edge and opened 170 degrees points forward from the hinge, ahead of the cab and almost parallel to the machine's axis: from behind it is seen edge on, as in the photo. From a rear three-quarter view it shows as a full panel (`FRST_machine_v003_rear_left.png`).

## Lessons

- Size and angle were set by comparing with the photo crop: `renders\_checks\FRST_machine_compare_v001.png` shows the machine too close and turned to show its left side; `_v002.png` smaller and square to the camera. Compare a crop of the machine after every change, not the full frame.
- `frst_machine.py` changed after the previews, so the preview pictures do not show its final state; render a new preview after a change.
- Placing: the root goes at the rear-track ray hit plus 1.2 m along world +y, not along the machine's own axis; at -14 degrees that puts it about 0.3 m sideways (worked out here). Offset along the machine's axis when the yaw is large.
- By eye in the crops: the operator reads as a flat green block (`FRST_machine_compare_v002.png`), the worker is half hidden behind long straight branches (`FRST_worker_compare_v001.png`), and the tracks are much less visible than in the photo.

## Limits

- The worker and the operator are boxes and cylinders. The repo rule says people are library characters (`python -m bfs.avatar`): replace them before calling a picture finished.
- No rig: the boom, arm, slew and tracks do not move; for animation they need joints or drivers.
- The dirt mask reads world height, not height above the machine's own ground; on raised ground it shifts.
- The chevron lugs and the imprint in `bfs.terrainfield.tread_imprint` (pad 9 cm) are not matched to each other, and the imprint gauge (1.85 m) is not the model's 1.58 m.
- Dimensions are a plausible 6 t class guess, not a measured machine.
