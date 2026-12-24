---
name: bfs-physics-materials
description: "Motion and surfaces for any model: jiggle springs, cloth and hair bakes, wind, waves on bone chains, water surfaces, and reflection presets (metal, glass, gloss, cloth, skin). Use when a part must wobble, drape, blow or wave, when a scene needs wind or water, or when an object must look shiny, metal or glass."
---

# Blender Studio: jiggle, surfaces and the framework

One set of tools for any model. Names come in on the command line or in a spec; numbers come from data files. The full
framework, with its limits, is the vault note 06-Projects/Blender-Studio/Frameworks/Secondary-Motion-and-Surfaces.

## When to use

- A part of a model must follow a driver with a spring: hair, a tail, a cape hem, a belly, a tuft.
- An object must look like a material: metal, chrome, glass, gloss, cloth, skin with a sheen.
- Light for any model: use the stage light presets (see the framework note), not a new tool.

## Steps

1. Jiggle: write a spec `bs.jiggle-spec.v1` (driver bone and axis; targets with bone, axis, preset, gain) under
   `data\jiggle\specs\`. Presets are in `data\jiggle\` (`hair-soft`, `hair-stiff-tuft`, `cloth-light`, `cloth-heavy`,
   `tail-whip`, `belly-jiggle`, `backpack-bounce`). Run `python -m bfs blender run bfs\blender\apply_jiggle.py -- --blend <file> --spec <spec> --out <new shot version>`.
2. Check the report: the driver range, each target's peak and `clamped_frames`. A target at its limit for many frames
   means the limit is too low or the gain too high.
3. Surface: pick a preset from `data\materials\`, then `python -m bfs blender run bfs\blender\apply_material.py -- --blend <file> --preset <id> --material <material name> --out <new shot version>`.
   Material names carry the character prefix (for example `CHR-001_pack`); the report lists what was set and what is missing.
4. Render and look. Reflection needs an environment; the stage world is flat, so a metal shows only that.

5. Cloth or hair: `python -m bfs blender run bfs/blender/bake_physics.py -- --blend <file> --mode cloth|hair --preset <id> --out <new shot version>`.
   Cloth: `--make-sheet W,H,NX,NZ --attach-bone chest` makes a sheet that hangs from a bone (top pinned), or `--object <mesh>`
   takes an existing mesh (its top edge is pinned). Hair: `--mode hair --object <mesh> --hair-above-z <m>` grows hair from the
   vertices above that height. The report gives the bake method, is_baked, the largest move per frame and any blow-up.

## Shading looks (any model)

- `python -m bfs blender run bfs\blender\apply_shader.py -- --blend <file> --out <new shot version> --look toon-3band[,rim-light] [--outline outline-black]`.
  Looks: `toon-2band`, `toon-3band`, `flat-pixel` (true colours only with the stage's `Standard` view transform),
  `soft-skin`, `rim-light`, `emissive-glow`; `outline-black` is separate. Textures are kept; `--look none` undoes it.
- Seen on the blocky character: toon and outline work (stray lines where boxes meet; open sheets get no outline).
  `rim-light` floods whole side faces on box models and `soft-skin` smears dark spots on gloves and shoes: do not use
  those two on blocks.

## Textures (any model)

- `python -m bfs blender run bfs/blender/apply_texture.py -- --blend <file> --assign "material=preset,..." --keep-colour --out <new shot version>`.
  Use `--preset <id>` with `--objects` or `--material` for one texture. Give absolute paths.
- Presets in `data\texturing` (wood, stone, brick, metal, cloth, leather, skin, concrete, sand, marble, pixel blocks).
- Existing UVs and painted images stay unless `--uv box|smart` or `--replace-base` is given.
- Seen: brick, leather, cloth, concrete and pixel grass read well; brushed metal goes dark in the flat world; wood,
  marble, sand, cobble and granite are weak. Render a close view before using one. Vault: `Frameworks/Texturing`.

## Wind and waves

- Wind on cloth or hair: add `--wind calm|breeze|gusty|storm --wind-seed <n> [--wind-scale <k>]` to the bake. The
  wind blows toward +Y (behind a character that faces -Y). Nothing collides unless `--collide` names a mesh, so wind
  toward the body would push cloth through it.
- Wind on bones: a jiggle spec whose driver is `{"wind": "gusty", "seed": 2}` (see `specs\blocky-tuft-in-wind.json`).
- Travelling wave on a bone chain: `python -m bfs blender run bfs\blender\apply_wave.py -- --blend <file> --wave flag-flap|tail-sway|rope-ripple --prefix tail --out <new shot version>`.
- Water surface (moving, as stage scenery): `python -m bfs blender run bfs\blender\build_water.py -- --preset calm-lake|open-sea --out projects\<...>\water.blend`.
- "Waves" here means these: a wave along bones and a water surface. A sound wave or a hand wave is a different tool
  (sound lab; the `wave-hand` clip).

## Rules

- No new file over an old one. Outputs go through `bfs.saveguard` (projects only).
- A jiggle target must not already have rotation keys; the tool refuses rather than add a second curve.
- Presets are house choices. Judge by eye before changing a number, and change the preset file, not the script.

## Files

- `bfs\physics.py` (spring maths, tested), `bfs\materials.py` (presets, tested), `bfs\blender\apply_jiggle.py`,
  `bfs\blender\apply_material.py`, `data\jiggle\`, `data\materials\`.

## Limits

- Rotation only, one axis per target. A target must be its own bone (the blocky backpack is not, so it has no spring yet).
- Cloth and hair are baked by bake_physics.py (cloth on a sheet or a mesh, hair on a particle system). The bake is checked by numbers, not by eye.
- Eevee reflections come from roughness, metalness and the world; no HDRI is shipped.
- Nothing here says what a model is made of: a spring on a bone is the same maths for hair, cloth and fat.
