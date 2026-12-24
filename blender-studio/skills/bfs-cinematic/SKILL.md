---
name: bfs-cinematic
description: "Make cinematic animation shorts in Blender Studio at trailer quality: beat-cut structure, shallow depth of field, coloured rim light and haze, lightning, sparks and flashes, film colour grade, our own synth music, one JSON file to a finished video. Use when the user wants a cinematic video, an action short, a TikTok or YouTube animation like a reference video, better quality, or a video that cuts to a beat."
---

# Blender Studio: cinematic shorts

Run from `<blender-studio>`. Rules and gates: `data\cinematic\quality.json`. The measured reference behind them: `data\references\cinematic-action-short\` (numbers and our reading only).

## A new reference from the owner

1. Download only the link they gave, into a new empty folder in the scratchpad.
2. Watch it: skill `video-deep-watch` (every frame, sound, key frames).
3. Decode it: skill `reference-decoder` (name what it is and which layers; measure; spec; `check` must show 0 errors; show the reading). Never copy characters, story, text, music or shot layouts.
4. Turn what transfers into data (a structure, grades, moves, rules), then a small proof shot, then ask.

## Make a short

1. `python -m bfs.film new <CODE> --kind short --title "..." --main roblox` (or minecraft, humanoid).
2. Beat plan: `python -m bfs.beats plan --structure action-short --bpm 128 --seconds 15 --out projects\<CODE>\short\<CODE>_beats_v001.json`.
3. Hero and set: dress a main model and build the set with the custom-build route (copy `bfs\blender\custom_template.py`). A flat or empty background fails the rules.
4. Write `<CODE>_short_v001.json` (schema `bs.short.v1`, see `bfs\cinematic.py`): per shot an object, or a mood plan, an animation plan, or both (the mood then plays on the movement and held props stay in the hand); effects (`bfs\vfx.py`); stage overrides. Close shots need `face_map` (`main:<target>`); `face_shift_m` nudges a close-up when the head is tipped.
5. Look before rendering: `python -m bfs.cinematic stills --short <file>` renders one or two finished frames of every shot into `renders\_checks\...\sheet.png`, fresh each time. Read the sheet: face visible and lit, held things clear of the head, effects in frame and not across the eyes, nothing cut off. Change the short and repeat (`--only 5,7` for single shots).
6. Ask before the long render. On a yes: `python -m bfs.cinematic build --short <file>`, then `python -m bfs.cinematic assemble --short <file>`. `build --until stage` makes the scenes without rendering.
7. Check: `python -m bfs.film status <CODE>`, watch the video frames, measure it with `video-deep-watch` and compare cuts, shot lengths and loudness with the reference spec.
8. A change means a new `version` in the short file. Show the owner; they judge it.

## Parts you can use alone

- Effects: `bfs/blender/add_vfx.py` (lightning, sparks, dust, flash), bone names follow the character.
- Grade: `python -m bfs.grade list`, `python -m bfs.grade apply --frames <render> --out renders\<name>_graded --grade teal-fight`.
- Music: `python -m bfs.music render --plan <beats.json> --out projects\<CODE>\audio\<name>.wav`.
- Stage options: `"quality": "cinema"`, `"haze": {...}`, rigs `cine-night-blue`, `cine-teal-fight`, `cine-red-room`, `cine-arena-warm`, material `toy-plastic`.

## Lessons from the blocky lead

- A sword that lies thin and grey vanishes on a blocky character: use the prop `block-sword`.
- Held blades need their own poses (`guard-blade`, `blade-high`, `slash-forward`); the sword-less poses put the blade behind or through the head.
- A key object reads better planted or posed (a copy under `projects\<CODE>\props`) than standing on its handle.
- Give effect points room: a head can be 0.5 m wide.
- Neighbouring shots need a clearly different size or angle: stills that look alike become one long shot in the video, and the cut is lost.

## Limits

- Poses switch with easing: no hand-keyed fight choreography yet, no cloth creases, simple sets.
- The music is a synth bed from the beat plan, not a composed track.
- Nothing is posted or published without the owner's yes.
