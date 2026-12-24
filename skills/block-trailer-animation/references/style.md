# Style: soft-lit block trailer

Every film is an original: own world, own cast, own names, own story. This page holds only what was measured or seen in four trailers (130 shots, 2026-12-22): light, colour, rhythm, camera. No frame, character, creature, scene, logo or sound of them is used or may be rebuilt.

## Measured

| Trailer | Shots | Length, median (middle half) | Mean light | Darkest / brightest 5 % | Saturation | Picture area darker than .15 | Camera, % of width per second |
|---|---|---|---|---|---|---|---|
| A, caves | 41 | 1.73 s (1.37 to 3.07) | .13 | .01 / .41 | .42 | 79 % | 1.9 |
| B, night forest | 10 | 5.70 s (3.17 to 8.80) | .11 | .02 / .34 | .37 | 81 % | 1.5 |
| C, travel | 50 | 1.67 s (1.05 to 2.39) | .27 | .07 / .62 | .55 | 29 % | 3.0 |
| D, adventure | 29 | 1.63 s (1.03 to 3.20) | .41 | .08 / .88 | .57 | 15 % | 1.3 |

All shots: median 1.75 s. Fast moves: 13 to 26 % per second.

Motion, counted by eye on frame strips (few samples, treat as a guide):

| Beat | Time |
|---|---|
| Blink, shut | 2 to 4 frames, often on a head turn |
| Head turn | 5 to 8 frames |
| Scare: crouch, stretch, new pose | .35 to .4 s |
| Arms settle after a landing | .6 to .8 s |
| Between beats | long holds with small drift only |

## Rules

| Rule | In the tool |
|---|---|
| Subject lit, surroundings nearly black | `key` and `rim` follow each figure, `beam` lights one spot of the ground |
| Warm practical light against blue air | lantern and critter are warm, night haze is blue |
| Coloured light on faces | `key_color`: teal for a giant's glow, blue for the dark |
| Clean faces with few large pixels | eight squares to a block, soft edges, no picture files |
| Soft background | f-stop 1.6 to 2.6 for faces, 4 to 5.6 for wide views |
| Eyes first, head next, body last, ears and forearms late | springs in `trailer_motion.py` |
| Long holds, then one clear move | one beat per .5 s or slower |

## House values, not measured

Focus is computed as if a block were a third of its size. Springs, squash (.06 to .22), blink rate (1.6 to 3 s), haze density and bloom were set by eye. The trailers are wide, 16:9: for 9:16 the lens is shorter and the figure stands on one side with the second figure on the other.

## Limits of the study

The camera value is the shift of the whole picture, so a push-in reads low. Trailer B gave only 10 shots. No depth of field was measured.
