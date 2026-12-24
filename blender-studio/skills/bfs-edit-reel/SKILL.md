---
name: bfs-edit-reel
description: "Join the rendered shots of many Blender Studio takes into one finished film with its sound: plan the reel from segment files, see which frames still need rendering, grade each shot, add black frames where meant, bring the sound to the loudness target and keep each graded shot for review. Use when the user asks to put shots together, edit or assemble the whole video, add the sound to the full film, or render the full video."
---

# Blender Studio: the edit step (reel)

Run from `<blender-studio>`. Tool: `bfs\reel.py`. One take: `bfs.take assemble` is enough; many takes: this.

## Steps

1. Each builder gives a segments file (bs.segments.v1): per shot `film_first`, `film_last`, `take`, `take_first`, `grade`.
2. Plan; every film frame exactly once, black only where said:
   `python -m bfs.reel plan --segments <a.json> <b.json> --frames 730 --black 721:730 --audio <wav> --out projects\<CODE>\film\reel_v001.json`
3. `python -m bfs.reel status --reel <reel> --preset final` lists takes with missing frames and the commands. Render them one at a time (one graphics card), only with the owner's go for long renders.
4. `python -m bfs.reel assemble --reel <reel> --preset final --out renders\<name>_v001.mp4`.
   The graded shots stay in `renders\_reel\<name>_v001\` (lossless), with `reel_report.json` (cuts, grades, loudness gain).
5. Review the film: `python -m bfs.review film --video <mp4> --reference <ref> --no-scene --out renders\_checks\<new>`; review a shot alone with its piece and `--take`. Then the gate in `bfs-standards`.
6. Watch it through and listen, or say that nobody did.

## Limits

A missing frame stops the edit: nothing is held or invented. Cuts only, no dissolves. All takes share the film's frame rate. The sound must be at least as long as the film (`reel_report.json` records the gain; a shorter sound leaves a silent end, which the review reports).
