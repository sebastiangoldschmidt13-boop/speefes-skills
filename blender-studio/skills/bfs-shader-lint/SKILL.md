---
name: bfs-shader-lint
description: "Lint Blender material scripts and saved scenes for mistakes that give no error and a wrong picture: colour ramp stops past 1.0 that collapse, four-value colours, renamed Principled inputs that a helper ignores, ramps whose stops collapsed, stuck Map Range nodes. Use when a material does nothing, before judging a material by eye, and after writing any node-building script."
---

# Blender Studio: find shader script mistakes that fail silently

Run from `<blender-studio>`. Blender headless only.

```
python -m bfs.shaderlint SCRIPT.py [MORE.py ...]
python -m bfs blender run bfs/blender/node_dump.py -- --blend scene.blend --out dump.json
python -m bfs.shaderlint --dump dump.json
```

Rules: SL001 a ramp stop position outside 0..1 (Blender clamps ramp positions, so a ramp at 1.55 and 1.75 becomes two stops at 1.0 and the mask never turns on; use a Map Range node), SL002 a computed position that could leave 0..1, SL003 a ramp colour with the wrong number of values, SL004 `.position = c` out of range, SL005 stops that do not rise, SL006 an old Principled input name (Specular, Transmission, Clearcoat, Sheen, Subsurface, Emission were renamed in Blender 4; a helper that skips unknown names turns the typo into no effect). Dump rules: SD001 collapsed ramp, SD002 Map Range with From Min equal to From Max, SD003 a plain Mix with nothing on its factor at 0 or 1.

Why it exists: in FRST the moss on the logs never appeared for several renders because a ramp was built with positions 1.19 and 1.39 and silently clamped. The lint catches that pattern in the script, and the dump check catches it in a scene that was already saved. Exit code 1 when there is an error, 0 otherwise, 2 for usage problems.

Limits: it reads constants. A position computed only from variables cannot be judged (SL002 warns when a constant outside 0..1 is in the expression). It does not know whether a material looks right; look at a render.
