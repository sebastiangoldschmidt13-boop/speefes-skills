---
name: bfs-cast
description: "Make, restyle and check Blender Studio's other characters (not the owner's): painted skin with surface finishes, face parts, real strand hair or blocky pixel hair, 3D clothing details, accessories, parity against the owner's character and a lineup picture. Use when the user asks for a new or better character, a blocky style like their main character, a smaller forehead, accessories on a character, or character lineup or parity checks."
---

# Blender Studio: make, restyle and check the film's other characters

Run from `<blender-studio>`. Blender headless only.

## Steps

1. A look is data\cast\<name>.json (bs.cast.v1): colours, face block, hair block, outfit, details, accessories. Never another work's character.
2. New style from a look: `python -m bfs.stylekit look <base> --name <new> --style blocky --cut fringe --forehead small --accessory scarf:196,60,48 --make` (options: `python -m bfs.stylekit options`).
3. Build: `python -m bfs.cast make <name> [...]` (new library files; avatars.json points at the newest).
4. Check: `python -m bfs.cast check <names>`, `python -m bfs.facegeo check <names> --out renders\_checks\<new>`, `python -m bfs.hairstyle check <names>`, `python -m bfs.surfaces identify <names>` and `seam --character <name> --out ...`.
5. Look: `python -m bfs.cast lineup <names> --out renders\_checks\<new>.png` beside the owner's character. The owner judges the look.

## Limits

- The owner's characters are only ever read.
- The scalp-to-hair colour seam may still be over its limit (14); report the number.
- Realistic proportion rules are notes for blocky characters, whose proportions are meant.
