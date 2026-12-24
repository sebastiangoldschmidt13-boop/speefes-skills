---
name: bfs-forest-realism
description: "The ordered recipe that combines every tool for matching a forest photo in Blender: decode the photo, fit camera and sun, build terrain, crooked trees with body and shadows, a settled brush pile, layered 3D textures, leaf litter to the far distance, haze for depth, sun and reflections, then score and fix by region. Use when asked to copy a reference photo of a forest, track or clearing as realistically as possible, or when a nature scene looks flat, empty or CGI."
---

# Blender Studio: the whole recipe for a hyper-real forest scene from one reference photo

Run from `<blender-studio>`. Blender headless only.

Run from `<blender-studio>`. Everything below exists and is tested; the FRST build script (`projects/FRST/scripts/build_frst_v019.py`) is the worked example.

1. **Decode the photo** (skills bfs-photo-decode, bfs-photo-fit): sun pixel, horizon, known sizes, camera model; `bfs.photofit`, `bfs.sunfit`. Write regions for what matters (`FRST_regions_v001.json`).
2. **Terrain** (`bfs.terrainfield`): a valley floor and banks; tread marks from the photo's pixels; a fine near tier (about 8 cm) under the camera and coarse tiers beyond; make the near tier wide enough that its edge is out of frame.
3. **Trees** (bfs-tree-character): `character` crooked, leaning, kinked, thick limbs, shadows ON; a canopy over the slope that crosses the top of the frame; clear tall trees from the sun lane so the track is lit; keep trunks away from the sun disc and from people and machines.
4. **Debris** (bfs-brush-heap, bfs-settle-physics): sticks dropped with gravity onto the pile; logs with 3D bark; about 500 sticks for a 1.2 m heap, fewer if it shades the track.
5. **Surfaces** (bfs-texture-stack, bfs-relief-3d): bake recipes OUTSIDE Blender; real displacement for mud and bark; trunk bark by box mapping; leaf-litter detail layer for banks and distance; darker, litter-covered steep banks (bank_dark).
6. **Ground cover to the far distance**: leaf litter near (60 to 90 thousand) and sparse leaves out to 90 m so the banks are covered, not smooth sand.
7. **Depth, light, reflection**: haze box (density about 0.004, anisotropy 0.5) lowers contrast with distance; sun at the fitted angle; wet mud patches near the camera only (they mirror the sky on far banks and turn them white); glints on wet patches; people and machine at the fitted places and sizes.
8. **Grade like a camera** (`bfs.photopost grade --clarity 0.5 --micro 0.4`): tone and colour match, grain, bloom, sun core.
9. **Measure and fix** (bfs-match-score, bfs-shader-lint): score the graded AND the raw render, with regions; read `bfs.diffmap`; check depth (`contrast_band_N`), the sun-and-shade patching (`ground_dapple`) and the glints (`ground_glint`); change one thing; repeat. `bfs.autotune` for global knobs last.

Mistakes this recipe already cost (do not repeat): a colour ramp stop past 1.0 silently collapsing; branches with shadows turned off looking like wires; trees on the sun line leaving the track in shade; a dense brush pile shading the track behind it; wet gloss on far banks turning them white; the near tier's edge showing as a wall; relying on the grade to hide a raw render that is wrong; Blender's Python having no Pillow (bake maps outside).

Honest limits: procedural everything; real photo textures and scanned leaves would help most and need the owner's yes to download; people are built figures, not scanned; no statistic replaces looking at the picture next to the photo.
