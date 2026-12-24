---
name: bfs-geometry-scatter
description: Scatter copies of one object over a surface with an editable Geometry Nodes modifier, with seeded random turn and size. Use for grass, rocks, debris or props.
---

# Geometry scatter

Scatter copies of one object over a surface with an editable Geometry Nodes modifier, with seeded random turn and size.

## Run

The script is `tools/scatter.py` in this skill's folder. It needs Blender 5.2 and never overwrites a file.

```
blender -b --factory-startup --python-exit-code 1 -P tools/scatter.py -- --in scene.blend --surface Ground --item Rock --density 4 --seed 3 --out scattered.blend
```

Read the line that starts with `RESULT`: it is JSON.

## What you get

A .blend where the surface carries a `Scatter` modifier you can still tune, and the number of instances. Without `--in` it builds a test plane and cone.

## Steps

1. Run it on the owner's file with the settings above.
2. Check the numbers in `RESULT`, then look at the result itself before saying it is good.
3. Change one setting at a time and write to a new file.

## Limits

Copies can touch or cut into each other; there is no minimum distance.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. What you make is yours.
