---
name: bfs-accessories
description: "Add real 3D accessories to a character (cap, hood, headband, glasses, scarf, sash, belt, cape, backpack, shoulder pads, wrist band) that are made in Blender, fitted to the body's own surface and kept on one bone so they move with it, then measured in rest and test poses. Use when the user asks for a cape, hood, belt, glasses, scarf, sash or any clothing or gear on a character, or to check that such gear is not sunk into or floating off a body."
---

# Blender Studio: accessories on characters

Run from `<blender-studio>`. Tool: `bfs\accessory.py`, Blender side `bfs\blender\add_accessory.py`, tests `bfs\tests\test_accessory.py`.

## Steps

1. `python -m bfs.accessory list` shows the items, their bone and texture.
2. Write a NEW character file (the source is only read):
   `python -m bfs.accessory add --character <blend> --item cape --item headband --colour 0.42,0.03,0.05 --out library\characters\<CHR-new>.blend`
   A `--colour` belongs to the `--item` before it. Sided items (`shoulder-pads`, `wrist-band`) make a left and a right piece.
3. Measure it: `python -m bfs.accessory check --character <new blend>`. Exit 0 only when every check passes. Read the lines it prints; it does not hide a failure.
4. LOOK: render it (EEVEE, not Workbench: Workbench does not show textures or bump). Front and back at least.
5. Use it in a set with `bfs.blender.figures.place("<avatar or path>", name, ...)`, or as a take's character when it keeps the same rig. The accessories are meshes named `ACC_<item>_<part>` with `bfs_part = "accessory"`, parented to one bone (parent type BONE).

## Checks

| Check | Meaning | Limit |
|---|---|---|
| bone | parented to the bone the item says | must match |
| texture | its material has a noise, voronoi, checker or image texture on colour or bump | required |
| sink | deepest vertex inside the body, at rest, head turned, arm and leg moved | 5 mm |
| float | closest vertex to the body | 1.5 cm |

## Limits

- Fitting uses the body's outermost surface (ray casts from outside), so a layered body (base and overlay) is measured on its outer skin. Pieces hug that skin to 2 to 12 mm, then get their thickness outward.
- A piece follows its bone exactly (checked against the skin transform), but the body's own blended joints do not move like one bone. Known: the cap on the block rig sinks about 1.2 cm when the head turns; the R15 cape meets an arm in the arm-and-leg pose by about 1.3 cm. `check` reports both as FAILED. Do not use those pieces in those poses without a fix.
- Roblox R15 has no neck and no chest: the scarf rides on the head and the chest items on the upper torso (stated in the report).
- The smooth humanoid (Rigify) needs its skin-weighted bones; it works for the items it has bones for.
- Not checked: cloth movement, self-collision between accessories, poses beyond the three test poses, the take's own animation (use `bfs-animation-guard`), and whether a piece looks right on every skin.
- Shapes are simple (domes, bands, sheets, boxes, tubes); a hood or cape is a shell, not cloth.
