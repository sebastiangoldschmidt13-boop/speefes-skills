---
name: bfs-detail-texture
description: "Give any model (character, prop or set file) finer surface detail while keeping its colours: cloth weave, leather grain, brushed and scratched metal, wood grain, stone, dirt and edge wear, with bump detail, chosen per material by name. Use when a model looks flat or one colour, or when the user asks for weave, grain, scratches, wear or more texture on an existing file."
---

# Blender Studio: detail texture

Run from `<blender-studio>`. Tool: `bfs\detail.py`, Blender side `bfs\blender\add_detail.py`, presets `data\detail\presets.json`, tests `bfs\tests\test_detail.py`.

## Steps

1. `python -m bfs.detail list` shows the presets and their name keywords. A material takes the preset whose keyword is in its name (longest keyword wins). Nothing matches: it is skipped and listed.
2. Write a NEW file (the input is only read):
   `python -m bfs.detail apply --blend <in.blend> --out <new .blend> [--preset <id>] [--strength 1.0]`
   `--preset` forces one preset on every material; use it when the names do not say what the material is.
3. Measure it: `python -m bfs.detail check --blend <new .blend>`. Exit 0 only when every check passes; skipped materials are listed, not failed.
4. LOOK: render it with EEVEE, and the input next to it (the detail shows in streaks and grain, not as a big change).

## Checks

| Check | Meaning | Limit |
|---|---|---|
| colour | the average colour moves by the multiplier's mean | the preset's tolerance, at most 3 % |
| detail | the material has the detail multiplier and bump | required |
| flat | the material has no texture and no detail | must be false |

The colour check reads the packed multiplier images from the saved file (their mean is 1 by construction, so the average colour is kept). It does not render and compare, so it cannot see a colour change from light.

## Limits

- The character's skins are matched as `skin-fine` (a mild default): the block character has only two materials, so a name cannot tell cloth from skin. Pass `--preset` or a different name when the look needs it.
- Detail is a 256 px field repeated across the object (generated coordinates); fine on props, coarse on a 1.8 m character. Look at it.
- Bump uses the same field as the colour, so the relief matches the colour pattern; it is not a scanned or hand-painted map.
- Alpha is never changed: a skin's over-layer keeps its transparency.
- Materials that already have a picture or colour keep it as the base; the detail multiplies it.
- Not checked: the average colour in a render, UV seams on the Generated coordinates, the look on every skin or material, and whether a preset suits the subject. Presets are our own starting values, not measured against real materials.
