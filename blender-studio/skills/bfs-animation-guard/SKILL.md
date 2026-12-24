---
name: bfs-animation-guard
description: "Check an animated character for faults and repair what can be repaired: a limb inside the body or head, a knee bent the wrong way, a body sunk under or hovering above the floor, a joint that pops or jitters, a planted foot that slides or jumps. Works on any rig with named bones (Minecraft block rig, Roblox R15, Rigify humanoid). Use when the user says an animation clips, sinks, floats, pops, jitters, slides or looks wrong, or before saying an animation is done."
---

# Blender Studio: animation guard

Run from `<blender-studio>`. Code: `bfs\animguard.py` (command line and pure judging), Blender side `bfs\blender\anim_guard.py` (measure and repair, headless). Tests: `python -m unittest discover -s bfs\tests -p test_animguard.py`.

## Steps

1. Check the animated file: `python -m bfs.animguard check --blend <animated .blend> [--frames a:b] [--floor 0.0] [--out projects\<...>.json]`. Exit 0 clean, 1 faults, 2 error.
2. Read each finding: the bones, the frames, the size (cm or degrees). Fix the animation at those frames, or repair it:
3. Repair: `python -m bfs.animguard fix --blend <animated .blend> --out projects\<...>.blend [--frames a:b] [--floor 0.0] [--report projects\<...>.json]`. It writes a NEW `.blend` (never overwrites), measures the new file again, and prints before and after counts, what was repaired, what was not, and what the repair introduced.
4. Check the new file again with step 1. Say what remains, with the reason from the report. A repair counts only when the re-check no longer shows the same fault.

## What is checked

| Fault | Meaning |
|---|---|
| `inside` | one part sinks into another: on the real mesh (more than 4.5 cm; parts that touch at rest and jointed parts are skipped) where the parts are separate closed pieces; otherwise capsules, 2 cm beyond rest |
| `sunk` | the lowest skinned point of the body is more than 2 cm under the floor |
| `hover` | the lowest point is more than 3 cm above the floor (a jump is the only intended case) |
| `pop` | a joint turns more than 30 degrees in one frame and at least four times its neighbours |
| `jitter` | a joint turns back and forth at least 2 degrees a frame, four reversals in a row |
| `slide` | a planted foot (within 2 cm of the floor) moves more than 1 cm a frame for three frames or more; the size is the path length |
| `snap` | a planted foot jumps more than 5 cm in ONE frame (a teleport, not a slide) |
| `knee_backwards` | a knee lies 2 cm or more on the wrong side of the hip-ankle line; the bend side turns with the body, so a turned character is judged correctly |
| `knee_splayed` | a knee pushed sideways by 15% of the leg length |
| `elbow_backwards` | an elbow bent against its rest bend (only when the rest pose has a bend) |

Not judged: the elbows' sideways splay (the bend plane is not known from a capsule), chests and necks on rigs that have none, and the Rigify humanoid's arms and legs (its split deform bones do not map to a joint we can judge, so they are reported "not checked").

## What is repaired

| Fault | Repair |
|---|---|
| pop, jitter | the frames become the mean of five frames around them (quaternions, sign-aligned) |
| inside | the part's parent is turned, 1 degree at a time, the least that clears it (at most 40 degrees); not when the parent is constrained, and not limb against limb |
| sunk | the root is lifted by the depth under the floor, on that frame |
| slide | the root moves so the foot's centre stays where it was at the start of the slide, and the correction stays in force after the run (no snap back). Not done when the other foot is planted over the same frames: a root move would slide it |
| hover, knee, elbow, snap | not repaired: needs a pose decision, IK, or re-planting the feet |

## Limits

- **Mesh where it can, capsules where it cannot.** Block rigs (separate closed boxes) are judged on their real mesh, the same test as bfs-scene-check. A smooth body is one piece over many bones, so it is judged as capsules: each bone an axis with the median distance of its skin. Capsule figures are approximate, can report overlap that is not there (they did on a block character before the mesh test) and can miss: look at the picture.
- **Reviewed 2026-11-30:** the first version read the facing from the posed eyes and then turned it again, which misjudged knees on turned characters. Facing is now read at rest.
- **Names.** Bones are found by the rig's own names (`bfs\animguard.py` ALIASES): standard names, Roblox R15 (`LeftUpperArm`...), the Rigify spine and head (`DEF-spine` chain), and Mixamo names (NOT tested on a real file). A part the rig does not have is reported under "not checked", never as passed.
- **Constrained bones** are measured from their posed matrices, so their motion counts. They cannot be turned by a repair: the report says to turn their control instead.
- **Repairs are rough.** A slide hold moves the whole body; two planted feet on one root cannot both be held, so the planner refuses that case. The re-check shows what is left.
- **Tested on:** the Minecraft block rig (`CHR-005` v013) and the Roblox R15 rig (`CHR-006` v001), each with planted faults; the untouched Minecraft, Roblox and Rigify files check clean (mostly rest poses, so weak evidence). The Rigify humanoid was not planted with faults; its fix was not run.
- **Frames.** Checked over the frame range only (default: the file's range). Only the largest rig in a file is checked.
- **Not checked here:** the video, the render, sound, and whether the motion looks right to a viewer. Look at the rendered picture before saying an animation works.
