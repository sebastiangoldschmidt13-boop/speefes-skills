---
name: bfs-pbr-materials
description: "Give Blender materials physically plausible values and check a whole scene against them with bfs.pbrdb: a database of 30 typical materials (albedo range, roughness, IOR, metal or not), starting Principled BSDF inputs with a wetness control, Fresnel F0 from IOR, the nearest database material to a colour, and a headless scan of every material in a .blend that names surfaces too dark, too white, blown, half-metal, mirror-smooth or emissive. Use when the user asks is this material realistic, why does it look fake or plastic, too dark, too bright, too shiny, what colour should bark, soil, mud, snow, steel or paint have, how does wet ground look, or before calling a photoreal scene finished."
---

# Blender Studio: physically plausible materials

Run from `<blender-studio>`. Blender headless only. Code: `bfs\pbrdb.py` (pure Python, tests `bfs\tests\test_pbrdb.py`), Blender side `bfs\blender\pbr_scan.py` (reads only), data `data\materials\pbr\photoreal_v1.json` (schema `bs.pbr.v1`). Part of `bfs-photoreal`; reflections and wet glare are in `bfs-reflections`, the machine's materials in `bfs-hard-surface-machine`.

## Commands

```
python -m bfs.pbrdb list
python -m bfs.pbrdb show soil_wet
python -m bfs.pbrdb scan --blend <scene.blend> [--out projects\<CODE>\check\pbr_vNNN.json]
```

`show` prints the entry plus `principled_dry` and `principled_wet`. `scan` opens the file headless, writes every Principled material's inputs to `--out` (default `projects\_logs\pbr_<stem>.json`), then prints the problems; exit 0 clean, 1 problems, 2 could not run.

## The database

30 materials: barks, moss, leaves, soils, mud, gravel, frost, ice, water, snow, concrete, asphalt, wood, two steels, gloss yellow paint, black rubber and plastic, glass, hi-vis and dark fabric, light skin, dry grass, rust (`list`). The file's own `basis`: typical ranges from general optics knowledge, **not measured by this studio and not tied to one source**. `albedo_hex` is an sRGB mid value; colours are handled in linear light, as Blender's Base Color holds them.

Helpers: `principled_inputs(id, wet=0..1)` (Base Color, Roughness at the middle of the range, or the low end for glass and water, Metallic 0 or 1, IOR, plus Transmission or Coat Weight where the entry has them); `wetness(rgb, amount)` multiplies a dielectric's albedo by 1 - 0.45 x amount (0.55 at full wet) and `principled_inputs` multiplies its roughness by 1 - 0.6 x wet; metals are not darkened. `f0_from_ior(n) = ((n - 1) / (n + 1))^2`; `nearest(rgb)` names the closest mid albedo.

| Number | Value | Source |
|---|---|---|
| Wet albedo | 0.55 of dry (test asks under 0.6) | `wetness`, test `test_wet_is_darker_and_glossier` |
| soil_wet dry / wet roughness | 0.55 / 0.22 | `show soil_wet` output |
| F0 water, glass | 0.02, 0.04 | tests |
| Brightest entry | snow_fresh | test |

## The rules the checker enforces (`limits` in the data file)

| Rule | Limit |
|---|---|
| Dielectric luminance | 0.02 to 0.9 (black paint is about 0.03, fresh snow about 0.9) |
| Blown channel | no channel above 0.95 |
| Metal base colour | it is the reflectance: every channel 0.3 or more |
| Half-metal | metallic between 0.05 and 0.95 without a metallic texture |
| Mirror | roughness under 0.05 on an opaque dielectric (glass and water may be smooth) |
| IOR | 1.0 to 2.5 for dielectrics |
| Emission | any emission strength on a surface is listed to confirm |

A linked Base Color (a texture) is **not judged**; a linked roughness is skipped; a linked metallic exempts the half-metal rule.

## The FRST scan

`projects\FRST\check\pbr_v003.json` scanned `FRST_scene_v003.blend`: 33 materials. The file holds the rows only, not the printed problems; applying `check_row` to those rows by hand gives three:

- `m_boots`: luminance 0.009, under the 0.02 floor.
- `m_dark_steel`: metallic 0.80, a half-metal.
- `m_reflective` (the worker's strips): metallic 0.20, a half-metal.

`projects\FRST\scripts\frst_machine.py` now has `m_boots` `#2b2b2b` (luminance about 0.024 by hand, just above the floor), `m_dark_steel` metallic 1.0 and `m_reflective` metallic 0.0. **No scan after the fix exists**: run `scan` on the next built scene before saying it is clean.

16 of the 33 materials have a textured Base Color and were not judged on colour, among them bark, leaves, grass, `m_paint_yellow` and `FRST_ground2`, whose roughness is linked too: the main ground surface was not checked at all.

## Lessons

- The scan found two half-metals (`m_dark_steel` 0.8, the 0.2 strip) that the builds had carried since at least v003; set metallic 0 or 1 and blend only at a masked worn edge.
- The first Principled node of each material is what is read: a second BSDF in a mix tree is not seen.
- Very dark dielectrics (boots at 0.009) sink to black under a strong sun; real black rubber is about 0.02 to 0.06.
- Do not wet an entry that is already wet: `principled_wet` of `soil_wet` has luminance about 0.0197 (by hand from the `show` output), under the checker's own floor. Use `soil_dry` with `wet=1` instead.
- `soil_wet`'s own hex is luminance about 0.036, below its stated 0.06 to 0.16 range; the database test allows 0.05 outside. Treat `albedo_hex` as a rough mid value.
- `principled_inputs` gives metals IOR 1.45 although the entries say 2.5; for a metal the base colour carries the reflectance.

## Limits

- A range is a plausibility check, not proof a material is right: a value inside it can still be the wrong colour for the photo.
- Textured colours, procedural ground shaders and image textures are not judged (half the FRST materials).
- Only Principled BSDF nodes are read; other shaders, volumes and mix trees are skipped.
- The wetness factors (0.55, 0.6) are the module's choice, not measured.
- Subsurface, sheen and coat strength are not checked.
