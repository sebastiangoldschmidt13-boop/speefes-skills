---
name: bfs-video-cut
description: Join video clips with cross fades in Blender's Video Sequencer and write one MP4. Use when a few renders or clips must become one film without another editor.
---

# Video cut

Join video clips with cross fades in Blender's Video Sequencer and write one MP4.

## Run

The script is `tools/cut.py` in this skill's folder. It needs Blender 5.2 and never overwrites a file.

```
blender -b --factory-startup --python-exit-code 1 -P tools/cut.py -- --out cut.mp4 --fade 12 --width 1080 --height 1920 a.mp4 b.mp4 c.mp4
```

Read the line that starts with `RESULT`: it is JSON.

## What you get

One MP4 with its length.

## Steps

1. Run it on the owner's file with the settings above.
2. Check the numbers in `RESULT`, then look at the result itself before saying it is good.
3. Change one setting at a time and write to a new file.

## Limits

Picture only: the sound of the clips is not carried over. Clips are scaled to fill the frame.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. What you make is yours.
