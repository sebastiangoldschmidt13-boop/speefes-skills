---
name: bfs-sidebyside
description: "Put the reference video's frame N beside our rendered frame N for any span, from a segment list, with missing frames shown as missing. Use when the user says match the reference frame by frame, rewatch the frames, compare 1 to 1, or points at a shot that differs."
---

# Blender Studio: every frame beside the reference

Run from `<blender-studio>`. Blender headless only.

```
python -m bfs.sidebyside --reference <video> --segments projects\<CODE>\segments_vNNN.json --first 355 --last 383
    [--step 1] [--columns 4] [--width 320] --out renders\_checks\<new>.jpg
```

Read the sheet and write down every difference in framing, pose, timing, light and effects before changing anything. A red
tile is a frame that is not rendered. The tool compares nothing by itself: the judgement is the reader's.
