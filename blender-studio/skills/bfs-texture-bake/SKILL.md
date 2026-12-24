---
name: bfs-texture-bake
description: Bake colour, roughness, normal and ambient occlusion maps from a model's materials into PNG files. Use for game exports and for turning procedural materials into textures.
---

# Texture bake

Bake colour, roughness, normal and ambient occlusion maps from a model's materials into PNG files.

## Run

The script is `tools/bake.py` in this skill's folder. It needs Blender 5.2 and never overwrites a file.

```
blender -b --factory-startup --python-exit-code 1 -P tools/bake.py -- --in unwrapped.blend --outdir maps --size 1024
```

Read the line that starts with `RESULT`: it is JSON.

## What you get

It stops if one of the PNG files is already there.

One PNG per object and map. `single_colour` says a map came out flat, which is normal when the material has no detail of that kind.

## Steps

1. Run it on the owner's file with the settings above.
2. Check the numbers in `RESULT`, then look at the result itself before saying it is good.
3. Change one setting at a time and write to a new file.

## Limits

Needs UVs and materials. Bake on the UVs the textures were made for: after `bfs-uv-unwrap --replace`, image textures no longer fit and the bake comes out scrambled. Overlapping UVs bake over each other. There is no high-to-low cage bake.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. What you make is yours.
