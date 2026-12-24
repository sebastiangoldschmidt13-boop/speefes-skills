---
name: bfs-liquid
description: "Liquids and blood as real 3D shapes without a fluid simulation: splash, splat, pool, drip, pour, rain, trickle and a bent stream in takes; still shapes and layered glasses in sets; nine liquids whose densities and viscosities come from the material table. Use when the user asks for blood, water, dripping, splashing, pouring, liquid density or viscosity, layers in a glass, or bending a liquid."
---

# Blender Studio: liquids: splash, drip, pour, layers and bent streams

Run from `<blender-studio>`. Blender headless only.

## Steps

1. Liquids: `python -m bfs.liquid list`; a test picture: `python -m bfs.liquid preview --liquid blood --out renders\_checks\<new>.png`.
2. In a take: "vfx" entries (see `bfs\liquid.py` help): splash, splat, pool, drip, pour, rain, trickle, bend (points).
3. In a set script (headless): liquid_mesh.splat / pool / frozen / glass(name, at, radius, [("water", 0.3), ("oil", 0.1)]).
4. Real numbers: `python -m bfs.matter layers water:1 olive_oil:0.5`, `python -m bfs.matter spread honey --radius 0.35 --litres 0.5`.
5. Look at frames; run `python -m bfs.matter check`.

## Limits

- No merging, surface tension or wetting of moving things; mixing only changes colour and density.
