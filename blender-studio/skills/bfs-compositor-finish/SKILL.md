---
name: bfs-compositor-finish
description: Give a finished render bloom, slight lens fringe, vignette and saturation with Blender's compositor. Use as the last step on a still.
---

# Compositor finish

Give a finished render bloom, slight lens fringe, vignette and saturation with Blender's compositor.

## Run

The script is `tools/finish.py` in this skill's folder. It needs Blender 5.2 and never overwrites a file.

```
blender -b --factory-startup --python-exit-code 1 -P tools/finish.py -- --in render.png --out finished.png --bloom 0.6 --vignette 0.35
```

Read the line that starts with `RESULT`: it is JSON.

## What you get

A new PNG. The input is not touched.

## Steps

1. Run it on the owner's file with the settings above.
2. Check the numbers in `RESULT`, then look at the result itself before saying it is good.
3. Change one setting at a time and write to a new file.

## Limits

One still at a time. Look at dark areas: the vignette darkens them further.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. What you make is yours.
