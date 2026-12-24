---
name: bfs-custom-build
description: "Make anything in Blender that no studio tool covers yet (a spaceship, a creature, a room, a special effect, a new kind of animation or render) by writing a headless Blender script from the studio's safe template and checking the picture. Use when the request is new or unusual, or the router finds no matching route."
---

# Blender Studio: custom build

The way to make anything. Run commands from `<blender-studio>`.

## Steps

1. Check first that no tool does it: `python skills\bfs-master\tools\plan.py match "<the goal>"`. Reuse tools for any part they cover (characters, rigs, faces, animation, looks, camera, render).
2. Copy `bfs\blender\custom_template.py` to `projects\<CODE>\scripts\<what>_v001.py`.
3. Write the new thing in `build()`. Helpers: `material`, `obj`, `box`, `ball`, `rod`, `key`, `preview`; the rest is `bpy`. Look enum names up from `bl_rna` instead of guessing; look shader nodes up by type.
4. Run it: `python -m bfs blender run <script> -- --out projects\<CODE>\<what>_v001.blend --preview renders\_checks\<what>_v001.png` (add `--open main:minecraft` to start from a character).
5. Read the log if it fails; open the preview picture and look at it before saying it works. Fix and use the next version number.
6. Render shots with the stage (`bfs-stage-camera-light`) once the object is right.
7. Used twice? Make it a real tool: move it into `bfs\`, add a unit test, a route in `routes.json` and a note.

## Rules

- Headless only (`python -m bfs blender run`). Never the open Blender or a live-Blender connector.
- Save only under `projects\` or `library\`, never over a file; pictures under `renders\`.
- No downloads, uploads or publishing without the owner's yes. Voices and sounds come from our own tools.
- Check the quality of what you made (`python -m bfs.qa <file>`), then let the owner judge the look.

## Limits

- A script you wrote is untested until you ran it and looked at the result.
- Very large simulations can run long: set `--timeout` and keep the disk above 3 GB free.
