---
name: bfs-animation-craft
description: "Make Blender Studio animation feel better: check that strikes wind up and hold where they land, that nothing stays frozen, add pull back, wind-up hold, hit stop, overshoot and settle to a strike, make run and talking cycles, and check a film's cut rhythm, flashes and jump cuts. Use when the user asks for better animation, anticipation, impact feel, run or talk cycles, pacing, or cut rhythm."
---

# Blender Studio: animation craft

Run from `<blender-studio>`. Tools: `bfs\motionstyle.py`, `bfs\rhythm.py`. Study behind them: `projects\STUDY\gup_v001\seg_1.md` to `seg_5.md` (technique only; nothing copied).

## Steps

1. `python -m bfs.motionstyle check --take <take.json>`: strikes (hand over 3 m/s) need a wind-up and a hit stop; frozen over 3 s is a fault.
2. Improve a strike: `python -m bfs.motionstyle strike --take <take> --hand R --from <s> --to <s> --out <new take>`, then build, animguard, preview and LOOK.
3. Cycles: `python -m bfs.motionstyle cycle --kind run|talk --seconds 2 --speed 1.2 --out <json>`; merge its keys into a new take.
4. Film: `python -m bfs.rhythm check --video <film> --cuts <first frames>`.

## From the study (targets to judge by eye)

- A still wind-up of 0.5 to 0.8 s before a big strike; 2 to 3 held frames at contact; recovery within about 1.2 s.
- One accent per beat: short flashes, ground marks that stay after the dust is gone.
- Climax cuts every 0.5 to 2 s, quiet endings hold 5 s or more; open a new place wide.
- Keep effects off faces; hold one warm key light on the person that matters.

## Limits

- Only hand strikes are judged; legs and the whole body are not. The cycle gives keys, it does not judge a walk.
- Cuts are found from picture change; give `--cuts` for dissolves. Numbers are house targets, not rules of art.
