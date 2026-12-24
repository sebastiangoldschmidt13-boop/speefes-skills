---
name: bfs-measure
description: "Find where each body part of every character really is (world boxes), the boxes of figures by name, and what the take camera sees at screen points of the reference, so hands, marks and feet are placed by numbers. Use when a hand must reach a neck, blood must land on a chest or floor, a foot sinks or floats, or before any contact between two characters."
---

# Blender Studio: measure a built scene before placing things

Run from `<blender-studio>`. Blender headless only.

```
python -m bfs.measure parts --take <take.json> --frame 3
python -m bfs.measure boxes --take <take.json> --frame 3 --prefix SET_fig_held
python -m bfs.measure hits  --take <take.json> --frame 1 --points "0.12,0.75;0.66,0.36"
```

`parts` lists a box per body part (head, chest, forearm.R ...) for each skinned or shape-keyed mesh. `hits` throws a ray
through each screen point (0,0 is top left) and gives the object, the 3D place and the surface direction: put a splat there.
The take must be built first. Results are also saved in `projects/_logs/measure/`.
