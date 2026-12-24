---
name: bfs-weapon-grip
description: "Make a character hold a sword or other handled weapon so it looks real: block hands with the handle through them (or a closed fist on a version that has one), the weapon fixed in the hand, the elbow, forearm turn and wrist solved so the blade follows its path without a broken wrist, nothing sliding or clipping, checked on the built scene with hand close-ups. Use when the user says weapon holding looks wrong, fake or floating, the sword goes through the hand or body, the grip is bad, or a character picks up, carries or swings a weapon."
---

# Blender Studio: weapon grip

Run from `<blender-studio>`. Solver and rules: `bfs\grip.py`. Scene check: `bfs\blender\grip_check.py`. Used by the film take builder.

## What it needs

- A rig that says where its fist closes: armature properties `bfs_grip_point_R` and `bfs_grip_axis_R` (hand bone space, axis toward the blade). Use the version `main:minecraft@film` (block hands set to hold, joints bridged; `bfs-character-versions`). The HD version (`@hd`) also has them but the owner found its hands creepy: only when asked. A rig without them only gets its hand placed at the grip.
- A take with `sword` keys (grip, aim) and `hands.R` with `grab` 0 then 1 (`bfs-camera-edit`). The hand holds to the end; letting go is not built.

## Steps

1. Build the take. The report's `grip` block gives per held frame: miss (m), wrist bend, forearm turn, and how far the blade left its path (degrees).
2. `python -m bfs.grip check --take projects\<CODE>\take\<take>.json --name <new>`: drift in the fist, blade clearance to the body, joint snaps, and hand close-ups at spread and hardest frames. Must say ok. **Look at the sheet.**
3. A fault names frames. Fix the take, not the grip: change the sword `aim` toward what the report's solved aim says, spread a swing over more frames, or move the grip point closer to the shoulder; use a new take version.

## Limits (degrees unless said)

| Rule | Limit |
|---|---|
| Grip missed | 0.015 m |
| Wrist bend / forearm turn | 50 / 100 |
| Blade away from its path | 40 |
| Slip in the fist | 2 mm, 1 degree |
| Blade to body | 1.5 cm or more |
| Joint snap | above 35 a frame and far faster than the blade |

## Learned

- The weapon must be fixed in the hand. Moving the sword and the hand separately let the blade spin inside the fist.
- A handle must cross the palm leaning toward the fingertips. Leaning toward the elbow made the planted and raised poses need a broken wrist (28 degrees off on average against 11 after the fix).
- A handle thicker than the fist channel (radius 0.024 m) cuts the fingers.

## Not covered

Two hands on one weapon (the blocky arms are too short), letting go or throwing, left-hand holds in a film (untested).
