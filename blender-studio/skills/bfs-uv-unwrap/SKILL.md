---
name: bfs-uv-unwrap
description: Unwrap and pack the UVs of meshes that have none, or of all meshes with --replace, and report coverage and texel density. Use when a model needs UVs before texturing or baking.
---

# Uv unwrap

Unwrap and pack the UVs of meshes that have none, or of all meshes with --replace, and report coverage and texel density.

## Run

The script is `tools/uv_unwrap.py` in this skill's folder. It needs Blender 5.2 and never overwrites a file.

```
blender -b --factory-startup --python-exit-code 1 -P tools/uv_unwrap.py -- --in model.glb --out unwrapped.blend --texture 1024
```

Read the line that starts with `RESULT`: it is JSON.

## What you get

Meshes that already have UVs are kept and marked `kept_existing_uvs`: their textures are painted on those UVs. Use `--replace` only when you will redo the textures.

A .blend with packed UVs, and per object: share of the square used, faces outside it, texels per unit.

## Steps

1. Run it on the owner's file with the settings above.
2. Check the numbers in `RESULT`, then look at the result itself before saying it is good.
3. Change one setting at a time and write to a new file.

## Limits

Seams come from the angle limit (`--angle`), not from where a hand would cut. Overlaps are not measured.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. What you make is yours.
