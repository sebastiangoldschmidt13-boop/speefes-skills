---
name: speefe-mc-predict
description: "Make a Minecraft Short that calculates something first, draws the answer into the world, and then lets the real game try it: the flight of an arrow drawn as a glowing line, four shots (steep, flat, from a tower, over a wall) and the measured miss as a number in the picture. Use for a prediction film, a physics Short, 'I drew where it will land', or /speefe-mc-predict."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: explainer
  pack: reel-style-pack
  updated: 2027-01-02
---

# Predict it, draw it, try it

The film makes a promise in the first second ("I drew where this arrow will land") and the real game keeps it or breaks it. The line is calculated, the shot is real, the miss is read from the game's log.

**Category:** explainer. **Command:** `/speefe-mc-predict`.

## When to use

- A rule of the game can be calculated before it happens: an arrow, a thrown thing, a fall.
- The viewer should bet with you: will it land on the mark?
- Not for a fact that is only shown: that is `speefe-mc`. Not for a result nobody can calculate: then bet on it, do not draw it.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Calculate the flight | `tools/physics.py` | always |
| Scene plan, drawn line, cameras, cut file | `tools/predict.py` | always |
| Compare the game's log with the line | `tools/read_log.py` | after every filming |
| Film in the real game | `mc_scene.py` of `speefe-mc` | always. It has to be set up there first |
| Voice, captions, cut | `voice_cut.py` of `video-style-studio` | always |
| Post | skill `speefe-post` | **ask first**: only on the owner's word |

## Steps

Work in an empty folder for the film. `T` is the `tools` folder of this skill, `MC` is `mc_scene.py`, `VC` is `voice_cut.py`.

1. Copy `examples/rounds.json` and `examples/script.md` into the folder. Change speed, angle, start, tower or wall. `python T/test_predict.py` checks the calculation, the cameras and the length of the clips.
2. `python T/predict.py test`, then `python MC run arrow_test.plan.json scenes --record` and `python T/read_log.py scenes/arrow_test/log.json arrow_test.shots.json`. The column "apart" must stay near 0. If it grows, the calculation is wrong: stop.
3. `python T/predict.py measure`, film `arrow_measure.plan.json` the same way. Then `python T/predict.py film scenes/arrow_measure/log.json` writes the film plan with the measured misses.
4. `python MC run arrow_film.plan.json scenes --preview`. Open every sheet: the whole line visible, the number free, nothing in front.
5. `--record`, then `python T/predict.py script scenes/arrow_film/log.json`. It stops when this run differs from the numbers in the picture. It chooses the good or the bad ending by itself.
6. Voice, `python MC run arrow_film.plan.json scenes --export --cut cut.json`, `python VC make cut.json film.mp4`. Look at a sheet of the film with one picture per second.

## What makes it work

| Part | Rule |
|---|---|
| First second | the line already grows. No explanation before it |
| Opening shot | the highest arc. A flat shot with the launcher in front was the weakest picture |
| Camera | as low as it can stand: sky behind the line, ground only below for the captions |
| Line | one fifth of a block thick with a dot every tick. Half of that vanished on a phone |
| Number | three decimals, beside the mark, never under the line |
| Captions | size 9 at 74 percent down. Without a size they covered the mark |
| Order | steep, flat, tower, wall: every shot looks harder than the one before |
| Honesty | the limit for "good" is fixed before the first shot, and a bad ending is written too |

## Colour

Yellow line on blue sky, red for the mark and the wall, green only for the measured result. Text contrast at least 4.5:1. At most 3 flashes a second. More: skill `motion-colour`.

## Files

- `tools/predict.py`: test, measure, film, script. `tools/physics.py`: the flight, tick by tick. `tools/read_log.py`: line against log. `tools/test_predict.py`.
- `examples/rounds.json`, `examples/script.md`: the film that was made with it.

## Limits

- Filmed once, on 2027-01-02, Java 26.3, Windows 11: four shots, worst miss 0.001 blocks. The log keeps three decimals, so smaller misses cannot be seen.
- Arrows in air on flat ground, against towers and walls. No water, no wind charges, no moving target.
- The rule (keep 99 percent of the speed, fall 0.05 faster each tick) belongs to this version. Run step 2 again after every update.
- Minecraft's name and textures have their own rules. Read the current usage guidelines before advertising with a film.
- The sound is checked by numbers. A person has to listen.

## Related

- `speefe-mc`: every other Minecraft Short, and the tool that films.
- `video-style-studio`: voice, captions and cut.

## Licence

Copyright (c) 2027 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
