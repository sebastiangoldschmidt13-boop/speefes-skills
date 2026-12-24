---
name: bfs-lod-levels
description: Write lighter levels of detail of a model, one GLB per ratio, and report the triangle counts. Use before putting a model into a game.
---

# Lod levels

Write lighter levels of detail of a model, one GLB per ratio, and report the triangle counts.

## Run

The script is `tools/lod.py` in this skill's folder. It needs Blender 5.2 and never overwrites a file.

```
blender -b --factory-startup --python-exit-code 1 -P tools/lod.py -- --in model.glb --outdir lods --ratios 0.5,0.25,0.1
```

Read the line that starts with `RESULT`: it is JSON.

## What you get

It stops if one of the GLB files is already there.

One GLB per level with its triangle count.

## Steps

1. Run it on the owner's file with the settings above.
2. Check the numbers in `RESULT`, then look at the result itself before saying it is good.
3. Change one setting at a time and write to a new file.

## Limits

Uses edge collapse. Look at the lowest level: thin parts can break.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. What you make is yours.
