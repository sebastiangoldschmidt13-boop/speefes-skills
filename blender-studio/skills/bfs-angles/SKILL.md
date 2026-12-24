---
name: bfs-angles
description: "Check that objects and characters in a Blender Studio scene are turned, placed and sized as a reference picture shows them (a TV or monitor's angle, furniture, both characters' facing, head box and body line), and get the turn, move and size that would match. Use when the user says something is rotated wrong, the wrong angle, the wrong position or facing the wrong way compared with the reference."
---

# Blender Studio: angles and places

Run from `<blender-studio>`. Tool: `bfs\angles.py`, Blender `bfs\blender\angle_facts.py`, tests `bfs\tests\test_angles.py`.

## Steps

1. Take one reference frame. Enlarge each thing's crop and read picture points (shares, x right, y down).
2. Write a job (`bs.angles-job.v1`, example `data\references\cinematic-action-short\angles_v002.json`):

| Thing | Give |
|---|---|
| anything with a front face | `front`: 4 corners (top-left, top-right, bottom-right, bottom-left); `side`: back top and bottom corners if a side shows; `turn_guess`: how the face is turned as you read it (0 square on, + toward picture right) |
| a character | `head`: box; `facing_deg` (0 at us, 180 away, + toward picture right); `axis`: hips then head |

3. `python -m bfs.angles check --take <built take> --job <job> [--out projects\<CODE>\check\<new>.json]`.
4. Apply the solved turn, move and size in the set layout (`turn`, `move`, `nudge`, `size`/`wide`/`deep`, an avatar's `slide`), build new versions, check again.
5. LOOK at the render next to the reference at the same crop.

## Limits

Pass limits: turn 8 degrees, place 0.015 of the width, size 8 %, lean 4 degrees, facing 15 degrees, body line 8 degrees. The set builder must record the thing (`mark` in `build_screen_set.py`); one without a recorded front is "not checked". A flat face seen nearly square on leaves the turn's sign open: give `turn_guess`. Reading points by eye is about 0.004 of the picture.
