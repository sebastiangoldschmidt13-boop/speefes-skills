---
name: bfs-body-pose
description: "Position every body part of a Blender Studio character from a reference picture: head, neck, shoulders, elbows, hands, hips, knees and feet, with turn, hip height, spine and head angles fitted so each part sits where the picture shows it, feet on the floor and nothing inside furniture. Use when the user says a character's pose, arms, legs, head, hands or sitting position is wrong, asks for right leg positioning or movement, or wants the pose from an image."
---

# Blender Studio: every body part

Run from `<blender-studio>`. Tool: `bfs\body.py`, Blender `bfs\blender\pose_fit.py` (the take builder's own bone maths).

## Steps

1. Fit the camera first (bfs-placement).
2. Write a job (`bs.body-job.v1`, example `data\references\cinematic-action-short\hero_body_v003.json`): the film time; picture points for any of `head, neck, hip, shoulder.L/R, elbow.L/R, hand.L/R, knee.L/R, foot.L/R` (leave hidden parts out); weights (head high); the starting pose; `keep_out` boxes (a bed: centre, size, turn); `head_moves` over time; `only` (such as `["hands.R", "elbows.R"]`) to move just those and keep the rest.
3. `python -m bfs.body fit --take <take> --job <job> --out <new take>`: prints how far each part is from its point and what is inside a box. The fit also keeps the arms out of the head and torso (up to 2.5 cm of press; the report's `self_over_cm` says how far past that anything is) and bends knees no further than 115 degrees and elbows 135 (`bend_deg`). No knee bends backwards (`knee_behind_cm`), and the arms stay clear of the head at every turn in `head_moves`.
4. Build the take, then bfs-scene-check and bfs-animation-guard (every frame); look at the pictures.

Aim: mean under 3% of the picture, nothing inside. The head point is the middle of the face plane, the same box the camera framing uses.

## Limits

One pose per take (plus small head moves); it does not animate between poses. Hidden joints are left free. The bend limits do not stop a block limb's corner showing behind a bent knee: look at the picture. Legs against arms or torso are not kept apart. Furniture is tested as boxes. The first fit placed 11 of 12 points within 6% and one knee 10% off.
