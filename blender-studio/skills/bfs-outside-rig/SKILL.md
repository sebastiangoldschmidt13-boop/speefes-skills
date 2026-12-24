---
name: bfs-outside-rig
description: "Measure an outside character rig the owner supplied (a Roblox R15 or R6, a Rigify file): body height at rest with the control widgets left out, joint offsets against the Roblox R15 bone map, and the unit question (the file's unit scale against the studio's 1 stud = 0.28 m). Use when the owner asks for a rig's height, its proportions, whether a file is in studs or metres, or before a supplied rig is made a main model."
---

# Blender Studio: measure an outside rig

Run from `<blender-studio>`. Headless and read only: the file is opened, never saved.

## Steps

1. Pick the bone map. Roblox R15 names: `--map roblox-r15`. There is no R6 map yet (`data\proportions\bone-maps`); for an R6 the height can still be read, but the joints cannot.
2. Measure, leaving out the control widgets (their names start `WGT`, plus `WGT-ROT.003` and `WGT_TORSO.001`):
   `python -m bfs blender run bfs/blender/rig_proportions.py -- measure --blend <file.blend> --map roblox-r15 --preset r15-approx --ignore "WGT_Sphere,WGT_VIS_POLE,WGT_POLE,WGT_Hand,WGT_FK,WGT_LEG,WGT_TORSO,WGT_PELVIS,WGT_HEAD,WGT_PROPERTIES,WGT_ROOT,WGT_TORSO.001,WGT-ROT.003" --report projects\_checks\outside\<new>.json`
   (the blend goes in with `blender_run.run(..., blend=...)` from Python; the `python -m bfs blender run` form does not open a file.)
3. Read `sizing.height_m` and `sizing.meshes_measured`. Without the `--ignore` list the height includes the widgets and reads about 7.8 units: that number is wrong for the body.
4. Units: `unit_scale` in the report is the file's setting. A rig built in studs shows a height of about 5 in its own units (5.1 studs = 1.43 m at 0.28 m per stud). Compare with a Studio-built R15 measured the same way (CHR-004 reads 1.428 m). Say which reading holds; do not guess.
5. A body with several variants in one file (male, female, blocky) cannot be summed into one height. Ask the owner which variant to measure.

## Measured (2026-12-06)

- CHR-020 (owner's R15): 5.10 units, 15 body meshes, floor at 0. Report `projects\_checks\outside\chr020-measure_v002.json`. 5.10 × 0.28 m = 1.43 m, same as CHR-004.
- CHR-021 (owner's R6): not measured. Three body variants; bones in `projects\_checks\outside\chr021-bones.json`.

## Not verified

- The joint offsets in the report for CHR-020 are outside the preset tolerance on the upper arm and thigh (x) and the foot segment; they were not checked by eye.
- No R6 bone map yet.
