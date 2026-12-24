---
name: bfs-clip-check
description: "Check a built Blender Studio take for clipping (people into each other, into the prop, into the floor or set, hands and arms into their own body), flickering surfaces that lie in one plane, wrong sizes, missing or broken textures, what the take camera can and cannot see, hand positions, parts that come apart, and motion that is too fast, jumps, pops, shakes or twists. Use when the user says something clips, overlaps, goes through, flickers, floats off, is the wrong size, has no texture, is not visible, the hands look wrong, a grab or chokehold looks wrong, or the movement is fast, jittery or buggy, and before calling a two-person shot finished."
---

# Blender Studio: clip check

Run from `<blender-studio>`. Tool: `bfs\clipcheck.py`, Blender side `bfs\blender\clip_check.py`, sizes `data\checks\sizes.json`. The scene is only read. About 10 to 30 seconds for a 15 frame shot.

## Run

1. Build the take first. Then:
   `python -m bfs.clipcheck scene --take <take.json> --out projects\<CODE>\check\clip_vNNN.json`
   (`--blend <scene.blend>` checks another scene; without `--take` camera cuts are unknown and that is reported.)
2. Frame by frame: `python -m bfs.clipcheck table --report <json> --part contact|hands|motion|all`.
3. Change only the rules (no Blender): `python -m bfs.clipcheck judge --report <json> --out <new json> --allow ...`.
4. **Read the faults, then look at those frames in a render before saying what is wrong or fixed.**

Exit code: `0` clean, `1` faults, `2` could not run, or no fault but something was **not run**. Not run is never a pass.

| Flag | Meaning |
|---|---|
| `--allow "a,b"` or `"a,b=0.12"` | meant contact. a and b are a group, `group.part` or an object name; `*` works. Still listed with its depth, and still a fault deeper than 10 cm (or the number) |
| `--hold "held.hand.R,hero"` | that hand must touch that group (3 cm) in every frame |
| `--main held` | a figure that must be seen (acting characters and the prop always must) |
| `--fast guard` | a group meant to move fast (a runner, a blow): no speed limits, jumps and flips still count |
| `--pair hero,held` | the two people of the contact and hand tables (default: first actor and the figure `held`) |
| `--camera-only` | an overlap the take camera never sees is a note, not a fault (older reports without camera answers are kept and said) |
| `--tolerance 0.02` | depth in metres that counts as clipping |
| `--frames 1,5,9` | frames for the slow checks (other pairs, floor, flicker, sight). The pair, hands, joints, own body and motion always use every frame |

A chokehold or grab: allow only the grip, for example
`--allow "hero.forearm*,held.neck" --allow "hero.hand*,held.neck" --allow "held.hand*,hero.forearm*" --allow "held.hand*,hero.hand*"`.
A whole group (`--allow "hero,held"`) also lets a hand through the head pass up to the cap: avoid it.

## What it reports

Groups: each armature with its meshes (`hero`, then partners), each figure `SET_fig_<name>_*`, the prop (mesh with `bfs_grip`), and `set` (everything else; the set against itself is not checked here).

| Section | Fault |
|---|---|
| clipping | two groups deeper than 2 cm into each other, by body part (head, neck, torso, upper arm, forearm, hand, thigh, shin, foot, hair) |
| self | a person's own hand or forearm deeper than 4.5 cm into the head, neck, torso, legs or other arm |
| hands | a hand, forearm, upper arm or head more than 3 cm away from the part it joins, even counting see-through skin layers (a gap only between painted surfaces is a note); a `--hold` hand that lets go. The notes say how often each hand touches the other person |
| motion | hand over 6, head over 4, body over 3.5 m/s; a one-step jump (8 cm and 4 times its neighbours); a one-frame pop; shaking (3 reversals of 8 mm or more in 6 steps); a hand or head turning over 40 degrees a frame, flipping or twitching; a hand or head losing its shape. Steps over a camera cut are skipped |
| overlay | faces of two objects within 0.5 mm of one plane, facing the same way, 1 cm2 or more, seen by the camera |
| size | head (corner to corner), rest height and prop length against the library file |
| texture | no material, empty or missing image, image on a mesh without UVs, a smoothed image under 128 px |
| visibility | a main actor or the prop with under 2% to be seen. Notes give share in frame, share not hidden, and when and why a face is not seen |

Neck: no mesh is called neck. It is the band round the head and torso joint (a fifth of the head's height up and down).

## What the camera sees (2026-12-01)

Every overlap row carries `seen` and `seen_why`: the take camera is asked about the worst point of the overlap. `seen` is true only when the point is in frame, no other object (more than 3 cm) stands in front of it, and the nearest surface of one of the two touching objects lies no deeper in front of it than three times the overlap (at least 3 cm). `seen_why` is `clear`, `out of frame`, `behind <object>` or `inside`. A fault's text says in which frames the camera is not blocked and in which it is; hidden ones are listed last, and `clipping_seen` counts both. `--camera-only` moves the hidden ones to the notes **and to not run**, so the exit code stays 2: they were not judged.

**What it is not.** It says "possibly in view, nothing in front", not "you can see two bodies pass through each other". The depth rule is loose: for a 15 cm overlap the reach is about 0.5 m, so most front-facing overlaps read `clear`. The worst point is not the visible crossing line. Always look at the frames it names. Measured on take REMA v336 (chokehold, 233 rows, 15 frames): `clear` 83, `behind` another object 64 (mostly the held figure's hair and head), `inside` 72, `out of frame` 14. Of the 37 overlaps of 10 cm or more: 26 `clear`, 10 behind another object, 1 inside. The 15 cm head against head overlap in frame 7 is `clear`; it has **not** been confirmed by eye (frames 4 and 7 look like a side by side hold, frame 7 is motion blurred). Do not tell the owner it is clean or that it clips from this flag alone.

**Next step for a visible-or-not answer:** `python -m bfs.crossline scene --take <take.json> --report <this report> --out ...` finds the crossing line of each overlapping pair, projects it into the take camera and says how many pixels of it are really in view; `draw` puts the lines on a frame you already rendered (skill bfs-crossline).

## The numbers are choices

`data\checks\sizes.json` gives measured library sizes; its ranges are our assumption. The speed, turn, shake, join and see limits at the top of `bfs\clipcheck.py` are our assumption too (a struggle, 30 fps), not measured from real people. Change them there with a reason. A runner or a punch is faster than a struggle: use `--fast`.

Kept quiet on purpose (listed as notes where useful): see-through patches of a skin are not surfaces; a person's own face parts set 0.2 mm or more above the skin are made layers; two faces of one flat colour cannot flicker; surfaces the camera never sees; a prop 15 m or more from everyone is "put away".

## Fixing

| Finding | Look at |
|---|---|
| hero into the held figure | the hold offsets (for the chokehold: `around()`, `BACK` and `ARM_Z` in `projects\REMS\scripts\choke_data.py`) |
| feet, legs or head under the floor in a fall | the tilt turns about the figure's feet: lift `at` z as `fall` grows |
| hand lets go or floats | the hand target of that frame; a figure's hand targets are in its own space, before turn and scale |
| upper arm comes away | the hand target is out of the arm's easy reach, or the shoulder is thrown too far |
| too fast, jump, flip | more frames between the keys, a smaller change, or a steadier elbow direction |
| flicker | move one face 1 mm, or delete the doubled face |

Build a new set and take version; never change a built one.

## What the other checks cover

| Tool | Covers | Not there, so here |
|---|---|---|
| `bfs.realcheck` (bfs-scene-check) | set pieces inside each other or floating (with a layout), flat or untextured making, the rigged hero's own boxes | figures and the prop as people, body parts, per-frame tables, flicker, camera sight |
| `bfs.animguard` (bfs-animation-guard) | one rig's limbs in itself, knee and elbow direction, pops and jitter of bone rotations, foot slide, floor | shape-keyed figures, two people together, positions on screen |
| `bfs.nogap` (bfs-no-gap) | see-through holes at bent elbows, wrists, knees, waist; black, frozen or missing frames | shoulders and neck coming apart |
| `bfs.standard` (bfs-standards) | the gate that runs the studio's rules | this check is not a rule there yet |

Reused from them: `realcheck` limits (2 cm, 4.5 cm) and frame sampling, `animguard` rig bone names and pop ratio, `scene_check.inside` (inside test).

## Limits

- Depth is how far one surface sits inside a closed piece of the other, found with points about 1.2 cm apart. It stops at half the thinnest side of the piece entered (about 14.5 cm in a head built of two boxes). Such a value is printed "or more (through the middle)" and `+` in the tables: it will not shrink until the overlap is less than that, so a partial fix may not change it. Floors named `floor` are also measured straight down from their top.
- The printed summary keeps 5 lines a section; everything is in the report and the tables.
- If the judging refuses an option after Blender ran (a wrong group name), the measurements stay in `--out`: use `judge`.
- Open meshes (parts of a sword, eyelids) cannot be entered, only measured from their side; if only open surfaces cross, that is reported as not run. Joint bridges are not judged. Strand hair (curves) is not run.
- Between sampled frames nothing is measured: a fast hand can pass through something between two frames, and motion blur is not checked.
- Smooth skins: parts come from the strongest bone weight, and the shape check is not run for bent skins. Proved on the block characters; Roblox and humanoid rigs are not proved on a real take.
- Flicker is geometry only (is a face doubled), not a look at rendered frames. Faces under 0.5 mm apart that are not a face layer are listed even if the path tracer would show only one.
- Sight uses 300 points on each surface and the camera's frame; blur, fog, darkness and depth of field are ignored.
