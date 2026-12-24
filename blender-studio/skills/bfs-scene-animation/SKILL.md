---
name: bfs-scene-animation
description: "Animate one shot of a Blender Studio film in headless Blender: block the scene, key the body, apply the mouth and idle curves to the jaw and head, preview, render frames and an mp4, all through python -m bfs blender run with a timeout and a save guard. Use when a film scene or shot needs animating, a character must walk or act or speak on screen, curves from voicelab must be applied to a rig, or a shot must be rendered. Not for animations that must run inside a Roblox game: use blender-roblox-studio."
---

# Blender Studio: scene animation

One shot at a time, in a Blender that has no window. The script is small, the run is logged and time-limited, and the save guard refuses to overwrite or to write outside the repo's `library` and `projects` folders.

## When to use

- A shot needs blocking, keys, curves, a preview or a render.
- A mouth curve or an idle curve from `voicelab` must be applied to a character.
- A render must become frames and an mp4.

## Steps

1. Fill `Templates/Animation-Brief` for the shot: action, beats, length in frames, camera, characters (from `bfs-character-library`).
2. Get the next file name: `python -m bfs name --project IKF --scene 1 --shot 10 --task anim`.
3. Write a Blender script that opens the previous shot file (or the character file), does the work and saves under the new name in `projects\IKF\scenes\SC01\SH010\`. Keep it small and put numbers (frames, angles) at the top.
4. Apply voice and idle motion with the curves: the mouth file drives the `jaw` bone, the idle file drives breath, head yaw and pitch, and blinks. The planning maths is `bfs\curves.py` (`plan` turns the two schemas into keys). The apply step is `python -m bfs apply-curves --project IKF --scene 1 --shot 10 --character CHR-003 [--mouth m.json] [--idle i.json] [--task anim]` (the Blender side is `bfs\blender\apply_curves.py`): it keys a `mouth_open` shape key or the `jaw` bone, head yaw and pitch, a small chest breath and blinks, and saves a new versioned shot file. Check the curve files first with `bfs-voice-lines`.
5. Run it: `python -m bfs blender run <script.py> [-- args]`. It starts Blender with `-b --factory-startup`, a timeout and a log, and prints the log tail on failure.
6. Preview a few frames, then measure: write a metrics JSON (foot slide, jaw sync, blink interval) and run `bfs-realism-harness`. Fix every fail.
7. Render through the same runner: frames to `renders\IKF_SC01_SH010_render_v001\frame_0001.png`, then the mp4 with `C:\ai_engine\tools\ffmpeg.exe`, always with a timeout. Check free disk first: stop below 3 GB.
8. Hand off with `bfs-edit-handoff`.

## Rules

- Headless only. Never open or touch a live scene. Never use the Blender MCP (Rule R6).
- Units are metres. Characters face -Y, left is +X, +Z is up. Standard bone names include `jaw`.
- A new version takes the next number. A file is never overwritten (Rule R5).
- A render is named `{CODE}_{SC}_{SH}_render_v{NNN}`.

## Files

- `python -m bfs blender run`, `python -m bfs apply-curves`, `bfs\curves.py`, `bfs\saveguard.py`, the vault `Templates/Animation-Brief`.

## Limits

- This skill has no checker of its own. The runner reports exit code and log, `bfs-realism-harness` measures numbers, and the owner's eye decides how it looks.
- `apply-curves` is another package's command: run `python -m bfs apply-curves --help` if a flag is rejected. No render script ships with `bfs`; write a small one and run it through `bfs blender run`.
- For a Roblox game animation, or an effect, use `blender-roblox-studio`. Do not import into Roblox Studio or upload from here.

## Animation plans and props (added 2026-11-30)

- `python -m bfs blender run bfs/blender/animate.py -- --blend main:minecraft --plan <animation.json> --out <anim.blend> [--clip-out <clip.json>]`: walk_to, turn_to_deg, pose, hold (see `bfs\animate.py`; poses in `data\poses`).
- Props: `python -m bfs blender run bfs/blender/build_prop.py -- --kind all` (already built into `library\props`). `block-sword` suits blocky characters. With a blade in hand use the poses `guard-blade`, `blade-high` or `slash-forward`.
- Moods on the same movement: `apply_mood.py --base <clip.json>`.
