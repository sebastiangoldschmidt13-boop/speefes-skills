---
name: bfs-character-versions
description: "Keep several versions of one Blender Studio character (the normal main one, one that holds weapons with its block hands, a high-end one with modelled hands) and switch a film between them by name, without ever changing the main model by accident. Use when the user asks for a version or variant of their character, says the real hands or joints look creepy, wants the blocky one back, wants the character to hold a weapon without fingers, or asks which model a video uses."
---

# Blender Studio: character versions

Run from `<blender-studio>`. Data: `data\main-models.json`. Tool: `bfs\models.py`. Block-hand grip: `bfs\blender\block_grip.py`.

## The rule

`main:minecraft` is the owner's character. **A version is only used when it is asked for by name.** Making, picking or switching the main model is the owner's decision. Say in the report which version a film uses.

## Versions of `minecraft`

| Name | What | When |
|---|---|---|
| `main:minecraft` | blocky character as the owner knows it | default for everything |
| `main:minecraft@grip` | the same look, block hands set to hold a weapon (no fingers, no new joints, no new mesh) | films with a weapon |
| `main:minecraft@film` | the grip version plus bridges that close the bent joints (no size at rest) | films with bent limbs |
| `main:minecraft@hd` | high-end build with modelled hands and joints | only when asked: the owner found the hands and joints creepy (2026-11-30) |

## Steps

- List: `python -m bfs.models list`. File: `python -m bfs.models path minecraft@grip`.
- A film with another version: `python -m bfs.models use --take <take.json> --version minecraft@grip --out <new take.json>`, build the take, then `python -m bfs.grip check --take <new take> --name <new>` and look at the sheet.
- A new block-hand grip version: `python -m bfs blender run bfs/blender/block_grip.py -- --blend <character.blend> --out library\characters\<next CHR file> --report projects\<new>.json`, then `python -m bfs.models add-version ...`.
- Name any other build: `python -m bfs.models add-version --target <t> --name <n> --title "<plain words>" --acting <library file> --plain <library file> --face-map <library file>`.

## Making a version

- Change one thing per version and write in its title what is different.
- Do not add realism (fingers, knuckles, skin detail) to the owner's character unless they ask for it.
- A version gets its own library file; old files are never overwritten.
- Check it the way the change needs: grip (`bfs.grip check`), eyelids (`bfs.lids check`), fur (`bfs.fur`), joints (`bfs.nogap joints`), and look at the pictures.

## Limits

The block hand holds with the handle through the block, not with a closed hand. In `@grip` bent joints open wedges; `@film` bridges them (check with `bfs.nogap joints --see`). A painted outer layer still shows a small step at a bent wrist. `CHR-005` v015 is an unused earlier bridge build (`@film` is v016). Only the Minecraft model has versions today.
