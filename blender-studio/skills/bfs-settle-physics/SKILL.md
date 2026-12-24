---
name: bfs-settle-physics
description: "Drop rigid bodies (sticks with their twigs, branches, logs) onto a height map so each comes to rest on the ground and on the bodies beneath it with the lowest centre of mass and no point below the surface, and build brush heaps from it. Use when a pile of branches floats, sinks into itself or looks random, or when anything must lie believably on uneven ground and on other objects."
---

# Blender Studio: gravity for sticks, branches and logs: they rest on each other

Run from `<blender-studio>`. Blender headless only.

```
from bfs import settle, heapgen
hm = settle.HeightMap.from_ground((x0, y0), (nx, ny), 0.06, ground_fn)
move = settle.settle_body(points, radii, hm, max_tilt_deg=35)
moved = settle.apply_move(move, points)
hm.deposit(moved, radii)
seg = heapgen.heap_segments(centre, half_axes, yaw_deg, height, count, seed, ground_fn)      # settle=True by default
```

Pure numpy (tests `bfs/tests/test_settle.py`, `test_heapgen.py`). A body is turned about the horizontal axis across it by an angle within the repose limit, then lowered until its lowest point touches the surface (the surface is a height map that already holds the ground and every body deposited so far, widened by the body's radius). Of all tilts the lowest centre of mass wins; a body balanced on one support (a stick across another stick) is tipped until an end touches down, because a real stick would, and the pose with the widest base of support is kept. No point ends below the surface. Bodies dropped one after another build the heap from the dropping: thickest where most land, sticks resting on the highest sticks beneath them, gaps under bridges.

`heapgen.heap_segments` uses it: sticks are built lying, dropped only where the heap has not yet reached its target height (a soft cap: sticks lean on the pile's edge), and only the STEM rests on things; twigs are soft, follow the stem rigidly and are clamped above the ground.

Lessons: sticks built pitched 50 degrees and then settled stack up to 8 m (build them lying and let gravity tilt them); letting twigs count as supports makes one tall twig lift the whole stick and the pile runs away; tie-breaks need a tolerance tied to the radius (a stick rolls up a little over its support) and a contact measure that is the SPREAD of supports, not their count.

Limits: a 2D height map has no caves, so nothing lies under another body; nothing slides or rolls after landing; no stick bending; no collision between twigs. Fitted to cut-brush piles. For rigid tumbling of whole objects use Blender's rigid body (`bfs/blender/bake_physics.py`).
