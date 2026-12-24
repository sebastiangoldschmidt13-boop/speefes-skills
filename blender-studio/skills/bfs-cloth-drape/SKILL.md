---
name: bfs-cloth-drape
description: Drop a sheet of cloth over an object, simulate it and keep the settled shape as a mesh. Use for table cloths, covers and drapery.
---

# Cloth drape

Drop a sheet of cloth over an object, simulate it and keep the settled shape as a mesh.

## Run

The script is `tools/drape.py` in this skill's folder. It needs Blender 5.2 and never overwrites a file.

```
blender -b --factory-startup --python-exit-code 1 -P tools/drape.py -- --in scene.blend --over Table --out draped.blend --frames 60 --stiffness 15
```

Read the line that starts with `RESULT`: it is JSON.

## What you get

A .blend with a `Cloth` mesh frozen in its settled shape. Without `--in` it drapes over a sphere.

## Steps

1. Run it on the owner's file with the settings above.
2. Check the numbers in `RESULT`, then look at the result itself before saying it is good.
3. Change one setting at a time and write to a new file.

## Limits

Flat square sheet only. Fine folds need more `--cuts` and more time.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. What you make is yours.
