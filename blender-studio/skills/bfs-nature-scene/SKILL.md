---
name: bfs-nature-scene
description: "Build a natural outdoor set in headless Blender from our own code: a valley height field with a flat working track, ruts and machine tread imprints, procedural bare trees with levels of detail and linked copies, Poisson scatter with spacing and allowed-area rules, and ground cover (leaf litter as geometry, sticks, a brush pile of cut branches, mossy logs with cut faces, a fallen trunk), with trees kept out of the sun and off the subject. Use when the user asks for a forest, woods, trees, a valley, a ravine, a forest track or path, mud, leaves on the ground, logs, a brush pile, nature, landscape or terrain, photoreal or matched to a photo."
---

# Blender Studio: nature scene (terrain, trees, scatter, ground cover)

Run from `<blender-studio>`. Blender headless only. Pure-numpy tools: `bfs\terrainfield.py`, `bfs\treegen.py`, `bfs\scatter.py` (tests `bfs\tests\test_terrainfield.py`, `test_treegen.py`, `test_scatter.py`). Blender side: `projects\FRST\scripts\frst_lib.py`, used by `build_frst_v005.py`. Part of `bfs-photoreal`.

```
python -m unittest discover -s bfs\tests -p "test_terrainfield.py"
python -m bfs blender run projects/FRST/scripts/build_frst_v005.py -- --out <new .blend> --png <new .png> [--w 450 --h 800 --samples 128 --trees 1 --seed 5 --leaves 120000 --twigs 2500 --slope 0.02]
```

Run the tests the same way with `-p "test_treegen.py"` and `-p "test_scatter.py"`.

Outputs are NEW files, absolute or repo-relative (a relative path given straight to Blender lands in Blender's working folder).

## Terrain (`bfs.terrainfield`)

Axes: x right, y up the valley, z up, metres. `height(x, y, p)` = two banks (left 0.62, right 0.75 rise per metre, curve 1.12, capped 55 m) round a floor that narrows from 7 m half width, plus fbm noise; a soft-edged track (half width 2.3, blend 2.2) is flattened in with two ruts (gauge 1.8, depth 0.07). Everything follows the seed (11). `tread_imprint(x, y, tracks, pad=0.09, width=0.42, depth=0.022)` gives chevron track marks along given centre lines, to subtract on the near ground. `slope_degrees` and `ray_hit` serve the scatter rules and pixel placing.

Blender side, `frst_lib.terrain_tiers`: nested grids, each coarser one sunk under the finer one. FRST: near (-12..12, -3..28) step 0.08 m, mid (-60..60, -8..110) step 0.5 sunk 0.04, far (-200..200, -20..300) step 3.0 sunk 0.25. The tread patch is its own grid (-1.6..4.2, 2.4..9.5) at 0.011 m with the imprint times 1.6 cut in, 1.5 mm above the ground, and an `imprint` colour attribute that darkens `ground_material2` in the marks. `lower=(-1.6, 4.2, 2.4, 9.5, 0.06)` drops the near tier 6 cm under the patch.

## Trees (`bfs.treegen`)

`grow(seed, height, lod, trunk_radius=None, crown_start=0.42, max_segments=2400)` returns segments with start, end, two radii, order (0 trunk, 1 limb, 2 branch, 3 twig, 4 fine twig) and parent. Limbs start at 42 % of the height, spread by the golden angle, leave steeper higher up; children are thinner than their parent and every segment tapers. It grows breadth first, so the segment cap drops the finest twigs first, never the trunk. LOD: 0 keeps orders to 4; 1 to order 3 with 1.6 times longer segments; 2 to order 2 with 2.6 times. A 22 m tree has more than 250 segments (test). `branch_pile(seed, count)` gives cut branches lying along +x; `merge` joins skeletons. Added after stage E (not described further here): a second leader in about 55 % of trees (forking at 50 to 68 % of the height), a slowly turning trunk sway, a flared foot, a small random tilt per planted tree, `near_open` spacing round the camera, and `sapling(seed, height)` (a slim young tree, at most 420 segments).

`frst_lib.plant_trees`: grows a few variants (9 by default, 16 to 29 m), each at two LODs, hides the sources and places **linked copies** (new objects sharing one mesh) at Poisson points: radius 2.7 m, opening up to 2.2 times higher up the banks, nowhere steeper than 58 degrees, LOD switch at 55 m, scale 0.85 to 1.2. Tubes have 4 sides. Far layer: 6 variants, 18 to 32 m, spacing 4.2, LOD 2 only, outside the near rectangle.

Keep-outs (`build_frst_v005.py`): `hides_sun` projects 14 points up each trunk and drops the tree if one lands within 95 px of the sun pixel; `hides_target` drops a tree whose trunk crosses one of two pixel boxes (520..640 x 900..975 with a distance of 17 m, 600..770 x 710..880 with 45 m; the code comment calls them the machine and the worker) while standing nearer than that distance plus 4 m; `keep_clear` keeps the valley floor (`on_floor`: within the floor half width plus 0.5 m, for y < 90) and 4 m round the camera empty.

## Scatter (`bfs.scatter`)

`poisson(rect, radius, seed, accept=None, radius_fn=None, k=24, max_points=200000)`: Bridson disc sampling. Any two points are at least `radius * max(m(p), m(q))` apart, where `m = radius_fn(x, y)` (1 or more; 2 halves the density there). `accept(x, y)` is called once per candidate point, so keep it cheap: `plant_trees` caches the slope test on a 2 m grid. After the active list empties it searches the area again (1500 tries) so a sparse patch next to a dense one is still filled. `jitter_scale`, `yaw_angles`, `nearest_distance` for sizes, turns and checks.

## Ground cover (`frst_lib`)

| Piece | How | FRST numbers |
|---|---|---|
| leaf litter | one mesh; each leaf an 8-point outline fan, curled ends, tilted to the slope; colour per leaf in the `leaf_color` attribute; more leaves near the camera | 120000 leaves, about 2 to 8.5 cm long (log spread, many small), falloff 13 m, none within 0.5 m of the tread lines |
| twigs | one mesh of 4-sided tubes lying on the terrain | 2500, 0.12 to 0.7 m (some 2.2 times longer), radius 2.5 to 9 mm |
| brush pile | `treegen.branch_pile` kinds thrown over a region, mostly lying, lifted up to 1.3 m near its middle, 3-sided tubes | 420 branches in (-9..-0.5, 10..27), 8550 segments |
| logs | `log_mesh`: lumpy tapering cylinder (28 rings, 22 sides), flat cut cap in slot 1 with ring grain (`cut_wood_material`); bark with moss on up-facing sides | 3.4 m r 0.24 and 3.0 m r 0.21, moss 0.4, cut ends placed at photo pixels |
| fallen trunk | `log_mesh` with 60 rings across the right slope, carried 4 m past its last pixel | radius 0.2 |
| ground shader | `ground_material2`: three-scale soil noise, pebbles, flat leaf colour, wet patches (rougher dry 0.92, wet lower), frost glints | frost 0.5 |

## Performance (measured, OPTIX, 900 x 1600, 160 samples)

| Scene | Render | Whole run | Source |
|---|---|---|---|
| stage B: 474 + 917 trees, 42000 leaves | 7.8 s | 18.5 s | log `20261204-133750...` |
| stage E: 451 + 917 trees, 120000 leaves, 8550 brush segments, machine | 8.5 s | 20.5 s | log `20261204-135114...` |
| blockout, 450 x 800, 96 samples, 662 plain trunks | 1.3 s | 9.0 s | log `20261204-133248...` |

Going from 42000 to 120000 leaves moved the render from 8.1 to 8.3 s (stage E v001 against v002 logs). The trees are linked copies of 9 + 6 variant meshes at two LODs; their cost against unlinked copies was not measured.

## Lessons

- The noise lattice must be built once per seed (`functools.lru_cache` on `_lattice`): the first blockout run took 94 s, later ones about 9 s. The builder put the uncached cost at about 20 times (unverified).
- The near ground tier covered the tread imprint until it was lowered 6 cm under the patch (the builder's account; the fix is `lower` in `terrain_tiers`, with the patch 1.5 mm above the ground). Two surfaces at almost the same height: always sink the one that must not show.
- Leaves bury tread marks: exclude a band round the track lines (`near_tracks`, 0.5 m).
- A sun gap must cover the whole trunk, not its foot: `hides_sun` tests 14 points up the height.
- In the same-crop sheets (`renders\_checks\FRST_ground_compare_v004.png`, `FRST_full_compare_v001.png`): the leaves read as flat chips of one size, the tread patch shows as a lighter rectangle with a hard edge, the logs render almost black with little moss, the trunks are too straight and parallel, and long straight brush branches cross in front of the machine. Stage D's top band holds about a fifth of the photo's edge density (0.047 against 0.246): the crowns lack fine twigs.

## Limits

- All PARAMS and shader values are starting values fitted by eye to one photo.
- `hides_sun` and `hides_target` test points on the trunk line only; crown branches can still cross the sun or the subject (not checked).
- The two `hides_target` boxes and distances were not checked against where the machine and the worker stand in the photo.
- One tree species shape (a beech or ash in winter); no leaves on trees, no evergreen, no grass, no moss as geometry.
- The tread patch is a fixed rectangle; its edge blend into the ground is not solved.
- The gauges differ: 1.8 m ruts, 1.85 m imprint offset, 1.58 m machine track centres.


## Round 2 additions (2026-12-04)

- `plant_trees` takes `max_segments` (finer twigs), `vary_crown` (crown height varies per variant), `twig_boost` and `twig_min` (twigs thick enough to show as dark one-pixel lines at 20 m), and `density`. A tree must not stand over the sun gap: the check uses its trunk samples only, so a leaning trunk can still cross the sun; widen the clear radius or move the seed.
- Brush piles: use `bfs.heapgen` (`brush_heap` in `frst_detail2.py`), about 500 sticks for a 1.2 m pile; denser piles shade the ground behind them.
- Ground: `ground_material3` (mud, leaf-litter cells, wet patches that fade with distance, dark pressed tread via the `imprint` colour attribute, distance gain so far slopes are lighter). Wet gloss on far banks mirrors the sky and turns them white: fade it with distance.
- Logs: `log_mesh2` (110 rings, 64 sides, slanted saw cut, scars) and `log_bark2` (lichen, patchy moss). Still smooth: real bark relief and broken ends are not built.
