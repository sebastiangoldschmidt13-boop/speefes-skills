---
name: bfs-turntable
description: Light a model and render one full turn as an MP4. Use to show a finished model or to check it from all sides.
---

# Turntable

Light a model and render one full turn as an MP4.

## Run

The script is `tools/turntable.py` in this skill's folder. It needs Blender 5.2 and never overwrites a file.

```
blender -b --factory-startup --python-exit-code 1 -P tools/turntable.py -- --in model.glb --out turn.mp4 --frames 72 --size 720
```

Read the line that starts with `RESULT`: it is JSON.

## What you get

An MP4 of one loop.

## Steps

1. Run it on the owner's file with the settings above.
2. Check the numbers in `RESULT`, then look at the result itself before saying it is good.
3. Change one setting at a time and write to a new file.

## Limits

Three fixed lights on a dark back. Very glossy models may need their own lighting.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. What you make is yours.
