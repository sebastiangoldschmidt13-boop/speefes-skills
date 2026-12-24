---
name: bfs-film-production
description: "Run a whole film, anime episode, series, Minecraft or Roblox video, or music video in Blender Studio: start it, follow the stages and gates, see where every shot stands, cut an animatic, and use lessons from real Blender productions. Use when the user wants to make a film, movie, anime, episode, series or video story, or asks what to do next on one."
---

# Blender Studio: film and anime production

Run commands from `<blender-studio>`. Notes: vault `06-Projects/Blender-Studio/Frameworks/Film-and-Anime-Production`.

## Steps

1. Pick the kind: `python -m bfs.film kinds`.
2. Start it (after the owner agrees the code and title): `python -m bfs.film new <CODE> --kind anime --title "..." --main minecraft`.
3. Walk the stages: `python -m bfs.film guide`. Each says what it makes, when it is done and the commands.
4. Script: `bfs-script-breakdown`. Cast blend `main:minecraft`, `main:roblox` or `main:humanoid` uses the owner's models.
5. Cut the animatic early: `python -m bfs.film animatic <CODE> --out renders\<CODE>_animatic_v001.mp4`.
6. For each shot: animate (`bfs-scene-animation`), act (`bfs-performance`), look and camera (`bfs-stage-camera-light`), effects, voice (`bfs-voice-lines`), render, encode.
7. After every working session: `python -m bfs.film status <CODE> --write`, and tell the owner the next step.
8. Research: `python -m bfs.film lessons --topic camera`; each lesson has its source and basis.

## Limits

- The status reads files only: it cannot tell whether a shot looks good. The owner judges every look and sound.
- The animatic uses the first voice line of a shot and no music; the final cut is the edit stage (`bfs-edit-handoff`).
- Stage gates are house rules. Research lessons were collected by agents from public pages; "excerpt" ones are thin.
- Nothing is published or posted without the owner's yes.
