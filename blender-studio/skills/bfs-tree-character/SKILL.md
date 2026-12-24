---
name: bfs-tree-character
description: "Grow bare trees whose trunks are not ruler-straight: lean toward the light, bend, kink where a limb died, with limbs and branches thick enough to read as solid and to cast shadows, and measure trunk straightness as numbers. Use when a forest looks like a row of identical straight poles, when branches look like thin lines floating in the sky, or when trees must match the lean and crookedness of a reference photo."
---

# Blender Studio: crooked, leaning trees with limbs that have body and cast shadows

Run from `<blender-studio>`. Blender headless only.

```
from bfs import treegen
t = treegen.grow(seed, height=24.0, crook=0.7, lean_deg=9.0, lean_dir=1.2, kinks=2, thick=1.3)
treegen.trunk_stats(t)   # sinuosity, max_deviation_m, lean_deg, kinks, sharpest_turn_deg
# Blender (projects/FRST/scripts/frst_lib.py):
L.plant_trees(col, bark, rect, seed, character={"crook": (0.2, 0.9), "lean": (0, 10), "kinks": (0, 3), "thick": 1.3}, twig_boost=1.8, twig_min=0.005)
```

Pure numpy (tests `bfs/tests/test_treegen.py`). With no options a tree is exactly what it was before (the character draws use their own random stream). `crook` 0..1 widens the sway and adds slow bends in two directions; `lean_deg` tilts the whole trunk toward `lean_dir` (radians from +x) and lets it straighten a little as it rises (about 0.4 percent per segment: more than that cancels the lean); `kinks` adds sudden 5 to 12 degree bends in the lower four fifths; `thick` multiplies limb and branch radius (trunk unchanged). `plant_trees(character=...)` gives every variant its own crook, lean direction and kink count, so no two trunks are alike.

What the photo showed (the owner's note): trunks are not plumb, and branches are not wire. FRST v042: straight trees scored 70.7, crooked, leaning, kinked trees with thick limbs 72.8 with the same lighting; one tree arching across the sun gap changed the picture from a pole forest to a forest.

Branches need body and must cast shadows. The `thin_shadow` shortcut (twigs that cast no shadow, to let the sun reach the ground) was a mistake for the look: branches then read as floating lines. Keep shadows on and keep the ground lit by clearing trees from the line between the track and the sun (`in_sun_lane` in the FRST build script) and by thin shadows being soft anyway (a 0.5 degree sun makes a 20 cm penumbra at 20 m, so branches under about 5 cm leave only a faint shadow).

Limits: the trunk is one chain; no buttress roots, no dead stubs, no bark scars as geometry (the bark maps carry those); lean and kinks are random, not fitted to the individual trunks in the photo. Check the look: compare crops, then `bfs.matchscore` (edge bands) and `bfs.diffmap`.
