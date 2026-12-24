---
name: bfs-character-library
description: "Pick, build and use the three base characters of the Blender Studio library: blocky (Minecraft proportion), r15 (Roblox proportion, 1 stud = 0.28 m) and stylized. Each has standard bone names including a jaw bone and a card in the vault. Use when a film needs a character, when someone asks which base character to use, when a library character must be built or rebuilt, or when a model from outside the library is wanted. Third-party models are an owner ask, never a download."
---

# Blender Studio: character library

Three base characters are built here from code, so every shot starts from a rig that has the same bones, scale and orientation. The characters are approximations of a look. They are not Minecraft or Roblox assets.

## When to use

- A scene needs a cast: pick from the library.
- A library file is missing or must be rebuilt.
- Somebody wants a model from outside: write the ask.

## Steps

1. Read the character cards in the vault `Characters\` (`CHR-001`, `CHR-002`, `CHR-003`): height, triangle count, bones, notes. Copy `Templates/Character-Card` for a new one.
2. Pick by the project's target and by what the shot needs. Blocky for a Minecraft look, r15 for a Roblox-proportion look, stylized for a looser film look. A speaking shot needs a face that can open its jaw; an action shot needs limbs that can bend.
3. Build once: `python -m bfs character build {blocky,r15,stylized}`. It writes `library\characters\CHR-{NNN}_{slug}_v{NNN}.blend` and the card. A rebuild takes the next version number.
4. Write the choice into the Scene-Memory and the Shot-Card.
5. Use the library file in the shot through `bfs-scene-animation`. Never edit a library file in place.

## Standard

- Metres: 1 Blender unit = 1 m. Roblox-proportion models use 1 stud = 0.28 m.
- Facing -Y, left is +X, +Z is up.
- Bones: root, hips, spine, chest, neck, head, jaw, shoulder.L/.R, upper_arm.L/.R, forearm.L/.R, hand.L/.R, thigh.L/.R, shin.L/.R, foot.L/.R.

## Outside models

- Do not download. Write the ask: filename, source, size, licence (Guardrails 2). The owner decides, and places the file.
- Do not use `blender-toolkit` for a Mixamo retarget: it needs a live Blender.
- Unknown licence means listening and look tests only, never a shipped shot (Guardrails 8).

## Limits

- The build command belongs to the `bfs` package. If a card is missing, run the build rather than writing the card by hand.
- This skill has no checker of its own. The card's triangle count and height are the gate.

## Main models (added 2026-11-30)

- `python -m bfs.models list`; any character argument takes `main:minecraft` (the default), `main:roblox` or `main:humanoid`.
- Roblox R15 from the installed Studio: `python -m bfs.rbxm extract`, then `python -m bfs character build roblox-r15` (`bfs\blender\build_r15.py`).
- Open humanoid (Rigify, IK/FK, fingers): `python -m bfs character build humanoid` (`bfs\blender\build_humanoid.py`).
- Promote a finished character: `python -m bfs.models promote --blend <projects blend> --map <face.json> --target <name> --plain <library file>` (`bfs\blender\promote_character.py`).
- Base builders: `bfs\blender\build_character.py`, skin variant `bfs\blender\build_character_skin.py`; export `bfs\blender\export_character.py`.
