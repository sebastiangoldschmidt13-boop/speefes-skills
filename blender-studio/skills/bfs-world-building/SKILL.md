---
name: bfs-world-building
description: "Build block worlds (plains, forest, desert, snow, night clearing) with our own terrain and props, and use them as scenery behind any character. Use when a scene needs a world, terrain, a landscape or a Minecraft-style background."
---

# Blender Studio: world building

Seeded block terrain and simple props, all made by our own code, with a clear path so nothing stands between the camera
and the character. A world is a `.blend` used as stage scenery.

## When to use

- A shot needs a world behind the character, or a Minecraft-style setting.

## Steps

1. List and check presets: `python -m bfs.world list`, `python -m bfs.world check`.
2. Build: `python -m bfs blender run bfs\blender\build_world.py -- --preset minecraft-plains` (add `--sun instanced`
   for sun shadows). Each build takes the next version number in `projects\_worlds`.
3. Make a stage shot with it: `python -m bfs.world shot --base <stage.json> --report <world report.json> --out <new shot.json> --shot-size WS --angle eye-level --frames 1`.
4. Render with the stage renderer and look at the picture.

## Seen so far

- Terrain, trees, cacti, crates and the campfire read at a glance.
- A bright pool of key light sits at the character's feet in wide shots (blown out on snow). Without a sun the distant
  scenery is flat. The night scene is very dark. Trunks can sit right behind the head.

## Files

`bfs\world.py`, `bfs\blender\build_world.py`, `data\worlds\`, `bfs\tests\test_world.py`.

## Limits

- Multi-frame renders and camera moves with a world are not verified. The sky is one flat colour that also lights the
  scene.
