---
name: bfs-rigging
description: "Check and build rigs on any model: standard bones, proportions and how far each joint sits from the hips, sizing, guide skeletons, finger and tail bone chains, the quality gate, and applying mouth and idle curves. Use when a character is built or imported, before animating it, when sizes or joint places must be checked, or when a rig fails a check."
---

# Rigging

A rig is checked before it is animated. The checker reads the file headless and reports what it finds; it does not fix anything.

## When to use

- A base character was built or changed.
- A rig must be checked before an animation or a stage render.
- A mouth or idle curve must be applied to a character.

## Steps

1. Check a rig: `python -m bfs rigcheck <character .blend>`. It prints JSON. Exit 0 means the required checks pass; warnings are reported separately.
2. Build a base character only through `bfs\blender\build_character.py`. The three bases are `CHR-001` (blocky), `CHR-002` (R15-proportion approximation) and `CHR-003` (stylised human). Their cards are in `Characters\`.
3. Apply a mouth or idle curve: `bfs\blender\apply_curves.py` keys the `jaw` bone, head yaw and pitch, and the `blink` shape key when present. Curves come from `python -m voicelab mouth` and `python -m voicelab idle`.
4. Record the check in the character's vault card.

## Sizing and proportions on any model

- Measure where every joint sits from the main joint (the hips), in metres and as shares of the height, with sizing
  checks (height, floor, unapplied scale): `python -m bfs blender run bfs\blender\rig_proportions.py -- measure --blend <file> --map standard|mixamo|roblox-r15 --preset <id> --report <json under projects>`.
- Build a guide skeleton at any height: `... rig_proportions.py -- guide --preset human-adult|minecraft-blocky|r15-approx|stylised-mannequin --height <m> --out projects\<...>\guide.blend`.
- Distances at 1.8 m and their sources: vault note `Frameworks/Proportions-and-Sizing` (made by `tools\proportion_note.py`).
- Bone names come only from a map in `data\proportions\bone-maps`. The Mixamo and R15 maps were read from published
  lists; neither has been run on a real imported file here.

## Add bones to any model (fingers, toes, tails)

- `python -m bfs blender run bfs\blender\add_chains.py -- --blend <file> --spec fingers-blocky|fingers-human|tail-simple --out projects\<...>.blend [--geometry yes|no] [--colour r,g,b] [--curl 40]`.
  Chains are data (`data\chains`), measured in the parent bone's length. Use `--colour` on a skinned character: new
  boxes have no UVs.

## Quality gate

- Before calling any model or shot done: `python -m bfs.qa --blend <file> [--render-dir <frames folder>]`. It checks the
  armature, size, floor, unapplied scale, parts buried in the body, missing textures, motion, and black or frozen frames.
  It reports PASS, WARN or FAIL; it never judges the look.

## Checks

- One armature. Standard bones and `jaw` present.
- No zero-length bones.
- Feet within 0.02 m of the ground at rest.
- Scale 1.0.
- Hinge limits on knees and elbows. The current builds have none; the checker reports this as a warning.

## Limits

- CHR-002 is an approximation of Roblox proportions, not a Roblox asset. It is never uploaded as one.
- A rig that passes the checks has not been seen moving. Each animation needs its own render check.
- Mouth curves are an energy estimate, not phoneme-accurate lip-sync.

Links: Characters, Lip-sync and tiny motion.

## Rig your own model (added 2026-11-30)

- `python -m bfs blender run bfs/blender/rig_model.py -- --model <file.blend|.glb|.fbx|.obj> --out <projects blend> [--facing +y] [--height 1.8]`. Named block parts bend at the joints; one humanoid mesh gets automatic weights. Check a walk and a wave.
- Other bone names are found by `data\proportions\bone-maps` (mixamo, roblox-r15, rigify).
