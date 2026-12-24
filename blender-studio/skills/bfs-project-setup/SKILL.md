---
name: bfs-project-setup
description: "Set up a Blender Studio project, its scenes and shots, and the names and numbers that go with them. Use when a new project, scene or shot starts, or when a file name or version number is needed."
---

# Blender Studio: project setup

Every file in the studio has one name pattern and every scene has its own memory note, so an agent loads one scene, not the whole project. The commands are in the `bfs` package. Run them from `<blender-studio>`.

## When to use

- Starting a project: code, title, target, fps, resolution.
- Adding a scene or a shot.
- Needing the next file name, or checking a name somebody handed you.
- Loading the memory for one scene before working on it.

## Steps

1. Fill the vault template `Templates/Project-Brief`: code, title, target, tier (Rule R7), fps, resolution, what the film is for. The owner says yes to code, title and target.
3. `python -m bfs new-scene --project IKF --scene 1` writes the SC01 folders and `SC01-Scene-Memory.md`. Fill it with `Templates/Scene-Memory`.
4. `python -m bfs new-shot --project IKF --scene 1 --shot 10` writes the SH010 folder and `SH010-Shot-Card.md`. Fill it with `Templates/Shot-Card`.
5. `python -m bfs name --project IKF --scene 1 --shot 10 --task anim [--version N] [--ext blend]` prints the next file name. `python -m bfs check-name <file>` exits 0 or 1.
6. Work on one scene at a time: load its memory note and the shot card, nothing else.

## Names (checked by bfs/naming.py)

- Project `^[A-Z][A-Z0-9]{1,5}$`, scene `SC01`, shot `SH010` in steps of 10, task `^[a-z]{2,8}$`, version `v001`.
- Shot file `{CODE}_{SC}_{SH}_{task}_v{NNN}.blend`, for example `IKF_SC01_SH010_anim_v003.blend`.
- Never overwrite. A new version takes the next number. Shot numbers are never reused.

## Target notes

- `minecraft` and `roblox` use the blocky or r15 base characters. They are approximations built here, not game assets.
- `own-game` says which game the film belongs to in the brief.

## Files

- Binaries: `<blender-studio>/projects\{CODE}\`. Notes: the vault `Projects\{CODE}\`.

## Limits

- The commands are another package's: read `python -m bfs --help` if a flag is rejected. This skill has no checker of its own.
- Nothing is published from a project folder.
