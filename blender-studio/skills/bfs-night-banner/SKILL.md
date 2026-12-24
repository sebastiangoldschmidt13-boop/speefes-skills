---
name: bfs-night-banner
description: "Turn a Blender scene the owner edited by hand into one finished night hero still or banner: read what they changed (read-only audit of camera, moved objects, every emitter's colour and the lights that are on), fix what it flags (front lights that copied a red tail material), set or keep the camera, turn a character's head to the camera, thin out the venue lights for a cinematic look, colour the car lights with visible beams (haze, underglow), make the floor glossy, render at high quality, then grade and add anamorphic light streaks, a night colour grade and a radial zoom effect. Use when the user says they edited the blend or scene and wants it rendered, asks for a banner or wide shot, my head should look at the camera, turn some lights off, make the car lights purple or another colour and visible, glossy or reflective ground, zoomy or zoom effect, light streaks, or edit the image and the GFX."
---

# Blender Studio: night scene banner

Run from `<blender-studio>`. Blender headless only (`python -m bfs blender run`). Framework note:
`06-Projects/Blender-Studio/Frameworks/Night-Scene-Banner` in the vault. Reference build: SPRA
(`projects/SPRA/scripts/owner_wide_render_v002.py` and `finish_owner_wide_v002.py`), the only scene this has run on.

## Tools

| Tool | What it does | Tests |
|---|---|---|
| `bfs/blender/night_lookdev.py` (run it) | read-only audit to JSON: camera, emitters, lights on, objects moved against `--base`, warnings | `bfs/tests/test_night_lookdev_blender.py` (headless) |
| `night_lookdev` (import it) | `set_unlinked`, `emission_strength`, `is_volume`, `find_floor`, `head_look`, `thin_lights`, `aim` | same |
| `python -m bfs.nightfx finish` | streaks + night grade + zoom blur on a graded still; `--protect` boxes; `--small W H` copies | `bfs/tests/test_nightfx.py` |
| `python -m bfs.photopost grade`, then `projects/MCLR/scripts/post_cinematic_v001.py --zoom 0.0 --glow 0` | the grade and the cinematic pass before nightfx (the SPRA chain) | `bfs/tests/test_photopost.py` |

## Route: step, tool, proof

1. **Audit, read-only.** `python -m bfs blender run bfs/blender/night_lookdev.py -- --blend <edited.blend> --base <last saved> --out renders/_checks/<name>_audit_vNNN.json`. Proof: read the camera, what moved, and the warnings. Never write over the owner's file.
2. **Fix the flags.** Front lights that emit red get their own colour. Strengths that run through a Math multiply are changed with `set_unlinked`. Proof: run the audit again.
3. **Camera.** Keep the owner's camera unless they ask for a new one. Turn their words into x y z, yaw, pitch and lens. Proof: a 50 % preview, looked at.
4. **Head to the camera.** `head_look(rig, "Head", face_obj, head_obj, camera_location)`, capped at 80°. Proof: the face-to-camera angle before and after.
5. **Light design.** Use `thin_lights` to keep about a quarter of the venue lights, mostly over the subject, and give the off lenses a dark material.
   - Coloured car lights: strength, a low-beam spot and a small haze box in front (density around 0.018).
   - An underglow area light, invisible to the camera.
   - Re-aim the character's key, fill and rims from the camera side.
   - Proof: the preview. The beams show, and the frame is not milky.
6. **Floor.** `find_floor` from above the subject. It steps past haze boxes. Then roughness x0.75 and specular 0.6. Proof: the floor material is named in the report.
7. **Render.** Cycles OptiX at 4K: adaptive 0.005, 1024 samples, glossy 12, transmission 16, clamp indirect 12, OIDN with albedo and normal, 16-bit PNG. Proof: the render report JSON with its seconds. Keep free disk above 3 GB.
8. **Finish.**
   - `python -m bfs.photopost grade --in <8bit> --out <graded> --bloom 0.28 --bloom-threshold 0.68 --clarity 0.35 --micro 0.25 --vignette 0.26 --grain 0.012`.
   - Then the cinematic pass `python projects/MCLR/scripts/post_cinematic_v001.py --in <graded> --out <cine> --zoom 0.0 --glow 0` (darker top, split tone, glare; its own zoom and glow off). Then `python -m bfs.nightfx finish --in <cine> --out renders/<CODE>/<name>_3840x2160_vNNN.png --small 1920 1080`.
   - Proof: look at it at full size. The subject is sharp and sign text is not smeared (use `--protect x0 y0 x1 y1` if it is).
9. **Save and deliver.** Pack the blend and save it through `bfs.saveguard` to `projects/<CODE>/scenes/` as a new file. Then go to `bfs-final-folder`.

## Owner's yes

- Replacing the owner's own blend or a delivered file. The words "substitute it" or "delete the old one" count.
- Any publish, upload or post.

## Starting numbers (SPRA, one scene)

- **Venue lights:** 7 of 30 canopy lights on.
- **Car lights:** purple (0.62, 0.22, 1.0); LED 70, fog 60, projector 110; low beams 2600 W at 38°.
- **Character lights:** key 800, rims 650 and 380, fill 170.
- **Exposure:** -0.6.
- **Streaks:** 0.9 / 0.86.
- **Zoom:** 0.022 at centre (0.37, 0.60).

The streak and zoom numbers were tuned by eye over three tries. Say they are a starting point.

## Not covered

- A blocky Roblox avatar stays blocky. Realism comes from lighting and material detail, not a new model.
- Re-lighting changes every camera in the file. Older stills will not match it: say so in the README.
