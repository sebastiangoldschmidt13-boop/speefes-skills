---
name: bfs-brush-heap
description: "Generate a mound of crooked sticks with side twigs and twiglets as tube segments, with a height profile, a throw direction and a ground function, for brush piles, cut branches, storm debris and tangles. Use when a scene needs a believable pile of branches instead of a starburst of straight sticks."
---

# Blender Studio: a heap of cut branches that reads as a pile

Run from `<blender-studio>`. Blender headless only.

```
from bfs import heapgen
seg = heapgen.heap_segments(centre=(x, y), half_axes=(3.8, 3.0), yaw_deg=0, height=1.15, count=520, seed=20, ground_fn=height_fn, len_range=(0.7, 2.8), along_deg=15)
```

Pure numpy (tests: `bfs/tests/test_heapgen.py`). Returns start, end, r0, r1 and sides arrays for tubes, plus the stick count; `heapgen.summary(seg)` gives the footprint and top. The Blender builder is `brush_heap` in `projects/FRST/scripts/frst_detail2.py` (one mesh per side count; use `branch_material` for the bark colour).

The shape rules: an elliptical mound whose height falls as (1 - r^2)^0.55; each stick sits at a random depth, fewer and thinner near the rim; each stem is crooked (a small random turn at every segment); side twigs leave on alternate sides, twiglets leave the twigs; sticks cluster round the throw direction with a wide spread; nothing goes below the ground function.

Lessons from FRST: a dense heap is opaque and throws a long shadow across the track, which made the lit ground behind it too dark; a count around 500 sticks of 0.7 to 2.8 m with the 1.15 m height read as the photo's tangle and let light through. Straight sticks in all directions (the first version) look like a starburst; the crooked walk and the twigs make it a pile. Heap radius and stick length must match: sticks much longer than the heap's half axis hang far outside it.

Limits: no leaves, no collision between sticks (they overlap), no physics settling. Fitted by eye to one photo.
