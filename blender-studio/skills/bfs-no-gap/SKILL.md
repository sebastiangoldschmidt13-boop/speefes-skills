---
name: bfs-no-gap
description: "Find and close every gap in a Blender Studio film or character: black, frozen or missing frames, silence, sound shorter than the picture, a wrong length or missing shots against the reference, and holes that open at a blocky character's bent elbows, wrists, knees, ankles and waist, with bridges that close them. Use when the user says there is a gap, something is missing, the video stutters, goes black or silent, the arms or legs come apart, or before saying any film or rig is finished."
---

# Blender Studio: no gaps

Run from `<blender-studio>`. Tool: `bfs\nogap.py`, Blender side `bfs\blender\joint_gaps.py`.

## Film

1. Every frame there: `python -m bfs.nogap frames --take <take.json> --preset preview`.
2. The finished file: `python -m bfs.nogap film <video> --target <match target.json> --out projects\<new>.json`. Black, stillness and quiet are allowed only where the reference has them; the length must match.
3. Shots and cuts against the reference: `python -m bfs.match framing` and `compare` (skill bfs-reference-match).

## Joints

1. Measure and picture: `python -m bfs.nogap joints --take <take.json> --see renders\_checks\<new>`. For each joint that opens, the two boxes are rendered alone at the widest frame, the widest wedge face-on; `see_through` is the share of backdrop showing in the open wedge of the inner box. Without a picture, or when nothing could be measured, the joint counts as not checked. **Look at the pictures.**
2. Close them: `python -m bfs.nogap bridge --blend <character.blend> --out library\characters\<next CHR file>`. The bridge is a separate mesh with no size at rest. Name it as a version (`python -m bfs.models add-version`), never overwrite the main model.
3. Build the take with that version and measure again: no fault means no backdrop shows through.

| Fault | Fix |
|---|---|
| black picture | missing light or camera inside a wall in those frames |
| frozen picture | keys stop, or a frame repeated: add motion or render the missing frames |
| silence, sound ends early | extend the score or the effects to the film's length |
| joint see-through | use the bridged version; check the bend is not a broken pose |

## Limits

- Each joint is judged from one side (face-on to its widest wedge), at the widest frame of the sampled ones (`--step`). Other frames and sides can differ: look at close shots.
- The see-through test follows the innermost box layer. A painted outer layer (a sleeve's cuff) still shows its edge as a small step at a bent wrist: that is the skin's design, not a hole.
- Torso to shoulder and hip to leg are not measured.
- Film thresholds (black under 2% brightness, frozen over 0.5 s, quiet under -55 dB for 0.5 s) are starting values.
