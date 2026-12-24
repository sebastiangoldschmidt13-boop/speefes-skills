---
name: bfs-eyes
description: "Get character eyes right in Blender Studio: the white, coloured iris, black pupil and glint fit each other and move as one eye, pupil a third of the iris, gaze by the pupil inside a still iris, full blinks with a lash line, timed blinks in a take, measured on the real mesh with a checker and pose pictures. Use when the user says the eyes or pupils are too big, off, move wrong, show gaps, do not blink, or when a new character or face is made."
---

# Blender Studio: eyes

Run from `<blender-studio>`. Rules: `bfs\eyes.py`. All ratios are widths.

| What | Range | Target |
|---|---|---|
| Iris to the whole eye (white included) | 0.45 to 0.72 | about 0.6 |
| Pupil to iris, as built | 0.30 to 0.42 | **0.36**, about a third |
| Pupil to the whole eye | 0.15 to 0.30 | about 0.22 |
| Glint to pupil | 0.2 to 0.55 | 0.3 |
| Pupil off the iris centre | 0 to 0.12 of the iris | 0 |
| Pupil to iris while moods change it | 0.26 to 0.46 | |

House values for stylised faces. The owner rejected 0.5 as too big (2026-11-30).

## Steps

1. Check a character, always with the picture:
   `python -m bfs blender run bfs/blender/eye_check.py -- --blend main:minecraft --map main:minecraft --render renders\_checks\<new>\eyes.png`
   The log line `BFS_EYE_CHECK` must say `"ok": true`. Look at the picture.
2. Wrong size: rebuild the face parts with `bfs/blender/add_face_parts.py ... --parts brows,lids,pupils,mouth --pupil-size 0.36` (the default). `--pupil-size` is a share of the iris's shorter side; `bfs.eyes.pupil_size_for(width, height)` gives it for a wide iris.
3. Make it the main character: `python -m bfs.models promote --blend <parts.blend> --map <face map> --target minecraft` (the old version stays in the library).
4. On a finished scene, check the animated range too: run `eye_check.py` on the scene file with `--report`; `animated` times the built ratio must stay inside the animated range. `apply_mood.py` holds it there for characters built with the ratio stored on the rig.
5. Close-up shots: look at both eyes at the real shot size. Equal pupils, centred, the glint on the same side.

## Movement and blinking

Check every pose: `python -m bfs blender run bfs/blender/eye_check.py -- --blend main:minecraft --map main:minecraft --motion yes --render renders\_checks\<new>\pose.png` writes one picture per pose (looking each way, half and fully shut) and `BFS_EYE_MOTION` must say `"ok": true`. Look at the pictures.

- Painted eyes: the iris stays on its painted place; looking moves the pupil and glint inside it (`--gaze pupil`, the default; armature `bfs_gaze`). Moving the whole iris dragged the colour onto skin and hair, which the owner noticed.
- Lids: see `bfs-eyelids` (the face's own skin tone, cut to the eye that shows, checked on pictures with `python -m bfs.lids check`).
- Timed blinks in a take: `"blinks": [{"t": 1.8}, {"t": 8.7, "slow": true}]` (random mood blinks are then off). The build report lists each blink and `full`. About 15 to 20 a minute reads natural; put one on arrival at a face and a slow one before a big hit.

## Not covered

Dot eyes (a near-black eye that is its own pupil) and glowing eyes have no separate iris to compare with. Looks are judged by the owner.
