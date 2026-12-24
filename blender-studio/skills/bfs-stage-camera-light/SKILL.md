---
name: bfs-stage-camera-light
description: "Set up a Blender Studio shot's camera and lights from the presets: shot size, lens, camera move, three-point lighting rigs, exposure, and headless Blender test renders with measured checks. Use for camera placement, framing, lighting, a test render of a shot, or comparing two looks side by side."
---

# Stage: camera and light

The stage turns a shot description into a camera, lights and a per-frame plan, then renders it headless in Blender and measures the picture. The measurements catch faults. Whether a frame looks good is the owner's call.

## When to use

- A shot needs a camera: shot size, lens, a move, a framing check.
- A shot needs lights: a named rig, its power, its colour temperature.
- A test render is needed, or two looks must be compared.

## Steps

1. Write the shot JSON, schema `bs.shot.v1`. The fields and defaults are in the docstring of `stage\shot.py`. A style in `data\styles\` supplies the lens, the shot size and the rig unless the shot overrides them.
2. Resolve the plan without Blender: `python -c "from stage import shot; ..."` (see the docstring). The plan lists the camera, the lights and the keys per frame.
3. Render headless. The Blender path is `C:\Program Files\Blender Foundation\Blender 5.2\blender.exe`. Command: `blender.exe --factory-startup -b --python stage\blender\stage_apply.py -- --shot <shot.json> --out <dir>`. It writes PNG frames and `stage_report.json`.
4. Measure: `stage.imgstats` gives mean luma, percentiles and the dark share. `stage.proof` renders the standard six proof shots; `stage.proof_characters` renders one frame of each library character.
5. Read the numbers in the report. Look at the frame yourself before saying anything about the look.

## Cinematic moves, living light and focus

Add to the shot JSON (data in `data\cine`, checked by `check_data.py`):

- `"cine": "<recipe>"` for a whole look: `hero-reveal`, `horror-creep`, `campfire-talk`, `storm-strike`,
  `realisation`, `chase`, `arrival`. The shot's own settings win.
- `"cine_move": "<move>"` or `{"id": ..., "amount": 0.5}`: `orbit-left`, `orbit-right`, `orbit-full`, `push-in`,
  `pull-back-reveal`, `crane-up`, `crane-down`, `hero-rise`, `dolly-zoom`, `dutch-roll`, `whip-pan`, `tilt-up`,
  `handheld`, `handheld-panic`. Moves never take the camera below 0.45 m.
- `"light_fx": [...]`: `campfire-flicker`, `torch-flicker`, `lightning` (give `at_s`), `alarm-pulse`, `lights-up`,
  `lights-down`, `turn-red`.
- `"focus": {"fstop": 2.0}` or a rack `{"rack": [{"t": 0, "depth_m": 2}, {"t": 1, "depth_m": 0}]}` (0 is the face).
- `"motion_blur": true`, `"glow_halo": true` (only emitting things bloom).

Seen on renders: orbit, hero rise, storm strike with lightning work; strong blur leaves a faint halo at silhouettes.
A `cine_move` replaces `movement` and its handheld style.

## Rules this skill keeps

- Exposure: the default is `auto-key` (the key is set so a white card reads 1.0). Raw exposure 0 with the preset's 1000 W key is about ten times too bright.
- Power: `energy_w = reference_key_w * relative * (distance / reference_distance) ** 2`.
- Subject fill: the subject is framed by its height in the frame (cameras.json). The proxy in the proof is a capsule, not a character.
- Renders go under `renders\` only. A `.blend` is never saved into `library\` or `projects\` by this skill.

## Limits

- The noir rig uses tungsten (3200 K) lights, which give a warm brown frame. Neutral noir needs a different kelvin, which is the owner's call and lives in `data\presets\lighting.json`.
- Blender 5.2 manual pages were not readable when the research ran (HTTP 403). Light units and EEVEE options are checked by test renders only.
- No check here proves a shot looks good. Blocky proxies and real characters both need the owner's eye.

Links: Stage, Camera rules, Lighting rules.

## Screen effects and new looks (added 2026-11-30)

- `python -m bfs.overlay apply --frames <render> --out renders\<name>_fx_v001 --effect speed-lines:1:24` (focus-lines, ink-lines, speed-lines, flash, letterbox, mono).
- Moves snap-zoom, low-angle-push, top-turn, impact-shake, side-track; recipes anime-shock, power-up.
- Looks anime-action, noir, woodblock and silhouette (pose check).
