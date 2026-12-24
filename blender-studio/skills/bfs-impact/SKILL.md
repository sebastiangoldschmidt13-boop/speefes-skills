---
name: bfs-impact
description: "Hits with real physics for animation: bounce, knockback, recoil, dents, bending that springs back or stays, and metal tearing, wood splintering or glass shattering into pieces that fall, keyed onto an object in a new .blend, plus recoil, shake and flinch curves. Use when the user asks for impact, recoil, bending, breaking, shattering, dents, knockback or camera shake from a hit."
---

# Blender Studio: impacts, recoil, bending and breaking

Run from `<blender-studio>`. Blender headless only.

## Steps

1. Numbers: `python -m bfs.impact collide|strike|recoil ...`.
2. Curves per frame: `python -m bfs.impact curves --kind recoil|shake|flinch --size <m> --fps 30`.
3. Animate an object: `python -m bfs.impact animate --blend <set> --object <name> --material glass --striker steel:1.5:14 --frame 24 --at 0.55 --out projects\<new>.blend`.
4. Still shapes: `python -m bfs.bend apply ...` and `python -m bfs.bend preview --angle 45 --out renders\_checks\<new>.png`.
5. Render the frames around the hit and look.

## Limits

- First estimates for animation: no stress waves, no shape detail, house values for strength and bounce.
- Broken pieces do not collide with each other; they fall to a floor height.
