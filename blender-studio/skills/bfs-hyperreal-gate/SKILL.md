---
name: bfs-hyperreal-gate
description: "Check a built Blender scene against the four layers of a hyperrealistic still (scene, materials, light and camera, finish) and name each fault with the skill that fixes it. Use when the owner says hyperreal check, hyperrealistic check, hyperreal gate or check the hyperreal render, and before any photoreal sign-off of a .blend. It reads the file headless; it never judges the picture by eye."
---

# Blender Studio: hyperreal gate (layered check of a scene)

Run from `<blender-studio>`. Blender headless only. The four layers come in the order of the owner's article, as written in the vault note `06-Projects/Blender-Studio/Frameworks/Thinking-Framework.md`: 1 scene, 2 materials, 3 light and camera, 4 finish. A fault names its layer, its check, the detail and the skill that fixes it. Nothing here looks at a picture: what the eye sees is listed under `not_checked` and stays the owner's gate.

## Steps

1. Read the file: `python -m bfs.hyperreal check --blend <file.blend> --out <new report.json>`. It opens the file in Blender (read only, never saves it) and writes the facts to `projects\_checks\hyperreal\`.
2. Read the report. Exit 0 = no faults, 1 = faults, 2 = could not run (the log path is printed).
3. Fix each fault with its named skill, rebuild the scene as a new file version, and run step 1 again.
4. For the look, make a small render and look at it (`python -m bfs blender run <script>`), then run `bfs-photo-match` against the reference. The gate does not replace this.

## Commands

```
python -m bfs.hyperreal check --blend <file.blend> [--facts-out <new facts.json>] [--out <new report.json>]
python -m bfs.hyperreal judge --facts <facts.json> [--out <new report.json>]     (judges saved facts, no Blender)
python -m bfs blender run projects/HYPER/scripts/make_hyper_fixtures.py -- --good <new.blend> [--bad <new.blend>]
python -m bfs blender run projects/HYPER/scripts/glass_bounce_check.py -- --blend <file.blend> --outdir <NEW folder under renders\_checks\HYPER> [--composite]
python -I -m unittest discover -s bfs/tests -p "test_hyperreal.py"
```

## Checks

| Layer | Check | Fault when | Fix skill |
|---|---|---|---|
| 1 scene | units | not METRIC | bfs-scene-check |
| 1 scene | unit scale | scale_length is not 1.0 (one unit must be one metre) | bfs-scene-check |
| 1 scene | objects | no mesh objects | bfs-scene-check |
| 2 materials | no material | a mesh object has no material | bfs-pbr-materials |
| 2 materials | material without nodes | a material does not use nodes | bfs-pbr-materials |
| 3 light and camera | camera | no camera | bfs-stage-camera-light |
| 3 light and camera | depth of field | DOF is on with no focus object | bfs-stage-camera-light |
| 3 light and camera | light | no HDRI or environment image and no lights | bfs-photo-light |
| 3 light and camera | environment image | an environment texture has no image | bfs-photo-light |
| 4 finish | view transform | Standard (house value: AgX or Filmic expected) | bfs-edit-finish |
| 4 finish | no output node | the compositor has no Group Output node, so a composited render writes no picture | bfs-edit-finish |
| 4 finish | stacked effects | 3 or more finish effects in the compositor (house value) | bfs-edit-finish |

Notes (not faults): glass with fewer than 8 transmission bounces, HDRI-lit scenes, area lights under 0.05 m, texture maps over 4096 px, objects over 60 m, exposure off zero, material roughness at the extremes, and unreadable fields.

## House values (ours, not measured or sourced)

- `GLASS_BOUNCES_MIN = 8`: demoted to a note on 2026-12-06 (see evidence below).
- `TEXTURE_HEAVY_PX = 4096`, `HARD_LIGHT_SIZE_M = 0.05`, `EFFECTS_STACK_FAULT = 3`, view transform `Standard` as a fault. All in one place: `bfs/hyperreal.py`.

## Evidence (2026-12-06)

- Fixtures (`projects\HYPER\fixtures\`): `hyper-bad_v001.blend` gives 7 faults and 1 note; `hyper-good_v002.blend` gives 0 faults and 2 notes. Every planted fault is named. `hyper-good_v001.blend` is kept as a record: it has a compositor with no output node, so a composited render writes nothing.
- Unit tests: `test_hyperreal.py`, 19 tests, OK.
- Glass check on the good fixture, 2 and 12 transmission bounces, compositing off: mean brightness 0.16283 and 0.16292 (earlier run) and 0.19902 and 0.19910 (composited run). The two pictures look the same to the eye. The glass fault became a note because one scene showed no visible change; 8 stays unproven.
- Found by the tests: Blender 5.2 has no `CompositorNodeComposite`; the output is a Group Output node (`NodeGroupOutput`). A compositor without it writes no picture. The fault was added for that.
- Real scene, read only: `projects\MCLR\scenes\garage_v004.blend` (Blender 5.2.2) gave 1 fault (depth of field on CAM_hero with no focus object; a fixed distance of 5.82 m) and 12 notes. The DOF rule is strict: it also fires when a distance is set on purpose. Owner's call whether to keep it.

## Limits

- No picture is judged. The look, the reference match, the grain, the bokeh and the natural imperfections are on `not_checked`.
- House values are not sourced. Change them only with a render that shows the change.
- Facts come from the file as saved: a scene that builds its lights or camera with a script at run time is not seen.
- Needs Blender 5.2 (or 4.x with fallback names); older versions record unreadable fields rather than failing.

Part of the Blender Studio. Owner's rule: a Blender file alone does not count; every fault goes to the scene itself and is checked there.
