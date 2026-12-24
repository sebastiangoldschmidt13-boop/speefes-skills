---
name: bfs-placement
description: "Put every object where a reference picture shows it, in the right size, rotation and facing: build a room from the picture, take position and turn from floor points, fit the camera angle and lens, report which way characters face, look and move, and set hands and feet from picture points. Use when the user asks for positioning, placement, size, rotation, the right camera angle, facing, direction, scenery the same as the picture, or a set built from an image."
---

# Blender Studio: placement, angle, facing and direction

Run from `<blender-studio>`. Tools: `bfs\layout.py` (set from a picture), `bfs\fit.py` (camera, facing, limbs), Blender `bfs\blender\build_screen_set.py`.

## Steps

1. Read the reference frame on a grid (`python -m bfs.match grid` is in the read sheet; use a 1440 wide frame for precision).
2. Camera angle first: `python -m bfs.fit camera --report <build report> --time 1.52 --head x0,y0,x1,y1 --ground "near-left near-right far-right far-left" --size 2.05,0.9 --start 150,12,40`. Floor error under 0.02 means the angle fits. Wrong camera, wrong depths.
3. Layout (`bs.screen-layout.v1`, example `data\references\cinematic-action-short\sickroom_layout_v014.json`): each piece by its picture box and depth, or by four floor points (`ground`: place, size and rotation come from the picture); `near_depth` slants a wall; `turn`, `push`, `world`, `facing`, `on`.
4. Build: `python -m bfs.layout build --take <take> --shot 3 --layout <layout> --out projects\<CODE>\sets\<name>.blend`. Pieces rest on each other by construction (monitor `on` stand, avatar `on` bed). Every material is textured and the small parts (rails, hubs, rings, sockets, cables, floor seams) are built.
5. Facing and direction: `python -m bfs.fit facing --take <take> --report <report> --target <match target>`: turn in degrees (0 faces the camera, 180 away), where the face looks, how the head moves on screen; the target's `turn`, `looks`, `moves` notes are compared.
6. Hands and feet from points: `python -m bfs.fit limbs --take <take> --report <report> --shot 3 "foot.L=0.43,0.95@floor" "hand.R=0.57,0.49@0.77" --out <new take>`. For the whole body use bfs-body-pose.
7. Always finish with bfs-scene-check and bfs-reference-match.

## Limits

The camera fit fixes pitch and the yaw against the floor piece; the lens only loosely and the absolute yaw near the start. Set pieces are simple own models (bed, stand, monitor, drip, curtain, window, balloons, panels, walls); other objects need a new piece kind in the builder. Boxes are read by eye.
