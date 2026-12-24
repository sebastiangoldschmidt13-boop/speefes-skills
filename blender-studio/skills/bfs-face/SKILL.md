---
name: bfs-face
description: "Place, measure and verify the faces of Blender Studio characters: eye size, row and spacing, brows, mouth, forehead and nose, each face different from the others and slightly uneven side to side, within sourced proportion rules. Use when the user asks about face building, forehead size, eye or mouth placing, face symmetry or geometry, or faces that all look alike."
---

# Blender Studio: face placing, difference and symmetry of characters

Run from `<blender-studio>`. Blender headless only.

## Steps

1. Set a look's "face" block (32 x 32 texels for the painted face, shares for brows and mouth): `python -m bfs.facegeo keys`.
2. A face unlike the others: `python -m bfs.facegeo suggest <name>`.
3. Check the built faces: `python -m bfs.facegeo check <names> --out renders\_checks\<new>`: at least 3 measures differ between any two, at least one side-to-side difference, none lopsided, sourced rules met. LOOK at faces.png.
4. One face with lines drawn: `python -m bfs.facecheck measure <name> --out renders\_checks\<new>`; the plan before building: `python -m bfs.facecheck check <look>`.

## Limits

- Rules marked "your judgement" are notes, not failures.
- Eyes are read from the skin picture of cast characters; closed eyes are not measured.
- A nose is only a painted shade.
