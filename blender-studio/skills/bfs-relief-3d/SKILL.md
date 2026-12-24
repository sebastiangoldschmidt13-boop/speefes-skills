---
name: bfs-relief-3d
description: "Turn a baked height map into real geometry (vertices pushed along their normals) for logs, branches and ground patches, with UVs and the matching albedo, roughness and normal maps in Blender, so moss and clods cast shadows and catch low sun instead of looking painted. Use when a surface looks flat or painted at a low sun angle, when a normal map is not enough, or when a log or ground patch needs bark, mud or leaf relief."
---

# Blender Studio: real 3d relief from height maps: bark, mud and leaf litter that stand proud

Run from `<blender-studio>`. Blender headless only.

```
from bfs import geomtex                      # pure numpy
verts, quads, uv, normals = geomtex.cylinder_grid(rings, sides, length, radius_fn, wobble_fn, cut_slant=(0.5, dir))
verts = geomtex.displace_along(verts, normals, uv, height_map, amplitude=0.035, tile=(1.0, 1.5))
z = geomtex.displace_plane(verts, uv, height_map, 0.03, tile_m=1.4)        # a ground patch, world-space tile
# in Blender: bfs/blender/texmat.py  material_from_maps, mesh_with_uv, ensure_maps, height_array
# FRST example: projects/FRST/scripts/frst_detail3.py  (log3d, mud_relief) and build_frst_v015.py
```

A normal map only changes shading: silhouettes stay smooth and there are no cast shadows, and with this photo's sun at 18 degrees the missing shadows are what makes a surface look painted. Displacement moves the vertices, so moss stands proud and shades the bark, a leaf edge catches the sun and a tread ridge throws a shadow. The price is vertices: the grid must have at least two vertices across the smallest feature that matters (FRST logs: a vertex every 12 mm; the near mud patch: every 12.5 mm, amplitude 3 cm).

Height 0.5 is the undisplaced surface, so the amplitude is the full swing and the mean shape does not move. The closing quad of a ring needs u = 1 (not 0) in its face UVs or the texture runs backward across it; the map tiles, so the geometry seam stays closed. A ground patch fades its relief to zero over 0.6 m at its edge so it meets the flat tier around it without a step. Keep the normal map weak (0.5) on displaced surfaces: the geometry carries the big relief, the map adds the fine grain.

Detail transfer: `ground_material3(detail=(albedo.png, tile_m))` multiplies the procedural colour by the baked albedo divided by its own mean, so leaf and stone shapes in the colour match the relief built from the same recipe.

Limits: Blender's Python has no Pillow (bake with `python -m bfs.texstack` outside Blender first; `ensure_maps` tells you the command); about 600k vertices for the near mud patch is fine for a still, too heavy for an animation; leaves are relief of a flat stamp, not separate leaf objects.
