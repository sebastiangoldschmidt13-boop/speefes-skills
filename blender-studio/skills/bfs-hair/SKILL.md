---
name: bfs-hair
description: "Style Blender Studio's real strand hair: length per region, type 1a to 4c, density, strand thickness, parting, sweep, volume, where the hairline begins and its shape, gel, wax, spray or wet, physics, and a check of what was really grown. Use when the user asks about hair length, type, density, hairline, parting, gel, volume, hair that looks wrong, or the seam between scalp and hair."
---

# Blender Studio: hair length, type, density, hairline, styling and physics

Run from `<blender-studio>`. Blender headless only.

## Steps

1. Options: `python -m bfs.hairstyle options`. Put them in the look's "hair" block.
2. Check before building: `python -m bfs.hairstyle check <looks>` (lengths in cm, count, scalp covered, eyes clear, parting shows, volume shows, hairline where asked).
3. Build: `python -m bfs.cast make <name>`. Physics demo: `python -m bfs.groom demo --character <name> --out renders\_checks\<new>`.
4. Seam: `python -m bfs.surfaces seam --character <name> --out renders\_checks\<new>`; apply the printed gain to hair.scalp_gain.
5. Look at close-ups. Set figures hang their hair for the pose (groom settle); moving actors need groom_mesh.apply_frame in the render.

## Limits

- Strands do not collide with each other; no wind turbulence; takes do not yet simulate a moving actor's strand hair in the build step.
- Real hair counts are far higher than rendered; density compares with the style's own.
