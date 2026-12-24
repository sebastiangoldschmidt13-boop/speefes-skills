---
name: bfs-matter
description: "Real-life hardness, density, stiffness, brittleness and liquid viscosity for Blender Studio, with a guardrail that holds the studio's tools and tagged set objects to them (float or sink, weight against hands, brittle things never stay bent). Use when the user asks about real-life material rules, hardness, density, weight, floating, or physics guardrails."
---

# Blender Studio: real-life material rules and their guardrail

Run from `<blender-studio>`. Blender headless only.

## Steps

1. Table: `python -m bfs.matter list` (a star marks values from memory), `show <name>`.
2. In set scripts tag objects: ob["bfs_matter"] = "wood"; when it applies ob["bfs_in_liquid"] = "water:0.80", ob["bfs_held"] = 1.
3. Check: `python -m bfs.matter check [--blend <set>]`; the standards gate runs it (matter-tools, matter-scene).
4. Exit 3 from a scene without tags means not run, never a pass.

## Limits

- Single typical values; no temperature, alloys or grain; bounce and carry limits are house values; untagged objects are not checked.
