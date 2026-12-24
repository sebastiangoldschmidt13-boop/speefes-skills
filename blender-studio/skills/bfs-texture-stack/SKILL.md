---
name: bfs-texture-stack
description: "Combine several textures into one realistic surface by letting physical rules place each layer (moss where water collects and faces the sky, leaves on top of soil, wet mud darker and glossier, cracks in bark) and bake albedo, roughness, height, normal and AO maps. Use when a surface looks flat or repeated, when a material needs moss, mud, leaf litter or bark that behaves like the real thing, or when you need tileable maps for Blender or Roblox."
---

# Blender Studio: layered textures placed by physical rules, baked to pbr maps

Run from `<blender-studio>`. Blender headless only.

```
python -m bfs.texstack --list
python -m bfs.texstack beech_bark --out FOLDER --prefix bark_v1 --size 1024 --seed 5
python -m bfs.texstack RECIPE.json --out FOLDER
```

A recipe (`data/textures/stacks/*.json`, schema `bs.texstack.v1`) is a macro height field plus layers. Each layer has a colour ramp driven by its own tone noise (or shapes), a roughness range, its own height detail, and a MASK. The first layer is the base. Masks are rules on the macro height and its derivatives: `concave` and `convex` (pits collect, ridges wear), `wet` (low places), `up` (faces the sky), `slope`, `height`, `noise` (scale may be [rows, columns] for streaks; `ridged` for cracks), combined with `mul`, `max`, `invert`. Layers blend by HEIGHT: each layer's score is its own height plus its mask and the top score wins with a soft edge of `blend_depth`, so moss sits in the bark's pits and stops at its ridges and leaves lie on soil with soil showing between them.

Layer shapes: `cells` (Voronoi plates), `stamps` of kind `leaf` (pointed, midrib dent, curl), `pebble` or `twig`, painter's order with heights so later ones lie over earlier ones. `macro.wrap` is true when the top row faces the sky, or "u" for a tile wrapped round a log (u around it, sky at u = 0.25, matching `bfs.geomtex.cylinder_grid`).

Physics on the height field: `thermal_erosion` (steep material slides until slopes are under the talus; mass conserved), `wetness` (water collects in low places), `curvature`, `ambient_occlusion`. Maps tile, so one bake covers any area. House recipes: `beech_bark`, `forest_mud`, `leaf_litter_slope`.

How it was used (FRST): baked `mud_v1` and `bark_v4` into `projects/FRST/textures`, applied by `bfs/blender/texmat.py` (UV for logs, world box mapping for ground) and as real geometry by `bfs.geomtex` (see skill bfs-relief-3d). Blender's Python has no Pillow, so BAKE OUTSIDE BLENDER first; `texmat.ensure_maps` raises with the exact command when a map is missing.

Limits: recipe colours are house values fitted by eye to one winter forest; a stamped leaf is a flat shape with a dent and curl, not a scanned leaf; moss amount is set by mask thresholds and needs a look (too little reads as specks, too much as a green carpet: the photo's logs sit between). Statistics cannot judge it; look at a close-up render.
