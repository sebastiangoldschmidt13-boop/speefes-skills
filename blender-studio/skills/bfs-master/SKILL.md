---
name: bfs-master
description: "The entry skill for the Blender Studio: films, scenes, animation, characters, rigs, lights, voice, sound, realism, render and handoff. Use when a Blender Studio job starts, or when it is unclear which bfs- skill to use: start here."
---

# Blender Studio master

One router for the studio. Run `plan.py match "<the goal>"`. It prints the specialist skill, the notes to read, the steps and what needs the owner's yes. The code lives in `<blender-studio>` (run commands from there); the notes live in the vault at `06-Projects/Blender-Studio`.

## When to use

- A new film, scene, shot or character animation, and you do not yet know which skill comes first.
- A goal in plain words that could belong to setup, animation, sound, voice, realism or handoff.
- Before a long job, to see which steps need the owner's yes.

## Steps

1. Run `python skills\bfs-master\tools\plan.py match "make a voice line for shot 10"`. It prints the best route in full. `plan.py list` shows every route.
2. Read the specialist's `SKILL.md` before you run its tool. Read the notes the route names.
3. Follow the flow in the vault `Harness` note: brief, structure, characters, animation, voice, sound, realism, render and handoff, the owner's yes. Do not skip the brief.
4. Stop at each "owner's yes" line. The owner decides the look, the names, every download, upload and publish (Rules R9, R12, Guardrails 1 and 2).
5. Finish with the proof: which checks ran with their summary line, which did not (Rule R11).

## The specialists

| Skill | Owns |
|---|---|
| `bfs-project-setup` | project code, scene and shot folders, file names, scene memory |
| `bfs-scene-animation` | one shot in headless Blender: layout, keys, curves, render |
| `bfs-character-library` | the three base characters and which to pick |
| `bfs-voice-lines` | voice lines, mouth curves, idle motion and their schemas |
| `bfs-sound-lab` | find, repitch, vary and synthesise sounds, with the licence ledger |
| `bfs-realism-harness` | tiers, gates and the realism check |
| `bfs-edit-handoff` | shot list, handoff packet and the way into the video editing studio |

## Installed skills this studio routes to

Roblox game work: `blender-roblox-studio` (then `blender-roblox-animation` or `blender-roblox-vfx`). Game sounds with their own recipes: `sfx-craft`, `roblox-sfx-forge`, `sound-unique`. Voice rights: `aim-voice-music`. Editing: `video-edit-master`, `filmcraft-driver`, `edit-handoff`. Game departments: `studio-router`. Minecraft facts: `minecraft-master`.

Never routed to: `blender-toolkit` (needs a live Blender, which this studio never touches) and `animation-studio` (2D canvas films, not Blender). `roblox-realism-check` checks map layouts and is not the character realism check.

## Files

- `tools/plan.py`: the router (`list`, `show`, `match`, `table`, `routes-md`).
- `tests/test_plan.py`: checks the routes file, 30 sample goals, every route's own example, that every named skill and note exists, that the vault `Routes.md` equals what `routes.json` generates, and all nine SKILL.md files.
- `references/routes.json`: the routes with keywords, steps, notes and owner decisions.

## Rules

- **Build everything in Blender** (owner's rule): people are rigged library characters (`bfs-avatars` for another skin), objects are real models with thickness, nothing flat or boxy stands in for them. `python -m bfs.realcheck` lists stand-ins.
- Rules R1 to R12 and Guardrails in the vault. Nothing is downloaded, uploaded, published or sent without the owner's yes.
- Blender runs headless only, through `python -m bfs blender run`.

## Limits

- Matching is by keyword. A goal with no known keyword gets "no route matched": read the vault `Harness` note and pick the phase.
- A route is a plan, not a guarantee. `status` says what was run: no route has been run on a real project yet.
- The router does not run the specialists' tools. It tells you which one to run.
- Regenerate the vault note after editing the routes: `python skills\bfs-master\tools\plan.py routes-md "<vault>\06-Projects\Blender-Studio\Routes.md"`.

## Make anything (added 2026-11-30)

- New or unusual requests: `bfs-custom-build` and `bfs\blender\custom_template.py`. When `plan.py match` finds nothing it prints that route.
- Whole films and anime: `bfs-film-production` (`python -m bfs.film`).
