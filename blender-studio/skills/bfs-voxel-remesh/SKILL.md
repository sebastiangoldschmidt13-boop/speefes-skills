---
name: bfs-voxel-remesh
description: Merge overlapping parts into one closed surface with voxel remesh and light smoothing. Use to prepare a base for sculpting or a solid for 3D printing.
---

# Voxel remesh

Merge overlapping parts into one closed surface with voxel remesh and light smoothing.

## Run

The script is `tools/remesh.py` in this skill's folder. It needs Blender 5.2 and never overwrites a file.

```
blender -b --factory-startup --python-exit-code 1 -P tools/remesh.py -- --in model.glb --out solid.blend --voxel 0.02 --smooth 3
```

Read the line that starts with `RESULT`: it is JSON.

## What you get

A .blend with one mesh, its face count and the number of open edges left.

## Steps

1. Run it on the owner's file with the settings above.
2. Check the numbers in `RESULT`, then look at the result itself before saying it is good.
3. Change one setting at a time and write to a new file.

## Limits

UVs and sharp edges are lost. A voxel size that is too big erases thin parts.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. What you make is yours.
