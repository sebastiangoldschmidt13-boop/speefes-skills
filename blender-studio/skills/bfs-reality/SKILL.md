---
name: bfs-reality
description: "Physics and reality check for a built Blender Studio take: would the hero fall over, do set pieces float, are sizes right (hero height, chair, table, door, bed, cup, nothing over 60 m), is any hand, foot, head, hip or held thing too fast or too hard, does a planted foot slide. Use when a take is about to be called finished, or when a figure looks like it floats, falls, slides or is the wrong size."
---

# Blender Studio: physics and reality check

Run from `<blender-studio>`. Tool: `bfs\reality.py` (judging, pure), Blender `bfs\blender\reality_facts.py` (reads the built scene), tests `bfs\tests\test_reality.py`.

## Steps

1. Build the take first (the scene file must exist).
2. `python -m bfs.reality check --take <built take.json> [--floor z] [--accept text ...] [--out projects\<CODE>\check\<name>.json]`
   Prints `{"faults", "notes", "not_checked"}`. Exit 0 no faults, 1 faults, 2 could not run.
3. Read every fault. For each one: look at the frame it names. Fix the scene, or, if it is a false alarm, accept it with `--accept <words of the fault>` and write the reason in the note you give the owner. Never raise a threshold just to pass.
4. LOOK at the frame named in any fault (render it, EEVEE).

## What it checks

| Check | Rule | Fault names |
|---|---|---|
| balance | centre of mass (area-weighted centre of the body mesh) over the feet, knees and hands on the floor, 12 cm margin | frame N and how far outside |
| floating | every set piece touches the floor, a wall, or another piece within 1.5 cm, through a connected group | up to 8 names with their gap |
| scale | hero 1.2 to 2.4 m; chair 0.5 to 1.4 m tall; table 0.4 to 1.3; door 1.7 to 3.0; bed at least 1.4 m long; cup under 0.3 m; no piece over 60 m wide (floor, wall, sky, skirting left out) | the object and its size |
| motion | hands, feet, head, hips and held thing: over 25 m/s, or over 15 g, outside camera cuts (2 frames either side) | frame and speed or g |
| planted foot | foot within 2 cm of the floor in two frames, sliding over 3 cm between them | frame and cm |

Balance is not judged when the hips are under 0.6 m (seated or lying: the bed holds it), when the hero moves over 1 m/s, or when no part touches the floor. Effects and mounted things (names with beam, digit, sign, shard, drop, splash, spark) are noted, not judged.

## Limits

- Not checked: cloth, hair, liquids; balance of set figures; forces between characters (pushes, falls on each other); a per-segment mass model (the centre of mass is the body mesh's area centre).
- Floating uses sampled vertices (up to 200 per piece) to measure gaps, so a gap can read a little larger than it is. Pieces hung from something that is not in the set (a ceiling, a rail) show as floating.
- A rig missing a hand, foot or knee bone is not judged there.
- The judgement reads the scene as built; it does not know what a piece is meant to hang from.
