---
name: bfs-human-body
description: "Build a believable person in a Blender scene from body proportions: a skeleton for a standing, walking or working pose, limb capsules, a lofted torso, head, helmet, boots, gloves and a hi-vis jacket, sized by height and build. Use when a photoreal scene needs a worker, a pedestrian or an operator in a cab, when people must not be boxes, or when you need joint positions and part sizes of a person as numbers."
---

# Blender Studio: a person from body proportions, for realistic scenes

Run from `<blender-studio>`. Blender headless only.

```
python -m bfs.humanbody show --height 1.78 --pose stand|walk|work --build 0.5
python -m bfs blender run projects/FRST/scripts/preview_human_v001.py -- --png renders/_checks/<new prefix>
```

`bfs/humanbody.py` (pure numpy, tests in `bfs/tests/test_humanbody.py`) returns the skeleton and the shapes of the body; `projects/FRST/scripts/frst_human.py` builds them in Blender: `build_human(collection, location, yaw_deg, height, pose, build, legs=True)`. Parts come in separate objects per material (legs, boots, hips, jacket, reflective bands, arms, gloves, neck, head, helmet, visor) so each takes its own shader.

- Segment lengths are the classic fractions of body height (head 0.130, neck 0.052, trunk 0.288, upper arm 0.186, forearm 0.146, hand 0.108, thigh 0.245, shank 0.246, foot height 0.039). They are from memory of the Drillis and Contini tables as widely printed, **not checked against the source here**.
- Poses: `stand` (straight legs), `walk` (a stride; the arm opposite the leading leg swings forward) and `work` (the trunk leans about 12 degrees and the arms bend forward). The hips drop just enough that both feet reach the ground, so a stride lowers the body a little (two-bone solution for each leg).
- Build runs from 0 (slight) to 1 (heavy): limbs and belly get thicker, the height does not change.
- A seated person (an operator in a cab): `legs=False` with pose `work`, parent the figure to the cab and put its origin so the hips sit at the seat (here 0.07 above the cab-floor origin: the standing hip height is 0.95 m for 1.78 m, the seat hip about 1.02 m).
- The world axes follow `bfs.sunfit`: the figure looks along +y; turn it with the object's yaw (positive Blender yaw turns left; to face the camera on a line of sight at bearing b use 180 - b).

Lessons: the first arm swing had the wrong sign (positive x-rotation swings forward here, found by the walk test); a leg solved by a plain distance rule came out 2 cm off until it was replaced by a proper two-bone solution; a jacket that stops at the chest looks like a short shirt over red trousers (loft the jacket over the whole trunk).

Limits: a mannequin seen at 50 pixels reads as a person; closer than a few metres it needs a real face, hair, cloth folds and shoes. Fingers, a neck blend into the head, clothing wrinkles, and skinned bones for animation are not built. Walking is a still pose, not a cycle. Not checked against a real person's silhouette.
