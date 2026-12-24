---
name: bfs-scene-check
description: "Check that a Blender Studio scene is physically right and well made, from other angles too: nothing inside anything, nothing floating, every object textured with thickness and soft edges, which way faces point, each object's screen box, with top, side and front pictures. Use when the user says something is clipping, inside something, floating, looks wrong from another angle, lacks texture or detail, or before saying a scene is done."
---

# Blender Studio: scene check

Run from `<blender-studio>`. Tool: `bfs\realcheck.py`, Blender `bfs\blender\scene_check.py`.

## Steps

1. Build the take.
2. `python -m bfs.realcheck scene --take <take> --layout <layout> --views renders\_checks\<new>`.
3. **Open `top.png`, `side.png`, `front.png`**: anything magenta is inside something or floating.
4. Fix what it names (move the piece, lower the seat, `rise` an avatar, fit the pose with keep-out boxes) in new versions. Run again until position is 100.

| Fault | Meaning |
|---|---|
| X is N cm inside Y | surfaces overlap deeper than 2 cm |
| X floats | a resting thing has a gap over 3 cm under it |
| flat objects | no thickness where it should have one |
| one plain colour | no texture on most of a piece |

## Limits

Boxes of a mesh are tested one by one with ray crossing; only closed pieces can contain others. Touching under 2 cm passes. The character is tested against itself too: boxes that touch in the rest pose (joints, shoulders, thighs) are skipped, others may brush up to 4.5 cm. Hanging cables and strings are left out of screen boxes. Checked at the first, middle and last frame of every shot and no further than 12 frames apart; for every frame of an animation use bfs-animation-guard.
