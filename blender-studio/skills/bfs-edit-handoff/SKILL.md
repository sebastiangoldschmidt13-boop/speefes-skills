---
name: bfs-edit-handoff
description: "Hand finished Blender Studio shots to the video editing studio: write the shot list and handoff packet with python -m bfs handoff, fill the handoff sheet (files, names, renders, voice and sound files, realism report, what was not verified), and route into the Video-Editing notes and skills (edit-handoff, video-edit-master, filmcraft-driver). Use when shots are rendered and ready to cut, when the edit needs a shot list or an audio list, or when animation must go to a game team. Nothing is published from here."
---

# Blender Studio: edit handoff

A shot leaves the studio as files and numbers: which renders, which voice and sound files, what was measured and what was not. This skill writes that packet and sends it to the Video-Editing studio, which owns the cut.

## When to use

- A shot or a scene is rendered and checked and goes to editing.
- The editor needs a shot list, an audio list or the realism reports.
- Animation or assets go to a game: route through `studio-router`.

## Steps

1. Check each shot is complete: the render folder and mp4 (`IKF_SC01_SH010_render_v001`), voice lines with sidecars, sound cues with ledger rows, the realism report. Read the mp4 with ffprobe (`C:\ai_engine\tools\ffprobe.exe`, with a timeout): no claim without a measurement (Rule R11).
2. `python -m bfs handoff --project IKF` writes `handoff\shotlist.csv` and `handoff\handoff.json` (an older copy moves to `handoff\_archive`). Check them: `python skills\bfs-edit-handoff\tools\check_shotlist.py projects\IKF`. Fix every fail.
3. Fill `Templates/Handoff-Sheet` from them: files, names, versions, measured values, gate results, what was not verified, owner decisions open. The vault `Video-Handoff` note defines the packet.
4. Pass the packet to `edit-handoff` (it hashes the files and checks the packet), then to `video-edit-master` for the cut, colour, audio and export. FilmCraft work follows the Video-Editing rules through `filmcraft-driver`.
5. The owner approves the cut. Nothing is published, posted or sent from here (Guardrails 1).

## Delivery formats (crisp renders, video and sound)

`python -m bfs.deliver list` shows every preset:

| Where it goes | Preset |
|---|---|
| YouTube | `youtube-1080p`, `youtube-2160p`, `shorts-vertical` |
| TikTok | `tiktok-vertical`, `tiktok-ads` |
| Instagram | `instagram-reels` (30 fps), `instagram-feed-4x5`, `instagram-square` |
| Meta ads | `meta-reels-ads` (1440x2560) |
| X | `x-vertical` |
| Editing, review | `master-prores-1080p`, `master-prores-2160p`, `preview-720p` |

- Render at the target size, never upscale later: `python -m bfs.deliver shot --base <stage.json> --preset <id> --out <new shot.json>`,
  then render it. A 30 fps preset on a 24 fps animation renders real in-between frames (`frame_step`) and covers the
  same seconds; encode with the frame rate the command prints (a wrong rate is refused). Masters use 16-bit frames.
- A vertical or square shot is framed for its own shape; the camera moves back until the subject's width fits
  (`"fit_width": false` in the shot keeps the closer framing).
- Encode: `python -m bfs.deliver encode --preset <id> --frames <folder> --fps <rate> --audio <wav> --out renders\<name>.mp4|mov`.
  It checks size, codec, profile, pixel format, BT.709 tags, frame count, fast start, audio, loudness, true peak and
  the platform's limits, and writes a report beside the file. A limit fails only when it rests on an official page;
  excerpts, conflicts and house values warn. The sound gets one gain toward -14 LUFS, never past -1 dBTP and never
  compressed; sparse effects may stop short, and the report says so.
- A finished video in another shape: `python -m bfs.deliver reframe --preset <id> --in <video> --mode crop|pad|blur --out <name>`.
  It keeps the frame rate.
- Safe zone check picture: `python -m bfs.deliver guide --preset instagram-reels|meta-reels-ads --in <frame> --out renders\_checks\<name>.png`.
  Only Meta publishes one among the pages read; text and logos stay out of the red areas.
- Pixel art: use `--view-transform Standard`. 4:2:0 video softens hard colour edges; a 4K upload keeps them better
  (house reasoning, not measured).
- Numbers come from the vault `Video-Editing/Platform-Profiles` and the preset's `basis`; TikTok's own upload shape,
  4:5 and square are house values.

## Shot list contract

- One row per shot, in order. Columns, fixed by `bfs\handoff.py`: `shot, scene, frame_in, frame_out, fps, render_mp4, vo_files, sfx_cues, notes`. File lists are semicolon separated and relative to the project folder.
- `handoff.json` has schema `bfs.handoff.v1`, the project block (code, title, target, fps, resolution), the same shots and the mix files.
- `check_shotlist.py` fails on a wrong header, a bad scene or shot id, a repeated shot, bad frame numbers, a wrongly named file, a listed file that is not on disk, or a json that disagrees with the csv. It warns on a shot with no render, voice or cue.
- The packet always carries what was not verified.

## Files

- `tools/check_shotlist.py`, `tests/test_check_shotlist.py`.
- Binaries: `projects\IKF\handoff\`, renders and audio under the same project. Notes: the vault `Video-Handoff`, `Templates/Handoff-Sheet`, and `06-Projects/Video-Editing` (Skills, Departments, Templates such as Shot-List and Cut-List).

## Limits

- `check_shotlist.py` reads names and files only. It does not play the render or hear the audio. `edit-handoff` checks the packet itself.
- `bfs handoff` does not write the realism report, the transcript or the rights input: those go in the Handoff-Sheet.
- The mix and the cut are made in the Video-Editing studio, not here.
- Game import and upload are the owner's own go, every batch.
