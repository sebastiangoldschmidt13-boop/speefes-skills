---
name: bfs-crossline
description: "Find and draw the line where one mesh comes out of another (a hand through a head, an arm through a body) as the take camera sees it, with the length of line really in view in pixels. Use when the user says something clips or goes through, to find out whether the camera really shows it, after the clip check names overlapping pairs, or to put the crossing lines on a frame you already rendered."
---

# Blender Studio: the crossing line: where two meshes pass through each other, as the camera sees it

Run from `<blender-studio>`. Blender headless only.

```
python -m bfs.crossline scene --take <take.json> --report <clip report.json> --out projects\<CODE>\check\cross_vNNN.json [--frames 3,7] [--min-depth 0.02]
python -m bfs.crossline scene --take <take.json> --pair <object a>,<object b> --frames 3,7 --out <new json>
python -m bfs.crossline draw --result <cross json> --frame 7 --picture <already rendered frame.jpg> --out renders\_checks\<new>.png
```

The clip check (`bfs.clipcheck`) says how deep two bodies overlap and, with its camera flag, whether the worst point is blocked. A person sees the line where one surface comes out of the other. This tool finds that line: every pair of triangles of the two meshes that cross becomes a segment (exact triangle against triangle), the segment is projected into the take camera, the part inside the picture is kept, and a ray from the camera to the middle of each segment says whether anything else stands in front. The result per pair and frame: line length in cm, pixels of line in frame, pixels really visible, and a verdict (visible from 12 px of a 1920 wide render, barely visible, blocked, out of frame).

`draw` puts the lines on a frame that is already rendered (magenta = in view, cyan = hidden). It renders nothing. Look at it: that is what the tool means.

- The object pairs come from a clip report (`--report`): every pair deeper than `--min-depth`. Run the clip check first.
- Meshes with thousands of crossings (skins with an inner and an outer layer) give very long total lines; read the visible pixels, not the total length.
- Coplanar triangles are not crossings (the clip check reports them as flicker). Segments beyond 2000 a pair and frame are sampled and the visible length scaled; the row says `sampled`.
- 12 px is our starting value, not measured. Blocked means something else stands in front of the line, not that the body is fine.

Checked on take REMA v336 (chokehold, 54 pair frames): 17 have a visible crossing line; in frame 7 most of the line lies hidden inside the held figure's head and a short stretch shows near the neck and the top of the head. Verified API: `mathutils.bvhtree.BVHTree.overlap` in Blender 5.2.2.
