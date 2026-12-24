---
name: bfs-fur-texture
description: "Fur, hair-like coats and surface textures for any Blender Studio model: real strands (velvet, toy plush, long fluffy coat, curly wool, sleek combed coat, mane) that take their colour from the surface under them, follow the body parts when it moves, and leave eyes and mouths bare; procedural textures (wood, stone, brick, metal, fabric, leather, skin, pixel blocks) put on any model; and a check for soft, stretched or missing textures. Use when the user asks for fur, fluff, plush, a coat, wool, a mane, textures, materials that look real, or says a surface looks flat, plastic, blurry or stretched."
---

# Blender Studio: fur and textures

Run from `<blender-studio>`. Fur: `bfs\fur.py`, `bfs\blender\add_fur.py`, presets `data\fur\presets.json`. Textures: `bfs\texgen.py`, `bfs\blender\apply_texture.py`, presets `data\texturing\`.

## Rules

- Fur goes on what the user names. **Never on the owner's main character without being asked**; use a copy or a named version.
- Every change is a new file. Look at the picture before saying it works.

## Fur

1. `python -m bfs.fur list` and pick a preset.
2. `python -m bfs.fur add --blend <model.blend> --preset short-plush --out projects\<new>\fur.blend --picture renders\_checks\<new>\model.jpg`
3. **Look at `model_bare.jpg` against `model_fur.jpg`.** Eyes, nose and mouth must stay crisp. Materials named eye, nose, mouth, teeth, claw... are left bare by themselves; if the model names them otherwise, read `furred_materials` in the report and pass `--bare dark,pink` (words of the names).
4. `follow_miss_mm` must be near 0: the tool bends every bone and measures the strand roots against the bent surface.

| Preset | Look | Length |
|---|---|---|
| velvet | fuzz, suede, peach skin | 6 mm |
| short-plush | toy plush, felt animal | 18 mm |
| fluffy | long soft coat | 50 mm |
| wool | curly | 22 mm |
| sleek | combed flat, shiny | 35 mm |
| mane | long hanging locks (use with `--objects`) | 140 mm |

Options: `--scale` for big or small models (length, width and spacing together), `--strands` (cap, 60000), `--comb x,y,z` (which way it lies), `--objects`, `--seed`.

## Textures

- Make and apply: route `texture-model` (`apply_texture.py --preset <id>`): UVs are kept or box-made, tiles are sized per metre.
- Check: `python -m bfs.fur textures --blend <model.blend>` lists texels per metre, stretch and missing pictures; faults name what will look soft, smeared or pink. Small pixel-art skins are not called soft.

## Limits

- Fur follows rigid parts (blocky characters and animals). On a smooth skinned mesh the roots drift where bones blend: the tool says so.
- Strands are static in their part: no wind or secondary motion (see `hair-physics` and `wind-physics`).
- More strands cost render time and file size (40000 is about 2 MB). Tested on the blocky animal with `short-plush` only; the other presets are not rendered yet.
